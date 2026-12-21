from __future__ import annotations
import socket, sys
from datetime import datetime, timedelta
from pathlib import Path
import streamlit as st

# _AUTO_GDRIVE_TAB_HOOK_
try:
    import streamlit as _st_gd_hook
    from pathlib import Path as _GdPath
    from studio_all_in_one.gdrive_sync import auto_sync_tab_video_to_gdrive as _auto_gd_sync
    _st_gd_hook._active_gd_tab_key = 'tab8'
    if not hasattr(_st_gd_hook, '_orig_st_video_unwrapped'):
        _st_gd_hook._orig_st_video_unwrapped = _st_gd_hook.video
    if not getattr(_st_gd_hook.video, '_gd_safe_ram_wrapped', False):
        def _wrapped_st_video_safe(data, *args, **kwargs):
            _play_data = data
            _is_path = isinstance(data, (str, _GdPath))
            if _is_path:
                _p_obj = _GdPath(str(data))
                if _p_obj.exists() and _p_obj.is_file():
                    try:
                        _play_data = _p_obj.read_bytes()
                    except Exception:
                        _play_data = data
            _tkey = getattr(_st_gd_hook, '_active_gd_tab_key', '')
            if _tkey and _is_path:
                try:
                    _auto_gd_sync(data, tab_key=_tkey, only_recent_sec=300)
                except Exception:
                    pass
            return _st_gd_hook._orig_st_video_unwrapped(_play_data, *args, **kwargs)
        _wrapped_st_video_safe._gd_safe_ram_wrapped = True
        _st_gd_hook.video = _wrapped_st_video_safe
except Exception:
    pass
# _END_AUTO_GDRIVE_TAB_HOOK_

# _HYDRATE_SECRETS_HOOK_
try:
    from studio_all_in_one.github_config_sync import hydrate_from_st_secrets as _hsec
    _hsec()
except Exception:
    pass
# _AUTO_PREFILL_DEFAULT_GSHEET_
try:
    import json as _gs_js
    from pathlib import Path as _gs_P
    _gs_mf = _gs_P("studio_all_in_one/sheets_sync_bundle/sheets_manifest.json")
    if _gs_mf.exists():
        _gs_d = _gs_js.loads(_gs_mf.read_text(encoding="utf-8"))
        _def_url = str(_gs_d.get("default_sheet_url", "")).strip()
        _def_id = str(_gs_d.get("default_sheet_id", "")).strip()
        if _def_url:
            for _sk in list(st.session_state.keys()):
                if any(w in _sk.lower() for w in ("sheet_url", "gsheet_url", "spreadsheet_url")) and not str(st.session_state.get(_sk, "")).strip():
                    st.session_state[_sk] = _def_url
            st.session_state.setdefault("default_google_sheet_url", _def_url)
            st.session_state.setdefault("default_google_sheet_id", _def_id)
except Exception:
    pass


_ROOT_APP = str(Path(__file__).resolve().parent.parent)
if _ROOT_APP not in sys.path:
    sys.path.insert(0, _ROOT_APP)

from studio_all_in_one.shopee_video_scheduler import (
    VN_TZ, add_publish_item, clear_all_publish_items, delete_publish_item,
    is_valid_video_file, load_publish_items, lookup_video_metadata,
    now_vn, sync_all_recent_outputs_to_queue, toggle_platform_status,
)
pass  # set_page_config da dat tai app.py
ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "studio_all_in_one" / "output"
UPLOAD_DIR = ROOT_DIR / "studio_all_in_one" / "shopee_jobs" / "uploaded_videos"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _on_pick_existing_video_tab8() -> None:
    try:
        vids = _list_recent_videos()
        idx = int(st.session_state.get("sh8_pick_existing", 0))
        if 0 <= idx < len(vids):
            vp = vids[idx]
            meta = lookup_video_metadata(vp)
            st.session_state["sh8_form_title"] = meta.get("title", "")
            st.session_state["sh8_form_caption"] = meta.get("caption", "")
            st.session_state["sh8_form_product"] = meta.get("product_ref", "")
            st.session_state["sh8_last_loaded_vid"] = str(vp.resolve())
    except Exception:
        pass


