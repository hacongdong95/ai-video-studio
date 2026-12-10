import sys
import time
from pathlib import Path

import streamlit as st
# _HYDRATE_SECRETS_HOOK_
try:
    from studio_all_in_one.github_config_sync import hydrate_from_st_secrets as _hsec
    _hsec()
except Exception:
    pass
# _AUTO_RESTORE_GDRIVE_CFG_
try:
    import streamlit as _st_cfg
    if not _st_cfg.session_state.get("_gdrive_cfg_restored_once"):
        from studio_all_in_one.github_config_sync import restore_configs_from_local_repo_file as _rgh
        _rgh(force=False)
        from studio_all_in_one.gdrive_sync import restore_configs_from_gdrive as _rcfg
        _rcfg(force=False)
        _st_cfg.session_state["_gdrive_cfg_restored_once"] = True
except Exception:
    pass

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.tryon_engine import (
    FRAMING_PRESETS,
    SCENE_PRESETS,
    generate_virtual_tryon,
    resolve_gemini_api_key,
)

st.set_page_config(page_title="Thử Đồ AI - Giữ Nguyên Mặt & Dáng", page_icon="👗", layout="wide")

st.title("👗 Studio Thử Đồ AI (Kéo - Thả)")
st.caption("Giữ nguyên 100% khuôn mặt & vóc dáng người mẫu gốc — chỉ thay quần áo & bối cảnh mỗi ngày để làm Facebook Reels.")

# Tự động lấy Gemini API Key có sẵn trong hệ thống
auto_key = resolve_gemini_api_key(st)
with st.sidebar:
    st.subheader("🔑 Kết nối Gemini API")
    if auto_key:
        st.success("Đã tự động nhận Gemini API Key từ hệ thống.")
        api_key = auto_key
    else:
        api_key = st.text_input("Nhập Gemini API Key", type="password", placeholder="AIza...")
        st.info("Mẹo: Lưu GEMINI_API_KEY vào Streamlit Secrets để tự động nhận lần sau.")

col1, col2 = st.columns(2)
with col1:
    st.markdown("### 1. Kéo thả Ảnh Người Mẫu Gốc")
    model_file = st.file_uploader(
        "Tải Mau_Goc.png (rõ mặt, dáng chuẩn)",
        type=["png", "jpg", "jpeg", "webp"],
        key="tryon_model_uploader",
    )
    if model_file:
        st.image(model_file, caption="Người mẫu gốc", use_container_width=True)

with col2:
    st.markdown("### 2. Kéo thả Ảnh Quần Áo / Sản Phẩm")
    garment_file = st.file_uploader(
        "Tải ảnh váy/áo cần mặc (từ Shopee, TikTok Shop...)",
        type=["png", "jpg", "jpeg", "webp"],
        key="tryon_garment_uploader",
    )
    if garment_file:
        st.image(garment_file, caption="Trang phục sản phẩm", use_container_width=True)

st.markdown("---")
opt1, opt2, opt3 = st.columns([2, 2, 1])
with opt1:
    scene_label = st.selectbox("Bối cảnh chụp", list(SCENE_PRESETS.keys()), index=1)
with opt2:
    framing_label = st.selectbox("Khung hình", list(FRAMING_PRESETS.keys()), index=0)
with opt3:
    aspect_ratio = st.selectbox("Tỷ lệ khung", ["9:16", "3:4", "1:1"], index=0)

extra_note = st.text_input(
    "Ghi chú thêm (không bắt buộc)",
    placeholder="Ví dụ: tóc xõa nhẹ, mỉm cười tươi, ánh nắng chiều...",
)

run_btn = st.button("✨ Mặc thử đồ ngay", type="primary", use_container_width=True)

if run_btn:
    if not model_file or not garment_file:
        st.warning("Vui lòng kéo thả đủ cả **Ảnh Người Mẫu Gốc** và **Ảnh Quần Áo** trước khi bấm tạo.")
    elif not api_key:
        st.error("Chưa có Gemini API Key. Hãy kiểm tra lại cột bên trái.")
    else:
        with st.spinner("AI đang giữ nguyên khuôn mặt & mặc trang phục mới (~10–20 giây)..."):
            try:
                out_bytes, used_model = generate_virtual_tryon(
                    model_bytes=model_file.getvalue(),
                    garment_bytes=garment_file.getvalue(),
                    api_key=api_key,
                    scene_label=scene_label,
                    framing_label=framing_label,
                    extra_note=extra_note,
                    aspect_ratio=aspect_ratio,
                )
                st.session_state["tryon_result_bytes"] = out_bytes
                st.session_state["tryon_result_model"] = used_model
                st.session_state["tryon_result_name"] = f"tryon_{int(time.time())}.png"
            except Exception as e:
                st.error(str(e))

if st.session_state.get("tryon_result_bytes"):
    st.markdown("---")
    st.subheader("🎉 Kết quả sau khi thay đồ")
    res_col1, res_col2 = st.columns([1.2, 1])
    with res_col1:
        st.image(
            st.session_state["tryon_result_bytes"],
            caption=f"Đã tạo bằng {st.session_state.get('tryon_result_model', 'Gemini Image')}",
            use_container_width=True,
        )
    with res_col2:
        st.download_button(
            label="📥 Tải ảnh về máy (cho vào Bước 3 làm Reels)",
            data=st.session_state["tryon_result_bytes"],
            file_name=st.session_state.get("tryon_result_name", "tryon_out.png"),
            mime="image/png",
            type="primary",
            use_container_width=True,
        )
        st.info(
            "Mẹo nhanh: Lưu ảnh tải về vào thư mục `D:\\Kenh_AI_Reels\\02_Anh_Thay_Do`, "
            "sau đó chuyển lại trang **App chính** ở menu bên trái → **Tab 3 (MC Ảo AI)** để kéo thả tạo video Reels."
        )
