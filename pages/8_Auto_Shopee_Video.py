from __future__ import annotations

import socket
from datetime import datetime, timedelta
from pathlib import Path
import sys
import streamlit as st

_ROOT_APP = str(Path(__file__).resolve().parent.parent)
if _ROOT_APP not in sys.path:
    sys.path.insert(0, _ROOT_APP)

from studio_all_in_one.shopee_video_scheduler import (
    VN_TZ,
    add_publish_item,
    delete_publish_item,
    load_publish_items,
    lookup_video_metadata,
    now_vn,
    sync_all_recent_outputs_to_queue,
    clear_all_publish_items, toggle_platform_status,
)

st.set_page_config(
    page_title="Tab 8: Đồng bộ Video sang Điện Thoại (Shopee & TikTok)",
    page_icon="📱",
    layout="wide",
)

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "studio_all_in_one" / "output"
UPLOAD_DIR = ROOT_DIR / "studio_all_in_one" / "shopee_jobs" / "uploaded_videos"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Tu dong quet moi video moi xuat tu tat ca cac tab dua vao dau danh sach Tab 8
_newly_synced = 0  # Chi tu dong nhan video moi xuat tu cac tab, khong quet lai dong file cu


def _get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _list_recent_videos() -> list[Path]:
    vids: list[Path] = []
    seen: set[str] = set()
    for folder in (OUT_DIR, ROOT_DIR / "output", ROOT_DIR / "outputs", UPLOAD_DIR):
        if folder.exists():
            for f in folder.rglob("*.mp4"):
                if f.is_file() and f.stat().st_size > 10_000 and f.name not in seen:
                    seen.add(f.name)
                    vids.append(f)
    vids.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return vids[:50]


st.title("📱 Tab 8: Trạm Đồng Bộ Video AI sang Điện Thoại (Shopee & TikTok)")
st.caption("Tự động cập nhật video mới nhất từ mọi tab • Tự điền Tiêu đề, Caption, Mã SP khi chọn video • Tải file .mp4 về điện thoại.")

if _newly_synced > 0:
    st.toast(f"Đã tự động cập nhật {_newly_synced} video mới xuất sang Tab 8!", icon="✅")

lan_ip = _get_lan_ip()
with st.expander("📡 Hướng dẫn mở nhanh trên điện thoại để tải video về máy", expanded=False):
    st.markdown(
        f"""
        1. Đảm bảo điện thoại và máy tính đang dùng **cùng mạng Wi-Fi**.
        2. Trên máy tính chạy app bằng lệnh: `streamlit run app_studio.py --server.address 0.0.0.0` (hoặc `app.py`).
        3. Mở **Chrome / Safari** trên điện thoại và truy cập địa chỉ: **`http://{lan_ip}:8501/Auto_Shopee_Video`**
        4. Bấm nút **⬇️ Tải video gốc (.mp4) về điện thoại** ở danh sách bên dưới để lưu thẳng vào Thư viện ảnh.
        """
    )

st.subheader("1️⃣ Thêm / Cập nhật thông tin video vào hàng đợi đăng điện thoại")
col_src1, col_src2 = st.columns([1.2, 1])

recent_videos = _list_recent_videos()
selected_video_path: Path | None = None

with col_src1:
    if recent_videos:
        labels = [
            f"{v.name} ({v.stat().st_size / (1024*1024):.1f} MB • {datetime.fromtimestamp(v.stat().st_mtime, VN_TZ).strftime('%d/%m %H:%M')})"
            for v in recent_videos
        ]
        idx_pick = st.selectbox(
            "Chọn video đã xuất trên máy tính",
            range(len(recent_videos)),
            format_func=lambda i: labels[i],
            key="sh8_pick_existing",
        )
        selected_video_path = recent_videos[idx_pick]
    else:
        st.info("Chưa có file .mp4 nào trong thư mục output. Bạn có thể tải video lên ở ô bên cạnh.")

with col_src2:
    up_vid = st.file_uploader("Hoặc tải thêm video .mp4 từ máy", type=["mp4", "mov"], key="sh8_upload_vid")
    if up_vid is not None:
        save_up = UPLOAD_DIR / up_vid.name
        save_up.write_bytes(up_vid.getvalue())
        selected_video_path = save_up
        st.success(f"Đã nạp video: {up_vid.name}")

# Tu dong nap Tieu de, Caption, Ten/Ma SP khi nguoi dung doi video chon hoac upload file khac
_active_vid_key = str(selected_video_path.resolve()) if (selected_video_path and selected_video_path.exists()) else ""
if _active_vid_key and st.session_state.get("sh8_last_loaded_vid") != _active_vid_key:
    _meta = lookup_video_metadata(selected_video_path)
    st.session_state["sh8_form_title"] = _meta.get("title", "")
    st.session_state["sh8_form_caption"] = _meta.get("caption", "")
    st.session_state["sh8_form_product"] = _meta.get("product_ref", "")
    st.session_state["sh8_last_loaded_vid"] = _active_vid_key

