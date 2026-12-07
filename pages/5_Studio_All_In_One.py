import sys
import tempfile
import time
from pathlib import Path

import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from studio_all_in_one.mc_avatar_aio import (
    ALL_IN_ONE_VOICES,
    check_colab_gpu,
    run_colab_avatar_job,
    synth_voice_mp3,
)
from studio_all_in_one.scene_editor_aio import (
    build_three_scenes_and_prompts,
    stitch_auto_15_20s,
)
from studio_all_in_one.vn_model_holder_aio import (
    TREND_MODEL_PROMPTS,
    cutout_product_bytes,
    generate_vn_model_holding_product,
)

st.set_page_config(page_title="Studio All-in-One", page_icon="⚡", layout="wide")
st.title("⚡ Studio All-in-One: Mẫu Việt Cầm SP • Phân Cảnh 15–20s • MC Ảo TTS")
st.caption("Tạo ảnh mẫu nữ Việt xinh xắn cầm sản phẩm bằng Gemini API + prompt trend, chia 3 phân cảnh & ghép clip 15–20s, và MC Ảo TTS + Colab GPU.")


def _resolve_key() -> str:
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
    st.subheader("🔑 Gemini API & Colab GPU")
    gem_key = st.text_input("Gemini API Key", value=_resolve_key(), type="password")
    if gem_key:
        st.session_state["GEMINI_API_KEY"] = gem_key

    colab_url = st.text_input("Link Colab GPU", value=default_colab, placeholder="[https://xxxx.trycloudflare.com](https://xxxx.trycloudflare.com)").strip().rstrip("/")
    if colab_url:
        st.session_state["colab_url"] = colab_url
        st.session_state["saved_colab_url"] = colab_url
    if st.button("🔍 Kiểm tra GPU", use_container_width=True):
        ok, msg = check_colab_gpu(colab_url)
        (st.success if ok else st.error)(msg)

tab_prod, tab_scenes, tab_mc = st.tabs([
    "1️⃣ Ảnh SP → Mẫu Nữ Việt Cầm SP",
    "2️⃣ 3 Phân Cảnh & Ghép Tự Động 15–20s",
    "3️⃣ MC Ảo AI (Nhập Chữ → TTS → Colab)",
])

with tab_prod:
    st.subheader("Đưa ảnh sản phẩm → Tự tạo ảnh người mẫu Việt Nam trẻ trung, xinh xắn cầm sản phẩm")
    p_up = st.file_uploader("Tải ảnh sản phẩm lên", type=["png", "jpg", "jpeg", "webp"], key="aio_prod_up")
    trend_pick = st.selectbox("Chọn prompt đang trend", list(TREND_MODEL_PROMPTS.keys()))
    st.code(TREND_MODEL_PROMPTS[trend_pick], language="text")

    c1, c2 = st.columns(2)
    outfit_in = c1.text_input("Trang phục mẫu nữ Việt", value="Áo thun/sơ mi trẻ trung, thanh lịch")
    scene_in = c2.text_input("Bối cảnh & ánh sáng", value="Không gian sáng đẹp, ánh sáng tự nhiên, rõ nét")
    pose_in = st.text_input("Tư thế cầm sản phẩm", value="Cô gái trẻ Việt Nam xinh xắn mỉm cười tươi, tay cầm sản phẩm gọn gàng trước ngực")

    if p_up is not None:
        st.image(p_up, caption="Ảnh sản phẩm gốc", width=260)
        if st.button("✨ Tạo ảnh mẫu nữ Việt Nam cầm sản phẩm", type="primary", use_container_width=True):
            with st.spinner("Đang tách nền sản phẩm và tạo ảnh mẫu nữ Việt Nam..."):
                res_bytes, used_src = generate_vn_model_holding_product(
                    product_bytes=p_up.getvalue(),
                    gemini_api_key=gem_key,
                    outfit_note=outfit_in,
                    scene_note=scene_in,
                    pose_note=pose_in,
                    aspect_ratio="9:16",
                    trend_preset=trend_pick,
                )
                cut_png = cutout_product_bytes(p_up.getvalue())
            st.session_state["aio_vn_model_img"] = res_bytes
            st.session_state["aio_vn_model_src"] = used_src
            st.session_state["aio_cutout_prod"] = cut_png

    if st.session_state.get("aio_vn_model_img"):
        st.image(
            st.session_state["aio_vn_model_img"],
            caption=f"Kết quả ({st.session_state.get('aio_vn_model_src', '')})",
            width=360,
        )
        st.download_button(
            "⬇️ Tải ảnh mẫu cầm sản phẩm",
            data=st.session_state["aio_vn_model_img"],
            file_name="vn_model_holding_product.jpg",
            mime="image/jpeg",
        )

