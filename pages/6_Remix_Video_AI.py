import sys
import tempfile
import time
from pathlib import Path

import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from studio_all_in_one.admin_config import get_secret
from studio_all_in_one.bgm_helper import (
    BGM_MOOD_PRESETS,
    download_bgm_bytes,
    list_local_bgm,
    save_bgm_to_library,
    search_freesound_cc0,
)
from studio_all_in_one.mc_avatar_aio import get_voice_labels, synth_voice_mp3
from studio_all_in_one.video_remix_aio import (
    REWRITE_STYLES,
    SUB_POS_PRESETS,
    WM_MODES,
    extract_combined_audio_mp3,
    remix_videos_auto,
    render_style_preview_png,
    transcribe_and_rewrite_subs,
)

st.set_page_config(page_title="Remix Video AI", page_icon="🔁", layout="wide")
st.title("🔁 Remix & Biến Đổi Video AI (Sub • Giọng Đọc • Watermark • BGM)")
st.caption("Tải 1 hoặc nhiều video → AI tự lấy lời thoại cũ viết sub & caption mới → Tùy biến giọng đọc, sub, watermark chạy động & nhạc nền → Xuất video 1 lần bấm.")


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
    _srv_fs = get_secret("FREESOUND_API_KEY")
    st.write("✅ **Gemini AI:** Sẵn sàng" if _srv_gem else "⚠️ **Gemini AI:** Chưa cấu hình")
    st.write("✅ **Freesound BGM:** Sẵn sàng" if _srv_fs else "ℹ️ **Freesound BGM:** Chưa cấu hình (tuỳ chọn)")
    st.caption("Admin cập nhật key tại **9 Admin Cau Hinh** (key không bao giờ hiển thị ra trình duyệt).")
    with st.expander("Dùng key cá nhân (tuỳ chọn)", expanded=False):
        _user_gem = st.text_input("Gemini API Key riêng", value="", type="password", key="p6_user_gem").strip()
        _user_fs = st.text_input("Freesound API Key riêng", value="", type="password", key="p6_user_fs").strip()
    gem_key = _user_gem or _srv_gem
    fs_key = _user_fs or _srv_fs

st.subheader("1️⃣ Tải 1 hoặc nhiều video gốc")
uploaded_videos = st.file_uploader(
    "Chọn 1 hoặc nhiều file video (.mp4, .mov, .webm)",
    type=["mp4", "mov", "webm"],
    accept_multiple_files=True,
    key="remix_upload_vids",
)

c1, c2, c3 = st.columns(3)
num_segs = int(c1.slider("Số phân đoạn cắt ghép", min_value=2, max_value=8, value=4, step=1))
target_sec = int(c2.number_input("Thời lượng video mới (giây)", min_value=6, max_value=90, value=18, step=1))
style_pick = c3.selectbox("Phong cách viết lại sub", REWRITE_STYLES)
extra_note = st.text_input(
    "Ghi chú thêm cho AI khi viết lại sub (tuỳ chọn)",
    placeholder="Ví dụ: Nhấn mạnh ưu đãi freeship, xưng hô 'mình - các bạn'...",
)

st.markdown("---")
st.subheader("2️⃣ Tùy biến đầy đủ (Giọng đọc • Nhạc nền • Sub • Watermark • Hình ảnh)")
t_voice, t_sub, t_wm, t_vid = st.tabs([
    "🎙️ Giọng đọc & Nhạc nền",
    "💬 Tùy biến Sub",
    "🏷️ Watermark (Chạy / Cố định)",
    "🎞️ Biến đổi hình ảnh",
])

