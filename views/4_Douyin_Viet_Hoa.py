import tempfile
from pathlib import Path
import streamlit as st
from studio_all_in_one.douyin_processor import (
    analyze_and_translate_douyin,
    download_douyin_no_wm,
    parse_douyin_links,
    render_douyin_video,
)
from studio_all_in_one.product_namer import extract_product_label_and_stem

st.title("🇨🇳 4. Douyin Việt Hóa AI (Dán 1–4 Link Tự Tải • Dịch Việt • Che Sub Cũ)")
st.caption("Dán 1–4 link video Douyin → Tự tải video không logo, tách & dịch sub Trung sang kịch bản KOC Việt, che khít sub cũ, lồng giọng đọc 1.15x, gắn logo góc dưới phải & đẩy ngầm lên Google Drive.")

OUT_DIR = Path("output") / "douyin_out"
OUT_DIR.mkdir(parents=True, exist_ok=True)
WORK_DIR = Path(tempfile.gettempdir()) / "douyin_tab4_work"
WORK_DIR.mkdir(parents=True, exist_ok=True)

tab_links, tab_file = st.tabs([
    "🔗 Dán 1–4 Link Douyin → Tự Tải & Việt Hóa Hàng Loạt",
    "📁 Tải File Video Từ Máy & Chỉnh Tay Từng Câu Sub",
])

with tab_links:
    raw_links = st.text_area(
        "Dán 1 đến 4 link video Douyin (hỗ trợ dán nguyên câu chia sẻ copy từ app Douyin):",
        placeholder="https://v.douyin.com/iRNBho6/\n8.92 复制打开抖音... https://v.douyin.com/xxxxxx/",
        height=115,
        key="dy_links_box",
    )
    c1, c2, c3 = st.columns([1.4, 1.2, 1.4])
    with c1:
        plat = st.selectbox("Nền tảng mục tiêu:", ["Shopee Video & Reels", "Shopee Video (Giỏ hàng trái)", "Facebook Reels (Bình luận ghim)"], key="dy_plat")
    with c2:
        voice = st.selectbox("Giọng đọc AI:", ["vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural"], format_func=lambda v: "Nữ KOC (Hoài My)" if "HoaiMy" in v else "Nam Review (Nam Minh)", key="dy_voice")
    with c3:
        rate = st.slider("Tốc độ đọc (%):", 5, 25, 15, 5, key="dy_rate")

    ca, cb = st.columns([1, 2.5])
    with ca:
        flip = st.checkbox("Lật ngang nhẹ chống trùng lặp", value=False, key="dy_flip")
    with cb:
        note = st.text_input("Ghi chú thêm cho AI (tùy chọn):", placeholder="VD: Nhấn mạnh lực hút mạnh, đang giảm giá...", key="dy_note")

    urls = parse_douyin_links(raw_links)
    if raw_links.strip():
        st.caption(f"🔎 Nhận diện **{len(urls)}** link Douyin/TikTok hợp lệ (tối đa 4 link/lượt).")

    if st.button("🚀 Tự Tải & Việt Hóa Toàn Bộ Link Douyin Ngay", type="primary", use_container_width=True, key="dy_run_all"):
        if not urls:
            st.warning("Bạn chưa dán link Douyin hợp lệ nào.")
        else:
            targets = urls[:4]
            results = []
            bar = st.progress(0, text="Đang bắt đầu tải & Việt hóa...")
            for idx, u in enumerate(targets, 1):
                bar.progress((idx - 1) / len(targets), text=f"[{idx}/{len(targets)}] Đang tải video từ link...")
                dl = download_douyin_no_wm(u, WORK_DIR, idx=idx)
                if not dl.get("ok"):
                    results.append({"url": u, "ok": False, "error": dl.get("error")})
                    continue

                bar.progress((idx - 0.65) / len(targets), text=f"[{idx}/{len(targets)}] AI đang nghe thoại & dịch sub Trung → Việt...")
                ai = analyze_and_translate_douyin(dl["video_path"], platform_target=plat, note=note)
                if not ai.get("ok"):
                    results.append({"url": u, "ok": False, "error": ai.get("error")})
                    continue

                prod_label, file_stem = extract_product_label_and_stem(ai.get("full_vietnamese_script", ""), ai.get("product_name", ""))
                out_mp4 = OUT_DIR / f"{file_stem}_{idx}.mp4"

                bar.progress((idx - 0.30) / len(targets), text=f"[{idx}/{len(targets)}] Đang che sub cũ, lồng giọng Việt & gắn logo...")
                rnd = render_douyin_video(
                    input_video=dl["video_path"],
                    srt_text=ai["srt_text"],
                    full_script=ai["full_vietnamese_script"],
                    output_video=str(out_mp4),
                    cover_y_pct=ai["old_sub_y_pct"],
                    cover_h_pct=ai["old_sub_height_pct"],
                    voice_name=voice,
                    voice_rate_pct=rate,
                    mirror_flip=flip,
                )
                if rnd.get("ok"):
                    st.session_state["product_name"] = prod_label
                    try:
                        from studio_all_in_one.gdrive_sync import save_auto_ai_product_bundle_to_gdrive
                        save_auto_ai_product_bundle_to_gdrive(str(out_mp4), source_tab="tab4")
                    except Exception:
                        pass
                    results.append({"url": u, "ok": True, "product_name": prod_label, "video_path": str(out_mp4), "script": ai["full_vietnamese_script"], "y": ai["old_sub_y_pct"]})
                else:
                    results.append({"url": u, "ok": False, "error": rnd.get("error")})
            bar.progress(1.0, text="Hoàn tất!")
            st.session_state["dy_results"] = results

    for idx, it in enumerate(st.session_state.get("dy_results") or [], 1):
        if it.get("ok") and Path(it["video_path"]).exists():
            vp = Path(it["video_path"])
            st.success(f"✅ **Video #{idx} — {it['product_name']}** (Che sub tại Y={it['y']}% • Đã lưu Drive `04_Douyin_Viet_Hoa`)")
            cv, ci = st.columns([1.2, 1.8])
            with cv:
                st.video(str(vp))
            with ci:
                st.text_area(f"Kịch bản Việt #{idx}:", value=it["script"], height=105, key=f"dy_sc_{idx}_{vp.stem}")
                st.download_button(f"⬇️ Tải Video ({vp.name})", data=vp.read_bytes(), file_name=vp.name, mime="video/mp4", use_container_width=True, key=f"dy_dl_{idx}_{vp.stem}")
        else:
            st.error(f"❌ Link #{idx}: {it.get('error')}")

