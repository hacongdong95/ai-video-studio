from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Optional

import requests
import streamlit as st

try:
    import imageio_ffmpeg
    FFMPEG_BIN = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    FFMPEG_BIN = shutil.which("ffmpeg") or "ffmpeg"

try:
    from studio_all_in_one.bgm_helper import list_local_bgm
except Exception:
    def list_local_bgm() -> list[Path]:
        return []

try:
    from studio_all_in_one.video_remix_aio import (
        apply_sudo_logo_ffmpeg,
        transcribe_and_rewrite_subs,
    )
except Exception:
    apply_sudo_logo_ffmpeg = None
    transcribe_and_rewrite_subs = None

try:
    from studio_all_in_one.admin_config import get_secret as _ac_get_secret
except Exception:
    def _ac_get_secret(k: str) -> str:
        return os.environ.get(k, "")

DROP_BGM_DIR = Path("assets/bgm_drops")
DROP_BGM_DIR.mkdir(parents=True, exist_ok=True)

st.set_page_config(
    page_title="TikTok Batch Remix (Không Logo)",
    page_icon="🎵",
    layout="wide",
)

st.title("🎵 TikTok Batch Remix — Lưu Vĩnh Viễn Nhạc Drop, Biến Đổi Sub & Watermark Chạy Random")
st.caption(
    "1) Đưa album nhạc → Gemini tự cắt đoạn cao trào (≤ 30s) & lưu vĩnh viễn vào `assets/bgm_drops/`. "
    "2) Dán hàng loạt link TikTok VN → Tải không logo → Làm mờ sub cũ & viết lại sub mới bằng AI → "
    "Đóng Logo góc dưới phải + Watermark chạy random màn hình + Nhạc nền KHÔNG đụng hàng."
)

# ================= HELPERS: GEMINI CẮT ĐOẠN CAO TRÀO (<= 30S) =================
def _get_gemini_key() -> str:
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = (st.secrets.get(k, "") if hasattr(st, "secrets") else "") or _ac_get_secret(k) or os.environ.get(k, "")
        if val:
            return str(val).strip()
    return ""