with t_voice:
    v_labels = get_voice_labels()
    vc1, vc2, vc3 = st.columns([2.2, 1, 1])
    voice_pick = vc1.selectbox("Chọn giọng đọc (16+ preset)", v_labels)
    speed_pct = int(vc2.slider("Tốc độ thêm (%)", min_value=-30, max_value=40, value=0, step=5))
    pitch_hz = int(vc3.slider("Cao độ thêm (Hz)", min_value=-15, max_value=15, value=0, step=1))

    tts_chk = st.checkbox("Thay bằng giọng đọc TTS theo sub mới", value=True)
    pv1, pv2 = st.columns([3, 1])
    preview_txt = pv1.text_input("Câu nghe thử giọng", value="Xin chào các bạn, hôm nay mình chia sẻ mẹo cực hay này nhé!")
    if pv2.button("🔊 Nghe thử", use_container_width=True):
        try:
            with st.spinner("Đang tạo giọng mẫu..."):
                st.session_state["remix_voice_preview"] = synth_voice_mp3(preview_txt, voice_label=voice_pick, speed_pct=speed_pct, pitch_hz=pitch_hz)
        except Exception as e:
            st.error(f"Lỗi nghe thử: {e}")
    if st.session_state.get("remix_voice_preview"):
        st.audio(st.session_state["remix_voice_preview"], format="audio/mp3")

    st.markdown("---")
    st.markdown("**🎵 Nhạc nền BGM (không bản quyền)**")
    bm1, bm2 = st.columns([2, 1])
    bgm_source = bm1.radio(
        "Nguồn nhạc nền",
        ["Không dùng", "Thư mục có sẵn (bgm/)", "Tải file nhạc lên", "Tìm CC0 (Freesound API)"],
        horizontal=True,
    )
    bgm_vol = float(bm2.slider("Âm lượng nhạc nền", min_value=0.0, max_value=0.45, value=0.14, step=0.02))

    selected_bgm_bytes: bytes | None = None
    selected_bgm_ext = ".mp3"

    if bgm_source == "Thư mục có sẵn (bgm/)":
        local_files = list_local_bgm()
        if not local_files:
            st.info("Chưa có file nào trong `studio_all_in_one/bgm/`. Bạn có thể chép file `.mp3` vào đó hoặc tải qua Freesound bên cạnh.")
        else:
            pick_local = st.selectbox("Chọn bài nhạc", local_files, format_func=lambda p: p.name)
            if pick_local is not None:
                selected_bgm_bytes = pick_local.read_bytes()
                selected_bgm_ext = pick_local.suffix or ".mp3"
                st.audio(selected_bgm_bytes)
    elif bgm_source == "Tải file nhạc lên":
        bgm_up = st.file_uploader("Chọn file (.mp3, .wav, .m4a)", type=["mp3", "wav", "m4a"], key="remix_bgm_up")
        if bgm_up is not None:
            selected_bgm_bytes = bgm_up.getvalue()
            selected_bgm_ext = Path(bgm_up.name).suffix or ".mp3"
            st.audio(selected_bgm_bytes)
            if st.button("💾 Lưu bài này vào thư mục bgm/ dùng lần sau"):
                saved = save_bgm_to_library(selected_bgm_bytes, bgm_up.name)
                st.success(f"Đã lưu: {saved.name}")
    elif bgm_source == "Tìm CC0 (Freesound API)":
        fc1, fc2, fc3 = st.columns([2, 2, 1])
        mood_pick = fc1.selectbox("Gợi ý mood review", list(BGM_MOOD_PRESETS.keys()))
        fs_query = fc2.text_input("Hoặc nhập từ khóa", value=BGM_MOOD_PRESETS[mood_pick])
        if fc3.button("🔍 Tìm nhạc", use_container_width=True):
            try:
                with st.spinner("Đang tìm nhạc CC0 trên Freesound..."):
                    st.session_state["fs_results"] = search_freesound_cc0(fs_query, fs_key, limit=8)
            except Exception as e:
                st.warning(str(e))
        fs_res = st.session_state.get("fs_results") or []
        if fs_res:
            chosen_tr = st.selectbox(
                "Chọn kết quả CC0",
                fs_res,
                format_func=lambda x: f"{x['name']} ({x['duration']}s) – {x['author']}",
            )
            fa1, fa2 = st.columns(2)
            if fa1.button("⬇️ Nạp & nghe thử bài này", use_container_width=True):
                try:
                    with st.spinner("Đang tải preview HQ..."):
                        st.session_state["fs_picked_bytes"] = download_bgm_bytes(chosen_tr["url"])
                        st.session_state["fs_picked_name"] = chosen_tr["name"]
                except Exception as e:
                    st.error(f"Lỗi tải nhạc: {e}")
            if st.session_state.get("fs_picked_bytes"):
                selected_bgm_bytes = st.session_state["fs_picked_bytes"]
                st.audio(selected_bgm_bytes, format="audio/mp3")
                if fa2.button("💾 Lưu vào thư mục bgm/", use_container_width=True):
                    sp = save_bgm_to_library(selected_bgm_bytes, st.session_state.get("fs_picked_name", "freesound"))
                    st.success(f"Đã lưu vào thư mục bgm/: {sp.name}")

