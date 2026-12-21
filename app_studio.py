from pathlib import Path
import streamlit as st
from studio_all_in_one.perf_turbo import install_turbo; install_turbo()

st.set_page_config(page_title="AI Video Studio", page_icon="🎬", layout="wide")

VIEWS_DIR = Path(__file__).resolve().parent / "views"

pages = [
    st.Page(str(VIEWS_DIR / "1_Remix_Video_AI.py"), title="1. Remix Video AI", icon="🔁", default=True),
    st.Page(str(VIEWS_DIR / "2_Auto_Facebook_Reels.py"), title="2. Auto Facebook Reels", icon="📱"),
    st.Page(str(VIEWS_DIR / "3_Auto_Shopee_Video.py"), title="3. Auto Shopee Video", icon="🛒"),
    st.Page(str(VIEWS_DIR / "4_Douyin_Viet_Hoa.py"), title="4. Douyin Việt Hóa AI", icon="🇨🇳"),
    st.Page(str(VIEWS_DIR / "6_Auto_Shopee_Drive_Reels.py"), title="5. Auto Shopee Drive → Reels", icon="🛒"),
    st.Page(str(VIEWS_DIR / "7_TikTok_Batch_Remix.py"), title="6. TikTok Batch Remix", icon="🎵"),
    st.Page(str(VIEWS_DIR / "8_Product_Mashup_Shopee.py"), title="7. Product Mashup Shopee", icon="🔥"),
    st.Page(str(VIEWS_DIR / "5_Admin_Cau_Hinh.py"), title="8. Admin Cấu Hình", icon="⚙️"),
]

pg = st.navigation(pages, position="sidebar")
pg.run()