import asyncio
import sys
import tempfile
import time
from pathlib import Path

import edge_tts
import streamlit as st
from studio_all_in_one.bg_worker import run_with_smooth_progress

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.avatar_engine import check_colab_server, generate_avatar_via_colab

st.set_page_config(page_title="MC Ảo AI All-in-One", page_icon="🎭", layout="wide")
st.title("🎭 MC Ảo AI All-in-One (Nhập Chữ → Giọng Đọc → Nhép Miệng)")
st.caption("Gõ lời thoại hoặc tải file audio, chọn ảnh nhân vật và gửi sang Colab GPU để dựng video Reels.")

TTS_VOICES = {
    "Hoài My – Nữ miền Nam (Tự nhiên)": "vi-VN-HoaiMyNeural",
    "Nam Minh – Nam miền Bắc (Rõ ràng)": "vi-VN-NamMinhNeural",
    "Jenny – Nữ tiếng Anh (Tự nhiên)": "en-US-JennyNeural",
    "Guy – Nam tiếng Anh (Rõ ràng)": "en-US-GuyNeural",
}


async def _save_tts_mp3(text: str, voice_id: str, rate_str: str, out_path: Path) -> None:
    comm = edge_tts.Communicate(text=text, voice=voice_id, rate=rate_str)
    await comm.save(str(out_path))


def synth_text_to_mp3(text: str, voice_label: str, rate_pct: int) -> bytes:
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        raise ValueError("Vui lòng nhập nội dung lời thoại trước khi tạo giọng đọc.")
    voice_id = TTS_VOICES.get(voice_label, "vi-VN-HoaiMyNeural")
    rate_str = f"{rate_pct:+d}%"
    tmp_file = ROOT_DIR / "tmp_audio" / "mc_allinone_voice.mp3"
    tmp_file.parent.mkdir(parents=True, exist_ok=True)
    asyncio.run(_save_tts_mp3(cleaned, voice_id, rate_str, tmp_file))
    return tmp_file.read_bytes()


default_url = (
    st.session_state.get("colab_url")
    or st.session_state.get("gpu_url")
    or st.session_state.get("saved_colab_url")
    or ""
)

with st.sidebar:
    st.subheader("🔌 Kết nối Colab GPU")
    colab_url = st.text_input(
        "Link đường hầm Colab",
        value=default_url,
        placeholder="https://xxxx.trycloudflare.com",
    ).strip().rstrip("/")
    if colab_url:
        st.session_state["saved_colab_url"] = colab_url
        st.session_state["colab_url"] = colab_url

    if st.button("🔍 Kiểm tra kết nối GPU", use_container_width=True):
        ok, msg = check_colab_server(colab_url)
        (st.success if ok else st.error)(msg)

    st.markdown("---")
    st.subheader("⚙️ Tinh chỉnh chất lượng")
    steps = st.slider(
        "Số bước khử nhiễu (steps)",
        min_value=6,
        max_value=20,
        value=12,
        step=2,
        help="Tăng lên 12–16 giúp giảm mờ và chồng nét hơn so với step 6, nhưng chạy lâu hơn.",
    )
    max_dur = st.slider("Giới hạn độ dài clip test (giây)", min_value=4, max_value=20, value=8, step=1)
    pose_style = st.selectbox("Kiểu cử động", ["gesture_1", "gesture_2", "calm"], index=0)

col_left, col_right = st.columns(2)

with col_left:
    st.markdown("### 1. Ảnh nhân vật MC")
    use_tryon_img = st.checkbox(
        "Dùng ảnh kết quả vừa tạo từ trang Thử Đồ AI",
        value=bool(st.session_state.get("tryon_result_bytes")),
        disabled=not bool(st.session_state.get("tryon_result_bytes")),
    )
    uploaded_img = st.file_uploader(
        "Hoặc tải ảnh / ảnh động nhân vật lên",
        type=["png", "jpg", "jpeg", "webp", "gif"],
    )

    img_bytes = None
    img_ext = ".png"
    if use_tryon_img and st.session_state.get("tryon_result_bytes"):
        img_bytes = st.session_state["tryon_result_bytes"]
        img_ext = ".png"
    elif uploaded_img is not None:
        img_bytes = uploaded_img.getvalue()
        img_ext = Path(uploaded_img.name).suffix.lower() or ".png"

    if img_bytes:
        st.image(img_bytes, caption="Ảnh đầu vào MC Ảo", use_container_width=True)

