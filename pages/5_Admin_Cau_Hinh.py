import streamlit as _st_admin_gd
_st_admin_gd._active_gd_tab_key = ''

import sys
from pathlib import Path

import requests
import streamlit as st
st.session_state["_t5_gd_prog_shown_ids"] = set()
st.session_state["_t5_meta_shown_files"] = set()

# _HYDRATE_SECRETS_HOOK_
try:
    from studio_all_in_one.github_config_sync import hydrate_from_st_secrets as _hsec
    _hsec()
except Exception:
    pass

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from studio_all_in_one.admin_config import (
    KEY_GET_LINKS,
    MANAGED_KEYS,
    extract_gdrive_folder_id,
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
pass  # set_page_config da dat tai app.py
st.title("🔐 Trang Admin – Quản Lý API Key & Colab GPU")
if st.button("🔄 Quét lại danh sách video vừa xuất mới nhất", key="t5_force_rescan_vids_btn"):
    st.cache_data.clear()
    st.rerun()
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
# ==================== KHU VỰC RIÊNG: QUẢN LÝ KHO GOOGLE DRIVE ====================
st.subheader("Quản lý Kho Lưu Trữ Google Drive (Đổi Link Thư Mục & Cập Nhật Token)")
st.caption("Dán link thư mục Google Drive mới khi muốn đổi chỗ lưu video, và cập nhật Refresh Token mới khi đổi tài khoản hoặc gặp lỗi invalid_grant. Tự động đồng bộ cho tất cả các Tab!")

_cur_gd_fid = extract_gdrive_folder_id(get_secret("GDRIVE_FOLDER_ID"))
_cur_gd_rt = get_secret("GDRIVE_REFRESH_TOKEN")
_cur_gd_cid = get_secret("GDRIVE_CLIENT_ID")
_cur_gd_csec = get_secret("GDRIVE_CLIENT_SECRET")

with st.container(border=True):
    _ginfo1, _ginfo2, _ginfo3 = st.columns([2.2, 1.5, 1.3])
    with _ginfo1:
        st.markdown(f"**Thư mục Drive đang lưu:** `{_cur_gd_fid or 'Mặc định (AI_Video_Studio_Output)'}`")
        st.caption(f"Nguồn: `{get_secret_source('GDRIVE_FOLDER_ID')}`")
    with _ginfo2:
        st.markdown(f"**Refresh Token:** `{mask_secret(_cur_gd_rt)}`")
        st.caption(f"Nguồn: `{get_secret_source('GDRIVE_REFRESH_TOKEN')}`")
    with _ginfo3:
        if _cur_gd_fid:
            st.link_button("Mở thư mục Drive đang lưu", f"https://drive.google.com/drive/folders/{_cur_gd_fid}", use_container_width=True)
        else:
            st.link_button("Mở Google Drive", "https://drive.google.com/drive/my-drive", use_container_width=True)

    _gd_r1_in, _gd_r1_btn = st.columns([3.6, 1.4])
    _new_gd_folder = _gd_r1_in.text_input(
        "Link hoặc ID Thư mục Google Drive mới (để trống nếu giữ nguyên)",
        value="",
        placeholder="VD: https://drive.google.com/drive/folders/1Tu7BK4j73RS2eKnG9cHVgrKTvibTS-md",
        key="adm_gd_folder_input",
    )
    _gd_r1_btn.write("")
    _gd_r1_btn.link_button("Mở Drive lấy Link", "https://drive.google.com/drive/my-drive", use_container_width=True)

    _gd_r2_in, _gd_r2_btn = st.columns([3.6, 1.4])
    _new_gd_token = _gd_r2_in.text_input(
        "Google Drive Refresh Token mới (bắt đầu bằng 1//...)",
        value="",
        type="password",
        placeholder="Dán Refresh Token mới khi hết hạn hoặc khi đổi sang Gmail/Drive khác",
        key="adm_gd_token_input",
    )
    _gd_r2_btn.write("")
    _gd_r2_btn.link_button("Lấy Token ngay", "https://developers.google.com/oauthplayground/", use_container_width=True)

    with st.expander("Tùy chọn nâng cao: Đổi Client ID / Client Secret & Hướng dẫn chống hết hạn 7 ngày", expanded=False):
        st.info(
            "Để Token Google Drive KHÔNG bị hết hạn sau 7 ngày: vào **Google Cloud Console -> OAuth consent screen -> Publishing status -> bấm Publish App (In production)** rồi lấy lại Refresh Token 1 lần duy nhất."
        )
        _oc1, _oc2 = st.columns(2)
        _oc1.link_button("Mở OAuth Consent (Chuyển In Production)", "https://console.cloud.google.com/apis/credentials/consent", use_container_width=True)
        _oc2.link_button("Mở Credentials (Lấy Client ID & Secret)", "https://console.cloud.google.com/apis/credentials", use_container_width=True)
        _new_gd_cid = st.text_input(
            "OAuth Client ID mới (chỉ nhập nếu đổi Google Cloud App)",
            value="",
            type="password",
            placeholder=f"Hiện tại: {mask_secret(_cur_gd_cid)}",
            key="adm_gd_cid_input",
        )
        _new_gd_csec = st.text_input(
            "OAuth Client Secret mới (chỉ nhập nếu đổi Google Cloud App)",
            value="",
            type="password",
            placeholder=f"Hiện tại: {mask_secret(_cur_gd_csec)}",
            key="adm_gd_csec_input",
        )

    _gd_act1, _gd_act2 = st.columns([1.4, 1.2])
    if _gd_act1.button("Lưu Link Google Drive & Token ngay", type="primary", use_container_width=True, key="adm_save_gd_btn"):
        _gd_updates: dict[str, str] = {}
        if _new_gd_folder.strip():
            _gd_updates["GDRIVE_FOLDER_ID"] = extract_gdrive_folder_id(_new_gd_folder)
        if _new_gd_token.strip():
            _gd_updates["GDRIVE_REFRESH_TOKEN"] = _new_gd_token.strip()
        if _new_gd_cid.strip():
            _gd_updates["GDRIVE_CLIENT_ID"] = _new_gd_cid.strip()
        if _new_gd_csec.strip():
            _gd_updates["GDRIVE_CLIENT_SECRET"] = _new_gd_csec.strip()
        if not _gd_updates:
            st.warning("Bạn chưa nhập Link thư mục hoặc Token mới nào để lưu.")
        else:
            save_runtime_overrides(_gd_updates)
            st.success("Đã lưu cấu hình Google Drive mới & đồng bộ lên GitHub Vault! Toàn bộ các Tab đã áp dụng ngay.")
            st.rerun()

    if _gd_act2.button("Kiểm tra kết nối Google Drive", use_container_width=True, key="adm_test_gd_btn"):
        with st.spinner("Đang kết nối thử tới Google Drive..."):
            from studio_all_in_one.gdrive_sync import test_gdrive_connection as _test_gd_conn
            _gres = _test_gd_conn()
        if _gres.get("ok"):
            _f_link = f" — [Mở thư mục]({_gres['folder_url']})" if _gres.get("folder_url") else ""
            st.success(f"Kết nối Google Drive OK! Tài khoản: **{_gres.get('email') or 'OAuth'}** | Thư mục lưu: **{_gres.get('folder_name')}**{_f_link}")
        else:
            st.error(f"Lỗi kết nối Google Drive: {_gres.get('error')}")

st.markdown("---")
st.subheader("Cập nhật nhanh toàn bộ API Key (có nút Lấy API ngay bên cạnh)")
st.caption("Để trống ô nào nếu muốn giữ nguyên. Bấm nút bên cạnh để mở thẳng trang lấy API/Token tương ứng.")

with st.form("admin_update_keys_form", clear_on_submit=True):
    new_vals: dict[str, str] = {}
    clear_list: list[str] = []
    for key_name, label, desc in MANAGED_KEYS:
        col_in, col_get, col_clr = st.columns([3.4, 1.25, 0.65])
        is_plain = key_name in ("COLAB_URL", "GDRIVE_FOLDER_ID", "GITHUB_PRESET_REPO", "GITHUB_PRESET_BRANCH", "FB_PAGE_ID")
        new_vals[key_name] = col_in.text_input(
            label,
            value="",
            type="default" if is_plain else "password",
            placeholder=f"Nhập mới để ghi đè ({desc})",
            key=f"adm_in_{key_name}",
        )
        link_meta = KEY_GET_LINKS.get(key_name)
        if link_meta:
            col_get.write("")
            col_get.link_button(link_meta[0], link_meta[1], use_container_width=True)
        col_clr.write("")
        if col_clr.checkbox("Xóa", key=f"adm_clr_{key_name}"):
            clear_list.append(key_name)
    if st.form_submit_button("Lưu toàn bộ cấu hình API ngay", type="primary", use_container_width=True):
        save_runtime_overrides(new_vals, clear_keys=clear_list)
        st.success("Đã lưu! Tất cả các trang đã áp dụng cấu hình mới.")
        st.rerun()

st.markdown("---")
st.subheader("Kiểm tra kết nối nhanh")
tc1, tc2, tc3, tc4, tc5 = st.columns(5)

if tc1.button("Gemini", use_container_width=True):
    gk = get_secret("GEMINI_API_KEY")
    if not gk:
        st.warning("Chưa có GEMINI_API_KEY.")
    else:
        try:
            r = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={gk}", timeout=15)
            if r.status_code == 200:
                st.success(f"Gemini OK ({len(r.json().get('models', []))} model)")
            else:
                st.error(f"HTTP {r.status_code}: {r.text[:150]}")
        except Exception as e:
            st.error(f"Lỗi: {e}")

if tc2.button("Google Drive", use_container_width=True):
    from studio_all_in_one.gdrive_sync import test_gdrive_connection as _test_gd_quick
    _rq = _test_gd_quick()
    if _rq.get("ok"):
        st.success(f"Drive OK ({_rq.get('email')}) -> {_rq.get('folder_name')}")
    else:
        st.error(f"Drive lỗi: {_rq.get('error')}")

if tc3.button("Colab GPU", use_container_width=True):
    cu = get_secret("COLAB_URL")
    if not cu:
        st.warning("Chưa có COLAB_URL.")
    else:
        ok, msg = check_colab_gpu(cu)
        (st.success if ok else st.error)(msg)

if tc4.button("Freesound", use_container_width=True):
    fk = get_secret("FREESOUND_API_KEY")
    if not fk:
        st.warning("Chưa có FREESOUND_API_KEY.")
    else:
        try:
            r = requests.get("https://freesound.org/apiv2/search/text/", params={"query": "lofi", "page_size": 1, "token": fk}, timeout=15)
            st.success("Freesound API OK!") if r.status_code == 200 else st.error(f"HTTP {r.status_code}")
        except Exception as e:
            st.error(f"Lỗi: {e}")

if tc5.button("Reset tạm", use_container_width=True):
    reset_runtime_overrides()
    st.info("Đã quay về dùng Streamlit Secrets gốc.")
    st.rerun()

with st.expander("Xuất TOML để lưu dự phòng vào Streamlit Secrets", expanded=False):
    if st.checkbox("Tôi chắc chắn không ai nhìn màn hình - hiện TOML", value=False):
        st.code(build_secrets_toml_snippet(), language="toml")


# === TAB9_VIDEO_PREVIEW_AND_GDRIVE_HUB_START ===
st.divider()
st.header("🎬 Xem trước Video Thành Quả & Trạm Đồng Bộ Google Drive")
st.caption("Khu vực tập trung để xem lại video đã xuất từ Tab 1 (Remix) / Tab 2 (Reels) / Tab 3 (Shopee) và quản lý đồng bộ ngầm Google Drive (giúp Tab 1 & Tab 2 tải cực nhanh).")

_t9_tab_prev, _t9_tab_bg, _t9_tab_cloud = st.tabs([
    "🎬 Xem trước video thành quả (Tab Reels / Remix / Shopee)",
    "⚙️ Tiến trình đồng bộ ngầm Google Drive",
    "📂 Kho video trên Google Drive",
])

with _t9_tab_prev:
    from pathlib import Path as _T9Path
    from datetime import datetime as _T9Dt

    _t9_src_filter = st.radio(
        "Lọc theo nguồn video:",
        ["Tất cả", "2. Auto Facebook Reels", "1. Remix Video AI", "3. Auto Shopee Video"],
        horizontal=True,
        key="t9_video_src_filter",
    )

    _t9_scan_dirs = [
        _T9Path("fb_reels_out"),
        _T9Path("output"),
        _T9Path("outputs"),
        _T9Path("shared_videos"),
        _T9Path("studio_all_in_one/output"),
        _T9Path("studio_all_in_one/outputs"),
        _T9Path("data/output"),
        _T9Path(__import__("tempfile").gettempdir()),
        _T9Path(__import__("tempfile").gettempdir()) / "ai_video_studio_bg_jobs",
        _T9Path(__import__("tempfile").gettempdir()) / "fb_reels_bg_jobs",
        _T9Path(__import__("tempfile").gettempdir()) / "shopee_video_bg_jobs",
    ]
    _t9_videos = []
    _t9_seen = set()
    for _d in _t9_scan_dirs:
        if not _d.exists():
            continue
        for _vf in _d.rglob("*.mp4"):
            if _vf.name.lower() in ("output.mp4", "output_fix.mp4"):
                continue
            try:
                _res_p = str(_vf.resolve())
                if _res_p in _t9_seen:
                    continue
                _st = _vf.stat()
                if _st.st_size < 10_000:
                    continue
                _t9_seen.add(_res_p)
                _low_full = _res_p.lower()
                if "fbreel" in _low_full or "fb_reels" in _low_full or "reel" in _low_full:
                    _src_tag = "2. Auto Facebook Reels"
                    _tab_key_guess = "tab7"
                elif "shopee" in _low_full or "sp8" in _low_full:
                    _src_tag = "3. Auto Shopee Video"
                    _tab_key_guess = "tab8"
                else:
                    _src_tag = "1. Remix Video AI"
                    _tab_key_guess = "tab6"
                if _t9_src_filter != "Tất cả" and _src_tag != _t9_src_filter:
                    continue
                _t9_videos.append((_st.st_mtime, _st.st_size, _vf, _src_tag, _tab_key_guess))
            except Exception:
                continue

    _t9_videos.sort(key=lambda x: x[0], reverse=True)


# === TAB5_SCAN_ALL_OUTPUT_VIDEOS_START ===
import tempfile as _t5_tf
from pathlib import Path as _T5Path

# Mo rong danh sach thu muc quet video thanh qua bao gom ca thu muc output/outputs & thu muc cha cua video gan nhat
_EXTRA_T5_DIRS = [
    _T5Path("output"),
    _T5Path("outputs"),
    _T5Path("output/douyin_out"),
    _T5Path("studio_all_in_one/output"),
    _T5Path("studio_all_in_one/outputs"),
    _T5Path(__import__("tempfile").gettempdir()),
    _T5Path(__import__("tempfile").gettempdir()) / "ai_video_studio_bg_jobs",
    _T5Path(__import__("tempfile").gettempdir()) / "fb_reels_bg_jobs",
    _T5Path(__import__("tempfile").gettempdir()) / "shopee_video_bg_jobs",
]
for _d5 in _EXTRA_T5_DIRS:
    if _d5.exists() and _d5.is_dir():
        for _vf5 in _d5.rglob("*.mp4"):
            if _vf5.name.lower() in ("output.mp4", "output_fix.mp4"):
                continue
            if "_local_trash_backup" in str(_vf5) or _vf5.name.lower().startswith(("dy_src_", "raw_", "in_")):
                continue
            try:
                _st5 = _vf5.stat()
                if _st5.st_size >= 50_000:
                    _low5 = str(_vf5).lower()
                    if "douyin" in _low5:
                        _tag5 = "4. Douyin Việt Hóa AI"
                        _tk5 = "tab4"
                    elif "shopee" in _low5:
                        _tag5 = "3. Auto Shopee Video"
                        _tk5 = "tab3"
                    elif "remix" in _low5:
                        _tag5 = "1. Remix Video AI"
                        _tk5 = "tab1"
                    else:
                        _tag5 = "2. Auto Facebook Reels"
                        _tk5 = "tab2"
                    if "_t9_videos" in globals():
                        _existing_paths = {str(x[2].resolve()) for x in _t9_videos}
                        if str(_vf5.resolve()) not in _existing_paths:
                            _t9_videos.append((_st5.st_mtime, _st5.st_size, _vf5, _tag5, _tk5))
            except Exception:
                pass

if "_t9_videos" in globals():
    _t9_videos.sort(key=lambda x: x[0], reverse=True)
# === TAB5_SCAN_ALL_OUTPUT_VIDEOS_END ===


    if not _t9_videos:
        st.info("Chưa có video thành quả nào trên bộ nhớ tạm hiện tại — đang kiểm tra thêm trên Google Drive Pro...")
        try:
            from studio_all_in_one.gdrive_sync import list_gdrive_videos as _t5_gd_fb, download_gdrive_video as _t5_dl_fb
            _gd_fb_items = _t5_gd_fb(limit=10)
            if _gd_fb_items:
                st.success(f"☁️ Tìm thấy {len(_gd_fb_items)} video thành quả đã lưu trên Google Drive Pro:")
                for _gi, _gitem in enumerate(_gd_fb_items[:6]):
                    _gc1, _gc2, _gc3 = st.columns([3.2, 1.1, 1.2])
                    _gc1.markdown(f"🎬 **{_gitem.get('name', 'video.mp4')}** ({_gitem.get('size_mb', 0)} MB)")
                    if _gitem.get("view_url"):
                        _gc2.link_button("🔗 Mở Drive", _gitem["view_url"], use_container_width=True)
                    if _gc3.button("⬇️ Nạp xem trước", key=f"t5_fb_pull_{_gi}_{_gitem.get('id','')}", use_container_width=True):
                        _t5_dl_fb(_gitem["id"], dest_dir="shared_videos")
                        st.rerun()
        except Exception:
            pass
    else:
        _t9_opts = list(range(len(_t9_videos[:50])))
        _t9_sel_idx = st.selectbox(
            f"Chọn video để xem trước ({len(_t9_videos)} video mới nhất):",
            options=_t9_opts,
            format_func=lambda idx: (
                f"[{_t9_videos[idx][3]}] {_t9_videos[idx][2].name} "
                f"({_t9_videos[idx][1] / (1024*1024):.1f} MB • "
                f"{_T9Dt.fromtimestamp(_t9_videos[idx][0]).strftime('%d/%m %H:%M')})"
            ),
            key="t9_selected_video_idx",
        )
        _sel_mtime, _sel_size, _sel_vp, _sel_src, _sel_tkey = _t9_videos[_t9_sel_idx]

        _c_vid, _c_act = st.columns([2, 1])
        with _c_vid:
            if _sel_vp.exists():
                st.video(_sel_vp.read_bytes())
            else:
                st.warning('File video không còn trên ổ đĩa tạm (đã được đẩy lên Google Drive).')
            # === TAB5_INLINE_GDRIVE_PROGRESS_START ===
            try:
                from studio_all_in_one.gdrive_sync import list_background_gdrive_jobs as _t5_list_bg_j
                _bg_jobs_now = _t5_list_bg_j(limit=10)
                _cur_v_obj = locals().get("_sel_vid") or locals().get("_picked_vid") or locals().get("picked_vid") or locals().get("_vf")
                _cur_v_name = Path(str(_cur_v_obj)).name if _cur_v_obj else ""
                _tracked_id = str(st.session_state.get("t5_active_bg_gd_job_id") or "").strip()

                _matched_job = None
                for _jb in _bg_jobs_now:
                    if _tracked_id and _jb.get("id") == _tracked_id:
                        _matched_job = _jb
                        break
                    if _cur_v_name and _jb.get("filename") == _cur_v_name:
                        _matched_job = _jb
                        break

                _shown_set = st.session_state.setdefault("_t5_gd_prog_shown_ids", set())
                if _matched_job and _matched_job.get("id") not in _shown_set:
                    _shown_set.add(_matched_job.get("id"))
                    _j_stat = str(_matched_job.get("status") or "")
                    _j_pct = int(_matched_job.get("progress") or (100 if _j_stat == "done" else 20))
                    _j_msg = str(_matched_job.get("message") or "")
                    with st.container(border=True):
                        _p_c1, _p_c2 = st.columns([3.2, 1.1])
                        if _j_stat in ("queued", "running"):
                            _p_c1.markdown(f"⏳ **Tiến độ đẩy Google Drive:** `{_j_pct}%` — {_j_msg}")
                            _p_c1.progress(max(5, min(99, _j_pct)))
                            if _p_c2.button("🔄 Cập nhật %", key=f"t5_poll_gd_{_matched_job.get('id','')}", use_container_width=True):
                                st.rerun()
                            import time as _t5_tm
                            _t5_tm.sleep(1.5)
                            st.rerun()
                        elif _j_stat == "done":
                            _p_c1.success(f"✅ **100% Hoàn tất!** {_j_msg}")
                            _p_c1.progress(100)
                            if _matched_job.get("folder_url"):
                                _p_c2.link_button("📂 Mở Drive", _matched_job["folder_url"], use_container_width=True)
                        elif _j_stat == "error":
                            _p_c1.error(f"❌ **Lỗi đẩy Drive:** {_j_msg}")
                            if _p_c2.button("🔁 Thử lại", key=f"t5_retry_gd_{_matched_job.get('id','')}", use_container_width=True):
                                from studio_all_in_one.gdrive_sync import retry_background_gdrive_job as _t5_rt
                                _t5_rt(_matched_job["id"])
                                st.rerun()
            except Exception:
                pass
            # === TAB5_INLINE_GDRIVE_PROGRESS_END ===
                        # === TAB5_SHOW_SELECTED_VIDEO_META_START ===
            try:
                from studio_all_in_one.gdrive_sync import get_video_meta_record as _t5_get_meta
                _cur_v_target = locals().get("_sel_vid") or locals().get("_picked_vid") or locals().get("picked_vid") or locals().get("_vf")
                _m_shown = st.session_state.setdefault("_t5_meta_shown_files", set())
                if _cur_v_target and str(_cur_v_target) not in _m_shown:
                    _m_shown.add(str(_cur_v_target))
                    _vmeta = _t5_get_meta(_cur_v_target)
                    with st.container(border=True):
                        st.markdown("#### 📋 Thông tin nội dung đi kèm video đã chọn")
                        _mc1, _mc2 = st.columns([1.2, 1])
                        _mc1.markdown("**🏷️ Tiêu đề / Hook:**")
                        _mc1.code(_vmeta.get("title") or "(Chưa có tiêu đề)", language=None)
                        _mc2.markdown("**🛒 Tên / Mã sản phẩm:**")
                        _mc2.code(_vmeta.get("product_ref") or _vmeta.get("product_name") or "(Chưa gắn mã SP)", language=None)
                        st.markdown("**📝 Caption & Hashtag:**")
                        st.code(_vmeta.get("caption") or "(Chưa có caption)", language=None)
            except Exception:
                pass
            # === TAB5_SHOW_SELECTED_VIDEO_META_END ===
        with _c_act:
            st.markdown(f"**File:** `{_sel_vp.name}`")
            st.markdown(f"**Nguồn:** {_sel_src}")
            st.markdown(f"**Dung lượng:** {_sel_size / (1024*1024):.2f} MB")
            try:
                st.download_button(
                    "⬇️ Tải video về máy",
                    data=_sel_vp.read_bytes(),
                    file_name=_sel_vp.name,
                    mime="video/mp4",
                    use_container_width=True,
                    key=f"t9_dl_{_sel_vp.stem}",
                )
            except Exception:
                pass
            if st.button("☁️ Đẩy ngầm lên Google Drive (Tạo folder sản phẩm + .txt AI)", use_container_width=True, key="t9_btn_push_bg"):
                try:
                    from studio_all_in_one.gdrive_sync import enqueue_background_gdrive_sync as _t9_enq
                    _t9_enq(str(_sel_vp), tab_key=_sel_tkey, force=True)
                    st.success("Đã đưa vào hàng đợi đồng bộ ngầm! Xem tiến độ ở tab bên cạnh.")
                except Exception as _e_push:
                    st.error(f"Lỗi đưa vào hàng đợi Drive: {_e_push}")

            # Hien thi file .txt noi dung AI di kem (neu da tao cung thu muc)
            _txt_side = _sel_vp.with_suffix(".txt")
            if _txt_side.exists():
                with st.expander("📝 Nội dung Tiêu đề / Caption / CMT / Hashtag (.txt)", expanded=True):
                    st.text_area(
                        "Copy đăng bài:",
                        value=_txt_side.read_text(encoding="utf-8", errors="ignore"),
                        height=220,
                        key=f"t9_txt_prev_{_sel_vp.stem}",
                    )

with _t9_tab_bg:
    _col_r1, _col_r2 = st.columns(2)
    with _col_r1:
        if st.button("🔄 Làm mới trạng thái đồng bộ ngầm", use_container_width=True, key="t9_btn_refresh_bg"):
            st.rerun()
    with _col_r2:
        if st.button("☁️ Đồng bộ toàn bộ tài sản cục bộ lên Drive", use_container_width=True, key="t9_btn_sync_all_local"):
            try:
                from studio_all_in_one.gdrive_sync import sync_all_local_assets_to_gdrive as _t9_sync_all
                with st.spinner("Đang đồng bộ tài sản cục bộ lên Google Drive..."):
                    _s_all = _t9_sync_all()
                st.success(f"Hoàn tất đồng bộ cục bộ: {_s_all}")
            except Exception as _e_sa:
                st.error(f"Lỗi đồng bộ toàn bộ: {_e_sa}")

    try:
        from studio_all_in_one.gdrive_sync import get_background_gdrive_jobs as _t9_get_jobs
        _bg_jobs = _t9_get_jobs()
        if not _bg_jobs:
            st.info("Chưa có tác vụ đồng bộ ngầm nào trong phiên này. Video xuất từ Tab 6, 7, 8 sẽ tự động chạy ngầm tại đây.")
        else:
            for _jb in _bg_jobs[:20]:
                _st_j = _jb.get("status", "")
                _res_j = _jb.get("result") or {}
                if _st_j == "done":
                    _f_url = _res_j.get("folder_url", "")
                    _f_name = _res_j.get("folder_name", "")
                    _link_md = f" — [Mở thư mục Drive]({_f_url})" if _f_url else ""
                    st.success(f"✅ **[{_jb.get('tab')}]** `{_jb.get('file_name')}` → **{_f_name}** (xong lúc {_jb.get('finished_at')}){_link_md}")
                elif _st_j in ("queued", "running"):
                    st.info(f"⏳ **[{_jb.get('tab')}]** `{_jb.get('file_name')}` — Đang xử lý AI & đẩy ngầm lên Google Drive (bắt đầu {_jb.get('queued_at')})...")
                else:
                    st.warning(f"⚠️ **[{_jb.get('tab')}]** `{_jb.get('file_name')}` — Lỗi: {_res_j.get('error', 'Không rõ')}")
    except Exception as _e_jb:
        st.warning(f"Không đọc được hàng đợi đồng bộ ngầm: {_e_jb}")

with _t9_tab_cloud:
    if st.button("🔄 Tải danh sách video trên Google Drive", key="t9_btn_load_cloud"):
        try:
            from studio_all_in_one.gdrive_sync import list_gdrive_videos as _t9_list_gd
            with st.spinner("Đang tải danh sách từ Google Drive..."):
                st.session_state["t9_gd_cloud_files"] = _t9_list_gd(limit=40)
        except Exception as _e_cl:
            st.error(f"Lỗi tải danh sách Drive: {_e_cl}")

    _cloud_list = st.session_state.get("t9_gd_cloud_files") or []
    if not _cloud_list:
        st.caption("Bấm nút **Tải danh sách video trên Google Drive** ở trên khi cần kiểm tra hoặc tải file từ Drive về máy.")
    else:
        for _idx_c, _gf in enumerate(_cloud_list[:30]):
            _cc1, _cc2 = st.columns([4, 1])
            with _cc1:
                _vlink = _gf.get("webViewLink", "")
                _lbl = f"📄 **{_gf.get('name', 'video')}**" + (f" — [Xem trên Drive]({_vlink})" if _vlink else "")
                st.markdown(_lbl)
            with _cc2:
                if st.button("⬇️ Tải về", key=f"t9_dl_gd_{_idx_c}_{_gf.get('id', '')}"):
                    try:
                        from studio_all_in_one.gdrive_sync import download_gdrive_video as _t9_dl_gd
                        _saved = _t9_dl_gd(_gf["id"], dest_dir="shared_videos")
                        st.success(f"Đã tải về: `{_saved}`")
                    except Exception as _e_dl:
                        st.error(f"Lỗi tải: {_e_dl}")
# === TAB9_VIDEO_PREVIEW_AND_GDRIVE_HUB_END ===
