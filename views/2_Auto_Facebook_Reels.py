import subprocess
import json
import os

# _VN_TZ_BOOTSTRAP_
import os as _os_tz
import time as _time_tz
from datetime import datetime as _dt_tz, timezone as _tz_tz, timedelta as _td_tz
_os_tz.environ["TZ"] = "Asia/Ho_Chi_Minh"
if hasattr(_time_tz, "tzset"):
    try:
        _time_tz.tzset()
    except Exception:
        pass
VN_TZ = _tz_tz(_td_tz(hours=7))


def now_vn() -> _dt_tz:
    return _dt_tz.now(VN_TZ)
# _END_VN_TZ_BOOTSTRAP_

import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import streamlit as st
# === BGM_CLIMAX_AND_DEFAULT_HELPERS_START ===
def _get_default_bgm_cfg_path() -> Path:
    p = ROOT_DIR / "presets" / "default_bgm_config.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load_saved_default_bgm_cfg() -> dict:
    try:
        p = _get_default_bgm_cfg_path()
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _save_default_bgm_cfg(cfg: dict) -> bool:
    try:
        p = _get_default_bgm_cfg_path()
        raw_txt = json.dumps(cfg, ensure_ascii=False, indent=2)
        p.write_text(raw_txt, encoding="utf-8")
        try:
            import base64 as _b64_bgm, requests as _rq_bgm
            from studio_all_in_one.admin_config import get_secret as _gs_bgm
            gh_tok = _gs_bgm("GITHUB_PRESET_TOKEN")
            gh_repo = _gs_bgm("GITHUB_PRESET_REPO") or "hacongdong95/ai-video-studio"
            gh_branch = _gs_bgm("GITHUB_PRESET_BRANCH") or "main"
            if gh_tok and gh_repo:
                api_u = f"https://api.github.com/repos/{gh_repo}/contents/presets/default_bgm_config.json"
                hdrs = {"Authorization": f"Bearer {gh_tok}", "Accept": "application/vnd.github+json"}
                sha = None
                rg = _rq_bgm.get(f"{api_u}?ref={gh_branch}", headers=hdrs, timeout=8)
                if rg.status_code == 200:
                    sha = rg.json().get("sha")
                pl = {
                    "message": "Save default BGM configuration",
                    "content": _b64_bgm.b64encode(raw_txt.encode("utf-8")).decode("ascii"),
                    "branch": gh_branch,
                }
                if sha:
                    pl["sha"] = sha
                _rq_bgm.put(api_u, headers=hdrs, json=pl, timeout=10)
        except Exception:
            pass
        return True
    except Exception:
        return False


def _detect_bgm_climax_window(audio_path: Path, window_sec: float = 28.0) -> tuple[float, float, float]:
    """Quet nang luong RMS tung 0.5s bang PCM de bat dung doan cao trao / drop nhac."""
    import array as _arr_c, math as _math_c, shutil as _sh_c, subprocess as _sp_c
    ff_bin = _sh_c.which("ffmpeg")
    if not ff_bin:
        try:
            import imageio_ffmpeg
            ff_bin = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ff_bin = "ffmpeg"

    dur = 60.0
    try:
        cmd = [
            ff_bin, "-v", "error",
            "-i", str(audio_path),
            "-vn", "-ac", "1", "-ar", "8000",
            "-f", "s16le", "pipe:1",
        ]
        pr = _sp_c.run(cmd, capture_output=True, timeout=15)
        raw_pcm = pr.stdout or b""
        if len(raw_pcm) >= 8000:
            samples = _arr_c.array("h")
            samples.frombytes(raw_pcm[: len(raw_pcm) - (len(raw_pcm) % 2)])
            sr = 8000
            dur = round(len(samples) / float(sr), 1)
            step_n = sr // 2
            rms_frames: list[float] = []
            for off in range(0, len(samples) - step_n + 1, step_n):
                chunk = samples[off : off + step_n]
                sq = sum(int(x) * int(x) for x in chunk)
                rms_frames.append(_math_c.sqrt(sq / float(step_n)))

            if len(rms_frames) >= 8:
                req_w = float(window_sec or 28.0)
                if req_w > dur * 0.65:
                    req_w = max(15.0, min(28.0, dur * 0.45))
                win = min(max(12.0, req_w), max(10.0, dur - 2.0))
                win_frames = max(4, int(round(win / 0.5)))

                prefix = [0.0]
                for v in rms_frames:
                    prefix.append(prefix[-1] + v)

                best_i = 0
                best_score = -1.0
                skip_intro = 2 if dur >= 18.0 else 0
                max_i = max(skip_intro, len(rms_frames) - win_frames)
                for i in range(skip_intro, max_i + 1):
                    win_mean = (prefix[i + win_frames] - prefix[i]) / float(win_frames)
                    prev_i = max(0, i - 4)
                    prev_mean = (prefix[i] - prefix[prev_i]) / float(max(1, i - prev_i)) if i > prev_i else win_mean
                    onset_boost = max(0.0, win_mean - prev_mean) * 0.45
                    score = win_mean + onset_boost
                    if score > best_score:
                        best_score = score
                        best_i = i

                st_sec = round(best_i * 0.5, 1)
                en_sec = round(min(dur, st_sec + win), 1)
                if en_sec - st_sec >= 5.0:
                    return st_sec, en_sec, dur
    except Exception:
        pass

    win_fb = min(25.0, max(10.0, dur * 0.45))
    st_fb = round(min(dur * 0.25, max(0.0, dur - win_fb)), 1)
    return st_fb, round(min(dur, st_fb + win_fb), 1), dur
# === BGM_CLIMAX_AND_DEFAULT_HELPERS_END ===




# === SAFE_LOGO_CACHE_HELPER_START ===
from pathlib import Path as _McPath

@st.cache_data(ttl=3600, show_spinner=False)
def _cached_brand_logo_bytes(path_str: str) -> bytes:
    try:
        p = _McPath(str(path_str))
        if p.exists() and p.is_file() and p.stat().st_size > 100:
            return p.read_bytes()
    except Exception:
        pass
    return b""
# === SAFE_LOGO_CACHE_HELPER_END ===

# === RESTORED_MASTER_HELPERS_START ===
def _master_prod_stem() -> str:
    import re as _re_ms, unicodedata as _ud_ms
    from datetime import datetime as _dt_ms
    raw = ""
    try:
        for ai_k in ("fb7_ai_data", "remix_ai_data"):
            obj = st.session_state.get(ai_k)
            if isinstance(obj, dict):
                raw = str(obj.get("product_name") or obj.get("title") or "").strip()
                if raw:
                    break
        if not raw:
            for k in ("fb7_hook_title", "rmx_hook_title", "fb7_prod_brief", "rmx_prod_brief_input"):
                v = str(st.session_state.get(k) or "").strip()
                if v:
                    raw = v
                    break
    except Exception:
        pass
    if not raw:
        return f"video_reels_{_dt_ms.now().strftime('%Y%m%d_%H%M')}"
    s = raw.replace("đ", "d").replace("Đ", "D")
    s = _ud_ms.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = _re_ms.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_")
    return (s[:42].strip("_") or "video_reels") + "_" + _dt_ms.now().strftime("%H%M")
# === RESTORED_MASTER_HELPERS_END ===

# === TAB2_ANTI_LAG_TURBO_START ===
import os as _t2_os
from pathlib import Path as _t2_Path

@st.cache_data(ttl=120, show_spinner=False)
def _t2_cached_list_files(dir_str: str, exts: tuple[str, ...]) -> list[str]:
    d = _t2_Path(dir_str)
    if not d.exists() or not d.is_dir():
        return []
    out = []
    try:
        with _t2_os.scandir(d) as it:
            for e in it:
                if e.is_file() and e.name.lower().endswith(exts):
                    out.append(str(_t2_Path(e.path)))
    except Exception:
        pass
    return sorted(out)
# === TAB2_ANTI_LAG_TURBO_END ===

# === TAB7_ULTRA_PERF_ENGINE_START ===
import hashlib as _t7_hl
import inspect as _t7_insp
import io as _t7_io
import subprocess as _t7_sp
import time as _t7_tm
import urllib.request as _t7_ureq
from pathlib import Path as _t7_Path

_t7_page_t0 = _t7_tm.perf_counter()
_t7_run_timings = []

@st.cache_resource(show_spinner=False)
def _t7_get_perf_store():
    return {
        "net": {},
        "sp": {},
        "fn": {},
    }

_t7_store = _t7_get_perf_store()

def _t7_rec(label: str, dt_ms: float, cached: bool = False):
    if dt_ms >= 2.0 or cached:
        _t7_run_timings.append((round(dt_ms, 1), label, cached))

def _t7_norm_arg(obj, depth: int = 0):
    if depth > 4:
        return ("d", type(obj).__name__, id(obj))
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, (bytes, bytearray)):
        return ("b", len(obj), _t7_hl.blake2b(obj, digest_size=12).hexdigest())
    if isinstance(obj, _t7_Path):
        try:
            st_m = int(obj.stat().st_mtime) if obj.exists() else 0
        except Exception:
            st_m = 0
        return ("p", str(obj), st_m)
    if isinstance(obj, dict):
        return ("dict", tuple(sorted((str(k), _t7_norm_arg(v, depth + 1)) for k, v in obj.items())))
    if isinstance(obj, (list, tuple, set)):
        return ("seq", tuple(_t7_norm_arg(x, depth + 1) for x in obj))
    return ("obj", type(obj).__name__, id(obj))

def _t7_cmd_mtimes(cmd):
    sig = []
    for part in cmd:
        sp = str(part)
        if len(sp) < 260 and ("." in sp or "/" in sp or "\\" in sp):
            try:
                p = _t7_Path(sp)
                if p.exists() and p.is_file():
                    sig.append((sp, int(p.stat().st_mtime), p.stat().st_size))
            except Exception:
                pass
    return tuple(sig)

# A. Cache an toan cho subprocess.run (ffprobe, phan tich audio/climax, cat nhac nghe thu da ton tai)
if not getattr(_t7_sp.run, "_t7_ultra_patched", False):
    _orig_t7_sp_run = _t7_sp.run

    def _t7_fast_sp_run(cmd, *args, **kwargs):
        t0 = _t7_tm.perf_counter()
        try:
            if isinstance(cmd, (list, tuple)) and len(cmd) >= 2:
                exe = str(cmd[0]).lower()
                cmd_t = tuple(str(x) for x in cmd)
                joined = " ".join(cmd_t).lower()

                # 1. Cache ffprobe (600s)
                if exe.endswith("ffprobe") or exe.endswith("ffprobe.exe"):
                    key = ("ffprobe", cmd_t, _t7_cmd_mtimes(cmd_t))
                    hit = _t7_store["sp"].get(key)
                    if hit and (_t7_tm.time() - hit[0]) < 600:
                        _t7_rec("ffprobe (cache)", (_t7_tm.perf_counter() - t0) * 1000, True)
                        return hit[1]
                    res = _orig_t7_sp_run(cmd, *args, **kwargs)
                    _t7_store["sp"][key] = (_t7_tm.time(), res)
                    _t7_rec("ffprobe", (_t7_tm.perf_counter() - t0) * 1000, False)
                    return res

                # 2. Cache ffmpeg phan tich audio/climax chi doc (-f null / volumedetect / astats / ebur128 / silencedetect)
                if exe.endswith("ffmpeg") or exe.endswith("ffmpeg.exe"):
                    is_readonly_probe = (
                        ("-f" in cmd_t and "null" in cmd_t)
                        or any(k in joined for k in ("volumedetect", "astats", "ebur128", "silencedetect"))
                    )
                    if is_readonly_probe:
                        key = ("ffmpeg_probe", cmd_t, _t7_cmd_mtimes(cmd_t))
                        hit = _t7_store["sp"].get(key)
                        if hit and (_t7_tm.time() - hit[0]) < 600:
                            _t7_rec("ffmpeg_analyze (cache)", (_t7_tm.perf_counter() - t0) * 1000, True)
                            return hit[1]
                        res = _orig_t7_sp_run(cmd, *args, **kwargs)
                        _t7_store["sp"][key] = (_t7_tm.time(), res)
                        _t7_rec("ffmpeg_analyze", (_t7_tm.perf_counter() - t0) * 1000, False)
                        return res

                    # 3. Bo qua cat nhac nghe thu neu file .mp3/.wav/.m4a dich da ton tai & moi hon file nguon
                    if "-ss" in cmd_t and "-t" in cmd_t:
                        out_p = _t7_Path(cmd_t[-1])
                        if out_p.suffix.lower() in (".mp3", ".wav", ".m4a") and out_p.exists() and out_p.stat().st_size > 2048:
                            in_mtimes = [m for _, m, _ in _t7_cmd_mtimes(cmd_t[:-1])]
                            if not in_mtimes or out_p.stat().st_mtime >= max(in_mtimes):
                                _t7_rec(f"ffmpeg_trim_skip:{out_p.name}", (_t7_tm.perf_counter() - t0) * 1000, True)
                                return _t7_sp.CompletedProcess(cmd, 0, stdout=b"", stderr=b"")
        except Exception:
            pass
        res = _orig_t7_sp_run(cmd, *args, **kwargs)
        lbl = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else "subprocess"
        _t7_rec(f"sp:{_t7_Path(lbl).name}", (_t7_tm.perf_counter() - t0) * 1000, False)
        return res

    _t7_fast_sp_run._t7_ultra_patched = True
    _t7_sp.run = _t7_fast_sp_run

# B. Cache chi doc (GET, khong stream) cho Facebook Graph API & GitHub API (180s) - KHONG bao gio cache POST/Upload
try:
    import requests as _t7_req
    if not getattr(_t7_req.get, "_t7_ultra_patched", False):
        _orig_t7_req_get = _t7_req.get

        def _t7_cached_req_get(url, params=None, **kwargs):
            u_str = str(url or "")
            is_meta_get = (
                any(h in u_str for h in ("graph.facebook.com", "api.github.com"))
                and not kwargs.get("stream", False)
            )
            t0 = _t7_tm.perf_counter()
            if is_meta_get:
                key = ("req_get", u_str, _t7_norm_arg(params), _t7_norm_arg(kwargs.get("headers")))
                hit = _t7_store["net"].get(key)
                if hit and (_t7_tm.time() - hit[0]) < 180:
                    _t7_rec(f"GET(cache):{u_str[:42]}", (_t7_tm.perf_counter() - t0) * 1000, True)
                    return hit[1]
                resp = _orig_t7_req_get(url, params=params, **kwargs)
                if getattr(resp, "status_code", 0) == 200:
                    _ = resp.content
                    _t7_store["net"][key] = (_t7_tm.time(), resp)
                _t7_rec(f"GET:{u_str[:42]}", (_t7_tm.perf_counter() - t0) * 1000, False)
                return resp
            resp = _orig_t7_req_get(url, params=params, **kwargs)
            _t7_rec(f"GET:{u_str[:42]}", (_t7_tm.perf_counter() - t0) * 1000, False)
            return resp

        _t7_cached_req_get._t7_ultra_patched = True
        _t7_req.get = _t7_cached_req_get
except Exception:
    pass

class _T7CachedUrlResp:
    def __init__(self, data: bytes, status: int, headers):
        self._buf = _t7_io.BytesIO(data)
        self.status = status
        self.headers = headers
    def read(self, n: int = -1):
        return self._buf.read(n)
    def getcode(self):
        return self.status
    def info(self):
        return self.headers
    def close(self):
        self._buf.close()
    def __enter__(self):
        return self
    def __exit__(self, *a):
        self.close()
        return False

if not getattr(_t7_ureq.urlopen, "_t7_ultra_patched", False):
    _orig_t7_urlopen = _t7_ureq.urlopen

    def _t7_cached_urlopen(url, data=None, *args, **kwargs):
        method = "POST" if data is not None else "GET"
        u_str = str(url.full_url if hasattr(url, "full_url") else url)
        if hasattr(url, "get_method"):
            method = str(url.get_method() or method).upper()
        t0 = _t7_tm.perf_counter()
        if method == "GET" and any(h in u_str for h in ("graph.facebook.com", "api.github.com")):
            key = ("urlopen_get", u_str)
            hit = _t7_store["net"].get(key)
            if hit and (_t7_tm.time() - hit[0]) < 180:
                _t7_rec(f"urlopen(cache):{u_str[:40]}", (_t7_tm.perf_counter() - t0) * 1000, True)
                return _T7CachedUrlResp(hit[1], hit[2], hit[3])
            with _orig_t7_urlopen(url, data=data, *args, **kwargs) as resp:
                raw = resp.read()
                st_code = getattr(resp, "status", 200)
                hdrs = getattr(resp, "headers", {})
            if st_code == 200:
                _t7_store["net"][key] = (_t7_tm.time(), raw, st_code, hdrs)
            _t7_rec(f"urlopen:{u_str[:40]}", (_t7_tm.perf_counter() - t0) * 1000, False)
            return _T7CachedUrlResp(raw, st_code, hdrs)
        resp = _orig_t7_urlopen(url, data=data, *args, **kwargs)
        _t7_rec(f"urlopen:{method}:{u_str[:36]}", (_t7_tm.perf_counter() - t0) * 1000, False)
        return resp

    _t7_cached_urlopen._t7_ultra_patched = True
    _t7_ureq.urlopen = _t7_cached_urlopen

# C. Tu dong boc cache cho cac ham tinh toan nang duoc import (khong chua st.*)
def _t7_wrap_heavy_callables(ns: dict):
    allow_kw = (
        "render_style_preview", "preview_png", "climax", "peak", "waveform",
        "duration", "probe", "list_bgm", "scan_bgm", "get_bgm", "list_presets",
        "load_presets", "get_managed_pages", "fetch_fanpages", "fetch_pages",
        "list_pages", "verify_fb_token", "check_fb_token", "get_fb_pages",
    )
    block_kw = (
        "ui", "panel", "widget", "selector", "sidebar", "upload", "publish",
        "post_", "save_", "write_", "delete_", "render_bgm", "render_quick",
        "sync_", "export", "build_video", "create_video", "remix",
    )
    for name, fn in list(ns.items()):
        if not callable(fn) or isinstance(fn, type) or getattr(fn, "_t7_fn_memo", False):
            continue
        low = name.lower()
        if not any(k in low for k in allow_kw) or any(b in low for b in block_kw):
            continue
        try:
            src = _t7_insp.getsource(fn)
            if "st." in src or "streamlit" in src:
                continue
        except Exception:
            pass

        def _make_wrapper(_fn, _nm):
            def _wrapped(*a, **kw):
                t0 = _t7_tm.perf_counter()
                key = (_nm, _t7_norm_arg(a), _t7_norm_arg(kw))
                hit = _t7_store["fn"].get(key)
                if hit and (_t7_tm.time() - hit[0]) < 300:
                    _t7_rec(f"fn(cache):{_nm}", (_t7_tm.perf_counter() - t0) * 1000, True)
                    return hit[1]
                out = _fn(*a, **kw)
                _t7_store["fn"][key] = (_t7_tm.time(), out)
                _t7_rec(f"fn:{_nm}", (_t7_tm.perf_counter() - t0) * 1000, False)
                return out
            _wrapped._t7_fn_memo = True
            return _wrapped

        ns[name] = _make_wrapper(fn, name)