with tab_file:
    up = st.file_uploader("Tải file video Douyin (.mp4 / .mov) từ máy:", type=["mp4", "mov", "webm"], key="dy_file_up")
    if up is not None:
        in_p = WORK_DIR / up.name
        in_p.write_bytes(up.getvalue())
        if st.button("🔍 Bước 1: AI Tách Sub Trung & Dịch Tiếng Việt", type="primary", use_container_width=True, key="dy_f_ana"):
            with st.spinner("Đang phân tích audio & khung hình Douyin..."):
                res = analyze_and_translate_douyin(str(in_p), platform_target=plat, note=note)
            if res.get("ok"):
                st.session_state["dy_f_res"] = res
                st.session_state["dy_f_prod"] = res["product_name"]
                st.session_state["dy_f_sc"] = res["full_vietnamese_script"]
                st.session_state["dy_f_srt"] = res["srt_text"]
                st.session_state["dy_f_y"] = res["old_sub_y_pct"]
                st.session_state["dy_f_h"] = res["old_sub_height_pct"]
                st.success(f"Đã tách xong: **{res['product_name']}** (Y={res['old_sub_y_pct']}%)")
            else:
                st.error(res.get("error"))

    f_res = st.session_state.get("dy_f_res")
    if up is not None and isinstance(f_res, dict) and f_res.get("ok"):
        p_name = st.text_input("Tên sản phẩm:", key="dy_f_prod")
        cy, ch = st.columns(2)
        with cy:
            vy = st.slider("Tọa độ Y hộp che (%):", 55, 90, int(st.session_state.get("dy_f_y", 78)), key="dy_f_vy")
        with ch:
            vh = st.slider("Chiều cao hộp che (%):", 8, 22, int(st.session_state.get("dy_f_h", 12)), key="dy_f_vh")
        sc_ed = st.text_area("Lời thoại tiếng Việt (TTS):", height=90, key="dy_f_sc")
        srt_ed = st.text_area("Phụ đề .SRT tiếng Việt:", height=130, key="dy_f_srt")
        if st.button("🎬 Bước 2: Xuất Video Douyin Việt Hóa", type="primary", use_container_width=True, key="dy_f_rnd"):
            prod_label, file_stem = extract_product_label_and_stem(sc_ed, p_name)
            out_mp4 = OUT_DIR / f"{file_stem}.mp4"
            with st.spinner("Đang xuất video..."):
                ro = render_douyin_video(str(in_p), srt_ed, sc_ed, str(out_mp4), cover_y_pct=vy, cover_h_pct=vh, voice_name=voice, voice_rate_pct=rate, mirror_flip=flip)
            if ro.get("ok"):
                st.session_state["dy_f_last"] = str(out_mp4)
                st.session_state["product_name"] = prod_label
                try:
                    from studio_all_in_one.gdrive_sync import save_auto_ai_product_bundle_to_gdrive
                    save_auto_ai_product_bundle_to_gdrive(str(out_mp4), source_tab="tab4")
                except Exception:
                    pass
                st.success(f"Xuất thành công: `{out_mp4.name}`")
            else:
                st.error(ro.get("error"))

    lv = st.session_state.get("dy_f_last")
    if lv and Path(lv).exists():
        st.video(lv)
        st.download_button("⬇️ Tải Video về máy", data=Path(lv).read_bytes(), file_name=Path(lv).name, mime="video/mp4", use_container_width=True, key="dy_f_dl")
