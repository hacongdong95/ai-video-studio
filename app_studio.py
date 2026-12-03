import hashlib
import io
import shutil
import time
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

import streamlit as st

from core.config import (
    ASSETS_MUSIC_DIR,
    AUDIO_EXTS,
    EDGE_VOICES,
    FORMATS,
    IMAGE_EXTS,
    TMP_DIR,
    VIDEO_EXTS,
)
from core.script_gen import clean_text, generate_affiliate_script
from core.subtitle_engine import (
    build_cues_from_tts_segments,
    build_cues_from_whisper,
    build_overlay_clips,
    list_fonts,
    whisper_available,
)
from core.tts_engine import (
    create_voice_with_timings,
    mix_voice_and_bgm,
    piper_available,
    prepare_uploaded_voice,
)
from core.video_engine import (
    build_remix_track,
    build_slideshow_track,
    list_media,
    render_final_video,
)

try:
    from streamlit_paste_button import paste_image_button
except ImportError:
    paste_image_button = None

st.set_page_config(page_title="AI Video & Affiliate Studio Pro", layout="wide")


def _cleanup_old_sessions(sessions_root: Path, max_age_sec: int = 3600) -> None:
    if not sessions_root.exists():
        return
    now = time.time()
    for p in sessions_root.iterdir():
        if p.is_dir():
            try:
                if now - p.stat().st_mtime > max_age_sec:
                    shutil.rmtree(p, ignore_errors=True)
            except Exception:
                pass


# Tạo không gian lưu trữ riêng cho từng người dùng truy cập web
st.session_state.setdefault("session_id", uuid.uuid4().hex[:12])
st.session_state.setdefault("script_text", "")
st.session_state.setdefault("pasted_imgs", [])
st.session_state.setdefault("pasted_hashes", [])

SESSIONS_ROOT = TMP_DIR / "sessions"
SESSIONS_ROOT.mkdir(parents=True, exist_ok=True)
_cleanup_old_sessions(SESSIONS_ROOT)

USER_ROOT = SESSIONS_ROOT / st.session_state["session_id"]
USER_IMG_DIR = USER_ROOT / "images"
USER_VID_DIR = USER_ROOT / "videos"
USER_DATA_DIR = USER_ROOT / "data"
USER_OUT_DIR = USER_ROOT / "output"
for d in (USER_IMG_DIR, USER_VID_DIR, USER_DATA_DIR, USER_OUT_DIR):
    d.mkdir(parents=True, exist_ok=True)

st.title("🎬 AI Video & TikTok Affiliate Studio Pro")

has_piper = piper_available()
has_whisper = whisper_available()

