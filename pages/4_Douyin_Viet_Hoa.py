import re
import tempfile
from datetime import datetime
from pathlib import Path
import streamlit as st

from studio_all_in_one.douyin_processor import (
    download_douyin_video_from_link,
    extract_and_translate_douyin_video,
    parse_douyin_links_from_text,
    render_douyin_localized_video,
)

st.title("🇨🇳 4. Douyin Việt Hóa AI (Dán Link Tự Tải • Dịch Việt • Che Sub Cũ)")
st.caption("Chỉ cần dán 1–4 link video Douyin → Hệ thống tự tải video không logo, tách & dịch sub Trung sang kịch bản KOC Việt, che khít sub cũ, lồng giọng đọc 1.15x & đẩy ngầm lên Google Drive.")

OUT_DIR = Path("output") / "douyin_out"
OUT_DIR.mkdir(parents=True, exist_ok=True)
WORK_DIR = Path(tempfile.gettempdir()) / "douyin_tab4_work"
WORK_DIR.mkdir(parents=True, exist_ok=True)

tab_batch_link, tab_manual_file = st.tabs([
    "🔗 Dán 3–4 Link Douyin → Tự Tải & Việt Hóa Hàng Loạt (Khuyên dùng)",
    "📁 Tải File Video Từ Máy & Chỉnh Tay Từng Câu Sub",
])

