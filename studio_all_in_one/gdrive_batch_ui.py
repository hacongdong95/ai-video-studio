from __future__ import annotations

import streamlit as st

from studio_all_in_one.gdrive_batch_engine import (
    DEFAULT_DST_URL,
    DEFAULT_SRC_URL,
    is_batch_running,
    list_folder_videos,
    load_batch_state,
    preflight_check_drive,
    render_batch_preview_png,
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
    st.title("📂 Drive Video Batch (Auto Sub • Logo & Watermark chạy viền)")
    st.caption(
        "Tab chuyên biệt siêu nhẹ — đọc video đánh số từ Google Drive Nguồn → tự tạo Sub, cho **cả Logo lẫn Watermark chạy xung quanh viền** "
        "→ lưu ngược sang thư mục Đích **giữ nguyên cấu trúc tên gốc (`1.mp4`, `2.mp4`...)**."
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

    # 1. THU MUC GOOGLE DRIVE NGUON & DICH
    with st.container(border=True):
        st.subheader("1️⃣ Chọn thư mục Google Drive Nguồn & Đích")
        c1, c2 = st.columns(2)
        src_url = c1.text_input("Thư mục Drive NGUỒN (Video sẵn)", value=DEFAULT_SRC_URL, key="gdb_src_url")
        dst_url = c2.text_input("Thư mục Drive ĐÍCH (Lưu kết quả giữ nguyên STT)", value=DEFAULT_DST_URL, key="gdb_dst_url")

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

    # 2. TUY CHINH WATERMARK + LOGO CHAY VIEN & XEM TRUOC 9:16
    with st.container(border=True):
        st.subheader("2️⃣ Tùy chỉnh Sub • Watermark • Logo chạy viền & Xem trước 9:16")
        col_cfg, col_prev = st.columns([1.65, 1.0])

        with col_cfg:
            mode_lbl = st.selectbox(
                "Chế độ xử lý video",
                [
                    "⚡ Hậu kỳ nhanh (Giữ hình/tiếng gốc + Auto Sub Gemini + Logo & Watermark chạy viền)",
                    "🎬 Full Auto Remix (Cắt cảnh + Sub + Remix tự động)",
                ],
                key="gdb_mode_sel",
            )
            mode_val = "full_remix" if "Full Auto Remix" in mode_lbl else "fast_postfx"

            t1, t2, t3, t4 = st.columns(4)
            en_sub = t1.checkbox("Auto Sub (Gemini)", value=True, key="gdb_en_sub")
            en_wm = t2.checkbox("Watermark chữ", value=True, key="gdb_en_wm")
            en_logo = t3.checkbox("Ảnh Logo", value=True, key="gdb_en_logo")
            overwrite_chk = t4.checkbox("Ghi đè Đích", value=False, key="gdb_overwrite")

            st.markdown("**Quỹ đạo chạy xung quanh viền (dùng chung cho cả Logo & Watermark)**")
            orb1, orb2, orb3 = st.columns([1.1, 1.0, 1.1])
            orbit_speed = int(orb1.slider("Tốc độ chạy viền (px/s)", 25, 240, 95, step=5, key="gdb_orbit_speed"))
            orbit_margin = int(orb2.slider("Cách lề viền (px)", 8, 70, 24, step=2, key="gdb_orbit_margin"))
            logo_mode_lbl = orb3.selectbox("Chuyển động Logo", ["Chạy xung quanh viền", "Cố định góc dưới phải"], key="gdb_logo_mode")
            logo_mode = "fixed_br" if "Cố định" in logo_mode_lbl else "orbit"

            st.markdown("**Chỉnh sửa Watermark chữ**")
            w1, w2, w3 = st.columns([1.5, 0.7, 0.8])
            wm_txt = w1.text_input("Nội dung Watermark", value="GiaDinhSuDo", key="gdb_wm_txt")
            wm_color = w2.color_picker("Màu chữ", value="#FFFFFF", key="gdb_wm_color")
            wm_stroke = int(w3.slider("Viền chữ", 0, 4, 2, key="gdb_wm_stroke"))

            w4, w5, w6 = st.columns(3)
            wm_font_size = int(w4.slider("Cỡ chữ WM", 14, 64, 28, step=1, key="gdb_wm_fs"))
            wm_opacity = int(w5.slider("Độ mờ WM (%)", 10, 100, 65, step=5, key="gdb_wm_op"))
            wm_angle = int(w6.slider("Góc nghiêng (°)", -30, 30, 0, step=2, key="gdb_wm_ang"))

            st.markdown("**Chỉnh sửa Ảnh Logo**")
            l1, l2, l3 = st.columns([1.1, 1.1, 0.9])
            logo_scale = int(l1.slider("Cỡ Logo (% chiều rộng)", 5, 32, 13, step=1, key="gdb_logo_scale"))
            logo_opacity = int(l2.slider("Độ mờ Logo (%)", 15, 100, 88, step=5, key="gdb_logo_op"))
            logo_circular = l3.checkbox("Bo tròn Logo", value=True, key="gdb_logo_circ")

            up_logo = st.file_uploader("Tải Logo riêng (để trống = dùng Logo Sudo mặc định)", type=["png", "jpg", "jpeg", "webp"], key="gdb_up_logo")
            logo_bytes = up_logo.getvalue() if up_logo is not None else None

        preview_opts = {
            "mode": mode_val,
            "enable_sub": en_sub,
            "enable_wm": en_wm,
            "watermark_text": wm_txt,
            "wm_font_size": wm_font_size,
            "wm_color": wm_color,
            "wm_stroke": wm_stroke,
            "wm_opacity_pct": wm_opacity,
            "wm_angle": wm_angle,
            "enable_logo": en_logo,
            "logo_bytes": logo_bytes,
            "logo_scale_pct": logo_scale,
            "logo_opacity_pct": logo_opacity,
            "logo_circular": logo_circular,
            "logo_mode": logo_mode,
            "orbit_margin": orbit_margin,
            "orbit_speed": orbit_speed,
            "overwrite_existing": overwrite_chk,
        }

        with col_prev:
            st.markdown("**👁️ Xem trước tỷ lệ 9:16**")
            pv_t = float(st.slider("⏱️ Kéo xem vị trí chạy viền (giây)", 0.0, 20.0, 2.5, step=0.5, key="gdb_pv_t"))
            pv_bytes = render_batch_preview_png(preview_opts, t_preview=pv_t)
            st.image(pv_bytes, caption="Đường xanh: quỹ đạo chạy viền • Khung trắng: vùng nút Reels", width=290)

    # 3. BANG DOI CHIEU & KHOI CHAY LO
    src_items = st.session_state.get("gdb_src_list") or []
    dst_map = st.session_state.get("gdb_dst_map") or {}
    if src_items:
        with st.container(border=True):
            st.subheader("3️⃣ Bảng đối chiếu Nguồn ↔ Đích & Chọn lô chạy")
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
                    if start_batch_worker(todo, dst_url, preview_opts):
                        st.success("Đã khởi chạy luồng nền! Bạn có thể chuyển tab khác bình thường, tiến độ sẽ tự cập nhật bên dưới.")
                        st.rerun()

    if hasattr(st, "fragment"):
        @st.fragment(run_every=3 if is_batch_running() else None)
        def _live_frag():
            _render_live_status_block()
        _live_frag()
    else:
        _render_live_status_block()
