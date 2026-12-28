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
            text=True, encoding="utf-8", errors="replace",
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


# === T6_UNIFIED_BGM_SYNC_START ===
from studio_all_in_one.unified_bgm_manager import list_all_unified_bgms as _t6_list_all_unified_bgms
_t6_orig__list_drop_bgms = _list_drop_bgms
def _list_drop_bgms(*args, **kwargs):
    _uni = _t6_list_all_unified_bgms()
    try:
        _samp = _t6_orig__list_drop_bgms(*args, **kwargs)
        if isinstance(_samp, dict):
            _d = {p.name: p for p in _uni}
            return _d
        if isinstance(_samp, (list, tuple)) and _samp and isinstance(_samp[0], str):
            return [str(p) for p in _uni]
    except Exception:
        pass
    return _uni
# === T6_UNIFIED_BGM_SYNC_END ===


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

# === TAB6_YT_BGM_CLIMAX_START ===
def _t6_get_ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _t6_get_ytdlp_cmd() -> list[str]:
    import shutil, sys
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    return [sys.executable, "-m", "yt_dlp"]


def _t6_sanitize_name(name: str) -> str:
    import re, unicodedata
    s = unicodedata.normalize("NFD", str(name or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("đ", "d").replace("Đ", "D")
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", s).strip("_")
    return s[:48] or "bgm_drop"


def _t6_download_yt_mp3(url: str, dl_dir: Path) -> tuple[Path | None, str]:
    """Tai audio MP3 chat luong cao tu YouTube bang dung lenh yt-dlp cua nguoi dung."""
    import subprocess, time
    dl_dir.mkdir(parents=True, exist_ok=True)
    before = {f.resolve() for f in dl_dir.glob("*.mp3")}
    t0 = time.time() - 2.0

    cmd = _t6_get_ytdlp_cmd() + [
        "--remote-components", "ejs:github",
        "-x",
        "--audio-format", "mp3",
        "--audio-quality", "0",
        "-P", str(dl_dir),
        url.strip(),
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        timeout=240,
    )
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "Lỗi yt-dlp").strip()
        return None, err[-450:]

    # Uu tien file mp3 moi xuat hien trong Downloads
    after_mp3 = list(dl_dir.glob("*.mp3"))
    new_files = [f for f in after_mp3 if f.resolve() not in before]
    if new_files:
        new_files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        return new_files[0], ""

    recent = [f for f in after_mp3 if f.stat().st_mtime >= t0]
    if recent:
        recent.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        return recent[0], ""

    return None, "Không tìm thấy file .mp3 mới tải trong thư mục Downloads."


def _t6_gemini_refine_chorus_offset(
    audio_path: Path,
    win_start: float,
    win_dur: float,
    clip_sec: int,
    api_key: str,
    ffmpeg_bin: str,
) -> tuple[float | None, str, bool]:
    """Gui doan mau audio nhe (48kbps) cho Gemini AI nghe va can dung giay vao diep khuc / drop."""
    import base64
    import json
    import re as _re_g
    import subprocess
    import tempfile
    import requests

    max_off = max(0.5, float(win_dur) - float(clip_sec))
    if not api_key or max_off < 1.0:
        return None, "", False

    with tempfile.TemporaryDirectory() as _td:
        snip = Path(_td) / "snip.mp3"
        pr = subprocess.run(
            [
                ffmpeg_bin, "-y", "-v", "error", "-threads", "1",
                "-ss", f"{max(0.0, win_start):.2f}",
                "-t", f"{win_dur:.2f}",
                "-i", str(audio_path),
                "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k",
                str(snip),
            ],
            capture_output=True, text=True, timeout=25,
        )
        if pr.returncode != 0 or not snip.exists() or snip.stat().st_size < 4000:
            return None, "", False
        b64_audio = base64.b64encode(snip.read_bytes()).decode("ascii")

    prompt = (
        f"Bạn là biên tập viên âm nhạc chuyên cắt nhạc nền TikTok/Reels.\n"
        f"Đoạn audio đính kèm dài {win_dur:.1f} giây (trích từ giây {win_start:.1f} của file gốc).\n"
        f"NHIỆM VỤ: Nghe kỹ lời hát, giai điệu và nhịp trống để tìm CHÍNH XÁC mốc giây `offset_sec` "
        f"(tính từ đầu đoạn audio đính kèm, nằm trong khoảng 0.0 đến {max_off:.1f}) là điểm BẮT ĐẦU "
        f"của ĐOẠN ĐIỆP KHÚC CHÍNH (Chorus) hoặc NHỊP DROP CAO TRÀO hay nhất để cắt clip dài {int(clip_sec)} giây.\n\n"
        f"QUY TẮC CẮT BẮT BUỘC:\n"
        f"1. Bắt đầu ĐÚNG chữ đầu tiên của câu hát điệp khúc hoặc ĐÚNG nhịp trống đầu tiên khi drop bung ra (lùi nhẹ 0.15s để không cụt âm đầu).\n"
        f"2. TUYỆT ĐỐI KHÔNG cắt giữa câu hát, KHÔNG chọn nhạc dạo chậm (intro/verse), KHÔNG chọn đoạn build-up chưa bung nhịp, KHÔNG chọn tiếng MC/DJ đọc tag.\n"
        f"3. Trong suốt {int(clip_sec)} giây tính từ `offset_sec`, giai điệu phải giữ trọn điệp khúc sôi động, không tụt hẳn hoặc chuyển sang bài khác giữa chừng.\n\n"
        f"Trả về duy nhất 1 JSON hợp lệ:\n"
        f'{{"offset_sec": 12.5, "lyric_hook": "3-6 từ đầu câu điệp khúc hoặc Beat Drop", "reason": "Vào đúng câu điệp khúc chính"}}'
    )

    payload = {
        "contents": [
            {
                "parts": [
                    {"inline_data": {"mime_type": "audio/mp3", "data": b64_audio}},
                    {"text": prompt},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "maxOutputTokens": 512,
            "responseMimeType": "application/json",
        },
    }

    for model in ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-flash-latest"):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            resp = requests.post(url, json=payload, timeout=25)
            if resp.status_code == 429:
                return None, "Gemini 429 (chuyển sang DSP)", True
            if resp.status_code != 200:
                continue
            jd = resp.json()
            cands = jd.get("candidates") or []
            if not cands:
                continue
            parts = (cands[0].get("content") or {}).get("parts") or []
            txt = "".join(str(pt.get("text") or "") for pt in parts).strip()
            m_js = _re_g.search(r"\{[\s\S]*\}", txt)
            if not m_js:
                continue
            obj = json.loads(m_js.group(0))
            off = float(obj.get("offset_sec", -1))
            hook = str(obj.get("lyric_hook") or "").strip()[:45]
            reason = str(obj.get("reason") or "Điệp khúc chính").strip()[:70]
            lbl = f'"{hook}" — {reason}' if hook else reason
            if 0.0 <= off <= max_off:
                return round(off, 2), f"🤖 Gemini ({model}): {lbl}", False
        except Exception:
            continue
    return None, "", False


def _t6_find_multi_climax_starts(
    audio_path: Path,
    clip_sec: int = 30,
    chunk_min: float = 2.5,
    max_clips: int = 20,
    use_gemini: bool = True,
) -> tuple[list[float], float]:
    """Tach nhieu doan diep khuc / cao trao tu bai le hoac mashup/nonstop:
    - Lop 1: Streaming DSP da dai tan chuan hoa cuc bo theo tung bai/vung (RAM < 20MB, -threads 1).
    - Lop 2: Gemini AI Audio Chorus Prompt nghe doan mau va can dung giay vao cau diep khuc.
    """
    import os
    import shutil
    import subprocess
    import numpy as np

    audio_path = Path(audio_path)
    clip_sec = max(10, min(60, int(clip_sec)))
    max_clips = max(1, min(60, int(max_clips)))
    chunk_sec = max(float(clip_sec) + 20.0, float(chunk_min) * 60.0)

    ff_bin = globals().get("FFMPEG_BIN") or shutil.which("ffmpeg")
    if not ff_bin:
        try:
            import imageio_ffmpeg
            ff_bin = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ff_bin = "ffmpeg"

    sr = 16000
    hop = 4000   # 0.25s / khung
    win = 8000   # FFT 0.50s
    hann = np.hanning(win).astype(np.float32)
    freqs = np.fft.rfftfreq(win, d=1.0 / sr)
    m_bass = (freqs >= 45.0) & (freqs <= 160.0)
    m_vocal = (freqs >= 300.0) & (freqs <= 2800.0)
    m_bright = (freqs >= 2800.0) & (freqs <= 6500.0)

    v_list: list[np.ndarray] = []
    b_list: list[np.ndarray] = []
    h_list: list[np.ndarray] = []
    r_list: list[np.ndarray] = []
    total_samples = 0

    proc = subprocess.Popen(
        [
            ff_bin, "-v", "error", "-threads", "1",
            "-i", str(audio_path),
            "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    tail = np.empty(0, dtype=np.float32)
    block_bytes = sr * 60 * 2
    try:
        assert proc.stdout is not None
        while True:
            raw = proc.stdout.read(block_bytes)
            if not raw:
                break
            n_even = len(raw) - (len(raw) % 2)
            if n_even <= 0:
                continue
            chunk_arr = np.frombuffer(raw[:n_even], dtype=np.int16).astype(np.float32) / 32768.0
            total_samples += len(chunk_arr)
            buf = np.concatenate([tail, chunk_arr]) if tail.size else chunk_arr
            if buf.size < win:
                tail = buf
                continue
            n_f = (buf.size - win) // hop + 1
            idx = np.arange(win)[None, :] + (np.arange(n_f) * hop)[:, None]
            frames = buf[idx]
            rms_b = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
            spec = np.abs(np.fft.rfft(frames * hann[None, :], axis=1))
            v_list.append(np.mean(spec[:, m_vocal], axis=1))
            b_list.append(np.mean(spec[:, m_bass], axis=1))
            h_list.append(np.mean(spec[:, m_bright], axis=1))
            r_list.append(rms_b)
            tail = buf[n_f * hop :]
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass
        proc.wait(timeout=15)

    tot_dur = float(total_samples) / float(sr)
    if tot_dur <= 0.5 or not r_list:
        return [0.0], max(float(clip_sec), tot_dur)
    if tot_dur <= clip_sec + 4.0:
        return [0.0], round(tot_dur, 2)

    vocal_e = np.concatenate(v_list)
    bass_e = np.concatenate(b_list)
    bright_e = np.concatenate(h_list)
    rms_e = np.concatenate(r_list)
    n_frames = len(rms_e)
    fps = 4.0
    w_clip = max(4, int(round(clip_sec * fps)))
    if n_frames <= w_clip + 2:
        return [0.0], round(tot_dur, 2)

    def _pnorm(arr: np.ndarray) -> np.ndarray:
        lo = float(np.percentile(arr, 10))
        hi = float(np.percentile(arr, 95))
        if hi - lo < 1e-9:
            return np.zeros_like(arr, dtype=np.float32)
        return np.clip((arr - lo) / (hi - lo), 0.0, 1.25).astype(np.float32)

    def _ma(arr: np.ndarray, w: int) -> np.ndarray:
        w = max(1, min(w, len(arr)))
        cs = np.concatenate([[0.0], np.cumsum(arr, dtype=np.float64)])
        out = np.zeros(len(arr), dtype=np.float32)
        out[: len(arr) - w + 1] = ((cs[w:] - cs[:-w]) / float(w)).astype(np.float32)
        return out

    if tot_dur <= max(180.0, chunk_sec * 1.15):
        n_zones = 1
    else:
        n_zones = max(2, min(max_clips, int(round(tot_dur / chunk_sec))))

    zone_len = tot_dur / float(n_zones)
    min_gap_sec = max(float(clip_sec) + 8.0, min(55.0, zone_len * 0.45))
    max_valid_start = max(0.0, tot_dur - float(clip_sec) - 0.5)
    global_lead_skip = 8.0 if tot_dur > 75.0 else 0.0
    global_rms_ref = float(np.percentile(rms_e, 70)) + 1e-9

    candidates: list[float] = []
    for z in range(n_zones):
        z_s = z * zone_len
        z_e = min(tot_dur, (z + 1) * zone_len)
        pad = 15.0 if n_zones > 1 else 0.0
        a_s = max(0.0, z_s - pad)
        a_e = min(tot_dur, z_e + pad)
        fi_s = max(0, int(a_s * fps))
        fi_e = min(n_frames, int(a_e * fps))
        if fi_e - fi_s <= w_clip + 4:
            continue

        if float(np.percentile(rms_e[fi_s:fi_e], 90)) < global_rms_ref * 0.12:
            continue

        sub_v = _pnorm(vocal_e[fi_s:fi_e])
        sub_b = _pnorm(bass_e[fi_s:fi_e])
        sub_h = _pnorm(bright_e[fi_s:fi_e])
        sub_r = _pnorm(rms_e[fi_s:fi_e])

        e_loc = 0.42 * sub_v + 0.30 * sub_b + 0.18 * sub_r + 0.10 * sub_h
        half_w = max(2, w_clip // 2)
        h1 = _ma(e_loc, half_w)
        h2_raw = _ma(e_loc, w_clip - half_w)
        h2 = np.zeros_like(h1)
        if len(e_loc) > half_w:
            h2[:-half_w] = h2_raw[half_w:]
        sustain = 0.5 * (h1 + h2) - 0.35 * np.abs(h1 - h2)
        clip_mean = _ma(e_loc, w_clip)

        w_next = min(24, w_clip)
        w_prev = 16
        nxt_avg = _ma(e_loc, w_next)
        prv_raw = _ma(e_loc, w_prev)
        prv_avg = np.zeros_like(nxt_avg)
        if len(e_loc) > w_prev:
            prv_avg[w_prev:] = prv_raw[:-w_prev]
        drop_jump = np.maximum(0.0, nxt_avg - prv_avg)
        vocal_entry = _ma(sub_v, min(24, w_clip))

        score = 0.42 * sustain + 0.28 * drop_jump + 0.20 * vocal_entry + 0.10 * clip_mean

        lo_t = max(z_s, global_lead_skip if z == 0 else z_s)
        hi_t = min(max_valid_start, z_e - (float(clip_sec) * 0.35 if z < n_zones - 1 else 0.0))
        if hi_t <= lo_t:
            hi_t = min(max_valid_start, z_e)
        loc_lo = max(0, int((lo_t - a_s) * fps))
        loc_hi = min(len(score) - w_clip, int((hi_t - a_s) * fps) + 1)
        if loc_hi <= loc_lo:
            continue

        sub_sc = score[loc_lo:loc_hi].copy()
        for prev_t in candidates:
            for k_i in range(len(sub_sc)):
                cand_t = a_s + (loc_lo + k_i) / fps
                if abs(cand_t - prev_t) < min_gap_sec:
                    sub_sc[k_i] = -9.0

        best_k = int(np.argmax(sub_sc))
        if float(sub_sc[best_k]) <= -1.0:
            continue
        best_loc = loc_lo + best_k

        on_lo = max(loc_lo, best_loc - 8)
        on_hi = min(loc_hi, best_loc + 9)
        onset_jump = drop_jump[on_lo:on_hi] + 0.45 * vocal_entry[on_lo:on_hi]
        best_on = on_lo + int(np.argmax(onset_jump)) if on_hi > on_lo else best_loc
        st_sec = max(0.0, min(max_valid_start, a_s + best_on / fps - 0.15))
        candidates.append(round(st_sec, 2))

    if not candidates:
        candidates = [round(min(max_valid_start, 20.0 if tot_dur > 60 else 0.0), 2)]

    candidates.sort()

    api_key = ""
    if use_gemini:
        _get_k = globals().get("_get_gemini_key")
        if callable(_get_k):
            try:
                api_key = str(_get_k() or "").strip()
            except Exception:
                api_key = ""
        if not api_key:
            try:
                from studio_all_in_one.admin_config import get_secret
                api_key = str(get_secret("GEMINI_API_KEY") or "").strip()
            except Exception:
                api_key = ""
        if not api_key:
            api_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()

    refined: list[float] = []
    notes: dict[int, str] = {}
    gemini_active = bool(api_key)
    max_gemini_calls = 15

    for idx_c, cand_t in enumerate(candidates):
        final_t = cand_t
        note = "🎛️ DSP Điệp khúc + Drop"
        if gemini_active and idx_c < max_gemini_calls:
            w_s = max(0.0, cand_t - 18.0)
            w_e = min(tot_dur, cand_t + float(clip_sec) + 18.0)
            w_d = w_e - w_s
            if w_d >= float(clip_sec) + 4.0:
                off_g, rsn_g, hit_429 = _t6_gemini_refine_chorus_offset(
                    audio_path, w_s, w_d, clip_sec, api_key, ff_bin
                )
                if hit_429:
                    gemini_active = False
                elif off_g is not None:
                    cand_g = round(max(0.0, min(max_valid_start, w_s + off_g)), 2)
                    if not refined or abs(cand_g - refined[-1]) >= float(clip_sec) * 0.7:
                        final_t = cand_g
                        note = rsn_g
        refined.append(final_t)
        notes[idx_c + 1] = note

    try:
        import streamlit as _st_n
        _st_n.session_state["_t6_last_chorus_notes"] = notes
    except Exception:
        pass

    return refined[:max_clips], round(tot_dur, 2)


def _t6_find_climax_start(audio_path: Path, clip_sec: int = 30) -> tuple[float, float]:
    starts, tot_sec = _t6_find_multi_climax_starts(audio_path, clip_sec=clip_sec, chunk_min=5.0, max_clips=1)
    return (starts[0] if starts else 0.0), tot_sec


def _t6_cut_climax_mp3(src_mp3: Path, start_sec: float, clip_sec: int, out_mp3: Path) -> tuple[bool, str]:
    import subprocess
    ff = _t6_get_ffmpeg()
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    fade_out_st = max(0.5, float(clip_sec) - 1.2)
    af = f"afade=t=in:st=0:d=0.4,afade=t=out:st={fade_out_st:.2f}:d=1.2,dynaudnorm=f=150:g=15"
    cmd = [
        ff, "-y",
        "-ss", f"{max(0.0, float(start_sec)):.2f}",
        "-t", f"{int(clip_sec)}",
        "-i", str(src_mp3),
        "-vn", "-af", af,
        "-ar", "44100", "-ac", "2", "-b:a", "192k",
        str(out_mp3),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=60)
    if res.returncode == 0 and out_mp3.exists() and out_mp3.stat().st_size > 10000:
        return True, ""
    return False, (res.stderr or "Lỗi ffmpeg cắt nhạc")[-300:]


def _render_tab6_yt_bgm_climax() -> None:
    import os
    from pathlib import Path
    import streamlit as st

    st.markdown("---")
    st.subheader("🎵 Thêm Nhạc Nền Từ YouTube → Tự Bắt Đoạn Cao Trào (Kho `assets/bgm_drops/`)")
    st.caption(
        "Dán link YouTube (mỗi dòng 1 link) → Tool tải MP3 chất lượng cao vào `%USERPROFILE%\\Downloads` "
        "bằng `yt-dlp --remote-components ejs:github` → Tự dò đoạn cao trào (điệp khúc) và lưu vào kho nhạc dùng chung cho Tab 7 & Tab 8."
    )

    c1, c2, c3 = st.columns([2.2, 1.0, 1.0])
    with c1:
        urls_raw = st.text_area(
            "Link YouTube (mỗi dòng 1 bài)",
            placeholder="https://youtu.be/PF_8aXmi3N4?si=1nx22YJdDseNIFdH",
            height=110,
            key="t6_yt_bgm_urls",
        )
    with c2:
        clip_sec = st.slider("Độ dài đoạn cao trào (giây)", 12, 30, 25, 1, key="t6_yt_bgm_sec")
        prefix = st.text_input("Tiền tố tên file", value="tet_", key="t6_yt_bgm_prefix")
    with c3:
        dl_dir_str = str(Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Downloads")
        st.caption(f"Thư mục tải gốc:\n`{dl_dir_str}`")
        save_dir = Path("assets/bgm_drops")
        save_dir.mkdir(parents=True, exist_ok=True)
        st.caption(f"Kho lưu đoạn cao trào:\n`{save_dir}`")

    if st.button("⬇️ Tải & Tự Bắt Đoạn Cao Trào", type="primary", use_container_width=True, key="t6_yt_bgm_run"):
        urls = [u.strip() for u in urls_raw.splitlines() if u.strip().startswith(("http://", "https://"))]
        if not urls:
            st.warning("Hãy dán ít nhất 1 link YouTube hợp lệ.")
        else:
            dl_dir = Path(dl_dir_str)
            with st.status(f"Đang xử lý {len(urls)} link YouTube...", expanded=True) as box:
                ok_n = 0
                for idx, u in enumerate(urls, 1):
                    st.write(f"[{idx}/{len(urls)}] Đang tải MP3: `{u}`")
                    mp3_path, err = _t6_download_yt_mp3(u, dl_dir)
                    if not mp3_path:
                        st.error(f"❌ Lỗi tải `{u}`: {err}")
                        continue

                    _c_min_yt = float(locals().get("chunk_min", globals().get("chunk_min", 2.0)))
                    _m_clips_yt = int(locals().get("max_clips", globals().get("max_clips", 20)))
                    st.write(f"🔎 Đang dò toàn bộ đoạn điệp khúc / cao trào ({clip_sec}s) trong `{mp3_path.name}`...")
                    starts_yt, tot_sec = _t6_find_multi_climax_starts(
                        mp3_path,
                        clip_sec=clip_sec,
                        chunk_min=_c_min_yt,
                        max_clips=_m_clips_yt,
                    )
                    chorus_notes = st.session_state.get("_t6_last_chorus_notes") or {}
                    base_name = _t6_sanitize_name(mp3_path.stem)
                    pfx_yt = _t6_sanitize_name(prefix) if prefix.strip() else ""
                    t_mm, t_ss = divmod(int(tot_sec), 60)
                    st.info(f"📊 `{mp3_path.name}` (tổng `{t_mm:02d}:{t_ss:02d}`) → Tách được **{len(starts_yt)} đoạn điệp khúc / cao trào**.")
                    for p_idx, st_sec in enumerate(starts_yt, 1):
                        mm, ss = divmod(int(st_sec), 60)
                        core_yt = f"{pfx_yt}_{base_name}" if pfx_yt else base_name
                        if len(starts_yt) == 1:
                            out_name = f"{core_yt}_drop_{int(clip_sec)}s.mp3"
                        else:
                            out_name = f"{core_yt}_p{p_idx:02d}_{mm:02d}m{ss:02d}s_{int(clip_sec)}s.mp3"
                        out_mp3 = save_dir / out_name
                        ok_cut, err_cut = _t6_cut_climax_mp3(mp3_path, st_sec, clip_sec, out_mp3)
                        if ok_cut:
                            ok_n += 1
                            _note_i = chorus_notes.get(p_idx, "")
                            _note_sfx = f" | {_note_i}" if _note_i else ""
                            st.success(f"✅ [#{p_idx}] Đã lưu `{out_mp3.name}` (tại `{mm:02d}:{ss:02d}`{_note_sfx})")
                            if p_idx <= 5:
                                st.audio(str(out_mp3))
                            st.session_state["t6_last_yt_src"] = str(mp3_path)
                            st.session_state["t6_last_yt_out"] = str(out_mp3)
                            st.session_state["t6_last_yt_tot"] = int(max(clip_sec + 1, tot_sec))
                            st.session_state["t6_last_yt_st"] = int(st_sec)
                        else:
                            st.error(f"❌ Lỗi cắt đoạn #{p_idx} của `{mp3_path.name}`: {err_cut}")

                if ok_n > 0:
                    box.update(label=f"✅ Hoàn tất! Đã tách và lưu {ok_n} đoạn điệp khúc/cao trào từ {len(urls)} link YouTube vào kho nhạc nền.", state="complete")
                else:
                    box.update(label="❌ Chưa lưu được bài nào.", state="error")

    # Tuy chon chinh lai giay bat dau neu muon dich doan cao trao cho bai vua tai
    last_src = st.session_state.get("t6_last_yt_src", "")
    last_out = st.session_state.get("t6_last_yt_out", "")
    if last_src and Path(last_src).exists() and last_out:
        with st.expander("🎛️ Tinh chỉnh lại mốc giây cao trào cho bài vừa tải", expanded=False):
            tot_v = int(st.session_state.get("t6_last_yt_tot", 180))
            def_st = min(int(st.session_state.get("t6_last_yt_st", 0)), max(0, tot_v - clip_sec))
            new_st = st.slider("Giây bắt đầu", 0, max(1, tot_v - clip_sec), def_st, 1, key="t6_yt_manual_st")
            if st.button("✂️ Cắt lại & ghi đè đoạn cao trào", key="t6_yt_recut"):
                ok_r, err_r = _t6_cut_climax_mp3(Path(last_src), float(new_st), clip_sec, Path(last_out))
                if ok_r:
                    st.success(f"Đã cắt lại tại giây {new_st}s -> `{Path(last_out).name}`")
                    st.audio(last_out)
                else:
                    st.error(err_r)

    # === T6_PICK_FROM_DOWNLOADS_START ===
    st.markdown("#### 📂 Hoặc chọn file nhạc đã tải sẵn trong `Downloads` để cắt ngay (không cần tải lại)")
    dl_dir_local = Path(dl_dir_str)
    dl_exts = (".mp3", ".m4a", ".webm", ".opus", ".wav")
    dl_files = sorted(
        [f for f in dl_dir_local.iterdir() if f.is_file() and f.suffix.lower() in dl_exts],
        key=lambda x: x.stat().st_mtime,
        reverse=True,
    ) if dl_dir_local.exists() else []
    if dl_files:
        lc1, lc2 = st.columns([2.6, 1.2])
        with lc1:
            picked_local = st.selectbox(
                "Chọn file có sẵn trong Downloads (mới nhất lên đầu)",
                options=[str(f) for f in dl_files[:50]],
                format_func=lambda s: f"{Path(s).name} ({Path(s).stat().st_size / 1048576:.1f} MB)",
                key="t6_dl_local_pick",
            )
        with lc2:
            st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
            do_cut_local = st.button(
                "✂️ Cắt cao trào từ file này",
                type="secondary",
                use_container_width=True,
                key="t6_dl_local_run",
            )
        if do_cut_local and picked_local:
            src_local = Path(picked_local)
            with st.status(f"Đang rà soát & cắt cao trào từ `{src_local.name}`...", expanded=True) as box_l:
                starts_l, tot_l = _t6_find_multi_climax_starts(
                    src_local,
                    clip_sec=clip_sec,
                    chunk_min=float(chunk_min),
                    max_clips=int(max_clips),
                )
                base_l = _t6_sanitize_name(src_local.stem)
                pfx_l = _t6_sanitize_name(prefix) if prefix.strip() else ""
                t_mm, t_ss = divmod(int(tot_l), 60)
                st.info(f"📊 Tổng thời lượng: `{t_mm:02d}:{t_ss:02d}` → Tìm được **{len(starts_l)} đoạn cao trào**.")
                ok_l = 0
                for p_idx, st_sec in enumerate(starts_l, 1):
                    mm, ss = divmod(int(st_sec), 60)
                    core_l = f"{pfx_l}_{base_l}" if pfx_l else base_l
                    out_l = save_dir / f"{core_l}_p{p_idx:02d}_{mm:02d}m{ss:02d}s_{int(clip_sec)}s.mp3"
                    ok_c, err_c = _t6_cut_climax_mp3(src_local, st_sec, clip_sec, out_l)
                    if ok_c:
                        ok_l += 1
                        st.write(f"  ✅ `{out_l.name}` (bắt tại `{mm:02d}:{ss:02d}`)")
                    else:
                        st.error(f"  ❌ Lỗi cắt đoạn {p_idx}: {err_c}")
                if ok_l > 0:
                    box_l.update(label=f"✅ Xong! Đã lưu {ok_l}/{len(starts_l)} đoạn vào assets/bgm_drops/.", state="complete")
                else:
                    box_l.update(label="❌ Không cắt được đoạn nào.", state="error")
    else:
        st.caption("Chưa thấy file nhạc (.mp3/.m4a/.webm/.wav) nào trong thư mục Downloads.")
    # === T6_PICK_FROM_DOWNLOADS_END ===

    # Danh sach kho nhac nen hien co
    existing = sorted(
        [f for f in save_dir.iterdir() if f.is_file() and f.suffix.lower() in (".mp3", ".wav", ".m4a")],
        key=lambda x: x.stat().st_mtime,
        reverse=True,
    ) if save_dir.exists() else []
    with st.expander(f"📂 Kho nhạc nền đã lưu ({len(existing)} bài)", expanded=False):
        if not existing:
            st.caption("Chưa có bài nhạc nền nào trong `assets/bgm_drops/`.")
        for f in existing[:30]:
            fc1, fc2, fc3 = st.columns([2.2, 2.2, 0.7])
            with fc1:
                st.text(f.name)
            with fc2:
                st.audio(str(f))
            with fc3:
                if st.button("🗑️", key=f"t6_del_{f.name}"):
                    try:
                        f.unlink()
                        st.rerun()
                    except Exception:
                        pass


try:
    _render_tab6_yt_bgm_climax()
except Exception as _t6_bgm_err:
    import streamlit as _st_err
    _st_err.warning(f"Lỗi hiển thị mục tải nhạc YouTube: {_t6_bgm_err}")

# === T6_GLOBAL_BGM_MANAGER_UI_START ===
from studio_all_in_one.unified_bgm_manager import render_global_bgm_manager_ui as _t6_render_bgm_mgr
_t6_render_bgm_mgr(key_prefix="t6_bgm_mgr", expanded=True)
# === T6_GLOBAL_BGM_MANAGER_UI_END ===
# === TAB6_YT_BGM_CLIMAX_END ===