with tab_scenes:
    st.subheader("Trợ lý 3 phân cảnh cho Flow & Tự động dựng 1 video 15–20s")
    prod_title = st.text_input("Tên sản phẩm / Chủ đề", placeholder="Ví dụ: Máy xay mini cầm tay")
    action_desc = st.text_input("Mô tả hành động nhân vật cầm sản phẩm", value="Cô gái trẻ Việt Nam xinh xắn cầm sản phẩm, giới thiệu và thao tác tự nhiên")
    style_desc = st.text_input("Phong cách quay & ánh sáng", value="Ánh sáng tự nhiên, chuyển động mượt, khung dọc 9:16, không chữ nổi")

    if st.button("📝 Tạo 3 phân cảnh & 3 prompt cho Flow", use_container_width=True):
        st.session_state["aio_3_scenes"] = build_three_scenes_and_prompts(
            product_name=prod_title or "sản phẩm",
            action_goal=action_desc,
            visual_style=style_desc,
            gemini_api_key=gem_key,
        )

    for sc in st.session_state.get("aio_3_scenes", []):
        with st.container(border=True):
            st.markdown(f"**{sc.get('title', 'Phân cảnh')}**")
            if sc.get("voice"):
                st.write(f"Lời thoại: *{sc['voice']}*")
            st.code(sc.get("prompt", ""), language="text")

    st.markdown("---")
    st.markdown("### Tải lên 3 video phân cảnh → Tự động ghép thành 1 video 15–20s")
    vc1, vc2, vc3 = st.columns(3)
    v1 = vc1.file_uploader("Video Cảnh 1", type=["mp4", "mov", "webm"], key="aio_v1")
    v2 = vc2.file_uploader("Video Cảnh 2", type=["mp4", "mov", "webm"], key="aio_v2")
    v3 = vc3.file_uploader("Video Cảnh 3", type=["mp4", "mov", "webm"], key="aio_v3")

    col_d, col_r, col_g = st.columns(3)
    target_len = col_d.slider("Thời lượng mục tiêu (giây)", 15, 20, 18, 1)
    reframe_mode = col_r.selectbox("Canh khung 9:16", ["crop", "blur"], format_func=lambda x: "Tràn khung (Crop)" if x == "crop" else "Nền mờ (Blur)")
    auto_grade = col_g.checkbox("Tự cân bằng sáng & màu", value=True)

    enable_voice = st.checkbox("Tự tạo giọng đọc Edge TTS lồng vào clip 15–20s", value=False)
    voice_pick = st.selectbox("Giọng đọc", list(ALL_IN_ONE_VOICES.keys()), key="aio_sc_voice")
    default_script = " ".join(str(s.get("voice", "")).strip() for s in st.session_state.get("aio_3_scenes", []) if s.get("voice"))
    script_for_18s = st.text_area("Lời thoại lồng vào clip", value=default_script, height=80)

    if st.button("🚀 Tự động dựng video hoàn chỉnh (15–20s)", type="primary", use_container_width=True):
        clips = [u for u in (v1, v2, v3) if u is not None]
        if len(clips) < 2:
            st.error("Hãy tải lên ít nhất 2–3 video phân cảnh.")
        else:
            try:
                with st.spinner("Đang tự động cắt ghép, phối chuyển cảnh và xuất video..."):
                    with tempfile.TemporaryDirectory(prefix="aio_stitch_") as td:
                        w = Path(td)
                        c_paths = []
                        for i, up_c in enumerate(clips, start=1):
                            cp = w / f"c_{i}{Path(up_c.name).suffix or '.mp4'}"
                            cp.write_bytes(up_c.getvalue())
                            c_paths.append(cp)
                        out_p = ROOT_DIR / "studio_all_in_one" / "output" / f"final_18s_{int(time.time())}.mp4"
                        stitch_auto_15_20s(
                            clip_paths=c_paths,
                            out_mp4=out_p,
                            target_sec=float(target_len),
                            out_size=(720, 1280),
                            fade_sec=0.35,
                            reframe_mode=reframe_mode,
                            auto_grade=auto_grade,
                            voice_text=script_for_18s if enable_voice else "",
                            voice_label=voice_pick,
                        )
                st.session_state["aio_stitched_mp4"] = str(out_p)
                st.success(f"Đã dựng xong video tại: {out_p}")
            except Exception as e:
                st.error(f"Lỗi dựng video: {e}")

    st_mp4 = st.session_state.get("aio_stitched_mp4")
    if st_mp4 and Path(st_mp4).exists():
        b_mp4 = Path(st_mp4).read_bytes()
        st.video(b_mp4)
        st.download_button("⬇️ Tải video 15–20s", data=b_mp4, file_name=Path(st_mp4).name, mime="video/mp4", use_container_width=True)