with st.sidebar:
    st.header("⚙️ Cấu hình xuất bản")

    frame_label = st.selectbox("Khung hình video", list(FORMATS.keys()))
    out_size = FORMATS[frame_label]

    reframe_label = st.radio(
        "Cách xử lý tỷ lệ khung",
        ["Lấp đầy khung (Fill & Crop 9:16)", "Giữ trọn hình + Nền mờ (Blur BG)"],
    )
    reframe_mode = "crop" if "Fill" in reframe_label else "blur"

    st.divider()
    st.subheader("🎙️ Giọng đọc (TTS)")
    tts_choices = ["Edge-TTS Online (Giọng tự nhiên)"]
    if has_piper:
        tts_choices.append("Piper Offline (Không cần mạng)")
    tts_choices.append("Tự upload file giọng thu âm")
    tts_mode = st.radio("Nguồn giọng nói", tts_choices)

    edge_voice_label = list(EDGE_VOICES.keys())[0]
    speed_pct = 5
    pause_sec = 0.25
    uploaded_voice = None

    if "Tự upload" in tts_mode:
        uploaded_voice = st.file_uploader("Chọn file giọng (.mp3/.wav/.m4a)", type=["mp3", "wav", "m4a"])
    else:
        if "Edge-TTS" in tts_mode:
            edge_voice_label = st.selectbox("Giọng đọc Edge", list(EDGE_VOICES.keys()))
        speed_pct = st.slider("Tốc độ đọc", -20, 25, 5, format="%d%%")
        pause_sec = st.slider("Nghỉ giữa các câu (giây)", 0.0, 0.8, 0.25, 0.05)

    st.divider()
    st.subheader("💬 Phụ đề tự động")
    enable_sub = st.checkbox("Bật phụ đề kiểu TikTok", value=True)
    sub_engine = "fast"
    whisper_model = "base"
    sub_words = 5
    sub_color = "Vàng TikTok"
    sub_scale = 1.0
    sub_y_ratio = 0.72
    sub_box_bg = True
    selected_font_path = None

    if enable_sub:
        fonts_map = list_fonts()
        if fonts_map:
            font_choice = st.selectbox("Font chữ", list(fonts_map.keys()))
            selected_font_path = fonts_map[font_choice]

        if has_whisper:
            sub_mode_label = st.selectbox(
                "Cách đồng bộ phụ đề",
                [
                    "Siêu nhanh & 100% đúng chính tả (theo TTS)",
                    "Whisper AI (bắt nhịp nói thực tế - chậm hơn)",
                ],
            )
            sub_engine = "whisper" if ("Whisper" in sub_mode_label or "Tự upload" in tts_mode) else "fast"
            if sub_engine == "whisper":
                whisper_model = st.selectbox("Model Whisper", ["tiny", "base", "small"], index=1)
        else:
            if "Tự upload" in tts_mode:
                st.caption("ℹ️ Bản web miễn phí chỉ hỗ trợ phụ đề tự động khi dùng giọng TTS.")

        sub_words = st.slider("Số từ tối đa mỗi nhịp chữ", 3, 9, 5)
        sub_color = st.selectbox("Màu chữ phụ đề", ["Vàng TikTok", "Trắng tinh", "Xanh Neon"])
        sub_scale = st.slider("Cỡ chữ", 0.75, 1.35, 1.0, 0.05)
        sub_y_ratio = st.slider("Vị trí dọc (0.60–0.80 an toàn TikTok)", 0.55, 0.85, 0.72, 0.02)
        sub_box_bg = st.checkbox("Nền hộp đen mờ sau chữ", value=True)

    st.divider()
    st.subheader("🎵 Nhạc nền (Audio Ducking)")
    bgm_files = list_media(ASSETS_MUSIC_DIR, AUDIO_EXTS)
    bgm_options = ["Không dùng nhạc nền"] + [p.name for p in bgm_files]
    bgm_choice = st.selectbox("Chọn nhạc có sẵn", bgm_options)
    uploaded_bgm = st.file_uploader("Hoặc tải nhạc nền trực tiếp", type=["mp3", "wav", "m4a"])
    bgm_volume = st.slider("Âm lượng nhạc nền", 0.0, 0.40, 0.12, 0.02)

mode = st.radio(
    "Chọn chế độ sản xuất video",
    ["🔥 Remix Video Affiliate (từ nhiều clip sản phẩm)", "🖼️ Slideshow Ảnh Ken Burns (từ bộ ảnh)"],
    horizontal=True,
)
is_remix = mode.startswith("🔥")

col_left, col_right = st.columns([1.15, 1.0], gap="large")