def _probe_duration_sec(audio_path: Path) -> float:
    try:
        r = subprocess.run(
            [FFMPEG_BIN, "-i", str(audio_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=20,
        )
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr or "")
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 0.0


def _detect_climaxes_dsp(
    audio_path: Path,
    total_dur: float,
    clip_len: int = 30,
    min_gap_sec: int = 55,
    progress_cb=None,
) -> list[tuple[float, float, str]]:
    """Bo do Drop & Diep khuc da dai tan (FFmpeg + NumPy): bat dung Sub-bass + Vocal/Chorus + Do bat Drop."""
    import numpy as np

    clip_len = max(10, min(30, int(clip_len)))
    if total_dur <= 0:
        return []
    if total_dur <= clip_len + 2.0:
        return [(0.0, round(total_dur, 2), "Full track")]

    if progress_cb:
        progress_cb(0.18, "🔊 Đang giải mã sóng âm (DSP đa dải tần: Bass + Điệp khúc + Độ bật Drop)...")

    sr = 8000
    cmd = [
        FFMPEG_BIN, "-y", "-v", "error",
        "-i", str(audio_path),
        "-ac", "1", "-ar", str(sr),
        "-f", "s16le", "pipe:1",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    if proc.returncode != 0 or len(proc.stdout) < sr * 4:
        return []

    samples = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    hop = sr // 2  # 0.5 giay / khung
    n_frames = len(samples) // hop
    if n_frames < 8:
        return [(0.0, min(total_dur, float(clip_len)), "Short track")]

    if progress_cb:
        progress_cb(0.55, "🎛️ Đang phân tích phổ tần Bass (40-180Hz) & Điệp khúc (300-2800Hz)...")

    frames = samples[: n_frames * hop].reshape(n_frames, hop)
    win_hann = np.hanning(hop).astype(np.float32)
    spec = np.abs(np.fft.rfft(frames * win_hann, axis=1))
    freqs = np.fft.rfftfreq(hop, d=1.0 / sr)

    bass_mask = (freqs >= 40.0) & (freqs <= 180.0)
    chorus_mask = (freqs >= 300.0) & (freqs <= 2800.0)
    high_mask = (freqs >= 2800.0) & (freqs <= 3900.0)

    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-10)
    bass_e = np.mean(spec[:, bass_mask], axis=1)
    chorus_e = np.mean(spec[:, chorus_mask], axis=1)
    high_e = np.mean(spec[:, high_mask], axis=1)

    def _norm(arr):
        p5, p95 = np.percentile(arr, 5), np.percentile(arr, 95)
        return np.clip((arr - p5) / max(1e-6, p95 - p5), 0.0, 1.5)

    n_rms = _norm(rms)
    n_bass = _norm(bass_e)
    n_chorus = _norm(chorus_e)
    n_high = _norm(high_e)

    # Nang luong tong hop cho tung khung 0.5s (uu tien diep khuc + bass manh)
    energy = 0.36 * n_chorus + 0.34 * n_bass + 0.22 * n_rms + 0.08 * n_high

    # Tinh do bat cao trao (Drop jump): trung binh 8s sau tru 6s truoc
    cs = np.concatenate(([0.0], np.cumsum(energy)))
    w_prev = 12  # 6s
    w_next = 16  # 8s
    w_clip = max(4, min(n_frames - 1, int(clip_len * 2)))  # do dai 30s tinh bang khung 0.5s

    idx = np.arange(n_frames)
    p0 = np.maximum(0, idx - w_prev)
    prev_avg = (cs[idx] - cs[p0]) / np.maximum(1, idx - p0)

    n1 = np.minimum(n_frames, idx + w_next)
    next_avg = (cs[n1] - cs[idx]) / np.maximum(1, n1 - idx)

    c1 = np.minimum(n_frames, idx + w_clip)
    clip_avg = (cs[c1] - cs[idx]) / np.maximum(1, c1 - idx)

    drop_jump = np.maximum(0.0, next_avg - prev_avg)
    # Diem chuan: giu luc deu 30s + do bat Drop ro + bass/chorus khoe
    score = 0.48 * clip_avg + 0.34 * drop_jump + 0.18 * next_avg

    # Loai bo doan qua sat cuoi file (khong du clip_len) va 5s dau dao nhac (neu bai dai)
    max_start_frame = max(1, n_frames - w_clip)
    score[max_start_frame:] = -1.0
    if total_dur > 70:
        score[:10] = -1.0  # bo 5s intro dau

    if progress_cb:
        progress_cb(0.82, "🎯 Đang chọn lọc các đỉnh điệp khúc & khớp nhịp bắt đầu...")

    # Bai le ngan (<= 240s): lay 1 doan diep khuc dinh nhat (hoac 2 neu dai > 150s)
    if total_dur <= 150:
        target_count = 1
        eff_gap = max(35, min_gap_sec)
    elif total_dur <= 260:
        target_count = 2
        eff_gap = max(50, min_gap_sec)
    else:
        # Mashup / Nonstop dai: uoc luong ~1 doan cao trao moi 85-110s, toi da 60 doan
        target_count = min(60, max(3, int(total_dur // 90)))
        eff_gap = max(55, min_gap_sec)

    gap_frames = int(eff_gap * 2)
    work_score = score.copy()
    picked: list[tuple[float, float, str]] = []

    for _ in range(target_count):
        best_i = int(np.argmax(work_score))
        best_val = float(work_score[best_i])
        if best_val <= 0.15:
            break

        # Tinh chinh moc bat dau bam nhip trong +/- 1.5s quanh dinh drop_jump
        lo = max(0, best_i - 3)
        hi = min(max_start_frame, best_i + 4)
        local_onset = lo + int(np.argmax(drop_jump[lo:hi])) if hi > lo else best_i
        start_sec = max(0.0, local_onset * 0.5 - 0.15)
        end_sec = min(total_dur, start_sec + clip_len)
        picked.append((round(start_sec, 2), round(end_sec, 2), f"DSP Drop/Chorus (score {best_val:.2f})"))

        # Triet tieu vung lan can +/- gap_frames de khong cat trung 2 doan trong 1 bai
        s_lo = max(0, best_i - gap_frames)
        s_hi = min(n_frames, best_i + gap_frames)
        work_score[s_lo:s_hi] = -1.0

    picked.sort(key=lambda x: x[0])
    if progress_cb:
        progress_cb(0.95, f"✅ Đã bắt được {len(picked)} đoạn điệp khúc/cao trào chuẩn!")
    return picked


def _detect_climaxes_ffmpeg_fallback(
    audio_path: Path,
    total_dur: float,
    clip_len: int = 30,
    min_gap_sec: int = 60,
) -> list[tuple[float, float, str]]:
    """Fallback cục bộ dùng DSP đa dải tần."""
    try:
        res = _detect_climaxes_dsp(audio_path, total_dur, clip_len=clip_len, min_gap_sec=min_gap_sec)
        if res:
            return res
    except Exception:
        pass
    results: list[tuple[float, float, str]] = []
    if total_dur <= 0:
        return []
    step = max(min_gap_sec, 75)
    t_cur = 25.0 if total_dur > 60 else 0.0
    idx = 1
    while t_cur + 15.0 < total_dur:
        results.append((t_cur, min(total_dur, t_cur + clip_len), f"Auto-slice #{idx}"))
        t_cur += step
        idx += 1
        if len(results) >= 40:
            break
    return results


def _detect_all_climaxes_long_audio(
    audio_path: Path,
    api_key: str,
    clip_len: int = 30,
    chunk_sec: int = 240,
    min_gap_sec: int = 55,
    progress_cb=None,
) -> list[tuple[float, float, str]]:
    """Quét toàn bộ file nhạc (bài lẻ hoặc nonstop 130MB) bằng DSP đa dải tần để bắt đúng điệp khúc & drop."""
    clip_len = max(10, min(30, int(clip_len)))
    total_dur = _probe_duration_sec(audio_path)
    if total_dur <= 0:
        return [(0.0, float(clip_len), "Fallback (không đọc được thời lượng)")]

    try:
        dsp_hits = _detect_climaxes_dsp(
            audio_path,
            total_dur,
            clip_len=clip_len,
            min_gap_sec=min_gap_sec,
            progress_cb=progress_cb,
        )
        if dsp_hits:
            return dsp_hits
    except Exception as ex:
        try:
            st.warning(f"⚠️ DSP gặp lỗi nhẹ ({str(ex)[:120]}), chuyển sang chế độ dự phòng.")
        except Exception:
            pass

    return _detect_climaxes_ffmpeg_fallback(audio_path, total_dur, clip_len=clip_len, min_gap_sec=min_gap_sec)


def _detect_climax_with_gemini(audio_path: Path, api_key: str, clip_len: int = 30) -> tuple[float, float, str]:
    hits = _detect_all_climaxes_long_audio(audio_path, api_key, clip_len=clip_len)
    if hits:
        return hits[0]
    return 0.0, float(min(30, clip_len)), "Fallback"


def _cut_audio_segment(src: Path, out_mp3: Path, start_sec: float, end_sec: float) -> Path:
    dur = max(5.0, min(30.0, end_sec - start_sec))
    cmd = [
        FFMPEG_BIN, "-y",
        "-ss", f"{start_sec:.2f}",
        "-t", f"{dur:.2f}",
        "-i", str(src),
        "-af", f"afade=t=in:st=0:d=0.25,afade=t=out:st={max(0.5, dur - 1.0):.2f}:d=1.0",
        "-c:a", "libmp3lame", "-b:a", "128k",
        str(out_mp3),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    return out_mp3


def _list_drop_bgms() -> list[Path]:
    return sorted([p for p in DROP_BGM_DIR.glob("*.mp3") if p.stat().st_size > 10_000])


# ================= HELPERS: TÁCH & BIẾN ĐỔI SUB AI =================
def _rewrite_sub_with_gemini(src_mp4: Path, fallback_title: str, api_key: str) -> str:
    """Tách audio gốc từ video → gọi Gemini chép & viết lại sub mới khác bản gốc (giống Auto Shopee Video)."""
    if not api_key:
        return fallback_title

    tmp_mp3 = Path(tempfile.mktemp(suffix=".mp3"))
    try:
        subprocess.run(
            [FFMPEG_BIN, "-y", "-i", str(src_mp4), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "40k", "-t", "60", str(tmp_mp3)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=45,
        )
        # Ưu tiên tái sử dụng hàm transcribe_and_rewrite_subs có sẵn nếu tương thích
        if transcribe_and_rewrite_subs is not None:
            try:
                res = transcribe_and_rewrite_subs(str(tmp_mp3), api_key)
                if isinstance(res, str) and res.strip():
                    return res.strip()[:95]
                if isinstance(res, dict):
                    txt = str(res.get("rewritten") or res.get("text") or res.get("sub") or "").strip()
                    if txt:
                        return txt[:95]
            except Exception:
                pass

        # Fallback gọi trực tiếp Gemini Audio -> viết lại 1 câu hook/sub ngắn tự nhiên
        audio_b64 = base64.b64encode(tmp_mp3.read_bytes()).decode("ascii")
        prompt = (
            "Hãy nghe lời thoại tiếng Việt trong video này, sau đó VIẾT LẠI thành 1 câu tiêu đề/sub ngắn gọn "
            "(10-18 từ), tự nhiên, hấp dẫn và KHÁC cách diễn đạt so với bản gốc để làm phụ đề mới. "
            "Chỉ trả về đúng câu đó, không giải thích thêm."
        )
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": "audio/mpeg", "data": audio_b64}},
                    ]
                }
            ],
            "generationConfig": {"temperature": 0.65},
        }
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent?key={api_key}"
        r = requests.post(url, json=payload, timeout=45)
        if r.status_code == 200:
            txt = (
                (r.json() or {})
                .get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
                .strip()
            )
            if txt:
                return _sanitize_for_shopee(txt.replace('"', "").replace("\n", " "))[:95]
    except Exception:
        pass
    finally:
        if tmp_mp3.exists():
            try:
                tmp_mp3.unlink()
            except Exception:
                pass
    return fallback_title



# ================= HELPERS: LỌC SẠCH ĐĂNG SHOPEE (CẤM TIKTOK & CÁ NHÂN) =================
_BAN_SHOPEE_WORDS = [
    r"\btik\s*tok\b", r"\btiktokshop\b", r"\btiktok\s*shop\b", r"\btt\b",
    r"\bdouyin\b", r"\bfyp\b", r"\bfor\s*you\s*page\b", r"\bfor\s*you\b",
    r"\bxuhuong\b", r"\bxu\s*huong\b", r"\bxu\s*hướng\b", r"\bviral\b",
    r"\bgiỏ\s*hàng\s*vàng\b", r"\bgio\s*hang\s*vang\b", r"\bgóc\s*trái\s*màn\s*hình\b",
    r"\bgoc\s*trai\s*man\s*hinh\b", r"\bnhấn\s*vào\s*giỏ\b", r"\blink\s*bio\b",
    r"\bfacebook\b", r"\bfb\b", r"\bzalo\b", r"\binstagram\b", r"\byoutube\b",
    r"\b0\d{8,10}\b", r"@[a-zA-Z0-9._-]+", r"https?://\S+",
]


def _sanitize_for_shopee(text: str) -> str:
    """Xóa sạch mọi từ khóa TikTok, nền tảng khác, @username, SĐT, link."""
    s = str(text or "")
    for pat in _BAN_SHOPEE_WORDS:
        s = re.sub(pat, " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip(" -|•.,;:")
    return s


def _extract_clean_shopee_meta(
    raw_caption: str,
    attached_product_hint: str,
    api_key: str,
) -> dict[str, str]:
    """Dùng Gemini (fallback regex) lọc sạch & tạo: product_name, title, hashtags (có #giadinhsudo)."""
    raw_cap_clean = _sanitize_for_shopee(re.sub(r"#\S+", " ", raw_caption or ""))
    raw_tags = re.findall(r"#([^\s#]+)", raw_caption or "")

    # Lọc hashtag chung chung bằng rule cứng trước
    bad_tag_sub = (
        "tiktok", "douyin", "fyp", "foryou", "xuhuong", "viral", "trending",
        "capcut", "duet", "stitch", "creator", "reviewdao", "koc", "kol",
        "shopcuatoi", "góc", "bio", "zalo", "fb", "facebook", "reels",
    )
    safe_tags: list[str] = []
    for t in raw_tags:
        tl = t.lower()
        if any(b in tl for b in bad_tag_sub):
            continue
        if len(t) < 2 or len(t) > 28:
            continue
        if t.lower() == "giadinhsudo":
            continue
        if t not in safe_tags:
            safe_tags.append(t)

    product_name = _sanitize_for_shopee(attached_product_hint)
    title_out = raw_cap_clean[:95]

    if api_key and (raw_caption or attached_product_hint):
        prompt = (
            "Bạn là chuyên gia biên tập nội dung đăng Shopee Video.\n"
            f"Caption gốc: {raw_caption}\n"
            f"Tên sản phẩm đính kèm gốc (nếu có): {attached_product_hint}\n\n"
            "YÊU CẦU BẮT BUỘC:\n"
            "1. TUYỆT ĐỐI KHÔNG chứa bất kỳ từ nào liên quan đến TikTok, Douyin, FYP, xuhuong, giỏ hàng vàng, "
            "góc trái màn hình, tên kênh cá nhân (@...), số điện thoại, link bio, Zalo, Facebook.\n"
            "2. Trích xuất tên sản phẩm sạch (product_name) PHẢI kèm theo mã model/phiên bản và tên nhà bán hàng/thương hiệu nếu có (ví dụ: Nồi chiên không dầu Sunhouse SHD4026 - Gian hàng Sunhouse). Nếu không có tên sản phẩm đính kèm từ link, hãy tự lọc từ nội dung sub/lời thoại và caption.\n"
            "3. Viết lại tiêu đề ngắn gọn, tự nhiên, hấp dẫn để đăng Shopee (title, khoảng 10-20 từ, KHÔNG chứa hashtag).\n"
            "4. Lọc lấy 4-6 hashtag CHUNG CHUNG về sản phẩm/công dụng/đời sống (KHÔNG chứa tên kênh cá nhân, KHÔNG chứa tiktok/fyp/xuhuong).\n"
            "Chỉ trả về DUY NHẤT JSON:\n"
            '{"product_name": "...", "title": "...", "hashtags": ["tag1", "tag2"]}'
        )
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent?key={api_key}"
            r = requests.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.3}},
                timeout=25,
            )
            if r.status_code == 200:
                txt = (
                    (r.json() or {})
                    .get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                )
                m = re.search(r"\{.*?\}", txt, re.S)
                if m:
                    jd = json.loads(m.group(0))
                    pn = _sanitize_for_shopee(str(jd.get("product_name") or ""))
                    tt = _sanitize_for_shopee(str(jd.get("title") or ""))
                    ht_list = jd.get("hashtags") or []
                    if pn:
                        product_name = pn
                    if tt:
                        title_out = tt
                    if isinstance(ht_list, list) and ht_list:
                        safe_tags = []
                        for h in ht_list:
                            hc = re.sub(r"[^a-zA-Z0-9À-ỹ_]", "", str(h).replace("#", "")).strip()
                            if hc and not any(b in hc.lower() for b in bad_tag_sub) and hc.lower() != "giadinhsudo":
                                if hc not in safe_tags:
                                    safe_tags.append(hc)
        except Exception:
            pass

    # Đảm bảo chốt chặn cuối cùng sạch 100% + gắn #giadinhsudo vào tiêu đề
    title_out = _sanitize_for_shopee(title_out) or "Sản phẩm tiện ích gia đình"
    if "#giadinhsudo" not in title_out.lower():
        title_with_tag = f"{title_out} #giadinhsudo"
    else:
        title_with_tag = title_out
    hashtags_str = " ".join([f"#{t.lstrip('#')}" for t in safe_tags[:6]] + ["#giadinhsudo"])

    return {
        "product_name": _sanitize_for_shopee(product_name) or "(Không rõ — kiểm tra video)",
        "title": title_with_tag,
        "hashtags": hashtags_str,
    }


