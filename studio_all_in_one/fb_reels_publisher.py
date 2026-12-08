import base64
import json
import os
import re
import shutil
import tempfile
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import requests
import streamlit as st

from studio_all_in_one.video_remix_aio import (
    extract_combined_audio_mp3,
    remix_videos_auto,
    transcribe_and_rewrite_subs,
)

_LOCAL_DIR = Path(tempfile.gettempdir()) / "ai_video_studio_fb_reels"
_LOCAL_DIR.mkdir(parents=True, exist_ok=True)
_RULES_LOCAL_FILE = _LOCAL_DIR / "fb_link_rules.json"
_HISTORY_LOCAL_FILE = _LOCAL_DIR / "fb_post_history.json"
_GH_RULES_PATH = "presets/fb_link_rules.json"

_LOCK = threading.Lock()
_RENDER_SEM = threading.Semaphore(1)
_JOB_TTL_SEC = 4 * 3600


def _get_secret(key: str) -> str:
    val = os.environ.get(key, "")
    if val:
        return str(val).strip()
    try:
        if key in st.secrets:
            return str(st.secrets[key]).strip()
    except Exception:
        pass
    return ""


def get_fb_credentials() -> tuple[str, str]:
    page_id = _get_secret("FB_PAGE_ID")
    token = _get_secret("FB_PAGE_ACCESS_TOKEN")
    return page_id, token


def _gh_cfg() -> tuple[str, str, str]:
    token = _get_secret("GITHUB_PRESET_TOKEN")
    repo = _get_secret("GITHUB_PRESET_REPO")
    branch = _get_secret("GITHUB_PRESET_BRANCH") or "main"
    return token, repo, branch


def _gh_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _slugify_key(s: str) -> str:
    txt = unicodedata.normalize("NFD", (s or "").lower())
    txt = "".join(c for c in txt if unicodedata.category(c) != "Mn")
    txt = txt.replace("đ", "d")
    txt = re.sub(r"[^a-z0-9]+", "_", txt).strip("_")
    return txt


