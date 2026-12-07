import sys
import tempfile
import time
from pathlib import Path

import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from studio_all_in_one.admin_config import get_secret
from studio_all_in_one.mc_avatar_aio import ALL_IN_ONE_VOICES
from studio_all_in_one.video_remix_aio import (
    REWRITE_STYLES,
    extract_combined_audio_mp3,
    remix_videos_auto,
    transcribe_and_rewrite_subs,
)

st.set_page_config(page_title="Remix Video AI", page_icon="🔁", layout="wide")
st.title("🔁 Remix & Biến Đổi Video AI (Tự Lấy Sub Cũ → Tạo Sub & Video Mới)")
st.caption("Đưa 1 hoặc nhiều video lên → AI tự lấy lời thoại cũ viết sub mới, tự chia phân cảnh, đổi giọng TTS & xuất video mới trong 1 lần bấm.")


def _resolve_gemini_key() -> str:
    for k in ("GEMINI_API_KEY", "gemini_api_key", "api_key"):
        v = str(st.session_state.get(k, "") or "").strip()
        if v:
            return v
    try:
        if "GEMINI_API_KEY" in st.secrets:
            return str(st.secrets["GEMINI_API_KEY"]).strip()
    except Exception:
        pass
    return ""


def _sync_subs_to_state(subs: list[str], total: int) -> None:
    for i in range(total):
        st.session_state[f"remix_sub_{i}"] = subs[i].strip() if i < len(subs) else ""


def _save_uploaded_videos(uploaded_list, work_dir: Path, prefix: str = "in") -> list[Path]:
    paths: list[Path] = []
    for idx, uv in enumerate(uploaded_list):
        vp = work_dir / f"{prefix}_{idx}{Path(uv.name).suffix or '.mp4'}"
        vp.write_bytes(uv.getvalue())
        paths.append(vp)
    return paths


with st.sidebar:
    st.subheader("⚙️ Trạng thái hệ thống")
    _srv_gem = get_secret("GEMINI_API_KEY")
    st.write("✅ **Gemini AI:** Sẵn sàng" if _srv_gem else "⚠️ **Gemini AI:** Chưa cấu hình")
    st.caption("Quản trị viên cập nhật key tại trang **9 Admin Cau Hinh**.")
    with st.expander("Dùng key cá nhân (tuỳ chọn)", expanded=False):
        _user_gem = st.text_input("Gemini API Key riêng", value="", type="password", key="p6_user_gem").strip()
    gem_key = _user_gem or _srv_gem

st.subheader("1️⃣ Tải 1 hoặc nhiều video gốc & Chọn cấu hình")
uploaded_videos = st.file_uploader(
    "Chọn 1 hoặc nhiều file video (.mp4, .mov, .webm)",
    type=["mp4", "mov", "webm"],
    accept_multiple_files=True,
    key="remix_upload_vids",
)

c1, c2, c3 = st.columns(3)
num_segs = int(c1.slider("Số phân đoạn cắt ghép", min_value=2, max_value=8, value=4, step=1))
target_sec = int(c2.number_input("Thời lượng video mới (giây)", min_value=8, max_value=60, value=18, step=1))
style_pick = c3.selectbox("Phong cách viết lại sub", REWRITE_STYLES)
extra_note = st.text_input(
    "Ghi chú thêm cho AI khi viết lại sub (tuỳ chọn)",
    placeholder="Ví dụ: Nhấn mạnh ưu đãi freeship, xưng hô 'mình - các bạn'...",
)

o1, o2, o3, o4 = st.columns(4)
voice_pick = o1.selectbox("Giọng đọc thay thế (TTS)", list(ALL_IN_ONE_VOICES.keys()))
speed_pct = int(o2.slider("Tốc độ giọng (%)", min_value=-20, max_value=30, value=5, step=5))
reframe_mode = o3.selectbox(
    "Khung hình 9:16",
    ["crop", "blur"],
    format_func=lambda x: "Tràn khung (Crop)" if x == "crop" else "Nền mờ (Blur)",
)
fade_sec = float(o4.slider("Chuyển cảnh mượt (giây)", min_value=0.0, max_value=0.6, value=0.3, step=0.05))