# ================= HELPERS: TỰ ĐỘNG UPLOAD GOOGLE DRIVE =================
DEFAULT_GDRIVE_FOLDER_ID = "1Tu7BK4j73RS2eKnG9cHVgrKTvibTS-md"


def _upload_to_gdrive(file_path: Path, mime_type: str = "video/mp4", folder_id: str = DEFAULT_GDRIVE_FOLDER_ID) -> str | None:
    """Tải 1 file lên folder Google Drive bằng Service Account trong st.secrets."""
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError:
        return None

    sa_info = None
    try:
        if "gdrive_service_account_json" in st.secrets:
            raw_sa = st.secrets["gdrive_service_account_json"]
            sa_info = json.loads(raw_sa) if isinstance(raw_sa, str) else dict(raw_sa)
        elif Path("config/gdrive_service_account.json").exists():
            sa_info = json.loads(Path("config/gdrive_service_account.json").read_text(encoding="utf-8"))
    except Exception:
        sa_info = None

    if not sa_info:
        return None

    target_folder = st.secrets.get("gdrive_folder_id", folder_id) if hasattr(st, "secrets") else folder_id
    creds = service_account.Credentials.from_service_account_info(
        sa_info,
        scopes=["https://www.googleapis.com/auth/drive.file"],
    )
    service = build("drive", "v3", credentials=creds, cache_discovery=False)
    media = MediaFileUpload(str(file_path), mimetype=mime_type, resumable=True)
    meta = {"name": file_path.name, "parents": [target_folder]}
    created = service.files().create(body=meta, media_body=media, fields="id,webViewLink").execute()
    return created.get("webViewLink") or created.get("id")

