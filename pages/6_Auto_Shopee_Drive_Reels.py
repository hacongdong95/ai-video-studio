import base64
import html as _html
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
import streamlit as st
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
PRESETS_DIR = ROOT / "presets"
PRESETS_DIR.mkdir(parents=True, exist_ok=True)

CFG_PATH = PRESETS_DIR / "shopee_drive_cfg.json"
HISTORY_PATH = PRESETS_DIR / "shopee_drive_history.json"
PENDING_DAT = PRESETS_DIR / "pending_fb_comments.dat"
SECRETS_FILES = [
    PRESETS_DIR / "BACKUP_CONFIG_DO_NOT_DELETE.dat",
    PRESETS_DIR / "runtime_secrets.dat",
]

GRAPH_BASE = "https://graph.facebook.com/v21.0"
VN_TZ = timezone(timedelta(hours=7))
DEFAULT_PAGE_ID = "102659762922107"
DEFAULT_PAGE_NAME = "Gia Đình Su Đô"


# ==================== VAULT & GITHUB SYNC ====================
def _load_vault() -> dict:
    vault = {}
    for fp in SECRETS_FILES:
        if not fp.exists():
            continue
        try:
            raw = fp.read_text(encoding="utf-8", errors="ignore").strip()
            if raw.startswith("GITCFG:"):
                obj = json.loads(base64.b64decode(raw[7:][::-1]).decode("utf-8"))
                if isinstance(obj, dict):
                    vault.update(obj)
        except Exception:
            pass
    for k in (
        "FB_PAGE_ID",
        "FB_PAGE_ACCESS_TOKEN",
        "GITHUB_PRESET_TOKEN",
        "GITHUB_PRESET_REPO",
        "GITHUB_PRESET_BRANCH",
        "GOOGLE_DRIVE_API_KEY",
    ):
        if os.environ.get(k):
            vault[k] = os.environ[k].strip()
    return vault


def _sanitize_token(raw: str) -> str:
    s = str(raw or "").strip()
    m = re.search(r"(EA[A-Za-z0-9]{20,})", s)
    return m.group(1) if m else s