b1, b2, b3, b4, b5 = st.columns(5)
shuffle_chk = b1.checkbox("Đảo thứ tự phân đoạn", value=True)
mirror_chk = b2.checkbox("Lật gương nhẹ (Mirror)", value=True)
grade_chk = b3.checkbox("Tự chỉnh màu mới", value=True)
burn_sub_chk = b4.checkbox("Chèn sub mới lên video", value=True)
tts_chk = b5.checkbox("Thay bằng giọng đọc TTS", value=True)

btn_col1, btn_col2 = st.columns([2, 1])
run_auto_all = btn_col1.button(
    "🚀 Auto Remix Từ A→Z (Tự lấy sub → Chia phân cảnh → Xuất video luôn)",
    type="primary",
    use_container_width=True,
)
run_sub_only = btn_col2.button(
    "✨ Chỉ tạo & xem trước Sub",
    type="secondary",
    use_container_width=True,
)

if run_auto_all:
    if not uploaded_videos:
        st.error("Hãy tải lên ít nhất 1 video gốc trước.")
    else:
        try:
            with tempfile.TemporaryDirectory(prefix="remix_auto_") as td:
                w = Path(td)
                v_paths = _save_uploaded_videos(uploaded_videos, w, prefix="auto")

                with st.spinner("1/2 Đang tách tiếng gốc & nhờ Gemini tạo sub + caption mới..."):
                    aud_mp3 = extract_combined_audio_mp3(v_paths, w / "combined.mp3", max_sec=90)
                    result = transcribe_and_rewrite_subs(
                        audio_mp3=aud_mp3,
                        gemini_api_key=gem_key,
                        rewrite_style=style_pick,
                        num_segments=num_segs,
                        extra_note=extra_note,
                    )

                st.session_state["remix_ai_data"] = result
                subs_generated = result.get("subs") or []
                _sync_subs_to_state(subs_generated, num_segs)

                src_lbl = result.get("source", "")
                if src_lbl.startswith("Fallback"):
                    st.warning(f"Chưa gọi được Gemini API nên tạm dừng dựng video: {src_lbl}")
                else:
                    with st.spinner(f"2/2 Đã tạo sub bằng `{src_lbl}` — đang tự động chia phân cảnh, lồng giọng TTS & xuất video..."):
                        out_file = ROOT_DIR / "studio_all_in_one" / "output" / f"remix_ai_{int(time.time())}.mp4"
                        remix_videos_auto(
                            video_paths=v_paths,
                            new_subs=subs_generated[:num_segs],
                            out_mp4=out_file,
                            target_duration_sec=float(target_sec),
                            num_segments=num_segs,
                            shuffle_segments=shuffle_chk,
                            mirror_flip=mirror_chk,
                            auto_grade=grade_chk,
                            reframe_mode=reframe_mode,
                            fade_sec=fade_sec,
                            burn_sub=burn_sub_chk,
                            enable_tts=tts_chk,
                            voice_label=voice_pick,
                            speed_pct=speed_pct,
                            out_size=(720, 1280),
                        )
                    st.session_state["remix_last_mp4"] = str(out_file)
                    st.success(f"Hoàn tất! Đã tạo sub bằng `{src_lbl}` và tự động xuất video mới.")
        except Exception as e:
            st.error(f"Lỗi khi Auto Remix: {e}")