def _list_recent_videos():
    import tempfile
    found = {}
    # 1. Uu tien cac video vua xuat trong phien lam viec (Tab 6 / Tab 7)
    try:
        for s_path in (st.session_state.get("_global_latest_rendered_videos") or []):
            p = Path(str(s_path))
            if p.exists() and p.is_file() and p.stat().st_size > 20_000:
                found[str(p.resolve())] = p
    except Exception:
        pass

    # 2. Quet tat ca thu muc du an + thu muc tam he thong (/tmp)
    search_dirs = [
        Path("output"),
        Path("shared_videos"),
        Path("outputs"),
        Path("fb_reels_out"),
        Path("studio_all_in_one"),
        Path(tempfile.gettempdir()),
    ]
    for d in search_dirs:
        if not d.exists():
            continue
        # Neu la thu muc tmp he thong thi chi quet do sau 2 cap de nhanh
        it = d.glob("*.mp4") if d == Path(tempfile.gettempdir()) else d.rglob("*.mp4")
        for p in it:
            try:
                if p.is_file() and p.stat().st_size > 20_000 and "_tmp" not in p.name.lower():
                    found[str(p.resolve())] = p
            except Exception:
                continue
        if d == Path(tempfile.gettempdir()):
            for p in d.glob("*/*.mp4"):
                try:
                    if p.is_file() and p.stat().st_size > 20_000 and "_tmp" not in p.name.lower():
                        found[str(p.resolve())] = p
                except Exception:
                    continue

    vids = list(found.values())
    vids.sort(key=lambda x: x.stat().st_mtime, reverse=True)
    return vids[:100]

st.title("📱 Tab 8: Trạm Đồng Bộ Video AI sang Điện Thoại (Shopee & TikTok)")

# _GDRIVE_PRO_SYNC_PANEL_
try:
    with st.container(border=True):
        from studio_all_in_one.gdrive_sync import list_gdrive_videos, download_gdrive_video, sync_all_local_assets_to_gdrive
        _gd_h1, _gd_h2, _gd_h3, _gd_h4 = st.columns([2.2, 1.3, 1.2, 1.3])
        with _gd_h1:
            st.markdown("☁️ **Google Drive Pro:** Tự động lưu mọi video xuất ra")
        with _gd_h2:
            if st.button("🚀 Đẩy tất cả lên Drive", key="sp8_gd_sync_all_top", type="primary", use_container_width=True):
                with st.spinner("Đang đồng bộ toàn bộ video, sub, audio & cấu hình lên Google Drive Pro..."):
                    _sres = sync_all_local_assets_to_gdrive()
                st.session_state["sp8_gd_files"] = list_gdrive_videos(limit=40)
                st.success(f"Đã đẩy xong {_sres.get('uploaded', 0)} tệp lên Google Drive Pro!")
        with _gd_h3:
            if st.button("🔄 Tải DS Drive", key="sp8_gd_refresh_top", use_container_width=True):
                st.session_state["sp8_gd_files"] = list_gdrive_videos(limit=40)
        with _gd_h4:
            st.link_button("📂 Mở Drive Pro", "https://drive.google.com/drive/folders/1nUnhBboCf2W1aKbKI4G5Co_Ejta8p256", use_container_width=True)

        with st.expander("📋 Xem & Kéo video từ Google Drive Pro về máy hiện tại", expanded=False):
            _gd_list = st.session_state.get("sp8_gd_files")
            if _gd_list is None:
                _gd_list = list_gdrive_videos(limit=25)
                st.session_state["sp8_gd_files"] = _gd_list
            if _gd_list:
                for _idx, _gf in enumerate(_gd_list[:15]):
                    _r1, _r2, _r3 = st.columns([3.2, 1.1, 1.1])
                    _r1.markdown(f"**{_gf['name']}** — `{_gf.get('folder', 'Drive')}` ({_gf['size_mb']} MB)")
                    _r2.link_button("🔗 Xem Drive", _gf["view_url"], use_container_width=True)
                    if _r3.button("⬇️ Kéo về máy", key=f"sp8_gd_dl_{_idx}_{_gf['id']}", use_container_width=True):
                        _saved_p = download_gdrive_video(_gf["id"], dest_dir="shared_videos")
                        if _saved_p:
                            st.success(f"Đã tải về: `{_saved_p}`")
            else:
                st.info("Chưa có video nào trên Drive hoặc chưa chia sẻ quyền Editor cho Service Account.")