# ================= HELPERS: TIKTOK + REMIX =================
def _extract_tiktok_urls(raw_text: str) -> list[str]:
    seen = set()
    urls: list[str] = []
    for line in (raw_text or "").splitlines():
        m = re.search(r"https?://[^\s]+", line.strip())
        if not m:
            continue
        u = m.group(0).strip().rstrip(".,;)")
        if "tiktok.com" in u.lower() and u not in seen:
            seen.add(u)
            urls.append(u)
    return urls


def _download_tiktok_no_wm(url: str, out_dir: Path, idx: int) -> tuple[Optional[Path], str]:
    out_path = out_dir / f"tiktok_{idx:02d}_{hashlib.md5(url.encode()).hexdigest()[:6]}.mp4"
    try:
        r = requests.post(
            "https://www.tikwm.com/api/",
            data={"url": url, "hd": 1},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=25,
        )
        if r.status_code == 200:
            jd = r.json() or {}
            data = jd.get("data") or {}
            play_url = data.get("hdplay") or data.get("play") or ""
            title = str(data.get("title") or "").strip()
            if play_url:
                rv = requests.get(play_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=60, stream=True)
                if rv.status_code == 200:
                    with open(out_path, "wb") as f:
                        for chunk in rv.iter_content(chunk_size=1024 * 256):
                            if chunk:
                                f.write(chunk)
                    if out_path.exists() and out_path.stat().st_size > 20_000:
                        return out_path, title
    except Exception:
        pass

    try:
        cmd = ["yt-dlp", "-f", "mp4/best", "--no-playlist", "--no-warnings", "-o", str(out_path), url]
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
        if out_path.exists() and out_path.stat().st_size > 20_000:
            return out_path, ""
    except Exception as e:
        return None, f"Lỗi tải: {e}"

    return None, "Không lấy được link video không logo."