with t_sub:
    burn_sub_chk = st.checkbox("Chèn sub mới lên video", value=True)
    sc1, sc2, sc3, sc4 = st.columns(4)
    pos_preset = sc1.selectbox("Vị trí sub nhanh", list(SUB_POS_PRESETS.keys()))
    preset_y = SUB_POS_PRESETS[pos_preset]
    sub_y_pct = int(sc2.slider("Tọa độ dọc Y (%)", 8, 92, 76 if preset_y < 0 else preset_y, 1))
    sub_align = sc3.selectbox("Căn lề chữ", ["Giữa", "Trái", "Phải"])
    sub_anim = sc4.selectbox("Hiệu ứng chữ", ["Tĩnh", "Hiện dần (Fade-in)", "Nhún nhẹ (Pop)"])

    sc5, sc6, sc7, sc8 = st.columns(4)
    sub_font_size = int(sc5.slider("Cỡ chữ sub", 20, 64, 36, 2))
    sub_max_w = int(sc6.slider("Độ rộng dòng (%)", 50, 94, 86, 2))
    sub_line_sp = float(sc7.slider("Giãn dòng", 1.05, 1.65, 1.28, 0.03))
    sub_stroke_w = int(sc8.slider("Độ dày viền chữ", 0, 6, 2, 1))

    sc9, sc10, sc11, sc12 = st.columns(4)
    sub_text_color = sc9.color_picker("Màu chữ", "#FFF59B")
    sub_stroke_color = sc10.color_picker("Màu viền", "#000000")
    sub_bg_color = sc11.color_picker("Màu hộp nền", "#0E0E12")
    sub_bg_op = int(sc12.slider("Độ mờ nền (%)", 0, 100, 72, 4))

    sc13, sc14, sc15, sc16 = st.columns(4)
    sub_bg_on = sc13.checkbox("Bật hộp nền sau sub", value=True)
    sub_bg_radius = int(sc14.slider("Bo góc nền", 0, 36, 16, 2))
    sub_bold = sc15.checkbox("Chữ in đậm", value=True)
    sub_upper = sc16.checkbox("VIẾT HOA HẾT", value=False)
    sub_shadow = st.checkbox("Đổ bóng chữ", value=True)

    sub_cfg = {
        "y_pct": sub_y_pct, "align": sub_align, "animation": sub_anim,
        "font_size": sub_font_size, "max_width_pct": sub_max_w, "line_spacing": sub_line_sp,
        "stroke_width": sub_stroke_w, "text_color": sub_text_color, "stroke_color": sub_stroke_color,
        "bg_enabled": sub_bg_on, "bg_color": sub_bg_color, "bg_opacity": sub_bg_op,
        "bg_radius": sub_bg_radius, "bold": sub_bold, "uppercase": sub_upper, "shadow": sub_shadow,
    }