# === TAB7_ULTRA_PERF_ENGINE_END ===


# _AUTO_GDRIVE_TAB_HOOK_
try:
    import streamlit as _st_gd_hook
    from pathlib import Path as _GdPath
    from studio_all_in_one.gdrive_sync import auto_sync_tab_video_to_gdrive as _auto_gd_sync
    _st_gd_hook._active_gd_tab_key = 'tab7'
    if not hasattr(_st_gd_hook, '_orig_st_video_unwrapped'):
        _st_gd_hook._orig_st_video_unwrapped = _st_gd_hook.video
    if not getattr(_st_gd_hook.video, '_gd_safe_ram_wrapped', False):
        def _wrapped_st_video_safe(data, *args, **kwargs):
            _play_data = data
            _is_path = isinstance(data, (str, _GdPath))
            if _is_path:
                _p_obj = _GdPath(str(data))
                if _p_obj.exists() and _p_obj.is_file():
                    try:
                        _play_data = _p_obj.read_bytes()
                    except Exception:
                        _play_data = data
            _tkey = getattr(_st_gd_hook, '_active_gd_tab_key', '')
            if _tkey and _is_path:
                try:
                    _auto_gd_sync(data, tab_key=_tkey, only_recent_sec=300)
                except Exception:
                    pass
            return _st_gd_hook._orig_st_video_unwrapped(_play_data, *args, **kwargs)
        _wrapped_st_video_safe._gd_safe_ram_wrapped = True
        _st_gd_hook.video = _wrapped_st_video_safe
except Exception:
    pass
# _END_AUTO_GDRIVE_TAB_HOOK_

# _HYDRATE_SECRETS_HOOK_
try:
    from studio_all_in_one.github_config_sync import hydrate_from_st_secrets as _hsec
    _hsec()
except Exception:
    pass
# _AUTO_PREFILL_DEFAULT_GSHEET_
try:
    import json as _gs_js
    from pathlib import Path as _gs_P
    _gs_mf = _gs_P("studio_all_in_one/sheets_sync_bundle/sheets_manifest.json")
    if _gs_mf.exists():
        _gs_d = _gs_js.loads(_gs_mf.read_text(encoding="utf-8"))
        _def_url = str(_gs_d.get("default_sheet_url", "")).strip()
        _def_id = str(_gs_d.get("default_sheet_id", "")).strip()
        if _def_url:
            for _sk in list(st.session_state.keys()):
                if any(w in _sk.lower() for w in ("sheet_url", "gsheet_url", "spreadsheet_url")) and not str(st.session_state.get(_sk, "")).strip():
                    st.session_state[_sk] = _def_url
            st.session_state.setdefault("default_google_sheet_url", _def_url)
            st.session_state.setdefault("default_google_sheet_id", _def_id)
except Exception:
    pass

# _GUARD_BOOL_FB7_
for _ck in ['fb7_burn_sub', 'fb7_chunk_sub', 'fb7_cover_old_sub', 'fb7_mirror', 'fb7_save_p_def', 'fb7_sharpen', 'fb7_sub_bg_on', 'fb7_sub_bold', 'fb7_sub_shadow', 'fb7_sub_upper', 'fb7_tts_chk', 'fb7_use_scene_detect', 'fb7_zoom']:
    if _ck in st.session_state and not isinstance(st.session_state[_ck], bool):
        st.session_state[_ck] = bool(st.session_state[_ck]) if isinstance(st.session_state[_ck], (int, float)) else True

from studio_all_in_one.bg_worker import run_with_smooth_progress

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from studio_all_in_one.admin_config import get_secret
from studio_all_in_one.bgm_helper import (
    BGM_MOOD_PRESETS,
    download_bgm_bytes,
    list_local_bgm,
    save_bgm_to_library,
    search_freesound_cc0,
)
from studio_all_in_one.mc_avatar_aio import get_voice_labels, synth_voice_mp3
from studio_all_in_one.preset_manager import (

    

    DEFAULT_REMIX_VALUES,
    decode_logo_bytes,
    delete_preset,
    encode_logo_bytes,
    export_preset_json,
    get_default_preset_name,
    get_preset_data,
    get_preset_history,
    get_storage_status,
    import_preset_json,
    list_presets,
    restore_preset_version,
    save_preset,
    set_default_preset_name,
)
from studio_all_in_one.video_remix_aio import (
    COLOR_PRESETS,
    RESOLUTION_PRESETS,
    REWRITE_STYLES,
    SHUFFLE_MODES,
    SUB_POS_PRESETS,
    TRANSITION_MODES,
    WM_MODES,
    extract_combined_audio_mp3,
    generate_sub_from_product_or_images,
    ai_sort_video_clips_order,
    render_style_preview_png,
    transcribe_and_rewrite_subs,
)
import studio_all_in_one.fb_reels_publisher as _fb_pub

_slugify_key = _fb_pub._slugify_key
delete_fb_job = _fb_pub.delete_fb_job
get_fb_credentials = _fb_pub.get_fb_credentials
list_fb_jobs = _fb_pub.list_fb_jobs
load_link_rules = _fb_pub.load_link_rules
load_post_history = _fb_pub.load_post_history
resolve_product_link = _fb_pub.resolve_product_link
save_link_rules = _fb_pub.save_link_rules
submit_fb_reels_job = _fb_pub.submit_fb_reels_job

upload_rule_image_to_github = getattr(_fb_pub, "upload_rule_image_to_github", lambda *a, **kw: (False, "Chưa hỗ trợ upload ảnh"))
load_pages_vault = getattr(_fb_pub, "load_pages_vault", lambda: {})
add_protected_page = getattr(_fb_pub, "add_protected_page", lambda *a, **kw: (False, "Chưa hỗ trợ thêm Fanpage"))
verify_and_get_page = getattr(_fb_pub, "verify_and_get_page", lambda *a, **kw: (False, "Không tìm thấy trang", "", ""))
remove_protected_page = getattr(_fb_pub, "remove_protected_page", lambda *a, **kw: (False, "Chưa hỗ trợ xóa"))
load_pending_draft_comments = getattr(_fb_pub, "load_pending_draft_comments", lambda: {})
check_and_flush_published_drafts = getattr(_fb_pub, "check_and_flush_published_drafts", lambda *a, **kw: [])
ensure_draft_watcher_running = getattr(_fb_pub, "ensure_draft_watcher_running", lambda: None)
pass  # set_page_config da dat tai app.py
BGM_SOURCES = ["Không dùng", "Thư mục có sẵn (bgm/)", "Tải file nhạc lên", "Tìm CC0 (Freesound API)"]
# === DEFAULT_BGM_AUTOLOAD_FB7 ===
try:
    if not st.session_state.get("_fb7_default_bgm_loaded"):
        st.session_state["_fb7_default_bgm_loaded"] = True
        _def_bgm = _load_saved_default_bgm_cfg()
        if _def_bgm:
            _d_src = str(_def_bgm.get("bgm_source") or "").strip()
            if _d_src in BGM_SOURCES:
                st.session_state["fb7_bgm_source"] = _d_src
            if _def_bgm.get("bgm_vol") is not None:
                st.session_state["fb7_bgm_vol"] = float(_def_bgm["bgm_vol"])
            _d_name = str(_def_bgm.get("bgm_local_name") or "").strip()
            if _d_name:
                st.session_state["fb7_bgm_local_name"] = _d_name
                st.session_state["fb7_bgm_repo_pick"] = _d_name
            _d_orig = str(_def_bgm.get("orig_path") or "").strip()
            _d_path = str(_def_bgm.get("confirmed_path") or "").strip()
            _d_st = float(_def_bgm.get("start_sec") or 0.0)
            _d_en = float(_def_bgm.get("end_sec") or 0.0)
            if _d_orig and Path(_d_orig).exists():
                st.session_state["_selected_bgm_file_path"] = _d_orig
                st.session_state[f"_fb7_pending_def_crop"] = (_d_st, _d_en)
            if _d_path and Path(_d_path).exists():
                st.session_state["_confirmed_bgm_path"] = _d_path
                st.session_state["_active_trimmed_bgm_path"] = _d_path
                st.session_state["_confirmed_bgm_label"] = str(_def_bgm.get("confirmed_label") or f"{_d_name} ({_d_st:.1f}s → {_d_en:.1f}s)")
except Exception:
    pass
SUB_ALIGNS = ["Giữa", "Trái", "Phải"]
SUB_ANIMS = ["Tĩnh", "Hiện dần (Fade-in)", "Nhún nhẹ (Pop)"]
WM_TYPES = ["Tắt", "Chữ (Text)", "Ảnh Logo", "Cả 2 (Logo góc dưới phải + Chữ chạy)"]

# === DEFAULT_SUDO_LOGO_INIT_START ===
try:
    from pathlib import Path as _LogoInitPath
    _def_logo_p = _LogoInitPath(__file__).resolve().parent.parent / "studio_all_in_one" / "brand_logo_sudo_clean.png"
    if _def_logo_p.exists() and _def_logo_p.stat().st_size > 100 and not st.session_state.get("fb7_wm_logo_saved_bytes"):
        st.session_state["fb7_wm_logo_saved_bytes"] = _def_logo_p.read_bytes()
    if st.session_state.pop("fb7_pending_reset_def_logo", False):
        _def_logo_rst_top = _LogoInitPath(__file__).resolve().parent.parent / "studio_all_in_one" / "brand_logo_sudo_clean.png"
        if _def_logo_rst_top.exists() and _def_logo_rst_top.stat().st_size > 100:
            st.session_state["fb7_wm_logo_saved_bytes"] = _def_logo_rst_top.read_bytes()
        st.session_state["fb7_wm_logo_w"] = 10
        st.session_state["fb7_wm_logo_opacity"] = 35
    if not st.session_state.get("fb7_wm_moving_logo_default_v2"):
        st.session_state["fb7_wm_moving_logo_default_v2"] = True
        st.session_state.setdefault("fb7_wm_mode", "Chạy xung quanh viền")
        if str(st.session_state.get("fb7_wm_mode") or "").strip().lower() in ("", "góc dưới phải", "goc duoi phai"):
            st.session_state["fb7_wm_mode"] = "Chạy xung quanh viền"
    if not st.session_state.get("fb7_wm_dual_v1_init"):
        st.session_state["fb7_wm_dual_v1_init"] = True
        st.session_state["fb7_wm_type"] = "Cả 2 (Logo góc dưới phải + Chữ chạy)"
        if not str(st.session_state.get("fb7_wm_text") or "").strip():
            st.session_state["fb7_wm_text"] = "GiaDinhSuDo"
        st.session_state["fb7_wm_logo_w"] = 10
        st.session_state["fb7_wm_logo_opacity"] = 35
        st.session_state["fb7_wm_opacity"] = 65
except Exception:
    pass
# === DEFAULT_SUDO_LOGO_INIT_END ===

REFRAME_MODES = ["crop", "blur", "card"]
v_labels = get_voice_labels()


def _safe_choice(val, options: list, fallback_idx: int = 0):
    return val if val in options else options[fallback_idx]


def _get_smooth_1pct_progress(job_id: str, real_pct: int, is_done: bool = False, is_error: bool = False) -> int:
    if is_done or is_error:
        return 100
    state_key = f"_smooth_pct_state_{job_id}"
    now = time.time()
    st_obj = st.session_state.get(state_key)
    target = max(1, min(99, int(real_pct or 1)))
    if not st_obj:
        st.session_state[state_key] = {"pct": 1, "last_ts": now}
        return 1
    cur = int(st_obj["pct"])
    elapsed = now - float(st_obj["last_ts"])
    if cur < target and elapsed >= 0.2:
        cur += 1
        st_obj["last_ts"] = now
    elif cur < 98 and elapsed >= 0.55:
        cur += 1
        st_obj["last_ts"] = now
    st_obj["pct"] = cur
    return cur


def _jb_get(jb, *keys, default=""):
    for k in keys:
        val = jb.get(k) if isinstance(jb, dict) else getattr(jb, k, None)
        if val not in (None, ""):
            return val
    return default


def _job_pct(jb) -> int:
    if isinstance(jb, dict):
        return int(jb.get("progress_pct", jb.get("progress", 0)) or 0)
    return int(getattr(jb, "progress_pct", getattr(jb, "progress", 0)) or 0)


def _format_eta_badge(jb, disp_pct: int) -> str:
    vn_tz = timezone(timedelta(hours=7))
    st_val = _jb_get(jb, "status", default="running")
    now = time.time()
    start_ts = float(_jb_get(jb, "started_ts", "created_ts", default=now) or now)
    elapsed = max(1.0, now - start_ts)

    def _fmt_mmss(sec: float) -> str:
        s = max(0, int(round(sec)))
        return f"{s // 60:02d}:{s % 60:02d}"

    if st_val == "done":
        fin_str = _jb_get(jb, "finished_at", default="")
        fin_note = f" lúc `{fin_str}`" if fin_str else ""
        return f"✅ Xong trong `{_fmt_mmss(elapsed)}`{fin_note}"
    if st_val == "error":
        return f"❌ Dừng sau `{_fmt_mmss(elapsed)}`"
    if st_val == "queued":
        return "⏳ Đang chờ lượt xử lý..."

    est_total = float(_jb_get(jb, "est_total_sec", default=60.0) or 60.0)
    pct = max(1, min(99, int(disp_pct or 1)))
    if pct >= 15:
        projected_total = elapsed / (pct / 100.0)
        blended_total = 0.45 * est_total + 0.55 * projected_total
        rem_sec = max(4.0, blended_total - elapsed)
    else:
        rem_sec = max(5.0, est_total - elapsed)

    eta_clock = (datetime.now(vn_tz) + timedelta(seconds=rem_sec)).strftime("%H:%M:%S")
    return f"⏳ Còn khoảng **`{_fmt_mmss(rem_sec)}`** *(Dự kiến xong lúc `{eta_clock}`)*"


def _apply_preset_fb7(data: dict) -> None:
    d = {**DEFAULT_REMIX_VALUES, **(data or {})}
    st.session_state["fb7_voice_pick"] = _safe_choice(d["voice_pick"], v_labels)
    st.session_state["fb7_speed_pct"] = max(-30, min(40, int(d["speed_pct"])))
    st.session_state["fb7_pitch_hz"] = max(-15, min(15, int(d["pitch_hz"])))
    st.session_state["fb7_tts_chk"] = bool(d["tts_chk"])
    st.session_state["fb7_bgm_source"] = _safe_choice(d["bgm_source"], BGM_SOURCES)
    st.session_state["fb7_bgm_vol"] = max(0.0, min(0.45, float(d["bgm_vol"])))
    st.session_state["fb7_bgm_local_name"] = str(d.get("bgm_local_name") or "")

    st.session_state["fb7_burn_sub"] = bool(d["burn_sub"])
    st.session_state["fb7_sub_pos_preset"] = _safe_choice(d["sub_pos_preset"], list(SUB_POS_PRESETS.keys()))
    st.session_state["fb7_sub_y_pct"] = max(8, min(92, int(d["sub_y_pct"])))
    st.session_state["fb7_sub_align"] = _safe_choice(d["sub_align"], SUB_ALIGNS)
    st.session_state["fb7_sub_anim"] = _safe_choice(d["sub_anim"], SUB_ANIMS)
    st.session_state["fb7_sub_font_size"] = max(20, min(64, int(d["sub_font_size"])))
    st.session_state["fb7_sub_max_w"] = max(50, min(94, int(d["sub_max_w"])))
    st.session_state["fb7_sub_line_sp"] = max(1.05, min(1.65, float(d["sub_line_sp"])))
    st.session_state["fb7_sub_stroke_w"] = max(0, min(6, int(d["sub_stroke_w"])))
    st.session_state["fb7_sub_text_color"] = str(d["sub_text_color"])
    st.session_state["fb7_sub_stroke_color"] = str(d["sub_stroke_color"])
    st.session_state["fb7_sub_bg_color"] = str(d["sub_bg_color"])
    st.session_state["fb7_sub_bg_op"] = max(0, min(100, int(d["sub_bg_op"])))
    st.session_state["fb7_sub_bg_on"] = bool(d["sub_bg_on"])
    st.session_state["fb7_sub_bg_radius"] = max(0, min(36, int(d["sub_bg_radius"])))
    st.session_state["fb7_sub_bold"] = bool(d["sub_bold"])
    st.session_state["fb7_sub_upper"] = bool(d["sub_upper"])
    st.session_state["fb7_sub_shadow"] = bool(d["sub_shadow"])
    st.session_state["fb7_chunk_sub"] = bool(d.get("chunk_sub", True))
    st.session_state["fb7_words_per_chunk"] = max(3, min(9, int(d.get("words_per_chunk", 5))))

    _loaded_wm_t = _safe_choice(d.get("wm_type"), WM_TYPES, fallback_idx=3)
    st.session_state["fb7_wm_type"] = "Cả 2 (Logo góc dưới phải + Chữ chạy)" if _loaded_wm_t == "Tắt" else _loaded_wm_t
    st.session_state["fb7_wm_mode"] = _safe_choice(d["wm_mode"], WM_MODES)
    st.session_state["fb7_wm_text"] = str(d.get("wm_text") or "GiaDinhSuDo").strip() or "GiaDinhSuDo"
    st.session_state["fb7_wm_font_sz"] = max(14, min(64, int(d["wm_font_sz"])))
    st.session_state["fb7_wm_color"] = str(d["wm_color"])
    st.session_state["fb7_wm_stroke"] = max(0, min(4, int(d["wm_stroke"])))
    st.session_state["fb7_wm_logo_w"] = max(8, min(55, int(d["wm_logo_w"])))
    st.session_state["fb7_wm_opacity"] = max(10, min(100, int(d["wm_opacity"])))
    st.session_state["fb7_wm_logo_opacity"] = max(10, min(100, int(d.get("wm_logo_opacity", 35))))
    st.session_state["fb7_wm_speed"] = max(0.3, min(3.0, float(d["wm_speed"])))
    st.session_state["fb7_wm_angle"] = max(-45, min(45, int(d["wm_angle"])))
    st.session_state["fb7_wm_margin"] = max(8, min(100, int(d["wm_margin"])))
    st.session_state["fb7_wm_x_pct"] = max(0, min(100, int(d["wm_x_pct"])))
    st.session_state["fb7_wm_y_pct"] = max(0, min(100, int(d["wm_y_pct"])))
    _dec_lg = decode_logo_bytes(str(d.get("wm_logo_b64") or ""))
    if _dec_lg:
        st.session_state["fb7_wm_logo_saved_bytes"] = _dec_lg
    else:
        st.session_state["fb7_wm_logo_saved_bytes"] = _cached_brand_logo_bytes(str(_McPath(__file__).resolve().parent.parent / "studio_all_in_one" / "brand_logo_sudo_clean.png"))
    st.session_state["fb7_reframe_mode"] = _safe_choice(d["reframe_mode"], REFRAME_MODES)
    st.session_state["fb7_fade_sec"] = max(0.0, min(0.5, float(d["fade_sec"])))
    st.session_state["fb7_mirror"] = bool(d.get("mirror", False))
    st.session_state["fb7_zoom"] = bool(d.get("zoom", True))
    st.session_state["fb7_shuffle_mode"] = _safe_choice(d.get("shuffle_mode"), SHUFFLE_MODES)
    st.session_state["fb7_use_scene_detect"] = bool(d.get("use_scene_detect", True))
    st.session_state["fb7_color_preset"] = _safe_choice(d.get("color_preset"), COLOR_PRESETS)
    st.session_state["fb7_transition_mode"] = _safe_choice(d.get("transition_mode"), TRANSITION_MODES)
    st.session_state["fb7_cover_old_sub"] = bool(d.get("cover_old_sub", False))
    st.session_state["fb7_old_sub_y_start"] = max(50, min(92, int(d.get("old_sub_y_start", 72))))
    st.session_state["fb7_old_sub_y_end"] = max(55, min(98, int(d.get("old_sub_y_end", 88))))
    st.session_state["fb7_hook_title"] = str(d.get("hook_title") or "")
    try:
        st.session_state["fb7_channel_slogan"] = str(d.get("channel_slogan", "Theo dõi Gia Đình Su Đô để có thêm nhiều deal hời"))
    except Exception:
        st.session_state["_fb7_pending_preset_payload"] = d
    st.session_state["fb7_out_res"] = _safe_choice(d.get("out_res_label"), list(RESOLUTION_PRESETS.keys()))
    st.session_state["fb7_sharpen"] = bool(d.get("sharpen", True))
    st.session_state["fb7_crop_gemini_logo"] = bool(d.get("crop_gemini_logo", False))