def _escape_ffmpeg_text(txt: str) -> str:
    return (
        (txt or "")
        .replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
        .replace("\n", " ")
        .strip()
    )


def _remix_single_video(
    src_mp4: Path,
    out_mp4: Path,
    *,
    mirror: bool,
    speed: float,
    crop_pct: int,
    blur_old_sub: bool,
    sub_text: str,
    wm_text: str,
    wm_moving: bool,
    bgm_path: Optional[Path],
    orig_vol: float,
    bgm_vol: float,
    use_sudo_logo: bool,
    sudo_pos: str,
    sudo_scale: int,
) -> Path:
    vf_parts: list[str] = []
    if mirror:
        vf_parts.append("hflip")
    if crop_pct > 0:
        keep = max(0.75, 1.0 - crop_pct / 100.0)
        vf_parts.append(f"crop=iw*{keep:.3f}:ih*{keep:.3f}")
    if abs(speed - 1.0) > 0.01:
        vf_parts.append(f"setpts={1.0/speed:.4f}*PTS")
    vf_parts.append("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920")

    # Làm mờ dải sub cũ (vùng 72%-88% chiều cao) giống Auto Shopee Video
    base_video_label = "[vbase]"
    if blur_old_sub:
        vf_chain_pre = ",".join(vf_parts)
        blur_fc = (
            f"[0:v]{vf_chain_pre},split=2[vmain][vsub];"
            f"[vsub]crop=1080:300:0:1380,boxblur=18:2[vsubblur];"
            f"[vmain][vsubblur]overlay=0:1380{base_video_label}"
        )
    else:
        blur_fc = f"[0:v]{','.join(vf_parts)}{base_video_label}"

    post_parts: list[str] = []
    if sub_text.strip():
        safe_sub = _escape_ffmpeg_text(sub_text.strip()[:95])
        post_parts.append(
            f"drawtext=text='{safe_sub}':fontcolor=white:fontsize=44:box=1:boxcolor=black@0.58:boxborderw=14:"
            "x=(w-text_w)/2:y=1460"
        )

    if wm_text.strip():
        safe_wm = _escape_ffmpeg_text(wm_text.strip()[:40])
        if wm_moving:
            # Quỹ đạo random mượt mà khắp màn hình theo thời gian t
            fx = round(random.uniform(0.35, 0.75), 2)
            fy = round(random.uniform(0.25, 0.55), 2)
            px = round(random.uniform(0.0, 3.14), 2)
            py = round(random.uniform(0.0, 3.14), 2)
            post_parts.append(
                f"drawtext=text='{safe_wm}':fontcolor=white@0.68:fontsize=30:"
                f"shadowcolor=black@0.55:shadowx=2:shadowy=2:"
                f"x='(w-text_w)*(0.5+0.38*sin({fx}*t+{px}))':"
                f"y='(h-text_h)*(0.45+0.32*cos({fy}*t+{py}))'"
            )
        else:
            post_parts.append(
                f"drawtext=text='{safe_wm}':fontcolor=white@0.80:fontsize=30:"
                "shadowcolor=black@0.6:shadowx=2:shadowy=2:x=w-text_w-36:y=48"
            )

    post_chain = ",".join(post_parts) if post_parts else "null"
    atempo_filter = f"atempo={max(0.5, min(2.0, speed)):.3f}," if abs(speed - 1.0) > 0.01 else ""

    cmd = [FFMPEG_BIN, "-y", "-i", str(src_mp4)]
    if bgm_path and bgm_path.exists():
        cmd += ["-stream_loop", "-1", "-i", str(bgm_path)]
        safe_bgm_vol = min(bgm_vol, orig_vol * 0.65)
        fc = (
            f"{blur_fc};"
            f"{base_video_label}{post_chain}[v];"
            f"[0:a]{atempo_filter}volume={orig_vol:.2f}[a0];"
            f"[1:a]volume={safe_bgm_vol:.2f}[a1];"
            f"[a0][a1]amix=inputs=2:duration=first:dropout_transition=2[a]"
        )
        cmd += [
            "-filter_complex", fc,
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
            str(out_mp4),
        ]
    else:
        fc = f"{blur_fc};{base_video_label}{post_chain}[v]"
        cmd += [
            "-filter_complex", fc,
            "-map", "[v]", "-map", "0:a?",
            "-af", f"{atempo_filter}volume={orig_vol:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
            str(out_mp4),
        ]

    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)

    if use_sudo_logo and apply_sudo_logo_ffmpeg is not None:
        try:
            stamped = apply_sudo_logo_ffmpeg(str(out_mp4), pos_choice=sudo_pos, scale_pct=sudo_scale)
            if stamped and Path(stamped).exists():
                return Path(stamped)
        except Exception:
            pass
    return out_mp4


