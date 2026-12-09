import hashlib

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

import io
import re
import subprocess
import sys
import time
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import streamlit as st
from moviepy import AudioFileClip, VideoClip, concatenate_videoclips, vfx
from PIL import Image, ImageFilter

try:  # nút dán ảnh từ clipboard (pip install streamlit-paste-button)
    from streamlit_paste_button import paste_image_button
except ImportError:  # app vẫn chạy bình thường, chỉ không có nút dán
    paste_image_button = None

# ---------- Đường dẫn (tương đối theo vị trí app.py) ----------
ROOT = Path(__file__).resolve().parent
UPLOAD_DIR = ROOT / "uploads"
DATA_DIR = ROOT / "data"
TMP_DIR = ROOT / "temp"
OUTPUT_DIR = ROOT / "output"

for d in (UPLOAD_DIR, DATA_DIR, TMP_DIR, OUTPUT_DIR):
    d.mkdir(parents=True, exist_ok=True)

SCRIPT_FILE = DATA_DIR / "script.txt"
VOICE_FILE = DATA_DIR / "voice.wav"
VIDEO_FILE = OUTPUT_DIR / "output.mp4"

VOICES = {
    "Hoài My (nữ)": "vi-VN-HoaiMyNeural",
    "Nam Minh (nam)": "vi-VN-NamMinhNeural",
}
# Khung hình video: (rộng, cao). Mặc định 9:16 dọc để đăng điện thoại.
FORMATS = {
    "9:16 dọc – TikTok/Reels/Shorts (720×1280)": (720, 1280),
    "9:16 dọc nét hơn (1080×1920, dựng lâu hơn)": (1080, 1920),
    "16:9 ngang – YouTube (1280×720)": (1280, 720),
}
IMAGE_EXTS = (".jpg", ".jpeg", ".png")
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


# =====================================================================
# KỊCH BẢN
# =====================================================================
def generate_script(topic: str) -> str:
    """Kịch bản mẫu (dùng khi người dùng không tự nhập lời thoại)."""
    return (
        f"Bạn có biết {topic} có thể ảnh hưởng nghiêm trọng đến hệ thống không? "
        f"Trong video này, chúng ta sẽ cùng tìm hiểu khái niệm {topic}. "
        "Sau đó là các dấu hiệu nhận biết và những rủi ro thường gặp. "
        "Cuối cùng, mình sẽ chia sẻ cách phòng tránh và một vài khuyến nghị triển khai. "
        "Hãy theo dõi hệ thống thường xuyên và áp dụng các biện pháp bảo vệ phù hợp."
    )


