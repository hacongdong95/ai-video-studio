from __future__ import annotations

import hashlib
import io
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
    from studio_all_in_one.video_remix_aio import apply_sudo_logo_ffmpeg
except Exception:
    apply_sudo_logo_ffmpeg = None


st.set_page_config(
    page_title="TikTok Batch Remix (Không Logo)",
    page_icon="🎵",
    layout="wide",
)

st.title("🎵 TikTok Batch Remix — Tải Không Logo & Xào Nấu Hàng Loạt")
st.caption(
    "Nhập danh sách link TikTok Việt Nam → Tự tải video không logo → "
    "Xào nấu tự động (Sub, Watermark, tốc độ/lật/crop) + Mix nhạc nền hottrend random luôn nhỏ hơn tiếng gốc."
)

# --- Helpers ---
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
    """Tai video TikTok khong logo qua tikwm.com API, fallback sang yt-dlp."""
    out_path = out_dir / f"tiktok_{idx:02d}_{hashlib.md5(url.encode()).hexdigest()[:6]}.mp4"
    # 1. Thu tikwm API (nhanh, khong watermark)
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

    # 2. Fallback yt-dlp
    try:
        cmd = [
            "yt-dlp",
            "-f", "mp4/best",
            "--no-playlist",
            "--no-warnings",
            "-o", str(out_path),
            url,
        ]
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
    sub_text: str,
    wm_text: str,
    bgm_path: Optional[Path],
    orig_vol: float,
    bgm_vol: float,
    use_sudo_logo: bool,
    sudo_pos: str,
    sudo_scale: int,
) -> Path:
    """Xu ly remix video bang ffmpeg + mix nhac nen random nho hon am luong goc."""
    vf_parts: list[str] = []
    if mirror:
        vf_parts.append("hflip")
    if crop_pct > 0:
        keep = max(0.75, 1.0 - crop_pct / 100.0)
        vf_parts.append(f"crop=iw*{keep:.3f}:ih*{keep:.3f}")
    if abs(speed - 1.0) > 0.01:
        vf_parts.append(f"setpts={1.0/speed:.4f}*PTS")
    vf_parts.append("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920")

    if sub_text.strip():
        safe_sub = _escape_ffmpeg_text(sub_text.strip()[:90])
        vf_parts.append(
            f"drawtext=text='{safe_sub}':fontcolor=white:fontsize=46:box=1:boxcolor=black@0.55:boxborderw=14:"
            "x=(w-text_w)/2:y=h*0.78"
        )
    if wm_text.strip():
        safe_wm = _escape_ffmpeg_text(wm_text.strip()[:40])
        vf_parts.append(
            f"drawtext=text='{safe_wm}':fontcolor=white@0.80:fontsize=30:shadowcolor=black@0.6:shadowx=2:shadowy=2:"
            "x=w-text_w-36:y=48"
        )

    vf_chain = ",".join(vf_parts)
    atempo_filter = ""
    if abs(speed - 1.0) > 0.01:
        sp_clamped = max(0.5, min(2.0, speed))
        atempo_filter = f"atempo={sp_clamped:.3f},"

    cmd = [FFMPEG_BIN, "-y", "-i", str(src_mp4)]
    if bgm_path and bgm_path.exists():
        cmd += ["-stream_loop", "-1", "-i", str(bgm_path)]
        # Dam bao nhac nen luon nho hon nhac goc
        safe_bgm_vol = min(bgm_vol, orig_vol * 0.65)
        fc = (
            f"[0:v]{vf_chain}[v];"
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
        cmd += [
            "-vf", vf_chain,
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


# --- UI ---
raw_links = st.text_area(
    "1) Dán danh sách link TikTok Việt Nam (mỗi dòng 1 link):",
    height=150,
    placeholder="https://www.tiktok.com/@user/video/7400000000000000001\nhttps://vt.tiktok.com/ZSxxxxxxx/",
)

c1, c2, c3 = st.columns(3)
with c1:
    st.subheader("🎨 Xào nấu hình ảnh")
    mirror = st.checkbox("Lật ngang video (Mirror)", value=True)
    speed = st.slider("Tốc độ video", 0.90, 1.25, 1.05, 0.01)
    crop_pct = st.slider("Crop nhẹ viền (%)", 0, 12, 4, 1)

with c2:
    st.subheader("💬 Sub & Watermark")
    auto_use_caption = st.checkbox("Lấy caption gốc làm Sub (nếu để trống ô dưới)", value=True)
    custom_sub = st.text_input("Sub / Tiêu đề burn-in (tùy chọn)", value="")
    wm_text = st.text_input("Watermark chữ góc trên phải", value="@giadinhsudo")
    use_sudo_logo = st.checkbox("Đóng Logo Su Đô (tái sử dụng từ Remix Video AI)", value=True)
    sudo_pos = st.selectbox("Vị trí Logo", ["bottom_right", "top_left", "top_right", "bottom_left"], index=0)
    sudo_scale = st.slider("Kích thước Logo (%)", 8, 28, 14, 1)

with c3:
    st.subheader("🎶 Nhạc nền hottrend random")
    local_bgms = list_local_bgm()
    st.caption(f"Tìm thấy **{len(local_bgms)}** bài nhạc nền trong thư viện máy.")
    uploaded_bgms = st.file_uploader(
        "Hoặc tải thêm nhạc hottrend TikTok (.mp3/.wav)",
        type=["mp3", "wav", "m4a"],
        accept_multiple_files=True,
    )
    use_bgm = st.checkbox("Chèn nhạc nền random (luôn nhỏ hơn tiếng gốc)", value=True)
    orig_vol = st.slider("Âm lượng gốc", 0.50, 1.50, 1.00, 0.05)
    bgm_vol = st.slider("Âm lượng nhạc nền (sẽ tự giới hạn ≤ 65% gốc)", 0.03, 0.40, 0.15, 0.01)

run_btn = st.button("🚀 Bắt đầu tải & Xào nấu hàng loạt", type="primary", use_container_width=True)

if run_btn:
    urls = _extract_tiktok_urls(raw_links)
    if not urls:
        st.warning("Bạn chưa nhập link TikTok hợp lệ nào.")
        st.stop()

    work_dir = Path(tempfile.mkdtemp(prefix="tt_batch_remix_"))
    bgm_pool: list[Path] = list(local_bgms)
    if uploaded_bgms:
        for uf in uploaded_bgms:
            up_p = work_dir / f"bgm_{uf.name}"
            up_p.write_bytes(uf.getvalue())
            bgm_pool.append(up_p)

    results: list[tuple[str, Path, str]] = []
    prog = st.progress(0.0)
    status = st.empty()

    for i, url in enumerate(urls, start=1):
        status.info(f"[{i}/{len(urls)}] Đang tải không logo: `{url}`")
        dl_path, meta_title = _download_tiktok_no_wm(url, work_dir, i)
        if not dl_path:
            st.error(f"❌ Link {i} lỗi: {meta_title}")
            prog.progress(i / len(urls))
            continue

        chosen_bgm: Optional[Path] = None
        if use_bgm and bgm_pool:
            chosen_bgm = random.choice(bgm_pool)

        sub_final = custom_sub.strip() if custom_sub.strip() else (meta_title if auto_use_caption else "")
        out_path = work_dir / f"remixed_{i:02d}.mp4"
        status.info(f"[{i}/{len(urls)}] Đang xào nấu & mix nhạc: `{chosen_bgm.name if chosen_bgm else 'Không BGM'}`...")
        try:
            final_mp4 = _remix_single_video(
                dl_path,
                out_path,
                mirror=mirror,
                speed=speed,
                crop_pct=crop_pct,
                sub_text=sub_final,
                wm_text=wm_text,
                bgm_path=chosen_bgm,
                orig_vol=orig_vol,
                bgm_vol=bgm_vol,
                use_sudo_logo=use_sudo_logo,
                sudo_pos=sudo_pos,
                sudo_scale=sudo_scale,
            )
            results.append((url, final_mp4, chosen_bgm.name if chosen_bgm else "Gốc"))
        except Exception as e:
            st.error(f"❌ Lỗi remix video {i}: {e}")
        prog.progress(i / len(urls))

    status.success(f"✅ Hoàn tất! Đã xào nấu thành công **{len(results)}/{len(urls)}** video.")

    if results:
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for idx, (_, mp4_p, _) in enumerate(results, start=1):
                zf.write(mp4_p, arcname=f"tiktok_remix_{idx:02d}.mp4")
        st.download_button(
            "📦 Tải trọn bộ ZIP tất cả video đã xào nấu",
            data=zip_buf.getvalue(),
            file_name="tiktok_batch_remix.zip",
            mime="application/zip",
            use_container_width=True,
        )

        cols = st.columns(2)
        for idx, (src_u, mp4_p, bgm_name) in enumerate(results, start=1):
            with cols[(idx - 1) % 2]:
                st.markdown(f"**Video {idx}** — Nhạc nền: `{bgm_name}`")
                st.video(str(mp4_p))
                st.download_button(
                    f"⬇️ Tải video {idx}",
                    data=mp4_p.read_bytes(),
                    file_name=f"tiktok_remix_{idx:02d}.mp4",
                    mime="video/mp4",
                    key=f"dl_tt_{idx}",
                )