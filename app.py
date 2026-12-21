import streamlit as st

st.set_page_config(page_title="AI Video Studio", page_icon="🎬", layout="wide")

pages = [
    st.Page("views/1_Remix_Video_AI.py", title="1. Remix Video AI", icon="🔁", default=True),
    st.Page("views/2_Auto_Facebook_Reels.py", title="2. Auto Facebook Reels", icon="📱"),
    st.Page("views/3_Auto_Shopee_Video.py", title="3. Auto Shopee Video", icon="🛒"),
    st.Page("views/4_Douyin_Viet_Hoa.py", title="4. Douyin Việt Hóa AI", icon="🇨🇳"),
    st.Page("views/5_Admin_Cau_Hinh.py", title="5. Admin Cấu Hình", icon="⚙️"),
]

pg = st.navigation(pages, position="sidebar")
pg.run()