if run_sub_only:
    if not uploaded_videos:
        st.warning("Hãy tải lên ít nhất 1 video trước.")
    else:
        with st.spinner("Đang tách âm thanh video gốc và nhờ Gemini viết lại sub mới..."):
            with tempfile.TemporaryDirectory(prefix="remix_scan_") as td:
                w = Path(td)
                v_paths = _save_uploaded_videos(uploaded_videos, w, prefix="scan")
                aud_mp3 = extract_combined_audio_mp3(v_paths, w / "combined.mp3", max_sec=90)
                result = transcribe_and_rewrite_subs(
                    audio_mp3=aud_mp3,
                    gemini_api_key=gem_key,
                    rewrite_style=style_pick,
                    num_segments=num_segs,
                    extra_note=extra_note,
                )
        st.session_state["remix_ai_data"] = result
        _sync_subs_to_state(result.get("subs") or [], num_segs)
        src_lbl = result.get("source", "")
        if src_lbl.startswith("Fallback"):
            st.warning(f"Chưa gọi được Gemini API — đang dùng mẫu dự phòng: {src_lbl}")
        else:
            st.success(f"Đã tự động điền sub {num_segs} phân cảnh & caption bằng `{src_lbl}`!")

ai_data = st.session_state.get("remix_ai_data")
if ai_data:
    with st.expander("📝 Lời thoại gốc nghe được từ video cũ", expanded=False):
        st.write(ai_data.get("original_transcript") or "(Không có)")

    st.markdown("**📌 Caption mới (copy đăng ngay):**")
    st.code(ai_data.get("caption", ""), language="text")

st.markdown("---")
with st.expander("2️⃣ Xem / Sửa sub từng phân cảnh (đã tự điền sẵn) & Dựng lại nếu muốn", expanded=bool(ai_data)):
    default_subs = (ai_data or {}).get("subs", [])
    edited_subs: list[str] = []
    cols_sub = st.columns(2)
    for i in range(num_segs):
        k = f"remix_sub_{i}"
        if k not in st.session_state:
            st.session_state[k] = default_subs[i].strip() if i < len(default_subs) else ""
        txt = cols_sub[i % 2].text_input(f"Sub phân đoạn {i + 1}", key=k)
        edited_subs.append(txt)

    if st.button("🎬 Dựng lại video theo sub đã chỉnh", use_container_width=True):
        if not uploaded_videos:
            st.error("Vui lòng tải lên ít nhất 1 video gốc ở trên.")
        else:
            try:
                final_subs = [
                    (edited_subs[i].strip() or (default_subs[i].strip() if i < len(default_subs) else ""))
                    for i in range(num_segs)
                ]
                with st.spinner("Đang cắt ghép phân đoạn, lồng giọng TTS và chèn sub..."):
                    with tempfile.TemporaryDirectory(prefix="remix_build_") as td:
                        w = Path(td)
                        v_paths = _save_uploaded_videos(uploaded_videos, w, prefix="src")
                        out_file = ROOT_DIR / "studio_all_in_one" / "output" / f"remix_ai_{int(time.time())}.mp4"
                        remix_videos_auto(
                            video_paths=v_paths,
                            new_subs=final_subs,
                            out_mp4=out_file,
                            target_duration_sec=float(target_sec),
                            num_segments=num_segs,
                            shuffle_segments=shuffle_chk,
                            mirror_flip=mirror_chk,
                            auto_grade=grade_chk,
                            reframe_mode=reframe_mode,
                            fade_sec=fade_sec,
                            burn_sub=burn_sub_chk,
                            enable_tts=tts_chk,
                            voice_label=voice_pick,
                            speed_pct=speed_pct,
                            out_size=(720, 1280),
                        )
                st.session_state["remix_last_mp4"] = str(out_file)
                st.success("Đã dựng lại video thành công!")
            except Exception as e:
                st.error(f"Lỗi khi remix video: {e}")

last_mp4 = st.session_state.get("remix_last_mp4")
if last_mp4 and Path(last_mp4).exists():
    st.markdown("---")
    st.subheader("🎥 Video mới đã xuất")
    data_b = Path(last_mp4).read_bytes()
    st.video(data_b)
    st.download_button(
        "⬇️ Tải video mới (.mp4)",
        data=data_b,
        file_name=Path(last_mp4).name,
        mime="video/mp4",
        use_container_width=True,
    )