with col_left:
    st.subheader("1️⃣ Kịch bản & Lời thoại")

    with st.expander("✨ Trợ lý sinh nhanh kịch bản TikTok Affiliate", expanded=is_remix):
        p_col1, p_col2 = st.columns(2)
        product_name = p_col1.text_input("Tên sản phẩm", placeholder="Ví dụ: Quạt cầm tay mini sò lạnh")
        script_style = p_col2.selectbox(
            "Phong cách bán hàng",
            ["Review chân thật", "Săn deal FOMO", "Cảnh báo / Đừng mua vội"],
        )
        highlights = st.text_input(
            "Điểm nổi bật (USP)",
            placeholder="pin trâu 12 tiếng, làm mát tức thì trong 3 giây, nhỏ gọn bỏ túi",
        )
        deal_info = st.text_input(
            "Ưu đãi / Giá bán (tùy chọn)",
            placeholder="chỉ hơn 100 cành kèm freeship",
        )
        if st.button("🪄 Tạo kịch bản mẫu vào ô lời thoại"):
            st.session_state["script_text"] = generate_affiliate_script(
                product_name, highlights, deal_info, script_style
            )

    script_input = st.text_area(
        "Lời thoại chính thức (câu ngắn, có dấu chấm ngắt nhịp rõ ràng)",
        height=175,
        key="script_text",
        placeholder="Nhập hoặc dán lời thoại bán hàng vào đây...",
    )

    st.subheader("2️⃣ Tiêu đề Hook 3–5 giây đầu (giữ chân người xem)")
    h_col1, h_col2, h_col3 = st.columns([2.2, 1.2, 1.0])
    hook_text = h_col1.text_input("Nội dung Hook Banner (để trống = không hiện)", placeholder="VD: ĐỪNG MUA QUẠT MINI NẾU CHƯA XEM!")
    hook_theme = h_col2.selectbox("Màu Banner", ["Vàng – Đen (Nổi bật)", "Đỏ – Trắng (Săn Deal)", "Trắng – Đen (Tối giản)"])
    hook_duration = h_col3.number_input("Hiện (giây)", min_value=1.5, max_value=10.0, value=4.0, step=0.5)

with col_right:
    if is_remix:
        st.subheader("3️⃣ Kho Video sản phẩm nguồn")
        uploaded_videos = st.file_uploader(
            "Tải lên 1 hoặc nhiều video (.mp4 / .mov)",
            accept_multiple_files=True,
            type=["mp4", "mov", "mkv"],
        )
        only_new_vid = st.checkbox("Chỉ dùng video vừa tải (xóa video cũ trong phiên)", value=True)

        existing_vids = list_media(USER_VID_DIR, VIDEO_EXTS)
        if existing_vids:
            st.caption(f"Đang có {len(existing_vids)} video trong phiên của bạn: " + ", ".join(p.name for p in existing_vids[:5]))

        st.subheader("4️⃣ Nhịp cắt & Chống trùng lặp (Anti-Duplicate)")
        r1, r2, r3 = st.columns(3)
        clip_min = r1.slider("Cắt tối thiểu (s)", 0.8, 3.0, 1.5, 0.1)
        clip_max = r2.slider("Cắt tối đa (s)", 1.5, 5.0, 2.8, 0.1)
        fade_sec = r3.slider("Chuyển cảnh (s)", 0.0, 0.8, 0.2, 0.05)

        a1, a2 = st.columns(2)
        ad_zoom = a1.checkbox("Zoom nhẹ ngẫu nhiên (1.03–1.09x)", value=True)
        ad_speed = a1.checkbox("Đổi nhẹ tốc độ (1.02–1.08x)", value=True)
        ad_color = a2.checkbox("Tinh chỉnh nhẹ sáng/tương phản", value=True)
        ad_flip = a2.checkbox("Lật ngang ngẫu nhiên (tắt nếu clip có chữ)", value=False)

        num_variants = st.slider("📦 Xuất hàng loạt số biến thể khác nhau", 1, 3, 1)
    else:
        st.subheader("3️⃣ Kho Ảnh sản phẩm / Minh họa")
        uploaded_images = st.file_uploader(
            "Tải lên nhiều ảnh (.jpg / .png)",
            accept_multiple_files=True,
            type=["jpg", "jpeg", "png", "webp"],
        )
        if paste_image_button is not None:
            paste = paste_image_button("📋 Dán ảnh từ clipboard")
            if paste.image_data is not None:
                buf = io.BytesIO()
                paste.image_data.convert("RGB").save(buf, format="PNG")
                png = buf.getvalue()
                h = hashlib.md5(png).hexdigest()
                if h not in st.session_state["pasted_hashes"]:
                    st.session_state["pasted_hashes"].append(h)
                    st.session_state["pasted_imgs"].append(png)

        if st.session_state["pasted_imgs"]:
            st.write(f"Đã dán **{len(st.session_state['pasted_imgs'])}** ảnh:")
            cols = st.columns(min(len(st.session_state["pasted_imgs"]), 5))
            for idx, png in enumerate(st.session_state["pasted_imgs"]):
                cols[idx % len(cols)].image(png, caption=f"paste {idx + 1}", width=95)
            if st.button("🗑️ Xóa ảnh đã dán"):
                st.session_state["pasted_imgs"] = []
                st.session_state["pasted_hashes"] = []
                st.rerun()

        only_new_img = st.checkbox("Chỉ dùng ảnh vừa tải/dán (xóa ảnh cũ trong phiên)", value=True)
        fade_sec = st.slider("Chuyển cảnh mờ (giây)", 0.0, 1.2, 0.5, 0.1)
        num_variants = st.slider("📦 Xuất số biến thể (đảo thứ tự & hiệu ứng)", 1, 3, 1)