with tab_mc:
    st.subheader("MC Ảo AI: Nhập chữ → Tự tạo giọng đọc TTS → Dựng lip-sync qua Colab GPU")
    use_gen_model = st.checkbox(
        "Dùng ảnh mẫu nữ Việt cầm sản phẩm vừa tạo ở Tab 1",
        value=bool(st.session_state.get("aio_vn_model_img")),
        disabled=not bool(st.session_state.get("aio_vn_model_img")),
    )
    mc_img_up = st.file_uploader("Hoặc tải ảnh nhân vật lên", type=["png", "jpg", "jpeg", "webp"], key="aio_mc_img")
    mc_img_bytes = st.session_state.get("aio_vn_model_img") if use_gen_model else (mc_img_up.getvalue() if mc_img_up else None)

    mc_text = st.text_area("Lời thoại cho MC Ảo đọc", height=100, placeholder="Nhập câu thoại ngắn 4–8 giây để test nhanh...")
    m1, m2, m3 = st.columns(3)
    mc_voice = m1.selectbox("Giọng đọc TTS", list(ALL_IN_ONE_VOICES.keys()), key="aio_mc_voice")
    mc_steps = m2.slider("Steps khử nhiễu", 6, 20, 12, 2)
    mc_max_s = m3.slider("Giới hạn giây test", 4, 15, 8, 1)

    if st.button("🎙️ Tạo giọng đọc từ chữ", use_container_width=True):
        try:
            mp3_b = synth_voice_mp3(mc_text, voice_label=mc_voice)
            st.session_state["aio_mc_audio"] = mp3_b
            st.audio(mp3_b, format="audio/mp3")
            st.success("Đã tạo xong giọng đọc!")
        except Exception as e:
            st.error(f"Lỗi tạo giọng đọc: {e}")

    if st.session_state.get("aio_mc_audio"):
        st.audio(st.session_state["aio_mc_audio"], format="audio/mp3")

    if st.button("🚀 Dựng video MC Ảo qua Colab GPU", type="primary", use_container_width=True):
        if not colab_url:
            st.error("Hãy nhập link Colab GPU ở thanh bên trái.")
        elif not mc_img_bytes:
            st.error("Hãy chọn ảnh mẫu nữ Việt ở Tab 1 hoặc tải ảnh lên.")
        else:
            aud_b = st.session_state.get("aio_mc_audio")
            if not aud_b and mc_text.strip():
                aud_b = synth_voice_mp3(mc_text, voice_label=mc_voice)
                st.session_state["aio_mc_audio"] = aud_b
            if not aud_b:
                st.error("Hãy nhập lời thoại hoặc tạo giọng đọc trước.")
            else:
                box = st.empty()
                try:
                    with tempfile.TemporaryDirectory(prefix="aio_mc_run_") as td:
                        w = Path(td)
                        ip = w / "mc.jpg"
                        ap = w / "mc.mp3"
                        ip.write_bytes(mc_img_bytes)
                        ap.write_bytes(aud_b)
                        out_mc = ROOT_DIR / "studio_all_in_one" / "output" / f"mc_aio_{int(time.time())}.mp4"
                        run_colab_avatar_job(
                            image_path=ip,
                            audio_path=ap,
                            out_mp4=out_mc,
                            colab_url=colab_url,
                            steps=mc_steps,
                            max_duration=float(mc_max_s),
                            status_cb=lambda msg: box.info(msg),
                        )
                    st.session_state["aio_mc_video"] = str(out_mc)
                    box.success(f"Hoàn tất! Đã lưu tại: {out_mc}")
                except Exception as e:
                    box.error(f"Lỗi: {e}")

    mc_vid_p = st.session_state.get("aio_mc_video")
    if mc_vid_p and Path(mc_vid_p).exists():
        vb = Path(mc_vid_p).read_bytes()
        st.video(vb)
        st.download_button("⬇️ Tải video MC Ảo", data=vb, file_name=Path(mc_vid_p).name, mime="video/mp4", use_container_width=True)