with tab_batch_link:
    raw_links_input = st.text_area(
        "Dán 1 đến 4 link video Douyin vào đây (hỗ trợ dán nguyên câu chia sẻ copy từ app Douyin):",
        placeholder=(
            "Ví dụ:\n"
            "https://v.douyin.com/iRNBho6/\n"
            "8.92 复制打开抖音，看看【好物推荐】的作品 https://v.douyin.com/xxxxxx/\n"
            "https://www.douyin.com/video/7390000000000000000"
        ),
        height=120,
        key="dy_batch_links_text",
    )

    c_b1, c_b2, c_b3 = st.columns([1.4, 1.2, 1.4])
    with c_b1:
        batch_plat = st.selectbox(
            "Nền tảng mục tiêu:",
            ["Shopee Video & Reels", "Shopee Video (Kêu gọi giỏ hàng trái)", "Facebook Reels (Kêu gọi bình luận)"],
            key="dy_batch_plat",
        )
    with c_b2:
        batch_voice = st.selectbox(
            "Giọng đọc AI:",
            ["vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural"],
            format_func=lambda v: "Nữ KOC (Hoài My)" if "HoaiMy" in v else "Nam Review (Nam Minh)",
            key="dy_batch_voice",
        )
    with c_b3:
        batch_rate = st.slider("Tốc độ đọc (%):", min_value=5, max_value=25, value=15, step=5, key="dy_batch_rate")

    c_opt1, c_opt2, c_opt3 = st.columns(3)
    with c_opt1:
        batch_logo = st.checkbox("Chèn logo góc dưới phải", value=True, key="dy_batch_logo")
    with c_opt2:
        batch_flip = st.checkbox("Lật ngang nhẹ chống trùng lặp", value=False, key="dy_batch_flip")
    with c_opt3:
        batch_note = st.text_input("Ghi chú cho AI (tùy chọn):", placeholder="VD: Nhấn mạnh giá hời, bền đẹp...", key="dy_batch_note")

    parsed_urls = parse_douyin_links_from_text(raw_links_input)
    if raw_links_input.strip():
        st.caption(f"🔎 Đã nhận diện **{len(parsed_urls)}** link hợp lệ" + (" (sẽ xử lý tối đa 4 link đầu tiên mỗi lượt)." if len(parsed_urls) > 4 else "."))

    if st.button("🚀 Tự Tải & Việt Hóa Toàn Bộ Link Douyin Ngay", type="primary", use_container_width=True, key="dy_btn_run_batch"):
        if not parsed_urls:
            st.warning("Bạn chưa dán link Douyin hợp lệ nào ở ô phía trên.")
        else:
            target_urls = parsed_urls[:4]
            batch_results = []
            prog_bar = st.progress(0, text="Đang khởi động luồng tải & Việt hóa Douyin...")

            for idx, u in enumerate(target_urls, 1):
                prog_bar.progress((idx - 1) / len(target_urls), text=f"[{idx}/{len(target_urls)}] Đang tải video từ link: {u[:45]}...")
                dl_res = download_douyin_video_from_link(u, WORK_DIR, idx=idx)
                if not dl_res.get("ok"):
                    batch_results.append({"url": u, "ok": False, "error": dl_res.get("error", "Lỗi tải video")})
                    continue

                src_vp = dl_res["video_path"]
                prog_bar.progress((idx - 0.65) / len(target_urls), text=f"[{idx}/{len(target_urls)}] AI đang nghe thoại & dịch sub Trung → Việt...")
                ai_res = extract_and_translate_douyin_video(
                    src_vp,
                    platform_target=batch_plat,
                    custom_note=batch_note,
                )
                if not ai_res.get("ok"):
                    batch_results.append({"url": u, "ok": False, "error": ai_res.get("error", "Lỗi AI dịch sub")})
                    continue

                prod_name = ai_res.get("product_name") or f"Douyin_San_Pham_{idx}"
                slug = re.sub(r"[^a-zA-Z0-9]+", "_", prod_name.strip()).strip("_") or f"douyin_{idx}"
                out_mp4 = OUT_DIR / f"douyin_{slug}_{datetime.now().strftime('%H%M%S')}_{idx}.mp4"

                prog_bar.progress((idx - 0.30) / len(target_urls), text=f"[{idx}/{len(target_urls)}] Đang che sub Trung cũ, lồng giọng Việt & gắn logo...")
                rnd_res = render_douyin_localized_video(
                    input_video=src_vp,
                    srt_text=ai_res.get("srt_text", ""),
                    full_script=ai_res.get("full_vietnamese_script", ""),
                    output_video=str(out_mp4),
                    cover_y_pct=int(ai_res.get("old_sub_y_pct", 78)),
                    cover_h_pct=int(ai_res.get("old_sub_height_pct", 12)),
                    box_opacity=0.88,
                    voice_name=batch_voice,
                    voice_rate_pct=batch_rate,
                    add_tts_voice=True,
                    add_brand_logo=batch_logo,
                    mirror_flip=batch_flip,
                )
                if rnd_res.get("ok"):
                    st.session_state["product_name"] = prod_name
                    try:
                        from studio_all_in_one.gdrive_sync import enqueue_background_gdrive_sync
                        enqueue_background_gdrive_sync(str(out_mp4), tab_key="tab4", force=True)
                    except Exception:
                        pass
                    batch_results.append({
                        "url": u,
                        "ok": True,
                        "product_name": prod_name,
                        "video_path": str(out_mp4),
                        "script": ai_res.get("full_vietnamese_script", ""),
                        "cover_y": ai_res.get("old_sub_y_pct", 78),
                    })
                else:
                    batch_results.append({"url": u, "ok": False, "error": rnd_res.get("error", "Lỗi render video")})

            prog_bar.progress(1.0, text="Hoàn tất xử lý toàn bộ danh sách link Douyin!")
            st.session_state["dy_batch_results"] = batch_results

    saved_batch = st.session_state.get("dy_batch_results") or []
    if saved_batch:
        st.divider()
        st.subheader("📦 Kết Quả Việt Hóa Tự Động Từ Link Douyin")
        for r_idx, item in enumerate(saved_batch, 1):
            if item.get("ok") and Path(item["video_path"]).exists():
                vp_item = Path(item["video_path"])
                st.success(f"✅ **Video #{r_idx} — {item['product_name']}** (Vị trí che sub cũ: Y={item['cover_y']}% • Đã đẩy ngầm vào `04_Douyin_Viet_Hoa`)")
                col_v, col_info = st.columns([1.2, 1.8])
                with col_v:
                    st.video(str(vp_item))
                with col_info:
                    st.text_area(
                        f"Lời thoại KOC Việt #{r_idx}:",
                        value=item.get("script", ""),
                        height=110,
                        key=f"dy_res_sc_{r_idx}_{vp_item.stem}",
                    )
                    st.download_button(
                        f"⬇️ Tải Video #{r_idx} ({vp_item.name})",
                        data=vp_item.read_bytes(),
                        file_name=vp_item.name,
                        mime="video/mp4",
                        use_container_width=True,
                        key=f"dy_res_dl_{r_idx}_{vp_item.stem}",
                    )
            else:
                st.error(f"❌ **Link #{r_idx}** (`{item.get('url', '')}`): {item.get('error', 'Không xử lý được')}")