# =====================================================================
# GIỌNG ĐỌC
# =====================================================================
def clean_text(text: str) -> str:
    """Bỏ ký tự điều khiển, emoji; gộp khoảng trắng."""
    text = re.sub(r"[\x00-\x1f\x7f]", " ", text)
    text = re.sub(r"[^\w\s,.;:!?()\-%/'\"…]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def split_sentences(text: str):
    parts = re.split(r"(?<=[.!?])\s+", text)
    return [p.strip() for p in parts if p.strip()]


def synth_chunk(sentence: str, voice: str, rate: str, out_file: Path):
    """Tạo audio cho 1 câu bằng lệnh `python -m edge_tts`, tự thử lại khi dịch vụ ngắt kết nối."""
    cmd = [
        sys.executable, "-m", "edge_tts",
        "--voice", voice,
        f"--rate={rate}",
        "--text=" + sentence,
        "--write-media", str(out_file),
    ]
    last_err = ""
    for attempt in range(4):
        out_file.unlink(missing_ok=True)
        try:
            res = subprocess.run(
                cmd, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=120,
            )
            if res.returncode == 0 and out_file.exists() and out_file.stat().st_size > 0:
                return
            last_err = (res.stderr or res.stdout or "").strip()[-300:]
        except subprocess.TimeoutExpired:
            last_err = "quá thời gian chờ"
        time.sleep(3 * (attempt + 1))  # chờ lâu dần: 3s, 6s, 9s
    raise RuntimeError(f"Lỗi tạo giọng ở câu: «{sentence}» -> {last_err}")


def join_with_pauses(files, out_path: Path, pause: float):
    """Ghép các file audio, thêm quãng nghỉ sau mỗi câu, xuất WAV thật."""
    cmd = [FFMPEG, "-y", "-v", "error"]
    for f in files:
        cmd += ["-i", str(f)]
    parts = [f"[{i}:a]aresample=24000,aformat=channel_layouts=mono,apad=pad_dur={pause}[a{i}]"
             for i in range(len(files))]
    labels = "".join(f"[a{i}]" for i in range(len(files)))
    flt = ";".join(parts) + f";{labels}concat=n={len(files)}:v=0:a=1[out]"
    cmd += ["-filter_complex", flt, "-map", "[out]", "-c:a", "pcm_s16le", str(out_path)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg lỗi khi ghép giọng: {res.stderr[-500:]}")


def create_voice(text: str, voice: str, rate: str, pause: float, progress=None):
    sentences = split_sentences(clean_text(text))
    if not sentences:
        raise RuntimeError("Lời thoại rỗng sau khi làm sạch.")
    files = []
    for i, sent in enumerate(sentences):
        if progress:
            progress(i, len(sentences))
        f = TMP_DIR / f"sent_{i:03d}.mp3"
        synth_chunk(sent, voice, rate, f)
        files.append(f)
        time.sleep(1.0)  # nghỉ giữa các lần gọi để tránh bị giới hạn tốc độ
    join_with_pauses(files, VOICE_FILE, pause)
    for f in files:
        f.unlink(missing_ok=True)


# =====================================================================
# ẢNH + HIỆU ỨNG CHUYỂN ĐỘNG (Ken Burns)
# =====================================================================
def natural_key(path: Path):
    """Sắp xếp tự nhiên: 2.png đứng trước 10.png."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", path.name)]


def list_images():
    files = [p for p in UPLOAD_DIR.iterdir() if p.suffix.lower() in IMAGE_EXTS]
    return sorted(files, key=natural_key)


def make_base(path: Path, out_size) -> Image.Image:
    """Ảnh nằm giữa khung, nền là chính ảnh đó phóng to + làm mờ (không viền đen).
    Vẽ lớn hơn khung xuất 1,5 lần để zoom không bị mờ."""
    img = Image.open(path).convert("RGB")
    base_size = (int(out_size[0] * 1.5), int(out_size[1] * 1.5))
    bw, bh = base_size
    scale_cover = max(bw / img.width, bh / img.height)
    bg = img.resize((int(img.width * scale_cover) + 1, int(img.height * scale_cover) + 1), Image.BILINEAR)
    left, top = (bg.width - bw) // 2, (bg.height - bh) // 2
    bg = bg.crop((left, top, left + bw, top + bh)).filter(ImageFilter.GaussianBlur(25))
    bg = Image.eval(bg, lambda v: int(v * 0.55))

    fg = img.copy()
    fg.thumbnail(base_size, Image.LANCZOS)
    bg.paste(fg, ((bw - fg.width) // 2, (bh - fg.height) // 2))
    return bg


# (zoom đầu, tâm x, tâm y) -> (zoom cuối, tâm x, tâm y); tâm tính theo tỉ lệ 0..1
MOTIONS = [
    ((1.00, 0.50, 0.50), (1.18, 0.50, 0.50)),  # zoom vào giữa
    ((1.18, 0.50, 0.50), (1.00, 0.50, 0.50)),  # zoom ra
    ((1.15, 0.38, 0.50), (1.15, 0.62, 0.50)),  # lướt sang phải
    ((1.15, 0.62, 0.50), (1.15, 0.38, 0.50)),  # lướt sang trái
    ((1.00, 0.50, 0.50), (1.18, 0.40, 0.42)),  # zoom vào góc trên-trái
    ((1.00, 0.50, 0.50), (1.18, 0.60, 0.58)),  # zoom vào góc dưới-phải
    ((1.15, 0.50, 0.62), (1.15, 0.50, 0.38)),  # lướt lên
    ((1.15, 0.50, 0.38), (1.15, 0.50, 0.62)),  # lướt xuống
]


def ease(t: float) -> float:
    return t * t * (3 - 2 * t)  # smoothstep: bắt đầu/kết thúc êm


def motion_clip(base: Image.Image, duration: float, motion, out_size):
    (z0, x0, y0), (z1, x1, y1) = motion
    bw, bh = base.size

    def frame(t):
        k = ease(min(max(t / duration, 0.0), 1.0))
        z = z0 + (z1 - z0) * k
        cx = (x0 + (x1 - x0) * k) * bw
        cy = (y0 + (y1 - y0) * k) * bh
        w, h = bw / z, bh / z
        left = min(max(cx - w / 2, 0), bw - w)
        top = min(max(cy - h / 2, 0), bh - h)
        crop = base.resize(out_size, Image.BILINEAR, box=(left, top, left + w, top + h))
        return np.asarray(crop)

    return VideoClip(frame_function=frame, duration=duration)


def make_video(images, audio_path: Path, out_path: Path, out_size, fade: float = 0.6):
    audio = AudioFileClip(str(audio_path))
    n = len(images)
    fade = fade if n > 1 else 0.0
    # tổng thời lượng sau khi chồng chuyển cảnh phải bằng độ dài giọng đọc
    per_image = (audio.duration + fade * (n - 1)) / n

    clips = []
    for i, p in enumerate(images):
        clip = motion_clip(make_base(p, out_size), per_image, MOTIONS[i % len(MOTIONS)], out_size)
        if i > 0 and fade > 0:
            clip = clip.with_effects([vfx.CrossFadeIn(fade)])
        clips.append(clip)

    video = concatenate_videoclips(clips, method="compose", padding=-fade if fade else 0)
    video = video.with_audio(audio)
    video.write_videofile(
        str(out_path), fps=30, codec="libx264", audio_codec="aac", logger=None,
        ffmpeg_params=["-pix_fmt", "yuv420p"],
    )
    video.close()
    audio.close()


# =====================================================================
# GIAO DIỆN
# =====================================================================
st.set_page_config(page_title="AI Video Studio", layout="wide")

# --- BAO MAT GIAO DIEN: AN MANAGE APP / TOOLBAR / VIEW SOURCE ---
st.markdown(
    """
    <style>
    /* Giu lai stToolbar de hien nut mo menu trai tren dien thoai */
    [data-testid="stDecoration"] {display: none !important;}
    [data-testid="stStatusWidget"] {display: none !important;}
    #MainMenu {visibility: hidden !important; display: none !important;}
    footer {visibility: hidden !important; display: none !important;}
    .stAppDeployButton {display: none !important;}
    div[class*="viewerBadge_container"] {display: none !important;}
    div[class*="styles_viewerBadge"] {display: none !important;}
    button[title="Manage app"] {display: none !important;}
    </style>
    """,
    unsafe_allow_html=True,
)
st.title("🎬 AI Video Studio")

idea = st.text_area("Ý tưởng video", height=80, placeholder="Ví dụ: 7 cách sử dụng Splunk hiệu quả")

script_input = st.text_area(
    "Lời thoại (tự viết hoặc dán vào; để trống = tạo bản mẫu từ ý tưởng)",
    height=180,
    placeholder="Viết theo cách nói chuyện, câu ngắn, mỗi câu kết thúc bằng dấu chấm.",
)

uploaded = st.file_uploader(
    "Tải ảnh lên (thứ tự ảnh = thứ tự tên file; ảnh dán đặt tên paste_001, paste_002...)",
    accept_multiple_files=True,
    type=["jpg", "jpeg", "png"],
)

# ---- Dán ảnh từ clipboard (khỏi phải tải về rồi upload) ----
st.session_state.setdefault("pasted", [])  # danh sách ảnh PNG (bytes)
st.session_state.setdefault("pasted_hashes", [])

if paste_image_button is None:
    st.info("Muốn dán ảnh trực tiếp: chạy `pip install streamlit-paste-button` rồi khởi động lại app.")
else:
    st.caption("Copy ảnh (chuột phải ảnh → Copy image), rồi bấm nút bên dưới. Có thể dán nhiều lần, mỗi lần một ảnh.")
    paste = paste_image_button("📋 Dán ảnh từ clipboard")
    if paste.image_data is not None:
        buf = io.BytesIO()
        paste.image_data.convert("RGB").save(buf, format="PNG")
        png = buf.getvalue()
        h = hashlib.md5(png).hexdigest()
        if h not in st.session_state["pasted_hashes"]:  # tránh thêm trùng khi app chạy lại
            st.session_state["pasted_hashes"].append(h)
            st.session_state["pasted"].append(png)

if st.session_state["pasted"]:
    st.write(f"Đã dán **{len(st.session_state['pasted'])}** ảnh:")
    cols = st.columns(min(len(st.session_state["pasted"]), 6))
    for i, png in enumerate(st.session_state["pasted"]):
        cols[i % len(cols)].image(png, caption=f"paste {i + 1}", width=110)
    if st.button("🗑️ Xóa ảnh đã dán"):
        st.session_state["pasted"] = []
        st.session_state["pasted_hashes"] = []
        st.rerun()

frame_label = st.selectbox("Khung hình video", list(FORMATS.keys()))

c1, c2, c3, c4 = st.columns(4)
voice_label = c1.selectbox("Giọng đọc", list(VOICES.keys()))
speed = c2.slider("Tốc độ đọc", -20, 10, -5, format="%d%%")
pause = c3.slider("Nghỉ giữa các câu (giây)", 0.0, 1.0, 0.35, 0.05)
fade = c4.slider("Chuyển cảnh mờ (giây)", 0.0, 1.5, 0.6, 0.1)
only_new = st.checkbox("Chỉ dùng ảnh vừa tải lên (xóa ảnh cũ)", value=True)

if st.button("🚀 Generate", type="primary"):
    if not idea.strip() and not script_input.strip():
        st.error("Hãy nhập ý tưởng hoặc lời thoại.")
        st.stop()

    # 1. Lưu ảnh
    pasted = st.session_state["pasted"]
    if uploaded or pasted:
        if only_new:
            for old in list_images():
                old.unlink()
        for image in uploaded:
            (UPLOAD_DIR / Path(image.name).name).write_bytes(image.getbuffer())
        for i, png in enumerate(pasted):
            (UPLOAD_DIR / f"paste_{i + 1:03d}.png").write_bytes(png)

    images = list_images()
    if not images:
        st.error("Chưa có ảnh nào. Hãy tải hoặc dán ít nhất 1 ảnh.")
        st.stop()

    try:
        # 2. Lời thoại
        narration = clean_text(script_input) or generate_script(clean_text(idea))
        SCRIPT_FILE.write_text(narration, encoding="utf-8")
        st.success("✅ Đã chuẩn bị lời thoại")

        # 3. Giọng đọc (cần internet)
        bar = st.progress(0.0, text="Đang tạo giọng đọc (mỗi câu có thể mất vài giây)...")
        create_voice(
            narration, VOICES[voice_label], f"{speed:+d}%", pause,
            progress=lambda i, n: bar.progress(i / n, text=f"Đang tạo giọng đọc: câu {i + 1}/{n}"),
        )
        bar.empty()
        st.success("✅ Đã tạo giọng đọc")

        # 4. Video có chuyển động
        with st.spinner(f"Đang dựng video từ {len(images)} ảnh (có thể mất vài phút)..."):
            make_video(images, VOICE_FILE, VIDEO_FILE, FORMATS[frame_label], fade)
        st.success("✅ Đã tạo video")
    except Exception as e:  # noqa: BLE001
        st.error(f"Lỗi: {e}")
        st.stop()

    # _AUTO_SYNC_TO_TAB8_
    try:
        from studio_all_in_one.shopee_video_scheduler import auto_register_exported_video as _reg_tab8
        _t8_cand = (str(VIDEO_FILE))
        if isinstance(_t8_cand, (str, Path)) and Path(str(_t8_cand)).suffix.lower() in {'.mp4', '.mov', '.mkv', '.webm'}:
            _t8_title = str(st.session_state.get('rmx_hook_title') or st.session_state.get('fb7_hook_title') or st.session_state.get('hook_title') or st.session_state.get('video_title') or '').strip()
            _t8_cap = str(st.session_state.get('rmx_caption') or st.session_state.get('fb7_caption') or st.session_state.get('fb7_post_caption') or st.session_state.get('post_caption') or st.session_state.get('caption_text') or st.session_state.get('script_input') or '').strip()
            _t8_prod = str(st.session_state.get('rmx_product_name') or st.session_state.get('fb7_product_name') or st.session_state.get('product_name') or st.session_state.get('affiliate_product') or '').strip()
            _reg_tab8(_t8_cand, title=_t8_title, caption=_t8_cap, product_ref=_t8_prod, source_tab='Trang chủ Studio')
    except Exception:
        pass
    st.video(str(VIDEO_FILE))
    st.download_button(
        "⬇️ Tải video",
        data=VIDEO_FILE.read_bytes(),
        file_name="output.mp4",
        mime="video/mp4",
    )
    with st.expander("📜 Lời thoại đã dùng"):
        st.write(narration)

st.subheader("📂 Ảnh trong uploads")
for p in list_images():
    st.write(p.name)