# ================= UI BƯỚC 1: GEMINI CẮT ĐOẠN CAO TRÀO (≤ 30S) & LƯU VĨNH VIỄN =================
with st.expander("✂️ Bước 1: Tải Album nhạc remix hottrend → Gemini tự cắt ≤ 30s & Lưu vĩnh viễn", expanded=True):
    gemini_key_ui = st.text_input(
        "Gemini API Key (để trống sẽ tự lấy từ secrets/env)",
        value="",
        type="password",
    )
    clip_len = st.slider("Độ dài mỗi đoạn cao trào (giây, tối đa 30s)", 12, 30, 30, 1)
    album_files = st.file_uploader(
        "Tải lên 1 loạt bài nhạc remix hottrend (.mp3 / .wav / .m4a)",
        type=["mp3", "wav", "m4a"],
        accept_multiple_files=True,
        key="album_up",
    )
    col_b1, col_b2 = st.columns(2)
    with col_b1:
        if st.button("🔥 Tự dò Điệp khúc & Drop chuẩn (≤30s) → Lưu & Đồng bộ tất cả các Tab", use_container_width=True):
            if not album_files:
                st.warning("Hãy tải lên ít nhất 1 file nhạc trước.")
            else:
                api_k = gemini_key_ui.strip() or _get_gemini_key()
                tmp_album_dir = Path(tempfile.mkdtemp(prefix="tt_album_"))
                pbar = st.progress(0.0)
                ok_cnt = 0
                for idx, uf in enumerate(album_files, start=1):
                    src_p = tmp_album_dir / uf.name
                    with open(src_p, "wb") as _fw:
                        _fw.write(uf.getbuffer())
                    scan_status = st.empty()
                    def _cb(frac, msg):
                        scan_status.info(msg)
                        pbar.progress(min(0.99, max(0.0, frac)))
                    hits = _detect_all_climaxes_long_audio(src_p, api_k, clip_len=clip_len, progress_cb=_cb)
                    scan_status.empty()
                    safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(uf.name).stem)[:28]
                    if not hits:
                        st.warning(f"⚠️ Không tìm thấy đoạn cao trào nào trong `{uf.name}`.")
                    for h_i, (s_sec, e_sec, reason) in enumerate(hits, start=1):
                        out_drop = DROP_BGM_DIR / f"drop_{safe_stem}_{h_i:02d}_{int(s_sec)}s_{int(e_sec)}s.mp3"
                        try:
                            _cut_audio_segment(src_p, out_drop, s_sec, e_sec)
                            ok_cnt += 1
                        except Exception as ex:
                            st.error(f"❌ Lỗi cắt đoạn {h_i} ({s_sec:.0f}s): {ex}")
                    if hits:
                        st.success(f"✅ `{uf.name}` → Đã bắt đúng **{len(hits)}** đoạn điệp khúc/drop chuẩn (mỗi đoạn ≤ {clip_len}s) & đồng bộ vào tất cả các Tab!")
                    pbar.progress(idx / len(album_files))
                st.cache_data.clear()
                st.info(f"Đã lưu **{ok_cnt}** đoạn điệp khúc/cao trào vào `assets/bgm_drops/` (tất cả các Tab đã tự đồng bộ).")

    existing_drops = _list_drop_bgms()
    with col_b2:
        if existing_drops:
            if st.button(f"🗑️ Xóa sạch toàn bộ {len(existing_drops)} bài cũ", key="clear_all_drops_btn", use_container_width=True):
                for _p_del in existing_drops:
                    try:
                        _p_del.unlink()
                    except Exception:
                        pass
                st.cache_data.clear()
                st.rerun()
            zbuf = io.BytesIO()
            with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
                for p in existing_drops:
                    zf.write(p, arcname=p.name)
            st.download_button(
                f"💾 Tải backup kho nhạc ({len(existing_drops)} bài .zip)",
                data=zbuf.getvalue(),
                file_name="bgm_drops_backup.zip",
                mime="application/zip",
                use_container_width=True,
            )
    st.caption(
        f"Kho đoạn cao trào hiện có: **{len(existing_drops)}** bài (`assets/bgm_drops/`). "
        "Lưu vĩnh viễn trên máy cục bộ và có thể `git add assets/bgm_drops && git push` để giữ cố định trên Streamlit Cloud."
    )
    if existing_drops:
        with st.expander(f"🎧 Nghe thử & Quản lý {len(existing_drops)} đoạn cao trào đã cắt", expanded=False):
            for _di, _dp in enumerate(existing_drops):
                _ca, _cb, _cc = st.columns([4, 5, 1])
                with _ca:
                    st.markdown(f"**{_di+1}.** `{_dp.name}`")
                with _cb:
                    st.audio(str(_dp), format="audio/mp3")
                with _cc:
                    if st.button("🗑️", key=f"del_drop_{_di}_{_dp.name}", help="Xóa đoạn này"):
                        try:
                            _dp.unlink()
                            st.rerun()
                        except Exception:
                            pass


