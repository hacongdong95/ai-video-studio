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

st.set_page_config(page_title="Quản Lý & Tắt GPU Colab", page_icon="⚡", layout="centered")
st.title("⚡ Quản Lý & Tắt GPU Colab Từ Xa")
st.caption("Tắt hẳn phiên GPU Colab chỉ với 1 nút bấm để không bị trừ giờ miễn phí khi làm xong.")

default_url = (
    st.session_state.get("colab_url")
    or st.session_state.get("gpu_url")
    or st.session_state.get("saved_colab_url")
    or ""
)

colab_url = st.text_input(
    "Link Colab GPU hiện tại",
    value=default_url,
    placeholder="https://xxxx.trycloudflare.com hoặc https://xxxx.serveousercontent.com",
).strip().rstrip("/")

if colab_url:
    st.session_state["saved_colab_url"] = colab_url

c1, c2 = st.columns(2)
with c1:
    if st.button("🔍 Kiểm tra trạng thái GPU", use_container_width=True):
        if not colab_url:
            st.warning("Hãy dán link Colab vào ô trên trước.")
        else:
            try:
                r = requests.get(f"{colab_url}/idle_info", timeout=10)
                if r.status_code == 200:
                    data = r.json()
                    if data.get("busy"):
                        st.info("🟢 GPU đang bận dựng video (chưa nên tắt).")
                    else:
                        mins = data.get("idle_seconds", 0) // 60
                        secs = data.get("idle_seconds", 0) % 60
                        st.success(f"🟢 GPU đang bật và rảnh ({mins} phút {secs} giây). Có thể tắt ngay!")
                else:
                    st.warning(f"Không kiểm tra được (HTTP {r.status_code}). Có thể GPU đã tắt rồi.")
            except Exception:
                st.success("✅ Không thấy kết nối tới Colab — khả năng cao GPU đã tắt sẵn rồi.")

with c2:
    if st.button("🛑 Tắt GPU Colab ngay", type="primary", use_container_width=True):
        if not colab_url:
            st.warning("Hãy dán link Colab vào ô trên trước.")
        else:
            try:
                r = requests.post(f"{colab_url}/shutdown", timeout=10)
                if r.status_code == 200:
                    st.success("🛑 Đã gửi lệnh tắt thành công! Colab đang tự ngắt và trả lại GPU.")
                else:
                    st.warning(f"Phản hồi HTTP {r.status_code} (có thể Colab đã ngắt trước đó).")
            except Exception:
                st.success("✅ Đường hầm đã đóng — phiên GPU Colab đã được ngắt.")

st.markdown("---")
st.info("⏱️ Ngoài nút bấm ở đây, Ô số 3 trên Colab cũng đã có sẵn chế độ **tự động tắt GPU sau 15 phút không dùng**, nên lỡ quên tắt máy cũng không bị trừ oan giờ GPU.")