def _collect_current_preset_fb7(logo_bytes: bytes | None) -> dict:
    return {
        "voice_pick": st.session_state.get("fb7_voice_pick", DEFAULT_REMIX_VALUES["voice_pick"]),
        "speed_pct": int(st.session_state.get("fb7_speed_pct", 0)),
        "pitch_hz": int(st.session_state.get("fb7_pitch_hz", 0)),
        "tts_chk": bool(st.session_state.get("fb7_tts_chk", True)),
        "bgm_source": st.session_state.get("fb7_bgm_source", "Không dùng"),
        "bgm_vol": float(st.session_state.get("fb7_bgm_vol", 0.14)),
        "bgm_local_name": str(st.session_state.get("fb7_bgm_local_name") or ""),
        "burn_sub": bool(st.session_state.get("fb7_burn_sub", True)),
        "sub_pos_preset": st.session_state.get("fb7_sub_pos_preset", DEFAULT_REMIX_VALUES["sub_pos_preset"]),
        "sub_y_pct": int(st.session_state.get("fb7_sub_y_pct", 76)),
        "sub_align": st.session_state.get("fb7_sub_align", "Giữa"),
        "sub_anim": st.session_state.get("fb7_sub_anim", "Tĩnh"),
        "sub_font_size": int(st.session_state.get("fb7_sub_font_size", 36)),
        "sub_max_w": int(st.session_state.get("fb7_sub_max_w", 86)),
        "sub_line_sp": float(st.session_state.get("fb7_sub_line_sp", 1.28)),
        "sub_stroke_w": int(st.session_state.get("fb7_sub_stroke_w", 2)),
        "sub_text_color": str(st.session_state.get("fb7_sub_text_color", "#FFF59B")),
        "sub_stroke_color": str(st.session_state.get("fb7_sub_stroke_color", "#000000")),
        "sub_bg_color": str(st.session_state.get("fb7_sub_bg_color", "#0E0E12")),
        "sub_bg_op": int(st.session_state.get("fb7_sub_bg_op", 72)),
        "sub_bg_on": bool(st.session_state.get("fb7_sub_bg_on", True)),
        "sub_bg_radius": int(st.session_state.get("fb7_sub_bg_radius", 16)),
        "sub_bold": bool(st.session_state.get("fb7_sub_bold", True)),
        "sub_upper": bool(st.session_state.get("fb7_sub_upper", False)),
        "sub_shadow": bool(st.session_state.get("fb7_sub_shadow", True)),
        "chunk_sub": bool(st.session_state.get("fb7_chunk_sub", True)),
        "words_per_chunk": int(st.session_state.get("fb7_words_per_chunk", 5)),
        "wm_type": st.session_state.get("fb7_wm_type", "Ảnh Logo"),
        "wm_mode": st.session_state.get("fb7_wm_mode", "Chạy xung quanh viền"),
        "wm_text": str(st.session_state.get("fb7_wm_text", "@tenkenh_cua_ban")),
        "wm_font_sz": int(st.session_state.get("fb7_wm_font_sz", 26)),
        "wm_color": str(st.session_state.get("fb7_wm_color", "#FFFFFF")),
        "wm_stroke": int(st.session_state.get("fb7_wm_stroke", 1)),
        "wm_logo_w": int(st.session_state.get("fb7_wm_logo_w", 22)),
        "wm_opacity": int(st.session_state.get("fb7_wm_opacity", 65)),
        "wm_logo_opacity": int(st.session_state.get("fb7_wm_logo_opacity", 35)),
        "wm_speed": float(st.session_state.get("fb7_wm_speed", 1.0)),
        "wm_angle": int(st.session_state.get("fb7_wm_angle", 0)),
        "wm_margin": int(st.session_state.get("fb7_wm_margin", 24)),
        "wm_x_pct": int(st.session_state.get("fb7_wm_x_pct", 50)),
        "wm_y_pct": int(st.session_state.get("fb7_wm_y_pct", 12)),
        "wm_logo_b64": encode_logo_bytes(logo_bytes),
        "reframe_mode": st.session_state.get("fb7_reframe_mode", "crop"),
        "fade_sec": float(st.session_state.get("fb7_fade_sec", 0.25)),
        "shuffle": st.session_state.get("fb7_shuffle_mode", SHUFFLE_MODES[0]) != "Giữ nguyên thứ tự",
        "mirror": bool(st.session_state.get("fb7_mirror", False)),
        "grade": st.session_state.get("fb7_color_preset", COLOR_PRESETS[0]) != "Giữ màu gốc",
        "zoom": bool(st.session_state.get("fb7_zoom", True)),
        "shuffle_mode": st.session_state.get("fb7_shuffle_mode", SHUFFLE_MODES[0]),
        "use_scene_detect": bool(st.session_state.get("fb7_use_scene_detect", True)),
        "color_preset": st.session_state.get("fb7_color_preset", COLOR_PRESETS[0]),
        "transition_mode": st.session_state.get("fb7_transition_mode", TRANSITION_MODES[0]),
        "cover_old_sub": bool(st.session_state.get("fb7_cover_old_sub", False)),
        "old_sub_y_start": int(st.session_state.get("fb7_old_sub_y_start", 72)),
        "old_sub_y_end": int(st.session_state.get("fb7_old_sub_y_end", 88)),
        "hook_title": str(st.session_state.get("fb7_hook_title") or ""),
        "channel_slogan": str(st.session_state.get("fb7_channel_slogan", "")),
        "out_res_label": st.session_state.get("fb7_out_res", "1080p Full HD (1080×1920 — Nét cao)"),
        "sharpen": bool(st.session_state.get("fb7_sharpen", True)),
        "crop_gemini_logo": bool(st.session_state.get("fb7_crop_gemini_logo", False)),
    }


def _on_sub_pos_change_fb7() -> None:
    chosen = st.session_state.get("fb7_sub_pos_preset", "")
    y_val = SUB_POS_PRESETS.get(chosen, -1)
    if y_val >= 0:
        st.session_state["fb7_sub_y_pct"] = int(y_val)


def _set_url_preset_fb7(name: str) -> None:
    try:
        if name:
            st.query_params["preset"] = name
        elif "preset" in st.query_params:
            del st.query_params["preset"]
    except Exception:
        pass


# Ap dung preset dang cho (tu nut Khoi phuc phien ban cu / Nap mau) truoc khi khoi tao widget
if "_fb7_pending_preset_payload" in st.session_state:
    _pending_data = st.session_state.pop("_fb7_pending_preset_payload")
    if isinstance(_pending_data, dict):
        _apply_preset_fb7(_pending_data)

# Khoi tao state 1 lan moi phien: uu tien ?preset= tren URL -> preset mac dinh -> mac dinh goc
if not st.session_state.get("fb7_state_inited", False):
    url_preset = ""
    try:
        qp = st.query_params.get("preset", "")
        url_preset = qp[0] if isinstance(qp, list) else str(qp or "")
    except Exception:
        url_preset = ""

    boot_name = ""
    boot_data = None
    if url_preset:
        boot_data = get_preset_data(url_preset)
        if boot_data is not None:
            boot_name = url_preset
    if boot_data is None:
        def_name = get_default_preset_name()
        if def_name:
            boot_data = get_preset_data(def_name)
            if boot_data is not None:
                boot_name = def_name

    _apply_preset_fb7(boot_data or DEFAULT_REMIX_VALUES)
    st.session_state["fb7_active_preset"] = boot_name
    st.session_state["fb7_state_inited"] = True

ensure_draft_watcher_running()
import time as _dr_tm
if (_dr_tm.time() - float(st.session_state.get("_fb7_last_draft_poll_ts", 0.0))) >= 90.0:
    st.session_state["_fb7_last_draft_poll_ts"] = _dr_tm.time()
    _auto_flushed_logs = check_and_flush_published_drafts()
else:
    _auto_flushed_logs = []
for _lg in _auto_flushed_logs:
    st.toast(_lg, icon="💬")

with st.sidebar:
    st.subheader("⚙️ Trạng thái hệ thống")
    _srv_gem = get_secret("GEMINI_API_KEY")
    _srv_fs = get_secret("FREESOUND_API_KEY")
    st.write("✅ **Gemini AI:** Sẵn sàng" if _srv_gem else "⚠️ **Gemini AI:** Chưa cấu hình")
    st.write("✅ **Freesound BGM:** Sẵn sàng" if _srv_fs else "ℹ️ **Freesound BGM:** Chưa cấu hình (tuỳ chọn — nhập key bên dưới hoặc tại Admin Cấu Hình)")
    with st.expander("Dùng key cá nhân (tuỳ chọn)", expanded=False):
        _user_gem = st.text_input("Gemini API Key riêng", value="", type="password", key="p7_user_gem").strip()
        _user_fs = st.text_input("Freesound API Key riêng", value="", type="password", key="p7_user_fs").strip()
    gem_key = _user_gem or _srv_gem
    fs_key = _user_fs or _srv_fs

# === TAB7_ULTRA_PERF_WRAP_CALL_START ===
try:
    _t7_wrap_heavy_callables(globals())
except Exception:
    pass
# === TAB7_ULTRA_PERF_WRAP_CALL_END ===

st.title("📲 Auto Remix & Đăng Facebook Reels + Gắn Link")

# _GDRIVE_PRO_SYNC_PANEL_ (Da gon de tang toc Tab 7 - tu dong day Drive khi xuat video)

st.caption(
    "Quy trình khép kín chuẩn Tab 6: Remix video 9:16 → AI viết sub độc quyền & slogan kênh → "
    "Đầy đủ tùy biến Sub / Giọng đọc / Watermark / BGM → Tự động đăng Fanpage Reels & bình luận gắn link."
)

# --- TRANG THAI KET NOI FACEBOOK GRAPH API ---
fb_page_id_cfg, fb_token_cfg = get_fb_credentials()
if fb_page_id_cfg and fb_token_cfg:
    st.success("🔒 Đã kết nối Fanpage Facebook bảo mật qua Server (Sẵn sàng tự động đăng Reels & gắn link)")
else:
    st.warning("⚠️ Server chưa cấu hình khóa kết nối Fanpage mặc định. Bạn vẫn có thể chọn Fanpage PIN cá nhân hoặc dùng chế độ dựng & tải video.")

# --- BANG HANG DOI CHAY NGAM TREN SERVER ---
_fb_jobs = list_fb_jobs()
if _fb_jobs:
    with st.container(border=True):
        jh1, jh2 = st.columns([3.0, 1.0])
        jh1.markdown("**📡 Hàng đợi dựng & đăng Facebook Reels chạy ngầm (thoát tab điện thoại quay lại vẫn nhận kết quả)**")
        if jh2.button("🔄 Cập nhật tiến độ", key="fb7_refresh_jobs", use_container_width=True):
            st.rerun()

        for jb in _fb_jobs[:8]:
            c1, c2, c3 = st.columns([2.5, 1.2, 0.8])
            _top_st = _jb_get(jb, "status", default="running")
            _top_jid = _jb_get(jb, "job_id", "id", default="")
            _top_pct = _get_smooth_1pct_progress(_top_jid, _job_pct(jb), is_done=(_top_st == "done"), is_error=(_top_st == "error"))
            _top_eta = _format_eta_badge(jb, _top_pct)
            ic = {"queued": "⏳", "running": "⚙️", "done": "✅", "error": "❌"}.get(_top_st, "•")
            c1.markdown(
                f"{ic} **{_jb_get(jb, 'title', default='Reels Video')}** (`{jb.created_at}`) | **{_top_pct}%** | {_top_eta}  \n"
                f""
                f"↳ Link: `{_jb_get(jb, 'matched_rule', 'matched_rule_label', 'rule_name', default='Tự động')}` — {jb.stage}"
            )
            if _top_st in ("queued", "running"):
                c1.progress(max(1, min(99, int(_top_pct))) / 100.0)
            elif _top_st == "error" and _jb_get(jb, "error", "error_msg", default=""):
                c1.error(_jb_get(jb, "error", "error_msg", default="")[:260])
            elif _top_st == "done":
                if jb.reel_url:
                    c1.markdown(f"🔗 **Link Reels đã đăng:** {jb.reel_url} ({jb.comment_note})")
                if jb.product_url:
                    c1.caption(f"🛒 Link sản phẩm gắn kèm: {jb.product_url}")

            if _top_st == "done" and jb.out_mp4 and Path(jb.out_mp4).exists():
                c2.download_button(
                    "⬇️ Tải MP4",
                    data=Path(jb.out_mp4).read_bytes(),
                    file_name=(Path(_out_f).name if ("_out_f" in locals() and _out_f and Path(_out_f).exists()) else (Path(jb.out_mp4).name if (getattr(jb, "out_mp4", "") and Path(jb.out_mp4).exists()) else f"{_master_prod_stem()}.mp4")),
                    mime="video/mp4",
                    key=f"fb7_dl_{_top_jid}",
                    use_container_width=True,
                )
            if _top_st in ("done", "error"):
                if c3.button("🗑️ Xóa", key=f"fb7_del_{_top_jid}", use_container_width=True):
                    delete_fb_job(_top_jid)
                    st.rerun()

# --- KHO LINK THEO TEN THU MUC / TU KHOA ---
rules_data = load_link_rules()
with st.expander("🗂️ Kho Link sản phẩm theo Tên Thư Mục / Tên File (Lưu vĩnh viễn trên GitHub)", expanded=False):
    st.caption(
        "Đặt mã thư mục / từ khóa (VD: `noi_chien`, `sua_rua_mat`, `ao_chong_nang`). "
        "Khi bạn nhập tên thư mục hoặc tải file video có tên chứa từ khóa đó, hệ thống tự lấy đúng link tương ứng."
    )
    rk1, rk2, rk3, rk4 = st.columns([1.0, 1.2, 1.6, 1.5])
    new_rule_key = rk1.text_input("Mã thư mục / từ khóa", placeholder="VD: noi_chien", key="fb7_rk_key")
    new_rule_lbl = rk2.text_input("Tên gợi nhớ sản phẩm", placeholder="VD: Nồi chiên không dầu 6L", key="fb7_rk_lbl")
    new_rule_url = rk3.text_input("Link Affiliate / Sản phẩm", placeholder="https://s.shopee.vn/...", key="fb7_rk_url")
    new_rule_pref = rk4.text_input(
        "Câu dẫn bình luận gắn link",
        value="(Tự động random câu dẫn mỗi bài)",
        key="fb7_rk_pref",
    )
    new_rule_img = st.file_uploader(
        "🖼️ Ảnh sản phẩm đính kèm bình luận (lưu cố định theo mã thư mục này)",
        type=["jpg", "jpeg", "png", "webp"],
        key="fb7_rk_img",
    )
    rb_save, rb_del = st.columns([1.2, 1.0])
    if rb_save.button("💾 Lưu / Cập nhật quy tắc link & ảnh", use_container_width=True):
        slug = _slugify_key(new_rule_key)
        if not slug or (not new_rule_url.strip() and new_rule_img is None):
            st.warning("Vui lòng nhập Mã thư mục/từ khóa và Link sản phẩm (hoặc ảnh đính kèm).")
        else:
            old_img_ref = str((rules_data.get(slug) or {}).get("image_ref") or "")
            img_ref_saved = old_img_ref
            if new_rule_img is not None:
                ok_img, res_img = upload_rule_image_to_github(slug, new_rule_img.name, new_rule_img.getvalue())
                if ok_img:
                    img_ref_saved = res_img
                else:
                    st.warning(f"Chưa lưu được ảnh lên GitHub: {res_img}")
            rules_data[slug] = {
                "label": new_rule_lbl.strip() or slug,
                "url": new_rule_url.strip(),
                "comment_prefix": new_rule_pref.strip() or "(Tự động random câu dẫn mỗi bài)",
                "image_ref": img_ref_saved,
            }
            ok, msg = save_link_rules(rules_data)
            (st.success if ok else st.warning)(msg)
            st.rerun()

    existing_keys = [k for k in rules_data.keys() if k != "default"]
    if existing_keys:
        del_pick = rb_del.selectbox("Chọn mã để xóa", ["(Chọn mã)"] + existing_keys, key="fb7_rk_del_pick")
        if del_pick != "(Chọn mã)" and st.button("🗑️ Xóa mã đã chọn", key="fb7_rk_del_btn"):
            rules_data.pop(del_pick, None)
            save_link_rules(rules_data)
            st.rerun()

    st.markdown("**Danh sách quy tắc link hiện có:**")
    for k, info in rules_data.items():
        st.markdown(f"- `{k}` (**{info.get('label', k)}**): `{info.get('url') or '(chưa đặt link)'}` | Ảnh: `{'✅ Có ảnh' if info.get('image_ref') else 'Không'}` — _{info.get('comment_prefix', '')}_")

# --- BUOC 1: TAI VIDEO & KHOP LINK SAN PHAM ---
st.markdown("### 1️⃣ Tải video nguồn, AI viết sub & Khớp link sản phẩm")
up1, up2 = st.columns([1.6, 1.2])
uploaded = up1.file_uploader(
    "Tải lên 1 hoặc nhiều video gốc (.mp4, .mov, .webm, .mkv)",
    type=["mp4", "mov", "mkv", "avi", "webm"],
    accept_multiple_files=True,
    key="fb7_uploader",
)