with col_right:
    st.markdown("### 2. Nguồn giọng đọc (Nhập chữ hoặc tải file)")
    script_text = st.text_area(
        "Nhập chữ để AI tự đọc thành âm thanh",
        height=120,
        placeholder="Ví dụ: Mẫu áo sơ mi linen này mặc lên nhẹ mát và đứng dáng lắm, bấm giỏ hàng xem ngay nhé!",
    )
    vc1, vc2 = st.columns([2, 1])
    voice_label = vc1.selectbox("Giọng đọc AI", list(TTS_VOICES.keys()))
    rate_pct = vc2.slider("Tốc độ", -20, 20, 0, format="%d%%")

    if st.button("🎙️ Tạo giọng đọc từ chữ", use_container_width=True):
        try:
            mp3_bytes = run_with_smooth_progress(synth_text_to_mp3, script_text, voice_label, rate_pct, label="Đang tạo giọng đọc...", est_sec=15.0)
            st.session_state["mc_allinone_audio_bytes"] = mp3_bytes
            st.session_state["mc_allinone_audio_ext"] = ".mp3"
            st.success("Đã tạo xong giọng đọc từ chữ!")
        except Exception as e:
            st.error(f"Lỗi tạo giọng đọc: {e}")

    uploaded_audio = st.file_uploader(
        "Hoặc tải file âm thanh có sẵn (.mp3, .wav)",
        type=["mp3", "wav", "m4a"],
    )
    if uploaded_audio is not None:
        st.session_state["mc_allinone_audio_bytes"] = uploaded_audio.getvalue()
        st.session_state["mc_allinone_audio_ext"] = Path(uploaded_audio.name).suffix.lower() or ".mp3"

    active_audio = st.session_state.get("mc_allinone_audio_bytes")
    if active_audio:
        st.audio(active_audio, format="audio/mp3")

st.markdown("---")
run_all = st.button("🚀 Chạy All-in-One: Tạo giọng (nếu chưa có) & Dựng video MC Ảo", type="primary", use_container_width=True)

if run_all:
    if not colab_url:
        st.error("Vui lòng nhập link đường hầm Colab GPU ở thanh bên trái trước.")
        st.stop()
    if not img_bytes:
        st.error("Vui lòng chọn ảnh kết quả Thử Đồ AI hoặc tải ảnh nhân vật lên.")
        st.stop()

    audio_bytes = st.session_state.get("mc_allinone_audio_bytes")
    audio_ext = st.session_state.get("mc_allinone_audio_ext", ".mp3")

    if not audio_bytes and script_text.strip():
        try:
            with st.spinner("Tự động tạo giọng đọc từ chữ trước khi dựng video..."):
                audio_bytes = synth_text_to_mp3(script_text, voice_label, rate_pct)
                audio_ext = ".mp3"
                st.session_state["mc_allinone_audio_bytes"] = audio_bytes
                st.session_state["mc_allinone_audio_ext"] = audio_ext
        except Exception as e:
            st.error(f"Không tạo được giọng đọc từ chữ: {e}")
            st.stop()

    if not audio_bytes:
        st.error("Hãy nhập chữ để tạo giọng đọc hoặc tải file âm thanh lên.")
        st.stop()

    status_box = st.empty()
    out_dir = Path(r"D:\Kenh_AI_Reels\03_Video_Reels")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = out_dir / f"mc_ao_{int(time.time())}.mp4"

    try:
        with tempfile.TemporaryDirectory(prefix="mc_allinone_") as tmp_dir:
            w = Path(tmp_dir)
            img_path = w / f"input_img{img_ext}"
            aud_path = w / f"input_aud{audio_ext}"
            img_path.write_bytes(img_bytes)
            aud_path.write_bytes(audio_bytes)

            generate_avatar_via_colab(
                media_path=img_path,
                voice_wav=aud_path,
                out_mp4=out_mp4,
                colab_url=colab_url,
                pose_style=pose_style,
                steps=steps,
                max_duration=float(max_dur),
                status_cb=lambda msg: status_box.info(msg),
            )
        st.session_state["mc_allinone_last_video"] = str(out_mp4)
        status_box.success(f"Hoàn tất! Video đã lưu tại: {out_mp4}")
    except Exception as e:
        status_box.error(f"Lỗi dựng video: {e}")

last_vid = st.session_state.get("mc_allinone_last_video")
if last_vid and Path(last_vid).exists():
    vid_bytes = Path(last_vid).read_bytes()
    # _AUTO_SYNC_TO_TAB8_
    try:
        from studio_all_in_one.shopee_video_scheduler import auto_register_exported_video as _reg_tab8
        _t8_cand = (vid_bytes)
        if isinstance(_t8_cand, (str, Path)) and Path(str(_t8_cand)).suffix.lower() in {'.mp4', '.mov', '.mkv', '.webm'}:
            _t8_title = str(st.session_state.get('rmx_hook_title') or st.session_state.get('fb7_hook_title') or st.session_state.get('hook_title') or st.session_state.get('video_title') or '').strip()
            _t8_cap = str(st.session_state.get('rmx_caption') or st.session_state.get('fb7_caption') or st.session_state.get('fb7_post_caption') or st.session_state.get('post_caption') or st.session_state.get('caption_text') or st.session_state.get('script_input') or '').strip()
            _t8_prod = str(st.session_state.get('rmx_product_name') or st.session_state.get('fb7_product_name') or st.session_state.get('product_name') or st.session_state.get('affiliate_product') or '').strip()
            _reg_tab8(_t8_cand, title=_t8_title, caption=_t8_cap, product_ref=_t8_prod, source_tab='Tab 3: MC Ảo AI')
    except Exception:
        pass
    st.video(vid_bytes)
    st.download_button(
        "⬇️ Tải video MC Ảo về máy",
        data=vid_bytes,
        file_name=Path(last_vid).name,
        mime="video/mp4",
        use_container_width=True,
    )
