import io
def _normalize_fb_comment_image(img_path_str: str) -> str:
    try:
        from pathlib import Path as _PImg
        p = _PImg(str(img_path_str or "").strip())
        if not p.exists() or not p.is_file() or p.stat().st_size < 256:
            return ""
        from PIL import Image as _PilImg
        out_jpg = p.with_name(f"{p.stem}_fb_clean.jpg")
        with _PilImg.open(p) as im:
            im = im.convert("RGB")
            im.thumbnail((1080, 1080))
            im.save(out_jpg, format="JPEG", quality=88, optimize=True)
        return str(out_jpg) if out_jpg.exists() else ""
    except Exception:
        return ""



def _extract_valid_ea_token(val) -> str:
    if isinstance(val, dict):
        for k in ("access_token", "page_access_token", "token"):
            if val.get(k):
                val = val[k]
                break
    s = str(val or "").strip()
    m = re.search(r"(EA[A-Za-z0-9_\-|]{30,})", s)
    return m.group(1) if m else re.sub(r"[^A-Za-z0-9_\-|]", "", s)


def _strict_sanitize_fb_token(raw_token: str) -> str:
    if not raw_token:
        return ""
    s = str(raw_token).strip().strip('"').strip("'")
    m = re.search(r"(EA[A-Za-z0-9]{40,})", s)
    if m:
        return m.group(1)
    return re.sub(r"[^A-Za-z0-9]", "", s)

import random
import hashlib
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
from datetime import datetime, timedelta, timezone

_VN_TZ = timezone(timedelta(hours=7))

def _now_vn() -> datetime:
    return datetime.now(_VN_TZ), timedelta, timezone

_VN_TZ = timezone(timedelta(hours=7))

def _now_vn() -> datetime:
    return datetime.now(_VN_TZ)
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



def upload_rule_image_to_github(rule_slug: str, filename: str, img_bytes: bytes) -> tuple[bool, str]:
    """Luu anh san pham kem quy tac len GitHub Private Repo de dung lai vinh vien."""
    if not img_bytes:
        return True, ""
    ext = Path(filename or "product.jpg").suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        ext = ".jpg"
    rel_path = f"presets/fb_link_images/{rule_slug}{ext}"
    local_img = _LOCAL_DIR / f"rule_img_{rule_slug}{ext}"
    local_img.write_bytes(img_bytes)

    token, repo, branch = _gh_cfg()
    if not (token and repo):
        return True, str(local_img)
    try:
        api_url = f"https://api.github.com/repos/{repo}/contents/{rel_path}"
        sha = None
        r_get = requests.get(f"{api_url}?ref={branch}", headers=_gh_headers(token), timeout=12)
        if r_get.status_code == 200:
            sha = r_get.json().get("sha")
        payload: dict[str, Any] = {
            "message": f"Upload product image for rule {rule_slug}",
            "content": base64.b64encode(img_bytes).decode("ascii"),
            "branch": branch,
        }
        if sha:
            payload["sha"] = sha
        r_put = requests.put(api_url, headers=_gh_headers(token), json=payload, timeout=20)
        if r_put.status_code in (200, 201):
            return True, rel_path
        return False, f"GitHub HTTP {r_put.status_code}: {r_put.text[:120]}"
    except Exception as exc:
        return False, str(exc)


def fetch_rule_image_bytes(image_ref: str) -> tuple[str, bytes]:
    """Tai bytes anh tu duong dan local hoac tu GitHub Private Repo."""
    ref = (image_ref or "").strip()
    if not ref:
        return "", b""
    p_local = Path(ref)
    if p_local.exists() and p_local.is_file():
        return p_local.name, p_local.read_bytes()
    token, repo, branch = _gh_cfg()
    if token and repo and ref.startswith("presets/"):
        try:
            url = f"https://api.github.com/repos/{repo}/contents/{ref}?ref={branch}"
            r = requests.get(url, headers=_gh_headers(token), timeout=15)
            if r.status_code == 200:
                raw = base64.b64decode(r.json().get("content", ""))
                return Path(ref).name, raw
        except Exception:
            pass
    return "", b""



_DEFAULT_CMT_TEMPLATES = [
    "🛒 Link săn deal chính hãng ở đây nha cả nhà:",
    "👇 Mình để sẵn link mua chính hãng ở đây cho mọi người tiện tham khảo nha:",
    "✨ Ai đang tìm mẫu này thì xem chi tiết + giá ưu đãi tại đây nhé:",
    "🎁 Deal hời hôm nay mình ghim sẵn ở đây cho cả nhà nè:",
    "📌 Link đặt hàng chính hãng (đang có mã giảm giá) ở ngay dưới đây ạ:",
    "🛍️ Cả nhà bấm vào đây để xem đúng mẫu mình dùng trong video nha:",
    "🔥 Đang có trợ giá tốt lắm ạ, mọi người tham khảo link chính hãng ở đây nhé:",
    "💝 Mình gắn sẵn link shop uy tín ở đây để cả nhà khỏi mất công tìm nè:",
    "👉 Xem thông tin chi tiết & đặt hàng chính hãng tại đây nha mọi người:",
    "🌟 Mẫu này đang được ưu đãi, mình để link chuẩn ở đây cho ai cần nha:",
    "🛒 Ghim nhẹ chiếc link chính hãng cho cả nhà cùng săn sale nè:",
    "✨ Link sản phẩm mình để ngay đây, mọi người bấm vào xem nha:",
    "📦 Đặt hàng chính hãng tại đây để nhận ưu đãi tốt nhất nha cả nhà:",
    "👇 Ai hỏi link mẫu này thì mình để sẵn ngay bên dưới rồi nha:",
    "🎉 Săn nhanh kẻo hết mã giảm nha cả nhà, link chính hãng ở đây ạ:",
]

_GENERIC_PREFIXES = {
    "",
    "🛒 link săn deal chính hãng ở đây nha cả nhà:",
    "🛒 săn deal chính hãng giá mềm ở đây nha cả nhà:",
    "🛒 link săn deal chính hãng:",
    "(tự động random câu dẫn mỗi bài)",
}


def pick_random_comment_prefix(custom_prefix: str = "") -> str:
    clean = (custom_prefix or "").strip()
    if clean and clean.lower() not in _GENERIC_PREFIXES:
        # Neu nguoi dung nhap nhieu mau ngan cach boi dau | thi cung random luon
        choices = [c.strip() for c in clean.split("|") if c.strip()]
        if choices:
            return random.choice(choices)
    return random.choice(_DEFAULT_CMT_TEMPLATES)


def format_random_product_comment(url: str, custom_prefix: str = "") -> str:
    u = (url or "").strip()
    pref = pick_random_comment_prefix(custom_prefix)
    if not u:
        return pref
    if "{link}" in pref:
        return pref.replace("{link}", u).strip()
    return f"{pref} {u}".strip()


def resolve_product_link(
    rules: dict[str, dict[str, str]],
    folder_or_key: str = "",
    filenames: Optional[list[str]] = None,
    manual_url: str = "",
    manual_prefix: str = "",
) -> tuple[str, str, str, str]:
    """Tra ve (matched_rule_name, product_url, full_comment_text, image_ref) voi cau dan random."""
    m_url = (manual_url or "").strip()
    m_pref = (manual_prefix or "").strip()
    if m_url:
        return "Nhập tay trực tiếp", m_url, format_random_product_comment(m_url, m_pref), ""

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
        img_ref = str((info or {}).get("image_ref") or "").strip()
        if not url and not img_ref:
            continue
        for cand in candidates:
            if k_slug == cand or k_slug in cand:
                pref = str((info or {}).get("comment_prefix") or m_pref).strip()
                lbl = str((info or {}).get("label") or k).strip()
                cmt = format_random_product_comment(url, pref)
                return f"{lbl} ({k})", url, cmt, img_ref

    d_info = rules.get("default") or {}
    d_url = str(d_info.get("url") or "").strip()
    d_img = str(d_info.get("image_ref") or "").strip()
    if d_url or d_img:
        d_pref = str(d_info.get("comment_prefix") or m_pref).strip()
        cmt = format_random_product_comment(d_url, d_pref)
        return "Mặc định (default)", d_url, cmt, d_img

    return "Không gắn link", "", "", ""