with tab_manual_file:
    up_file = st.file_uploader(
        "Tải file video Douyin (.mp4 / .mov) có sẵn trên máy:",
        type=["mp4", "mov", "webm"],
        key="dy_tab4_uploader",
    )

    if up_file is not None:
        in_vid_path = WORK_DIR / up_file.name
        in_vid_path.write_bytes(up_file.getvalue())

        if st.button("🔍 Bước 1: AI Tách Sub Trung, Đo Tọa Độ Che & Dịch Tiếng Việt", type="primary", use_container_width=True, key="dy_tab4_btn_analyze"):
            with st.spinner("Gemini đang nghe thoại tiếng Trung, quét chữ Hoa trên khung hình và viết kịch bản KOC Việt..."):
                res = extract_and_translate_douyin_video(str(in_vid_path), platform_target=batch_plat, custom_note=batch_note)
            if res.get("ok"):
                st.session_state["dy_tab4_analysis"] = res
                st.session_state["dy_tab4_prod_name"] = res.get("product_name", "")
                st.session_state["dy_tab4_script"] = res.get("full_vietnamese_script", "")
                st.session_state["dy_tab4_srt"] = res.get("srt_text", "")
                st.session_state["dy_tab4_y_pct"] = int(res.get("old_sub_y_pct", 78))
                st.session_state["dy_tab4_h_pct"] = int(res.get("old_sub_height_pct", 12))
                st.success(f"Đã phân tích xong! Sản phẩm: **{res.get('product_name')}** | Tọa độ che sub cũ: **Y = {res.get('old_sub_y_pct')}%**")
            else:
                st.error(f"Lỗi phân tích: {res.get('error')}")

    analysis = st.session_state.get("dy_tab4_analysis")
    if up_file is not None and isinstance(analysis, dict) and analysis.get("ok"):
        prod_name = st.text_input("Tên sản phẩm:", key="dy_tab4_prod_name")
        c_y, c_h, c_op = st.columns(3)
        with c_y:
            cover_y = st.slider("Tọa độ Y hộp che (%):", 55, 90, int(st.session_state.get("dy_tab4_y_pct", 78)), key="dy_tab4_cover_y")
        with c_h:
            cover_h = st.slider("Chiều cao hộp che (%):", 8, 22, int(st.session_state.get("dy_tab4_h_pct", 12)), key="dy_tab4_cover_h")
        with c_op:
            box_op = st.slider("Độ đậm nền che:", 0.60, 1.00, 0.88, 0.04, key="dy_tab4_box_op")

        edited_script = st.text_area("Lời thoại tiếng Việt (TTS):", height=90, key="dy_tab4_script")
        edited_srt = st.text_area("Phụ đề .SRT tiếng Việt:", height=130, key="dy_tab4_srt")

        if st.button("🎬 Bước 2: Xuất Video Douyin Việt Hóa", type="primary", use_container_width=True, key="dy_tab4_btn_render"):
            slug = re.sub(r"[^a-zA-Z0-9]+", "_", prod_name.strip()).strip("_") or "douyin_vi"
            out_mp4 = OUT_DIR / f"douyin_{slug}_{datetime.now().strftime('%H%M%S')}.mp4"
            with st.spinner("Đang xuất video Douyin Việt hóa..."):
                r_out = render_douyin_localized_video(
                    input_video=str(in_vid_path),
                    srt_text=edited_srt,
                    full_script=edited_script,
                    output_video=str(out_mp4),
                    cover_y_pct=cover_y,
                    cover_h_pct=cover_h,
                    box_opacity=box_op,
                    voice_name=batch_voice,
                    voice_rate_pct=batch_rate,
                    add_tts_voice=True,
                    add_brand_logo=batch_logo,
                    mirror_flip=batch_flip,
                )
            if r_out.get("ok"):
                st.session_state["dy_tab4_last_video"] = str(out_mp4)
                st.session_state["product_name"] = prod_name
                try:
                    from studio_all_in_one.gdrive_sync import enqueue_background_gdrive_sync
                    enqueue_background_gdrive_sync(str(out_mp4), tab_key="tab4", force=True)
                except Exception:
                    pass
                st.success(f"Xuất thành công: `{out_mp4.name}`")
            else:
                st.error(f"Lỗi xuất video: {r_out.get('error')}")

    last_v = st.session_state.get("dy_tab4_last_video")
    if last_v and Path(last_v).exists():
        st.video(last_v)
        st.download_button(
            "⬇️ Tải Video về máy",
            data=Path(last_v).read_bytes(),
            file_name=Path(last_v).name,
            mime="video/mp4",
            use_container_width=True,
            key="dy_tab4_dl_btn",
        )
