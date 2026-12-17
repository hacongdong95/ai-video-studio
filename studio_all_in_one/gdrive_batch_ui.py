from __future__ import annotations

import streamlit as st

from studio_all_in_one.gdrive_batch_engine import (
    DEFAULT_DST_URL,
    DEFAULT_SRC_URL,
    is_batch_running,
    list_folder_videos,
    load_batch_state,
    preflight_check_drive,
    request_stop_batch,
    start_batch_worker,
)


def _render_live_status_block() -> None:
    state = load_batch_state()
    running = is_batch_running()
    status = state.get("status", "idle")
    total = int(state.get("total") or 0)
    done = int(state.get("done") or 0)

    if status == "idle" and not running:
        return

    st.subheader("📊 Tiến độ xử lý nền")
    pct = (done / total) if total > 0 else 0.0
    st.progress(min(1.0, max(0.0, pct)), text=f"{state.get('current', '')} ({done}/{total})")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Trạng thái", "Đang chạy ngầm" if running else status.upper())
    m2.metric("Thành công", int(state.get("ok") or 0))
    m3.metric("Đã có (Bỏ qua)", int(state.get("skipped") or 0))
    m4.metric("Lỗi", int(state.get("failed") or 0))

    if running:
        if st.button("⏹️ Dừng an toàn sau video hiện tại", key="gdb_stop_btn", use_container_width=True):
            request_stop_batch()
            st.warning("Đã gửi lệnh dừng. Worker sẽ hoàn tất video hiện tại rồi dừng gọn.")

    items = state.get("items") or []
    if items:
        st.dataframe(
            [
                {
                    "STT": x.get("stt", ""),
                    "Tên file": x.get("name", ""),
                    "Kết quả": x.get("status", ""),
                    "Chi tiết": x.get("detail", ""),
                    "Thời gian (s)": x.get("sec", 0),
                    "Link Drive Đích": x.get("url", ""),
                }
                for x in reversed(items[-50:])
            ],
            use_container_width=True,
            hide_index=True,
            column_config={"Link Drive Đích": st.column_config.LinkColumn("Mở file")},
        )


