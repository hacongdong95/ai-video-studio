import sys
from pathlib import Path

import requests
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
st.caption("Chỉ quản trị viên mới xem được trạng thái chi tiết và cập nhật key. Người dùng thường không bao giờ thấy key.")

if not admin_password_configured():
    st.error("Chưa thiết lập `ADMIN_PASSWORD` nên trang Admin đang tạm khóa để bảo vệ hệ thống.")
    st.markdown(
        """
**Cách bật trang Admin (làm 1 lần):**
1. Trên **Streamlit Cloud**, bấm **Manage app** → **Settings** → **Secrets**.
2. Dán thêm các dòng sau rồi bấm **Save**:
"""
    )
    st.code(
        'ADMIN_PASSWORD = "MatKhauManhCuaBan@2026"\nGEMINI_API_KEY = "AIza..."\nCOLAB_URL = "[https://xxxx.trycloudflare.com](https://xxxx.trycloudflare.com)"\nFREESOUND_API_KEY = ""',
        language="toml",
    )
    st.info("Nếu chạy trên máy Windows, tạo file `D:\\ai-video-studio\\.streamlit\\secrets.toml` (đã được thêm vào `.gitignore`).")
    st.stop()

if not st.session_state.get("is_studio_admin", False):
    with st.form("admin_login_form"):
        pw_in = st.text_input("Nhập mật khẩu Admin", type="password", placeholder="••••••••")
        if st.form_submit_button("🔓 Đăng nhập Admin", type="primary", use_container_width=True):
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
for key_name, label, _ in MANAGED_KEYS:
    cur_val = get_secret(key_name)
    badge = "✅" if cur_val else "⚠️"
    st.write(f"{badge} **{label}** (`{key_name}`): `{mask_secret(cur_val)}` — *Nguồn: {get_secret_source(key_name)}*")

st.markdown("---")
st.subheader("✏️ Cập nhật nhanh (áp dụng ngay cho mọi người dùng)")
st.caption("Để trống ô nào nếu muốn giữ nguyên. Key cũ không bao giờ bị đẩy lại lên trình duyệt.")

with st.form("admin_update_keys_form", clear_on_submit=True):
    new_vals: dict[str, str] = {}
    clear_list: list[str] = []
    for key_name, label, desc in MANAGED_KEYS:
        col_in, col_clr = st.columns([4, 1])
        new_vals[key_name] = col_in.text_input(
            label,
            value="",
            type="default" if key_name == "COLAB_URL" else "password",
            placeholder=f"Nhập mới để ghi đè ({desc})",
            key=f"adm_in_{key_name}",
        )
        if col_clr.checkbox("Xóa", key=f"adm_clr_{key_name}"):
            clear_list.append(key_name)
    if st.form_submit_button("💾 Lưu cấu hình ngay", type="primary", use_container_width=True):
        save_runtime_overrides(new_vals, clear_keys=clear_list)
        st.success("Đã lưu! Tất cả các trang đã áp dụng cấu hình mới.")
        st.rerun()

st.markdown("---")
st.subheader("🧪 Kiểm tra kết nối")
tc1, tc2, tc3, tc4 = st.columns(4)

if tc1.button("🔍 Gemini", use_container_width=True):
    gk = get_secret("GEMINI_API_KEY")
    if not gk:
        st.warning("Chưa có GEMINI_API_KEY.")
    else:
        try:
            r = requests.get(f"[https://generativelanguage.googleapis.com/v1beta/models?key=](https://generativelanguage.googleapis.com/v1beta/models?key=){gk}", timeout=15)
            if r.status_code == 200:
                st.success(f"Gemini OK ({len(r.json().get('models', []))} model)")
            else:
                st.error(f"HTTP {r.status_code}: {r.text[:150]}")
        except Exception as e:
            st.error(f"Lỗi: {e}")

if tc2.button("🔍 Colab GPU", use_container_width=True):
    cu = get_secret("COLAB_URL")
    if not cu:
        st.warning("Chưa có COLAB_URL.")
    else:
        ok, msg = check_colab_gpu(cu)
        (st.success if ok else st.error)(msg)

if tc3.button("🔍 Freesound", use_container_width=True):
    fk = get_secret("FREESOUND_API_KEY")
    if not fk:
        st.warning("Chưa có FREESOUND_API_KEY.")
    else:
        try:
            r = requests.get("[https://freesound.org/apiv2/search/text/](https://freesound.org/apiv2/search/text/)", params={"query": "lofi", "page_size": 1, "token": fk}, timeout=15)
            st.success("Freesound API OK!") if r.status_code == 200 else st.error(f"HTTP {r.status_code}")
        except Exception as e:
            st.error(f"Lỗi: {e}")

if tc4.button("♻️ Reset tạm", use_container_width=True):
    reset_runtime_overrides()
    st.info("Đã quay về dùng Streamlit Secrets gốc.")
    st.rerun()

with st.expander("📋 Xuất TOML để lưu vĩnh viễn (không mất khi reboot)", expanded=False):
    if st.checkbox("Tôi chắc chắn không ai nhìn màn hình — hiện TOML", value=False):
        st.code(build_secrets_toml_snippet(), language="toml")

# _AUTO_BACKUP_ADMIN_CFG_
try:
    import streamlit as _st_adm
    from studio_all_in_one.gdrive_sync import backup_configs_to_gdrive as _bcfg, restore_configs_from_gdrive as _rcfg2
    _st_adm.divider()
    _st_adm.subheader("☁️ Đồng bộ Cấu Hình Vĩnh Viễn (Google Drive Pro)")
    _c1, _c2 = _st_adm.columns(2)
    if _c1.button("💾 Sao lưu toàn bộ API & Fanpage lên Drive Pro", type="primary", use_container_width=True):
        _r = _bcfg()
        if _r.get("ok"):
            _st_adm.success(f"Đã sao lưu {_r.get('uploaded', 0)} file cấu hình lên Google Drive Pro! Sau này deploy lại sẽ tự khôi phục.")
        else:
            _st_adm.error(f"Lỗi sao lưu: {_r}")
    if _c2.button("🔄 Khôi phục cấu hình từ Drive Pro ngay", use_container_width=True):
        _r2 = _rcfg2(force=True)
        _st_adm.success(f"Đã khôi phục {_r2.get('restored', 0)} file cấu hình từ Drive Pro! Hãy tải lại trang (F5).")
except Exception:
    pass