folder_options = ["(Tự dò theo tên file video)"] + [k for k in rules_data.keys() if k != "default"]
picked_folder_rule = up2.selectbox(
    "Chọn Thư mục / Mã sản phẩm để gắn link",
    folder_options,
    key="fb7_folder_pick",
)
manual_link_url = up2.text_input(
    "Hoặc dán trực tiếp Link sản phẩm cho video này (ưu tiên cao nhất)",
    placeholder="https://s.shopee.vn/...",
    key="fb7_manual_url",
)
manual_cmt_img = up2.file_uploader(
    "🖼️ Ảnh đính kèm bình luận (tùy chọn — ghi đè ảnh mặc định của thư mục)",
    type=["jpg", "jpeg", "png", "webp"],
    key="fb7_manual_cmt_img",
)

up_names = [f.name for f in uploaded] if uploaded else []
folder_tag_val = "" if picked_folder_rule == "(Tự dò theo tên file video)" else picked_folder_rule
matched_rule_lbl, resolved_url, resolved_comment, resolved_img_ref = resolve_product_link(
    rules=rules_data,
    folder_or_key=folder_tag_val,
    filenames=up_names,
    manual_url=manual_link_url,
)
has_any_cmt_img = bool(manual_cmt_img is not None or resolved_img_ref)
if resolved_url or has_any_cmt_img:
    img_badge = " + 🖼️ Đính kèm ảnh sản phẩm" if has_any_cmt_img else ""
    st.info(f"🎲 **Bình luận tự động dưới Reels (Random mỗi lần đăng){img_badge}:** `{resolved_comment}` *(Khớp theo: {matched_rule_lbl})*")
else:
    st.caption("ℹ️ Chưa khớp link/ảnh sản phẩm nào — video vẫn sẽ được đăng lên Reels nếu bật đăng tự động.")

c_ai1, c_ai2, c_ai3, c_ai4 = st.columns([1.1, 0.9, 1.5, 1.1])
num_segs = int(c_ai1.slider("Số phân đoạn cắt ghép", min_value=2, max_value=8, value=4, step=1, key="fb7_num_segs"))
target_dur = int(c_ai2.number_input("Thời lượng khi tắt TTS (s)", min_value=6, max_value=90, value=18, step=1, key="fb7_target_dur"))
style_pick = c_ai3.selectbox("Phong cách viết lại sub & caption", REWRITE_STYLES, key="fb7_style")
similarity_pct = int(
    c_ai4.slider(
        "Độ giống sub gốc (%)",
        min_value=30,
        max_value=90,
        value=60,
        step=5,
        key="fb7_sim_pct",
    )
)

en1, en2 = st.columns([1.2, 1.3])
extra_note = en1.text_input(
    "Ghi chú thêm cho AI (tuỳ chọn)",
    placeholder="VD: Nhấn mạnh freeship, chất liệu dày dặn...",
    key="fb7_extra_note",
)
channel_slogan = en2.text_input(
    "Câu Slogan / CTA kênh chốt cuối video (AI tự biến tấu mỗi video)",
    key="fb7_channel_slogan",
)

if "fb7_subs" not in st.session_state:
    st.session_state["fb7_subs"] = [""] * num_segs
if "fb7_caption" not in st.session_state:
    st.session_state["fb7_caption"] = ""

with st.expander("🛍️ Video không tiếng? Tạo Sub & Giọng đọc từ Tên / Ảnh / Câu gợi ý sản phẩm", expanded=False):
    _pc1, _pc2 = st.columns([1.6, 1.0])
    _prod_brief = _pc1.text_area(
        "Tên sản phẩm, công dụng hoặc các câu bạn muốn có trong sub",
        placeholder="VD: Máy xay sinh tố cầm tay mini 6 lưỡi, xay đá nhuyễn mịn trong 15 giây, pin sạc Type-C mang đi làm cực tiện...",
        height=92,
        key="fb7_prod_brief_input",
    )
    _prod_imgs = _pc2.file_uploader(
        "Ảnh sản phẩm (tuỳ chọn, tối đa 3 ảnh)",
        type=["jpg", "jpeg", "png", "webp"],
        accept_multiple_files=True,
        key="fb7_prod_imgs_up",
    )
    if st.button("🪄 Tạo Sub từ Tên / Ảnh Sản Phẩm (Tự bật lồng tiếng AI)", key="fb7_prod_sub_btn", type="primary", use_container_width=True):
        if not gem_key:
            st.error("Thiếu GEMINI_API_KEY trong cấu hình Admin.")
        elif not (_prod_brief or "").strip() and not _prod_imgs:
            st.warning("Vui lòng nhập tên/mô tả sản phẩm hoặc tải lên ít nhất 1 ảnh sản phẩm.")
        else:
            _img_payload = [(f.getvalue(), f.type or "image/jpeg") for f in (_prod_imgs or [])[:3]]
            _n_seg_val = int(st.session_state.get("fb7_num_segs", 4))
            _p_res = run_with_smooth_progress(
                generate_sub_from_product_or_images,
                gem_key,
                product_brief=((_prod_brief or "").strip() + (chr(10) + "Ghi chú form kênh: " + str(locals().get("extra_note") or "").strip() if str(locals().get("extra_note") or "").strip() else "")),
                image_bytes_list=_img_payload,
                style=locals().get("style_pick", "Review chân thật, cuốn hút"),
                num_segments=_n_seg_val,
                channel_slogan=str(locals().get("channel_slogan") or st.session_state.get("rmx_channel_slogan") or st.session_state.get("fb7_channel_slogan") or "").strip(),
                label="Đang phân tích sản phẩm / hình ảnh & viết kịch bản sub...",
                est_sec=14.0,
            )
            st.session_state["fb7_keep_orig_voice"] = False
            _new_segs = _p_res.get("segments", [])
            st.session_state["fb7_segments"] = _new_segs
            for _si, _stxt in enumerate(_new_segs):
                st.session_state[f"fb7_seg_{_si}"] = _stxt
            if _p_res.get("caption"):
                st.session_state["fb7_caption"] = _p_res["caption"]
            if _p_res.get("hook_title"):
                st.session_state["fb7_hook_title"] = _p_res["hook_title"]
            if _p_res.get("_error"):
                st.error(f"Lỗi Gemini API: {_p_res['_error']}")
                st.stop()
            st.toast("Đã tạo sub từ sản phẩm & bật lồng tiếng AI!", icon="🛍️")
            st.rerun()

if st.button("✨ Tạo trước Sub & Caption bằng AI (Hoặc bỏ qua để chạy ngầm tự động)", disabled=not uploaded, key="fb7_gen_ai"):
    if not gem_key:
        st.error("Chưa cấu hình GEMINI_API_KEY trong Secrets.")
    else:
        with st.spinner("Đang nghe âm thanh gốc & viết kịch bản mới..."):
            with tempfile.TemporaryDirectory(prefix="fb7_pre_") as td:
                tmp = Path(td)
                paths = []
                for idx, uf in enumerate(uploaded):
                    p = tmp / f"in_{idx}{Path(uf.name).suffix or '.mp4'}"
                    p.write_bytes(uf.getvalue())
                    paths.append(p)
                aud = extract_combined_audio_mp3(paths, tmp / "aud.mp3", max_sec=90)
                st.rerun()
                prev_hist = st.session_state.get("fb7_sub_history", [])
                res = transcribe_and_rewrite_subs(
                    audio_mp3=aud,
                    gemini_api_key=gem_key,
                    rewrite_style=style_pick,
                    num_segments=num_segs,
                    extra_note=extra_note,
                    similarity_pct=similarity_pct,
                    previous_subs=prev_hist,
                    channel_slogan=channel_slogan,
                )
                if not str(res.get("source", "")).startswith("Fallback") and res.get("subs"):
                    st.session_state["fb7_sub_history"] = (prev_hist + [res["subs"]])[-3:]
                st.session_state["fb7_subs"] = res["subs"]
                st.session_state["fb7_caption"] = res["caption"]
                for i, s_txt in enumerate(res["subs"]):
                    st.session_state[f"fb7_sub_box_{i}"] = s_txt
                st.success(f"Đã tạo kịch bản ({res['source']})")

caption_edit = st.text_area(
    "Caption đăng Facebook Reels (để trống nếu muốn luồng chạy ngầm tự tạo)",
    value=st.session_state.get("fb7_caption", ""),
    height=75,
    key="fb7_caption_box",
)
st.session_state["fb7_caption"] = caption_edit

edited_subs: list[str] = []
cols_sub = st.columns(2)
# _SYNC_PROD_SEGS_HOOK_FB7_
_pending_p_segs = st.session_state.pop("fb7_pending_prod_segs", None)
if isinstance(_pending_p_segs, list) and len(_pending_p_segs) > 0:
    if isinstance(st.session_state.get("fb7_active_preset"), list):
        _old_l = st.session_state["fb7_active_preset"]
        _new_l = []
        for _ii, _st in enumerate(_pending_p_segs):
            if _ii < len(_old_l) and isinstance(_old_l[_ii], dict):
                _d = dict(_old_l[_ii])
                for _f in ("sub", "text", "script", "voice_text", "content", "vi"):
                    if _f in _d: _d[_f] = _st
                _d.setdefault("sub", _st)
                _new_l.append(_d)
            else:
                _new_l.append(_st)
        st.session_state["fb7_active_preset"] = _new_l
    else:
        st.session_state["fb7_active_preset"] = list(_pending_p_segs)
    if isinstance(st.session_state.get("fb7_caption"), list):
        _old_l = st.session_state["fb7_caption"]
        _new_l = []
        for _ii, _st in enumerate(_pending_p_segs):
            if _ii < len(_old_l) and isinstance(_old_l[_ii], dict):
                _d = dict(_old_l[_ii])
                for _f in ("sub", "text", "script", "voice_text", "content", "vi"):
                    if _f in _d: _d[_f] = _st
                _d.setdefault("sub", _st)
                _new_l.append(_d)
            else:
                _new_l.append(_st)
        st.session_state["fb7_caption"] = _new_l
    else:
        st.session_state["fb7_caption"] = list(_pending_p_segs)
    if isinstance(st.session_state.get("fb7_subs"), list):
        _old_l = st.session_state["fb7_subs"]
        _new_l = []
        for _ii, _st in enumerate(_pending_p_segs):
            if _ii < len(_old_l) and isinstance(_old_l[_ii], dict):
                _d = dict(_old_l[_ii])
                for _f in ("sub", "text", "script", "voice_text", "content", "vi"):
                    if _f in _d: _d[_f] = _st
                _d.setdefault("sub", _st)
                _new_l.append(_d)
            else:
                _new_l.append(_st)
        st.session_state["fb7_subs"] = _new_l
    else:
        st.session_state["fb7_subs"] = list(_pending_p_segs)
# _END_SYNC_PROD_SEGS_HOOK_
for i in range(num_segs):
    k_box = f"fb7_sub_box_{i}"
    if k_box not in st.session_state:
        cur_list = st.session_state.get("fb7_subs", [])
        st.session_state[k_box] = cur_list[i] if i < len(cur_list) else ""
    edited_subs.append(cols_sub[i % 2].text_input(f"Sub phân đoạn {i + 1}", key=k_box))

# --- BUOC 2: TUY BIEN DAY DU GIONG HET TAB 6 (PRESET + 4 TABS + PREVIEW 9:16) ---
st.markdown("---")
st.markdown("### 2️⃣ Tùy biến đầy đủ (Giọng đọc • Nhạc nền • Sub • Watermark • Hình ảnh)")

all_presets = list_presets()
default_p_name = get_default_preset_name()
active_p_name = st.session_state.get("fb7_active_preset", "")

with st.container(border=True):
    st.markdown("**🔖 Mẫu tùy biến đã lưu (Preset — dùng chung với tab Remix Video AI)**")
    _is_cloud, _st_msg = get_storage_status()
    st.caption(_st_msg)
    p_names = sorted(all_presets.keys(), key=lambda s: s.lower())
    pc1, pc2, pc3, pc4 = st.columns([3, 1, 1, 1])

    def _fmt_preset_fb7(name: str) -> str:
        meta = all_presets.get(name) or {}
        star = "⭐ " if name == default_p_name else ""
        owner = f" • {meta['owner']}" if meta.get("owner") else ""
        upd = f" ({meta['updated_at']})" if meta.get("updated_at") else ""
        return f"{star}{name}{owner}{upd}"

    if p_names:
        init_idx = p_names.index(active_p_name) if active_p_name in p_names else 0
        picked_preset = pc1.selectbox(
            "Chọn mẫu có sẵn",
            p_names,
            index=init_idx,
            format_func=_fmt_preset_fb7,
            label_visibility="collapsed",
            key="fb7_preset_pick",
        )
        if pc2.button("📥 Nạp mẫu", use_container_width=True, key="fb7_load_preset"):
            pdata = get_preset_data(picked_preset)
            if pdata is not None:
                _apply_preset_fb7(pdata)
                st.session_state["fb7_active_preset"] = picked_preset
                _set_url_preset_fb7(picked_preset)
                st.toast(f"Đã nạp mẫu: {picked_preset}", icon="✅")
                st.rerun()
        if pc3.button("⭐ Mặc định", use_container_width=True, key="fb7_def_preset"):
            set_default_preset_name(picked_preset)
            st.toast(f"Đã đặt '{picked_preset}' làm mặc định!", icon="⭐")
            st.rerun()
        if pc4.button("🗑️ Xóa", use_container_width=True, key="fb7_del_preset"):
            if delete_preset(picked_preset):
                if st.session_state.get("fb7_active_preset") == picked_preset:
                    st.session_state["fb7_active_preset"] = ""
                    _set_url_preset_fb7("")
                st.toast(f"Đã xóa mẫu: {picked_preset}", icon="🗑️")
                st.rerun()
    else:
        pc1.info("Chưa có mẫu nào được lưu. Chỉnh thông số bên dưới rồi bấm **💾 Lưu mẫu tùy biến**.")

    if active_p_name and active_p_name in all_presets:
        st.caption(f"Đang dùng mẫu: **{active_p_name}**")
        _hist = get_preset_history(active_p_name)
        if _hist:
            with st.expander(f"🕒 Khôi phục phiên bản cũ của '{active_p_name}' ({len(_hist)} bản)", expanded=False):
                _h_idx = st.selectbox(
                    "Chọn bản cũ",
                    list(range(len(_hist))),
                    format_func=lambda i: f"Bản #{i + 1} – {_hist[i].get('updated_at', '?')} ({_hist[i].get('owner') or 'ẩn danh'})",
                    key="fb7_hist_pick",
                )
                if st.button("↩️ Khôi phục bản này", use_container_width=True, key="fb7_hist_restore"):
                    if restore_preset_version(active_p_name, int(_h_idx)):
                        st.session_state["_fb7_pending_preset_payload"] = get_preset_data(active_p_name) or DEFAULT_REMIX_VALUES
                        st.toast("Đã khôi phục phiên bản cũ!", icon="↩️")
                        st.rerun()

t_voice, t_sub, t_wm, t_vid = st.tabs([
    "🎙️ Giọng đọc & Nhạc nền",
    "💬 Tùy biến Sub",
    "🏷️ Watermark (Chạy / Cố định)",
    "🎞️ Biến đổi hình ảnh",
])