with t_wm:
    wc1, wc2 = st.columns(2)
    wm_type = wc1.selectbox("Loại Watermark", ["Tắt", "Chữ (Text)", "Ảnh Logo"])
    wm_mode = wc2.selectbox("Kiểu vị trí / chuyển động", WM_MODES)

    wm_text, wm_logo_bytes, wm_font_sz, wm_color, wm_stroke, wm_logo_w = "", None, 26, "#FFFFFF", 1, 22
    if wm_type == "Chữ (Text)":
        wt1, wt2, wt3, wt4 = st.columns([2, 1, 1, 1])
        wm_text = wt1.text_input("Nội dung Watermark", value="@tenkenh_cua_ban")
        wm_font_sz = int(wt2.slider("Cỡ chữ WM", 14, 64, 26, 2))
        wm_color = wt3.color_picker("Màu WM", "#FFFFFF")
        wm_stroke = int(wt4.slider("Viền WM", 0, 4, 1, 1))
    elif wm_type == "Ảnh Logo":
        wl1, wl2 = st.columns([2, 1])
        wm_logo_up = wl1.file_uploader("Tải ảnh logo (.png nền trong suốt)", type=["png", "jpg", "jpeg", "webp"], key="remix_wm_logo")
        wm_logo_w = int(wl2.slider("Chiều rộng logo (% khung)", 8, 55, 22, 2))
        if wm_logo_up is not None:
            wm_logo_bytes = wm_logo_up.getvalue()

    wm1, wm2, wm3, wm4 = st.columns(4)
    wm_opacity = int(wm1.slider("Độ rõ Watermark (%)", 10, 100, 55, 5))
    wm_speed = float(wm2.slider("Tốc độ chạy", 0.3, 3.0, 1.0, 0.1))
    wm_angle = int(wm3.slider("Góc xoay (độ)", -45, 45, 0, 5))
    wm_margin = int(wm4.slider("Lề an toàn (px)", 8, 100, 24, 4))

    wm_x_pct, wm_y_pct = 50, 12
    if wm_mode in ("Tùy chỉnh (X%, Y%)", "Chạy ngang (Marquee)"):
        wx_c, wy_c = st.columns(2)
        if wm_mode == "Tùy chỉnh (X%, Y%)":
            wm_x_pct = int(wx_c.slider("Vị trí ngang X (%)", 0, 100, 50, 1))
        wm_y_pct = int(wy_c.slider("Vị trí dọc Y (%)", 0, 100, 12, 1))

    wm_cfg = {
        "type": wm_type, "mode": wm_mode, "text": wm_text, "logo_bytes": wm_logo_bytes,
        "font_size": wm_font_sz, "color": wm_color, "stroke_width": wm_stroke,
        "logo_width_pct": wm_logo_w, "opacity": wm_opacity, "speed": wm_speed,
        "angle": wm_angle, "margin": wm_margin, "x_pct": wm_x_pct, "y_pct": wm_y_pct,
    }

with t_vid:
    vi1, vi2 = st.columns(2)
    reframe_mode = vi1.selectbox("Khung hình 9:16", ["crop", "blur"], format_func=lambda x: "Tràn khung (Crop)" if x == "crop" else "Nền mờ (Blur)")
    fade_sec = float(vi2.slider("Chuyển cảnh mượt (giây)", 0.0, 0.6, 0.3, 0.05))
    b1, b2, b3, b4 = st.columns(4)
    shuffle_chk = b1.checkbox("Đảo thứ tự phân đoạn", value=True)
    mirror_chk = b2.checkbox("Lật gương nhẹ (Mirror)", value=True)
    grade_chk = b3.checkbox("Tự chỉnh màu mới", value=True)
    zoom_chk = b4.checkbox("Zoom chuyển động mượt", value=True)
    st.caption("Mẹo: Nếu chỉ muốn ghép sub/watermark vào video đã dựng sẵn (giữ nguyên hình), bỏ tick cả 4 ô trên và kéo Chuyển cảnh về 0.0.")

with st.expander("👁️ Xem trước bố cục Sub & Watermark (9:16) trước khi render", expanded=False):
    pv_t = st.slider("Kéo thử thời điểm (giây) để xem Watermark di chuyển", 0.0, 15.0, 2.0, 0.5)
    sample_sub = st.session_state.get("remix_sub_0") or "Ví dụ phụ đề mới hiển thị cực rõ trên khung dọc 9:16!"
    st.image(render_style_preview_png(sample_sub, sub_cfg=sub_cfg, wm_cfg=wm_cfg, burn_sub=burn_sub_chk, t_preview=pv_t), caption="Khung nét đứt mô phỏng vị trí nút TikTok/Reels", width=300)

st.markdown("---")
btn_col1, btn_col2 = st.columns([2, 1])
run_auto_all = btn_col1.button("🚀 Auto Remix Từ A→Z (Tự lấy sub → Chia phân cảnh → Xuất video luôn)", type="primary", use_container_width=True)
run_sub_only = btn_col2.button("✨ Chỉ tạo & xem trước Sub", type="secondary", use_container_width=True)