def _clean_fb_token(raw_token: str) -> str:
    t = str(raw_token or "").strip().strip('"').strip("'")
    m = re.search(r"(EA[A-Za-z0-9_\-]{40,})", t)
    if m:
        return m.group(1)
    t = re.sub(r"\s+", "", t)
    return t


def _resolve_page_access_token(page_id: str, raw_token: str) -> str:
    tok = _strict_sanitize_fb_token(raw_token)
    pid = re.sub(r"[^0-9]", "", str(page_id or ""))
    if not tok or not pid:
        return tok
    try:
        r = requests.get(
            f"https://graph.facebook.com/v21.0/{pid}",
            params={"fields": "access_token", "access_token": tok},
            timeout=15,
        )
        if r.ok:
            pt = _strict_sanitize_fb_token((r.json() or {}).get("access_token") or "")
            if pt.startswith("EA") and len(pt) >= 50:
                return pt
        else:
            err_msg = ((r.json() or {}).get("error") or {}).get("message", "")
            if "Malformed" in err_msg or "Invalid OAuth" in err_msg:
                raise RuntimeError(
                    f"Token Facebook không hợp lệ hoặc đã hết hạn ({err_msg}). "
                    f"Hãy vào Graph API Explorer tạo lại User/Page Token mới và lưu lại Fanpage."
                )
    except RuntimeError:
        raise
    except Exception:
        pass
    return tok

def _resolve_fb_reels_schedule(video_state: str, scheduled_publish_time: int) -> tuple[str, int]:
    st_up = str(video_state or "PUBLISHED").strip().upper()
    ts_val = int(scheduled_publish_time or 0)
    now_ts = int(time.time())
    if st_up == "SCHEDULED":
        if ts_val < now_ts + 660:
            ts_val = now_ts + 900
        elif ts_val > now_ts + 29 * 86400:
            ts_val = now_ts + 29 * 86400
        return "SCHEDULED", ts_val
    if st_up == "DRAFT":
        return "DRAFT", 0
    return "PUBLISHED", 0