# ================= UI BƯỚC 2: BATCH TIKTOK REMIX =================
raw_links = st.text_area(
    "2) Dán danh sách link TikTok Việt Nam (mỗi dòng 1 link):",
    height=140,
    placeholder="https://www.tiktok.com/@user/video/7400000000000000001\nhttps://vt.tiktok.com/ZSxxxxxxx/",
)

c1, c2, c3 = st.columns(3)
with c1:
    st.subheader("🎨 Xào nấu hình ảnh")
    mirror = st.checkbox("Lật ngang video (Mirror)", value=True)
    speed = st.slider("Tốc độ video", 0.90, 1.25, 1.05, 0.01)
    crop_pct = st.slider("Crop nhẹ viền (%)", 0, 12, 4, 1)
    blur_old_sub = st.checkbox("Làm mờ dải Sub cũ (72%–88%)", value=True)

with c2:
    st.subheader("💬 Sub AI & Watermark kép")
    ai_rewrite_sub = st.checkbox("Tách audio & biến đổi Sub mới bằng Gemini AI", value=True)
    custom_sub = st.text_input("Sub / Tiêu đề cố định (nếu muốn ghi đè AI)", value="")
    wm_text = st.text_input("Watermark chữ chạy random màn hình", value="@giadinhsudo")
    wm_moving = st.checkbox("Cho Watermark chữ chạy random khắp màn hình", value=True)
    use_sudo_logo = st.checkbox("Đóng Logo cố định góc dưới phải", value=True)
    sudo_pos = st.selectbox("Vị trí Logo", ["bottom_right", "top_left", "top_right", "bottom_left"], index=0)
    sudo_scale = st.slider("Kích thước Logo (%)", 8, 28, 14, 1)

with c3:
    st.subheader("🎶 Nhạc nền (KHÔNG đụng hàng)")
    drop_bgms = _list_drop_bgms()
    local_bgms = list_local_bgm()
    bgm_source = st.radio(
        "Ưu tiên lấy nhạc từ:",
        ["Kho đoạn cao trào Gemini (assets/bgm_drops)", "Kho nhạc local (bgm_helper)", "Gộp cả hai"],
        index=0,
    )
    use_bgm = st.checkbox("Chèn nhạc nền KHÔNG trùng lặp giữa các video", value=True)
    orig_vol = st.slider("Âm lượng gốc", 0.50, 1.50, 1.00, 0.05)
    bgm_vol = st.slider("Âm lượng nhạc nền (tự giới hạn ≤ 65% gốc)", 0.03, 0.40, 0.15, 0.01)

run_btn = st.button("🚀 Bắt đầu tải & Xào nấu hàng loạt (Không trùng nhạc)", type="primary", use_container_width=True)

