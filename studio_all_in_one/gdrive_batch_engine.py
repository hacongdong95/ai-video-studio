from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

VN_TZ = timezone(timedelta(hours=7))
ROOT_DIR = Path(__file__).resolve().parent.parent
STATE_FILE = ROOT_DIR / "data" / "gdrive_batch_state.json"
DEFAULT_SRC_URL = "https://drive.google.com/drive/folders/1Q7djOh4EkYHmgqG0yIDd1m96wBD1DKcT?usp=drive_link"
DEFAULT_DST_URL = "https://drive.google.com/drive/folders/1BF-qDOehq_1qTK46SXtBp14mvMbM_ppl?usp=sharing"

_BATCH_LOCK = threading.Lock()
_RENDER_SEM = threading.Semaphore(1)
_ACTIVE_STOP_EVENT: Optional[threading.Event] = None
_ACTIVE_THREAD: Optional[threading.Thread] = None


def now_vn_str() -> str:
    return datetime.now(VN_TZ).strftime("%d/%m/%Y %H:%M:%S")


def extract_folder_id(url_or_id: str) -> str:
    s = str(url_or_id or "").strip()
    if not s:
        return ""
    m = re.search(r"/folders/([A-Za-z0-9_-]{10,})", s)
    if m:
        return m.group(1)
    m2 = re.search(r"[?&]id=([A-Za-z0-9_-]{10,})", s)
    if m2:
        return m2.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{10,}", s):
        return s
    return ""


def parse_stt_from_name(name: str) -> Optional[int]:
    stem = Path(str(name or "").strip()).stem.strip()
    m = re.match(r"^(\d+)(?:[\s._\-].*)?$", stem)
    if m:
        return int(m.group(1))
    return None


def sort_video_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(
        items,
        key=lambda x: (
            x.get("stt") is None,
            int(x["stt"]) if x.get("stt") is not None else 10**9,
            str(x.get("name") or "").lower(),
        ),
    )


def get_ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return str(exe)
    except Exception:
        pass
    return shutil.which("ffmpeg") or "ffmpeg"


