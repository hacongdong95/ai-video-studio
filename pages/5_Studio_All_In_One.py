import sys
import tempfile
import time
from pathlib import Path

import streamlit as st
from studio_all_in_one.bg_worker import run_with_smooth_progress

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from studio_all_in_one.admin_config import get_secret
from studio_all_in_one.mc_avatar_aio import (
    ALL_IN_ONE_VOICES,
    check_colab_gpu,
    run_colab_avatar_job,
    synth_voice_mp3,
)
from studio_all_in_one.scene_editor_aio import (
    generate_scenes_sub_and_caption,
    stitch_three_videos_with_sub_and_tts,
)
from studio_all_in_one.vn_model_holder_aio import (
    TREND_MODEL_PROMPTS,
    generate_vn_model_holding_product,
)

st.set_page_config(page_title="Studio All-in-One", page_icon="⚡", layout="wide")
st.title("⚡ Studio All-in-One: Mẫu Việt Cầm SP • Sub & Prompt Flow • Auto Ghép Video")
st.caption("1 ảnh sản phẩm → Tạo ảnh mẫu nữ Việt cầm SP + 3 prompt Flow + Sub tự động + Caption tự động → Tải 3 video Flow → Auto ghép sub & giọng đọc theo số giây tự chọn.")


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


default_colab = (
    st.session_state.get("colab_url")
    or st.session_state.get("gpu_url")
    or st.session_state.get("saved_colab_url")
    or ""
)

with st.sidebar:
    st.subheader("⚙️ Trạng thái hệ thống")
    _srv_gem = get_secret("GEMINI_API_KEY")
    _srv_colab = get_secret("COLAB_URL")
    st.write("✅ **Gemini AI:** Sẵn sàng" if _srv_gem else "⚠️ **Gemini AI:** Chưa cấu hình")
    st.write("✅ **Colab GPU:** Đã kết nối" if _srv_colab else "⚠️ **Colab GPU:** Chưa cấu hình")
    if _srv_colab and st.button("🔍 Kiểm tra GPU", use_container_width=True):
        ok, msg = check_colab_gpu(_srv_colab)
        (st.success if ok else st.error)(msg)
    st.caption("Admin cập nhật key tại **9 Admin Cau Hinh**.")
    with st.expander("Dùng key cá nhân (tuỳ chọn)", expanded=False):
        _user_gem = st.text_input("Gemini API Key riêng", value="", type="password", key="p5_user_gem").strip()
        _user_colab = st.text_input("Link Colab riêng", value="", key="p5_user_colab").strip().rstrip("/")
    gem_key = _user_gem or _srv_gem
    colab_url = _user_colab or _srv_colab

tab1, tab2, tab3 = st.tabs([
    "1️⃣ Ảnh SP → Mẫu Nữ Việt & 3 Prompt Flow + Sub/Caption",
    "2️⃣ Auto Ghép 3 Video Flow + Sub & Giọng Đọc",
    "3️⃣ MC Ảo AI (TTS + Colab GPU)",
])