except Exception as _gd_ui_err:
    st.warning(f"Lỗi kết nối Google Drive Pro: {_gd_ui_err}")


# _TAB8_DIRECT_BRIDGE_FROM_TAB6_TAB7_
try:
    import tempfile as _t8_tf, shutil as _t8_sh
    from datetime import datetime as _t8_dt
    _t8_found = {}
    for _s_p in (st.session_state.get("_global_latest_rendered_videos") or []):
        _pp = Path(str(_s_p))
        if _pp.exists() and _pp.is_file() and _pp.stat().st_size > 20_000:
            _t8_found[str(_pp.resolve())] = _pp
    for _r_dir in [Path("."), Path(_t8_tf.gettempdir())]:
        if not _r_dir.exists():
            continue
        _iter_p = _r_dir.rglob("*.mp4") if _r_dir == Path(".") else _r_dir.glob("*/*.mp4")
        for _pp in _iter_p:
            try:
                if ".venv" in _pp.parts or ".git" in _pp.parts:
                    continue
                if _pp.is_file() and _pp.stat().st_size > 20_000 and "_tmp" not in _pp.name.lower():
                    _t8_found[str(_pp.resolve())] = _pp
            except Exception:
                continue

    _t8_vids = sorted(_t8_found.values(), key=lambda x: x.stat().st_mtime, reverse=True)[:40]
    with st.expander("⚡ Chọn nhanh Video vừa dựng xong ở Tab 6 (Remix) & Tab 7 (Reels)", expanded=True):
        if not _t8_vids:
            st.info("Chưa phát hiện file .mp4 mới nào trong phiên hiện tại. Nếu bạn chạy trên Streamlit Cloud, hãy bấm nút **💾 Lưu thành quả & Đẩy lên GitHub** ở cuối Tab 6 / Tab 7 để đồng bộ video sang đây.")
        else:
            _v_opts = {
                f"{v.name}  |  {v.stat().st_size/(1024*1024):.1f} MB  |  {_t8_dt.fromtimestamp(v.stat().st_mtime).strftime('%H:%M:%S %d/%m')}  ({v.parent})": v
                for v in _t8_vids
            }
            _sel_label = st.selectbox("Danh sách video mới nhất tìm thấy trên hệ thống:", list(_v_opts.keys()), key="tab8_direct_picked_video_sel")
            _sel_vid = _v_opts[_sel_label]
            _c8_1, _c8_2 = st.columns([1.1, 1])
            with _c8_1:
                st.video(str(_sel_vid))
            with _c8_2:
                st.caption(f"Đường dẫn gốc: `{_sel_vid}`")
                if st.button("✅ Nạp Video này vào Form Đăng Shopee Video", key="tab8_btn_load_direct_vid", type="primary", use_container_width=True):
                    Path("output").mkdir(parents=True, exist_ok=True)
                    _out_copy = Path("output") / _sel_vid.name
                    if _sel_vid.resolve() != _out_copy.resolve():
                        _t8_sh.copy2(str(_sel_vid), str(_out_copy))
                    st.session_state["tab8_selected_video_path"] = str(_out_copy)
                    st.session_state["selected_video_path"] = str(_out_copy)
                    st.session_state["shopee_video_path"] = str(_out_copy)
                    for _k8 in list(st.session_state.keys()):
                        if any(w in _k8.lower() for w in ("video_path", "vid_path", "picked_video", "local_video", "recent_video")):
                            st.session_state[_k8] = str(_out_copy)
                    try:
                        from studio_all_in_one.shopee_video_scheduler import load_video_metadata as _ld_m8
                        _meta8 = _ld_m8(str(_out_copy)) or {}
                        if _meta8.get("title"):
                            st.session_state["tab8_video_title"] = _meta8["title"]
                        if _meta8.get("caption"):
                            st.session_state["tab8_video_caption"] = _meta8["caption"]
                        if _meta8.get("product_ref"):
                            st.session_state["tab8_product_ref"] = _meta8["product_ref"]
                    except Exception:
                        pass
                    st.success(f"Đã nạp `{_out_copy.name}` vào Tab 8! Kéo xuống form bên dưới để hẹn giờ / đăng ngay.")
