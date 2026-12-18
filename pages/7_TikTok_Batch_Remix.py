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


def _detect_climax_with_gemini(audio_path: Path, api_key: str, clip_len: int = 25) -> tuple[float, float, str]:
    """Nghe bản nhạc bằng Gemini, trả về đoạn cao trào tối đa 30 giây."""
    clip_len = max(10, min(30, int(clip_len)))
    total_dur = _probe_duration_sec(audio_path)
    default_start = max(0.0, min(30.0, total_dur * 0.25)) if total_dur > clip_len else 0.0
    default_end = min(total_dur, default_start + clip_len) if total_dur > 0 else float(clip_len)

    if not api_key:
        return default_start, default_end, "Fallback (chưa có GEMINI_API_KEY)"

    tmp_mp3 = Path(tempfile.mktemp(suffix=".mp3"))
    try:
        subprocess.run(
            [FFMPEG_BIN, "-y", "-i", str(audio_path), "-ac", "1", "-ar", "22050", "-b:a", "48k", "-t", "180", str(tmp_mp3)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=60,
        )
        audio_b64 = base64.b64encode(tmp_mp3.read_bytes()).decode("ascii")
        prompt = (
            f"Hãy nghe bản nhạc remix TikTok này và xác định ĐOẠN CAO TRÀO / DROP / HOOK bắt tai nhất "
            f"(dài tối đa {clip_len} giây, KHÔNG vượt quá 30 giây) để làm nhạc nền cho video ngắn.\n"
            f"Chỉ trả về DUY NHẤT JSON:\n"
            f'{{"start_sec": 32, "end_sec": {32 + clip_len}, "reason": "mô tả ngắn"}}'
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
            "generationConfig": {"temperature": 0.2},
        }
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"
        resp = requests.post(url, json=payload, timeout=60)
        if resp.status_code == 200:
            jd = resp.json() or {}
            txt = (
                jd.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
            )
            m = re.search(r"\{.*?\}", txt, re.S)
            if m:
                parsed = json.loads(m.group(0))
                s = max(0.0, float(parsed.get("start_sec", default_start)))
                e = float(parsed.get("end_sec", s + clip_len))
                e = min(e, s + 30.0)  # Ep cung toi da 30s
                if total_dur > 0:
                    s = min(s, max(0.0, total_dur - 8.0))
                    e = min(total_dur, max(s + 8.0, e))
                return s, e, str(parsed.get("reason") or "Gemini detect drop")
    except Exception as ex:
        return default_start, default_end, f"Fallback ({ex})"
    finally:
        if tmp_mp3.exists():
            try:
                tmp_mp3.unlink()
            except Exception:
                pass

    return default_start, default_end, "Fallback mặc định"


def _cut_audio_segment(src: Path, out_mp3: Path, start_sec: float, end_sec: float) -> Path:
    dur = max(5.0, min(30.0, end_sec - start_sec))
    cmd = [
        FFMPEG_BIN, "-y",
        "-ss", f"{start_sec:.2f}",
        "-t", f"{dur:.2f}",
        "-i", str(src),
        "-af", f"afade=t=in:st=0:d=0.6,afade=t=out:st={max(0.5, dur - 1.2):.2f}:d=1.2",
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
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"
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
                return txt.replace('"', "").replace("\n", " ")[:95]
    except Exception:
        pass
    finally:
        if tmp_mp3.exists():
            try:
                tmp_mp3.unlink()
            except Exception:
                pass
    return fallback_title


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
    clip_len = st.slider("Độ dài tối đa mỗi đoạn cao trào (giây, tối đa 30s)", 12, 30, 25, 1)
    album_files = st.file_uploader(
        "Tải lên 1 loạt bài nhạc remix hottrend (.mp3 / .wav / .m4a)",
        type=["mp3", "wav", "m4a"],
        accept_multiple_files=True,
        key="album_up",
    )
    col_b1, col_b2 = st.columns(2)
    with col_b1:
        if st.button("✨ Gemini cắt đoạn cao trào (≤30s) & lưu vào kho", use_container_width=True):
            if not album_files:
                st.warning("Hãy tải lên ít nhất 1 file nhạc trước.")
            else:
                api_k = gemini_key_ui.strip() or _get_gemini_key()
                tmp_album_dir = Path(tempfile.mkdtemp(prefix="tt_album_"))
                pbar = st.progress(0.0)
                ok_cnt = 0
                for idx, uf in enumerate(album_files, start=1):
                    src_p = tmp_album_dir / uf.name
                    src_p.write_bytes(uf.getvalue())
                    s_sec, e_sec, reason = _detect_climax_with_gemini(src_p, api_k, clip_len=clip_len)
                    safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(uf.name).stem)[:35]
                    out_drop = DROP_BGM_DIR / f"drop_{safe_stem}_{int(s_sec)}s_{int(e_sec)}s.mp3"
                    try:
                        _cut_audio_segment(src_p, out_drop, s_sec, e_sec)
                        st.success(f"✅ `{uf.name}` → Cắt `{s_sec:.1f}s – {e_sec:.1f}s` ({reason}) → `{out_drop.name}`")
                        ok_cnt += 1
                    except Exception as ex:
                        st.error(f"❌ Lỗi cắt `{uf.name}`: {ex}")
                    pbar.progress(idx / len(album_files))
                st.info(f"Đã lưu **{ok_cnt}** đoạn nhạc cao trào vào `assets/bgm_drops/`.")

    existing_drops = _list_drop_bgms()
    with col_b2:
        if existing_drops:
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
            sub_final = _rewrite_sub_with_gemini(dl_path, meta_title, api_k_run)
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
            results.append((url, final_mp4, chosen_bgm.name if chosen_bgm else "Gốc", sub_final))
        except Exception as e:
            st.error(f"❌ Lỗi remix video {i}: {e}")
        prog.progress(i / len(urls))

    status.success(f"✅ Hoàn tất! Đã xào nấu thành công **{len(results)}/{len(urls)}** video.")

    if results:
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for idx, (_, mp4_p, _, _) in enumerate(results, start=1):
                zf.write(mp4_p, arcname=f"tiktok_remix_{idx:02d}.mp4")
        st.download_button(
            "📦 Tải trọn bộ ZIP tất cả video đã xào nấu",
            data=zip_buf.getvalue(),
            file_name="tiktok_batch_remix.zip",
            mime="application/zip",
            use_container_width=True,
        )

        cols = st.columns(2)
        for idx, (src_u, mp4_p, bgm_name, sub_used) in enumerate(results, start=1):
            with cols[(idx - 1) % 2]:
                st.markdown(f"**Video {idx}** — Drop: `{bgm_name}`")
                if sub_used:
                    st.caption(f"Sub mới: *{sub_used}*")
                st.video(str(mp4_p))
                st.download_button(
                    f"⬇️ Tải video {idx}",
                    data=mp4_p.read_bytes(),
                    file_name=f"tiktok_remix_{idx:02d}.mp4",
                    mime="video/mp4",
                    key=f"dl_tt_{idx}",
                )