with tab1:
    st.subheader("Bước 1: Đưa 1 ảnh sản phẩm → Tạo mẫu nữ Việt cầm SP + 3 prompt Flow + Sub & Caption tự động")
    prod_img = st.file_uploader("Tải 1 ảnh sản phẩm lên", type=["png", "jpg", "jpeg", "webp"], key="aio_1_prod")
    c_a, c_b = st.columns(2)
    prod_name = c_a.text_input("Tên sản phẩm", placeholder="Ví dụ: Bình giữ nhiệt / Kem chống nắng / Tai nghe")
    custom_sec_plan = c_b.number_input("Số giây video mong muốn (tự chọn)", min_value=8, max_value=60, value=18, step=1)

    trend_pick = st.selectbox("Phong cách mẫu nữ Việt đang trend", list(TREND_MODEL_PROMPTS.keys()))
    outfit_in = st.text_input("Trang phục & bối cảnh", value="Áo trẻ trung xinh xắn, ánh sáng tự nhiên sáng đẹp, khung dọc 9:16")

    if st.button("✨ Tạo Ảnh Mẫu Cầm SP + 3 Prompt Flow + Sub & Caption", type="primary", use_container_width=True):
        if prod_img is None and not prod_name.strip():
            st.warning("Hãy tải 1 ảnh sản phẩm hoặc nhập tên sản phẩm trước.")
        else:
            if prod_img is not None:
                with st.spinner("Đang tạo ảnh người mẫu Việt Nam trẻ trung, xinh xắn cầm sản phẩm..."):
                    img_out, src_used = generate_vn_model_holding_product(
                        product_bytes=prod_img.getvalue(),
                        gemini_api_key=gem_key,
                        outfit_note=outfit_in,
                        scene_note=outfit_in,
                        pose_note="Cô gái trẻ Việt Nam xinh xắn mỉm cười tươi, tay cầm sản phẩm gọn gàng trước ngực",
                        aspect_ratio="9:16",
                        trend_preset=trend_pick,
                    )
                st.session_state["aio_model_img"] = img_out
                st.session_state["aio_model_src"] = src_used

            plan = run_with_smooth_progress(generate_scenes_sub_and_caption, product_name=prod_name.strip() or "sản phẩm trên ảnh", target_seconds=int(custom_sec_plan), style_note=outfit_in, gemini_api_key=gem_key, label="Đang dùng Gemini sinh 3 phân cảnh, prompt Flow, sub từng cảnh & caption tự động...", est_sec=28.0)
            st.session_state["aio_plan_data"] = plan

    if st.session_state.get("aio_model_img"):
        st.image(st.session_state["aio_model_img"], caption=f"Ảnh mẫu cầm SP ({st.session_state.get('aio_model_src', '')})", width=340)
        st.download_button("⬇️ Tải ảnh mẫu cầm SP", data=st.session_state["aio_model_img"], file_name="vn_model_product.jpg", mime="image/jpeg")

    plan_data = st.session_state.get("aio_plan_data")
    if plan_data:
        st.markdown("### 📌 Caption tự động (copy đăng ngay)")
        st.code(plan_data.get("caption", ""), language="text")

        st.markdown("### 🎬 3 Phân Cảnh, Prompt Flow & Sub Từng Cảnh")
        for idx, sc in enumerate(plan_data.get("scenes", [])):
            with st.container(border=True):
                st.markdown(f"**{sc.get('title', f'Cảnh {idx+1}')}**")
                sub_val = st.text_input(f"Sub / Lời thoại Cảnh {idx+1}", value=sc.get("sub", ""), key=f"sub_edit_{idx}")
                sc["sub"] = sub_val
                st.caption("Prompt để copy dán vào Flow:")
                st.code(sc.get("prompt", ""), language="text")