def publish_video_to_facebook_reels(
    mp4_path: Path,
    description: str,
    page_id: str,
    access_token: str,
    comment_with_link: str = "",
    comment_image_path: Optional[Path] = None,
    video_state: str = "PUBLISHED",
    enable_comment: bool = True,
    scheduled_publish_time: int = 0,
) -> dict[str, str]:
    token = _resolve_page_access_token(page_id, access_token)
    access_token = token
    """Dang video MP4 len Facebook Page Reels (PUBLISHED hoac DRAFT) + tu dong binh luan Link & Anh."""
    pid = (page_id or "").strip()
    tok = _strict_sanitize_fb_token(_clean_fb_token(access_token))
    if len(tok) < 50 or not tok.startswith("EA"):
        raise RuntimeError(f"Token Fanpage không hợp lệ hoặc bị lỗi giải mã (len={len(tok)}, prefix='{tok[:6]}'). Vui lòng xóa Fanpage đã lưu và thêm lại bằng Page Access Token mới.")
    if not pid or not tok:
        raise RuntimeError("Thiếu FB Page ID hoặc FB Page Access Token.")
    mp4_path = Path(mp4_path)
    _reels_pub_state, _reels_sched_ts = _resolve_fb_reels_schedule(video_state, scheduled_publish_time)
    if not mp4_path.exists() or mp4_path.stat().st_size < 1024:
        raise RuntimeError("File video đầu ra không hợp lệ để đăng Facebook.")

    graph_base = "https://graph.facebook.com/v21.0"
    rupload_base = "https://rupload.facebook.com/video-upload/v21.0"
    file_size = mp4_path.stat().st_size

    # Pha 1: Khoi tao phien upload Reels
    if not token or not token.startswith("EA") or len(token) < 60:
        _preview = (token[:8] + "...") if token else "(trống)"
        raise RuntimeError(
            f"Token đang lưu không phải Page Access Token của Facebook (độ dài={len(token)}, bắt đầu bằng='{_preview}'). "
            "Có thể trình duyệt đã tự điền nhầm mật khẩu hoặc bạn dán nhầm ID/Secret. "
            "Hãy mở Graph API Explorer -> chọn Fanpage -> Generate Access Token (bắt đầu bằng EAA...) -> dán vào Cấu hình Fanpage và bấm Lưu lại!"
        )
    r_init = requests.post(
        f"{graph_base}/{pid}/video_reels",
        data={"upload_phase": "start", "access_token": _extract_valid_ea_token(_strict_sanitize_fb_token(tok))},
        timeout=30,
    )
    if r_init.status_code != 200:
        raise RuntimeError(f"FB Reels Start lỗi (HTTP {r_init.status_code}) [len={len(tok)}, prefix={tok[:6]}]: {r_init.text[:220]}")
    init_data = r_init.json()
    video_id = str(init_data.get("video_id") or "").strip()
    upload_url = str(init_data.get("upload_url") or f"{rupload_base}/{video_id}").strip()
    if not video_id:
        raise RuntimeError(f"FB không trả về video_id: {init_data}")

    # Pha 2: Upload nhi phan file MP4
    with mp4_path.open("rb") as f_bin:
        r_up = requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {tok}",
                "offset": "0",
                "file_size": str(file_size),
                "Content-Type": "application/octet-stream",
            },
            data=f_bin,
            timeout=300,
        )
    if r_up.status_code not in (200, 201):
        raise RuntimeError(f"FB Reels Upload binary lỗi (HTTP {r_up.status_code}): {r_up.text[:220]}")

    # Pha 3: Xuat ban Reels (PUBLISHED hoac DRAFT)
    state_clean = "DRAFT" if str(video_state or "").upper() == "DRAFT" else "PUBLISHED"
    r_fin = requests.post(
        f"{graph_base}/{pid}/video_reels",
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": _reels_pub_state,
            **({"scheduled_publish_time": int(_reels_sched_ts)} if _reels_pub_state == "SCHEDULED" and int(_reels_sched_ts or 0) > 0 else {}),
        **({"scheduled_publish_time": int(scheduled_publish_time)} if state_clean == "SCHEDULED" and int(scheduled_publish_time or 0) > 0 else {}),
            "description": (description or "").strip(),
            "access_token": _extract_valid_ea_token(_strict_sanitize_fb_token(tok)),
        },
        timeout=60,
    )
    if r_fin.status_code != 200:
        raise RuntimeError(f"FB Reels Finish lỗi (HTTP {r_fin.status_code}): {r_fin.text[:220]}")

    # Pha 4: Xu ly binh luan Link + Anh (ban ngay neu PUBLISHED, hoac dua vao hang cho theo doi neu DRAFT)
    comment_id = ""
    comment_note = ""
    cmt_txt = (comment_with_link or "").strip()
    # Neu cmt_txt dang dung mot trong cac mau mac dinh thi random lai lan nua ngay thoi diem xuat ban
    for _tpl in _DEFAULT_CMT_TEMPLATES:
        if cmt_txt.startswith(_tpl):
            _rest_url = cmt_txt[len(_tpl):].strip()
            if _rest_url:
                cmt_txt = format_random_product_comment(_rest_url)
            break
    has_img = bool(comment_image_path and Path(str(comment_image_path)).exists() and Path(str(comment_image_path)).stat().st_size > 100)

    state_clean = _reels_pub_state
    if state_clean in ("DRAFT", "SCHEDULED"):
        _meta_chk_note = ""
        _sched_ts_disp = int(locals().get("_reels_sched_ts") or scheduled_publish_time or 0)
        _sched_vn_lbl = ""
        if state_clean == "SCHEDULED" and _sched_ts_disp > 0:
            from datetime import datetime as _dt_f, timedelta as _td_f, timezone as _tz_f
            _sched_vn_lbl = _dt_f.fromtimestamp(_sched_ts_disp, _tz_f(_td_f(hours=7))).strftime("%H:%M ngày %d/%m/%Y")
        try:
            time.sleep(2.5)
            _r_st = requests.get(
                f"{graph_base}/{video_id}",
                params={"fields": "status,permalink_url", "access_token": _extract_valid_ea_token(_strict_sanitize_fb_token(tok))},
                timeout=15,
            )
            if _r_st.status_code == 200:
                _st_d = (_r_st.json() or {}).get("status") or {}
                _errs = ((_st_d.get("processing_phase") or {}).get("errors") or []) + ((_st_d.get("publishing_phase") or {}).get("errors") or [])
                if _errs:
                    _meta_chk_note = f" ⚠️ Meta báo lỗi: {str(_errs[0])[:120]}"
        except Exception:
            pass
        if enable_comment and (cmt_txt or has_img):
            queue_draft_auto_comment(
                video_id=video_id,
                page_id=pid,
                access_token=tok,
                title=(description or "").splitlines()[0][:80],
                comment_with_link=cmt_txt,
                comment_image_local=str(comment_image_path) if has_img and comment_image_path else "",
            )
            ensure_draft_watcher_running()
            if state_clean == "SCHEDULED":
                comment_note = f"⏰ Đã lên lịch đăng Reels lúc {_sched_vn_lbl} (Video ID: {video_id}) + Đã hẹn tự động bình luận gắn Link!{_meta_chk_note}"
            else:
                comment_note = f"Đã lưu Bản nháp (Video ID: {video_id}) + Đã hẹn tự động bình luận Link & Ảnh ngay khi bạn bấm Đăng!{_meta_chk_note}"
        else:
            if state_clean == "SCHEDULED":
                comment_note = f"⏰ Đã lên lịch đăng Reels lúc {_sched_vn_lbl} (Video ID: {video_id}) — mở Meta Business Suite máy tính → Nội dung → Đã lên lịch.{_meta_chk_note}"
            else:
                comment_note = f"Đã lưu vào Bản nháp (Video ID: {video_id}) — mở Meta Business Suite máy tính → Nội dung → Bản nháp để chỉnh và bấm Đăng.{_meta_chk_note}"
    elif enable_comment and (cmt_txt or has_img):
        time.sleep(4.0)
        try:
            _ok_c, _msg_c = _post_comment_with_optional_photo(
                video_id=video_id,
                page_id=pid,
                access_token=tok,
                comment_text=cmt_txt,
                image_path=str(comment_image_path) if (has_img and comment_image_path) else "",
            )
            comment_note = _msg_c
        except Exception as e_cmt:
            comment_note = f"Đăng Reels OK nhưng lỗi bình luận: {str(e_cmt)[:90]}"

    reel_url = (
        f"https://business.facebook.com/latest/posts/scheduled_posts?asset_id={pid}"
        if state_clean == "SCHEDULED"
        else (
            f"https://business.facebook.com/latest/posts/draft_posts?asset_id={pid}"
            if state_clean == "DRAFT"
            else f"https://www.facebook.com/reel/{video_id}"
        )
    )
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
            try:
                from studio_all_in_one.gdrive_sync import smart_rename_and_index_video as _fb_ai_rn
                _fb_ctx = {
                    'script_or_sub': '\n'.join(subs_to_use) if 'subs_to_use' in locals() and isinstance(subs_to_use, list) else '',
                    'existing_title': str(params.get('hook_title') or '') if 'params' in locals() and isinstance(params, dict) else '',
                    'existing_caption': str(params.get('custom_caption') or '') if 'params' in locals() and isinstance(params, dict) else '',
                    'matched_rule': str(getattr(job, 'matched_rule', '') or '') if 'job' in locals() else '',
                }
                if 'final_mp4' in locals() and Path(str(final_mp4)).exists(): final_mp4 = _fb_ai_rn(final_mp4, _fb_ctx)
                if 'out_mp4' in locals() and Path(str(out_mp4)).exists(): out_mp4 = _fb_ai_rn(out_mp4, _fb_ctx)
            except Exception:
                pass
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
                crop_gemini_logo=bool(params.get("crop_gemini_logo", False)),
            )
            # === FB_WORKER_AUTO_RENAME_PRODUCT_START ===
            try:
                from studio_all_in_one.gdrive_sync import rename_video_by_product_name as _fb_rn_prod
                _jb_rn_ref = globals().get("_FB_JOBS", {}).get(job_id)
                _subs_rn_txt = "\n".join(subs_to_use) if ("subs_to_use" in locals() and isinstance(subs_to_use, list)) else "\n".join(params.get("new_subs") or [])
                out_mp4 = _fb_rn_prod(out_mp4, {
                    "script_or_sub": _subs_rn_txt,
                    "existing_title": str(params.get("hook_title") or ""),
                    "existing_caption": str(locals().get("caption_to_use") or params.get("custom_caption") or ""),
                    "matched_rule": str(getattr(_jb_rn_ref, "matched_rule", "") or ""),
                    "folder_tag": str(getattr(_jb_rn_ref, "folder_tag", "") or ""),
                    "gemini_api_key": str(params.get("gemini_api_key") or ""),
                })
                if out_mp4 and Path(out_mp4).exists():
                    _update_fb_job(job_id, out_mp4=str(out_mp4))
                    if _jb_rn_ref is not None and hasattr(_jb_rn_ref, "title"):
                        _jb_rn_ref.title = Path(out_mp4).name
            except Exception:
                pass
            # === FB_WORKER_AUTO_RENAME_PRODUCT_END ===

            reel_url = ""
            cmt_note = ""
            if params.get("auto_publish_fb"):
                _update_fb_job(job_id, progress_pct=82, stage="Đang tải video lên Facebook Reels & bình luận gắn link...")
                cmt_img_p = Path(params["comment_image_path"]) if params.get("comment_image_path") else None
                pub_res = publish_video_to_facebook_reels(
                    mp4_path=out_mp4,
                    description=caption_to_use,
                    page_id=str(params.get("fb_page_id") or ""),
                    access_token=str(params.get("fb_access_token") or ""),
                    comment_with_link=str(params.get("comment_with_link") or ""),
                    comment_image_path=cmt_img_p,
                    video_state=str(params.get("fb_video_state") or "PUBLISHED"),
                    scheduled_publish_time=int(params.get("fb_scheduled_ts") or params.get("scheduled_publish_ts") or 0),
                    enable_comment=bool(params.get("fb_enable_comment", True)),
                )

                reel_url = pub_res.get("reel_url", "")
                cmt_note = pub_res.get("comment_note", "")
                _append_post_history({
                    "time": _now_vn().strftime("%Y-%m-%d %H:%M:%S"),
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
    comment_image_file: Optional[tuple[str, bytes]] = None,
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

    cmt_img_saved: Optional[Path] = None
    if comment_image_file is not None and comment_image_file[1]:
        c_ext = Path(comment_image_file[0] or "cmt.jpg").suffix or ".jpg"
        cmt_img_saved = work_dir / f"cmt_product{c_ext}"
        cmt_img_saved.write_bytes(comment_image_file[1])
    elif params.get("comment_image_ref"):
        r_name, r_bytes = fetch_rule_image_bytes(str(params["comment_image_ref"]))
        if r_bytes:
            c_ext = Path(r_name or "cmt.jpg").suffix or ".jpg"
            cmt_img_saved = work_dir / f"cmt_rule{c_ext}"
            cmt_img_saved.write_bytes(r_bytes)

    out_mp4 = work_dir / f"fbreel_{job_id}.mp4"
    job_params = dict(params)
    job_params["comment_image_path"] = str(cmt_img_saved) if cmt_img_saved else ""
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
        created_at=_now_vn().strftime("%H:%M:%S"),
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

# ==============================================================================
# MULTI-PAGE VAULT (KHO FANPAGE BAO MAT BANG MA PIN)
# ==============================================================================
_PAGES_LOCAL_FILE = _LOCAL_DIR / "fb_pages_vault.json"
_GH_PAGES_PATH = "presets/fb_pages_vault.json"


def _hash_pin(pin: str) -> str:
    clean = (pin or "").strip()
    if not clean:
        return ""
    return hashlib.sha256(f"sudo_fb_salt::{clean}".encode("utf-8")).hexdigest()


def load_pages_vault() -> dict[str, dict[str, str]]:
    token, repo, branch = _gh_cfg()
    if token and repo:
        try:
            url = f"https://api.github.com/repos/{repo}/contents/{_GH_PAGES_PATH}?ref={branch}"
            r = requests.get(url, headers=_gh_headers(token), timeout=12)
            if r.status_code == 200:
                raw = base64.b64decode(r.json().get("content", "")).decode("utf-8")
                data = json.loads(raw)
                if isinstance(data, dict):
                    _PAGES_LOCAL_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                    return data
        except Exception:
            pass
    if _PAGES_LOCAL_FILE.exists():
        try:
            data = json.loads(_PAGES_LOCAL_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_pages_vault(vault: dict[str, dict[str, str]]) -> tuple[bool, str]:
    _PAGES_LOCAL_FILE.write_text(json.dumps(vault, ensure_ascii=False, indent=2), encoding="utf-8")
    token, repo, branch = _gh_cfg()
    if not (token and repo):
        return True, "Đã lưu tạm Fanpage trên server (chưa cấu hình GitHub Secret)."
    try:
        api_url = f"https://api.github.com/repos/{repo}/contents/{_GH_PAGES_PATH}"
        sha = None
        r_get = requests.get(f"{api_url}?ref={branch}", headers=_gh_headers(token), timeout=12)
        if r_get.status_code == 200:
            sha = r_get.json().get("sha")
        payload: dict[str, Any] = {
            "message": "Update protected Facebook Pages vault",
            "content": base64.b64encode(json.dumps(vault, ensure_ascii=False, indent=2).encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if sha:
            payload["sha"] = sha
        r_put = requests.put(api_url, headers=_gh_headers(token), json=payload, timeout=15)
        if r_put.status_code in (200, 201):
            return True, "Đã lưu Fanpage bảo mật lên kho đồng bộ (ẩn hoàn toàn ID & Token)."
        return False, f"GitHub HTTP {r_put.status_code}: {r_put.text[:140]}"
    except Exception as exc:
        return False, str(exc)


def add_protected_page(label: str, page_id: str, access_token: str, pin: str) -> tuple[bool, str]:
    lbl = (label or "").strip()
    pid = (page_id or "").strip()
    tok = _clean_fb_token(access_token)
    pin_clean = (pin or "").strip()
    if not lbl or not pid or not tok:
        return False, "Vui lòng nhập đủ Tên Fanpage, FB Page ID và Page Access Token."
    if len(pin_clean) < 4:
        return False, "Vui lòng đặt Mã PIN tối thiểu 4 ký tự để bảo vệ Fanpage của bạn."
    vault = load_pages_vault()
    key = _slugify_key(lbl) or f"page_{uuid.uuid4().hex[:6]}"
    vault[key] = {
        "label": lbl,
        "page_id": pid,
        "access_token": _extract_valid_ea_token(_strict_sanitize_fb_token(tok)),
        "pin_hash": _hash_pin(pin_clean),
        "added_at": _now_vn().strftime("%Y-%m-%d %H:%M"),
    }
    return save_pages_vault(vault)


def verify_and_get_page(page_key: str, pin: str) -> tuple[bool, str, str, str]:
    vault = load_pages_vault()
    info = vault.get(page_key)
    if not info:
        return False, "Không tìm thấy Fanpage đã chọn.", "", ""
    expected = str(info.get("pin_hash") or "")
    if expected and _hash_pin(pin) != expected:
        return False, "Sai mã PIN bảo vệ của Fanpage này.", "", ""
    return True, "OK", str(info.get("page_id") or ""), str(info.get("access_token") or "")


def remove_protected_page(page_key: str, pin: str) -> tuple[bool, str]:
    vault = load_pages_vault()
    info = vault.get(page_key)
    if not info:
        return False, "Không tìm thấy Fanpage."
    expected = str(info.get("pin_hash") or "")
    if expected and _hash_pin(pin) != expected:
        return False, "Sai mã PIN — không thể xóa Fanpage của người khác."
    vault.pop(page_key, None)
    return save_pages_vault(vault)


# ==============================================================================
# DRAFT AUTO-COMMENT WATCHER (THEO DOI BAN NHAP & TU BAN CMT KHI DANG)
# ==============================================================================
_DRAFT_QUEUE_FILE = _LOCAL_DIR / "pending_draft_comments.json"
_WATCHER_STARTED = False
_WATCHER_LOCK = threading.Lock()


def load_pending_draft_comments() -> dict[str, dict[str, Any]]:
    with _WATCHER_LOCK:
        if _DRAFT_QUEUE_FILE.exists():
            try:
                data = json.loads(_DRAFT_QUEUE_FILE.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {}


def _save_pending_draft_comments(data: dict[str, dict[str, Any]]) -> None:
    with _WATCHER_LOCK:
        _DRAFT_QUEUE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def queue_draft_auto_comment(
    video_id: str,
    page_id: str = "",
    access_token: str = "",
    title: str = "",
    comment_with_link: str = "",
    comment_image_local: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    """Luu thong tin ban nhap vao hang cho de tu dong binh luan ngay khi video chuyen sang PUBLISHED."""
    vid = str(video_id or kwargs.get("post_id") or "").strip()
    pid = str(page_id or "").strip()
    tok = _extract_valid_ea_token(_strict_sanitize_fb_token(access_token))
    cmt_txt = str(comment_with_link or kwargs.get("comment_text") or "").strip()
    img_path = str(comment_image_local or "").strip()

    if not vid or not tok or (not cmt_txt and not img_path):
        return {"ok": False, "reason": "Thieu video_id, token hoac noi dung binh luan"}

    persisted_img = ""
    if img_path and Path(img_path).exists():
        _norm_cimg = _normalize_fb_comment_image(str(locals().get("comment_image") or locals().get("img_path") or locals().get("image_path") or ""))
        if not _norm_cimg:
            comment_image = ""
        p_src = Path(img_path)
        p_dst = _LOCAL_DIR / f"draft_cmt_{vid}{p_src.suffix or '.jpg'}"
        try:
            shutil.copy2(p_src, p_dst)
            persisted_img = str(p_dst)
        except Exception:
            persisted_img = img_path

    queue = load_pending_draft_comments()
    queue[vid] = {
        "video_id": vid,
        "page_id": pid,
        "access_token": tok,
        "title": (title or f"Reels {vid}")[:80],
        "comment_with_link": cmt_txt,
        "comment_image_local": persisted_img,
        "created_at": _now_vn().strftime("%Y-%m-%d %H:%M:%S"),
        "created_ts": time.time(),
    }
    _save_pending_draft_comments(queue)
    return {"ok": True, "video_id": vid}


def _post_comment_with_optional_photo(
    video_id: str,
    page_id: str,
    access_token: str,
    comment_text: str,
    image_path: str = "",
) -> tuple[bool, str]:
    graph_base = "https://graph.facebook.com/v21.0"
    tok = _extract_valid_ea_token(_strict_sanitize_fb_token(access_token))
    photo_id = ""
    img_err = ""

    if image_path and Path(image_path).exists() and Path(image_path).stat().st_size > 100 and page_id:
        p_img = Path(image_path)
        mime_guess = "image/png" if p_img.suffix.lower() == ".png" else "image/jpeg"
        try:
            with p_img.open("rb") as f_img:
                r_photo = requests.post(
                    f"{graph_base}/{page_id}/photos",
                    data={"published": "false", "access_token": tok},
                    files={"source": (p_img.name, f_img, mime_guess)},
                    timeout=45,
                )
            if r_photo.status_code == 200:
                photo_id = str(r_photo.json().get("id") or "").strip()
            else:
                img_err = f" (loi anh HTTP {r_photo.status_code})"
        except Exception as e_img:
            img_err = f" (loi anh: {str(e_img)[:60]})"

    payload: dict[str, str] = {"access_token": tok}
    if comment_text:
        payload["message"] = comment_text
    if photo_id:
        payload["attachment_id"] = photo_id

    r_cmt = requests.post(f"{graph_base}/{video_id}/comments", data=payload, timeout=30)
    if r_cmt.status_code == 200:
        note = "Da ban binh luan gan link + anh san pham thanh cong" if photo_id else f"Da ban binh luan gan link thanh cong{img_err}"
        return True, note
    return False, f"HTTP {r_cmt.status_code}: {r_cmt.text[:140]}"


def check_and_flush_published_drafts(target_video_id: Optional[str] = None) -> list[str]:
    """Kiem tra trang thai cac video DRAFT qua Graph API; neu da dang (hoac ep ban tay) thi dang binh luan."""
    queue = load_pending_draft_comments()
    if not queue:
        return []

    logs: list[str] = []
    changed = False
    graph_base = "https://graph.facebook.com/v21.0"
    now = time.time()

    for vid, item in list(queue.items()):
        if target_video_id and vid != target_video_id:
            continue

        if not target_video_id and (now - float(item.get("created_ts") or now)) > 7 * 86400:
            queue.pop(vid, None)
            changed = True
            continue

        tok = _extract_valid_ea_token(_strict_sanitize_fb_token(item.get("access_token") or ""))
        pid = str(item.get("page_id") or "").strip()
        try:
            _def_pid, _def_tok = get_fb_credentials()
            if _def_tok and (not pid or pid == str(_def_pid or "").strip()):
                tok = _extract_valid_ea_token(_strict_sanitize_fb_token(_def_tok)) or tok
        except Exception:
            pass
        is_ready = bool(target_video_id == vid)

        if not is_ready:
            try:
                r_chk = requests.get(
                    f"{graph_base}/{vid}",
                    params={"fields": "status,published,permalink_url", "access_token": tok},
                    timeout=15,
                )
                if r_chk.status_code == 200:
                    j_data = r_chk.json() or {}
                    v_status = str((j_data.get("status") or {}).get("video_status") or "").lower()
                    is_pub = bool(j_data.get("published"))
                    if is_pub or v_status in ("ready", "published"):
                        is_ready = True
            except Exception:
                pass

        if is_ready:
            ok_cmt, note_cmt = _post_comment_with_optional_photo(
                video_id=vid,
                page_id=pid,
                access_token=tok,
                comment_text=str(item.get("comment_with_link") or ""),
                image_path=str(item.get("comment_image_local") or ""),
            )
            title_lbl = item.get("title") or vid
            if ok_cmt:
                logs.append(f"✅ [{title_lbl}] {note_cmt}")
                img_local = item.get("comment_image_local")
                if img_local and Path(img_local).exists():
                    try:
                        Path(img_local).unlink()
                    except Exception:
                        pass
                queue.pop(vid, None)
                changed = True
            elif target_video_id == vid:
                logs.append(f"⚠️ [{title_lbl}] Chua ban duoc binh luan (co the video chua bam Dang tren FB): {note_cmt}")

    if changed:
        _save_pending_draft_comments(queue)
    return logs


_FB_RATE_LIMIT_UNTIL = 0.0

def ensure_draft_watcher_running() -> None:
    """Khoi chay luong nen kiem tra ban nhap moi 10 phut (co circuit-breaker chong loi #80001)."""
    import os as _os_w
    if str(_os_w.environ.get("FB_DISABLE_DRAFT_WATCHER", "")).strip().lower() in ("1", "true", "yes"):
        return
    global _WATCHER_STARTED
    with _WATCHER_LOCK:
        if _WATCHER_STARTED:
            return
        _WATCHER_STARTED = True

    def _watcher_loop() -> None:
        global _FB_RATE_LIMIT_UNTIL
        while True:
            time.sleep(1200)
            if time.time() < _FB_RATE_LIMIT_UNTIL:
                continue
            try:
                _res_logs = check_and_flush_published_drafts() or []
                _joined = " ".join(str(x) for x in _res_logs).lower()
                if any(k in _joined for k in ("80001", "too many calls", "rate limit", "368", "http 429")):
                    _FB_RATE_LIMIT_UNTIL = time.time() + 7200  # Tam dung 2 gio khi dinh rate limit
            except Exception as _ew:
                _es = str(_ew).lower()
                if any(k in _es for k in ("80001", "too many calls", "rate limit", "368", "429")):
                    _FB_RATE_LIMIT_UNTIL = time.time() + 7200

    t = threading.Thread(target=_watcher_loop, name="fb-draft-cmt-watcher", daemon=True)
    t.start()

# _FB_DEEP_SECRET_PATCH_
try:
    from studio_all_in_one.admin_config import _read_base_secret as _ac_read_secret
    def _get_secret(key: str) -> str:
        return _ac_read_secret(key)
except Exception:
    pass

# _FB_GIT_REPO_LOCAL_FALLBACK_
try:
    from studio_all_in_one.admin_config import get_secret as _ac_get_secret_git
    def get_fb_credentials() -> tuple[str, str]:
        return _ac_get_secret_git("FB_PAGE_ID"), _ac_get_secret_git("FB_PAGE_ACCESS_TOKEN")
except Exception:
    pass


# === CACHE_FB_API_SPEEDUP_START ===
try:
    import streamlit as _st_fb_c
    for _fn_n in ("get_managed_pages", "fetch_fanpages", "verify_fb_token", "check_fb_token"):
        if _fn_n in globals() and callable(globals()[_fn_n]):
            _orig_fb_fn = globals()[_fn_n]
            globals()[_fn_n] = _st_fb_c.cache_data(ttl=300, show_spinner=False)(_orig_fb_fn)
except Exception:
    pass
# === CACHE_FB_API_SPEEDUP_END ===

# === REELS_POST_ID_COMMENT_FIX_START ===
def _resolve_reels_comment_targets(video_id: str, page_id: str, token: str) -> list[str]:
    """Tim tat ca ID hop le de binh luan duoi Reels (post_id tren feed/published_posts, page_id_post_id, video_id)."""
    graph_base = "https://graph.facebook.com/v21.0"
    targets: list[str] = []
    vid = str(video_id or "").strip()
    pid = str(page_id or "").strip()

    def _add(x: str):
        s = str(x or "").strip()
        if s and s not in targets:
            targets.append(s)

    try:
        r_v = requests.get(
            f"{graph_base}/{vid}",
            params={"fields": "id,post_id,permalink_url,status", "access_token": token},
            timeout=15,
        )
        if r_v.status_code != 200 and any(k in (r_v.text or "").lower() for k in ("80001", "too many calls", "rate limit")):
            return targets
        if r_v.status_code == 200:
            jd = r_v.json() or {}
            post_id = str(jd.get("post_id") or "").strip()
            if post_id:
                _add(post_id)
                if pid and "_" not in post_id:
                    _add(f"{pid}_{post_id}")
            perma = str(jd.get("permalink_url") or "").strip()
            m_reel = re.search(r"/reel/(\d+)", perma)
            if m_reel:
                _add(m_reel.group(1))
    except Exception:
        pass

    if pid:
        for edge in ("published_posts", "feed", "video_reels"):
            try:
                fields_q = "id,post_id,permalink_url,attachments{target{id},url}" if edge != "video_reels" else "id,post_id,permalink_url,status"
                r_ed = requests.get(
                    f"{graph_base}/{pid}/{edge}",
                    params={"fields": fields_q, "limit": 20, "access_token": token},
                    timeout=15,
                )
                if r_ed.status_code == 200:
                    for item in (r_ed.json() or {}).get("data") or []:
                        raw_str = json.dumps(item)
                        if vid in raw_str:
                            item_id = str(item.get("id") or "").strip()
                            p_sub = str(item.get("post_id") or "").strip()
                            if p_sub:
                                _add(f"{pid}_{p_sub}" if "_" not in p_sub else p_sub)
                                _add(p_sub)
                            if item_id and item_id != vid:
                                _add(item_id)
            except Exception:
                pass

    _add(vid)
    return targets


def _post_comment_with_optional_photo(
    video_id: str,
    page_id: str,
    access_token: str,
    comment_text: str,
    image_path: str = "",
) -> tuple[bool, str]:
    """Thu ban binh luan vao dung post_id cua Reels (va fallback video_id) kem anh san pham."""
    graph_base = "https://graph.facebook.com/v21.0"
    tok = _extract_valid_ea_token(_strict_sanitize_fb_token(access_token))
    if not tok:
        return False, "Thieu Page Access Token hop le"

    photo_id = ""
    img_err = ""
    if image_path and Path(image_path).exists() and Path(image_path).stat().st_size > 100 and page_id:
        p_img = Path(image_path)
        mime_guess = "image/png" if p_img.suffix.lower() == ".png" else "image/jpeg"
        try:
            with p_img.open("rb") as f_img:
                r_photo = requests.post(
                    f"{graph_base}/{page_id}/photos",
                    data={"published": "false", "access_token": tok},
                    files={"source": (p_img.name, f_img, mime_guess)},
                    timeout=45,
                )
            if r_photo.status_code == 200:
                photo_id = str(r_photo.json().get("id") or "").strip()
            else:
                img_err = f" (anh loi HTTP {r_photo.status_code})"
        except Exception as e_img:
            img_err = f" (anh loi: {str(e_img)[:50]})"

    targets = _resolve_reels_comment_targets(video_id, page_id, tok)
    last_err = ""
    for tid in targets:
        payload: dict[str, str] = {"access_token": tok}
        if comment_text:
            payload["message"] = comment_text
        if photo_id:
            payload["attachment_id"] = photo_id
        try:
            r_cmt = requests.post(f"{graph_base}/{tid}/comments", data=payload, timeout=30)
            if r_cmt.status_code == 200:
                note = (
                    f"Đã bắn bình luận gắn link + ảnh sản phẩm thành công (ID: {tid})"
                    if photo_id
                    else f"Đã bắn bình luận gắn link thành công (ID: {tid}){img_err}"
                )
                return True, note
            last_err = f"ID {tid} -> HTTP {r_cmt.status_code}: {r_cmt.text[:140]}"
        except Exception as ex_c:
            last_err = f"ID {tid} -> {str(ex_c)[:100]}"

    return False, f"Không bắn được bình luận ({last_err})"


def check_and_flush_published_drafts(target_video_id: Optional[str] = None) -> list[str]:
    """Kiem tra ban nhap qua Graph API; khi bam nut 'Ban CMT ngay' se ep ban binh luan vao dung Reels."""
    queue = load_pending_draft_comments()
    if not queue:
        return []

    logs: list[str] = []
    changed = False
    graph_base = "https://graph.facebook.com/v21.0"
    now = time.time()

    for vid, item in list(queue.items()):
        if target_video_id and vid != target_video_id:
            continue

        if not target_video_id and (now - float(item.get("created_ts") or now)) > 7 * 86400:
            queue.pop(vid, None)
            changed = True
            continue

        tok = _extract_valid_ea_token(_strict_sanitize_fb_token(item.get("access_token") or ""))
        pid = str(item.get("page_id") or "").strip()
        if not tok and pid:
            try:
                _, _, _, fallback_tok = verify_and_get_page(pid, "")
                tok = fallback_tok or tok
            except Exception:
                pass
        if not tok:
            try:
                _, tok = get_fb_credentials()
            except Exception:
                pass

        is_manual_force = bool(target_video_id == vid)
        is_ready = is_manual_force

        if not is_ready:
            try:
                r_chk = requests.get(
                    f"{graph_base}/{vid}",
                    params={"fields": "status,published,permalink_url", "access_token": tok},
                    timeout=15,
                )
                if r_chk.status_code == 200:
                    jd = r_chk.json() or {}
                    st_str = json.dumps(jd.get("status") or {}).lower()
                    if jd.get("published") is True or "published" in st_str:
                        is_ready = True
            except Exception:
                pass

        if is_ready:
            ok_c, msg_c = _post_comment_with_optional_photo(
                video_id=vid,
                page_id=pid,
                access_token=tok,
                comment_text=str(item.get("comment_with_link") or "").strip(),
                image_path=str(item.get("comment_image_local") or "").strip(),
            )
            title_lbl = item.get("title") or vid
            if ok_c:
                logs.append(f"✅ [{title_lbl}]: {msg_c}")
                queue.pop(vid, None)
                changed = True
            else:
                logs.append(f"⚠️ [{title_lbl}]: {msg_c}")

    if changed:
        _save_pending_draft_comments(queue)
    return logs
# === REELS_POST_ID_COMMENT_FIX_END ===

# === REELS_COMMENT_IMG_V2_START ===
def _prepare_clean_fb_comment_jpg(image_path: str) -> Optional[Path]:
    """Chuyen moi anh dinh kem (.webp/.png/RGBA/CMYK) thanh JPEG RGB chuan <= 1080px de Meta luon chap nhan."""
    try:
        s = str(image_path or "").strip()
        if not s:
            return None
        src_p = Path(s)
        if not src_p.exists() or not src_p.is_file() or src_p.stat().st_size < 100:
            return None
        from PIL import Image as _FbPilImg
        out_jpg = src_p.with_name(f"{src_p.stem}_fb_cmt_rgb.jpg")
        with _FbPilImg.open(src_p) as im:
            if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                bg = _FbPilImg.new("RGB", im.size, (255, 255, 255))
                im_rgba = im.convert("RGBA")
                bg.paste(im_rgba, mask=im_rgba.split()[-1])
                im_rgb = bg
            else:
                im_rgb = im.convert("RGB")
            im_rgb.thumbnail((1080, 1080))
            im_rgb.save(out_jpg, format="JPEG", quality=90, optimize=True)
        return out_jpg if (out_jpg.exists() and out_jpg.stat().st_size > 100) else src_p
    except Exception:
        p_fb = Path(str(image_path or ""))
        return p_fb if (p_fb.exists() and p_fb.stat().st_size > 100) else None


def _post_comment_with_optional_photo(
    video_id: str,
    page_id: str,
    access_token: str,
    comment_text: str,
    image_path: str = "",
) -> tuple[bool, str]:
    """Ban binh luan kem anh san pham (chuan hoa JPEG RGB -> thu /photos+attachment_id -> fallback source truc tiep)."""
    graph_base = "https://graph.facebook.com/v21.0"
    tok = _extract_valid_ea_token(_strict_sanitize_fb_token(access_token))
    if not tok:
        return False, "Thiếu Page Access Token hợp lệ"

    clean_jpg = _prepare_clean_fb_comment_jpg(image_path) if image_path else None
    photo_id = ""
    img_err = ""

    # Buoc 1: Thu upload anh an len /{page_id}/photos de lay attachment_id
    if clean_jpg is not None and page_id:
        try:
            with clean_jpg.open("rb") as f_img:
                r_photo = requests.post(
                    f"{graph_base}/{page_id}/photos",
                    data={"published": "false", "access_token": tok},
                    files={"source": ("comment_product.jpg", f_img, "image/jpeg")},
                    timeout=45,
                )
            if r_photo.status_code == 200:
                photo_id = str(r_photo.json().get("id") or "").strip()
            else:
                img_err = f" (upload /photos HTTP {r_photo.status_code}: {r_photo.text[:80]})"
        except Exception as e_img:
            img_err = f" (upload /photos lỗi: {str(e_img)[:60]})"

    targets = _resolve_reels_comment_targets(video_id, page_id, tok) if "_resolve_reels_comment_targets" in globals() else [str(video_id)]
    last_err = ""

    for tid in targets:
        # Chien luoc A: Ban comment kem attachment_id (neu da co photo_id)
        if photo_id:
            payload_a: dict[str, str] = {"access_token": tok, "attachment_id": photo_id}
            if comment_text:
                payload_a["message"] = comment_text
            try:
                r_a = requests.post(f"{graph_base}/{tid}/comments", data=payload_a, timeout=30)
                if r_a.status_code == 200:
                    return True, f"Đã bình luận gắn link + ảnh sản phẩm thành công (ID: {tid})"
                last_err = f"ID {tid} (attachment_id) -> HTTP {r_a.status_code}: {r_a.text[:120]}"
            except Exception as ex_a:
                last_err = f"ID {tid} -> {str(ex_a)[:90]}"

        # Chien luoc B: Fallback upload truc tiep file anh vao /{tid}/comments (khong qua /photos)
        if clean_jpg is not None:
            payload_b: dict[str, str] = {"access_token": tok}
            if comment_text:
                payload_b["message"] = comment_text
            try:
                with clean_jpg.open("rb") as f_img2:
                    r_b = requests.post(
                        f"{graph_base}/{tid}/comments",
                        data=payload_b,
                        files={"source": ("comment_product.jpg", f_img2, "image/jpeg")},
                        timeout=45,
                    )
                if r_b.status_code == 200:
                    return True, f"Đã bình luận gắn link + ảnh sản phẩm thành công (upload trực tiếp, ID: {tid})"
                last_err = f"ID {tid} (direct source) -> HTTP {r_b.status_code}: {r_b.text[:120]}"
            except Exception as ex_b:
                last_err = f"ID {tid} -> {str(ex_b)[:90]}"

        # Chien luoc C: Chi text + link (neu khong co anh hoac ca 2 cach gui anh deu bi Meta tu choi)
        if comment_text:
            payload_c: dict[str, str] = {"access_token": tok, "message": comment_text}
            try:
                r_c = requests.post(f"{graph_base}/{tid}/comments", data=payload_c, timeout=30)
                if r_c.status_code == 200:
                    if clean_jpg is not None:
                        return True, f"Đã bình luận gắn link (không kèm được ảnh: {img_err or last_err})"
                    return True, f"Đã bình luận gắn link thành công (ID: {tid})"
                last_err = f"ID {tid} (text) -> HTTP {r_c.status_code}: {r_c.text[:120]}"
            except Exception as ex_c:
                last_err = f"ID {tid} -> {str(ex_c)[:90]}"

    return False, f"Không bắn được bình luận ({last_err})"
# === REELS_COMMENT_IMG_V2_END ===

# === GH_ACTIONS_247_COMMENT_SYNC_START ===
_GH_PENDING_CMT_REL = "presets/pending_fb_comments.dat"
_GH_PENDING_CMT_FILE = Path(__file__).resolve().parent.parent / _GH_PENDING_CMT_REL


def _encode_pending_cmt_dat(data: dict) -> str:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    b64 = base64.b64encode(raw).decode("ascii")
    return "CMTQ1:" + b64[::-1]


def _decode_pending_cmt_dat(text: str) -> dict:
    try:
        s = str(text or "").strip()
        if s.startswith("CMTQ1:"):
            raw = base64.b64decode(s[6:][::-1]).decode("utf-8")
            obj = json.loads(raw)
            if isinstance(obj, dict):
                return obj
    except Exception:
        pass
    return {}


def _compress_cmt_image_to_b64(img_path: str) -> str:
    try:
        s = str(img_path or "").strip()
        if not s:
            return ""
        p = Path(s)
        if not p.exists() or not p.is_file() or p.stat().st_size < 100:
            return ""
        from PIL import Image as _PilCmt
        with _PilCmt.open(p) as im:
            if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                bg = _PilCmt.new("RGB", im.size, (255, 255, 255))
                im_rgba = im.convert("RGBA")
                bg.paste(im_rgba, mask=im_rgba.split()[-1])
                im_rgb = bg
            else:
                im_rgb = im.convert("RGB")
            im_rgb.thumbnail((900, 900))
            buf = io.BytesIO()
            im_rgb.save(buf, format="JPEG", quality=82, optimize=True)
            return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return ""


def _materialize_cmt_image_from_item(vid: str, item: dict) -> str:
    local_p = str(item.get("comment_image_local") or "").strip()
    if local_p and Path(local_p).exists() and Path(local_p).stat().st_size > 100:
        return local_p
    b64_img = str(item.get("comment_image_b64") or "").strip()
    if b64_img:
        try:
            raw_jpg = base64.b64decode(b64_img)
            if len(raw_jpg) > 100:
                _LOCAL_DIR.mkdir(parents=True, exist_ok=True)
                out_jpg = _LOCAL_DIR / f"gh_cmt_img_{vid}.jpg"
                out_jpg.write_bytes(raw_jpg)
                return str(out_jpg)
        except Exception:
            pass
    return ""


def _get_gh_cmt_sync_cfg() -> tuple[str, str, str]:
    tok = ""
    repo = "hacongdong95/ai-video-studio"
    branch = "main"
    try:
        from studio_all_in_one.admin_config import get_secret as _gs_c
        for k_name in ("GITHUB_PRESET_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
            v = str(_gs_c(k_name) or "").strip()
            if v:
                tok = v
                break
        repo = str(_gs_c("GITHUB_PRESET_REPO") or repo).strip()
        branch = str(_gs_c("GITHUB_PRESET_BRANCH") or branch).strip()
    except Exception:
        pass
    if not tok:
        for k_env in ("GITHUB_PRESET_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
            v = str(os.environ.get(k_env) or "").strip()
            if v:
                tok = v
                break
    return tok, repo, branch


def _push_pending_cmt_dat_to_github(encoded_text: str) -> bool:
    if os.environ.get("GITHUB_ACTIONS", "").lower() == "true":
        return False
    tok, repo, branch = _get_gh_cmt_sync_cfg()
    if not tok or not repo:
        return False
    try:
        api_url = f"https://api.github.com/repos/{repo}/contents/{_GH_PENDING_CMT_REL}"
        headers = {
            "Authorization": f"Bearer {tok}",
            "Accept": "application/vnd.github+json",
        }
        sha = None
        r_get = requests.get(f"{api_url}?ref={branch}", headers=headers, timeout=10)
        if r_get.status_code == 200:
            sha = (r_get.json() or {}).get("sha")
        payload = {
            "message": "Sync pending Facebook Reels auto-comments queue [skip ci]",
            "content": base64.b64encode(encoded_text.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if sha:
            payload["sha"] = sha
        r_put = requests.put(api_url, headers=headers, json=payload, timeout=12)
        return r_put.status_code in (200, 201)
    except Exception:
        return False


def _pull_pending_cmt_dat_from_github() -> dict:
    if os.environ.get("GITHUB_ACTIONS", "").lower() == "true":
        return {}
    tok, repo, branch = _get_gh_cmt_sync_cfg()
    if not tok or not repo:
        return {}
    try:
        api_url = f"https://api.github.com/repos/{repo}/contents/{_GH_PENDING_CMT_REL}"
        headers = {
            "Authorization": f"Bearer {tok}",
            "Accept": "application/vnd.github+json",
        }
        r_get = requests.get(f"{api_url}?ref={branch}", headers=headers, timeout=10)
        if r_get.status_code == 200:
            b64_c = str((r_get.json() or {}).get("content") or "").replace("\n", "")
            if b64_c:
                return _decode_pending_cmt_dat(base64.b64decode(b64_c).decode("utf-8"))
    except Exception:
        pass
    return {}


def load_pending_draft_comments() -> dict[str, dict[str, Any]]:
    with _WATCHER_LOCK:
        merged: dict[str, dict[str, Any]] = {}
        if _GH_PENDING_CMT_FILE.exists():
            try:
                merged.update(_decode_pending_cmt_dat(_GH_PENDING_CMT_FILE.read_text(encoding="utf-8")))
            except Exception:
                pass
        if _DRAFT_QUEUE_FILE.exists():
            try:
                d_loc = json.loads(_DRAFT_QUEUE_FILE.read_text(encoding="utf-8"))
                if isinstance(d_loc, dict):
                    merged.update(d_loc)
            except Exception:
                pass
        if not merged and os.environ.get("GITHUB_ACTIONS", "").lower() != "true":
            remote_d = _pull_pending_cmt_dat_from_github()
            if remote_d:
                merged.update(remote_d)
                try:
                    _GH_PENDING_CMT_FILE.parent.mkdir(parents=True, exist_ok=True)
                    _GH_PENDING_CMT_FILE.write_text(_encode_pending_cmt_dat(merged), encoding="utf-8")
                except Exception:
                    pass
        return merged


def _save_pending_draft_comments(data: dict[str, dict[str, Any]]) -> None:
    with _WATCHER_LOCK:
        clean_data = data if isinstance(data, dict) else {}
        _LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        _DRAFT_QUEUE_FILE.write_text(json.dumps(clean_data, ensure_ascii=False, indent=2), encoding="utf-8")
        encoded = _encode_pending_cmt_dat(clean_data)
        _GH_PENDING_CMT_FILE.parent.mkdir(parents=True, exist_ok=True)
        _GH_PENDING_CMT_FILE.write_text(encoded, encoding="utf-8")
    _push_pending_cmt_dat_to_github(encoded)


def queue_draft_auto_comment(
    video_id: str,
    page_id: str = "",
    access_token: str = "",
    title: str = "",
    comment_with_link: str = "",
    comment_image_local: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    """Luu hang doi tu dong binh luan + anh nen JPEG Base64 va dong bo len GitHub cho GitHub Actions 24/7."""
    vid = str(video_id or kwargs.get("post_id") or "").strip()
    pid = str(page_id or "").strip()
    tok = _extract_valid_ea_token(_strict_sanitize_fb_token(access_token))
    cmt_txt = str(comment_with_link or kwargs.get("comment_text") or "").strip()
    img_path = str(comment_image_local or "").strip()

    if not vid or (not cmt_txt and not img_path):
        return {"ok": False, "reason": "Thieu video_id hoac noi dung binh luan"}

    persisted_img = ""
    img_b64 = ""
    if img_path and Path(img_path).exists() and Path(img_path).stat().st_size > 100:
        p_src = Path(img_path)
        _LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        p_dst = _LOCAL_DIR / f"draft_cmt_{vid}{p_src.suffix or '.jpg'}"
        try:
            shutil.copy2(p_src, p_dst)
            persisted_img = str(p_dst)
        except Exception:
            persisted_img = img_path
        img_b64 = _compress_cmt_image_to_b64(persisted_img)

    # Khong luu du thua token mac dinh vao file queue (runner se doc tu runtime_secrets.dat)
    tok_to_store = tok
    try:
        def_pid, def_tok = get_fb_credentials()
        if def_tok and tok == _extract_valid_ea_token(_strict_sanitize_fb_token(def_tok)) and (not pid or pid == str(def_pid or "").strip()):
            tok_to_store = ""
    except Exception:
        pass

    queue = load_pending_draft_comments()
    queue[vid] = {
        "video_id": vid,
        "page_id": pid,
        "access_token": tok_to_store,
        "title": (title or f"Reels {vid}")[:80],
        "comment_with_link": cmt_txt,
        "comment_image_local": persisted_img,
        "comment_image_b64": img_b64,
        "created_at": _now_vn().strftime("%Y-%m-%d %H:%M:%S"),
        "created_ts": time.time(),
    }
    _save_pending_draft_comments(queue)
    return {"ok": True, "video_id": vid}


def _check_fb_reel_live_status(video_id: str, page_id: str, token: str) -> tuple[bool, str]:
    """Kiem tra xem Reels hen lich / ban nhap da len song cong khai chua; tra ve (is_live, post_id_neu_co)."""
    graph_base = "https://graph.facebook.com/v21.0"
    post_id_found = ""
    try:
        r_chk = requests.get(
            f"{graph_base}/{video_id}",
            params={"fields": "status,published,permalink_url,post_id", "access_token": token},
            timeout=15,
        )
        if r_chk.status_code == 200:
            jd = r_chk.json() or {}
            post_id_found = str(jd.get("post_id") or "").strip()
            if jd.get("published") is True:
                return True, post_id_found
            st_obj = jd.get("status") or {}
            pub_phase = st_obj.get("publishing_phase") or {}
            pub_status = str(pub_phase.get("publish_status") or "").strip().lower()
            if pub_status == "published":
                return True, post_id_found
            if pub_status in ("scheduled", "draft", "unpublished"):
                return False, post_id_found
            if str(st_obj.get("video_status") or "").strip().lower() == "ready" and str(jd.get("permalink_url") or "").strip():
                if not pub_status:
                    return True, post_id_found
    except Exception:
        pass

    if page_id:
        try:
            r_list = requests.get(
                f"{graph_base}/{page_id}/video_reels",
                params={"fields": "id,status", "limit": 15, "access_token": token},
                timeout=15,
            )
            if r_list.status_code == 200:
                for it in (r_list.json() or {}).get("data") or []:
                    if str(it.get("id") or "") == str(video_id):
                        p_st = str(((it.get("status") or {}).get("publishing_phase") or {}).get("status") or "").lower()
                        p_pub = str(((it.get("status") or {}).get("publishing_phase") or {}).get("publish_status") or "").lower()
                        if p_pub == "published" or (p_st == "complete" and p_pub not in ("scheduled", "draft", "unpublished")):
                            return True, post_id_found
        except Exception:
            pass
    return False, post_id_found


def check_and_flush_published_drafts(target_video_id: Optional[str] = None) -> list[str]:
    """Kiem tra hang doi Reels hen lich/ban nhap; khi da cong khai thi tu giai nen anh & ban binh luan."""
    queue = load_pending_draft_comments()
    if not queue:
        return []

    logs: list[str] = []
    changed = False
    now = time.time()
    checked_cnt = 0
    max_per_run = 8 if not target_video_id else 9999

    for vid, item in list(queue.items()):
        if not target_video_id and checked_cnt >= max_per_run:
            break
        if target_video_id and vid != target_video_id:
            continue

        if not target_video_id and (now - float(item.get("created_ts") or now)) > 31 * 86400:
            queue.pop(vid, None)
            changed = True
            continue

        tok = _extract_valid_ea_token(_strict_sanitize_fb_token(item.get("access_token") or ""))
        pid = str(item.get("page_id") or "").strip()
        if not tok:
            try:
                def_pid, def_tok = get_fb_credentials()
                tok = _extract_valid_ea_token(_strict_sanitize_fb_token(def_tok or ""))
                if not pid:
                    pid = str(def_pid or "").strip()
            except Exception:
                pass
        if not tok:
            logs.append(f"⚠️ [{item.get('title') or vid}]: Thiếu Page Access Token hợp lệ")
            continue

        is_ready = bool(target_video_id == vid)
        live_post_id = ""
        if not is_ready:
            checked_cnt += 1
            is_ready, live_post_id = _check_fb_reel_live_status(vid, pid, tok)
            if not target_video_id:
                time.sleep(1.5)
        if not is_ready:
            continue

        img_ready = _materialize_cmt_image_from_item(vid, item)
        cmt_body = str(item.get("comment_with_link") or "").strip()
        ok_c, msg_c = _post_comment_with_optional_photo(
            video_id=vid,
            page_id=pid,
            access_token=tok,
            comment_text=cmt_body,
            image_path=img_ready,
        )
        # Du phong: neu ban vao video_id that bai ma co post_id -> thu ban thang vao post_id
        if not ok_c and live_post_id and live_post_id != vid:
            ok_c2, msg_c2 = _post_comment_with_optional_photo(
                video_id=live_post_id,
                page_id=pid,
                access_token=tok,
                comment_text=cmt_body,
                image_path=img_ready,
            )
            if ok_c2:
                ok_c, msg_c = ok_c2, msg_c2

        if not ok_c and any(k in str(msg_c).lower() for k in ("80001", "too many calls", "rate limit", "368", "429")):
            logs.append(f"⏸️ Tạm dừng quét do Facebook giới hạn tần suất (#80001): {msg_c}")
            break
        title_lbl = item.get("title") or vid
        if ok_c:
            logs.append(f"✅ [{title_lbl}]: {msg_c}")
            queue.pop(vid, None)
            changed = True
        else:
            logs.append(f"⚠️ [{title_lbl}]: {msg_c}")

    if changed:
        _save_pending_draft_comments(queue)
    return logs
# === GH_ACTIONS_247_COMMENT_SYNC_END ===