st.divider()

if st.button("🚀 Bắt đầu tạo Video", type="primary"):
    using_uploaded_voice = "Tự upload" in tts_mode
    if using_uploaded_voice and uploaded_voice is None:
        st.error("Bạn đang chọn chế độ upload giọng thu âm nhưng chưa chọn file audio.")
        st.stop()
    if not using_uploaded_voice and not clean_text(script_input):
        st.error("Hãy nhập lời thoại hoặc bấm tạo kịch bản mẫu trước khi dựng video.")
        st.stop()

    if is_remix:
        if uploaded_videos:
            if only_new_vid:
                for old in list_media(USER_VID_DIR, VIDEO_EXTS):
                    old.unlink(missing_ok=True)
            for vf in uploaded_videos:
                (USER_VID_DIR / Path(vf.name).name).write_bytes(vf.getbuffer())
        source_videos = list_media(USER_VID_DIR, VIDEO_EXTS)
        if not source_videos:
            st.error("Chưa có video sản phẩm nào. Hãy tải lên ít nhất 1 video.")
            st.stop()
    else:
        pasted = st.session_state["pasted_imgs"]
        if uploaded_images or pasted:
            if only_new_img:
                for old in list_media(USER_IMG_DIR, IMAGE_EXTS):
                    old.unlink(missing_ok=True)
            for img in uploaded_images or []:
                (USER_IMG_DIR / Path(img.name).name).write_bytes(img.getbuffer())
            for i, png in enumerate(pasted):
                (USER_IMG_DIR / f"paste_{i + 1:03d}.png").write_bytes(png)
        source_images = list_media(USER_IMG_DIR, IMAGE_EXTS)
        if not source_images:
            st.error("Chưa có ảnh nào. Hãy tải hoặc dán ít nhất 1 ảnh.")
            st.stop()

    bgm_path = None
    if uploaded_bgm is not None:
        bgm_path = USER_DATA_DIR / f"uploaded_bgm{Path(uploaded_bgm.name).suffix}"
        bgm_path.write_bytes(uploaded_bgm.getbuffer())
    elif bgm_choice != "Không dùng nhạc nền":
        bgm_path = ASSETS_MUSIC_DIR / bgm_choice

    voice_wav = USER_DATA_DIR / "voice.wav"
    mixed_wav = USER_DATA_DIR / "final_audio.wav"
    segments: list[dict] = []

    try:
        if using_uploaded_voice:
            raw_v = USER_DATA_DIR / f"user_voice{Path(uploaded_voice.name).suffix}"
            raw_v.write_bytes(uploaded_voice.getbuffer())
            with st.spinner("Đang chuẩn hóa file giọng thu âm..."):
                voice_dur = prepare_uploaded_voice(raw_v, voice_wav)
            st.success(f"✅ Đã nạp giọng đọc ({voice_dur:.1f}s)")
        else:
            narration = clean_text(script_input)
            tts_engine_key = "piper" if "Piper Offline" in tts_mode else "edge"
            bar = st.progress(0.0, text="Đang tạo giọng đọc...")
            voice_dur, segments = create_voice_with_timings(
                text=narration,
                engine=tts_engine_key,
                edge_voice=EDGE_VOICES[edge_voice_label],
                speed_pct=speed_pct,
                pause_sec=pause_sec,
                out_wav=voice_wav,
                auto_fallback_piper=True,
                progress=lambda i, n: bar.progress(i / n, text=f"Đang tạo giọng đọc: câu {i + 1}/{n}"),
            )
            bar.empty()
            st.success(f"✅ Đã tạo giọng đọc ({voice_dur:.1f}s)")

        with st.spinner("Đang trộn giọng đọc và nhạc nền..."):
            mix_voice_and_bgm(voice_wav, mixed_wav, bgm_path=bgm_path, bgm_volume=bgm_volume)
        st.success("✅ Đã hoàn tất âm thanh")

        cues: list[dict] = []
        if enable_sub:
            if sub_engine == "whisper" and has_whisper:
                with st.spinner(f"Đang chạy Whisper ({whisper_model}) để căn nhịp phụ đề..."):
                    cues = build_cues_from_whisper(voice_wav, model_size=whisper_model, max_words=sub_words)
            elif segments:
                cues = build_cues_from_tts_segments(segments, max_words=sub_words)
            if cues:
                st.success(f"✅ Đã căn xong {len(cues)} nhịp phụ đề")

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        generated_files: list[Path] = []
        anti_dup_cfg = (
            {"zoom": ad_zoom, "speed": ad_speed, "color": ad_color, "flip": ad_flip}
            if is_remix
            else {}
        )

        for v_idx in range(num_variants):
            out_file = USER_OUT_DIR / f"video_{timestamp}_v{v_idx + 1}.mp4"
            with st.spinner(f"🎬 Đang dựng biến thể {v_idx + 1}/{num_variants}..."):
                overlays = (
                    build_overlay_clips(
                        cues=cues,
                        total_duration=voice_dur,
                        out_size=out_size,
                        font_path=selected_font_path,
                        sub_y_ratio=sub_y_ratio,
                        sub_scale=sub_scale,
                        sub_color_name=sub_color,
                        sub_box_bg=sub_box_bg,
                        hook_text=hook_text,
                        hook_duration=hook_duration,
                        hook_theme=hook_theme,
                    )
                    if (cues or hook_text.strip())
                    else []
                )

                sources_to_close = None
                if is_remix:
                    base_track, sources_to_close = build_remix_track(
                        video_files=source_videos,
                        target_duration=voice_dur,
                        out_size=out_size,
                        clip_min=min(clip_min, clip_max),
                        clip_max=max(clip_min, clip_max),
                        fade=fade_sec,
                        reframe_mode=reframe_mode,
                        anti_dup=anti_dup_cfg,
                    )
                else:
                    base_track = build_slideshow_track(
                        images=source_images,
                        target_duration=voice_dur,
                        out_size=out_size,
                        fade=fade_sec,
                        reframe_mode=reframe_mode,
                        shuffle_order=(v_idx > 0),
                    )

                render_final_video(
                    base_track=base_track,
                    audio_path=mixed_wav,
                    overlays=overlays,
                    out_path=out_file,
                    out_size=out_size,
                    fps=30,
                    sources_to_close=sources_to_close,
                )
                generated_files.append(out_file)

        st.success(f"🎉 Hoàn tất! Đã tạo {len(generated_files)} video.")

    except Exception as e:
        st.error(f"Lỗi trong quá trình dựng video: {e}")
        st.stop()

    preview_cols = st.columns(min(len(generated_files), 3))
    for i, fpath in enumerate(generated_files):
        with preview_cols[i % len(preview_cols)]:
            st.markdown(f"**Biến thể {i + 1}** (`{fpath.name}`)")
            st.video(str(fpath))
            st.download_button(
                f"⬇️ Tải biến thể {i + 1}",
                data=fpath.read_bytes(),
                file_name=fpath.name,
                mime="video/mp4",
                key=f"dl_{fpath.name}",
            )

    if len(generated_files) > 1:
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for fp in generated_files:
                zf.write(fp, arcname=fp.name)
        st.download_button(
            f"📦 Tải tất cả {len(generated_files)} biến thể (.ZIP)",
            data=zip_buf.getvalue(),
            file_name=f"affiliate_batch_{timestamp}.zip",
            mime="application/zip",
        )