if run_btn:
    urls = _extract_tiktok_urls(raw_links)
    if not urls:
        st.warning("Bạn chưa nhập link TikTok hợp lệ nào.")
        st.stop()
    if len(urls) > 15:
        st.warning(f"⚠️ Bạn nhập {len(urls)} link. Để tránh tràn RAM/timeout trên Streamlit Cloud, hệ thống sẽ xử lý tối đa 15 link đầu tiên ở lượt này.")
        urls = urls[:15]
    _gemini_paused = False

    api_k_run = gemini_key_ui.strip() or _get_gemini_key()
    if bgm_source.startswith("Kho đoạn cao trào"):
        bgm_pool = list(drop_bgms)
    elif bgm_source.startswith("Kho nhạc local"):
        bgm_pool = list(local_bgms)
    else:
        bgm_pool = list(drop_bgms) + list(local_bgms)

    shuffled_pool: list[Path] = []
    def _next_unique_bgm() -> Optional[Path]:
        global shuffled_pool
        if not bgm_pool:
            return None
        if not shuffled_pool:
            shuffled_pool = list(bgm_pool)
            random.shuffle(shuffled_pool)
        return shuffled_pool.pop(0)

    work_dir = Path(tempfile.mkdtemp(prefix="tt_batch_remix_"))
    results: list[tuple[str, Path, str, str]] = []
    shopee_rows: list[dict[str, str]] = []
    prog = st.progress(0.0)
    status = st.empty()

    for i, url in enumerate(urls, start=1):
        status.info(f"[{i}/{len(urls)}] Đang tải không logo: `{url}`")
        dl_path, meta_title = _download_tiktok_no_wm(url, work_dir, i)
        if not dl_path:
            st.error(f"❌ Link {i} lỗi: {meta_title}")
            prog.progress(i / len(urls))
            continue

        if custom_sub.strip():
            sub_final = custom_sub.strip()
        elif ai_rewrite_sub:
            status.info(f"[{i}/{len(urls)}] Gemini đang tách audio & viết lại sub mới...")
            _raw_sub = _rewrite_sub_with_gemini(dl_path, meta_title, api_k_run)
            sub_final = _sanitize_for_shopee(_raw_sub)
        else:
            sub_final = meta_title

        chosen_bgm = _next_unique_bgm() if use_bgm else None
        out_path = work_dir / f"remixed_{i:02d}.mp4"
        status.info(f"[{i}/{len(urls)}] Đang remix (mờ sub cũ + WM chạy + drop `{chosen_bgm.name if chosen_bgm else 'Gốc'}`)...")
        try:
            final_mp4 = _remix_single_video(
                dl_path,
                out_path,
                mirror=mirror,
                speed=speed,
                crop_pct=crop_pct,
                blur_old_sub=blur_old_sub,
                sub_text=sub_final,
                wm_text=wm_text,
                wm_moving=wm_moving,
                bgm_path=chosen_bgm,
                orig_vol=orig_vol,
                bgm_vol=bgm_vol,
                use_sudo_logo=use_sudo_logo,
                sudo_pos=sudo_pos,
                sudo_scale=sudo_scale,
            )
            _shopee_meta = _extract_clean_shopee_meta(meta_title, "", api_k_run)
            shopee_rows.append({
                "Video": f"tiktok_remix_{i:02d}.mp4",
                "Link gốc": url,
                "Tên sản phẩm": _shopee_meta["product_name"],
                "Tiêu đề đăng Shopee (đã kèm #giadinhsudo)": _shopee_meta["title"],
                "Hashtag chung sạch": _shopee_meta["hashtags"],
                "Sub đã làm sạch": sub_final,
                "Nhạc nền": chosen_bgm.name if chosen_bgm else "Gốc",
            })
            results.append((url, final_mp4, chosen_bgm.name if chosen_bgm else "Gốc", sub_final))
            # Tự động đẩy video đã xuất lên Google Drive
            try:
                _drive_link = _upload_to_gdrive(final_mp4, mime_type="video/mp4")
                if _drive_link:
                    st.caption(f"☁️ Đã đẩy lên Drive: `tiktok_remix_{i:02d}.mp4`")
                else:
                    st.caption("⚠️ Chưa đẩy được lên Drive: thiếu `gdrive_service_account_json` trong Secrets (hoặc thiếu thư viện google-api-python-client).")
            except Exception as _gde:
                st.caption(f"⚠️ Chưa đẩy được lên Drive: {_gde}")
            # Xóa ngay file tải gốc để tiết kiệm dung lượng tạm /tmp
            if dl_path and dl_path.exists() and dl_path != final_mp4:
                try:
                    dl_path.unlink()
                except Exception:
                    pass
            time.sleep(1.0)
        except Exception as e:
            st.error(f"❌ Lỗi remix video {i}: {e}")
        prog.progress(i / len(urls))

    status.success(f"✅ Hoàn tất! Đã xào nấu thành công **{len(results)}/{len(urls)}** video.")

    if shopee_rows:
        import csv as _csv
        st.subheader("🛒 Bảng nội dung SẠCH đăng Shopee (đã lọc bỏ TikTok & cá nhân)")
        st.dataframe(shopee_rows, use_container_width=True, hide_index=True)
        _csv_buf = io.StringIO()
        _writer = _csv.DictWriter(_csv_buf, fieldnames=list(shopee_rows[0].keys()))
        _writer.writeheader()
        _writer.writerows(shopee_rows)
        st.download_button(
            "📄 Tải bảng nội dung Shopee (.csv)",
            data=_csv_buf.getvalue().encode("utf-8-sig"),
            file_name="shopee_clean_metadata.csv",
            mime="text/csv",
            use_container_width=True,
        )

    if results:
        zip_disk = work_dir / "tiktok_batch_remix.zip"
        with zipfile.ZipFile(zip_disk, "w", zipfile.ZIP_STORED) as zf:
            for idx, (_, mp4_p, _, _) in enumerate(results, start=1):
                if mp4_p.exists():
                    zf.write(mp4_p, arcname=f"tiktok_remix_{idx:02d}.mp4")
        _zip_bytes = zip_disk.read_bytes() if zip_disk.exists() else b""
        if len(_zip_bytes) > 100:
            st.download_button(
                f"📦 Tải trọn bộ ZIP ({len(results)} video — {len(_zip_bytes)/1024/1024:.1f} MB)",
                data=_zip_bytes,
                file_name="tiktok_batch_remix.zip",
                mime="application/zip",
                use_container_width=True,
            )
        else:
            st.error("✗ File ZIP tạo ra bị trống — không tìm thấy file video .mp4 hợp lệ trong phiên chạy này.")

        cols = st.columns(2)
        for idx, (src_u, mp4_p, bgm_name, sub_used) in enumerate(results, start=1):
            with cols[(idx - 1) % 2]:
                st.markdown(f"**Video {idx}** — Drop: `{bgm_name}`")
                if sub_used:
                    st.caption(f"Sub mới: *{sub_used}*")
                st.video(str(mp4_p))
                st.download_button(
                    f"⬇️ Tải video {idx}",
                    data=open(mp4_p, "rb"),
                    file_name=f"tiktok_remix_{idx:02d}.mp4",
                    mime="video/mp4",
                    key=f"dl_tt_{idx}",
                )