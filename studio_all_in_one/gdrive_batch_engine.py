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
from typing import Any, Dict, List, Optional, Tuple

import requests
from PIL import Image, ImageDraw, ImageFont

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
    return int(m.group(1)) if m else None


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
        if path.stat().st_size < 2_048:
            return False
        with path.open("rb") as fh:
            head = fh.read(512)
        low = head.lower()
        if b"<html" in low or b"<!doctype" in low or b"google drive" in low:
            return False
        if b"ftyp" in head[:64]:
            return True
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
                [ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height", "-of", "json", str(video_path)],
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
# TOA DO CHAY XUNG QUANH VIEN (DONG BO 100% GIUA PREVIEW & FFMPEG)
# ==============================================================================
def compute_perimeter_xy(
    t: float,
    frame_w: int,
    frame_h: int,
    patch_w: int,
    patch_h: int,
    margin_px: int = 24,
    speed_px_s: float = 95.0,
    phase_frac: float = 0.0,
) -> Tuple[int, int]:
    """Tinh toa do (x, y) chay quanh 4 canh vien theo chieu kim dong ho."""
    m = max(4, int(margin_px))
    dx = max(1, int(frame_w) - int(patch_w) - 2 * m)
    dy = max(1, int(frame_h) - int(patch_h) - 2 * m)
    perim = 2.0 * (dx + dy)
    s = (max(0.0, float(t)) * max(10.0, float(speed_px_s)) + (float(phase_frac) % 1.0) * perim) % perim

    if s < dx:
        x, y = m + s, m
    elif s < dx + dy:
        x, y = m + dx, m + (s - dx)
    elif s < 2 * dx + dy:
        x, y = m + dx - (s - dx - dy), m + dy
    else:
        x, y = m, m + dy - (s - 2 * dx - dy)
    return int(round(x)), int(round(y))


def build_ffmpeg_perimeter_expr(
    margin_px: int = 24,
    speed_px_s: float = 95.0,
    phase_frac: float = 0.0,
) -> Tuple[str, str]:
    """Bieu thuc FFmpeg overlay chay quanh 4 canh vien (khong dung dau cham phay, khop 100% moi do phan giai)."""
    m = max(4, int(margin_px))
    spd = max(10.0, float(speed_px_s))
    ph = float(phase_frac) % 1.0
    dx = f"max(1,W-w-{2 * m})"
    dy = f"max(1,H-h-{2 * m})"
    perim = f"(2*({dx}+{dy}))"
    s = f"mod(t*{spd:.2f}+{ph:.4f}*{perim},{perim})"

    x_expr = (
        f"if(lt({s},{dx}),{m}+{s},"
        f"if(lt({s},{dx}+{dy}),{m}+{dx},"
        f"if(lt({s},2*{dx}+{dy}),{m}+{dx}-({s}-{dx}-{dy}),"
        f"{m})))"
    )
    y_expr = (
        f"if(lt({s},{dx}),{m},"
        f"if(lt({s},{dx}+{dy}),{m}+({s}-{dx}),"
        f"if(lt({s},2*{dx}+{dy}),{m}+{dy},"
        f"{m}+{dy}-({s}-2*{dx}-{dy}))))"
    )
    return x_expr, y_expr


# ==============================================================================
# RENDER PATCHES (WATERMARK & LOGO) + ANH XEM TRUOC 9:16
# ==============================================================================
def _hex_to_rgba(hex_color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    h = str(hex_color or "#FFFFFF").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except Exception:
        r, g, b = 255, 255, 255
    return (r, g, b, max(0, min(255, int(alpha))))


def _find_vietnamese_font() -> Optional[str]:
    for c in (
        str(ROOT_DIR / "fonts" / "BeVietnamPro-Bold.ttf"),
        str(ROOT_DIR / "studio_all_in_one" / "fonts" / "DejaVuSans-Bold.ttf"),
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    ):
        if Path(c).exists():
            return c
    return None


def _load_font(size_px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    fp = _find_vietnamese_font()
    if fp:
        try:
            return ImageFont.truetype(fp, max(10, int(size_px)))
        except Exception:
            pass
    return ImageFont.load_default()


def build_watermark_patch(
    text: str,
    font_size: int = 28,
    color_hex: str = "#FFFFFF",
    stroke_width: int = 2,
    opacity_pct: int = 65,
    angle: float = 0.0,
    ref_width: int = 720,
) -> Optional[Image.Image]:
    clean = str(text or "").strip()
    if not clean:
        return None
    scale = max(0.5, float(ref_width) / 720.0)
    fs = max(12, int(round(max(12, min(72, int(font_size))) * scale)))
    sw = max(0, int(round(max(0, min(5, int(stroke_width))) * scale)))
    font = _load_font(fs)
    alpha = int(round(255 * max(5, min(100, int(opacity_pct))) / 100.0))

    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    bb = ImageDraw.Draw(dummy).textbbox((0, 0), clean, font=font, stroke_width=sw)
    tw, th = max(16, bb[2] - bb[0]), max(14, bb[3] - bb[1])
    pad = max(8, int(round(10 * scale)))
    img = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.text(
        (pad - bb[0], pad - bb[1]),
        clean,
        font=font,
        fill=_hex_to_rgba(color_hex, alpha),
        stroke_width=sw,
        stroke_fill=_hex_to_rgba("#000000", int(alpha * 0.85)) if sw > 0 else None,
    )
    if abs(float(angle)) > 0.1:
        img = img.rotate(float(angle), expand=True, resample=Image.Resampling.BICUBIC)
    return img


def render_watermark_png(text: str, out_png: Path, **kwargs: Any) -> bool:
    patch = build_watermark_patch(text, **kwargs)
    if patch is None:
        return False
    patch.save(str(out_png), "PNG")
    return out_png.exists() and out_png.stat().st_size > 100


def get_default_sudo_logo_bytes() -> Optional[bytes]:
    for cand in (
        ROOT_DIR / "studio_all_in_one" / "brand_logo_sudo_clean.png",
        ROOT_DIR / "studio_all_in_one" / "brand_logo_sudo.png",
    ):
        if cand.exists() and cand.stat().st_size > 200:
            return cand.read_bytes()
    return None


def build_logo_patch(
    logo_bytes: Optional[bytes] = None,
    logo_width_pct: int = 13,
    opacity_pct: int = 88,
    circular: bool = True,
    ref_width: int = 720,
) -> Optional[Image.Image]:
    raw = logo_bytes if logo_bytes else get_default_sudo_logo_bytes()
    if not raw:
        return None
    try:
        im = Image.open(io.BytesIO(raw)).convert("RGBA")
    except Exception:
        return None
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    if circular:
        pw, ph = im.size
        side = max(pw, ph)
        sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        sq.paste(im, ((side - pw) // 2, (side - ph) // 2))
        mk = Image.new("L", (side, side), 0)
        ImageDraw.Draw(mk).ellipse((1, 1, side - 2, side - 2), fill=255)
        sq.putalpha(mk)
        im = sq

    tw = max(24, int(round(ref_width * max(5, min(35, int(logo_width_pct))) / 100.0)))
    th = max(24, int(round(im.height * (tw / max(1, im.width)))))
    im = im.resize((tw, th), Image.Resampling.LANCZOS)

    alpha_scale = max(10, min(100, int(opacity_pct))) / 100.0
    if alpha_scale < 0.999:
        r, g, b, a = im.split()
        im = Image.merge("RGBA", (r, g, b, a.point(lambda v: int(round(v * alpha_scale)))))
    return im


def render_batch_preview_png(
    options: Dict[str, Any],
    t_preview: float = 2.0,
    sample_sub: str = "Nước giặt D-nee thơm dịu, lành tính cho bé yêu",
    out_size: Tuple[int, int] = (720, 1280),
) -> bytes:
    """Ve anh xem truoc 9:16 truc quan cho ca Logo & Watermark chay quanh vien + Phu de."""
    ow, oh = out_size
    base = Image.new("RGBA", (ow, oh), (26, 32, 44, 255))
    d = ImageDraw.Draw(base)
    for y in range(0, oh, 6):
        d.rectangle([(0, y), (ow, y + 6)], fill=(int(24 + 34 * y / oh), int(32 + 30 * y / oh), int(48 + 44 * y / oh), 255))

    margin = max(6, int(options.get("orbit_margin", 24)))
    speed = float(options.get("orbit_speed", 95.0))

    # Ve duong quy dao chay vien (net lien mo) + vung an toan nut Reels
    d.rectangle([(margin, margin), (ow - margin, oh - margin)], outline=(120, 210, 255, 95), width=2)
    d.rectangle([(ow - 104, int(oh * 0.48)), (ow - 12, int(oh * 0.85))], outline=(255, 255, 255, 65), width=2)
    d.rectangle([(12, int(oh * 0.88)), (ow - 12, oh - 12)], outline=(255, 255, 255, 65), width=2)

    # Ve phu de mau (neu bat Sub)
    if options.get("enable_sub", True) and sample_sub.strip():
        font_s = _load_font(30)
        words = sample_sub.strip().split()
        mid = len(words) // 2
        lines = [" ".join(words[:mid]), " ".join(words[mid:])] if len(words) >= 6 else [sample_sub.strip()]
        y_cur = int(oh * 0.74)
        for ln in lines:
            bb = d.textbbox((0, 0), ln, font=font_s)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            x0 = (ow - tw) // 2
            d.rounded_rectangle([(x0 - 16, y_cur - 8), (x0 + tw + 16, y_cur + th + 10)], radius=10, fill=(0, 0, 0, 145))
            d.text((x0 - bb[0], y_cur - bb[1]), ln, font=font_s, fill=(255, 255, 255, 255), stroke_width=1, stroke_fill=(0, 0, 0, 230))
            y_cur += th + 20

    # Ve Logo (pha 0.0 -> chay quanh vien hoac co dinh goc)
    if options.get("enable_logo", True):
        lg = build_logo_patch(
            logo_bytes=options.get("logo_bytes"),
            logo_width_pct=int(options.get("logo_scale_pct", 13)),
            opacity_pct=int(options.get("logo_opacity_pct", 88)),
            circular=bool(options.get("logo_circular", True)),
            ref_width=ow,
        )
        if lg is not None:
            if str(options.get("logo_mode", "orbit")) == "fixed_br":
                lx = ow - lg.width - margin
                ly = oh - lg.height - margin
            else:
                lx, ly = compute_perimeter_xy(t_preview, ow, oh, lg.width, lg.height, margin, speed, phase_frac=0.0)
            base.alpha_composite(lg, dest=(max(0, min(ow - lg.width, lx)), max(0, min(oh - lg.height, ly))))

    # Ve Watermark chu (pha 0.5 -> doi dien Logo, chay quanh vien khong de nhau)
    if options.get("enable_wm", True) and str(options.get("watermark_text") or "").strip():
        wm = build_watermark_patch(
            text=str(options.get("watermark_text")),
            font_size=int(options.get("wm_font_size", 28)),
            color_hex=str(options.get("wm_color", "#FFFFFF")),
            stroke_width=int(options.get("wm_stroke", 2)),
            opacity_pct=int(options.get("wm_opacity_pct", 65)),
            angle=float(options.get("wm_angle", 0.0)),
            ref_width=ow,
        )
        if wm is not None:
            wx, wy = compute_perimeter_xy(t_preview, ow, oh, wm.width, wm.height, margin, speed, phase_frac=0.5)
            base.alpha_composite(wm, dest=(max(0, min(ow - wm.width, wx)), max(0, min(oh - wm.height, wy))))

    buf = io.BytesIO()
    base.convert("RGB").resize((360, 640), Image.Resampling.LANCZOS).save(buf, format="PNG")
    return buf.getvalue()


# ==============================================================================
# SECRETS & GOOGLE DRIVE OAUTH CLIENT
# ==============================================================================
def _load_vault_secrets() -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for fp in (ROOT_DIR / "presets" / "BACKUP_CONFIG_DO_NOT_DELETE.dat", ROOT_DIR / "presets" / "runtime_secrets.dat"):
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
    res: Dict[str, Any] = {
        "ok": False, "auth_mode": "none",
        "src_id": extract_folder_id(src_folder), "dst_id": extract_folder_id(dst_folder),
        "src_name": "", "dst_name": "", "can_write_dst": False,
        "ffmpeg_ok": False, "gemini_ok": bool(get_gemini_key()),
        "warnings": [], "errors": [],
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
        res["errors"].append("Chưa kết nối được Google Drive OAuth trong gdrive_sync.py / secrets.toml.")
        return res
    if auth_mode == "service_account":
        res["warnings"].append("Đang dùng Service Account (có thể gặp lỗi 403 storageQuotaExceeded). Nên dùng OAuth User.")

    try:
        if res["src_id"]:
            m_src = svc.files().get(fileId=res["src_id"], fields="id,name", supportsAllDrives=True).execute()
            res["src_name"] = str(m_src.get("name") or "")
    except Exception as e:
        res["errors"].append(f"Không đọc được thư mục NGUỒN: {str(e)[:140]}")

    try:
        if res["dst_id"]:
            m_dst = svc.files().get(fileId=res["dst_id"], fields="id,name,capabilities(canAddChildren)", supportsAllDrives=True).execute()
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
                q=q, pageSize=200, pageToken=page_token,
                fields="nextPageToken, files(id, name, size, mimeType, webViewLink)",
                supportsAllDrives=True, includeItemsFromAllDrives=True,
            ).execute()
            for f in resp.get("files") or []:
                name = str(f.get("name") or "").strip()
                if name:
                    out.append({
                        "id": str(f.get("id") or ""), "name": name, "stt": parse_stt_from_name(name),
                        "size_bytes": int(f.get("size") or 0),
                        "size_mb": round(int(f.get("size") or 0) / (1024 * 1024), 2),
                        "view_url": f.get("webViewLink") or f"https://drive.google.com/file/d/{f.get('id')}/view",
                    })
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return sort_video_items(out)

    api_key = str(_load_vault_secrets().get("GOOGLE_DRIVE_API_KEY") or "").strip()
    if api_key:
        page_token = ""
        while True:
            params = {
                "q": f"'{fid}' in parents and trashed = false and (mimeType contains 'video/' or name contains '.mp4')",
                "pageSize": 200, "fields": "nextPageToken, files(id, name, size, mimeType, webViewLink)",
                "key": api_key, "supportsAllDrives": "true", "includeItemsFromAllDrives": "true",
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
                    "id": str(f.get("id") or ""), "name": name, "stt": parse_stt_from_name(name),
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
                last_err = "File tải từ Drive API không hợp lệ."
            except Exception as e:
                last_err = f"Drive API download lỗi: {str(e)[:120]}"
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
            last_err = "File tải công khai không hợp lệ."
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
    if not is_valid_mp4(local_path):
        return False, "error", "File MP4 đầu ra không hợp lệ trước khi upload."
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
                    up = svc.files().update(fileId=existing_id, media_body=media, fields="id, name, webViewLink", supportsAllDrives=True).execute()
                    return True, "updated", up.get("webViewLink") or f"https://drive.google.com/file/d/{up.get('id')}/view"
                up = svc.files().create(
                    body={"name": filename, "parents": [fid]},
                    media_body=media, fields="id, name, webViewLink", supportsAllDrives=True,
                ).execute()
                return True, "uploaded", up.get("webViewLink") or f"https://drive.google.com/file/d/{up.get('id')}/view"
            finally:
                try:
                    if hasattr(media, "_fd") and media._fd:
                        media._fd.close()
                except Exception:
                    pass
        except Exception as e:
            last_err = str(e)[:180]
            if "storageQuotaExceeded" in last_err:
                return False, "error", "Lỗi 403 storageQuotaExceeded: Cần dùng OAuth User Refresh Token của Gmail Pro."
            time.sleep(2.0 * attempt)
    return False, "error", f"Upload thất bại sau {retries} lần thử: {last_err}"


# ==============================================================================
# SUBTITLE (GEMINI AUDIO -> SRT) + RENDER VIDEO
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
            return False, "Video không có lời thoại"

        aud_b64 = base64.b64encode(tmp_mp3.read_bytes()).decode("ascii")
        prompt = (
            f"Hãy nghe file âm thanh dài {total_dur:.1f} giây này và tạo phụ đề tiếng Việt chuẩn xác, tự nhiên.\n"
            "Yêu cầu BẮT BUỘC:\n"
            "1. Trả về DUY NHẤT mảng JSON hợp lệ theo mẫu: [{\"start\": 0.0, \"end\": 2.4, \"text\": \"Câu phụ đề ngắn gọn\"}].\n"
            "2. Mỗi câu ngắn 5-11 từ để hiển thị đẹp trên video dọc Reels.\n"
            "3. Nếu chỉ có nhạc nền, KHÔNG có lời nói, trả về [].\n"
            "4. Không giải thích, không markdown thừa."
        )
        for model in _discover_gemini_models(gem_key):
            try:
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    params={"key": gem_key},
                    json={
                        "contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": "audio/mp3", "data": aud_b64}}]}],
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


def process_single_video(in_mp4: Path, out_mp4: Path, options: Dict[str, Any], work_dir: Path) -> Tuple[bool, str]:
    mode = str(options.get("mode") or "fast_postfx")
    ff = get_ffmpeg_exe()
    info = probe_video_info(ff, in_mp4)
    ref_w = min(info.get("width", 720), info.get("height", 1280)) or 720
    margin = max(6, int(options.get("orbit_margin", 24)))
    speed = float(options.get("orbit_speed", 95.0))

    if mode == "full_remix":
        try:
            from studio_all_in_one.video_remix_aio import remix_videos_auto
            subs_list: List[str] = []
            gem_key = get_gemini_key()
            if options.get("enable_sub", True) and gem_key and info.get("has_audio"):
                srt_tmp = work_dir / "remix_asr.srt"
                ok_s, _ = generate_auto_srt_gemini(in_mp4, srt_tmp, info["duration"], gem_key)
                if ok_s and srt_tmp.exists():
                    for blk in srt_tmp.read_text(encoding="utf-8", errors="ignore").split("\n\n"):
                        lns = [x.strip() for x in blk.splitlines() if x.strip()]
                        if len(lns) >= 3:
                            subs_list.append(" ".join(lns[2:]))
            remix_videos_auto(
                video_paths=[in_mp4],
                new_subs=subs_list,
                out_mp4=out_mp4,
                target_duration_sec=min(60.0, max(8.0, float(info["duration"]))),
                num_segments=max(1, min(6, len(subs_list) or 4)),
                burn_sub=bool(options.get("enable_sub", True) and bool(subs_list)),
                enable_tts=False,
                bgm_volume=0.0,
                out_size=(720, 1280),
                sharpen=True,
            )
            if is_valid_mp4(out_mp4):
                return True, f"Full Remix OK ({len(subs_list)} dòng sub)"
            return False, "remix_videos_auto không tạo ra MP4 hợp lệ."
        except Exception as e:
            return False, f"Lỗi Full Remix: {str(e)[:180]}"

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
            font_size=int(options.get("wm_font_size", 28)),
            color_hex=str(options.get("wm_color", "#FFFFFF")),
            stroke_width=int(options.get("wm_stroke", 2)),
            opacity_pct=int(options.get("wm_opacity_pct", 65)),
            angle=float(options.get("wm_angle", 0.0)),
            ref_width=ref_w,
        )

    logo_png = work_dir / "logo_overlay.png"
    has_logo = False
    if options.get("enable_logo", True):
        lg_img = build_logo_patch(
            logo_bytes=options.get("logo_bytes"),
            logo_width_pct=int(options.get("logo_scale_pct", 13)),
            opacity_pct=int(options.get("logo_opacity_pct", 88)),
            circular=bool(options.get("logo_circular", True)),
            ref_width=ref_w,
        )
        if lg_img is not None:
            lg_img.save(str(logo_png), "PNG")
            has_logo = True

    inputs = ["-i", str(in_mp4)]
    filters: List[str] = []
    cur = "0:v"
    next_in = 1

    if has_sub:
        srt_esc = str(srt_p.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        style = "FontName=DejaVu Sans,FontSize=15,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H75000000,BorderStyle=3,Outline=1,Shadow=0,Alignment=2,MarginV=52"
        filters.append(f"[{cur}]subtitles='{srt_esc}':force_style='{style}'[v_sub]")
        cur = "v_sub"

    # Logo chay quanh vien (pha 0.0) hoac co dinh goc duoi phai
    if has_logo:
        inputs.extend(["-i", str(logo_png)])
        idx_l = next_in
        next_in += 1
        frac = max(0.05, min(0.35, float(options.get("logo_scale_pct", 13)) / 100.0))
        filters.append(f"[{idx_l}:v][{cur}]scale2ref=w=main_w*{frac:.3f}:h=ow/mdar[lg_s][base_l]")
        if str(options.get("logo_mode", "orbit")) == "fixed_br":
            filters.append(f"[base_l][lg_s]overlay=x=W-w-{margin}:y=H-h-{margin}:format=auto:eof_action=repeat[v_lg]")
        else:
            lx, ly = build_ffmpeg_perimeter_expr(margin_px=margin, speed_px_s=speed, phase_frac=0.0)
            filters.append(f"[base_l][lg_s]overlay=x='{lx}':y='{ly}':format=auto:eof_action=repeat[v_lg]")
        cur = "v_lg"

    # Watermark chu chay quanh vien (pha 0.5 -> doi dien Logo, khong chong cheo)
    if has_wm:
        inputs.extend(["-i", str(wm_png)])
        idx_w = next_in
        next_in += 1
        wx, wy = build_ffmpeg_perimeter_expr(margin_px=margin, speed_px_s=speed, phase_frac=0.5)
        filters.append(f"[{cur}][{idx_w}:v]overlay=x='{wx}':y='{wy}':format=auto:eof_action=repeat[v_wm]")
        cur = "v_wm"

    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", *inputs]
    if filters:
        cmd.extend(["-filter_complex", ";".join(filters), "-map", f"[{cur}]", "-map", "0:a?"])
    else:
        cmd.extend(["-map", "0:v", "-map", "0:a?"])

    cmd.extend([
        "-map_metadata", "-1",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
        str(out_mp4),
    ])
    r_ff = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if (r_ff.returncode != 0 or not is_valid_mp4(out_mp4)) and has_sub:
        opts_nosub = dict(options)
        opts_nosub["enable_sub"] = False
        return process_single_video(in_mp4, out_mp4, opts_nosub, work_dir)
    if r_ff.returncode == 0 and is_valid_mp4(out_mp4):
        return True, " | ".join(notes) if notes else "Logo + Watermark chạy viền OK"
    return False, f"FFmpeg lỗi (rc={r_ff.returncode}, size={out_mp4.stat().st_size if out_mp4.exists() else 0}): {(r_ff.stderr or '')[-240:]}"


# ==============================================================================
# PERSISTENT BACKGROUND WORKER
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
        "status": "running", "started_at": now_vn_str(), "updated_at": now_vn_str(),
        "dst_folder_id": extract_folder_id(dst_folder), "mode": options.get("mode", "fast_postfx"),
        "total": len(todo_items), "done": 0, "ok": 0, "skipped": 0, "failed": 0,
        "current": "Khởi tạo luồng nền...", "items": [],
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
                    state["current"] = f"Đã dừng an toàn sau {idx - 1}/{len(todo_items)} video."
                    state["updated_at"] = now_vn_str()
                    _save_batch_state(state)
                    return

                fname, fid = str(it["name"]), str(it["id"])
                state["current"] = f"[{idx}/{len(todo_items)}] Đang xử lý {fname}..."
                state["updated_at"] = now_vn_str()
                _save_batch_state(state)

                t0 = time.time()
                td = Path(tempfile.mkdtemp(prefix="gd_batch_"))
                rec = {"stt": it.get("stt"), "name": fname, "status": "", "detail": "", "url": "", "sec": 0.0}
                try:
                    if not overwrite:
                        ex_id = find_existing_file_in_folder(svc, state["dst_folder_id"], fname)
                        if ex_id:
                            state["skipped"] += 1
                            state["done"] += 1
                            rec.update({"status": "⏭️ Bỏ qua (đã có)", "detail": "Đã có ở Drive đích", "url": f"https://drive.google.com/file/d/{ex_id}/view"})
                            state["items"].append(rec)
                            _save_batch_state(state)
                            continue

                    in_p = td / f"src_{fname}"
                    ok_dl, msg_dl = download_drive_video(fid, in_p, svc=svc)
                    if not ok_dl:
                        state["failed"] += 1
                        state["done"] += 1
                        rec.update({"status": "❌ Lỗi tải", "detail": msg_dl})
                        state["items"].append(rec)
                        _save_batch_state(state)
                        continue

                    out_p = td / fname
                    ok_px, msg_px = process_single_video(in_p, out_p, options, td)
                    if not ok_px:
                        state["failed"] += 1
                        state["done"] += 1
                        rec.update({"status": "❌ Lỗi xử lý", "detail": msg_px})
                        state["items"].append(rec)
                        _save_batch_state(state)
                        continue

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
                            rec.update({"status": "✅ Đã lưu mới" if action == "uploaded" else "🔄 Đã ghi đè", "detail": msg_px, "url": msg_up})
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
                    shutil.rmtree(td, ignore_errors=True)

            state["status"] = "done"
            state["current"] = f"Hoàn tất {state['done']}/{state['total']} (Thành công: {state['ok']}, Bỏ qua: {state['skipped']}, Lỗi: {state['failed']})."
            state["updated_at"] = now_vn_str()
            _save_batch_state(state)

    _ACTIVE_THREAD = threading.Thread(target=_run, name="gdrive-batch-worker", daemon=True)
    _ACTIVE_THREAD.start()
    return True