def is_valid_mp4(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        sz = path.stat().st_size
        if sz < 16_384:
            return False
        with path.open("rb") as fh:
            head = fh.read(512)
        low = head.lower()
        if b"<html" in low or b"<!doctype" in low or b"google drive" in low:
            return False
        if b"ftyp" in head[:64]:
            return True
        # Cho phep container hop le khac (mkv/mov/webm) neu khong phai text/html
        return b"\x00" in head[:64]
    except Exception:
        return False


def probe_video_info(ff_exe: str, video_path: Path) -> Dict[str, Any]:
    info = {"duration": 15.0, "has_audio": True, "width": 720, "height": 1280}
    try:
        ffprobe = shutil.which("ffprobe")
        if not ffprobe:
            cand = Path(ff_exe).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
            if cand.exists():
                ffprobe = str(cand)
        if ffprobe:
            r = subprocess.run(
                [
                    ffprobe, "-v", "error",
                    "-show_entries", "format=duration:stream=codec_type,width,height",
                    "-of", "json", str(video_path),
                ],
                capture_output=True, text=True, timeout=15,
            )
            if r.returncode == 0 and r.stdout.strip():
                jd = json.loads(r.stdout)
                dur = float((jd.get("format") or {}).get("duration") or 0)
                if dur > 0.2:
                    info["duration"] = dur
                streams = jd.get("streams") or []
                info["has_audio"] = any(s.get("codec_type") == "audio" for s in streams)
                for s in streams:
                    if s.get("codec_type") == "video" and s.get("width") and s.get("height"):
                        info["width"] = int(s["width"])
                        info["height"] = int(s["height"])
                        break
                return info
    except Exception:
        pass
    # Fallback doc duration bang ffmpeg -i
    try:
        r2 = subprocess.run([ff_exe, "-hide_banner", "-i", str(video_path)], capture_output=True, text=True, timeout=15)
        err = r2.stderr or ""
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
        if m:
            info["duration"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
        info["has_audio"] = "Audio:" in err
    except Exception:
        pass
    return info


# ==============================================================================
# SECRETS & GOOGLE DRIVE OAUTH CLIENT
# ==============================================================================
def _load_vault_secrets() -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for fp in (
        ROOT_DIR / "presets" / "BACKUP_CONFIG_DO_NOT_DELETE.dat",
        ROOT_DIR / "presets" / "runtime_secrets.dat",
    ):
        if not fp.exists():
            continue
        try:
            raw = fp.read_text(encoding="utf-8-sig", errors="ignore").strip()
            if raw.startswith("GITCFG:"):
                obj = json.loads(base64.b64decode(raw[7:][::-1]).decode("utf-8"))
                if isinstance(obj, dict):
                    out.update(obj)
        except Exception:
            pass
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_DRIVE_API_KEY"):
        if os.environ.get(k):
            out[k] = os.environ[k].strip()
    try:
        import streamlit as st
        for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_DRIVE_API_KEY"):
            if k in st.secrets and st.secrets[k]:
                out.setdefault(k, str(st.secrets[k]).strip())
    except Exception:
        pass
    return out


def get_gemini_key() -> str:
    try:
        from studio_all_in_one.admin_config import get_secret
        k = str(get_secret("GEMINI_API_KEY") or "").strip()
        if k:
            return k
    except Exception:
        pass
    v = _load_vault_secrets()
    return str(v.get("GEMINI_API_KEY") or v.get("GOOGLE_API_KEY") or "").strip()


def get_drive_service() -> Tuple[Any, str]:
    """Lay Google Drive service uu tien OAuth User Credentials (dung dung luong Google One Pro)."""
    try:
        from studio_all_in_one import gdrive_sync as _gds
        if hasattr(_gds, "_build_service"):
            svc, _ = _gds._build_service()
            if svc is not None:
                auth_mode = "oauth_user"
                if hasattr(_gds, "_load_gdrive_cfg"):
                    info, _ = _gds._load_gdrive_cfg()
                    if isinstance(info, dict) and not info.get("refresh_token"):
                        auth_mode = "service_account"
                return svc, auth_mode
    except Exception as e:
        return None, f"err:{e}"
    return None, "none"


def preflight_check_drive(src_folder: str, dst_folder: str) -> Dict[str, Any]:
    """Kiem tra toan dien quyen doc nguon, quyen ghi dich, OAuth Pro & FFmpeg truoc khi chay lo."""
    res: Dict[str, Any] = {
        "ok": False,
        "auth_mode": "none",
        "src_id": extract_folder_id(src_folder),
        "dst_id": extract_folder_id(dst_folder),
        "src_name": "",
        "dst_name": "",
        "can_write_dst": False,
        "ffmpeg_ok": False,
        "gemini_ok": bool(get_gemini_key()),
        "warnings": [],
        "errors": [],
    }
    ff = get_ffmpeg_exe()
    res["ffmpeg_ok"] = bool(ff and (Path(ff).exists() or shutil.which(ff)))
    if not res["ffmpeg_ok"]:
        res["errors"].append("Không tìm thấy FFmpeg trên hệ thống.")

    if not res["src_id"]:
        res["errors"].append("Link/ID thư mục Drive NGUỒN không hợp lệ.")
    if not res["dst_id"]:
        res["errors"].append("Link/ID thư mục Drive ĐÍCH không hợp lệ.")

    svc, auth_mode = get_drive_service()
    res["auth_mode"] = auth_mode
    if svc is None:
        res["errors"].append(
            "Chưa kết nối được Google Drive OAuth trong gdrive_sync.py / secrets.toml (không thể upload ngược lên Drive ĐÍCH)."
        )
        return res

    if auth_mode == "service_account":
        res["warnings"].append(
            "Đang dùng Service Account (có thể gặp lỗi 403 storageQuotaExceeded khi upload vào Drive cá nhân). Nên dùng OAuth User Refresh Token."
        )

    try:
        if res["src_id"]:
            m_src = svc.files().get(
                fileId=res["src_id"], fields="id,name,mimeType", supportsAllDrives=True
            ).execute()
            res["src_name"] = str(m_src.get("name") or "")
    except Exception as e:
        res["errors"].append(f"Không đọc được thư mục NGUỒN: {str(e)[:140]}")

    try:
        if res["dst_id"]:
            m_dst = svc.files().get(
                fileId=res["dst_id"],
                fields="id,name,mimeType,capabilities(canAddChildren)",
                supportsAllDrives=True,
            ).execute()
            res["dst_name"] = str(m_dst.get("name") or "")
            can_add = bool((m_dst.get("capabilities") or {}).get("canAddChildren", True))
            res["can_write_dst"] = can_add
            if not can_add:
                res["errors"].append("Tài khoản Drive hiện tại KHÔNG có quyền ghi (Editor) vào thư mục ĐÍCH.")
    except Exception as e:
        res["errors"].append(f"Không truy cập được thư mục ĐÍCH: {str(e)[:140]}")

    res["ok"] = len(res["errors"]) == 0
    return res


def list_folder_videos(folder_url_or_id: str, svc: Any = None) -> List[Dict[str, Any]]:
    fid = extract_folder_id(folder_url_or_id)
    if not fid:
        return []
    if svc is None:
        svc, _ = get_drive_service()

    out: List[Dict[str, Any]] = []
    if svc is not None:
        page_token = None
        while True:
            q = f"'{fid}' in parents and trashed = false and (mimeType contains 'video/' or name contains '.mp4' or name contains '.mov')"
            resp = svc.files().list(
                q=q,
                pageSize=200,
                pageToken=page_token,
                fields="nextPageToken, files(id, name, size, mimeType, webViewLink, modifiedTime)",
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            ).execute()
            for f in resp.get("files") or []:
                name = str(f.get("name") or "").strip()
                if not name:
                    continue
                out.append({
                    "id": str(f.get("id") or ""),
                    "name": name,
                    "stt": parse_stt_from_name(name),
                    "size_bytes": int(f.get("size") or 0),
                    "size_mb": round(int(f.get("size") or 0) / (1024 * 1024), 2),
                    "view_url": f.get("webViewLink") or f"https://drive.google.com/file/d/{f.get('id')}/view",
                })
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return sort_video_items(out)

    # Fallback read-only bang API Key cho folder cong khai
    api_key = str(_load_vault_secrets().get("GOOGLE_DRIVE_API_KEY") or "").strip()
    if api_key:
        page_token = ""
        while True:
            params = {
                "q": f"'{fid}' in parents and trashed = false and (mimeType contains 'video/' or name contains '.mp4')",
                "pageSize": 200,
                "fields": "nextPageToken, files(id, name, size, mimeType, webViewLink)",
                "key": api_key,
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if page_token:
                params["pageToken"] = page_token
            r = requests.get("https://www.googleapis.com/drive/v3/files", params=params, timeout=20)
            if r.status_code != 200:
                break
            jd = r.json() or {}
            for f in jd.get("files") or []:
                name = str(f.get("name") or "").strip()
                out.append({
                    "id": str(f.get("id") or ""),
                    "name": name,
                    "stt": parse_stt_from_name(name),
                    "size_bytes": int(f.get("size") or 0),
                    "size_mb": round(int(f.get("size") or 0) / (1024 * 1024), 2),
                    "view_url": f.get("webViewLink") or f"https://drive.google.com/file/d/{f.get('id')}/view",
                })
            page_token = str(jd.get("nextPageToken") or "")
            if not page_token:
                break
    return sort_video_items(out)


def download_drive_video(file_id: str, dest_path: Path, svc: Any = None, retries: int = 3) -> Tuple[bool, str]:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if svc is None:
        svc, _ = get_drive_service()

    last_err = ""
    for attempt in range(1, retries + 1):
        if dest_path.exists():
            dest_path.unlink(missing_ok=True)
        # 1. Uu tien tai qua Google Drive API (khong bi trang canh bao virus scan)
        if svc is not None:
            try:
                from googleapiclient.http import MediaIoBaseDownload
                req = svc.files().get_media(fileId=file_id, supportsAllDrives=True)
                with io.FileIO(str(dest_path), "wb") as fh:
                    dl = MediaIoBaseDownload(fh, req, chunksize=4 * 1024 * 1024)
                    done = False
                    while not done:
                        _, done = dl.next_chunk()
                if is_valid_mp4(dest_path):
                    return True, "OK"
                last_err = "File tải về từ Drive API không hợp lệ (không phải MP4)."
            except Exception as e:
                last_err = f"Drive API download lỗi: {str(e)[:120]}"
        # 2. Fallback cong khai
        try:
            url = f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"
            with requests.get(url, stream=True, timeout=90) as r:
                if r.status_code == 200:
                    with dest_path.open("wb") as fh:
                        for chunk in r.iter_content(chunk_size=262_144):
                            if chunk:
                                fh.write(chunk)
            if is_valid_mp4(dest_path):
                return True, "OK"
            last_err = "File tải công khai không hợp lệ (có thể bị giới hạn quyền hoặc HTML)."
        except Exception as e:
            last_err = f"HTTP download lỗi: {str(e)[:120]}"
        time.sleep(1.5 * attempt)
    return False, last_err


def find_existing_file_in_folder(svc: Any, folder_id: str, filename: str) -> Optional[str]:
    esc = filename.replace("\\", "\\\\").replace("'", "\\'")
    q = f"'{folder_id}' in parents and name = '{esc}' and trashed = false"
    resp = svc.files().list(
        q=q, pageSize=5, fields="files(id, name)",
        supportsAllDrives=True, includeItemsFromAllDrives=True,
    ).execute()
    files = resp.get("files") or []
    return str(files[0]["id"]) if files else None


def upload_drive_video_idempotent(
    local_path: Path,
    folder_id: str,
    filename: str,
    svc: Any = None,
    overwrite: bool = False,
    retries: int = 3,
) -> Tuple[bool, str, str]:
    """
    Tra ve (ok, action, message_or_url) voi action in {'uploaded', 'updated', 'skipped', 'error'}.
    Dam bao khong bao gio tao file trung ten trong folder dich.
    """
    if not is_valid_mp4(local_path):
        return False, "error", "File MP4 đầu ra không hợp lệ hoặc bị rỗng trước khi upload."
    if svc is None:
        svc, _ = get_drive_service()
    if svc is None:
        return False, "error", "Chưa có OAuth Google Drive service để upload."

    fid = extract_folder_id(folder_id)
    last_err = ""
    for attempt in range(1, retries + 1):
        try:
            existing_id = find_existing_file_in_folder(svc, fid, filename)
            if existing_id and not overwrite:
                return True, "skipped", f"https://drive.google.com/file/d/{existing_id}/view"

            from googleapiclient.http import MediaFileUpload
            media = MediaFileUpload(str(local_path), mimetype="video/mp4", resumable=True, chunksize=4 * 1024 * 1024)
            try:
                if existing_id and overwrite:
                    up = svc.files().update(
                        fileId=existing_id,
                        media_body=media,
                        fields="id, name, webViewLink",
                        supportsAllDrives=True,
                    ).execute()
                    url = up.get("webViewLink") or f"https://drive.google.com/file/d/{up.get('id')}/view"
                    return True, "updated", url
                else:
                    up = svc.files().create(
                        body={"name": filename, "parents": [fid]},
                        media_body=media,
                        fields="id, name, webViewLink",
                        supportsAllDrives=True,
                    ).execute()
                    url = up.get("webViewLink") or f"https://drive.google.com/file/d/{up.get('id')}/view"
                    return True, "uploaded", url
            finally:
                # Dong file stream tranh WinError 32 tren Windows
                try:
                    if hasattr(media, "_fd") and media._fd:
                        media._fd.close()
                except Exception:
                    pass
        except Exception as e:
            last_err = str(e)[:180]
            if "storageQuotaExceeded" in last_err:
                return False, "error", "Lỗi 403 storageQuotaExceeded: Cần chuyển [gdrive] sang OAuth User Refresh Token của Gmail Pro."
            time.sleep(2.0 * attempt)
    return False, "error", f"Upload thất bại sau {retries} lần thử: {last_err}"


# ==============================================================================
# SUBTITLE (GEMINI AUDIO -> SRT) + PILLOW WATERMARK + SUDO LOGO
# ==============================================================================
def fmt_srt_time(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - math.floor(sec)) * 1000))
    if ms >= 1000:
        s += 1
        ms = 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt_segments(segments: List[Dict[str, Any]], max_dur: float, srt_path: Path) -> bool:
    blocks: List[str] = []
    idx = 1
    for seg in segments:
        txt = " ".join(str(seg.get("text") or "").split()).strip()
        if not txt:
            continue
        st_t = max(0.0, float(seg.get("start", 0.0)))
        en_t = min(max(max_dur, st_t + 0.6), float(seg.get("end", st_t + 2.0)))
        if en_t <= st_t + 0.15:
            en_t = min(max_dur, st_t + 1.4)
        # Ngat dong gon cho khung doc 9:16 (toi da ~34 ky tu/dong)
        words = txt.split()
        if len(txt) > 34 and len(words) >= 4:
            mid = len(words) // 2
            txt = " ".join(words[:mid]) + "\n" + " ".join(words[mid:])
        blocks.append(f"{idx}\n{fmt_srt_time(st_t)} --> {fmt_srt_time(en_t)}\n{txt}\n")
        idx += 1
    if not blocks:
        return False
    srt_path.write_text("\n".join(blocks), encoding="utf-8")
    return True


def _discover_gemini_models(gem_key: str) -> List[str]:
    preferred = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-flash-latest", "gemini-3-flash-preview"]
    ordered: List[str] = []
    try:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", params={"key": gem_key}, timeout=12)
        if r.status_code == 200:
            live = [
                str(m.get("name") or "").split("/")[-1]
                for m in (r.json() or {}).get("models") or []
                if "generateContent" in (m.get("supportedGenerationMethods") or [])
            ]
            for p in preferred:
                if p in live and p not in ordered:
                    ordered.append(p)
            for lm in live:
                if "flash" in lm.lower() and lm not in ordered and not any(b in lm.lower() for b in ("tts", "image", "audio", "lite-001")):
                    ordered.append(lm)
    except Exception:
        pass
    for p in preferred:
        if p not in ordered:
            ordered.append(p)
    return ordered[:4]


def generate_auto_srt_gemini(in_mp4: Path, srt_out: Path, total_dur: float, gem_key: str) -> Tuple[bool, str]:
    """Tach am thanh nhe 16kHz MP3 -> gui Gemini ASR sinh phu de tieng Viet khop thoi gian."""
    if not gem_key:
        return False, "Thiếu GEMINI_API_KEY"
    ff = get_ffmpeg_exe()
    tmp_mp3 = srt_out.with_suffix(".mp3")
    try:
        r_aud = subprocess.run(
            [ff, "-y", "-hide_banner", "-loglevel", "error", "-i", str(in_mp4), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", "-t", "90", str(tmp_mp3)],
            capture_output=True, text=True, timeout=45,
        )
        if r_aud.returncode != 0 or not tmp_mp3.exists() or tmp_mp3.stat().st_size < 1000:
            return False, "Video không có âm thanh lời thoại"

        aud_b64 = base64.b64encode(tmp_mp3.read_bytes()).decode("ascii")
        prompt = (
            f"Hãy nghe file âm thanh dài {total_dur:.1f} giây này và tạo phụ đề tiếng Việt chuẩn xác, tự nhiên.\n"
            "Yêu cầu BẮT BUỘC:\n"
            "1. Trả về DUY NHẤT mảng JSON hợp lệ theo mẫu: [{\"start\": 0.0, \"end\": 2.4, \"text\": \"Câu phụ đề ngắn gọn\"}].\n"
            "2. Mỗi câu ngắn 5-11 từ để hiển thị đẹp trên video dọc Reels.\n"
            "3. Nếu chỉ có nhạc nền, KHÔNG có lời nói, trả về [].\n"
            "4. Không giải thích, không markdown thừa."
        )
        models = _discover_gemini_models(gem_key)
        for model in models:
            try:
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    params={"key": gem_key},
                    json={
                        "contents": [{
                            "parts": [
                                {"text": prompt},
                                {"inline_data": {"mime_type": "audio/mp3", "data": aud_b64}},
                            ]
                        }],
                        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 2048},
                    },
                    timeout=60,
                )
                if r.status_code != 200:
                    continue
                parts = (((r.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
                raw_txt = "".join(str(pt.get("text") or "") for pt in parts if not pt.get("thought")).strip()
                m_arr = re.search(r"\[.*\]", raw_txt, flags=re.DOTALL)
                if not m_arr:
                    continue
                segs = json.loads(m_arr.group(0))
                if isinstance(segs, list):
                    if not segs:
                        return False, f"Không có lời thoại ({model})"
                    if write_srt_segments(segs, total_dur, srt_out):
                        return True, f"Gemini ASR ({model}, {len(segs)} dòng)"
            except Exception:
                continue
        return False, "Không tạo được phụ đề từ Gemini"
    finally:
        tmp_mp3.unlink(missing_ok=True)


def _find_vietnamese_font() -> Optional[str]:
    candidates = [
        str(ROOT_DIR / "fonts" / "BeVietnamPro-Bold.ttf"),
        str(ROOT_DIR / "studio_all_in_one" / "fonts" / "DejaVuSans-Bold.ttf"),
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    return None


def render_watermark_png(text: str, out_png: Path, font_size: int = 34, opacity: float = 0.55) -> bool:
    """Ve Watermark tieng Viet sac net co bong do bang Pillow -> khong bao gio loi dau tren moi OS."""
    clean = str(text or "").strip()
    if not clean:
        return False
    from PIL import Image, ImageDraw, ImageFont

    font_path = _find_vietnamese_font()
    try:
        font = ImageFont.truetype(font_path, font_size) if font_path else ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()

    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    d0 = ImageDraw.Draw(dummy)
    bbox = d0.textbbox((0, 0), clean, font=font)
    tw, th = max(20, bbox[2] - bbox[0]), max(16, bbox[3] - bbox[1])
    pad = 14
    img = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    alpha_fg = max(40, min(255, int(round(opacity * 255))))
    alpha_sh = max(30, min(220, int(round(opacity * 210))))
    draw.text((pad + 2, pad + 2), clean, font=font, fill=(0, 0, 0, alpha_sh))
    draw.text((pad, pad), clean, font=font, fill=(255, 255, 255, alpha_fg))
    img.save(str(out_png), "PNG")
    return out_png.exists() and out_png.stat().st_size > 100


def _prepare_circular_sudo_logo(out_png: Path) -> bool:
    logo_src = None
    for cand in (
        ROOT_DIR / "studio_all_in_one" / "brand_logo_sudo_clean.png",
        ROOT_DIR / "studio_all_in_one" / "brand_logo_sudo.png",
    ):
        if cand.exists() and cand.stat().st_size > 200:
            logo_src = cand
            break
    if logo_src is None:
        return False
    try:
        from PIL import Image, ImageDraw
        im = Image.open(logo_src).convert("RGBA")
        bbox = im.getbbox()
        if bbox:
            im = im.crop(bbox)
        pw, ph = im.size
        side = max(pw, ph)
        sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        sq.paste(im, ((side - pw) // 2, (side - ph) // 2))
        mk = Image.new("L", (side, side), 0)
        ImageDraw.Draw(mk).ellipse((1, 1, side - 2, side - 2), fill=255)
        sq.putalpha(mk)
        sq.save(str(out_png), "PNG")
        return True
    except Exception:
        shutil.copy2(str(logo_src), str(out_png))
        return True


def process_single_video(
    in_mp4: Path,
    out_mp4: Path,
    options: Dict[str, Any],
    work_dir: Path,
) -> Tuple[bool, str]:
    """
    Xu ly 1 video theo 2 che do:
    - mode == 'fast_postfx': Giu nguyen hinh & tieng goc + Gemini Auto Sub (.srt) + Watermark PNG nhay vi tri + Logo Sudo
    - mode == 'full_remix': Goi truc tiep pipeline remix_videos_auto cua Tab Auto_Facebook_Reels
    """
    mode = str(options.get("mode") or "fast_postfx")
    ff = get_ffmpeg_exe()
    info = probe_video_info(ff, in_mp4)

    # --- CHE DO 2: FULL AUTO REMIX (tai su dung toan bo engine cua Tab Auto_Facebook_Reels) ---
    if mode == "full_remix":
        try:
            from studio_all_in_one.video_remix_aio import remix_videos_auto
            remix_cfg = dict(options.get("remix_params") or {})
            subs_list: List[str] = []
            gem_key = get_gemini_key()
            if options.get("enable_sub", True) and gem_key and info.get("has_audio"):
                srt_tmp = work_dir / "remix_asr.srt"
                ok_s, _ = generate_auto_srt_gemini(in_mp4, srt_tmp, info["duration"], gem_key)
                if ok_s and srt_tmp.exists():
                    raw_srt = srt_tmp.read_text(encoding="utf-8", errors="ignore")
                    for blk in raw_srt.split("\n\n"):
                        lns = [x.strip() for x in blk.splitlines() if x.strip()]
                        if len(lns) >= 3:
                            subs_list.append(" ".join(lns[2:]))
            remix_videos_auto(
                video_paths=[in_mp4],
                new_subs=subs_list,
                out_mp4=out_mp4,
                target_duration_sec=float(remix_cfg.get("target_duration_sec") or min(60.0, max(8.0, info["duration"]))),
                num_segments=int(remix_cfg.get("num_segments") or max(1, min(6, len(subs_list) or 4))),
                burn_sub=bool(options.get("enable_sub", True) and bool(subs_list)),
                enable_tts=bool(remix_cfg.get("enable_tts", False)),
                voice_label=str(remix_cfg.get("voice_label") or "🇻🇳 Hoài My – Nữ miền Nam (Tự nhiên)"),
                sub_cfg=remix_cfg.get("sub_cfg"),
                wm_cfg=remix_cfg.get("wm_cfg"),
                bgm_volume=float(remix_cfg.get("bgm_volume", 0.0)),
                out_size=tuple(remix_cfg.get("out_size", (720, 1280))),
                sharpen=bool(remix_cfg.get("sharpen", True)),
            )
            if is_valid_mp4(out_mp4):
                return True, f"Full Remix OK ({len(subs_list)} dòng sub)"
            return False, "remix_videos_auto không tạo ra MP4 hợp lệ."
        except Exception as e:
            return False, f"Lỗi Full Remix: {str(e)[:180]}"

    # --- CHE DO 1: HAU KY NHANH (Auto Sub Gemini + Watermark PNG nhay goc + Logo Sudo) ---
    notes: List[str] = []
    srt_p = work_dir / "auto_sub.srt"
    has_sub = False
    if options.get("enable_sub", True):
        gem_key = get_gemini_key()
        if info.get("has_audio") and gem_key:
            ok_sub, msg_sub = generate_auto_srt_gemini(in_mp4, srt_p, info["duration"], gem_key)
            has_sub = ok_sub and srt_p.exists()
            notes.append(msg_sub)
        else:
            notes.append("Bỏ qua Sub (không có tiếng hoặc thiếu Gemini Key)")

    wm_png = work_dir / "wm_overlay.png"
    has_wm = False
    if options.get("enable_wm", True) and str(options.get("watermark_text") or "").strip():
        has_wm = render_watermark_png(
            str(options.get("watermark_text")),
            wm_png,
            font_size=max(22, int(info.get("height", 1280) * 0.028)),
            opacity=float(options.get("wm_opacity", 0.52)),
        )

    logo_png = work_dir / "logo_sudo.png"
    has_logo = False
    if options.get("enable_logo", True):
        has_logo = _prepare_circular_sudo_logo(logo_png)

    inputs = ["-i", str(in_mp4)]
    filters: List[str] = []
    cur = "0:v"
    next_in = 1

    # 1. Dot phu de .srt (neu co)
    if has_sub:
        srt_esc = str(srt_p.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        style = (
            "FontName=DejaVu Sans,FontSize=15,Bold=1,"
            "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H75000000,"
            "BorderStyle=3,Outline=1,Shadow=0,Alignment=2,MarginV=52"
        )
        filters.append(f"[{cur}]subtitles='{srt_esc}':force_style='{style}'[v_sub]")
        cur = "v_sub"

    # 2. Ghepp Watermark PNG nhay vi tri moi 3 giay chong reup
    if has_wm:
        inputs.extend(["-i", str(wm_png)])
        idx_w = next_in
        next_in += 1
        wm_xy = (
            "x='if(eq(mod(floor(t/3),3),0),W*0.06,if(eq(mod(floor(t/3),3),1),W-w-W*0.06,(W-w)/2))':"
            "y='if(eq(mod(floor(t/3),2),0),H*0.14,H*0.64)'"
        )
        filters.append(f"[{cur}][{idx_w}:v]overlay={wm_xy}:format=auto[v_wm]")
        cur = "v_wm"

    # 3. Ghep Logo tron Sudo goc duoi phai (co dinh xuyen suot 100% video)
    if has_logo:
        inputs.extend(["-i", str(logo_png)])
        idx_l = next_in
        next_in += 1
        frac = max(0.06, min(0.24, float(options.get("logo_scale_pct", 12)) / 100.0))
        filters.append(f"[{idx_l}:v][{cur}]scale2ref=w=main_w*{frac:.3f}:h=ow/mdar[lg_s][base_l]")
        filters.append("[base_l][lg_s]overlay=x=main_w-overlay_w-main_w*0.035:y=main_h-overlay_h-main_h*0.045:format=auto[v_lg]")
        cur = "v_lg"

    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", *inputs]
    if filters:
        cmd.extend(["-filter_complex", ";".join(filters), "-map", f"[{cur}]", "-map", "0:a?"])
    else:
        cmd.extend(["-map", "0:v", "-map", "0:a?"])

    cmd.extend([
        "-map_metadata", "-1",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        str(out_mp4),
    ])

    r_ff = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    # Fallback: neu libass/subtitles filter loi tren moi truong dac thu -> chay lai khong co sub filter de khong mat video
    if (r_ff.returncode != 0 or not is_valid_mp4(out_mp4)) and has_sub:
        notes.append("Fallback bỏ filter subtitles (thiếu libass)")
        opts_nosub = dict(options)
        opts_nosub["enable_sub"] = False
        return process_single_video(in_mp4, out_mp4, opts_nosub, work_dir)

    if r_ff.returncode == 0 and is_valid_mp4(out_mp4):
        return True, " | ".join(notes) if notes else "Watermark + Logo OK"
    return False, f"FFmpeg lỗi: {(r_ff.stderr or '')[-220:]}"


# ==============================================================================
# PERSISTENT BACKGROUND WORKER (AN TOAN KHI CHUYEN TAB / F5)
# ==============================================================================
def load_batch_state() -> Dict[str, Any]:
    with _BATCH_LOCK:
        if not STATE_FILE.exists():
            return {"status": "idle", "total": 0, "done": 0, "ok": 0, "skipped": 0, "failed": 0, "current": "", "items": []}
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {"status": "idle", "total": 0, "done": 0, "ok": 0, "skipped": 0, "failed": 0, "current": "", "items": []}


def _save_batch_state(state: Dict[str, Any]) -> None:
    with _BATCH_LOCK:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(STATE_FILE)


def is_batch_running() -> bool:
    return _ACTIVE_THREAD is not None and _ACTIVE_THREAD.is_alive()


def request_stop_batch() -> None:
    if _ACTIVE_STOP_EVENT is not None:
        _ACTIVE_STOP_EVENT.set()


def start_batch_worker(
    todo_items: List[Dict[str, Any]],
    dst_folder: str,
    options: Dict[str, Any],
    stop_event: Optional[threading.Event] = None,
    service_override: Any = None,
) -> bool:
    global _ACTIVE_STOP_EVENT, _ACTIVE_THREAD
    if is_batch_running():
        return False

    ev = stop_event or threading.Event()
    _ACTIVE_STOP_EVENT = ev

    state: Dict[str, Any] = {
        "status": "running",
        "started_at": now_vn_str(),
        "updated_at": now_vn_str(),
        "dst_folder_id": extract_folder_id(dst_folder),
        "mode": options.get("mode", "fast_postfx"),
        "total": len(todo_items),
        "done": 0,
        "ok": 0,
        "skipped": 0,
        "failed": 0,
        "current": "Khởi tạo luồng nền...",
        "items": [],
    }
    _save_batch_state(state)

    def _run() -> None:
        with _RENDER_SEM:
            svc = service_override
            if svc is None:
                svc, _ = get_drive_service()
            if svc is None:
                state["status"] = "error"
                state["current"] = "Không khởi tạo được kết nối OAuth Google Drive."
                state["updated_at"] = now_vn_str()
                _save_batch_state(state)
                return

            overwrite = bool(options.get("overwrite_existing", False))
            for idx, it in enumerate(todo_items, 1):
                if ev.is_set():
                    state["status"] = "stopped"
                    state["current"] = f"Đã dừng theo yêu cầu sau {idx - 1}/{len(todo_items)} video."
                    state["updated_at"] = now_vn_str()
                    _save_batch_state(state)
                    return

                fname = str(it["name"])
                fid = str(it["id"])
                state["current"] = f"[{idx}/{len(todo_items)}] Đang xử lý {fname}..."
                state["updated_at"] = now_vn_str()
                _save_batch_state(state)

                t0 = time.time()
                td = Path(tempfile.mkdtemp(prefix="gd_batch_"))
                rec = {"stt": it.get("stt"), "name": fname, "status": "", "detail": "", "url": "", "sec": 0.0}
                try:
                    # 1. Kiem tra ton tai som o folder dich (tranh ton cong render neu skip)
                    if not overwrite:
                        ex_id = find_existing_file_in_folder(svc, state["dst_folder_id"], fname)
                        if ex_id:
                            state["skipped"] += 1
                            state["done"] += 1
                            rec.update({"status": "⏭️ Bỏ qua (đã có)", "detail": "Đã tồn tại ở Drive đích", "url": f"https://drive.google.com/file/d/{ex_id}/view"})
                            state["items"].append(rec)
                            _save_batch_state(state)
                            continue

                    # 2. Tai video nguon
                    in_p = td / f"src_{fname}"
                    ok_dl, msg_dl = download_drive_video(fid, in_p, svc=svc)
                    if not ok_dl:
                        state["failed"] += 1
                        state["done"] += 1
                        rec.update({"status": "❌ Lỗi tải", "detail": msg_dl})
                        state["items"].append(rec)
                        _save_batch_state(state)
                        continue

                    # 3. Xu ly Sub + Watermark + Logo
                    out_p = td / fname
                    ok_px, msg_px = process_single_video(in_p, out_p, options, td)
                    if not ok_px:
                        state["failed"] += 1
                        state["done"] += 1
                        rec.update({"status": "❌ Lỗi xử lý", "detail": msg_px})
                        state["items"].append(rec)
                        _save_batch_state(state)
                        continue

                    # 4. Upload Idempotent (giu nguyen ten file 100%)
                    ok_up, action, msg_up = upload_drive_video_idempotent(
                        out_p, state["dst_folder_id"], fname, svc=svc, overwrite=overwrite
                    )
                    state["done"] += 1
                    if ok_up:
                        if action == "skipped":
                            state["skipped"] += 1
                            rec.update({"status": "⏭️ Bỏ qua", "detail": msg_px, "url": msg_up})
                        else:
                            state["ok"] += 1
                            lbl = "✅ Đã lưu mới" if action == "uploaded" else "🔄 Đã ghi đè"
                            rec.update({"status": lbl, "detail": msg_px, "url": msg_up})
                    else:
                        state["failed"] += 1
                        rec.update({"status": "❌ Lỗi upload", "detail": msg_up})
                        if "403" in msg_up or "storageQuotaExceeded" in msg_up:
                            state["items"].append(rec)
                            state["status"] = "error"
                            state["current"] = msg_up
                            _save_batch_state(state)
                            return

                    rec["sec"] = round(time.time() - t0, 1)
                    state["items"].append(rec)
                    state["updated_at"] = now_vn_str()
                    _save_batch_state(state)
                except Exception as exc:
                    state["failed"] += 1
                    state["done"] += 1
                    rec.update({"status": "❌ Ngoại lệ", "detail": str(exc)[:180], "sec": round(time.time() - t0, 1)})
                    state["items"].append(rec)
                    _save_batch_state(state)
                finally:
                    # Don sach file tam ngay sau moi video de khong bao gio day /tmp
                    shutil.rmtree(td, ignore_errors=True)

            state["status"] = "done"
            state["current"] = f"Hoàn tất {state['done']}/{state['total']} (Thành công: {state['ok']}, Bỏ qua: {state['skipped']}, Lỗi: {state['failed']})."
            state["updated_at"] = now_vn_str()
            _save_batch_state(state)

    _ACTIVE_THREAD = threading.Thread(target=_run, name="gdrive-batch-worker", daemon=True)
    _ACTIVE_THREAD.start()
    return True
