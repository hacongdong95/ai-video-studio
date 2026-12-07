import sys
from pathlib import Path

import requests
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from studio_all_in_one.admin_config import (
    MANAGED_KEYS,
    admin_password_configured,
    build_secrets_toml_snippet,
    get_secret,
    get_secret_source,
    mask_secret,
    reset_runtime_overrides,
    save_runtime_overrides,
    verify_admin_password,
)
from studio_all_in_one.mc_avatar_aio import check_colab_gpu

st.set_page_config(page_title="Admin – Cấu Hình API", page_icon="🔐", layout="centered")
st.title("🔐 Trang Admin – Quản Lý API Key & Colab GPU")
st.caption("Chỉ quản trị viên mới được phép xem trạng thái chi tiết và cập nhật API key. Người dùng thường không thể thấy key.")

if not admin_password_configured():
    st.error("Chưa thiết lập `ADMIN_PASSWORD` nên trang Admin đang tạm khóa để bảo vệ hệ thống.")
    st.markdown(
        """
**Cách bật trang Admin (làm 1 lần):**
1. Trên **Streamlit Cloud**, bấm **Manage app** (góc dưới phải) → **Settings** → **Secrets**.
2. Dán thêm dòng sau (thay bằng mật khẩu riêng của bạn) rồi bấm **Save**:
"""
    )
    st.code(
        'ADMIN_PASSWORD = "MatKhauManhCuaBan@2026"\nGEMINI_API_KEY = "AIza..."\nCOLAB_URL = "https://xxxx.trycloudflare.com"',
        language="toml",
    )
    st.info("Nếu chạy trên máy local Windows, tạo file `D:\\ai-video-studio\\.streamlit\\secrets.toml` với nội dung tương tự (file này đã được thêm vào `.gitignore`).")
    st.stop()

if not st.session_state.get("is_studio_admin", False):
    with st.form("admin_login_form"):
        pw_in = st.text_input("Nhập mật khẩu Admin", type="password", placeholder="••••••••")
        submitted = st.form_submit_button("🔓 Đăng nhập Admin", type="primary", use_container_width=True)
        if submitted:
            if verify_admin_password(pw_in):
                st.session_state["is_studio_admin"] = True
                st.rerun()
            else:
                st.error("Sai mật khẩu Admin.")
    st.stop()

top_c1, top_c2 = st.columns([3, 1])
top_c1.success("Đã đăng nhập với quyền Admin.")
if top_c2.button("🚪 Đăng xuất", use_container_width=True):
    st.session_state["is_studio_admin"] = False
    st.rerun()

st.subheader("📊 Trạng thái cấu hình hiện tại (đã che ký tự)")
for key_name, label, desc in MANAGED_KEYS:
    cur_val = get_secret(key_name)
    src = get_secret_source(key_name)
    badge = "✅" if cur_val else "⚠️"
    st.write(f"{badge} **{label}** (`{key_name}`): `{mask_secret(cur_val)}` — *Nguồn: {src}*")

st.markdown("---")
st.subheader("✏️ Cập nhật nhanh (áp dụng ngay cho mọi người dùng)")
st.caption("Để trống ô nào nếu muốn giữ nguyên giá trị cũ. Key cũ KHÔNG bao giờ bị đổ lại lên trình duyệt.")

with st.form("admin_update_keys_form", clear_on_submit=True):
    new_vals: dict[str, str] = {}
    clear_list: list[str] = []
    for key_name, label, desc in MANAGED_KEYS:
        col_in, col_clr = st.columns([4, 1])
        is_secret = key_name != "COLAB_URL"
        val_in = col_in.text_input(
            f"{label}",
            value="",
            type="password" if is_secret else "default",
            placeholder=f"Nhập mới để ghi đè ({desc})",
            key=f"adm_in_{key_name}",
        )
        new_vals[key_name] = val_in
        if col_clr.checkbox("Xóa", key=f"adm_clr_{key_name}", help=f"Xóa bản ghi tạm của {key_name}"):
            clear_list.append(key_name)

    save_btn = st.form_submit_button("💾 Lưu cấu hình ngay", type="primary", use_container_width=True)
    if save_btn:
        save_runtime_overrides(new_vals, clear_keys=clear_list)
        st.success("Đã lưu! Tất cả các trang đã dùng cấu hình mới ngay lập tức.")
        st.rerun()

st.markdown("---")
st.subheader("🧪 Kiểm tra kết nối")
tc1, tc2, tc3 = st.columns(3)

if tc1.button("🔍 Test Gemini API", use_container_width=True):
    gk = get_secret("GEMINI_API_KEY")
    if not gk:
        st.warning("Chưa có GEMINI_API_KEY.")
    else:
        try:
            r = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={gk}", timeout=15)
            if r.status_code == 200:
                cnt = len(r.json().get("models", []))
                st.success(f"Gemini API hợp lệ! ({cnt} model khả dụng)")
            else:
                st.error(f"Gemini API lỗi HTTP {r.status_code}: {r.text[:180]}")
        except Exception as e:
            st.error(f"Lỗi kết nối Gemini: {e}")

if tc2.button("🔍 Test Colab GPU", use_container_width=True):
    cu = get_secret("COLAB_URL")
    if not cu:
        st.warning("Chưa có COLAB_URL.")
    else:
        ok, msg = check_colab_gpu(cu)
        (st.success if ok else st.error)(msg)

if tc3.button("♻️ Reset về Secrets gốc", use_container_width=True):
    reset_runtime_overrides()
    st.info("Đã xóa các ghi đè tạm, quay về dùng Streamlit Secrets gốc.")
    st.rerun()

with st.expander("📋 Xuất file TOML để lưu vĩnh viễn (không mất khi reboot app)", expanded=False):
    st.caption("Streamlit Cloud sẽ reset file tạm sau mỗi lần Reboot/Deploy. Copy đoạn dưới dán vào Settings → Secrets nếu bạn muốn lưu vĩnh viễn.")
    if st.checkbox("Tôi chắc chắn không có ai nhìn màn hình — hiện TOML đầy đủ", value=False):
        st.code(build_secrets_toml_snippet(), language="toml")