with tab2:
    st.subheader("Bước 2: Tải lên 3 video từ Flow → Tự ghép mượt + Sub từng cảnh + Giọng đọc TTS")
    v1, v2, v3 = st.columns(3)
    uv1 = v1.file_uploader("Video Cảnh 1 (Flow)", type=["mp4", "mov", "webm"], key="f_v1")
    uv2 = v2.file_uploader("Video Cảnh 2 (Flow)", type=["mp4", "mov", "webm"], key="f_v2")
    uv3 = v3.file_uploader("Video Cảnh 3 (Flow)", type=["mp4", "mov", "webm"], key="f_v3")

    cur_scenes = (st.session_state.get("aio_plan_data") or {}).get("scenes", [])
    s1_in = v1.text_input("Sub Cảnh 1", value=cur_scenes[0].get("sub", "") if len(cur_scenes) > 0 else "", key="s_in_1")
    s2_in = v2.text_input("Sub Cảnh 2", value=cur_scenes[1].get("sub", "") if len(cur_scenes) > 1 else "", key="s_in_2")
    s3_in = v3.text_input("Sub Cảnh 3", value=cur_scenes[2].get("sub", "") if len(cur_scenes) > 2 else "", key="s_in_3")

    o1, o2, o3, o4 = st.columns(4)
    video_sec = o1.number_input("Tổng số giây video (tự chọn)", min_value=8, max_value=60, value=int(custom_sec_plan), step=1)
    voice_pick = o2.selectbox("Giọng đọc TTS có sẵn", list(ALL_IN_ONE_VOICES.keys()))
    reframe_pick = o3.selectbox("Khung hình", ["crop", "blur"], format_func=lambda x: "Tràn khung (Crop)" if x == "crop" else "Nền mờ (Blur)")
    burn_sub_chk = o4.checkbox("Chèn sub lên video", value=True)

    tts_chk = st.checkbox("Tạo & lồng âm thanh giọng đọc từ sub", value=True)

    if st.button("🚀 Tự Động Ghép 3 Video + Sub + Giọng Đọc", type="primary", use_container_width=True):
        clips_up = [u for u in (uv1, uv2, uv3) if u is not None]
        if len(clips_up) < 2:
            st.error("Vui lòng tải lên ít nhất 2–3 video phân cảnh từ Flow.")
        else:
            try:
                with st.spinner("Đang tự động ghép video, chèn sub và tạo giọng đọc..."):
                    with tempfile.TemporaryDirectory(prefix="auto_flow_stitch_") as td:
                        w = Path(td)
                        c_paths = []
                        for i, up in enumerate(clips_up, start=1):
                            cp = w / f"clip_{i}{Path(up.name).suffix or '.mp4'}"
                            cp.write_bytes(up.getvalue())
                            c_paths.append(cp)

                        sub_list = [x for x in (s1_in, s2_in, s3_in)][: len(c_paths)]
                        out_file = ROOT_DIR / "studio_all_in_one" / "output" / f"flow_auto_{int(time.time())}.mp4"
                        stitch_three_videos_with_sub_and_tts(
                            clip_paths=c_paths,
                            scene_subs=sub_list,
                            out_mp4=out_file,
                            custom_duration_sec=float(video_sec),
                            out_size=(720, 1280),
                            fade_sec=0.35,
                            reframe_mode=reframe_pick,
                            auto_grade=True,
                            burn_sub=burn_sub_chk,
                            enable_tts=tts_chk,
                            voice_label=voice_pick,
                        )
                st.session_state["aio_final_flow_video"] = str(out_file)
                st.success(f"Đã dựng xong video hoàn chỉnh ({video_sec}s)!")
            except Exception as e:
                st.error(f"Lỗi dựng video: {e}")

    final_p = st.session_state.get("aio_final_flow_video")
    if final_p and Path(final_p).exists():
        v_bytes = Path(final_p).read_bytes()
        # _AUTO_SYNC_TO_TAB8_
        try:
            from studio_all_in_one.shopee_video_scheduler import auto_register_exported_video as _reg_tab8
            _t8_cand = (v_bytes)
            if isinstance(_t8_cand, (str, Path)) and Path(str(_t8_cand)).suffix.lower() in {'.mp4', '.mov', '.mkv', '.webm'}:
                _t8_title = str(st.session_state.get('rmx_hook_title') or st.session_state.get('fb7_hook_title') or st.session_state.get('hook_title') or st.session_state.get('video_title') or '').strip()
                _t8_cap = str(st.session_state.get('rmx_caption') or st.session_state.get('fb7_caption') or st.session_state.get('fb7_post_caption') or st.session_state.get('post_caption') or st.session_state.get('caption_text') or st.session_state.get('script_input') or '').strip()
                _t8_prod = str(st.session_state.get('rmx_product_name') or st.session_state.get('fb7_product_name') or st.session_state.get('product_name') or st.session_state.get('affiliate_product') or '').strip()
                _reg_tab8(_t8_cand, title=_t8_title, caption=_t8_cap, product_ref=_t8_prod, source_tab='Tab 5: Studio All-In-One')
        except Exception:
            pass
        st.video(v_bytes)
        st.download_button("⬇️ Tải video hoàn chỉnh (.mp4)", data=v_bytes, file_name=Path(final_p).name, mime="video/mp4", use_container_width=True)
        if st.session_state.get("aio_plan_data", {}).get("caption"):
            st.markdown("**Caption gợi ý kèm theo:**")
            st.code(st.session_state["aio_plan_data"]["caption"], language="text")

