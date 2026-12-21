"""Non-intrusive system-wide performance layer for AI Video Studio (all 8 tabs)."""
from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

_LOCK = threading.RLock()
_INSTALLED = False

_FFPROBE_CACHE: dict[tuple[Any, ...], tuple[float, Any]] = {}
_AUDIO_TRIM_CACHE: dict[tuple[Any, ...], tuple[float, str]] = {}
_HTTP_GET_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}

_FFPROBE_TTL = 300.0
_HTTP_TTL = 90.0
_MAX_CACHE_ITEMS = 256


def _prune(cache: dict, max_items: int = _MAX_CACHE_ITEMS) -> None:
    if len(cache) <= max_items:
        return
    oldest = sorted(cache.items(), key=lambda kv: kv[1][0])[: len(cache) - max_items // 2]
    for k, _ in oldest:
        cache.pop(k, None)


def _file_sig(path_str: str) -> tuple[str, int, int] | None:
    try:
        p = Path(path_str)
        if p.exists() and p.is_file():
            st = p.stat()
            return (str(p.resolve()), int(st.st_mtime_ns), int(st.st_size))
    except Exception:
        pass
    return None


def _extract_input_sigs(cmd: list[str]) -> tuple[Any, ...]:
    sigs = []
    for i, arg in enumerate(cmd):
        if arg == "-i" and i + 1 < len(cmd):
            s = _file_sig(cmd[i + 1])
            if s:
                sigs.append(s)
    if not sigs and cmd:
        s = _file_sig(cmd[-1])
        if s:
            sigs.append(s)
    return tuple(sigs)


def _is_safe_audio_preview_trim(cmd: list[str]) -> tuple[bool, str]:
    if len(cmd) < 6:
        return False, ""
    exe = os.path.basename(str(cmd[0])).lower()
    if not exe.startswith("ffmpeg"):
        return False, ""
    joined_low = " ".join(str(x).lower() for x in cmd)
    if "-filter_complex" in joined_low or ".mp4" in joined_low or ".mov" in joined_low or ".mkv" in joined_low:
        return False, ""
    if "-ss" not in cmd or ("-t" not in cmd and "-to" not in cmd):
        return False, ""
    out_path = str(cmd[-1])
    if Path(out_path).suffix.lower() not in (".mp3", ".wav", ".m4a", ".ogg"):
        return False, ""
    return True, out_path


def _is_cacheable_get(url: str, kwargs: dict[str, Any]) -> bool:
    if not isinstance(url, str) or kwargs.get("stream"):
        return False
    u = url.lower()
    # Cache GET doc preset/rules tu GitHub API
    if "api.github.com/repos/" in u and "/contents/" in u:
        return True
    # Cache GET doc thong tin Page co ban tu Facebook Graph (khong cache video_reels/comments/upload)
    if "graph.facebook.com/" in u:
        if any(skip in u for skip in ("/comments", "/video_reels", "/videos", "upload", "status")):
            return False
        if "/me/accounts" in u or "fields=id,name" in u or "fields=name" in u:
            return True
    return False


def _freeze_params(params: Any) -> tuple[Any, ...]:
    if isinstance(params, dict):
        return tuple(sorted((str(k), str(v)) for k, v in params.items()))
    if isinstance(params, (list, tuple)):
        return tuple((str(x),) for x in params)
    return (str(params),)


def install_turbo() -> None:
    """Install safe, idempotent caching wrappers for ffprobe, audio preview trim, and read-only HTTP GET."""
    global _INSTALLED
    with _LOCK:
        if _INSTALLED:
            return
        _INSTALLED = True

        # 1. Wrap subprocess.run (chi tang toc ffprobe & ffmpeg cat audio preview)
        orig_sp_run = subprocess.run

        def _turbo_sp_run(cmd, *args, **kwargs):
            try:
                if isinstance(cmd, (list, tuple)) and cmd:
                    cmd_list = [str(x) for x in cmd]
                    exe = os.path.basename(cmd_list[0]).lower()

                    if exe.startswith("ffprobe"):
                        key = (tuple(cmd_list), _extract_input_sigs(cmd_list), bool(kwargs.get("text")))
                        now = time.time()
                        with _LOCK:
                            hit = _FFPROBE_CACHE.get(key)
                            if hit and (now - hit[0]) < _FFPROBE_TTL:
                                return hit[1]
                        res = orig_sp_run(cmd, *args, **kwargs)
                        if getattr(res, "returncode", 1) == 0:
                            with _LOCK:
                                _FFPROBE_CACHE[key] = (time.time(), res)
                                _prune(_FFPROBE_CACHE)
                        return res

                    is_trim, out_path = _is_safe_audio_preview_trim(cmd_list)
                    if is_trim:
                        key = (tuple(cmd_list), _extract_input_sigs(cmd_list))
                        now = time.time()
                        with _LOCK:
                            hit = _AUDIO_TRIM_CACHE.get(key)
                        if hit and (now - hit[0]) < 600.0:
                            op = Path(out_path)
                            if op.exists() and op.stat().st_size > 2048:
                                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
                        res = orig_sp_run(cmd, *args, **kwargs)
                        if getattr(res, "returncode", 1) == 0:
                            op = Path(out_path)
                            if op.exists() and op.stat().st_size > 2048:
                                with _LOCK:
                                    _AUDIO_TRIM_CACHE[key] = (time.time(), out_path)
                                    _prune(_AUDIO_TRIM_CACHE)
                        return res
            except Exception:
                pass
            return orig_sp_run(cmd, *args, **kwargs)

        subprocess.run = _turbo_sp_run

        # 2. Wrap requests.get (chi cache GET chi doc cho GitHub contents & FB Page info)
        try:
            import requests
            from requests.structures import CaseInsensitiveDict

            orig_req_get = requests.get

            def _rebuild_response(snap: dict[str, Any]) -> requests.Response:
                r = requests.Response()
                r.status_code = snap["status_code"]
                r.url = snap["url"]
                r.encoding = snap["encoding"]
                r.headers = CaseInsensitiveDict(snap["headers"])
                r._content = snap["content"]
                r.reason = snap["reason"]
                return r

            def _turbo_req_get(url, params=None, **kwargs):
                if _is_cacheable_get(url, kwargs):
                    hdrs = kwargs.get("headers") or {}
                    auth_tag = str(hdrs.get("Authorization") or "")[-10:]
                    key = (str(url), _freeze_params(params), auth_tag)
                    now = time.time()
                    with _LOCK:
                        hit = _HTTP_GET_CACHE.get(key)
                        if hit and (now - hit[0]) < _HTTP_TTL:
                            return _rebuild_response(hit[1])
                    res = orig_req_get(url, params=params, **kwargs)
                    if res.status_code == 200 and len(res.content) <= 2_000_000:
                        snap = {
                            "status_code": res.status_code,
                            "url": res.url,
                            "encoding": res.encoding,
                            "headers": dict(res.headers),
                            "content": res.content,
                            "reason": res.reason,
                        }
                        with _LOCK:
                            _HTTP_GET_CACHE[key] = (time.time(), snap)
                            _prune(_HTTP_GET_CACHE)
                    return res
                return orig_req_get(url, params=params, **kwargs)

            requests.get = _turbo_req_get
        except Exception:
            pass