f_title = st.text_input(
    "Tiêu đề / Hook video",
    key="sh8_form_title",
    placeholder="VD: Bí kíp khử mùi phòng tắm thơm như khách sạn",
)
f_caption = st.text_area(
    "Caption + Hashtag đăng Shopee Video & TikTok",
    height=110,
    key="sh8_form_caption",
    placeholder="Nhập nội dung mô tả kèm hashtag #review #giadinhsudo #shopeevideo...",
)
c_prod, c_time = st.columns([1.3, 1])
with c_prod:
    f_product = st.text_input(
        "Tên / Mã sản phẩm gắn giỏ hàng",
        key="sh8_form_product",
        placeholder="VD: Sáp thơm phòng Nhật Bản - Link số 12",
    )
with c_time:
    default_slot = (now_vn() + timedelta(minutes=30)).strftime("%d/%m/%Y %H:%M")
    f_sched = st.text_input("Khung giờ dự kiến đăng", value=default_slot, key="sh8_form_sched")

if st.button("➕ Lưu / Cập nhật vào Trạm Đồng Bộ Điện Thoại", type="primary", use_container_width=True, key="sh8_save_btn"):
    if selected_video_path is None or not selected_video_path.exists():
        st.error("Vui lòng chọn hoặc tải lên một file video hợp lệ trước khi lưu.")
    else:
        add_publish_item(
            video_path=str(selected_video_path),
            title=f_title or selected_video_path.stem,
            caption=f_caption,
            product_ref=f_product,
            schedule_str=f_sched,
            dedupe_by_filename=True,
        )
        st.success("Đã cập nhật video & thông tin đăng lên đầu danh sách đồng bộ điện thoại!")
        st.rerun()

st.divider()
h_col1, h_col2, h_col3 = st.columns([2.6, 1, 1])
with h_col1:
    st.subheader("2️⃣ Danh sách video sẵn sàng tải & đăng trên điện thoại")
with h_col2:
    if st.button("🔄 Quét video mới", use_container_width=True, key="sh8_refresh_btn"):
        sync_all_recent_outputs_to_queue(limit=10)
        st.rerun()
with h_col3:
    if st.button("🗑️ Xóa tất cả", use_container_width=True, key="sh8_clear_all_btn"):
        clear_all_publish_items()
        st.rerun()

items = load_publish_items()
if not items:
    st.info("Danh sách đang trống. Hãy xuất video ở bất kỳ tab nào hoặc chọn video ở mục 1️⃣.")
else:
    for idx_it, it in enumerate(items):
        item_id = it.get("id", "")
        v_path = Path(str(it.get("video_path", "")))
        sh_done = bool(it.get("shopee_posted", False))
        tt_done = bool(it.get("tiktok_posted", False))
        badge_sh = "✅ Đã đăng Shopee" if sh_done else "⏳ Chờ Shopee"
        badge_tt = "✅ Đã đăng TikTok" if tt_done else "⏳ Chờ TikTok"
        src_badge = f" • Nguồn: {it.get('source_tab')}" if it.get("source_tab") else ""
        newest_tag = " 🆕 MỚI NHẤT" if idx_it == 0 else ""

        with st.container(border=True):
            st.markdown(f"### 🎬 {it.get('title') or v_path.name}{newest_tag}")
            st.caption(f"📁 `{v_path.name}` | 🕒 {it.get('schedule_str', '')}{src_badge} | {badge_sh} | {badge_tt}")

            c_vid, c_copy = st.columns([1, 1.35])
            with c_vid:
                if v_path.exists():
                    st.video(str(v_path))
                    st.download_button(
                        label="⬇️ Tải video gốc (.mp4) về điện thoại",
                        data=v_path.read_bytes(),
                        file_name=v_path.name,
                        mime="video/mp4",
                        key=f"dl_{item_id}",
                        use_container_width=True,
                        type="primary",
                    )
                else:
                    st.warning(f"Không tìm thấy file video trên ổ đĩa: {v_path.name}")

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
                    if st.button(
                        "↩️ Bỏ tick Shopee" if sh_done else "🧡 Xong Shopee",
                        key=f"sh_{item_id}",
                        use_container_width=True,
                    ):
                        toggle_platform_status(item_id, "shopee")
                        st.rerun()
                with b2:
                    if st.button(
                        "↩️ Bỏ tick TikTok" if tt_done else "🖤 Xong TikTok",
                        key=f"tt_{item_id}",
                        use_container_width=True,
                    ):
                        toggle_platform_status(item_id, "tiktok")
                        st.rerun()
                with b3:
                    if st.button("🗑️ Xóa", key=f"del_{item_id}", use_container_width=True):
                        delete_publish_item(item_id)
                        st.rerun()
