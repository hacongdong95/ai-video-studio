import streamlit as st

st.set_page_config(page_title="AI Video Studio", page_icon="🎬", layout="wide")

pages = [
    st.Page("pages/1_Remix_Video_AI.py", title="1. Remix Video AI", icon="🔁", default=True),
    st.Page("pages/2_Auto_Facebook_Reels.py", title="2. Auto Facebook Reels", icon="📱"),
    st.Page("pages/3_Auto_Shopee_Video.py", title="3. Auto Shopee Video", icon="🛒"),
    st.Page("pages/4_Douyin_Viet_Hoa.py", title="4. Douyin Việt Hóa AI", icon="🇨🇳"),
    st.Page("pages/6_Auto_Shopee_Drive_Reels.py", title="5. Auto Shopee Drive → Reels", icon="🛒"),
    st.Page("pages/7_Drive_Video_Batch.py", title="Drive Video Batch (Sub/WM)", icon="📂"),
    st.Page("pages/7_Drive_Video_Batch.py", title="Drive Video Batch (Sub/WM)", icon="📂"),
    st.Page("pages/5_Admin_Cau_Hinh.py", title="6. Admin Cấu Hình", icon="⚙️"),
]

pg = st.navigation(pages, position="sidebar")
pg.run()