except Exception:
    pass

st.caption("Tự động cập nhật video mới xuất từ các tab • Tự điền Tiêu đề, Caption, Mã SP • Nhẹ & mượt trên điện thoại.")

lan_ip = _get_lan_ip()
with st.expander("📡 Hướng dẫn mở nhanh trên điện thoại để tải video về máy", expanded=False):
    st.markdown(
        f"1. Điện thoại và máy tính dùng **cùng Wi-Fi**.\n"
        f"2. Mở Chrome/Safari trên điện thoại vào: **`http://{lan_ip}:8501/Auto_Shopee_Video`**\n"
        f"3. Bấm **⬇️ Tải video gốc (.mp4) về điện thoại** để lưu thẳng vào Thư viện ảnh."
    )

st.subheader("1️⃣ Thêm / Cập nhật thông tin video vào hàng đợi đăng điện thoại")
col_src1, col_src2 = st.columns([1.2, 1])
recent_videos = _list_recent_videos()
selected_video_path: Path | None = None

with col_src1:
    if recent_videos:
        def _fmt_vid_label(v: Path) -> str:
            m = lookup_video_metadata(v)
            tag = m.get("product_ref") or m.get("title") or ""
            tag_str = f" — {tag[:38]}" if tag and tag.lower() != v.stem.lower() else ""
            return f"{v.name}{tag_str} ({v.stat().st_size / (1024*1024):.1f} MB • {datetime.fromtimestamp(v.stat().st_mtime, VN_TZ).strftime('%d/%m %H:%M')})"
        labels = [_fmt_vid_label(v) for v in recent_videos]
        idx_pick = st.selectbox("Chọn video đã xuất trên máy tính", range(len(recent_videos)), format_func=lambda i: labels[i], key="sh8_pick_existing", on_change=_on_pick_existing_video_tab8)
        selected_video_path = recent_videos[idx_pick]
    else:
        st.info("Chưa có video thành phẩm mới nào trong thư mục output.")

with col_src2:
    up_vid = st.file_uploader("Hoặc tải thêm video .mp4 từ máy", type=["mp4", "mov"], key="sh8_upload_vid")
    if up_vid is not None:
        save_up = UPLOAD_DIR / up_vid.name
        if not save_up.exists() or save_up.stat().st_size != up_vid.size:
            save_up.write_bytes(up_vid.getvalue())
        selected_video_path = save_up
        st.success(f"Đã nạp video: {up_vid.name}")

_active_vid_key = str(selected_video_path.resolve()) if (selected_video_path and selected_video_path.exists()) else ""
if _active_vid_key and st.session_state.get("sh8_last_loaded_vid") != _active_vid_key:
    _meta = lookup_video_metadata(selected_video_path) or {}
    try:
        from studio_all_in_one.gdrive_sync import get_video_meta_record as _p3_gm
        _gd_m = _p3_gm(selected_video_path) or {}
        for _mk in ("title", "caption", "product_ref"):
            if not _meta.get(_mk) and _gd_m.get(_mk):
                _meta[_mk] = _gd_m[_mk]
    except Exception:
        pass
    st.session_state["sh8_form_title"] = _meta.get("title", "")
    st.session_state["sh8_form_caption"] = _meta.get("caption", "")
    st.session_state["sh8_form_product"] = _meta.get("product_ref", "")
    st.session_state["sh8_last_loaded_vid"] = _active_vid_key