def load_link_rules() -> dict[str, dict[str, str]]:
    """Doc bang quy tac {folder_key: {url, comment_prefix, label}} tu GitHub hoac local."""
    token, repo, branch = _gh_cfg()
    if token and repo:
        try:
            url = f"https://api.github.com/repos/{repo}/contents/{_GH_RULES_PATH}?ref={branch}"
            r = requests.get(url, headers=_gh_headers(token), timeout=12)
            if r.status_code == 200:
                raw = base64.b64decode(r.json().get("content", "")).decode("utf-8")
                data = json.loads(raw)
                if isinstance(data, dict):
                    _RULES_LOCAL_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                    return data
        except Exception:
            pass
    if _RULES_LOCAL_FILE.exists():
        try:
            data = json.loads(_RULES_LOCAL_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {
        "default": {
            "label": "Link mặc định (khi không khớp tên thư mục)",
            "url": "",
            "comment_prefix": "🛒 Săn deal chính hãng giá mềm ở đây nha cả nhà:",
        }
    }


def save_link_rules(rules: dict[str, dict[str, str]]) -> tuple[bool, str]:
    _RULES_LOCAL_FILE.write_text(json.dumps(rules, ensure_ascii=False, indent=2), encoding="utf-8")
    token, repo, branch = _gh_cfg()
    if not (token and repo):
        return True, "Đã lưu tạm trên server (chưa cấu hình GitHub Secret)."
    try:
        api_url = f"https://api.github.com/repos/{repo}/contents/{_GH_RULES_PATH}"
        sha = None
        r_get = requests.get(f"{api_url}?ref={branch}", headers=_gh_headers(token), timeout=12)
        if r_get.status_code == 200:
            sha = r_get.json().get("sha")
        payload: dict[str, Any] = {
            "message": "Update Facebook Reels link mapping rules",
            "content": base64.b64encode(json.dumps(rules, ensure_ascii=False, indent=2).encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if sha:
            payload["sha"] = sha
        r_put = requests.put(api_url, headers=_gh_headers(token), json=payload, timeout=15)
        if r_put.status_code in (200, 201):
            return True, f"Đã đồng bộ kho link lên GitHub ({repo})."
        return False, f"GitHub HTTP {r_put.status_code}: {r_put.text[:140]}"
    except Exception as exc:
        return False, str(exc)


def resolve_product_link(
    rules: dict[str, dict[str, str]],
    folder_or_key: str = "",
    filenames: Optional[list[str]] = None,
    manual_url: str = "",
    manual_prefix: str = "",
) -> tuple[str, str, str]:
    """Tra ve (matched_rule_name, product_url, full_comment_text)."""
    m_url = (manual_url or "").strip()
    m_pref = (manual_prefix or "").strip() or "🛒 Link săn deal chính hãng ở đây nha cả nhà:"
    if m_url:
        return "Nhập tay trực tiếp", m_url, f"{m_pref} {m_url}".strip()

    candidates: list[str] = []
    if folder_or_key:
        candidates.append(_slugify_key(folder_or_key))
    for fn in filenames or []:
        stem = Path(fn).stem
        candidates.append(_slugify_key(stem))

    for k, info in rules.items():
        if k == "default":
            continue
        k_slug = _slugify_key(k)
        if not k_slug:
            continue
        url = str((info or {}).get("url") or "").strip()
        if not url:
            continue
        for cand in candidates:
            if k_slug == cand or k_slug in cand:
                pref = str((info or {}).get("comment_prefix") or m_pref).strip()
                lbl = str((info or {}).get("label") or k).strip()
                return f"{lbl} ({k})", url, f"{pref} {url}".strip()

    d_info = rules.get("default") or {}
    d_url = str(d_info.get("url") or "").strip()
    if d_url:
        d_pref = str(d_info.get("comment_prefix") or m_pref).strip()
        return "Mặc định (default)", d_url, f"{d_pref} {d_url}".strip()

    return "Không gắn link", "", ""


def publish_video_to_facebook_reels(
    mp4_path: Path,
    description: str,
    page_id: str,
    access_token: str,
    comment_with_link: str = "",
) -> dict[str, str]:
    """Dang video MP4 len Fanpage Facebook Reels (3 pha Graph API) + tu dong binh luan gan link."""
    if not mp4_path.exists() or mp4_path.stat().st_size < 1000:
        raise RuntimeError("File video MP4 không tồn tại hoặc bị rỗng.")
    pid = (page_id or "").strip()
    tok = (access_token or "").strip()
    if not pid or not tok:
        raise ValueError("Thiếu FB_PAGE_ID hoặc FB_PAGE_ACCESS_TOKEN.")

    graph_base = "https://graph.facebook.com/v21.0"
    # Pha 1: Khoi tao phien upload Reels
    r_init = requests.post(
        f"{graph_base}/{pid}/video_reels",
        data={"upload_phase": "start", "access_token": tok},
        timeout=30,
    )
    if r_init.status_code != 200:
        raise RuntimeError(f"FB Start Upload lỗi HTTP {r_init.status_code}: {r_init.text[:220]}")
    init_data = r_init.json()
    video_id = str(init_data.get("video_id") or "").strip()
    upload_url = str(init_data.get("upload_url") or f"https://rupload.facebook.com/video-upload/v21.0/{video_id}").strip()
    if not video_id:
        raise RuntimeError(f"Facebook không trả về video_id: {init_data}")

    # Pha 2: Tai du lieu nhi phan video len rupload.facebook.com
    raw_video = mp4_path.read_bytes()
    r_up = requests.post(
        upload_url,
        headers={
            "Authorization": f"OAuth {tok}",
            "offset": "0",
            "file_size": str(len(raw_video)),
            "Content-Type": "application/octet-stream",
        },
        data=raw_video,
        timeout=240,
    )
    if r_up.status_code not in (200, 201):
        raise RuntimeError(f"FB Binary Upload lỗi HTTP {r_up.status_code}: {r_up.text[:220]}")

    # Pha 3: Xuat ban Reels (PUBLISHED)
    r_fin = requests.post(
        f"{graph_base}/{pid}/video_reels",
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "description": (description or "").strip(),
            "access_token": tok,
        },
        timeout=60,
    )
    if r_fin.status_code != 200:
        raise RuntimeError(f"FB Finish/Publish lỗi HTTP {r_fin.status_code}: {r_fin.text[:220]}")

    # Pha 4: Tu dong binh luan dau tien gan link san pham (cho 4s de Facebook khoi tao post)
    comment_id = ""
    comment_note = ""
    cmt_txt = (comment_with_link or "").strip()
    if cmt_txt:
        time.sleep(4.0)
        try:
            r_cmt = requests.post(
                f"{graph_base}/{video_id}/comments",
                data={"message": cmt_txt, "access_token": tok},
                timeout=30,
            )
            if r_cmt.status_code == 200:
                comment_id = str(r_cmt.json().get("id") or "")
                comment_note = "Đã bình luận gắn link thành công"
            else:
                comment_note = f"Đăng Reels OK nhưng lỗi gắn comment link (HTTP {r_cmt.status_code})"
        except Exception as e_cmt:
            comment_note = f"Đăng Reels OK nhưng lỗi gắn comment link: {str(e_cmt)[:90]}"

    reel_url = f"https://www.facebook.com/reel/{video_id}"
    return {
        "video_id": video_id,
        "reel_url": reel_url,
        "comment_id": comment_id,
        "comment_note": comment_note,
    }


def _append_post_history(entry: dict[str, Any]) -> None:
    try:
        items = []
        if _HISTORY_LOCAL_FILE.exists():
            items = json.loads(_HISTORY_LOCAL_FILE.read_text(encoding="utf-8"))
        if not isinstance(items, list):
            items = []
        items.insert(0, entry)
        _HISTORY_LOCAL_FILE.write_text(json.dumps(items[:50], ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def load_post_history() -> list[dict[str, Any]]:
    if _HISTORY_LOCAL_FILE.exists():
        try:
            data = json.loads(_HISTORY_LOCAL_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


@dataclass
class FbReelsBgJob:
    job_id: str
    title: str
    folder_tag: str
    matched_rule: str
    product_url: str
    created_at: str
    created_ts: float
    auto_publish_fb: bool = True
    status: str = "queued"
    progress_pct: int = 5
    stage: str = "Đang chờ trong hàng đợi..."
    error: str = ""
    out_mp4: Optional[Path] = None
    work_dir: Optional[Path] = None
    ai_caption: str = ""
    reel_url: str = ""
    comment_note: str = ""


_FB_JOBS: dict[str, FbReelsBgJob] = {}


def list_fb_jobs() -> list[FbReelsBgJob]:
    with _LOCK:
        now = time.time()
        expired = [jid for jid, j in _FB_JOBS.items() if (now - j.created_ts) > _JOB_TTL_SEC and j.status in ("done", "error")]
        for jid in expired:
            jb = _FB_JOBS.pop(jid, None)
            if jb and jb.work_dir and jb.work_dir.exists():
                shutil.rmtree(jb.work_dir, ignore_errors=True)
        return sorted(_FB_JOBS.values(), key=lambda j: j.created_ts, reverse=True)


def delete_fb_job(job_id: str) -> None:
    with _LOCK:
        jb = _FB_JOBS.pop(job_id, None)
        if jb and jb.status != "running" and jb.work_dir and jb.work_dir.exists():
            shutil.rmtree(jb.work_dir, ignore_errors=True)


def _update_fb_job(job_id: str, **kwargs: Any) -> None:
    with _LOCK:
        jb = _FB_JOBS.get(job_id)
        if jb is not None:
            for k, v in kwargs.items():
                setattr(jb, k, v)


def _fb_worker_entry(
    job_id: str,
    src_paths: list[Path],
    bgm_path: Optional[Path],
    params: dict[str, Any],
) -> None:
    try:
        _update_fb_job(job_id, status="queued", progress_pct=8, stage="Đang xếp hàng trên server (an toàn khi thoát tab)...")
        with _RENDER_SEM:
            _update_fb_job(job_id, status="running", progress_pct=15, stage="Đang phân tích âm thanh & tạo sub AI...")
            subs_to_use: list[str] = list(params.get("new_subs") or [])
            caption_to_use: str = str(params.get("custom_caption") or "").strip()

            if params.get("auto_ai_rewrite") or not caption_to_use:
                work_dir = Path(params["work_dir"])
                aud_mp3 = extract_combined_audio_mp3(src_paths, work_dir / "extracted_audio.mp3", max_sec=90)
                ai_res = transcribe_and_rewrite_subs(
                    audio_mp3=aud_mp3,
                    gemini_api_key=str(params.get("gemini_api_key") or ""),
                    rewrite_style=str(params.get("rewrite_style") or "Trẻ trung, bắt trend TikTok/Reels"),
                    num_segments=int(params.get("num_segments") or 4),
                    extra_note=str(params.get("extra_note") or ""),
                    similarity_pct=int(params.get("similarity_pct") or 60),
                    previous_subs=params.get("previous_subs") or [],
                    channel_slogan=str(params.get("channel_slogan") or ""),
                )
                if params.get("auto_ai_rewrite"):
                    subs_to_use = list(ai_res.get("subs") or subs_to_use)
                if not caption_to_use:
                    caption_to_use = str(ai_res.get("caption") or "").strip()
                _update_fb_job(job_id, ai_caption=caption_to_use)

            _update_fb_job(job_id, progress_pct=42, stage="Đang lồng tiếng TTS & render video chuẩn Reels...")
            out_mp4 = Path(params["out_mp4"])
            remix_videos_auto(
                video_paths=src_paths,
                new_subs=subs_to_use,
                out_mp4=out_mp4,
                target_duration_sec=float(params.get("target_duration_sec", 18.0)),
                num_segments=int(params.get("num_segments", 4)),
                shuffle_mode=params.get("shuffle_mode"),
                use_scene_detect=bool(params.get("use_scene_detect", True)),
                mirror_flip=bool(params.get("mirror_flip", False)),
                auto_grade=True,
                color_preset=str(params.get("color_preset", "Ngẫu nhiên tự nhiên")),
                zoom_effect=bool(params.get("zoom_effect", True)),
                reframe_mode=str(params.get("reframe_mode", "crop")),
                transition_mode=str(params.get("transition_mode", "Tự động xen kẽ")),
                fade_sec=float(params.get("fade_sec", 0.25)),
                cover_old_sub=bool(params.get("cover_old_sub", False)),
                old_sub_band=tuple(params.get("old_sub_band", (72, 88))),
                hook_title=str(params.get("hook_title", "")),
                burn_sub=bool(params.get("burn_sub", True)),
                enable_tts=bool(params.get("enable_tts", True)),
                voice_label=str(params.get("voice_label", "🇻🇳 Hoài My – Nữ miền Nam (Tự nhiên)")),
                speed_pct=int(params.get("speed_pct", 0)),
                pitch_hz=int(params.get("pitch_hz", 0)),
                sub_cfg=params.get("sub_cfg"),
                wm_cfg=params.get("wm_cfg"),
                bgm_path=bgm_path,
                bgm_volume=float(params.get("bgm_volume", 0.14)),
                out_size=tuple(params.get("out_size", (720, 1280))),
                sharpen=bool(params.get("sharpen", True)),
            )

            reel_url = ""
            cmt_note = ""
            if params.get("auto_publish_fb"):
                _update_fb_job(job_id, progress_pct=82, stage="Đang tải video lên Facebook Reels & bình luận gắn link...")
                pub_res = publish_video_to_facebook_reels(
                    mp4_path=out_mp4,
                    description=caption_to_use,
                    page_id=str(params.get("fb_page_id") or ""),
                    access_token=str(params.get("fb_access_token") or ""),
                    comment_with_link=str(params.get("comment_with_link") or ""),
                )
                reel_url = pub_res.get("reel_url", "")
                cmt_note = pub_res.get("comment_note", "")
                _append_post_history({
                    "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "title": params.get("title", ""),
                    "folder_tag": params.get("folder_tag", ""),
                    "product_url": params.get("product_url", ""),
                    "reel_url": reel_url,
                    "comment_note": cmt_note,
                })

            _update_fb_job(
                job_id,
                status="done",
                progress_pct=100,
                stage="Hoàn tất & đã đăng Facebook Reels!" if params.get("auto_publish_fb") else "Hoàn tất dựng video!",
                out_mp4=out_mp4,
                reel_url=reel_url,
                comment_note=cmt_note,
            )
    except Exception as exc:
        _update_fb_job(
            job_id,
            status="error",
            progress_pct=100,
            stage="Lỗi xử lý / đăng Facebook",
            error=str(exc),
        )


def submit_fb_reels_job(
    uploaded_files: list[tuple[str, bytes]],
    bgm_file: Optional[tuple[str, bytes]],
    title: str,
    folder_tag: str,
    matched_rule: str,
    product_url: str,
    params: dict[str, Any],
) -> FbReelsBgJob:
    job_id = uuid.uuid4().hex[:8]
    work_dir = _LOCAL_DIR / f"fbreel_{job_id}"
    work_dir.mkdir(parents=True, exist_ok=True)

    src_paths: list[Path] = []
    for idx, (fname, raw_bytes) in enumerate(uploaded_files):
        ext = Path(fname or f"in_{idx}.mp4").suffix or ".mp4"
        dst = work_dir / f"src_{idx}{ext}"
        dst.write_bytes(raw_bytes)
        src_paths.append(dst)

    bgm_path: Optional[Path] = None
    if bgm_file is not None and bgm_file[1]:
        b_ext = Path(bgm_file[0] or "bgm.mp3").suffix or ".mp3"
        bgm_path = work_dir / f"bgm_custom{b_ext}"
        bgm_path.write_bytes(bgm_file[1])
    elif params.get("existing_bgm_path"):
        cand = Path(str(params["existing_bgm_path"]))
        if cand.exists():
            bgm_path = work_dir / f"bgm_lib{cand.suffix}"
            shutil.copy2(cand, bgm_path)

    out_mp4 = work_dir / f"fbreel_{job_id}.mp4"
    job_params = dict(params)
    job_params["work_dir"] = str(work_dir)
    job_params["out_mp4"] = str(out_mp4)
    job_params["title"] = title
    job_params["folder_tag"] = folder_tag
    job_params["product_url"] = product_url

    job = FbReelsBgJob(
        job_id=job_id,
        title=(title or f"Reels #{job_id}").strip()[:50],
        folder_tag=folder_tag,
        matched_rule=matched_rule,
        product_url=product_url,
        created_at=datetime.now().strftime("%H:%M:%S"),
        created_ts=time.time(),
        auto_publish_fb=bool(params.get("auto_publish_fb", True)),
        work_dir=work_dir,
    )
    with _LOCK:
        _FB_JOBS[job_id] = job

    t = threading.Thread(
        target=_fb_worker_entry,
        args=(job_id, src_paths, bgm_path, job_params),
        name=f"fb-reel-{job_id}",
        daemon=True,
    )
    t.start()
    return job