def render_gdrive_batch_page() -> None:
    st.title("📂 Xử lý Hàng loạt Video Drive (Auto Sub • Watermark • Logo)")
    st.caption(
        "Tab chuyên biệt siêu nhẹ — chỉ nạp đúng luồng xử lý Google Drive → tự tạo phụ đề, đóng Watermark nhảy vị trí, "
        "gắn Logo Sudo → lưu ngược sang thư mục Đích **giữ nguyên cấu trúc tên gốc (`1.mp4`, `2.mp4`...)**."
    )

    with st.sidebar:
        st.subheader("⚙️ Trạng thái luồng Drive")
        pf_sb = st.session_state.get("gdb_preflight")
        if pf_sb:
            st.write(f"• Drive Auth: `{pf_sb.get('auth_mode')}`")
            st.write("• FFmpeg: ✅ Sẵn sàng" if pf_sb.get("ffmpeg_ok") else "• FFmpeg: ❌ Thiếu")
            st.write("• Gemini ASR: ✅ Sẵn sàng" if pf_sb.get("gemini_ok") else "• Gemini ASR: ⚠️ Thiếu key")
            st.write("• Quyền ghi Đích: ✅ OK" if pf_sb.get("can_write_dst") else "• Quyền ghi Đích: ❌ Chưa đủ")
        else:
            st.info("Bấm **Kiểm tra kết nối** hoặc **Quét** để xem trạng thái hệ thống.")
        if is_batch_running():
            st.success("🔄 Đang có tiến trình chạy ngầm")

    # 1. Cau hinh nguon - dich
    with st.container(border=True):
        st.subheader("1️⃣ Chọn thư mục Google Drive Nguồn & Đích")
        c1, c2 = st.columns(2)
        src_url = c1.text_input("Thư mục Drive NGUỒN (Video sẵn)", value=DEFAULT_SRC_URL, key="gdb_src_url")
        dst_url = c2.text_input("Thư mục Drive ĐÍCH (Lưu kết quả giữ nguyên STT)", value=DEFAULT_DST_URL, key="gdb_dst_url")

        m_col, w_col, l_col = st.columns([1.4, 1.1, 0.9])
        mode_lbl = m_col.selectbox(
            "Chế độ xử lý",
            [
                "⚡ Hậu kỳ nhanh (Giữ hình/tiếng gốc + Auto Sub Gemini + Watermark + Logo)",
                "🎬 Full Auto Remix (Cắt cảnh + Sub + Remix tự động)",
            ],
            key="gdb_mode_sel",
        )
        mode_val = "full_remix" if "Full Auto Remix" in mode_lbl else "fast_postfx"
        wm_txt = w_col.text_input("Chữ Watermark nhảy chống reup", value="GiaDinhSuDo", key="gdb_wm_txt")
        logo_scale = int(l_col.slider("Cỡ Logo Sudo (%)", min_value=6, max_value=22, value=12, key="gdb_logo_scale"))

        o1, o2, o3, o4 = st.columns(4)
        en_sub = o1.checkbox("Tự tạo Phụ đề (Gemini ASR)", value=True, key="gdb_en_sub")
        en_wm = o2.checkbox("Đóng Watermark nhảy góc", value=True, key="gdb_en_wm")
        en_logo = o3.checkbox("Gắn Logo tròn Sudo", value=True, key="gdb_en_logo")
        overwrite_chk = o4.checkbox("Ghi đè nếu Đích đã có", value=False, key="gdb_overwrite")

        b1, b2 = st.columns([1, 1.5])
        if b1.button("🧪 Kiểm tra kết nối & Quyền ghi Drive", key="gdb_preflight_btn", use_container_width=True):
            with st.spinner("Đang kiểm tra OAuth Drive, quyền ghi thư mục Đích & FFmpeg..."):
                st.session_state["gdb_preflight"] = preflight_check_drive(src_url, dst_url)

        if b2.button("🔍 Quét & Đối chiếu Nguồn ↔ Đích", key="gdb_scan_btn", type="primary", use_container_width=True):
            with st.spinner("Đang quét danh sách video Nguồn và đối chiếu thư mục Đích..."):
                st.session_state["gdb_preflight"] = preflight_check_drive(src_url, dst_url)
                src_list = list_folder_videos(src_url)
                dst_list = list_folder_videos(dst_url)
                st.session_state["gdb_src_list"] = src_list
                st.session_state["gdb_dst_map"] = {d["name"].strip().lower(): d for d in dst_list}

    pf = st.session_state.get("gdb_preflight")
    if pf:
        if pf.get("ok"):
            st.success(
                f"✅ Sẵn sàng | Nguồn: **{pf.get('src_name') or 'OK'}** → Đích: **{pf.get('dst_name') or 'OK'}** | "
                f"Auth: `{pf.get('auth_mode')}` | FFmpeg: {'OK' if pf.get('ffmpeg_ok') else 'Thiếu'} | "
                f"Gemini: {'OK' if pf.get('gemini_ok') else 'Thiếu'}"
            )
        else:
            for err in pf.get("errors") or []:
                st.error(f"❌ {err}")
        for w in pf.get("warnings") or []:
            st.warning(f"⚠️ {w}")

    # 2. Bang doi chieu & khoi chay lo
    src_items = st.session_state.get("gdb_src_list") or []
    dst_map = st.session_state.get("gdb_dst_map") or {}
    if src_items:
        with st.container(border=True):
            st.subheader("2️⃣ Bảng đối chiếu Nguồn ↔ Đích & Chọn lô chạy")
            stts = [x["stt"] for x in src_items if x.get("stt") is not None]
            min_s = min(stts) if stts else 1
            max_s = max(stts) if stts else len(src_items)
            r1, r2, r3 = st.columns([1, 1, 1.3])
            from_s = int(r1.number_input("Từ STT", min_value=1, value=int(min_s), key="gdb_from_stt"))
            to_s = int(r2.number_input("Đến STT", min_value=1, value=int(min(min_s + 19, max_s)), key="gdb_to_stt"))
            skip_done = r3.checkbox("🚫 Ẩn & bỏ qua video đã có ở Đích", value=not overwrite_chk, key="gdb_skip_done")

            rows = []
            todo = []
            for it in src_items:
                s = it.get("stt")
                if s is not None and not (from_s <= s <= to_s):
                    continue
                exists = it["name"].strip().lower() in dst_map
                if skip_done and exists:
                    continue
                rows.append({
                    "STT": s if s is not None else "",
                    "Tên file (giữ nguyên)": it["name"],
                    "Dung lượng (MB)": it["size_mb"],
                    "Trạng thái": "✅ Đã có ở Đích" if exists else "⏳ Chưa xử lý",
                })
                if overwrite_chk or not exists:
                    todo.append(it)

            st.dataframe(rows, use_container_width=True, hide_index=True)
            st.caption(f"Đang chọn **{len(todo)}** video trong khoảng STT {from_s}–{to_s} (Tổng nguồn: {len(src_items)} | Đích đã có: {len(dst_map)}).")

            running = is_batch_running()
            if len(todo) > 0 and not running:
                if st.button(f"🚀 CHẠY NGẦM {len(todo)} VIDEO → LƯU SANG DRIVE ĐÍCH", key="gdb_start_btn", type="primary", use_container_width=True):
                    opts = {
                        "mode": mode_val,
                        "enable_sub": en_sub,
                        "enable_wm": en_wm,
                        "watermark_text": wm_txt,
                        "enable_logo": en_logo,
                        "logo_scale_pct": logo_scale,
                        "overwrite_existing": overwrite_chk,
                    }
                    if start_batch_worker(todo, dst_url, opts):
                        st.success("Đã khởi chạy luồng nền! Bạn có thể chuyển sang tab khác bình thường, tiến độ sẽ tự cập nhật bên dưới.")
                        st.rerun()

    # 3. Tien do live (tu lam moi 3s khi dang chay)
    if hasattr(st, "fragment"):
        @st.fragment(run_every=3 if is_batch_running() else None)
        def _live_frag():
            _render_live_status_block()
        _live_frag()
    else:
        _render_live_status_block()