with t_voice:
    vc1, vc2, vc3 = st.columns([2.2, 1, 1])
    voice_pick = vc1.selectbox("Chọn giọng đọc (16+ preset)", v_labels, key="fb7_voice_pick")
    speed_pct = int(vc2.slider("Tốc độ thêm (%)", min_value=-30, max_value=40, step=5, key="fb7_speed_pct"))
    pitch_hz = int(vc3.slider("Cao độ thêm (Hz)", min_value=-15, max_value=15, step=1, key="fb7_pitch_hz"))

    tts_chk = st.checkbox("Thay bằng giọng đọc TTS theo sub mới (tự khớp 1–1 độ dài cảnh)", key="fb7_tts_chk")
    pv1, pv2 = st.columns([3, 1])
    preview_txt = pv1.text_input("Câu nghe thử giọng", value="Xin chào các bạn, hôm nay mình chia sẻ mẹo cực hay này nhé!", key="fb7_pv_txt")
    if pv2.button("🔊 Nghe thử", use_container_width=True, key="fb7_pv_voice_btn"):
        try:
            with st.spinner("Đang tạo giọng mẫu..."):
                st.session_state["fb7_voice_preview"] = synth_voice_mp3(
                    preview_txt, voice_label=voice_pick, speed_pct=speed_pct, pitch_hz=pitch_hz
                )
        except Exception as e:
            st.error(f"Lỗi nghe thử: {e}")
    if st.session_state.get("fb7_voice_preview"):
        st.audio(st.session_state["fb7_voice_preview"], format="audio/mp3")

    st.markdown("---")
    st.markdown("**🎵 Nhạc nền BGM (không bản quyền)**")
    bm1, bm2 = st.columns([2, 1])
    bgm_source = bm1.radio("Nguồn nhạc nền", BGM_SOURCES, horizontal=True, key="fb7_bgm_source")
    if "Thư mục có sẵn" in str(locals().get("_bgm_src_mode") or locals().get("bgm_source") or "Thư mục có sẵn (bgm/)"):
        _bgm_dir_p = Path("studio_all_in_one/bgm")
        _bgm_map = {}
        for _bd in (Path("assets/bgm_drops"), _bgm_dir_p):
            if _bd.exists():
                for _bp in _bd.glob("*.*"):
                    if _bp.is_file() and _bp.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg") and _bp.stat().st_size > 1000:
                        _bgm_map.setdefault(_bp.name, _bp)
        _bgm_files = sorted(_bgm_map.values(), key=lambda x: x.stat().st_mtime, reverse=True)
        _bgm_opts = [p.name for p in _bgm_files]
        if _bgm_opts:
            _prev_b = st.session_state.get("_selected_bgm_track_name", _bgm_opts[0])
            _def_i = _bgm_opts.index(_prev_b) if _prev_b in _bgm_opts else 0
            _picked_bgm = st.selectbox(
                "🎶 Chọn bài nhạc trong kho (gõ tên để tìm nhanh):",
                options=_bgm_opts,
                index=_def_i,
                key="_bgm_section_single_picker",
            )
            st.session_state["_selected_bgm_track_name"] = _picked_bgm
            _bgm_f = _bgm_map.get(_picked_bgm, _bgm_dir_p / _picked_bgm)
            st.session_state["_selected_bgm_file_path"] = str(_bgm_f)
    
            import hashlib as _hl_b, subprocess as _sp_b
            _uid_b = _hl_b.md5(str(_bgm_f.resolve()).encode()).hexdigest()[:10]
            _dur_k = f"_bgm_sec_dur_{_uid_b}"
            _rng_k = f"_bgm_sec_rng_{_uid_b}"
    
            if _dur_k not in st.session_state:
                _d_sec = 60.0
                try:
                    _pr = _sp_b.run(
                        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(_bgm_f)],
                        capture_output=True, text=True, timeout=8,
                    )
                    if _pr.stdout.strip():
                        _d_sec = max(5.0, float(_pr.stdout.strip()))
                except Exception:
                    pass
                st.session_state[_dur_k] = round(_d_sec, 1)
    
            _tot_sec = float(st.session_state[_dur_k])
            if _rng_k not in st.session_state:
                st.session_state[_rng_k] = (0.0, min(60.0, _tot_sec))
    
            _col_a, _col_b = st.columns([2.2, 1.3])
            with _col_a:
                st.caption(f"🎵 Bài đang chọn: **{_bgm_f.name}** *(Tổng: {int(_tot_sec)}s)*")
            with _col_b:
                if st.button("🔥 Tự tìm đoạn cao trào", key=f"_btn_climax_{_uid_b}", use_container_width=True):
                    _cs, _ce, _cdur = _detect_bgm_climax_window(_bgm_f, window_sec=28.0)
                    st.session_state[f"_pending_crop_range_{_uid_b}"] = (float(_cs), float(_ce))
                    st.session_state[f"_climax_msg_{_uid_b}"] = f"🔥 Đã bắt trúng đoạn cao trào: **{_cs:.1f}s → {_ce:.1f}s** (Tổng bài: {_cdur:.0f}s)"
                    st.rerun()
    
            _cs, _ce = st.session_state[_rng_k]
            _cs = max(0.0, min(float(_cs), max(0.0, _tot_sec - 1.0)))
            _ce = max(_cs + 1.0, min(float(_ce), _tot_sec))
    
            _pend_cr = st.session_state.pop(f"_pending_crop_range_{_uid_b}", None)
            if _pend_cr is None:
                _pend_cr = st.session_state.pop(f"_fb7_pending_def_crop", None)
            if isinstance(_pend_cr, (tuple, list)) and len(_pend_cr) == 2:
                _cr_max = float(_tot_sec)
                _p_s = min(round(max(0.0, float(_pend_cr[0])), 1), max(0.0, _cr_max - 1.0))
                _p_e = min(_cr_max, max(_p_s + 0.5, round(float(_pend_cr[1]), 1)))
                if _p_e > _cr_max:
                    _p_e = _cr_max
                if _p_s >= _p_e:
                    _p_s = max(0.0, _p_e - 1.0)
                st.session_state[f'_sld_sec_{_uid_b}'] = (float(_p_s), float(_p_e))
            _climax_banner = st.session_state.pop(f"_climax_msg_{_uid_b}", "")
            if _climax_banner:
                st.info(_climax_banner)
            _s_t, _e_t = st.slider(
                "✂️ Crop khoảng thời gian nhạc muốn lấy (giây):",
                min_value=0.0,
                max_value=_tot_sec,
                value=(round(_cs, 1), round(_ce, 1)),
                step=0.5,
                key=f"_sld_sec_{_uid_b}",
            )
            st.session_state[_rng_k] = (_s_t, _e_t)
    
            _out_play = _bgm_f
            if _s_t > 0.2 or _e_t < _tot_sec - 0.3:
                _cd = Path("data/bgm_trimmed_cache")
                _cd.mkdir(parents=True, exist_ok=True)
                _cm = _cd / f"crop_{_uid_b}_{_s_t:.1f}_{_e_t:.1f}.mp3"
                if not _cm.exists() or _cm.stat().st_size < 2000:
                    _sp_b.run(
                        ["ffmpeg", "-y", "-ss", f"{_s_t:.2f}", "-to", f"{_e_t:.2f}", "-i", str(_bgm_f), "-vn", "-acodec", "libmp3lame", "-q:a", "4", str(_cm)],
                        stdout=_sp_b.DEVNULL, stderr=_sp_b.DEVNULL, timeout=15,
                    )
                if _cm.exists() and _cm.stat().st_size > 2000:
                    _out_play = _cm
    
            st.session_state["_active_trimmed_bgm_path"] = str(_out_play)
            _m1, _s1 = divmod(int(_s_t), 60)
            _m2, _s2 = divmod(int(_e_t), 60)
            st.caption(f"🎧 Nghe thử đoạn đã crop: **{_m1:02d}:{_s1:02d} → {_m2:02d}:{_s2:02d}** *({_e_t - _s_t:.1f}s)*")
            st.audio(_out_play.read_bytes(), format="audio/mp3")

        _bc1, _bc2 = st.columns([1.3, 1.0])
        if _bc1.button("✅ Xác nhận dùng bài & đoạn crop này", key=f"_btn_confirm_bgm_{_uid_b}", type="primary", use_container_width=True):
            st.session_state["_confirmed_bgm_path"] = str(_out_play)
            st.session_state["_confirmed_bgm_label"] = f"{_bgm_f.name} ({_s_t:.1f}s → {_e_t:.1f}s)"
            try:
                _cfg_act = ROOT_DIR / "studio_all_in_one" / "bgm" / "_active_confirmed_bgm.json"
                _cfg_act.parent.mkdir(parents=True, exist_ok=True)
                _cfg_act.write_text(json.dumps({"path": str(_out_play), "orig_path": str(_bgm_f), "start_sec": float(_s_t), "end_sec": float(_e_t)}, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        if _bc2.button("💾 Lưu làm Nhạc nền Mặc định", key=f"_btn_save_def_bgm_{_uid_b}", use_container_width=True):
            st.session_state["_confirmed_bgm_path"] = str(_out_play)
            st.session_state["_confirmed_bgm_label"] = f"{_bgm_f.name} ({_s_t:.1f}s → {_e_t:.1f}s)"
            _cur_v_save = float(st.session_state.get("fb7_bgm_vol") or 0.24)
            _def_payload = {
                "bgm_source": "Thư mục có sẵn (bgm/)",
                "bgm_local_name": _bgm_f.name,
                "orig_path": str(_bgm_f),
                "confirmed_path": str(_out_play),
                "confirmed_label": f"{_bgm_f.name} ({_s_t:.1f}s → {_e_t:.1f}s)",
                "start_sec": float(_s_t),
                "end_sec": float(_e_t),
                "bgm_vol": _cur_v_save,
            }
            try:
                (ROOT_DIR / "studio_all_in_one" / "bgm" / "_active_confirmed_bgm.json").write_text(
                    json.dumps({"path": str(_out_play), "orig_path": str(_bgm_f), "start_sec": float(_s_t), "end_sec": float(_e_t)}, ensure_ascii=False),
                    encoding="utf-8",
                )
            except Exception:
                pass
            if _save_default_bgm_cfg(_def_payload):
                st.session_state[f"_saved_def_bgm_msg_{_uid_b}"] = f"💾 Đã lưu mặc định: **{_bgm_f.name}** ({_s_t:.1f}s → {_e_t:.1f}s | Âm lượng: {_cur_v_save:.2f}) — tự động áp dụng mỗi lần mở app!"
        _saved_def_banner = st.session_state.pop(f"_saved_def_bgm_msg_{_uid_b}", "")
        if _saved_def_banner:
            st.success(_saved_def_banner)
        elif ("_out_play" in locals() and st.session_state.get("_confirmed_bgm_path") == str(locals().get("_out_play"))) and st.session_state.get("_confirmed_bgm_label"):
            st.success(f"Đã chốt nhạc nền cho video: **{st.session_state['_confirmed_bgm_label']}**")
        else:
            st.caption("💡 Bấm **Xác nhận** để dùng cho video này, hoặc **💾 Lưu làm Nhạc nền Mặc định** để giữ cố định sau khi F5.")
    bgm_vol = float(bm2.slider("Âm lượng nhạc nền", min_value=0.0, max_value=0.45, step=0.02, key="fb7_bgm_vol"))

    selected_bgm_bytes: bytes | None = None
    selected_bgm_ext = ".mp3"
    picked_bgm_path: Path | None = None

    if bgm_source == "Thư mục có sẵn (bgm/)":
        # Da gop chung voi kho nhac nen ben duoi (tranh trung 2 khung)
        local_files = list_local_bgm()
        if not local_files:
            st.info("Chưa có file nào trong `studio_all_in_one/bgm/`. Bạn có thể chép file `.mp3` vào đó hoặc tải qua Freesound bên cạnh.")
        else:
            local_names = [p.name for p in local_files]
            if st.session_state.get("fb7_bgm_local_name") not in local_names:
                st.session_state["fb7_bgm_local_name"] = local_names[0]
            # Da gop thanh 1 o chon nhac duy nhat (dong bo voi pick_name o tren)
            pick_name = locals().get('pick_name') or st.session_state.get('_unified_bgm_pick') or ''
            with st.expander("🎵 Kho nhạc nền & Tự động tải 30 bản TikTok Remix trend (≤ 60 giây)", expanded=True):
                from studio_all_in_one.tiktok_bgm_fetcher import BGM_DIR as _TT_BGM_DIR, fetch_tiktok_remix_bgm_batch
                _TT_BGM_DIR.mkdir(parents=True, exist_ok=True)
                _saved_bgm_files = sorted(_TT_BGM_DIR.glob("*.mp3"), key=lambda x: -x.stat().st_mtime)
                st.caption(f"📂 Hiện có **{len(_saved_bgm_files)}** bản nhạc trong kho (`studio_all_in_one/bgm/`).")
                _tt_c1, _tt_c2, _tt_c3 = st.columns([2.4, 0.8, 1.3])
                _tt_kw = _tt_c1.text_input("Từ khóa nhạc TikTok", value="nhạc nền tiktok remix không lời hot trend 2026", key="fb7_tt_bgm_kw")
                _tt_num = _tt_c2.number_input("Số bài", min_value=1, max_value=35, value=30, key="fb7_tt_bgm_num")
                _tt_c3.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
                if _tt_c3.button("⚡ Tải ngay về kho", key="fb7_tt_bgm_btn", use_container_width=True):
                    _dl_list = run_with_smooth_progress(
                        fetch_tiktok_remix_bgm_batch,
                        keyword=_tt_kw,
                        limit=int(_tt_num),
                        label=f"Đang tự động tải {int(_tt_num)} bản nhạc TikTok Remix (tự cắt ≤ 60s)...",
                        est_sec=55.0,
                    )
                    if _dl_list:
                        st.success(f"✅ Đã tải xong {len(_dl_list)} bản nhạc vào kho! Chọn ngay ở danh sách bên dưới.")
                        st.rerun()
                    else:
                        st.warning("Chưa tải được bài mới khớp từ khóa, hãy thử đổi từ khóa khác.")
                if _saved_bgm_files:
                    # Dong bo tu 1 o chon nhac duy nhat o tren
                    _pick_warehouse = locals().get('_selected_bgm_name') or locals().get('selected_bgm') or ''
                    if _pick_warehouse != "-- Không dùng nhạc từ kho --":
                        st.session_state["fb7_selected_warehouse_bgm"] = str(_TT_BGM_DIR / _pick_warehouse)
                    else:
                        st.session_state["fb7_selected_warehouse_bgm"] = ""
            pick_local = next((p for p in local_files if p.name == pick_name), None)
            if pick_local is not None:
                picked_bgm_path = pick_local
                selected_bgm_bytes = pick_local.read_bytes()
                selected_bgm_ext = pick_local.suffix or ".mp3"
                st.audio(selected_bgm_bytes)
    elif bgm_source == "Tải file nhạc lên":
        bgm_up = st.file_uploader("Chọn file (.mp3, .wav, .m4a)", type=["mp3", "wav", "m4a"], key="fb7_bgm_up")
        if bgm_up is not None:
            selected_bgm_bytes = bgm_up.getvalue()
            selected_bgm_ext = Path(bgm_up.name).suffix or ".mp3"
            st.audio(selected_bgm_bytes)
            if st.button("💾 Lưu bài này vào thư mục bgm/ dùng lần sau", key="fb7_save_bgm_lib"):
                saved = save_bgm_to_library(selected_bgm_bytes, bgm_up.name)
                st.session_state["fb7_bgm_local_name"] = saved.name
                st.success(f"Đã lưu: {saved.name}")
    elif bgm_source == "Tìm CC0 (Freesound API)":
        if not fs_key:
            st.info("🔑 Chưa có **FREESOUND_API_KEY** trên Server. Bạn có thể dán nhanh API Key miễn phí (lấy tại freesound.org/apiv2/apply) ngay dưới đây hoặc cấu hình ở tab **9 Admin Cấu Hình**:")
            fs_inline_key = st.text_input("Nhập nhanh Freesound API Key", type="password", key="fb7_fs_inline_key").strip()
            if fs_inline_key:
                fs_key = fs_inline_key
        fc1, fc2, fc3 = st.columns([2, 2, 1])
        # Da gop thanh 1 o chon nhac duy nhat (dong bo voi pick_name o tren)
        mood_pick = locals().get('pick_name') or st.session_state.get('_unified_bgm_pick') or ''
        fs_query = fc2.text_input("Hoặc nhập từ khóa", value=BGM_MOOD_PRESETS.get(mood_pick, ""), key="fb7_fs_q")
        if fc3.button("🔍 Tìm nhạc", use_container_width=True, key="fb7_fs_search"):
            try:
                with st.spinner("Đang tìm nhạc CC0 trên Freesound..."):
                    st.session_state["fb7_fs_results"] = search_freesound_cc0(fs_query, fs_key, limit=8)
            except Exception as e:
                st.warning(str(e))
        fs_res = st.session_state.get("fb7_fs_results") or []
        if fs_res:
            # Da gop thanh 1 o chon nhac duy nhat (dong bo voi pick_name o tren)
            chosen_tr = locals().get('pick_name') or st.session_state.get('_unified_bgm_pick') or ''
            fa1, fa2 = st.columns(2)
            if fa1.button("⬇️ Nạp & nghe thử bài này", use_container_width=True, key="fb7_fs_load"):
                try:
                    with st.spinner("Đang tải preview HQ..."):
                        st.session_state["fb7_fs_picked_bytes"] = download_bgm_bytes(chosen_tr["url"])
                        st.session_state["fb7_fs_picked_name"] = chosen_tr["name"]
                except Exception as e:
                    st.error(f"Lỗi tải nhạc: {e}")
            if st.session_state.get("fb7_fs_picked_bytes"):
                selected_bgm_bytes = st.session_state["fb7_fs_picked_bytes"]
                st.audio(selected_bgm_bytes, format="audio/mp3")
                if fa2.button("💾 Lưu vào thư mục bgm/", use_container_width=True, key="fb7_fs_save"):
                    sp = save_bgm_to_library(selected_bgm_bytes, st.session_state.get("fb7_fs_picked_name", "freesound"))
                    st.session_state["fb7_bgm_local_name"] = sp.name
                    st.rerun()
                    st.success(f"Đã lưu vào thư mục bgm/: {sp.name}")

with t_sub:
    burn_sub_chk = st.checkbox("Chèn sub mới lên video", key="fb7_burn_sub")
    sc1, sc2, sc3, sc4 = st.columns(4)
    sc1.selectbox("Vị trí sub nhanh", list(SUB_POS_PRESETS.keys()), key="fb7_sub_pos_preset", on_change=_on_sub_pos_change_fb7)
    sub_y_pct = int(sc2.slider("Tọa độ dọc Y (%)", 8, 92, step=1, key="fb7_sub_y_pct"))
    sub_align = sc3.selectbox("Căn lề chữ", SUB_ALIGNS, key="fb7_sub_align")
    sub_anim = sc4.selectbox("Hiệu ứng chữ", SUB_ANIMS, key="fb7_sub_anim")

    sc5, sc6, sc7, sc8 = st.columns(4)
    sub_font_size = int(sc5.slider("Cỡ chữ sub", 20, 64, step=2, key="fb7_sub_font_size"))
    sub_max_w = int(sc6.slider("Độ rộng dòng (%)", 50, 94, step=2, key="fb7_sub_max_w"))
    sub_line_sp = float(sc7.slider("Giãn dòng", 1.05, 1.65, step=0.03, key="fb7_sub_line_sp"))
    sub_stroke_w = int(sc8.slider("Độ dày viền chữ", 0, 6, step=1, key="fb7_sub_stroke_w"))

    sc9, sc10, sc11, sc12 = st.columns(4)
    sub_text_color = sc9.color_picker("Màu chữ", key="fb7_sub_text_color")
    sub_stroke_color = sc10.color_picker("Màu viền", key="fb7_sub_stroke_color")
    sub_bg_color = sc11.color_picker("Màu hộp nền", key="fb7_sub_bg_color")
    sub_bg_op = int(sc12.slider("Độ mờ nền (%)", 0, 100, step=4, key="fb7_sub_bg_op"))

    sc13, sc14, sc15, sc16 = st.columns(4)
    sub_bg_on = sc13.checkbox("Bật hộp nền sau sub", key="fb7_sub_bg_on")
    sub_bg_radius = int(sc14.slider("Bo góc nền", 0, 36, step=2, key="fb7_sub_bg_radius"))
    sub_bold = sc15.checkbox("Chữ in đậm", key="fb7_sub_bold")
    sub_upper = sc16.checkbox("VIẾT HOA HẾT", key="fb7_sub_upper")

    cs1, cs2, cs3 = st.columns([1.1, 1.6, 1.3])
    sub_shadow = cs1.checkbox("Đổ bóng chữ", key="fb7_sub_shadow")
    chunk_sub_chk = cs2.checkbox("Ngắt sub ngắn kiểu TikTok (đồng bộ giọng)", key="fb7_chunk_sub")
    words_per_chunk = int(cs3.slider("Số từ mỗi nhịp sub", 3, 9, step=1, key="fb7_words_per_chunk"))

    sub_cfg = {
        "y_pct": sub_y_pct,
        "align": sub_align,
        "animation": sub_anim,
        "font_size": sub_font_size,
        "max_width_pct": sub_max_w,
        "line_spacing": sub_line_sp,
        "stroke_width": sub_stroke_w,
        "text_color": sub_text_color,
        "stroke_color": sub_stroke_color,
        "bg_enabled": sub_bg_on,
        "bg_color": sub_bg_color,
        "bg_opacity": sub_bg_op,
        "bg_radius": sub_bg_radius,
        "bold": sub_bold,
        "uppercase": sub_upper,
        "shadow": sub_shadow,
        "chunk_sub": chunk_sub_chk,
        "words_per_chunk": words_per_chunk,
    }

with t_wm:
    wc1, wc2 = st.columns(2)
    wm_type = wc1.selectbox("Loại Watermark", WM_TYPES, key="fb7_wm_type")
    wm_mode = wc2.selectbox("Kiểu vị trí / chuyển động (Chữ chạy)", WM_MODES, key="fb7_wm_mode")

    wm_logo_bytes: bytes | None = st.session_state.get("fb7_wm_logo_saved_bytes")
    if not wm_logo_bytes:
        _def_lg_ui = Path(__file__).resolve().parent.parent / "studio_all_in_one" / "brand_logo_sudo_clean.png"
        if _def_lg_ui.exists():
            wm_logo_bytes = _def_lg_ui.read_bytes()
            st.session_state["fb7_wm_logo_saved_bytes"] = wm_logo_bytes

    if wm_type == "Cả 2 (Logo góc dưới phải + Chữ chạy)":
        st.caption("✅ **Logo & Chữ** mặc định tự động chạy vòng quanh màn hình (lệch pha nhau, không đè nhau) để chống lấy cắp video. Chọn vị trí cố định nếu muốn ghim góc.")
        wl1, wl2, wl3 = st.columns([2.0, 1.0, 1.0])
        wm_logo_up = wl1.file_uploader(
            "Tải ảnh logo (.png nền trong suốt, <= 2MB)",
            type=["png", "jpg", "jpeg", "webp"],
            key="fb7_wm_logo",
        )
        wl2.slider("Rộng logo (% khung)", 5, 30, step=1, key="fb7_wm_logo_w")
        wl3.slider("Độ mờ Logo (%)", 10, 100, step=5, key="fb7_wm_logo_opacity")
        if wm_logo_up is not None:
            wm_logo_bytes = wm_logo_up.getvalue()
            st.session_state["fb7_wm_logo_saved_bytes"] = wm_logo_bytes
        elif wm_logo_bytes:
            lg1, lg2 = st.columns([1, 4])
            lg1.image(wm_logo_bytes, caption="Logo góc phải", width=64)
            if lg2.button("🔄 Đặt lại logo mặc định", key="fb7_reset_def_logo"):
                st.session_state["fb7_pending_reset_def_logo"] = True
                st.rerun()

        wt1, wt2, wt3, wt4 = st.columns([2, 1, 1, 1])
        wt1.text_input("Nội dung chữ chạy (Text)", key="fb7_wm_text")
        wt2.slider("Cỡ chữ WM", 14, 64, step=2, key="fb7_wm_font_sz")
        wt3.color_picker("Màu WM", key="fb7_wm_color")
        wt4.slider("Viền WM", 0, 4, step=1, key="fb7_wm_stroke")

    elif wm_type == "Chữ (Text)":
        wt1, wt2, wt3, wt4 = st.columns([2, 1, 1, 1])
        wt1.text_input("Nội dung Watermark", key="fb7_wm_text")
        wt2.slider("Cỡ chữ WM", 14, 64, step=2, key="fb7_wm_font_sz")
        wt3.color_picker("Màu WM", key="fb7_wm_color")
        wt4.slider("Viền WM", 0, 4, step=1, key="fb7_wm_stroke")

    elif wm_type == "Ảnh Logo":
        wl1, wl2, wl3 = st.columns([2.0, 1.0, 1.0])
        wm_logo_up = wl1.file_uploader(
            "Tải ảnh logo (.png nền trong suốt, <= 2MB để lưu được vào Preset)",
            type=["png", "jpg", "jpeg", "webp"],
            key="fb7_wm_logo",
        )
        wl2.slider("Chiều rộng logo (% khung)", 5, 55, step=1, key="fb7_wm_logo_w")
        wl3.slider("Độ mờ Logo (%)", 10, 100, step=5, key="fb7_wm_logo_opacity")
        if wm_logo_up is not None:
            wm_logo_bytes = wm_logo_up.getvalue()
            st.session_state["fb7_wm_logo_saved_bytes"] = wm_logo_bytes
        elif wm_logo_bytes:
            lg1, lg2 = st.columns([1, 3])
            lg1.image(wm_logo_bytes, caption="Logo đã lưu trong mẫu", width=80)
            if lg2.button("✖️ Gỡ logo đã lưu", key="fb7_rm_logo"):
                st.session_state["fb7_wm_logo_saved_bytes"] = None
                st.rerun()

    wm1, wm2, wm3, wm4 = st.columns(4)
    wm_opacity = int(wm1.slider("Độ rõ chữ / WM chạy (%)", 10, 100, step=5, key="fb7_wm_opacity"))
    wm_speed = float(wm2.slider("Tốc độ chạy", 0.3, 3.0, step=0.1, key="fb7_wm_speed"))
    wm_angle = int(wm3.slider("Góc xoay (độ)", -45, 45, step=5, key="fb7_wm_angle"))
    wm_margin = int(wm4.slider("Lề an toàn (px)", 8, 100, step=4, key="fb7_wm_margin"))

    if wm_mode in ("Tùy chỉnh (X%, Y%)", "Chạy ngang (Marquee)"):
        wx_c, wy_c = st.columns(2)
        if wm_mode == "Tùy chỉnh (X%, Y%)":
            wx_c.slider("Vị trí ngang X (%)", 0, 100, step=1, key="fb7_wm_x_pct")
        wy_c.slider("Vị trí dọc Y (%)", 0, 100, step=1, key="fb7_wm_y_pct")

    wm_cfg = {
        "type": wm_type,
        "mode": wm_mode,
        "text": str(st.session_state.get("fb7_wm_text", "GiaDinhSuDo")),
        "logo_bytes": wm_logo_bytes if wm_type in ("Ảnh Logo", "Cả 2 (Logo góc dưới phải + Chữ chạy)") else None,
        "font_size": int(st.session_state.get("fb7_wm_font_sz", 26)),
        "color": str(st.session_state.get("fb7_wm_color", "#FFFFFF")),
        "stroke_width": int(st.session_state.get("fb7_wm_stroke", 1)),
        "logo_width_pct": int(st.session_state.get("fb7_wm_logo_w", 10)),
        "logo_opacity": int(st.session_state.get("fb7_wm_logo_opacity", 35)),
        "opacity": wm_opacity,
        "speed": wm_speed,
        "angle": wm_angle,
        "margin": wm_margin,
        "x_pct": int(st.session_state.get("fb7_wm_x_pct", 50)),
        "y_pct": int(st.session_state.get("fb7_wm_y_pct", 12)),
    }

with t_vid:
    _layout_labels = {
        "crop": "Tràn khung (Crop)",
        "blur": "Nền mờ (Blur)",
        "card": "Khung thẻ bo góc (Mới)",
    }
    vi1, vi2, vi3 = st.columns(3)
    reframe_mode = vi1.selectbox("Bố cục khung 9:16", REFRAME_MODES, format_func=lambda x: _layout_labels.get(x, x), key="fb7_reframe_mode")
    shuffle_mode = vi2.selectbox("Cách sắp xếp phân cảnh", SHUFFLE_MODES, key="fb7_shuffle_mode")
    transition_mode = vi3.selectbox("Kiểu chuyển cảnh", TRANSITION_MODES, key="fb7_transition_mode")

    vi4, vi5, vi6 = st.columns([1.2, 1.2, 1.0])
    out_res_label = vi4.selectbox("Chất lượng xuất video (720p / 1080p)", list(RESOLUTION_PRESETS.keys()), key="fb7_out_res")
    color_preset = vi5.selectbox("Tông màu (dao động nhẹ ±3%)", COLOR_PRESETS, key="fb7_color_preset")
    fade_sec = float(vi6.slider("Độ dài Crossfade", 0.0, 0.5, step=0.05, key="fb7_fade_sec"))

    b1, b2, b3, b4, b5 = st.columns(5)
    sharpen_chk = b1.checkbox("Tăng nét (Sharpen HD)", key="fb7_sharpen")
    scene_detect_chk = b2.checkbox("Cắt cảnh thật (FFmpeg)", key="fb7_use_scene_detect")
    zoom_chk = b3.checkbox("Camera Motion", key="fb7_zoom")
    mirror_chk = b4.checkbox("Lật gương", key="fb7_mirror")
    cover_old_sub_chk = b5.checkbox("Che sub cứng cũ", key="fb7_cover_old_sub")

    crop_gemini_logo = st.checkbox(
        "✂️ Cắt logo góc Gemini / Veo (Zoom crop 8% — chỉ bật khi dùng video tạo từ Veo/Gemini)",
        key="fb7_crop_gemini_logo",
    )

    hook_title = st.text_input(
        "Tiêu đề Hook cố định phía trên (tuỳ chọn, đẹp nhất với Khung thẻ bo góc)",
        placeholder="VD: Mẹo dùng cực bền ít ai biết!",
        key="fb7_hook_title",
    )
    old_sub_band = (72, 88)
    if cover_old_sub_chk:
        ob1, ob2 = st.columns(2)
        y_st = int(ob1.slider("Vùng mờ sub cũ – Từ Y (%)", 50, 92, step=1, key="fb7_old_sub_y_start"))
        y_en = int(ob2.slider("Vùng mờ sub cũ – Đến Y (%)", 55, 98, step=1, key="fb7_old_sub_y_end"))
        old_sub_band = (y_st, y_en)

# --- Thanh Luu / Xuat / Nhap Preset (Giong het Tab 6) ---
with st.container(border=True):
    sv1, sv2, sv3, sv4 = st.columns([2.2, 1.4, 1.0, 1.3])
    save_name = sv1.text_input(
        "Tên mẫu cần lưu / ghi đè",
        value=active_p_name,
        placeholder="VD: Kênh Gia Đình Su Đô",
        key="fb7_save_p_name",
    )
    save_owner = sv2.text_input(
        "Người tạo (tuỳ chọn)",
        value=(all_presets.get(active_p_name) or {}).get("owner", ""),
        placeholder="VD: Su Đô",
        key="fb7_save_p_owner",
    )
    save_as_def = sv3.checkbox("Đặt mặc định", value=False, key="fb7_save_p_def")
    sv4.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    if sv4.button("💾 Lưu mẫu tùy biến", type="primary", use_container_width=True, key="fb7_save_p_btn"):
        try:
            cur_payload = _collect_current_preset_fb7(wm_logo_bytes if wm_type in ("Ảnh Logo", "Cả 2 (Logo góc dưới phải + Chữ chạy)") else None)
            saved_key = save_preset(save_name, cur_payload, owner=save_owner, set_as_default=save_as_def)
            st.session_state["fb7_active_preset"] = saved_key
            st.session_state["fb7_wm_logo_saved_bytes"] = decode_logo_bytes(cur_payload.get("wm_logo_b64", ""))
            _set_url_preset_fb7(saved_key)
            st.toast(f"Đã lưu mẫu '{saved_key}'!", icon="💾")
            st.rerun()
        except Exception as e:
            st.warning(str(e))

    ex1, ex2, ex3 = st.columns([1.2, 1.2, 2.0])
    cur_export_bytes = export_preset_json(
        save_name or active_p_name or "remix_preset",
        _collect_current_preset_fb7(wm_logo_bytes if wm_type in ("Ảnh Logo", "Cả 2 (Logo góc dưới phải + Chữ chạy)") else None),
        save_owner,
    )
    ex1.download_button(
        "⬇️ Xuất file .json (backup)",
        data=cur_export_bytes,
        file_name=f"{(save_name or active_p_name or 'remix_preset').replace(' ', '_')}.json",
        mime="application/json",
        use_container_width=True,
        key="fb7_exp_json_btn",
    )
    if ex2.button("🔄 Khôi phục mặc định gốc", use_container_width=True, key="fb7_reset_def_btn"):
        _apply_preset_fb7(DEFAULT_REMIX_VALUES)
        st.session_state["fb7_active_preset"] = ""
        _set_url_preset_fb7("")
        st.rerun()
    with ex3.expander("⬆️ Nhập mẫu từ file .json", expanded=False):
        imp_file = st.file_uploader("Chọn file preset (.json)", type=["json"], key="fb7_imp_json", label_visibility="collapsed")
        if imp_file is not None and st.button("Áp dụng & lưu file này", use_container_width=True, key="fb7_imp_apply"):
            try:
                imp_name, imp_data, imp_owner = import_preset_json(imp_file.getvalue())
                saved_k = save_preset(imp_name, imp_data, owner=imp_owner)
                _apply_preset_fb7(imp_data)
                st.session_state["fb7_active_preset"] = saved_k
                _set_url_preset_fb7(saved_k)
                st.toast(f"Đã nhập mẫu '{saved_k}'!", icon="✅")
                st.rerun()
            except Exception as e:
                st.error(f"Lỗi file JSON: {e}")

with st.expander("👁️ Xem trước bố cục Sub & Watermark (9:16) trước khi render", expanded=False):
    pv_t = st.slider("Kéo thử thời điểm (giây) để xem Watermark di chuyển", 0.0, 15.0, 2.0, 0.5, key="fb7_pv_wm_t")
    sample_sub = (edited_subs[0] if edited_subs and edited_subs[0].strip() else "") or "Ví dụ phụ đề mới hiển thị cực rõ trên khung dọc 9:16!"
    # _CONFIRMED_BGM_HOOK_V4_
    _c_bgm = st.session_state.get('_confirmed_bgm_path') or st.session_state.get('_active_trimmed_bgm_path') or st.session_state.get('_selected_bgm_file_path') or ''
    if _c_bgm and Path(str(_c_bgm)).exists():
        for _bn in ('_preview_bgm_path', 'bgm_path', 'selected_bgm_path', 'bgm_file', 'music_path', 'audio_bg_path', 'chosen_bgm'):
            if _bn in locals(): locals()[_bn] = str(_c_bgm)
    prev_bytes = render_style_preview_png(
        sample_sub,
        sub_cfg=sub_cfg,
        wm_cfg=wm_cfg,
        burn_sub=burn_sub_chk,
        t_preview=pv_t,
        reframe_mode=reframe_mode,
        hook_title=hook_title,
        cover_old_sub=cover_old_sub_chk,
        old_sub_band=old_sub_band,
    )
    st.image(prev_bytes, caption="Khung nét đứt mô phỏng vị trí nút TikTok/Reels", width=300)

# --- BUOC 3: CHON FANPAGE DICH & CHAY NGAM ---
st.markdown("---")
st.markdown("### 3️⃣ Chọn Fanpage đích, Chế độ xuất bản & Chạy ngầm")
pages_vault = load_pages_vault()

with st.container(border=True):
    m1, m2 = st.columns([1.4, 1.3])
    auto_pub_chk = m1.checkbox(
        "📲 Tự động đẩy video lên Fanpage Facebook Reels sau khi dựng xong",
        value=True,
        key="fb7_auto_pub",
    )
    pub_mode_pick = m2.selectbox(
        "Chế độ xuất bản trên Fanpage",
        [
            "DRAFT — Lưu vào Bản nháp (Để bạn bấm 'Thêm liên kết' gắn thẳng lên video & hẹn giờ Đăng)",
            "PUBLISHED — Đăng công khai ngay lập tức (Tự động 100%)",
            "SCHEDULED — ⏰ Hẹn lịch đăng tự động (Tự xuất bản & tự bình luận gắn link đúng giờ)",
        ],
        disabled=not auto_pub_chk,
        key="fb7_pub_mode",
    )
    # === TAB2_SCHEDULE_PICKER_START ===
    _pub_mode_cur = str(st.session_state.get("fb7_pub_mode") or "")
    is_draft_mode = _pub_mode_cur.startswith("DRAFT")
    is_scheduled_mode = _pub_mode_cur.startswith("SCHEDULED")
    scheduled_unix_ts = 0
    if is_scheduled_mode:
        from datetime import datetime as _dt_sc, time as _tm_sc, timedelta as _td_sc, timezone as _tz_sc

        def _parse_fb7_manual_hm(raw_str: str):
            import re as _re_hm
            from datetime import time as _tm_hm
            s_clean = _re_hm.sub(r"[^0-9:hH.\-\s]", "", str(raw_str or "")).strip()
            if not s_clean:
                return None
            hh_s, mm_s = "", ""
            m_sep = _re_hm.match(r"^(\d{1,2})\s*[:hH.\-\s]\s*(\d{1,2})$", s_clean)
            if m_sep:
                hh_s, mm_s = m_sep.group(1), m_sep.group(2)
            else:
                m_h = _re_hm.match(r"^(\d{1,2})\s*[hH]$", s_clean)
                if m_h:
                    hh_s, mm_s = m_h.group(1), "00"
                elif s_clean.isdigit():
                    if len(s_clean) in (3, 4):
                        hh_s, mm_s = s_clean[:-2], s_clean[-2:]
                    elif len(s_clean) in (1, 2):
                        hh_s, mm_s = s_clean, "00"
            if hh_s.isdigit() and mm_s.isdigit() and 0 <= int(hh_s) <= 23 and 0 <= int(mm_s) <= 59:
                return _tm_hm(int(hh_s), int(mm_s))
            return None

        def _on_fb7_manual_time_change():
            raw_v = str(st.session_state.get("fb7_sched_time_manual") or "").strip()
            if not raw_v:
                st.session_state["_fb7_manual_time_err"] = ""
                return
            parsed_t = _parse_fb7_manual_hm(raw_v)
            if parsed_t is not None:
                st.session_state["fb7_sched_time"] = parsed_t
                st.session_state["fb7_sched_time_manual"] = parsed_t.strftime("%H:%M")
                st.session_state["_fb7_manual_time_err"] = ""
            else:
                st.session_state["_fb7_manual_time_err"] = "⚠️ Giờ nhập tay chưa đúng định dạng (nhập dạng 19:25, 1925 hoặc 19h25). Đang giữ theo ô Chọn giờ."

        def _on_fb7_time_picker_change():
            cur_t = st.session_state.get("fb7_sched_time")
            if cur_t is not None and hasattr(cur_t, "strftime"):
                st.session_state["fb7_sched_time_manual"] = cur_t.strftime("%H:%M")
            st.session_state["_fb7_manual_time_err"] = ""

        _vn_now = _dt_sc.now(_tz_sc(_td_sc(hours=7)))
        _def_dt = _vn_now + _td_sc(minutes=30)
        _def_min_5 = (_def_dt.minute // 5) * 5
        _def_t_clean = _def_dt.time().replace(minute=_def_min_5, second=0, microsecond=0)
        if "fb7_sched_time" not in st.session_state:
            st.session_state["fb7_sched_time"] = _def_t_clean
        if "fb7_sched_time_manual" not in st.session_state or not str(st.session_state.get("fb7_sched_time_manual") or "").strip():
            _init_t = st.session_state.get("fb7_sched_time") or _def_t_clean
            st.session_state["fb7_sched_time_manual"] = _init_t.strftime("%H:%M")

        _sc1, _sc2, _sc3 = st.columns([1.15, 1.05, 1.15])
        _pick_d = _sc1.date_input("📅 Ngày đăng (Giờ VN)", value=_def_dt.date(), min_value=_vn_now.date(), key="fb7_sched_date")
        _pick_t = _sc2.time_input(
            "⏰ Chọn giờ (bước 5 phút)",
            step=300,
            key="fb7_sched_time",
            on_change=_on_fb7_time_picker_change,
        )
        _sc3.text_input(
            "⌨️ Hoặc nhập tay giờ (HH:MM)",
            placeholder="VD: 19:25 hoặc 1925",
            key="fb7_sched_time_manual",
            on_change=_on_fb7_manual_time_change,
        )
        _err_hm = str(st.session_state.get("_fb7_manual_time_err") or "")
        if _err_hm:
            st.warning(_err_hm)

        _final_t = _pick_t
        _target_vn = _dt_sc.combine(_pick_d, _final_t).replace(tzinfo=_tz_sc(_td_sc(hours=7)))
        _min_vn = _vn_now + _td_sc(minutes=11)
        if _target_vn < _min_vn:
            st.warning("⚠️ Facebook yêu cầu giờ hẹn lịch cách hiện tại ít nhất 10–15 phút. Hệ thống sẽ tự đặt tối thiểu +12 phút.")
            _target_vn = _vn_now + _td_sc(minutes=12)
        scheduled_unix_ts = int(_target_vn.timestamp())
        st.info(f"🗓️ Sẽ tự động lên sóng trên Fanpage lúc: **{_target_vn.strftime('%H:%M ngày %d/%m/%Y')}** (GMT+7) & tự bắn bình luận gắn link!")
    st.session_state["_fb7_resolved_sched_ts"] = int(scheduled_unix_ts)
    st.session_state["_fb7_resolved_video_state"] = ("SCHEDULED" if is_scheduled_mode else ("DRAFT" if is_draft_mode else "PUBLISHED"))
    # === TAB2_SCHEDULE_PICKER_END ===
    auto_cmt_chk = st.checkbox(
        "💬 Tự động bình luận gắn Link + Ảnh sản phẩm dưới video (Nếu lưu Bản nháp: sẽ tự động bình luận ngay khi bạn bấm Đăng!)",
        value=True,
        disabled=not auto_pub_chk,
        key="fb7_auto_cmt",
    )

    st.markdown("---")
    page_choices: list[tuple[str, str]] = []
    if fb_page_id_cfg and fb_token_cfg:
        page_choices.append(("__server_default__", "🔒 Kênh mặc định Server (Gia Đình Su Đô)"))
    for pk, pinfo in pages_vault.items():
        page_choices.append((pk, f"🔐 {pinfo.get('label', pk)} (Yêu cầu mã PIN chủ kênh)"))
    page_choices.append(("__session_once__", "⚡ Nhập Page ID & Token dùng 1 lần (Không lưu lên Server)"))

    choice_keys = [c[0] for c in page_choices]
    choice_labels = {c[0]: c[1] for c in page_choices}

    sc_col1, sc_col2 = st.columns([1.5, 1.2])
    picked_page_key = sc_col1.selectbox(
        "Chọn Fanpage muốn đăng Reels",
        choice_keys,
        format_func=lambda k: choice_labels.get(k, k),
        disabled=not auto_pub_chk,
        key="fb7_target_page_choice",
    )

    target_pin_input = ""
    once_page_id = ""
    once_token = ""
    if auto_pub_chk:
        if picked_page_key == "__session_once__":
            oc1, oc2 = st.columns(2)
            once_page_id = oc1.text_input("FB Page ID (chỉ dùng cho phiên của bạn)", key="fb7_once_pid")
            once_token = oc2.text_input("FB Page Access Token (ẩn ký tự)", type="password", key="fb7_once_tok")
        elif picked_page_key != "__server_default__":
            target_pin_input = sc_col2.text_input(
                "Nhập mã PIN của Fanpage này",
                type="password",
                placeholder="Nhập PIN 4+ số...",
                key="fb7_target_pin",
            )
        else:
            sc_col2.caption("✅ Dùng khóa bảo mật có sẵn trên Server.")

with st.expander("➕ Thêm / Xóa Fanpage cá nhân vào danh sách (Bảo vệ bằng mã PIN riêng)", expanded=False):
    ap1, ap2, ap3, ap4 = st.columns([1.2, 1.1, 1.5, 0.9])
    new_pg_label = ap1.text_input("Tên gợi nhớ Fanpage", placeholder="VD: Shop Mẹ Bỉm", key="fb7_new_pg_lbl")
    new_pg_id = ap2.text_input("FB Page ID", placeholder="Dãy số ID trang", key="fb7_new_pg_id")
    new_pg_tok = ap3.text_input("FB Page Access Token", type="password", placeholder="EAA...", key="fb7_new_pg_tok")
    new_pg_pin = ap4.text_input("Đặt mã PIN (4+ số)", type="password", placeholder="VD: 1234", key="fb7_new_pg_pin")

    if st.button("💾 Lưu Fanpage mới vào kho bảo mật", key="fb7_save_new_pg"):
        ok_add, msg_add = add_protected_page(new_pg_label, new_pg_id, new_pg_tok, new_pg_pin)
        (st.success if ok_add else st.error)(msg_add)
        if ok_add:
            st.rerun()

    if pages_vault:
        st.markdown("---")
        dp1, dp2, dp3 = st.columns([1.4, 1.0, 0.8])
        del_pg_key = dp1.selectbox(
            "Chọn Fanpage muốn xóa khỏi kho",
            list(pages_vault.keys()),
            format_func=lambda k: pages_vault[k].get("label", k),
            key="fb7_del_pg_pick",
        )
        del_pg_pin = dp2.text_input("Nhập mã PIN để xác nhận xóa", type="password", key="fb7_del_pg_pin")
        if dp3.button("🗑️ Xóa Fanpage", key="fb7_del_pg_btn", use_container_width=True):
            ok_del, msg_del = remove_protected_page(del_pg_key, del_pg_pin)
            (st.success if ok_del else st.error)(msg_del)
            if ok_del:
                st.rerun()

with st.expander("🏷️ Logo thương hiệu Gia Đình Su Đô (Vị trí, Kích thước, Độ mờ & Lưu mặc định)", expanded=True):
    import json as _lg_json
    _lg_cfg_path = Path("studio_all_in_one/sudo_logo_config.json")
    _lg_defaults = {"pos": "Góc dưới bên phải (Mặc định)", "x_pct": 84, "y_pct": 86, "scale": 13, "crop_zoom": 100, "opacity": 90}
    if _lg_cfg_path.exists():
        try:
            _lg_defaults.update(_lg_json.loads(_lg_cfg_path.read_text(encoding="utf-8")))
        except Exception:
            pass
    _pos_choices = [
        "Góc dưới bên phải (Mặc định)",
        "Góc dưới bên trái",
        "Góc trên bên phải",
        "Góc trên bên trái",
        "🎯 Kéo tay tự do (Tọa độ X%, Y%)",
        "Tắt logo",
    ]
    _def_pos_idx = _pos_choices.index(_lg_defaults["pos"]) if _lg_defaults.get("pos") in _pos_choices else 0
    _c_ctrl, _c_prev = st.columns([1.45, 1])
    with _c_ctrl:
        _logo_pos_opt = st.radio(
            "Chế độ vị trí logo trên video",
            _pos_choices,
            index=_def_pos_idx,
            key="fb7_sudo_logo_pos",
        )
        if "Kéo tay" in str(_logo_pos_opt):
            _lx_pct = st.slider("↔️ Tọa độ ngang X (0% trái → 100% phải)", 0, 100, int(_lg_defaults.get("x_pct", 84)), key="fb7_sudo_logo_x_pct")
            _ly_pct = st.slider("↕️ Tọa độ dọc Y (0% trên → 100% dưới)", 0, 100, int(_lg_defaults.get("y_pct", 86)), key="fb7_sudo_logo_y_pct")
        else:
            _lx_pct, _ly_pct = int(_lg_defaults.get("x_pct", 84)), int(_lg_defaults.get("y_pct", 86))
        _logo_scale_pct = st.slider("📐 Kích thước logo trên video (% chiều ngang)", 3, 22, int(_lg_defaults.get("scale", 7)), key="fb7_sudo_logo_scale")
        _logo_crop_zoom = st.slider("✂️ Crop thu phóng trong vòng tròn (%)", 100, 165, int(_lg_defaults.get("crop_zoom", 100)), step=5, key="fb7_sudo_logo_crop_zoom")
        _logo_opacity_pct = st.slider("💧 Độ mờ / Trong suốt logo (15% mờ → 100% rõ nét)", 15, 100, int(_lg_defaults.get("opacity", 90)), step=5, key="fb7_sudo_logo_opacity")
        if st.button("💾 Lưu tùy chỉnh logo này dùng lâu dài", key="fb7_save_sudo_logo_cfg", use_container_width=True):
            _save_payload = {
                "pos": str(_logo_pos_opt),
                "x_pct": int(_lx_pct),
                "y_pct": int(_ly_pct),
                "scale": int(_logo_scale_pct),
                "crop_zoom": int(_logo_crop_zoom),
                "opacity": int(_logo_opacity_pct),
            }
            _lg_cfg_path.write_text(_lg_json.dumps(_save_payload, ensure_ascii=False, indent=2), encoding="utf-8")
            st.success("Đã lưu mặc định logo Gia Đình Su Đô! Mọi video sau sẽ tự áp dụng cấu hình này.")
    with _c_prev:
        _clean_lg_p = Path("studio_all_in_one/brand_logo_sudo_clean.png")
        try:
            from PIL import Image as _PILPrev, ImageDraw as _PILDrawPrev
            _fw, _fh = 270, 480
            _canvas = _PILPrev.new("RGBA", (_fw, _fh), (30, 35, 45, 255))
            _drw = _PILDrawPrev.Draw(_canvas)
            _drw.line([(_fw // 3, 0), (_fw // 3, _fh)], fill=(65, 75, 92, 255), width=1)
            _drw.line([(2 * _fw // 3, 0), (2 * _fw // 3, _fh)], fill=(65, 75, 92, 255), width=1)
            _drw.line([(0, _fh // 3), (_fw, _fh // 3)], fill=(65, 75, 92, 255), width=1)
            _drw.line([(0, 2 * _fh // 3), (_fw, 2 * _fh // 3)], fill=(65, 75, 92, 255), width=1)
            _drw.rectangle([10, 20, _fw - 10, _fh - 22], outline=(95, 115, 140, 255), width=1)
            if _clean_lg_p.exists() and "Tắt logo" not in str(_logo_pos_opt):
                _im_p = _PILPrev.open(_clean_lg_p).convert("RGBA")
                if int(_logo_crop_zoom) > 100:
                    _pw, _ph = _im_p.size
                    _cw = max(32, int(_pw * (100.0 / float(_logo_crop_zoom))))
                    _x0 = (_pw - _cw) // 2
                    _im_p = _im_p.crop((_x0, _x0, _x0 + _cw, _x0 + _cw)).resize((_pw, _ph), _PILPrev.LANCZOS)
                    _mk = _PILPrev.new("L", (_pw, _ph), 0)
                    _PILDrawPrev.Draw(_mk).ellipse((1, 1, _pw - 2, _ph - 2), fill=255)
                    _im_p.putalpha(_mk)
                _lw = max(16, int(_fw * (float(_logo_scale_pct) / 100.0)))
                _im_p = _im_p.resize((_lw, _lw), _PILPrev.LANCZOS)
                if int(_logo_opacity_pct) < 100:
                    _r, _g, _b, _a = _im_p.split()
                    _a = _a.point(lambda p: int(p * (float(_logo_opacity_pct) / 100.0)))
                    _im_p = _PILPrev.merge("RGBA", (_r, _g, _b, _a))
                if "Kéo tay" in str(_logo_pos_opt):
                    _px = int((_fw - _lw) * (float(_lx_pct) / 100.0))
                    _py = int((_fh - _lw) * (float(_ly_pct) / 100.0))
                elif "Góc dưới bên trái" in str(_logo_pos_opt):
                    _px, _py = int(_fw * 0.035), int(_fh - _lw - _fh * 0.045)
                elif "Góc trên bên phải" in str(_logo_pos_opt):
                    _px, _py = int(_fw - _lw - _fw * 0.035), int(_fh * 0.04)
                elif "Góc trên bên trái" in str(_logo_pos_opt):
                    _px, _py = int(_fw * 0.035), int(_fh * 0.04)
                else:
                    _px, _py = int(_fw - _lw - _fw * 0.035), int(_fh - _lw - _fh * 0.045)
                _canvas.alpha_composite(_im_p, (max(0, min(_fw - _lw, _px)), max(0, min(_fh - _lw, _py))))
            st.image(_canvas, caption=f"Xem trước 9:16 (Size {_logo_scale_pct}% • Crop {_logo_crop_zoom}% • Mờ {_logo_opacity_pct}%)", use_container_width=False)
        except Exception:
            if _clean_lg_p.exists():
                st.image(str(_clean_lg_p), width=110)
if st.button("🚀 Bắt đầu Dựng Video & Đẩy Facebook Reels (Chạy ngầm)", type="primary", use_container_width=True, key="fb7_submit_btn"):
    if not uploaded:
        st.error("Vui lòng chọn ít nhất 1 video ở Bước 1.")
    else:
        resolved_fb_pid = ""
        resolved_fb_tok = ""
        auth_ok = True

        if auto_pub_chk:
            if picked_page_key == "__server_default__":
                if not fb_page_id_cfg or not fb_token_cfg:
                    st.error("Server chưa cấu hình khóa Fanpage mặc định.")
                    auth_ok = False
                else:
                    resolved_fb_pid = fb_page_id_cfg
                    resolved_fb_tok = fb_token_cfg
            elif picked_page_key == "__session_once__":
                if not once_page_id.strip() or not once_token.strip():
                    st.error("Vui lòng nhập đủ FB Page ID và Page Access Token cho phiên này.")
                    auth_ok = False
                else:
                    resolved_fb_pid = once_page_id.strip()
                    resolved_fb_tok = once_token.strip()
            else:
                v_ok, v_msg, v_pid, v_tok = verify_and_get_page(picked_page_key, target_pin_input)
                if not v_ok:
                    st.error(v_msg)
                    auth_ok = False
                else:
                    resolved_fb_pid = v_pid
                    resolved_fb_tok = v_tok

        if auth_ok:
            up_payload = [(f.name, f.getvalue()) for f in uploaded]
            bgm_payload = None
            if bgm_source == "Kh\u00f4ng d\u00f9ng":
                bgm_payload = None
            elif bgm_source != "Th\u01b0 m\u1ee5c c\u00f3 s\u1eb5n (bgm/)" and selected_bgm_bytes:
                bgm_payload = (f"bgm{selected_bgm_ext}", selected_bgm_bytes)
            else:
                _binfo7 = {}
                try:
                    _cfg7 = ROOT_DIR / "studio_all_in_one" / "bgm" / "_active_confirmed_bgm.json"
                    if _cfg7.exists():
                        _binfo7 = json.loads(_cfg7.read_text(encoding="utf-8"))
                except Exception:
                    pass
                _orig7 = str(_binfo7.get("orig_path") or "").strip()
                _st7 = float(_binfo7.get("start_sec") or 0.0)
                if _orig7 and Path(_orig7).exists():
                    import tempfile as _tf7, subprocess as _sp7
                    from studio_all_in_one.video_remix_aio import FFMPEG as _FF7
                    with _tf7.TemporaryDirectory() as _td7:
                        _cut7 = Path(_td7) / "bgm_cut.wav"
                        _dur7 = max(float(target_dur or 30.0) + 30.0, 120.0)
                        _r7 = _sp7.run([_FF7, "-y", "-v", "error", "-ss", f"{_st7:.2f}", "-i", _orig7, "-t", f"{_dur7:.2f}", "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(_cut7)], capture_output=True)
                        if _r7.returncode == 0 and _cut7.exists() and _cut7.stat().st_size > 1000:
                            bgm_payload = ("bgm_cut.wav", _cut7.read_bytes())
                if bgm_payload is None:
                    _c_bgm7 = str(st.session_state.get("_confirmed_bgm_path") or st.session_state.get("_active_trimmed_bgm_path") or st.session_state.get("_selected_bgm_file_path") or _binfo7.get("path") or "").strip()
                    if _c_bgm7 and Path(_c_bgm7).exists():
                        _p_bgm7 = Path(_c_bgm7)
                        _ext7 = _p_bgm7.suffix or ".mp3"
                        bgm_payload = (f"bgm{_ext7}", _p_bgm7.read_bytes())
            cmt_img_payload = (manual_cmt_img.name, manual_cmt_img.getvalue()) if manual_cmt_img is not None else None
            job_title = (str(st.session_state.get("fb7_caption") or "").splitlines()[0] if str(st.session_state.get("fb7_caption") or "").strip() else up_names[0])[:65]

            clean_subs = [s.strip() for s in edited_subs if s and s.strip()]
            has_manual_subs = len(clean_subs) > 0
            picked_res_size = RESOLUTION_PRESETS.get(out_res_label, (1080, 1920))

            job = submit_fb_reels_job(
                uploaded_files=up_payload,
                bgm_file=bgm_payload,
                title=job_title,
                folder_tag=folder_tag_val or (Path(up_names[0]).stem if up_names else ""),
                matched_rule=matched_rule_lbl,
                product_url=resolved_url,
                comment_image_file=cmt_img_payload,
                params={
                    "new_subs": clean_subs,
                    "auto_ai_rewrite": not has_manual_subs,
                    "custom_caption": str(st.session_state.get("fb7_caption") or "").strip(),
                    "rewrite_style": style_pick,
                    "extra_note": extra_note,
                    "similarity_pct": similarity_pct,
                    "auto_publish_fb": bool(auto_pub_chk),
                    "fb_video_state": str(st.session_state.get("_fb7_resolved_video_state") or ("SCHEDULED" if str(st.session_state.get("fb7_pub_mode") or "").startswith("SCHEDULED") else ("DRAFT" if is_draft_mode else "PUBLISHED"))),
                    "fb_scheduled_ts": int(st.session_state.get("_fb7_resolved_sched_ts") or 0),
                    "fb_enable_comment": bool(auto_cmt_chk),
                    "fb_page_id": resolved_fb_pid,
                    "fb_access_token": resolved_fb_tok,
                    "comment_with_link": resolved_comment,
                    "comment_image_ref": resolved_img_ref,
                    "num_segments": int(num_segs),
                    "target_duration_sec": float(target_dur),
                    "voice_label": voice_pick,
                    "speed_pct": int(speed_pct),
                    "pitch_hz": int(pitch_hz),
                    "enable_tts": bool(tts_chk),
                    "existing_bgm_path": str(picked_bgm_path) if (bgm_source == "Thư mục có sẵn (bgm/)" and picked_bgm_path and not selected_bgm_bytes) else "",
                    "bgm_volume": float(max(float(bgm_vol or 0.0), 0.25) if bgm_payload is not None else 0.0),
                    "shuffle_mode": shuffle_mode,
                    "reframe_mode": reframe_mode,
                    "transition_mode": transition_mode,
                    "color_preset": color_preset,
                    "fade_sec": float(fade_sec),
                    "use_scene_detect": bool(scene_detect_chk),
                    "zoom_effect": bool(zoom_chk),
                    "mirror_flip": bool(mirror_chk),
                    "cover_old_sub": bool(cover_old_sub_chk),
                    "old_sub_band": old_sub_band,
                    "hook_title": hook_title,
                    "channel_slogan": channel_slogan,
                    "out_size": picked_res_size,
                    "sharpen": bool(sharpen_chk),
                    "crop_gemini_logo": bool(crop_gemini_logo),
                    "scheduled_publish_ts": int(st.session_state.get("_fb7_resolved_sched_ts") or 0),
                    "burn_sub": bool(burn_sub_chk),
                    "sub_cfg": sub_cfg,
                    "wm_cfg": wm_cfg,
                    "gemini_api_key": gem_key,
                },
            )
            st.success(f"✅ Đã đưa tác vụ `#{job.job_id}` vào hàng đợi chạy ngầm! Bạn có thể đóng trình duyệt hoặc thêm tiếp video khác.")
            st.rerun()

# --- BANG THEO DOI TIEN DO CHAY NGAM (CAP NHAT CUC BO KHONG CHOP TRANG) ---
@st.fragment(run_every=1.0)
def _render_detail_fb_jobs_fragment() -> None:
    jobs_list = list_fb_jobs()
    if not jobs_list:
        return
    st.markdown("### ⏳ Tiến độ Dựng & Đẩy Facebook Reels chạy ngầm")
    for jb in jobs_list:
        with st.container(border=True):
            c1, c2 = st.columns([3.2, 1.2])
            _st_val = _jb_get(jb, "status", default="running")
            _jid_val = _jb_get(jb, "job_id", "id", default="")
            _disp_pct = _get_smooth_1pct_progress(_jid_val, _job_pct(jb), is_done=(_st_val == "done"), is_error=(_st_val == "error"))
            _bot_eta = _format_eta_badge(jb, _disp_pct)
            status_badge = {
                "queued": "🕒 Đang chờ lượt",
                "running": "⚙️ Đang xử lý",
                "done": "✅ Hoàn thành",
                "error": "❌ Lỗi",
            }.get(_st_val, _st_val)
            c1.markdown(f"**#{_jid_val} — {_jb_get(jb, 'title', default='Reels Video')}** | {status_badge} (**{_disp_pct}%**) • {_bot_eta}")
            c1.progress(max(0, min(100, int(_disp_pct))) / 100.0)
            c1.caption(f"{_jb_get(jb, 'stage', 'step_text', 'status_text', 'message', default='Đang xử lý...')} • Quy tắc link: `{_jb_get(jb, 'matched_rule', 'matched_rule_label', 'rule_name', default='Tự động')}`")
            if jb.product_url:
                c1.code(jb.product_url, language=None)
            if jb.comment_note:
                c1.info(jb.comment_note)
            if _jb_get(jb, "error_msg", "error", default=""):
                c1.error(_jb_get(jb, "error_msg", "error", default=""))

            _out_f = _jb_get(jb, "out_mp4", "output_path", "video_path", default="")
            if _st_val == "done" and _out_f and Path(_out_f).exists():
                c2.download_button(
                    "⬇️ Tải MP4",
                    data=Path(_out_f).read_bytes(),
                    file_name=(Path(_out_f).name if ("_out_f" in locals() and _out_f and Path(_out_f).exists()) else (Path(jb.out_mp4).name if (getattr(jb, "out_mp4", "") and Path(jb.out_mp4).exists()) else f"{_master_prod_stem()}.mp4")),
                    mime="video/mp4",
                    key=f"dl_fb_{_jid_val}",
                    use_container_width=True,
                )
                if jb.reel_url:
                    c2.link_button("🔗 Mở Meta / Reels", jb.reel_url, use_container_width=True)
            if _st_val in ("done", "error"):
                if c2.button("🗑️ Xóa dòng", key=f"del_fb_{_jid_val}", use_container_width=True):
                    delete_fb_job(_jid_val)
                    st.rerun()

# _CONFIRMED_BGM_HOOK_V4_
_c_bgm = st.session_state.get('_confirmed_bgm_path') or st.session_state.get('_active_trimmed_bgm_path') or st.session_state.get('_selected_bgm_file_path') or ''
if _c_bgm and Path(str(_c_bgm)).exists():
    for _bn in ('_preview_bgm_path', 'bgm_path', 'selected_bgm_path', 'bgm_file', 'music_path', 'audio_bg_path', 'chosen_bgm'):
        if _bn in locals(): locals()[_bn] = str(_c_bgm)
_render_detail_fb_jobs_fragment()

# --- DANH SACH BAN NHAP DANG CHO TU DONG BINH LUAN (TOI UU CHONG LAG & CHONG SPAM FB) ---
pending_drafts = load_pending_draft_comments()
if pending_drafts:
    with st.expander(f"⏳ Hàng chờ bình luận tự động ({len(pending_drafts)} bản nháp — GitHub Actions 24/7 tự rải mỗi 5 phút)", expanded=False):
        st.info(
            "🛡️ **Cơ chế chống chặn spam Facebook:** Không nên bắn ồ ạt toàn bộ bình luận cùng lúc. "
            "Hệ thống 24/7 đã tự kiểm tra mỗi 5 phút; nút bên dưới chỉ bắn tối đa vài bài đã lên sóng kèm giãn cách an toàn 18 giây."
        )
        _pd_items = list(pending_drafts.items())
        st.dataframe(
            [
                {
                    "Video ID": str(_k),
                    "Tiêu đề": str((_v or {}).get("title") or _k)[:60],
                    "Có Link": "✅" if "http" in str((_v or {}).get("comment_with_link") or "") else "—",
                    "Có Ảnh": "🖼️" if (_v or {}).get("comment_image_local") else "—",
                    "Tạo lúc": str((_v or {}).get("created_at") or ""),
                }
                for _k, _v in reversed(_pd_items[-40:])
            ],
            use_container_width=True,
            hide_index=True,
        )
        _sc1, _sc2, _sc3 = st.columns([1.0, 1.3, 1.5])
        _safe_max = int(_sc1.selectbox("Tối đa bài/lần bấm", [1, 2, 3], index=1, key="fb7_safe_flush_max"))
        _pick_one = _sc2.selectbox(
            "Hoặc chọn đúng 1 video",
            ["(Tự dò bài vừa công khai)"] + [f"{_k} — {str((_v or {}).get('title') or '')[:32]}" for _k, _v in reversed(_pd_items[-40:])],
            key="fb7_safe_flush_pick",
        )
        if _sc3.button("🛡️ Quét & Bắn CMT an toàn (Giãn cách 18s)", key="fb7_safe_flush_btn", use_container_width=True):
            _target_vids = [x[0] for x in reversed(_pd_items)] if _pick_one.startswith("(") else [_pick_one.split(" — ", 1)[0].strip()]
            _posted = 0
            _logs_all = []
            with st.spinner("Đang kiểm tra video đã lên sóng & bắn bình luận giãn cách an toàn..."):
                for _vid in _target_vids:
                    if _posted >= _safe_max:
                        break
                    _rl = check_and_flush_published_drafts(target_video_id=_vid)
                    if not _rl:
                        continue
                    _logs_all.extend(_rl)
                    _joined = " ".join(_rl).lower()
                    if any(w in _joined for w in ("spam", "giới hạn", "http 400", "368", "rate limit")):
                        st.error("⛔ Facebook báo giới hạn tần suất — đã dừng ngay để bảo vệ Page!")
                        break
                    if any(x.startswith("✅") for x in _rl):
                        _posted += 1
                        if _posted < _safe_max:
                            time.sleep(18)
            if not _logs_all:
                st.info("Chưa có bản nháp nào chuyển sang trạng thái công khai (hoặc đã chờ lịch trên Facebook).")
            else:
                for _msg in _logs_all:
                    (st.success if _msg.startswith("✅") else st.warning)(_msg)

# --- NHAT KY CAC BAI REELS DA DANG (BANG NHE CHONG LAG) ---
hist = load_post_history()
if hist:
    with st.expander(f"📜 Nhật ký Facebook Reels đã đăng ({len(hist)} bài — xem 20 bài gần nhất)", expanded=False):
        st.dataframe(
            [
                {
                    "Thời gian": str(item.get("time") or ""),
                    "Tiêu đề": str(item.get("title") or "")[:55],
                    "Thư mục": str(item.get("folder_tag") or ""),
                    "Link Reels": str(item.get("reel_url") or ""),
                    "Ghi chú CMT": str(item.get("comment_note") or ""),
                }
                for item in hist[:20]
            ],
            use_container_width=True,
            hide_index=True,
            column_config={"Link Reels": st.column_config.LinkColumn("Xem Reels")},
        )


def _slice_bgm_clip_for_preview(audio_path: Path, start_sec: float, end_sec: float) -> Path:
    """Cat nhanh doan nhac tu start_sec den end_sec de nghe thu va dung khi ghep video."""
    import subprocess
    import hashlib
    s_val = max(0.0, float(start_sec))
    e_val = max(s_val + 1.0, float(end_sec))
    sig = hashlib.md5(f"{audio_path.resolve()}_{s_val:.1f}_{e_val:.1f}_{audio_path.stat().st_mtime}".encode()).hexdigest()[:12]
    out_dir = Path("data/bgm_trimmed_cache")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_mp3 = out_dir / f"trim_{sig}.mp3"
    if out_mp3.exists() and out_mp3.stat().st_size > 2000:
        return out_mp3
    cmd = [
        "ffmpeg", "-y", "-ss", f"{s_val:.2f}", "-to", f"{e_val:.2f}",
        "-i", str(audio_path), "-vn", "-acodec", "libmp3lame", "-q:a", "4", str(out_mp3)
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
    return out_mp3 if (out_mp3.exists() and out_mp3.stat().st_size > 2000) else audio_path


def _resolve_and_render_bgm_preview(selected_val, fallback_path=None):
    """Tim dung file nhac trong studio_all_in_one/bgm, cho phep crop doan cao trao va nghe thu ngay."""
    if not selected_val or str(selected_val).strip() in ("", "None", "Không dùng nhạc nền", "Tắt nhạc nền"):
        st.session_state.pop("_active_trimmed_bgm_path", None)
        return
    raw_s = str(selected_val).strip()
    clean_name = raw_s.split(" | ")[0].strip()

    cand_paths = []
    if fallback_path:
        cand_paths.append(Path(str(fallback_path)))
    cand_paths.extend([
        Path(raw_s),
        Path(clean_name),
        Path("studio_all_in_one/bgm") / clean_name,
        Path("assets/bgm_drops") / clean_name,
        Path("data/bgm_library") / clean_name,
        Path("data/bgm") / clean_name,
        Path("uploads/bgm") / clean_name,
    ])

    target_file = None
    for cp in cand_paths:
        try:
            if cp.exists() and cp.is_file() and cp.stat().st_size > 1000:
                target_file = cp
                break
        except Exception:
            continue

    if target_file is None:
        for base_d in [Path("studio_all_in_one/bgm"), Path("data"), Path("uploads")]:
            if base_d.exists():
                for found in base_d.rglob(Path(clean_name).name):
                    if found.is_file() and found.stat().st_size > 1000:
                        target_file = found
                        break
            if target_file is not None:
                break

    if target_file is None:
        return

    import hashlib
    track_uid = hashlib.md5(str(target_file.resolve()).encode()).hexdigest()[:10]
    range_key = f"bgm_trim_range_{track_uid}"
    dur_key = f"bgm_total_dur_{track_uid}"

    if dur_key not in st.session_state:
        _, _, total_d = _detect_bgm_climax_window(target_file, window_sec=45.0)
        st.session_state[dur_key] = max(5.0, float(total_d))
    total_dur = float(st.session_state[dur_key])

    if range_key not in st.session_state:
        st.session_state[range_key] = (0.0, min(60.0, total_dur))

    with st.container():
        c_title, c_climax = st.columns([2.2, 1.3])
        with c_title:
            st.caption(f"🎵 Bài đang chọn: **{target_file.name}** *(Tổng: {int(total_dur)}s)*")
        with c_climax:
            if st.button("🔥 Tự tìm đoạn cao trào", key=f"btn_climax_{track_uid}", use_container_width=True):
                c_start, c_end, _ = _detect_bgm_climax_window(target_file, window_sec=min(45.0, total_dur))
                st.session_state[range_key] = (c_start, c_end)
                st.rerun()

        cur_s, cur_e = st.session_state[range_key]
        cur_s = max(0.0, min(float(cur_s), max(0.0, total_dur - 1.0)))
        cur_e = max(cur_s + 1.0, min(float(cur_e), total_dur))

        sel_s, sel_e = st.slider(
            "✂️ Crop khoảng thời gian nhạc muốn lấy (giây):",
            min_value=0.0,
            max_value=float(round(total_dur, 1)),
            value=(float(round(cur_s, 1)), float(round(cur_e, 1))),
            step=0.5,
            key=f"slider_{range_key}",
            help="Kéo 2 đầu để cắt đúng đoạn hay / cao trào muốn dùng cho video.",
        )
        st.session_state[range_key] = (sel_s, sel_e)

        if sel_s <= 0.2 and sel_e >= total_dur - 0.3:
            active_clip = target_file
        else:
            active_clip = _slice_bgm_clip_for_preview(target_file, sel_s, sel_e)

        st.session_state["_active_trimmed_bgm_path"] = str(active_clip)
        mm_s, ss_s = divmod(int(sel_s), 60)
        mm_e, ss_e = divmod(int(sel_e), 60)
        st.caption(f"🎧 Nghe thử đoạn đã crop: **{mm_s:02d}:{ss_s:02d} → {mm_e:02d}:{ss_e:02d}** *(Thời lượng: {sel_e - sel_s:.1f}s)*")
        st.audio(active_clip.read_bytes(), format="audio/mp3")

# _VOICE_CLONE_AND_VOL_SINGLE_UI_
try:
    from studio_all_in_one.voice_cloner_studio import (
        EXTENDED_VI_VOICES as _EXT_VOICES,
        save_user_voice_sample as _save_v_sample,
        get_saved_voice_sample as _get_v_sample,
        synthesize_with_cloned_or_preset_voice as _synth_v_preview,
    )
    with st.expander("🎙️ Kho Giọng Đọc AI Mới & Nhân Bản Giọng Của Bạn (Voice Clone)", expanded=False):
        _vc_c1, _vc_c2 = st.columns([1.35, 1])
        with _vc_c1:
            _v_labels = [v["label"] for v in _EXT_VOICES]
            _picked_v_label = st.selectbox("Chọn phong cách giọng đọc Sub", _v_labels, index=1, key="fb7_ext_voice_style_sel")
            _picked_v_cfg = next((v for v in _EXT_VOICES if v["label"] == _picked_v_label), _EXT_VOICES[1])
            st.session_state["_active_ext_voice_cfg"] = _picked_v_cfg
        with _vc_c2:
            _tts_sub_vol = st.slider("🔊 Âm lượng giọng đọc Sub (TTS)", 0.5, 2.5, 1.35, step=0.05, key="fb7_tts_voice_vol_unique")
            st.session_state["_active_tts_voice_vol"] = float(_tts_sub_vol)

        _pv_col1, _pv_col2 = st.columns([1.2, 1.3])
        with _pv_col1:
            _sample_phrase = st.text_input(
                "Câu đọc thử nghiệm",
                value="Xin chào cả nhà, hôm nay mình review một món đồ siêu tiện lợi mà giá lại cực kỳ hời nhé!",
                key="fb7_voice_preview_text",
            )
        with _pv_col2:
            st.write("")
            if st.button("🔊 Nghe thử giọng đang chọn", key="fb7_btn_preview_voice", use_container_width=True):
                with st.spinner("Đang tạo âm thanh nghe thử..."):
                    _prev_mp3 = f"studio_all_in_one/custom_voice_sample/preview_fb7.mp3"
                    _out_prev = _synth_v_preview(_sample_phrase, _prev_mp3, _picked_v_cfg)
                    if Path(_out_prev).exists() and Path(_out_prev).stat().st_size > 500:
                        st.session_state["fb7_last_voice_preview_file"] = str(_out_prev)
                    else:
                        st.warning("Chưa tạo được file nghe thử, kiểm tra lại kết nối hoặc mẫu giọng.")

        _last_prev_f = st.session_state.get("fb7_last_voice_preview_file", "")
        if _last_prev_f and Path(_last_prev_f).exists():
            st.audio(_last_prev_f, format="audio/mp3")

        st.markdown("**🧬 Tự học & đọc theo giọng mẫu của bạn (5–30 giây giọng nói rõ, ít tạp âm):**")
        _up_v_sample = st.file_uploader("Tải lên file thu âm giọng mẫu của bạn (.wav, .mp3, .m4a)", type=["wav", "mp3", "m4a", "ogg"], key="fb7_voice_clone_uploader")
        if _up_v_sample is not None:
            _saved_ref = _save_v_sample(_up_v_sample.getvalue(), _up_v_sample.name)
            st.success(f"Đã học và lưu giọng mẫu của bạn tại `{_saved_ref}`! Chọn mục đầu tiên **🎙️ Giọng nhân bản của tôi** ở trên rồi bấm **🔊 Nghe thử giọng đang chọn**.")
        _cur_ref = _get_v_sample()
        if _cur_ref:
            st.caption("✅ Đang lưu sẵn mẫu giọng gốc của bạn:")
            st.audio(str(_cur_ref))
except Exception:
    pass


# _FB7_PREVIEW_AND_SAVE_TO_TAB8_
_latest_fb7_mp4 = None  # [Da chuyen muc Xem truoc video thanh qua sang Tab 9]

# === TAB7_ULTRA_PERF_FOOTER_START ===
try:
    _t7_total_ms = (_t7_tm.perf_counter() - _t7_page_t0) * 1000.0
    with st.expander(f"⚡ Hiệu năng Tab 7 ({_t7_total_ms:.0f} ms / lượt tải)", expanded=False):
        if st.button("🔄 Làm mới bộ đệm mạng & xem trước (Facebook / Preview)", key="btn_t7_clear_perf_cache"):
            _t7_store["net"].clear()
            _t7_store["fn"].clear()
            _t7_store["sp"].clear()
            st.rerun()
        _top_slow = sorted(_t7_run_timings, key=lambda x: x[0], reverse=True)[:10]
        if _top_slow:
            st.caption("Top tác vụ chạy trong lượt này (ms):")
            st.code("\n".join(f"{ms:7.1f} ms | {'[CACHE]' if c else '[RUN]  '} | {lb}" for ms, lb, c in _top_slow))
        else:
            st.caption("Không có tác vụ nền nặng nào chạy trong lượt này.")
except Exception:
    pass
# === TAB7_ULTRA_PERF_FOOTER_END ===

# === TAB7_BG_GDRIVE_TRIGGER_START ===
try:
    from studio_all_in_one.gdrive_sync import scan_and_enqueue_recent_tab_video as _bg_scan_tab7
    import time as _gd_tm
    if (_gd_tm.time() - float(st.session_state.get("_fb7_last_gd_scan_ts", 0.0))) >= 60.0:
        st.session_state["_fb7_last_gd_scan_ts"] = _gd_tm.time()
        _bg_scan_tab7(tab_key="tab2", only_recent_sec=1800)
except Exception:
    pass
st.caption("⚡ Video mới xuất sẽ tự động đồng bộ ngầm lên Google Drive — xem lại video thành quả & quản lý Drive tại **Tab 5 (Admin Cấu Hình)**.")
# === TAB7_BG_GDRIVE_TRIGGER_END ===