with tab3:
    st.subheader("MC Ảo AI: Nhập chữ → Tự tạo giọng đọc TTS → Dựng lip-sync qua Colab GPU")
    use_m1 = st.checkbox("Dùng ảnh mẫu nữ Việt vừa tạo ở Bước 1", value=bool(st.session_state.get("aio_model_img")), disabled=not bool(st.session_state.get("aio_model_img")))
    up_mc = st.file_uploader("Hoặc tải ảnh nhân vật lên", type=["png", "jpg", "jpeg", "webp"], key="mc_up_img")
    mc_img = st.session_state.get("aio_model_img") if use_m1 else (up_mc.getvalue() if up_mc else None)

    mc_txt = st.text_area("Lời thoại cho MC Ảo", height=90, placeholder="Nhập câu thoại ngắn để test...")
    c_v, c_s, c_d = st.columns(3)
    mc_v = c_v.selectbox("Giọng đọc TTS", list(ALL_IN_ONE_VOICES.keys()), key="mc_v_sel")
    mc_st = c_s.slider("Steps", 6, 20, 12, 2)
    mc_dur = c_d.slider("Số giây test", 4, 15, 8, 1)

    if st.button("🚀 Dựng video MC Ảo qua Colab GPU", type="primary", use_container_width=True):
        if not colab_url:
            st.error("Hãy nhập Link Colab GPU ở thanh bên trái.")
        elif not mc_img:
            st.error("Hãy tạo ảnh mẫu ở Bước 1 hoặc tải ảnh lên.")
        elif not mc_txt.strip():
            st.error("Hãy nhập lời thoại trước.")
        else:
            box = st.empty()
            try:
                mp3_b = synth_voice_mp3(mc_txt.strip(), voice_label=mc_v)
                with tempfile.TemporaryDirectory(prefix="mc_run_") as td:
                    w = Path(td)
                    ip = w / "m.jpg"
                    ap = w / "m.mp3"
                    ip.write_bytes(mc_img)
                    ap.write_bytes(mp3_b)
                    out_mc = ROOT_DIR / "studio_all_in_one" / "output" / f"mc_vid_{int(time.time())}.mp4"
                    run_colab_avatar_job(
                        image_path=ip,
                        audio_path=ap,
                        out_mp4=out_mc,
                        colab_url=colab_url,
                        steps=mc_st,
                        max_duration=float(mc_dur),
                        status_cb=lambda msg: box.info(msg),
                    )
                st.session_state["aio_mc_out"] = str(out_mc)
                box.success("Đã dựng xong video MC Ảo!")
            except Exception as e:
                box.error(f"Lỗi: {e}")

    mc_out_p = st.session_state.get("aio_mc_out")
    if mc_out_p and Path(mc_out_p).exists():
        mb = Path(mc_out_p).read_bytes()
        # _AUTO_SYNC_TO_TAB8_
        try:
            from studio_all_in_one.shopee_video_scheduler import auto_register_exported_video as _reg_tab8
            _t8_cand = (mb)
            if isinstance(_t8_cand, (str, Path)) and Path(str(_t8_cand)).suffix.lower() in {'.mp4', '.mov', '.mkv', '.webm'}:
                _t8_title = str(st.session_state.get('rmx_hook_title') or st.session_state.get('fb7_hook_title') or st.session_state.get('hook_title') or st.session_state.get('video_title') or '').strip()
                _t8_cap = str(st.session_state.get('rmx_caption') or st.session_state.get('fb7_caption') or st.session_state.get('fb7_post_caption') or st.session_state.get('post_caption') or st.session_state.get('caption_text') or st.session_state.get('script_input') or '').strip()
                _t8_prod = str(st.session_state.get('rmx_product_name') or st.session_state.get('fb7_product_name') or st.session_state.get('product_name') or st.session_state.get('affiliate_product') or '').strip()
                _reg_tab8(_t8_cand, title=_t8_title, caption=_t8_cap, product_ref=_t8_prod, source_tab='Tab 5: Studio All-In-One')
        except Exception:
            pass
        st.video(mb)
        st.download_button("⬇️ Tải video MC Ảo", data=mb, file_name=Path(mc_out_p).name, mime="video/mp4", use_container_width=True)
