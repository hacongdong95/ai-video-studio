import streamlit as st

st.set_page_config(page_title="AI Video Studio", page_icon="🎬", layout="wide")

pages = [
    st.Page("pages/6_Remix_Video_AI.py", title="1. Remix Video AI", icon="🔁", default=True),
    st.Page("pages/7_Auto_Facebook_Reels.py", title="2. Auto Facebook Reels", icon="📱"),
    st.Page("pages/8_Auto_Shopee_Video.py", title="3. Auto Shopee Video", icon="🛒"),
    st.Page("pages/9_Admin_Cau_Hinh.py", title="4. Admin Cấu Hình", icon="⚙️"),
]

pg = st.navigation(pages)
pg.run()