def _write_bgm_temp(work_dir: Path) -> Path | None:
    if not selected_bgm_bytes:
        return None
    bp = work_dir / f"bgm{selected_bgm_ext}"
    bp.write_bytes(selected_bgm_bytes)
    return bp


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
                    result = transcribe_and_rewrite_subs(aud_mp3, gem_key, style_pick, num_segs, extra_note)
                st.session_state["remix_ai_data"] = result
                subs_gen = result.get("subs") or []
                _sync_subs_to_state(subs_gen, num_segs)
                src_lbl = result.get("source", "")
                if src_lbl.startswith("Fallback"):
                    st.warning(f"Chưa gọi được Gemini API nên tạm dừng dựng video: {src_lbl}")
                else:
                    with st.spinner(f"2/2 Đã tạo sub bằng `{src_lbl}` — đang dựng video với sub, giọng đọc, BGM & watermark..."):
                        out_file = ROOT_DIR / "studio_all_in_one" / "output" / f"remix_ai_{int(time.time())}.mp4"
                        remix_videos_auto(
                            video_paths=v_paths, new_subs=subs_gen[:num_segs], out_mp4=out_file,
                            target_duration_sec=float(target_sec), num_segments=num_segs,
                            shuffle_segments=shuffle_chk, mirror_flip=mirror_chk, auto_grade=grade_chk,
                            zoom_effect=zoom_chk, reframe_mode=reframe_mode, fade_sec=fade_sec,
                            burn_sub=burn_sub_chk, enable_tts=tts_chk, voice_label=voice_pick,
                            speed_pct=speed_pct, pitch_hz=pitch_hz, sub_cfg=sub_cfg, wm_cfg=wm_cfg,
                            bgm_path=_write_bgm_temp(w), bgm_volume=bgm_vol, out_size=(720, 1280),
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
                result = transcribe_and_rewrite_subs(aud_mp3, gem_key, style_pick, num_segs, extra_note)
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

with st.expander("✏️ Xem / Sửa sub từng phân cảnh (đã tự điền sẵn) & Dựng lại video", expanded=bool(ai_data)):
    default_subs = (ai_data or {}).get("subs", [])
    edited_subs: list[str] = []
    cols_sub = st.columns(2)
    for i in range(num_segs):
        k = f"remix_sub_{i}"
        if k not in st.session_state:
            st.session_state[k] = default_subs[i].strip() if i < len(default_subs) else ""
        edited_subs.append(cols_sub[i % 2].text_input(f"Sub phân đoạn {i + 1}", key=k))

    if st.button("🎬 Dựng lại video theo sub & tùy biến hiện tại", use_container_width=True):
        if not uploaded_videos:
            st.error("Vui lòng tải lên ít nhất 1 video gốc ở trên.")
        else:
            try:
                final_subs = [(edited_subs[i].strip() or (default_subs[i].strip() if i < len(default_subs) else "")) for i in range(num_segs)]
                with st.spinner("Đang dựng lại video với sub, giọng đọc, BGM & watermark đã chỉnh..."):
                    with tempfile.TemporaryDirectory(prefix="remix_build_") as td:
                        w = Path(td)
                        v_paths = _save_uploaded_videos(uploaded_videos, w, prefix="src")
                        out_file = ROOT_DIR / "studio_all_in_one" / "output" / f"remix_ai_{int(time.time())}.mp4"
                        remix_videos_auto(
                            video_paths=v_paths, new_subs=final_subs, out_mp4=out_file,
                            target_duration_sec=float(target_sec), num_segments=num_segs,
                            shuffle_segments=shuffle_chk, mirror_flip=mirror_chk, auto_grade=grade_chk,
                            zoom_effect=zoom_chk, reframe_mode=reframe_mode, fade_sec=fade_sec,
                            burn_sub=burn_sub_chk, enable_tts=tts_chk, voice_label=voice_pick,
                            speed_pct=speed_pct, pitch_hz=pitch_hz, sub_cfg=sub_cfg, wm_cfg=wm_cfg,
                            bgm_path=_write_bgm_temp(w), bgm_volume=bgm_vol, out_size=(720, 1280),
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
    st.download_button("⬇️ Tải video mới (.mp4)", data=data_b, file_name=Path(last_mp4).name, mime="video/mp4", use_container_width=True)