def _load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save_json(path: Path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _encode_pending_dat(data: dict) -> str:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return "CMTQ1:" + base64.b64encode(raw).decode("ascii")[::-1]


def _decode_pending_dat(text: str) -> dict:
    try:
        s = str(text or "").strip()
        if s.startswith("CMTQ1:"):
            obj = json.loads(base64.b64decode(s[6:][::-1]).decode("utf-8"))
            if isinstance(obj, dict):
                return obj
    except Exception:
        pass
    return {}


def _github_upsert_file(rel_path: str, content_str: str, commit_msg: str, vault: dict) -> tuple[bool, str]:
    tok = str(vault.get("GITHUB_PRESET_TOKEN") or "").strip()
    repo = str(vault.get("GITHUB_PRESET_REPO") or "").strip()
    branch = str(vault.get("GITHUB_PRESET_BRANCH") or "main").strip() or "main"
    if not tok or not repo:
        return False, "Chưa cấu hình GITHUB_PRESET_TOKEN / GITHUB_PRESET_REPO trong Admin Cấu Hình."

    api_url = f"https://api.github.com/repos/{repo}/contents/{rel_path}"
    headers = {
        "Authorization": f"Bearer {tok}",
        "Accept": "application/vnd.github+json",
    }
    sha = None
    try:
        r_get = requests.get(api_url, headers=headers, params={"ref": branch}, timeout=15)
        if r_get.status_code == 200:
            sha = (r_get.json() or {}).get("sha")
    except Exception:
        pass

    payload = {
        "message": commit_msg,
        "content": base64.b64encode(content_str.encode("utf-8")).decode("ascii"),
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha

    try:
        r_put = requests.put(api_url, headers=headers, json=payload, timeout=20)
        if r_put.status_code in (200, 201):
            return True, "Đã đồng bộ lên GitHub."
        return False, f"GitHub API {r_put.status_code}: {r_put.text[:160]}"
    except Exception as e:
        return False, f"Lỗi mạng GitHub: {e}"


def _enqueue_247_comment(video_id: str, page_id: str, token: str, title: str, comment_text: str, vault: dict) -> tuple[bool, str]:
    queue = {}
    if PENDING_DAT.exists():
        queue = _decode_pending_dat(PENDING_DAT.read_text(encoding="utf-8", errors="ignore"))
    queue[str(video_id)] = {
        "page_id": str(page_id).strip(),
        "access_token": _sanitize_token(token),
        "title": str(title)[:120],
        "comment_with_link": str(comment_text).strip(),
        "comment_image_b64": "",
        "created_ts": time.time(),
    }
    encoded = _encode_pending_dat(queue)
    PENDING_DAT.write_text(encoded, encoding="utf-8")
    ok_gh, msg_gh = _github_upsert_file(
        "presets/pending_fb_comments.dat",
        encoded,
        f"Queue auto-comment for scheduled Shopee Reel {video_id} [skip ci]",
        vault,
    )
    return ok_gh, msg_gh


# ==================== GOOGLE DRIVE PARSERS ====================
def _extract_drive_id(url_or_id: str) -> str:
    s = str(url_or_id or "").strip()
    if not s:
        return ""
    patterns = [
        r"/document/d/([A-Za-z0-9_-]{15,})",
        r"/folders/([A-Za-z0-9_-]{15,})",
        r"/file/d/([A-Za-z0-9_-]{15,})",
        r"[?&]id=([A-Za-z0-9_-]{15,})",
    ]
    for pat in patterns:
        m = re.search(pat, s)
        if m:
            return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{15,}", s):
        return s
    return ""


def _fetch_google_doc_text(doc_url: str) -> tuple[bool, str]:
    doc_id = _extract_drive_id(doc_url)
    if not doc_id:
        return False, "Link Google Docs không hợp lệ."
    url = f"https://docs.google.com/document/d/{doc_id}/export?format=txt"
    try:
        r = requests.get(url, timeout=25, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200:
            return False, f"Không đọc được Google Docs (HTTP {r.status_code}). Hãy đảm bảo đã mở chia sẻ 'Bất kỳ ai có đường liên kết đều có thể xem'."
        text = r.content.decode("utf-8-sig", errors="replace")
        return True, text
    except Exception as e:
        return False, f"Lỗi tải Google Docs: {e}"


def _clean_caption_hashtags(text: str) -> str:
    s = str(text or "").strip()
    # Chèn khoảng trắng/xuống dòng nếu hashtag dính sát chữ phía trước
    s = re.sub(r"([^\s#])(#)", r"\1\n\2", s, count=1)
    s = re.sub(r"([^\s#])(#)", r"\1 \2", s)
    return s.strip()


def _parse_numbered_lines(raw_text: str, is_link: bool = False) -> dict[int, str]:
    result: dict[int, str] = {}
    for line in raw_text.splitlines():
        ln = line.strip()
        if not ln:
            continue
        m = re.match(r"^(\d+)\s*[\.\)\-:]\s*(.+)$", ln)
        if not m:
            continue
        idx = int(m.group(1))
        val = m.group(2).strip()
        if is_link:
            m_url = re.search(r"(https?://\S+)", val)
            if m_url:
                val = m_url.group(1).strip().rstrip(".,;)")
        else:
            val = _clean_caption_hashtags(val)
        if val:
            result[idx] = val
    return result


def _list_drive_folder_videos(folder_url: str, api_key: str = "") -> tuple[bool, dict[int, dict], str]:
    folder_id = _extract_drive_id(folder_url)
    if not folder_id:
        return False, {}, "Link thư mục Google Drive không hợp lệ."

    videos: dict[int, dict] = {}
    key = str(api_key or "").strip()

    # 1. Ưu tiên Google Drive API v3 (đọc trọn bộ >300 video có phân trang)
    if key:
        page_token = None
        api_ok = False
        try:
            while True:
                params = {
                    "q": f"'{folder_id}' in parents and trashed = false",
                    "fields": "nextPageToken,files(id,name,mimeType,size)",
                    "pageSize": 1000,
                    "key": key,
                }
                if page_token:
                    params["pageToken"] = page_token
                r = requests.get("https://www.googleapis.com/drive/v3/files", params=params, timeout=25)
                if r.status_code != 200:
                    break
                api_ok = True
                jd = r.json() or {}
                for f in jd.get("files") or []:
                    name = str(f.get("name") or "").strip()
                    m_num = re.match(r"^(\d+)\b", name)
                    if m_num and name.lower().endswith((".mp4", ".mov", ".m4v", ".mkv")):
                        idx = int(m_num.group(1))
                        videos[idx] = {
                            "source": "drive",
                            "file_id": f["id"],
                            "name": name,
                            "size_mb": round(int(f.get("size") or 0) / (1024 * 1024), 2),
                        }
                page_token = jd.get("nextPageToken")
                if not page_token:
                    break
            if api_ok and videos:
                return True, videos, f"Đã quét {len(videos)} video qua Google Drive API v3."
        except Exception:
            pass

    # 2. Fallback: Quét trang công khai embeddedfolderview (không cần API Key, tối đa ~50 file)
    try:
        r = requests.get(
            f"https://drive.google.com/embeddedfolderview?id={folder_id}#list",
            timeout=25,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        if r.status_code != 200:
            return False, {}, f"Không truy cập được thư mục Drive (HTTP {r.status_code})."
        page_html = r.text
        # Bắt cặp id + tên file trong flip-entry
        entries = re.findall(
            r'id="entry-([A-Za-z0-9_-]{15,})".*?class="flip-entry-title">([^<]+)<',
            page_html,
            flags=re.DOTALL,
        )
        for fid, raw_name in entries:
            name = _html.unescape(raw_name).strip()
            m_num = re.match(r"^(\d+)\b", name)
            if m_num and name.lower().endswith((".mp4", ".mov", ".m4v", ".mkv")):
                idx = int(m_num.group(1))
                videos[idx] = {
                    "source": "drive",
                    "file_id": fid,
                    "name": name,
                    "size_mb": 0.0,
                }
        note = (
            f"Đã đọc {len(videos)} video ở chế độ công khai (Google giới hạn ~50 file mới nhất nếu chưa nhập Google Drive API Key)."
            if videos
            else "Không tìm thấy file video đặt tên dạng 1.mp4, 2.mp4... trong chế độ xem công khai."
        )
        return bool(videos), videos, note
    except Exception as e:
        return False, {}, f"Lỗi quét thư mục Drive: {e}"


def _download_drive_video(file_id: str, dest_path: Path) -> tuple[bool, str]:
    sess = requests.Session()
    headers = {"User-Agent": "Mozilla/5.0"}
    url = "https://drive.usercontent.google.com/download"
    params = {"id": file_id, "export": "download", "confirm": "t"}
    try:
        r = sess.get(url, params=params, headers=headers, stream=True, timeout=60)
        if r.status_code != 200 or "text/html" in (r.headers.get("Content-Type") or "").lower():
            # Fallback endpoint cũ
            r = sess.get(
                "https://drive.google.com/uc",
                params={"export": "download", "id": file_id, "confirm": "t"},
                headers=headers,
                stream=True,
                timeout=60,
            )
        if r.status_code != 200:
            return False, f"Tải video từ Drive lỗi HTTP {r.status_code}"
        ctype = (r.headers.get("Content-Type") or "").lower()
        if "text/html" in ctype:
            return False, "Google Drive trả về trang HTML thay vì file MP4 (kiểm tra lại quyền chia sẻ công khai của file)."
        with open(dest_path, "wb") as fh:
            for chunk in r.iter_content(chunk_size=1024 * 256):
                if chunk:
                    fh.write(chunk)
        if dest_path.stat().st_size < 10_000:
            return False, "File tải về quá nhỏ (<10KB), không phải video hợp lệ."
        return True, "OK"
    except Exception as e:
        return False, f"Lỗi tải file Drive: {e}"


# ==================== FFMPEG RANDOM JUMPING WATERMARK ====================
def _get_ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _probe_video_size(ffmpeg_exe: str, video_path: Path) -> tuple[int, int]:
    try:
        proc = subprocess.run(
            [ffmpeg_exe, "-i", str(video_path)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        m = re.search(r"Video:.*?,\s*(\d{3,4})x(\d{3,4})\b", proc.stderr or "")
        if m:
            return int(m.group(1)), int(m.group(2))
    except Exception:
        pass
    return 1080, 1920


def _make_watermark_png(text: str, video_w: int, opacity_pct: int, scale_pct: float, out_png: Path):
    font_size = max(20, int(video_w * (scale_pct / 100.0)))
    font = None
    for fpath in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
    ):
        if Path(fpath).exists():
            try:
                font = ImageFont.truetype(fpath, font_size)
                break
            except Exception:
                pass
    if font is None:
        try:
            font = ImageFont.load_default(size=font_size)
        except Exception:
            font = ImageFont.load_default()

    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)
    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=2)
    tw = max(40, bbox[2] - bbox[0])
    th = max(20, bbox[3] - bbox[1])

    pad = 14
    img = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    alpha = max(35, min(255, int(255 * (opacity_pct / 100.0))))
    shadow_alpha = max(25, int(alpha * 0.7))

    # Đổ bóng nhẹ + chữ trắng viền đen mờ để nổi trên cả nền sáng & tối
    d.text((pad + 2 - bbox[0], pad + 2 - bbox[1]), text, font=font, fill=(0, 0, 0, shadow_alpha))
    d.text(
        (pad - bbox[0], pad - bbox[1]),
        text,
        font=font,
        fill=(255, 255, 255, alpha),
        stroke_width=2,
        stroke_fill=(0, 0, 0, shadow_alpha),
    )
    img.save(out_png, "PNG")


def _apply_random_watermark(
    input_mp4: Path,
    output_mp4: Path,
    wm_text: str,
    jump_sec: float,
    opacity_pct: int,
    scale_pct: float,
    motion_mode: str,
) -> tuple[bool, str]:
    ffmpeg_exe = _get_ffmpeg_exe()
    vw, _ = _probe_video_size(ffmpeg_exe, input_mp4)
    wm_png = output_mp4.with_suffix(".wm.png")
    try:
        _make_watermark_png(wm_text, vw, opacity_pct, scale_pct, wm_png)

        s1 = round(random.uniform(1.0, 99.0), 3)
        s2 = round(random.uniform(1.0, 99.0), 3)
        s3 = round(random.uniform(1.0, 99.0), 3)
        s4 = round(random.uniform(1.0, 99.0), 3)
        step = max(0.8, float(jump_sec))

        if motion_mode == "glide":
            # Lướt mềm quanh màn hình theo quỹ đạo Lissajous ngẫu nhiên
            fx = f"W*0.06+(W*0.88-w)*(0.5+0.48*sin(t*{round(random.uniform(0.45, 0.85), 3)}+{s1}))"
            fy = f"H*0.12+(H*0.72-h)*(0.5+0.48*cos(t*{round(random.uniform(0.35, 0.72), 3)}+{s2}))"
        else:
            # Nhảy random đổi vị trí liên tục sau mỗi `step` giây trong vùng an toàn
            fx = f"W*0.06+(W*0.88-w)*(0.5+0.5*sin(floor(t/{step}+{s1})*12.9898+{s2}))"
            fy = f"H*0.12+(H*0.72-h)*(0.5+0.5*cos(floor(t/{step}+{s3})*78.233+{s4}))"

        filter_complex = f"[0:v][1:v]overlay=x='{fx}':y='{fy}':format=auto[vout]"
        cmd = [
            ffmpeg_exe,
            "-y",
            "-i", str(input_mp4),
            "-i", str(wm_png),
            "-filter_complex", filter_complex,
            "-map", "[vout]",
            "-map", "0:a?",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "23",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "128k",
            "-map_metadata", "-1",
            "-movflags", "+faststart",
            str(output_mp4),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if proc.returncode != 0 or not output_mp4.exists() or output_mp4.stat().st_size < 10_000:
            err_tail = (proc.stderr or "")[-350:]
            return False, f"FFmpeg lỗi đóng watermark: {err_tail}"
        return True, "OK"
    except Exception as e:
        return False, f"Lỗi đóng watermark: {e}"
    finally:
        wm_png.unlink(missing_ok=True)


# ==================== FACEBOOK REELS SCHEDULED UPLOAD ====================
def _verify_fb_page(page_id: str, token: str) -> tuple[bool, str]:
    tok = _sanitize_token(token)
    if not page_id or not tok:
        return False, "Thiếu Page ID hoặc Page Access Token."
    try:
        r = requests.get(
            f"{GRAPH_BASE}/{page_id}",
            params={"fields": "id,name", "access_token": tok},
            timeout=15,
        )
        if r.status_code == 200:
            jd = r.json() or {}
            return True, f"Kết nối thành công: {jd.get('name')} (ID: {jd.get('id')})"
        return False, f"FB API {r.status_code}: {r.text[:220]}"
    except Exception as e:
        return False, f"Lỗi kết nối Facebook: {e}"


def _upload_scheduled_reel(
    mp4_path: Path,
    page_id: str,
    token: str,
    description: str,
    sched_unix: int,
) -> tuple[bool, str, str]:
    tok = _sanitize_token(token)
    # 1. Start
    r_start = requests.post(
        f"{GRAPH_BASE}/{page_id}/video_reels",
        data={"upload_phase": "start", "access_token": tok},
        timeout=30,
    )
    if r_start.status_code != 200:
        return False, "", f"Start lỗi ({r_start.status_code}): {r_start.text[:220]}"
    jd_start = r_start.json() or {}
    video_id = str(jd_start.get("video_id") or "").strip()
    upload_url = str(jd_start.get("upload_url") or f"https://rupload.facebook.com/video-upload/v21.0/{video_id}").strip()
    if not video_id:
        return False, "", f"Không nhận được video_id từ Facebook: {jd_start}"

    # 2. Binary Upload
    file_size = mp4_path.stat().st_size
    with open(mp4_path, "rb") as fh:
        r_up = requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {tok}",
                "offset": "0",
                "file_size": str(file_size),
            },
            data=fh,
            timeout=300,
        )
    if r_up.status_code != 200:
        return False, video_id, f"Upload MP4 lỗi ({r_up.status_code}): {r_up.text[:220]}"

    # 3. Finish + Schedule
    finish_data = {
        "upload_phase": "finish",
        "video_id": video_id,
        "video_state": "SCHEDULED",
        "scheduled_publish_time": int(sched_unix),
        "description": description,
        "access_token": tok,
    }
    r_fin = requests.post(f"{GRAPH_BASE}/{page_id}/video_reels", data=finish_data, timeout=45)
    if r_fin.status_code != 200:
        return False, video_id, f"Finish/Schedule lỗi ({r_fin.status_code}): {r_fin.text[:220]}"
    return True, video_id, "Đã lên lịch Reels thành công!"


# ==================== SCHEDULE GENERATOR ====================
def _generate_schedule_times(
    count: int,
    start_dt: datetime,
    min_hours: float,
    max_hours: float,
    skip_night: bool,
    night_start_h: int = 22,
    night_end_h: int = 7,
) -> list[datetime]:
    times: list[datetime] = []
    cur = start_dt
    min_m = max(15, int(round(min_hours * 60)))
    max_m = max(min_m, int(round(max_hours * 60)))

    for i in range(count):
        if i > 0:
            cur = cur + timedelta(minutes=random.randint(min_m, max_m))
        if skip_night:
            if cur.hour >= night_start_h:
                cur = (cur + timedelta(days=1)).replace(
                    hour=night_end_h, minute=random.randint(5, 45), second=0, microsecond=0
                )
            elif cur.hour < night_end_h:
                cur = cur.replace(
                    hour=night_end_h, minute=random.randint(5, 45), second=0, microsecond=0
                )
        times.append(cur)
    return times


# ==================== STREAMLIT UI ====================
st.set_page_config(page_title="Auto Shopee Drive → Reels", page_icon="🛒", layout="wide")
st.title("🛒 Auto Shopee Drive → Facebook Reels (Watermark Random + Lịch 2–3h)")
st.caption(
    "Tự động ghép Video + Tiêu đề + Link Shopee Affiliate theo STT từ Google Drive, "
    "đóng watermark nhảy random quanh màn hình chống reup và lên lịch giãn cách 2–3 tiếng tránh spam."
)

vault = _load_vault()
saved_cfg = _load_json(CFG_PATH, {})
history_map = _load_json(HISTORY_PATH, {})

# 1. CẤU HÌNH FANPAGE & 3 NGUỒN GOOGLE DRIVE
with st.expander("⚙️ 1. Cấu hình Fanpage đích & 3 link Google Drive", expanded=True):
    c_fb1, c_fb2, c_fb3 = st.columns([1.2, 2.2, 1.0])
    target_page_id = c_fb1.text_input(
        "Facebook Page ID đích",
        value=saved_cfg.get("page_id") or DEFAULT_PAGE_ID,
        key="sd_page_id",
        help="Mặc định: Gia Đình Su Đô (102659762922107)",
    )
    default_tok = saved_cfg.get("page_token") or vault.get("FB_PAGE_ACCESS_TOKEN", "")
    target_page_token = c_fb2.text_input(
        "Page Access Token (của Page 102659762922107)",
        value=default_tok,
        type="password",
        key="sd_page_token",
        help="Dán Page Access Token dài hạn của chính Fanpage 102659762922107 (nếu đang dùng token của Page cũ trong Admin Cấu Hình thì cần dán token của Page mới vào đây).",
    )
    if c_fb3.button("🔌 Test kết nối Page", use_container_width=True, key="sd_btn_test_fb"):
        ok_fb, msg_fb = _verify_fb_page(target_page_id.strip(), target_page_token.strip())
        if ok_fb:
            st.success(msg_fb)
        else:
            st.error(msg_fb)

    st.divider()
    doc_title_url = st.text_input(
        "📄 Link Google Docs — Tiêu đề & Hashtag (mỗi sản phẩm 1 dòng: 1. 2. 3...)",
        value=saved_cfg.get("doc_title_url", ""),
        placeholder="Dán link Google Docs chứa tiêu đề video...",
        key="sd_doc_title_url",
    )
    doc_aff_url = st.text_input(
        "🔗 Link Google Docs — Link Affiliate Shopee (mỗi sản phẩm 1 dòng: 1. 2. 3...)",
        value=saved_cfg.get("doc_aff_url", ""),
        placeholder="Dán link Google Docs chứa link Shopee affiliate...",
        key="sd_doc_aff_url",
    )

    v_src_col1, v_src_col2 = st.columns([2.2, 1.3])
    folder_video_url = v_src_col1.text_input(
        "📁 Link thư mục Google Drive chứa video (1.mp4, 2.mp4...)",
        value=saved_cfg.get("folder_video_url", ""),
        placeholder="Dán link thư mục Google Drive chứa kho video...",
        key="sd_folder_video_url",
    )
    gdrive_api_key = v_src_col2.text_input(
        "🔑 Google Drive API Key (tuỳ chọn, để đọc >50 video)",
        value=saved_cfg.get("gdrive_api_key") or vault.get("GOOGLE_DRIVE_API_KEY", ""),
        type="password",
        key="sd_gdrive_api_key",
        help="Nếu thư mục Drive có hơn 50 video, điền Google Drive API Key miễn phí để đọc đủ 100% file (hoặc dùng tải file từ máy ở dưới).",
    )

    btn_save_cfg, btn_load_drive = st.columns(2)
    if btn_save_cfg.button("💾 Lưu cấu hình 3 link Drive & Page", use_container_width=True, key="sd_save_cfg"):
        new_cfg = {
            "page_id": target_page_id.strip(),
            "page_token": target_page_token.strip(),
            "doc_title_url": doc_title_url.strip(),
            "doc_aff_url": doc_aff_url.strip(),
            "folder_video_url": folder_video_url.strip(),
            "gdrive_api_key": gdrive_api_key.strip(),
        }
        _save_json(CFG_PATH, new_cfg)
        st.success("Đã lưu cấu hình cục bộ thành công!")

    if btn_load_drive.button("🔄 Quét & Khớp dữ liệu từ 3 link Google Drive", type="primary", use_container_width=True, key="sd_scan_drive"):
        with st.spinner("Đang đọc Google Docs tiêu đề, link Shopee và danh sách video..."):
            ok_t, raw_t = _fetch_google_doc_text(doc_title_url)
            ok_a, raw_a = _fetch_google_doc_text(doc_aff_url)
            titles_map = _parse_numbered_lines(raw_t, is_link=False) if ok_t else {}
            aff_map = _parse_numbered_lines(raw_a, is_link=True) if ok_a else {}

            if not ok_t:
                st.error(f"Lỗi đọc Doc Tiêu đề: {raw_t}")
            if not ok_a:
                st.error(f"Lỗi đọc Doc Link AFF: {raw_a}")

            ok_v, vid_map, msg_v = _list_drive_folder_videos(folder_video_url, gdrive_api_key)
            st.session_state["sd_titles_map"] = titles_map
            st.session_state["sd_aff_map"] = aff_map
            st.session_state["sd_drive_videos"] = vid_map
            st.info(
                f"📊 Kết quả quét: **{len(titles_map)}** tiêu đề | **{len(aff_map)}** link Shopee AFF | **{len(vid_map)}** video từ Drive. ({msg_v})"
            )

# Nguồn video bổ sung (phòng khi thư mục Drive >50 file chưa có API Key)
with st.expander("📂 Tuỳ chọn bổ sung: Nạp video từ máy tính / Upload trực tiếp (ghép theo tên 1.mp4, 2.mp4...)", expanded=False):
    local_dir_str = st.text_input(
        "Đường dẫn thư mục video trên máy (chỉ dùng khi chạy local Windows)",
        value="",
        placeholder=r"VD: D:\shopee_videos",
        key="sd_local_dir",
    )
    uploaded_mp4s = st.file_uploader(
        "Hoặc kéo thả trực tiếp các file MP4 (1.mp4, 2.mp4...) lên đây",
        type=["mp4", "mov", "m4v"],
        accept_multiple_files=True,
        key="sd_upload_mp4s",
    )

# Tổng hợp bản đồ video (Drive + Local + Upload)
titles_map: dict[int, str] = st.session_state.get("sd_titles_map", {})
aff_map: dict[int, str] = st.session_state.get("sd_aff_map", {})
video_map: dict[int, dict] = dict(st.session_state.get("sd_drive_videos", {}))

if local_dir_str.strip() and Path(local_dir_str.strip()).is_dir():
    for fp in Path(local_dir_str.strip()).iterdir():
        if fp.is_file() and fp.suffix.lower() in (".mp4", ".mov", ".m4v", ".mkv"):
            m_num = re.match(r"^(\d+)\b", fp.name)
            if m_num:
                video_map[int(m_num.group(1))] = {
                    "source": "local",
                    "path": str(fp),
                    "name": fp.name,
                    "size_mb": round(fp.stat().st_size / (1024 * 1024), 2),
                }

if uploaded_mp4s:
    for uf in uploaded_mp4s:
        m_num = re.match(r"^(\d+)\b", uf.name)
        if m_num:
            video_map[int(m_num.group(1))] = {
                "source": "upload",
                "file_obj": uf,
                "name": uf.name,
                "size_mb": round(uf.size / (1024 * 1024), 2),
            }

# 2. CẤU HÌNH WATERMARK RANDOM & LỊCH ĐĂNG 2-3 TIẾNG
st.subheader("🎨 2. Cấu hình Watermark nhảy random & Lịch đăng giãn cách 2–3 tiếng")
col_wm, col_sc = st.columns(2)

with col_wm:
    wm_text = st.text_input("Nội dung Watermark", value="GiaDinhSuDo", key="sd_wm_text")
    wm_mode = st.selectbox(
        "Kiểu chuyển động Watermark",
        options=["jump", "glide"],
        format_func=lambda x: "🔀 Nhảy random từng vị trí quanh màn hình (khuyên dùng)" if x == "jump" else "🌊 Lướt mềm liên tục quanh màn hình",
        key="sd_wm_mode",
    )
    w1, w2, w3 = st.columns(3)
    wm_jump_sec = w1.number_input("Nhảy mỗi (giây)", min_value=1.0, max_value=10.0, value=2.5, step=0.5, key="sd_wm_jump")
    wm_opacity = w2.slider("Độ rõ (%)", min_value=25, max_value=95, value=60, key="sd_wm_op")
    wm_scale = w3.slider("Cỡ chữ (%)", min_value=3.0, max_value=9.0, value=5.2, step=0.2, key="sd_wm_scale")

with col_sc:
    now_vn = datetime.now(VN_TZ)
    default_start = (now_vn + timedelta(minutes=30)).replace(second=0, microsecond=0)
    d1, d2 = st.columns(2)
    start_date = d1.date_input("📅 Ngày bắt đầu đăng (Giờ VN)", value=default_start.date(), key="sd_start_date")
    start_time_str = d2.text_input("⏰ Giờ bắt đầu (HH:MM)", value=default_start.strftime("%H:%M"), key="sd_start_time")

    h1, h2 = st.columns(2)
    min_gap_h = h1.number_input("Giãn cách tối thiểu (giờ)", min_value=0.5, max_value=12.0, value=2.0, step=0.5, key="sd_min_h")
    max_gap_h = h2.number_input("Giãn cách tối đa (giờ)", min_value=0.5, max_value=24.0, value=3.0, step=0.5, key="sd_max_h")
    skip_night = st.checkbox("🌙 Tự động né giờ đêm (chỉ đăng 07:00 – 22:30)", value=True, key="sd_skip_night")

cmt_template = st.text_area(
    "💬 Mẫu bình luận tự động gắn Link Shopee Affiliate (dùng {link} làm vị trí chèn link)",
    value="🛒 Link mua sản phẩm chính hãng ưu đãi tại đây nha cả nhà:\n{link}",
    height=75,
    key="sd_cmt_tpl",
)

# 3. CHỌN DANH SÁCH SẢN PHẨM & XEM TRƯỚC LỊCH ĐĂNG
st.subheader("📋 3. Bảng đối chiếu sản phẩm & Xem trước lịch đăng")

all_nums = sorted(set(titles_map.keys()) | set(aff_map.keys()) | set(video_map.keys()))
if not all_nums:
    st.warning("👆 Hãy dán 3 link Google Drive ở mục 1 rồi bấm **🔄 Quét & Khớp dữ liệu từ 3 link Google Drive** để xem danh sách sản phẩm.")
else:
    f1, f2, f3, f4 = st.columns([1, 1, 1.5, 1.5])
    stt_from = f1.number_input("Từ STT", min_value=1, max_value=9999, value=min(all_nums), key="sd_stt_from")
    stt_to = f2.number_input("Đến STT", min_value=1, max_value=9999, value=max(all_nums), key="sd_stt_to")
    only_ready = f3.checkbox("✅ Chỉ chọn mục có ĐỦ Video + Title + Link AFF", value=True, key="sd_only_ready")
    skip_posted = f4.checkbox("🚫 Bỏ qua STT đã lên lịch trước đó", value=True, key="sd_skip_posted")

    selected_items = []
    preview_rows = []
    for idx in all_nums:
        if idx < stt_from or idx > stt_to:
            continue
        has_v = idx in video_map
        has_t = idx in titles_map
        has_a = idx in aff_map
        is_posted = str(idx) in history_map

        if only_ready and not (has_v and has_t and has_a):
            continue
        if skip_posted and is_posted:
            continue

        status_lbl = "✅ Sẵn sàng" if (has_v and has_t and has_a) else "⚠️ Thiếu dữ liệu"
        if is_posted:
            status_lbl = "📌 Đã lên lịch"

        selected_items.append(idx)
        preview_rows.append(
            {
                "STT": idx,
                "Video": video_map[idx]["name"] if has_v else "❌ Chưa có",
                "Tiêu đề": (titles_map[idx][:65] + "...") if has_t and len(titles_map[idx]) > 65 else titles_map.get(idx, "❌ Thiếu"),
                "Link Shopee AFF": aff_map.get(idx, "❌ Chưa có"),
                "Trạng thái": status_lbl,
            }
        )

    # Parse giờ bắt đầu
    try:
        hh, mm = [int(x) for x in start_time_str.strip().replace("h", ":").split(":")[:2]]
        start_dt_vn = datetime(start_date.year, start_date.month, start_date.day, hh, mm, tzinfo=VN_TZ)
    except Exception:
        start_dt_vn = default_start
        st.warning("Định dạng giờ bắt đầu chưa chuẩn (HH:MM), đang dùng giờ mặc định +30 phút.")

    # Giữ ổn định lịch dự kiến khi chưa bấm chạy
    sched_seed_key = f"{selected_items}_{start_dt_vn.isoformat()}_{min_gap_h}_{max_gap_h}_{skip_night}"
    if st.session_state.get("sd_sched_key") != sched_seed_key:
        st.session_state["sd_sched_key"] = sched_seed_key
        st.session_state["sd_sched_times"] = _generate_schedule_times(
            len(selected_items), start_dt_vn, min_gap_h, max_gap_h, skip_night
        )
    sched_times: list[datetime] = st.session_state.get("sd_sched_times", [])

    for row, dt_vn in zip(preview_rows, sched_times):
        row["Giờ lên sóng (VN)"] = dt_vn.strftime("%d/%m/%Y %H:%M")

    st.dataframe(preview_rows, use_container_width=True, hide_index=True)

    runnable_indices = [
        i for i, idx in enumerate(selected_items)
        if idx in video_map and idx in titles_map
    ]
    st.caption(f"Đang chọn **{len(runnable_indices)}** video hợp lệ để đóng watermark `{wm_text}` & hẹn lịch lên Page **{DEFAULT_PAGE_NAME} ({target_page_id})**.")

    # 4. CHẠY HÀNG LOẠT
    if st.button("🚀 BẮT ĐẦU ĐÓNG WATERMARK & LÊN LỊCH HÀNG LOẠT", type="primary", use_container_width=True, disabled=(len(runnable_indices) == 0), key="sd_btn_run"):
        ok_fb, msg_fb = _verify_fb_page(target_page_id.strip(), target_page_token.strip())
        if not ok_fb:
            st.error(f"Dừng lại — Token/Page ID chưa kết nối được với Facebook: {msg_fb}")
            st.stop()

        prog = st.progress(0.0)
        log_box = st.empty()
        logs = []
        done_count = 0

        with tempfile.TemporaryDirectory(prefix="shopee_reels_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            total = len(runnable_indices)

            for step_i, list_pos in enumerate(runnable_indices, 1):
                idx = selected_items[list_pos]
                dt_vn = sched_times[list_pos]
                now_check = datetime.now(VN_TZ)
                if (dt_vn - now_check).total_seconds() < 15 * 60:
                    dt_vn = now_check + timedelta(minutes=20)
                if (dt_vn - now_check).days > 28:
                    logs.append(f"⚠️ STT {idx}: Quá giới hạn hẹn lịch 29 ngày của Meta ({dt_vn.strftime('%d/%m %H:%M')}) — bỏ qua.")
                    log_box.markdown("\n\n".join(logs))
                    continue

                vinfo = video_map[idx]
                caption = titles_map[idx]
                aff_link = aff_map.get(idx, "").strip()

                logs.append(f"⏳ **[{step_i}/{total}] STT {idx}** (`{vinfo['name']}`) → dự kiến đăng **{dt_vn.strftime('%d/%m/%Y %H:%M')}**...")
                log_box.markdown("\n\n".join(logs))

                # B1: Lấy file MP4 nguồn
                raw_mp4 = tmp_path / f"raw_{idx}.mp4"
                if vinfo["source"] == "drive":
                    ok_dl, msg_dl = _download_drive_video(vinfo["file_id"], raw_mp4)
                    if not ok_dl:
                        logs[-1] = f"❌ **STT {idx}**: Lỗi tải video từ Drive — {msg_dl}"
                        log_box.markdown("\n\n".join(logs))
                        prog.progress(step_i / total)
                        continue
                elif vinfo["source"] == "local":
                    shutil.copy2(vinfo["path"], raw_mp4)
                else:
                    raw_mp4.write_bytes(vinfo["file_obj"].getvalue())

                # B2: Đóng watermark nhảy random
                wm_mp4 = tmp_path / f"wm_{idx}.mp4"
                ok_wm, msg_wm = _apply_random_watermark(
                    raw_mp4, wm_mp4, wm_text.strip() or "GiaDinhSuDo", wm_jump_sec, wm_opacity, wm_scale, wm_mode
                )
                if not ok_wm:
                    logs[-1] = f"❌ **STT {idx}**: {msg_wm}"
                    log_box.markdown("\n\n".join(logs))
                    prog.progress(step_i / total)
                    continue

                # B3: Upload & hẹn lịch lên Facebook Reels
                ok_up, vid_id, msg_up = _upload_scheduled_reel(
                    wm_mp4,
                    target_page_id.strip(),
                    target_page_token.strip(),
                    caption,
                    int(dt_vn.timestamp()),
                )
                if not ok_up:
                    logs[-1] = f"❌ **STT {idx}**: {msg_up}"
                    log_box.markdown("\n\n".join(logs))
                    prog.progress(step_i / total)
                    continue

                # B4: Đẩy hàng đợi tự động bình luận Link Shopee sang GitHub Actions 24/7
                cmt_status = "Không có link AFF"
                if aff_link:
                    cmt_body = cmt_template.replace("{link}", aff_link).strip()
                    ok_gh, msg_gh = _enqueue_247_comment(
                        vid_id, target_page_id.strip(), target_page_token.strip(), f"STT {idx} - {caption[:50]}", cmt_body, vault
                    )
                    cmt_status = "✅ Đã đưa vào hàng đợi 24/7 GitHub Actions" if ok_gh else f"⚠️ Lưu local (chưa sync GitHub: {msg_gh})"

                history_map[str(idx)] = {
                    "video_id": vid_id,
                    "scheduled_vn": dt_vn.strftime("%d/%m/%Y %H:%M"),
                    "page_id": target_page_id.strip(),
                    "aff_link": aff_link,
                }
                _save_json(HISTORY_PATH, history_map)
                done_count += 1

                logs[-1] = (
                    f"✅ **STT {idx}** đã lên lịch lúc **{dt_vn.strftime('%d/%m/%Y %H:%M')}** "
                    f"(Reel ID: `{vid_id}`) | Bình luận AFF: {cmt_status}"
                )
                log_box.markdown("\n\n".join(logs))
                prog.progress(step_i / total)
                raw_mp4.unlink(missing_ok=True)
                wm_mp4.unlink(missing_ok=True)

        st.success(f"🎉 Hoàn tất! Đã xử lý watermark và lên lịch thành công **{done_count}/{len(runnable_indices)}** video.")