f_title = st.text_input("Tiêu đề / Hook video", key="sh8_form_title", placeholder="VD: Bí kíp khử mùi phòng tắm thơm như khách sạn")
f_caption = st.text_area("Caption + Hashtag đăng Shopee Video & TikTok", height=100, key="sh8_form_caption", placeholder="Nhập nội dung mô tả kèm hashtag #review #giadinhsudo #shopeevideo...")
c_prod, c_time = st.columns([1.3, 1])
with c_prod:
    f_product = st.text_input("Tên / Mã sản phẩm gắn giỏ hàng", key="sh8_form_product", placeholder="VD: Sáp thơm phòng Nhật Bản - Link số 12")
with c_time:
    f_sched = st.text_input("Khung giờ dự kiến đăng", value=(now_vn() + timedelta(minutes=30)).strftime("%d/%m/%Y %H:%M"), key="sh8_form_sched")

if st.button("➕ Lưu / Cập nhật vào Trạm Đồng Bộ Điện Thoại", type="primary", use_container_width=True, key="sh8_save_btn"):
    if selected_video_path is None or not selected_video_path.exists():
        st.error("Vui lòng chọn hoặc tải lên một file video hợp lệ trước khi lưu.")
    else:
        try:
            from studio_all_in_one.gdrive_sync import smart_rename_and_index_video as _p3_ai_rn
            selected_video_path = _p3_ai_rn(selected_video_path, {'existing_title': f_title, 'existing_caption': f_caption, 'product_name': f_product})
        except Exception:
            pass
        add_publish_item(
                # Tu dong doi ten theo AI sub neu dang la ten ky thuat
str(selected_video_path), title=f_title or selected_video_path.stem, caption=f_caption, product_ref=f_product, schedule_str=f_sched, dedupe_by_filename=True)
        st.success("Đã cập nhật video & thông tin đăng lên đầu danh sách!")
        st.rerun()

st.divider()
h_col1, h_col2, h_col3 = st.columns([2.6, 1, 1])
with h_col1:
    st.subheader("2️⃣ Danh sách video sẵn sàng tải & đăng trên điện thoại")
with h_col2:
    if st.button("🔄 Quét video mới", use_container_width=True, key="sh8_refresh_btn"):
        sync_all_recent_outputs_to_queue(limit=8)
        st.rerun()
with h_col3:
    if st.button("🗑️ Xóa tất cả", use_container_width=True, key="sh8_clear_all_btn"):
        clear_all_publish_items()
        st.rerun()

items = load_publish_items()[:15]
if not items:
    st.info("Danh sách đang trống. Khi bạn xuất video ở bất kỳ tab nào, video mới sẽ tự động hiện tại đây.")
else:
    for idx_it, it in enumerate(items):
        item_id = it.get("id", "")
        v_path = Path(str(it.get("video_path", "")))
        sh_done, tt_done = bool(it.get("shopee_posted", False)), bool(it.get("tiktok_posted", False))
        newest_tag = " 🆕 MỚI NHẤT" if idx_it == 0 else ""
        src_badge = f" • Nguồn: {it.get('source_tab')}" if it.get("source_tab") else ""
        with st.container(border=True):
            st.markdown(f"### 🎬 {it.get('title') or v_path.name}{newest_tag}")
            st.caption(f"📁 `{v_path.name}` | 🕒 {it.get('schedule_str', '')}{src_badge} | {'✅ Đã đăng Shopee' if sh_done else '⏳ Chờ Shopee'} | {'✅ Đã đăng TikTok' if tt_done else '⏳ Chờ TikTok'}")
            c_vid, c_copy = st.columns([1, 1.35])
            with c_vid:
                if v_path.exists():
                    size_mb = v_path.stat().st_size / (1024 * 1024)
                    st.caption(f"Dung lượng: {size_mb:.1f} MB")
                    if st.toggle("▶️ Xem trước video", value=(idx_it == 0), key=f"prev_{item_id}"):
                        st.video(str(v_path))
                    with v_path.open("rb") as vf:
                        st.download_button("⬇️ Tải video gốc (.mp4) về điện thoại", data=vf, file_name=v_path.name, mime="video/mp4", key=f"dl_{item_id}", use_container_width=True, type="primary")
                else:
                    st.warning(f"File video không còn trên ổ đĩa: {v_path.name}")
            with c_copy:
                st.markdown("**🏷️ Tiêu đề / Hook (bấm góc phải để Copy):**")
                st.code(it.get("title") or v_path.stem, language=None)
                if it.get("product_ref"):
                    st.markdown("**🛒 Sản phẩm gắn giỏ hàng (bấm góc phải để Copy):**")
                    st.code(it["product_ref"], language=None)
                if it.get("caption"):
                    st.markdown("**📝 Caption & Hashtag (bấm góc phải để Copy):**")
                    st.code(it["caption"], language=None)
                b1, b2, b3 = st.columns(3)
                with b1:
                    if st.button("↩️ Bỏ tick Shopee" if sh_done else "🧡 Xong Shopee", key=f"sh_{item_id}", use_container_width=True):
                        toggle_platform_status(item_id, "shopee"); st.rerun()
                with b2:
                    if st.button("↩️ Bỏ tick TikTok" if tt_done else "🖤 Xong TikTok", key=f"tt_{item_id}", use_container_width=True):
                        toggle_platform_status(item_id, "tiktok"); st.rerun()
                with b3:
                    if st.button("🗑️ Xóa", key=f"del_{item_id}", use_container_width=True):
                        delete_publish_item(item_id); st.rerun()

# _MANUAL_TAB_GDRIVE_PUSH_
try:
    with st.expander("☁️ Đồng bộ Google Drive (03_Videos_Shopee_Tab8)", expanded=False):
        from pathlib import Path as _GdPath
        from studio_all_in_one.gdrive_sync import upload_video_to_gdrive as _up_tab_gd
        _scan_dirs = [_GdPath("output"), _GdPath("outputs"), _GdPath("fb_reels_out"), _GdPath("shared_videos"), _GdPath("studio_all_in_one/output"), _GdPath("studio_all_in_one/outputs"), _GdPath("data/output"), _GdPath("uploads_video")]
        _mp4s = []
        for _sd in _scan_dirs:
            if _sd.exists():
                _mp4s.extend([f for f in _sd.rglob("*.mp4") if f.is_file() and f.stat().st_size > 20_000])
        _mp4s.sort(key=lambda x: x.stat().st_mtime, reverse=True)
        if _mp4s:
            _sel_v = st.selectbox(
                "Chọn video để đẩy vào thư mục 03_Videos_Shopee_Tab8",
                options=_mp4s[:20],
                format_func=lambda p: f"{p.name} ({round(p.stat().st_size / 1048576, 1)} MB)",
                key="sel_gd_tab8",
            )
            if st.button("🚀 Đẩy video này vào 03_Videos_Shopee_Tab8", key="btn_gd_tab8", use_container_width=True):
                with st.spinner("Đang tải video lên Google Drive..."):
                    _r = _up_tab_gd(str(_sel_v), source_tab="tab8")
                if _r.get("ok"):
                    st.success(f"Đã lưu vào `03_Videos_Shopee_Tab8`: **{_r['name']}** — [Mở trên Drive]({_r.get('view_url', '')})")
                else:
                    st.error(f"Lỗi đẩy Drive: {_r.get('error')}")
        else:
            st.caption("Chưa có file video .mp4 mới trên máy chủ.")
except Exception:
    pass
