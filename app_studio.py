import hashlib

# _VN_TZ_BOOTSTRAP_
import os as _os_tz
import time as _time_tz
from datetime import datetime as _dt_tz, timezone as _tz_tz, timedelta as _td_tz
_os_tz.environ["TZ"] = "Asia/Ho_Chi_Minh"
if hasattr(_time_tz, "tzset"):
    try:
        _time_tz.tzset()
    except Exception:
        pass
VN_TZ = _tz_tz(_td_tz(hours=7))
def now_vn() -> _dt_tz:
    return _dt_tz.now(VN_TZ)
# _END_VN_TZ_BOOTSTRAP_

import io
import json
import shutil
import time
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

import streamlit as st

from core.ai_writer import generate_ai_affiliate_pack, generate_offline_pack, normalize_hashtags
from core.avatar_engine import check_colab_server, generate_avatar_via_colab, generate_talking_avatar_video
from core.config import (
    ASSETS_FONTS_DIR,
    ASSETS_MUSIC_DIR,
    AUDIO_EXTS,
    AVATAR_ACTION_PROMPTS,
    AVATAR_MODELS,
    DEFAULT_SITE_CONFIG,
    EDGE_VOICE_PRESETS,
    ELEVENLABS_MODELS,
    ELEVENLABS_VOICES,
    FORMATS,
    FPT_VOICES,
    GEMINI_MODELS,
    IMAGE_EXTS,
    TMP_DIR,
    VBEE_VOICES,
    VIDEO_EXTS,
    VIETTEL_VOICES,
    VOCAL_EQ_PRESETS,
    get_secret,
    load_site_config,
    load_stats,
    record_stat,
    save_site_config,
)
from core.preset_manager import (
    delete_channel_preset,
    delete_section_preset,
    export_presets_json,
    import_presets_json,
    load_presets,
    save_channel_preset,
    save_section_preset,
    set_default_channel,
)
from core.script_gen import clean_text, split_sentences
from core.subtitle_engine import (
    OverlayCompositor,
    build_cues_from_tts_segments,
    build_cues_from_whisper,
    list_fonts,
    render_layout_preview,
    whisper_available,
)
from core.tts_engine import (
    create_voice_with_timings,
    fetch_elevenlabs_voices,
    mix_voice_and_bgm,
    piper_available,
    prepare_uploaded_voice,
    synth_preview_wav,
)
from core.video_engine import (
    build_avatar_fullscreen_track,
    build_avatar_pip_track,
    build_remix_track,
    build_slideshow_track,
    list_media,
    render_final_video,
)

try:
    from streamlit_paste_button import paste_image_button
except ImportError:
    paste_image_button = None

SITE_CFG = load_site_config()
DEFAULTS = SITE_CFG["defaults"]
PRESETS_DATA = load_presets()

st.set_page_config(page_title=SITE_CFG["site_title"], layout="wide")

# --- BAO MAT GIAO DIEN: AN MANAGE APP / TOOLBAR / VIEW SOURCE ---
st.markdown(
    """
    <style>
    /* Giu lai stToolbar de hien nut mo menu trai tren dien thoai */
    [data-testid="stDecoration"] {display: none !important;}
    [data-testid="stStatusWidget"] {display: none !important;}
    #MainMenu {visibility: hidden !important; display: none !important;}
    footer {visibility: hidden !important; display: none !important;}
    .stAppDeployButton {display: none !important;}
    div[class*="viewerBadge_container"] {display: none !important;}
    div[class*="styles_viewerBadge"] {display: none !important;}
    button[title="Manage app"] {display: none !important;}
    </style>
    """,
    unsafe_allow_html=True,
)

# =====================================================================
# DANH SÁCH LỰA CHỌN CHUẨN & KHỞI TẠO SESSION STATE AN TOÀN
# =====================================================================
STYLE_OPTS = [
    "Karaoke tô màu từ (CapCut)",
    "Karaoke khung nền từ (Pop Box)",
    "Phụ đề cổ điển (Cả cụm)",
    "Tối giản không khung nền",
]
POS_PRESETS = {
    "Trên cùng (22%)": 0.22,
    "Giữa trên (38%)": 0.38,
    "Chính giữa màn hình (50%)": 0.50,
    "Vùng an toàn TikTok (70%)": 0.70,
    "Dưới thấp (80%)": 0.80,
    "Tùy chỉnh tự do (Slider)": None,
}
POS_PRESET_KEYS = list(POS_PRESETS.keys())
ALIGN_OPTS = ["Giữa", "Trái", "Phải"]
DEAL_POS_OPTS = ["Góc trên phải", "Góc trên trái", "Giữa trên", "Góc dưới phải"]
WM_STYLE_OPTS = ["Thẻ kính bo góc (Glass Tag)", "Chữ viền mờ"]
WM_POS_OPTS = ["Góc trên trái", "Góc trên phải", "Giữa mờ", "Góc dưới phải"]
PB_POS_OPTS = ["Trên cùng", "Dưới cùng"]

FONTS_MAP = list_fonts()
FONT_KEYS = list(FONTS_MAP.keys())

BASE_WIDGET_DEFAULTS = {
    "brand_tags_w": SITE_CFG.get("brand_hashtags", "#giadinhsudo"),
    "blocked_tags_w": SITE_CFG.get("blocked_hashtags", "#tiktokshop"),
    "eq_preset_w": DEFAULTS.get("eq_preset", VOCAL_EQ_PRESETS[0]),
    "enable_sfx_w": bool(DEFAULTS.get("enable_sfx", True)),
    "enable_sub_w": True,
    "sub_font_w": FONT_KEYS[0] if FONT_KEYS else "",
    "sub_style_w": DEFAULTS.get("sub_style", STYLE_OPTS[0]),
    "sub_pos_preset_w": DEFAULTS.get("sub_pos_preset", POS_PRESET_KEYS[3]),
    "sub_y_ratio_w": float(DEFAULTS.get("sub_y_ratio", 0.70)),
    "sub_align_w": DEFAULTS.get("sub_align", "Giữa"),
    "sub_words_w": int(DEFAULTS.get("sub_words", 5)),
    "sub_scale_w": float(DEFAULTS.get("sub_scale", 1.0)),
    "sub_stroke_width_w": int(DEFAULTS.get("sub_stroke_width", 4)),
    "sub_uppercase_w": bool(DEFAULTS.get("sub_uppercase", True)),
    "sub_text_color_w": DEFAULTS.get("sub_text_color", "#FFFFFF"),
    "sub_highlight_color_w": DEFAULTS.get("sub_highlight_color", "#FFE600"),
    "sub_stroke_color_w": DEFAULTS.get("sub_stroke_color", "#000000"),
    "sub_box_bg_w": bool(DEFAULTS.get("sub_box_bg", True)),
    "sub_box_color_w": DEFAULTS.get("sub_box_color", "#000000"),
    "sub_box_opacity_w": float(DEFAULTS.get("sub_box_opacity", 0.58)),
    "hook_text_val": "",
    "hook_duration_w": 4.0,
    "hook_y_ratio_w": 0.11,
    "hook_bg_color_w": "#FFD700",
    "hook_fg_color_w": "#111111",
    "hook_border_w": True,
    "deal_text_val": "",
    "deal_position_w": "Góc trên phải",
    "deal_bg_color_w": "#E5232D",
    "deal_fg_color_w": "#FFFFFF",
    "enable_cta_w": True,
    "cta_text_val": "BẤM GIỎ HÀNG GÓC TRÁI!",
    "cta_duration_w": 5.0,
    "cta_color_w": "#FF2D55",
    "cta_y_ratio_w": 0.80,
    "cta_bounce_w": True,
    "watermark_text_w": SITE_CFG.get("default_watermark", "@giadinhsudo"),
    "watermark_style_w": WM_STYLE_OPTS[0],
    "watermark_position_w": "Góc trên trái",
    "watermark_opacity_w": 0.70,
    "watermark_scale_w": 1.0,
    "watermark_color_w": "#FFFFFF",
    "progress_bar_w": bool(DEFAULTS.get("progress_bar", True)),
    "progress_position_w": "Trên cùng",
    "progress_color_w": DEFAULTS.get("progress_color", "#FFE600"),
}


def _apply_safe_updates(updates: dict) -> None:
    """Áp dụng các giá trị preset vào session_state an toàn (có kiểm tra miền hợp lệ)."""
    valid_sets = {
        "eq_preset_w": VOCAL_EQ_PRESETS,
        "sub_font_w": FONT_KEYS,
        "sub_style_w": STYLE_OPTS,
        "sub_pos_preset_w": POS_PRESET_KEYS,
        "sub_align_w": ALIGN_OPTS,
        "deal_position_w": DEAL_POS_OPTS,
        "watermark_style_w": WM_STYLE_OPTS,
        "watermark_position_w": WM_POS_OPTS,
        "progress_position_w": PB_POS_OPTS,
    }
    clamp_ranges = {
        "sub_y_ratio_w": (0.10, 0.88, float),
        "sub_words_w": (2, 9, int),
        "sub_scale_w": (0.65, 1.50, float),
        "sub_stroke_width_w": (0, 8, int),
        "sub_box_opacity_w": (0.0, 1.0, float),
        "hook_duration_w": (1.0, 10.0, float),
        "hook_y_ratio_w": (0.05, 0.35, float),
        "cta_duration_w": (2.0, 10.0, float),
        "cta_y_ratio_w": (0.68, 0.88, float),
        "watermark_opacity_w": (0.15, 0.95, float),
        "watermark_scale_w": (0.70, 1.60, float),
    }
    for k, v in updates.items():
        if v is None:
            continue
        if k in valid_sets:
            if v in valid_sets[k]:
                st.session_state[k] = v
            continue
        if k in clamp_ranges:
            lo, hi, cast = clamp_ranges[k]
            try:
                st.session_state[k] = cast(min(max(cast(v), lo), hi))
            except Exception:
                pass
            continue
        st.session_state[k] = v


def _queue_state_updates(updates: dict, notice: str = "") -> None:
    st.session_state["_pending_state_updates"] = dict(updates)
    if notice:
        st.session_state["_toast_notice"] = notice
    st.rerun()


def _cleanup_old_sessions(sessions_root: Path, max_age_sec: int = 3600) -> None:
    if not sessions_root.exists():
        return
    now = time.time()
    for p in sessions_root.iterdir():
        if p.is_dir():
            try:
                if now - p.stat().st_mtime > max_age_sec:
                    shutil.rmtree(p, ignore_errors=True)
            except Exception:
                pass


def _folder_size_mb(path: Path) -> float:
    if not path.exists():
        return 0.0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / (1024 * 1024)


# Khởi tạo trạng thái lần đầu (nạp sẵn Hồ sơ Kênh mặc định nếu có)
if not st.session_state.get("_initialized_defaults"):
    for k, v in BASE_WIDGET_DEFAULTS.items():
        st.session_state.setdefault(k, v)
    def_ch = PRESETS_DATA.get("active_default_channel", "")
    if def_ch and def_ch in PRESETS_DATA.get("channels", {}):
        _apply_safe_updates(PRESETS_DATA["channels"][def_ch])
    st.session_state["_initialized_defaults"] = True

# Nạp các thay đổi từ nút bấm "Áp dụng / Tạo AI" TRƯỚC khi vẽ bất kỳ widget nào
if st.session_state.get("_pending_state_updates"):
    _apply_safe_updates(st.session_state.pop("_pending_state_updates"))

if st.session_state.get("_toast_notice"):
    st.toast(st.session_state.pop("_toast_notice"), icon="✅")

st.session_state.setdefault("session_id", uuid.uuid4().hex[:12])
st.session_state.setdefault("is_admin", False)
st.session_state.setdefault("script_text", "")
st.session_state.setdefault("caption_text_val", "")
st.session_state.setdefault("hashtags_text_val", st.session_state.get("brand_tags_w", "#giadinhsudo"))
st.session_state.setdefault("ai_pack", None)
st.session_state.setdefault("pasted_imgs", [])
st.session_state.setdefault("pasted_hashes", [])
st.session_state.setdefault("voice_preview_bytes", None)
st.session_state.setdefault("custom_el_voices", {})

SESSIONS_ROOT = TMP_DIR / "sessions"
SESSIONS_ROOT.mkdir(parents=True, exist_ok=True)
_cleanup_old_sessions(SESSIONS_ROOT)

USER_ROOT = SESSIONS_ROOT / st.session_state["session_id"]
USER_IMG_DIR = USER_ROOT / "images"
USER_VID_DIR = USER_ROOT / "videos"
USER_DATA_DIR = USER_ROOT / "data"
USER_OUT_DIR = USER_ROOT / "output"
for d in (USER_IMG_DIR, USER_VID_DIR, USER_DATA_DIR, USER_OUT_DIR):
    d.mkdir(parents=True, exist_ok=True)

ADMIN_PASS = get_secret("ADMIN_PASSWORD", "admin123")
SERVER_GEMINI_KEY = get_secret("GEMINI_API_KEY", "")
SERVER_VBEE_TOKEN = get_secret("VBEE_TOKEN", "")
SERVER_VBEE_APP_ID = get_secret("VBEE_APP_ID", "")
SERVER_FPT_KEY = get_secret("FPT_TTS_API_KEY", "")
SERVER_VIETTEL_TOKEN = get_secret("VIETTEL_TTS_TOKEN", "")
SERVER_ELEVEN_KEY = get_secret("ELEVENLABS_API_KEY", "")
SERVER_FAL_KEY = get_secret("FAL_KEY", "")

with st.sidebar:
    st.markdown(f"### {SITE_CFG['site_title']}")
    if st.session_state["is_admin"]:
        nav_page = st.radio("Điều hướng", ["🎬 Studio Tạo Video", "🛠️ Trang Quản Trị (Admin)"])
        if st.button("🚪 Đăng xuất Admin"):
            st.session_state["is_admin"] = False
            st.rerun()
    else:
        nav_page = "🎬 Studio Tạo Video"
        with st.expander("🔐 Quản trị viên (Admin)"):
            pwd = st.text_input("Mật khẩu Admin", type="password", key="admin_pwd_in")
            if st.button("Đăng nhập"):
                if pwd == ADMIN_PASS:
                    st.session_state["is_admin"] = True
                    st.rerun()
                else:
                    st.error("Sai mật khẩu Admin.")
    st.divider()

# =====================================================================
# TRANG QUẢN TRỊ (ADMIN PANEL)
# =====================================================================
if nav_page == "🛠️ Trang Quản Trị (Admin)" and st.session_state["is_admin"]:
    st.title("🛠️ Trang Quản Trị Hệ Thống (Admin Panel)")
    st.caption("Quản lý thương hiệu, hồ sơ kênh, API Key, giới hạn khách và kho nhạc/font.")

    stats = load_stats()
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Video đã xuất", stats.get("videos_generated", 0))
    m2.metric("Kịch bản AI đã tạo", stats.get("ai_scripts_generated", 0))
    m3.metric("Hồ sơ Kênh đã lưu", len(PRESETS_DATA.get("channels", {})))
    m4.metric("Dung lượng file tạm", f"{_folder_size_mb(SESSIONS_ROOT):.1f} MB")

    t_brand, t_ai, t_assets, t_sys = st.tabs([
        "🏷️ Thương hiệu, Hashtag & Giới hạn",
        "🤖 Cấu hình Gemini, Vbee & GPU",
        "🎵 Kho Nhạc & Font",
        "🧹 Hệ thống & Backup Preset",
    ])

    with t_brand:
        new_title = st.text_input("Tiêu đề trang web", value=SITE_CFG["site_title"])
        new_sub = st.text_input("Mô tả ngắn dưới tiêu đề", value=SITE_CFG["site_subtitle"])
        new_ann = st.text_input("Banner thông báo đầu trang (để trống = ẩn)", value=SITE_CFG["announcement"])
        c1, c2 = st.columns(2)
        new_maint = c1.checkbox("Bật chế độ bảo trì (chặn khách tạo video)", value=SITE_CFG["maintenance_mode"])
        new_allow_key = c2.checkbox("Cho phép khách tự nhập API Key riêng", value=SITE_CFG["allow_user_api_key"])
        c3, c4 = st.columns(2)
        new_max_var = c3.slider("Số biến thể tối đa cho khách", 1, 5, int(SITE_CFG["max_variants_guest"]))
        new_max_chars = c4.slider("Giới hạn ký tự lời thoại", 300, 3000, int(SITE_CFG["max_script_chars"]), 100)
        c5, c6 = st.columns(2)
        new_wm = c5.text_input("Watermark mặc định toàn trang", value=SITE_CFG["default_watermark"])
        new_lock_wm = c6.checkbox("Khóa cứng Watermark (khách không xóa được)", value=SITE_CFG["lock_watermark"])
        c7, c8 = st.columns(2)
        new_brand_tags = c7.text_input("Hashtag kênh luôn thêm vào", value=SITE_CFG.get("brand_hashtags", "#giadinhsudo"))
        new_blocked_tags = c8.text_input("Hashtag tự động loại bỏ", value=SITE_CFG.get("blocked_hashtags", "#tiktokshop"))

        if st.button("💾 Lưu cài đặt thương hiệu", type="primary"):
            SITE_CFG.update({
                "site_title": new_title,
                "site_subtitle": new_sub,
                "announcement": new_ann,
                "maintenance_mode": new_maint,
                "allow_user_api_key": new_allow_key,
                "max_variants_guest": new_max_var,
                "max_script_chars": new_max_chars,
                "default_watermark": new_wm,
                "lock_watermark": new_lock_wm,
                "brand_hashtags": new_brand_tags,
                "blocked_hashtags": new_blocked_tags,
            })
            save_site_config(SITE_CFG)
            st.success("Đã lưu cài đặt thương hiệu!")

    with t_ai:
        st.subheader("🔑 Trạng thái API Keys trong Streamlit Secrets")
        ks1, ks2, ks3 = st.columns(3)
        ks1.metric("GEMINI_API_KEY", "Đã bật ✅" if SERVER_GEMINI_KEY else "Chưa cài")
        ks2.metric("VBEE (TOKEN + APP_ID)", "Đã bật ✅" if (SERVER_VBEE_TOKEN and SERVER_VBEE_APP_ID) else "Chưa cài")
        ks3.metric("FAL_KEY (MC Ảo GPU)", "Đã bật ✅" if SERVER_FAL_KEY else "Chưa cài")

        ks4, ks5, ks6 = st.columns(3)
        ks4.metric("FPT_TTS_API_KEY", "Đã bật ✅" if SERVER_FPT_KEY else "Chưa cài")
        ks5.metric("ELEVENLABS_API_KEY", "Đã bật ✅" if SERVER_ELEVEN_KEY else "Chưa cài")
        ks6.metric("VIETTEL_TTS_TOKEN", "Đã bật ✅" if SERVER_VIETTEL_TOKEN else "Chưa cài")

        cur_m_idx = GEMINI_MODELS.index(SITE_CFG["gemini_model"]) if SITE_CFG["gemini_model"] in GEMINI_MODELS else 0
        sel_model = st.selectbox("Model Gemini mặc định", GEMINI_MODELS, index=cur_m_idx)
        sys_prompt = st.text_area("System Prompt chỉ đạo AI viết kịch bản", value=SITE_CFG["gemini_system_prompt"], height=160)
        if st.button("💾 Lưu cấu hình AI", type="primary"):
            SITE_CFG["gemini_model"] = sel_model
            SITE_CFG["gemini_system_prompt"] = sys_prompt
            save_site_config(SITE_CFG)
            st.success("Đã lưu cấu hình AI!")

    with t_assets:
        ac1, ac2 = st.columns(2)
        with ac1:
            st.subheader("🎵 Quản lý Nhạc nền (`assets/music`)")
            up_m = st.file_uploader("Upload nhạc nền mới", type=["mp3", "wav", "m4a"], accept_multiple_files=True, key="adm_m")
            if up_m and st.button("Lưu nhạc vào kho"):
                for f in up_m:
                    (ASSETS_MUSIC_DIR / Path(f.name).name).write_bytes(f.getbuffer())
                st.success("Đã thêm nhạc vào kho!")
                st.rerun()
            for mp in list_media(ASSETS_MUSIC_DIR, AUDIO_EXTS):
                mc1, mc2 = st.columns([3, 1])
                mc1.write(f"• {mp.name}")
                if mc2.button("Xóa", key=f"del_m_{mp.name}"):
                    mp.unlink(missing_ok=True)
                    st.rerun()

        with ac2:
            st.subheader("🔤 Quản lý Font chữ (`assets/fonts`)")
            up_f = st.file_uploader("Upload font (.ttf / .otf)", type=["ttf", "otf"], accept_multiple_files=True, key="adm_f")
            if up_f and st.button("Lưu font vào kho"):
                for f in up_f:
                    (ASSETS_FONTS_DIR / Path(f.name).name).write_bytes(f.getbuffer())
                st.success("Đã thêm font vào kho!")
                st.rerun()
            for fp in sorted(ASSETS_FONTS_DIR.glob("*")):
                if fp.suffix.lower() in (".ttf", ".otf"):
                    fc1, fc2 = st.columns([3, 1])
                    fc1.write(f"• {fp.name}")
                    if fc2.button("Xóa", key=f"del_f_{fp.name}"):
                        fp.unlink(missing_ok=True)
                        st.rerun()

    with t_sys:
        sc1, sc2 = st.columns(2)
        with sc1:
            if st.button("🧹 Dọn toàn bộ file tạm & phiên cũ", type="primary"):
                shutil.rmtree(SESSIONS_ROOT, ignore_errors=True)
                SESSIONS_ROOT.mkdir(parents=True, exist_ok=True)
                st.success("Đã giải phóng sạch thư mục tạm!")
                st.rerun()
            if st.button("♻️ Khôi phục cấu hình gốc mặc định"):
                save_site_config(DEFAULT_SITE_CONFIG)
                st.success("Đã khôi phục mặc định!")
                st.rerun()
        with sc2:
            st.download_button(
                "⬇️ Tải toàn bộ Hồ sơ Kênh & Mẫu đã lưu (channel_presets.json)",
                data=export_presets_json(PRESETS_DATA),
                file_name="channel_presets.json",
                mime="application/json",
            )
            st.download_button(
                "⬇️ Tải cấu hình trang (site_config.json)",
                data=json.dumps(SITE_CFG, ensure_ascii=False, indent=2),
                file_name="site_config.json",
                mime="application/json",
            )
    st.stop()


# =====================================================================
# TRANG CHÍNH: STUDIO TẠO VIDEO AI
# =====================================================================
st.title(SITE_CFG["site_title"])
if SITE_CFG.get("site_subtitle"):
    st.caption(SITE_CFG["site_subtitle"])
if SITE_CFG.get("announcement"):
    st.info(SITE_CFG["announcement"])
if SITE_CFG.get("maintenance_mode") and not st.session_state["is_admin"]:
    st.warning("🚧 Hệ thống đang tạm bảo trì nâng cấp. Vui lòng quay lại sau ít phút!")
    st.stop()

has_piper = piper_available()
has_whisper = whisper_available()
allow_keys = bool(SITE_CFG.get("allow_user_api_key", True)) or st.session_state["is_admin"]

# ---- SIDEBAR: KHUNG HÌNH, GIỌNG ĐỌC & NHẠC NỀN ----
with st.sidebar:
    st.header("📐 Khung hình video")
    frame_label = st.selectbox("Tỷ lệ & Độ phân giải", list(FORMATS.keys()))
    out_size = FORMATS[frame_label]

    reframe_label = st.radio(
        "Cách căn khung hình",
        ["Lấp đầy khung (Fill & Crop 9:16)", "Giữ trọn hình + Nền mờ (Blur BG)"],
    )
    reframe_mode = "crop" if "Fill" in reframe_label else "blur"

    st.divider()
    st.subheader("🎙️ Studio Giọng Đọc")

    tts_engine_options = [
        "🎙️ Thu âm trực tiếp / Upload giọng thật (100% Miễn phí ⭐)",
        "Edge-TTS Pro (12 giọng miễn phí 100%)",
        "FPT.AI (9 giọng Việt 3 miền – Free 100k ký tự/tháng)",
        "Vbee AIVoice (Giọng Việt review)",
        "ElevenLabs AI (Giọng cảm xúc)",
        "Viettel AI (10 giọng Việt 3 miền)",
    ]
    if has_piper:
        tts_engine_options.append("Piper Offline (Không cần mạng)")

    tts_mode = st.selectbox("Chọn nền tảng giọng đọc", tts_engine_options, index=0)

    selected_engine = "edge"
    selected_voice_id = "vi-VN-HoaiMyNeural"
    selected_voice_label = DEFAULTS.get("voice", list(EDGE_VOICE_PRESETS.keys())[0])
    active_tts_key = ""
    active_vbee_app_id = ""
    pitch_hz = int(DEFAULTS.get("pitch_hz", 0))
    speed_pct = int(DEFAULTS.get("speed_pct", 8))
    pause_sec = float(DEFAULTS.get("pause_sec", 0.22))
    eleven_cfg: dict = {}
    uploaded_voice = None
    recorded_voice = None

    if "Upload giọng thật" in tts_mode or "Tự upload" in tts_mode:
        selected_engine = "upload"
        if hasattr(st, "audio_input"):
            recorded_voice = st.audio_input("🎙️ Bấm micro thu âm trực tiếp tại đây")
        uploaded_voice = st.file_uploader("Hoặc tải file ghi âm có sẵn (.mp3/.wav/.m4a)", type=["mp3", "wav", "m4a"])
        st.caption("💡 Dán chữ lời thoại vào Tab 1 để tự chạy phụ đề Karaoke khớp giọng thu âm!")

    elif "Vbee" in tts_mode:
        selected_engine = "vbee"
        vb_choice = st.selectbox("Chọn giọng Vbee Việt Nam", list(VBEE_VOICES.keys()))
        selected_voice_id = VBEE_VOICES[vb_choice]
        custom_vb = st.text_input("Hoặc nhập Voice Code Vbee khác", placeholder="Để trống nếu dùng giọng đã chọn")
        if custom_vb.strip():
            selected_voice_id = custom_vb.strip()
        user_vb_app = st.text_input("Vbee App ID", placeholder="Đã có trên server" if SERVER_VBEE_APP_ID else "App ID từ studio.vbee.vn", key="in_vb_app") if allow_keys else ""
        user_vb_tok = st.text_input("Vbee Token", type="password", placeholder="Đã có trên server" if SERVER_VBEE_TOKEN else "Token từ studio.vbee.vn", key="in_vb_tok") if allow_keys else ""
        active_vbee_app_id = user_vb_app.strip() or SERVER_VBEE_APP_ID
        active_tts_key = user_vb_tok.strip() or SERVER_VBEE_TOKEN
        speed_pct = st.slider("Tốc độ đọc (%)", -25, 30, 5)
        pause_sec = st.slider("Nghỉ giữa câu (giây)", 0.0, 0.8, 0.20, 0.05)

    elif "Edge-TTS" in tts_mode:
        selected_engine = "edge"
        e_keys = list(EDGE_VOICE_PRESETS.keys())
        e_idx = e_keys.index(selected_voice_label) if selected_voice_label in e_keys else 0
        selected_voice_label = st.selectbox("Chọn giọng & phong cách", e_keys, index=e_idx)
        preset_meta = EDGE_VOICE_PRESETS[selected_voice_label]
        selected_voice_id = preset_meta["voice"]
        c_sp, c_pt = st.columns(2)
        speed_pct = c_sp.slider("Tốc độ (%)", -20, 25, int(DEFAULTS.get("speed_pct", 8)) + preset_meta["rate_offset"])
        pitch_hz = c_pt.slider("Cao độ (Hz)", -12, 12, int(preset_meta["pitch"]))
        pause_sec = st.slider("Nghỉ giữa câu (giây)", 0.0, 0.8, float(DEFAULTS.get("pause_sec", 0.22)), 0.05)

    elif "FPT.AI" in tts_mode:
        selected_engine = "fpt"
        f_choice = st.selectbox("Giọng Việt 3 miền FPT.AI", list(FPT_VOICES.keys()))
        selected_voice_id = FPT_VOICES[f_choice]
        user_fpt_key = st.text_input("FPT.AI API Key", type="password", placeholder="Đã có trên server" if SERVER_FPT_KEY else "Nhập FPT.AI Key", key="in_fpt_key") if allow_keys else ""
        active_tts_key = user_fpt_key.strip() or SERVER_FPT_KEY
        speed_pct = st.slider("Tốc độ đọc (%)", -20, 25, 5)
        pause_sec = st.slider("Nghỉ giữa câu (giây)", 0.0, 0.8, 0.20, 0.05)

    elif "Viettel AI" in tts_mode:
        selected_engine = "viettel"
        v_choice = st.selectbox("Giọng Việt 3 miền Viettel AI", list(VIETTEL_VOICES.keys()))
        selected_voice_id = VIETTEL_VOICES[v_choice]
        user_vt_token = st.text_input("Viettel AI Token", type="password", placeholder="Đã có trên server" if SERVER_VIETTEL_TOKEN else "Nhập Token", key="in_vt_key") if allow_keys else ""
        active_tts_key = user_vt_token.strip() or SERVER_VIETTEL_TOKEN
        speed_pct = st.slider("Tốc độ đọc (%)", -20, 20, 5)
        pause_sec = st.slider("Nghỉ giữa câu (giây)", 0.0, 0.8, 0.20, 0.05)

    elif "ElevenLabs" in tts_mode:
        selected_engine = "elevenlabs"
        user_el_key = st.text_input("ElevenLabs API Key", type="password", placeholder="Đã có trên server" if SERVER_ELEVEN_KEY else "Nhập API Key", key="in_el_key") if allow_keys else ""
        active_tts_key = user_el_key.strip() or SERVER_ELEVEN_KEY
        all_el_voices = dict(ELEVENLABS_VOICES)
        all_el_voices.update(st.session_state["custom_el_voices"])
        el_choice = st.selectbox("Chọn giọng ElevenLabs", list(all_el_voices.keys()))
        selected_voice_id = all_el_voices[el_choice]
        custom_vid = st.text_input("Hoặc dán Voice ID riêng", placeholder="Để trống nếu dùng giọng đã chọn")
        if custom_vid.strip():
            selected_voice_id = custom_vid.strip()
        if active_tts_key and st.button("🔄 Tải giọng từ tài khoản ElevenLabs"):
            try:
                st.session_state["custom_el_voices"] = fetch_elevenlabs_voices(active_tts_key)
                st.success(f"Đã nạp {len(st.session_state['custom_el_voices'])} giọng!")
                st.rerun()
            except Exception as e:
                st.error(str(e))
        el_model_lbl = st.selectbox("Model ElevenLabs", list(ELEVENLABS_MODELS.keys()))
        el_stab = st.slider("Độ ổn định", 0.20, 0.90, 0.45, 0.05)
        el_sim = st.slider("Độ rõ nét giọng gốc", 0.40, 1.00, 0.78, 0.05)
        el_style = st.slider("Cường độ diễn cảm", 0.00, 0.80, 0.35, 0.05)
        speed_pct = st.slider("Tốc độ đọc (%)", -15, 25, 5)
        pause_sec = st.slider("Nghỉ giữa câu (giây)", 0.0, 0.8, 0.18, 0.05)
        eleven_cfg = {"model_id": ELEVENLABS_MODELS[el_model_lbl], "stability": el_stab, "similarity": el_sim, "style": el_style}

    elif "Piper Offline" in tts_mode:
        selected_engine = "piper"
        speed_pct = st.slider("Tốc độ đọc (%)", -20, 25, 5)
        pause_sec = st.slider("Nghỉ giữa câu (giây)", 0.0, 0.8, 0.22, 0.05)

    eq_preset = st.selectbox("🎧 Bộ lọc phòng thu (Vocal EQ)", VOCAL_EQ_PRESETS, key="eq_preset_w")
    enable_sfx = st.checkbox("✨ Chèn SFX tự động (Pop Hook / Ding CTA)", key="enable_sfx_w")

    if selected_engine != "upload":
        if st.button("🎧 Nghe thử giọng đang chọn"):
            with st.spinner("Đang tạo mẫu nghe thử..."):
                try:
                    st.session_state["voice_preview_bytes"] = synth_preview_wav(
                        sample_text=st.session_state.get("script_text", "").strip(),
                        engine=selected_engine,
                        voice_id=selected_voice_id,
                        speed_pct=speed_pct,
                        pitch_hz=pitch_hz,
                        api_key=active_tts_key,
                        vbee_app_id=active_vbee_app_id,
                        eleven_cfg=eleven_cfg,
                        eq_preset=eq_preset,
                    )
                except Exception as e:
                    st.error(str(e))
        if st.session_state.get("voice_preview_bytes"):
            st.audio(st.session_state["voice_preview_bytes"], format="audio/wav")

    st.divider()
    st.subheader("🎵 Nhạc nền (Audio Ducking)")
    bgm_files = list_media(ASSETS_MUSIC_DIR, AUDIO_EXTS)
    bgm_options = ["Không dùng nhạc nền"] + [p.name for p in bgm_files]
    bgm_choice = st.selectbox("Chọn nhạc trong kho", bgm_options)
    uploaded_bgm = st.file_uploader("Hoặc tải nhạc nền riêng", type=["mp3", "wav", "m4a"])
    bgm_volume = st.slider("Âm lượng nhạc nền", 0.0, 0.40, 0.12, 0.02)

# ---- THANH CHỌN NHANH ĐẶC TRƯNG KÊNH NGAY ĐẦU TRANG ----
ch_names = list(PRESETS_DATA.get("channels", {}).keys())
if ch_names:
    with st.container(border=True):
        qc1, qc2, qc3 = st.columns([2.2, 1.1, 1.3])
        def_ch_name = PRESETS_DATA.get("active_default_channel", "")
        q_idx = ch_names.index(def_ch_name) if def_ch_name in ch_names else 0
        quick_ch = qc1.selectbox(
            "🎨 Chọn nhanh Hồ sơ Đặc trưng Kênh (Brand Kit)",
            ch_names,
            index=q_idx,
            key="quick_ch_select",
        )
        qc2.write("")
        if qc2.button("⚡ Áp dụng kênh này", use_container_width=True, key="btn_quick_apply"):
            ch_payload = dict(PRESETS_DATA["channels"][quick_ch])
            if ch_payload.get("brand_tags_w"):
                ch_payload["hashtags_text_val"] = ch_payload["brand_tags_w"]
            _queue_state_updates(ch_payload, f"Đã áp dụng đặc trưng kênh: {quick_ch}")
        qc3.caption(
            f"⭐ Mặc định mở web: **{def_ch_name or 'Chưa đặt'}** • Chỉnh & lưu chi tiết tại **Tab 2**"
        )

# ---- CHỌN CHẾ ĐỘ SẢN XUẤT ----
mode = st.radio(
    "Chế độ sản xuất video",
    [
        "🗣️ MC Ảo AI Cử Động Tay-Mắt-Miệng (từ Ảnh / Ảnh động)",
        "🔥 Remix Video Affiliate (từ nhiều clip sản phẩm)",
        "🖼️ Slideshow Ảnh Ken Burns (từ bộ ảnh)",
    ],
    horizontal=True,
)
is_avatar = mode.startswith("🗣️")
is_remix = mode.startswith("🔥")

tab_content, tab_design, tab_media = st.tabs([
    "1️⃣ Kịch bản AI & Caption đăng bài",
    "2️⃣ Bộ Chốt Đơn, Phụ đề & Lưu Đặc trưng Kênh",
    "3️⃣ Nguyên liệu MC Ảo / Video / Ảnh & Xuất bản",
])

# ---------------- TAB 1: KỊCH BẢN AI & CAPTION ----------------
with tab_content:
    with st.container(border=True):
        st.subheader("🤖 Trợ lý AI viết kịch bản & Gói đăng bài")
        ai_c1, ai_c2, ai_c3 = st.columns([2, 1.3, 1])
        product_name = ai_c1.text_input("Tên sản phẩm *", placeholder="VD: Áo polo nam dệt kim thoáng mát đứng form")
        script_style = ai_c2.selectbox(
            "Phong cách bán hàng",
            ["Review chân thật", "Săn deal FOMO", "Cảnh báo / Đừng mua vội", "Kể chuyện (Storytelling)", "So sánh trước & sau"],
        )
        target_sec = ai_c3.slider("Độ dài mục tiêu (giây)", 10, 60, 20, 5)

        highlights = st.text_area(
            "Điểm nổi bật / Mô tả sản phẩm",
            height=80,
            placeholder="Chất vải cotton mát lạnh không nhăn, lên form tôn dáng, mặc đi làm hay đi chơi đều sang...",
        )

        d_c1, d_c2 = st.columns([1.4, 1.2])
        deal_info = d_c1.text_input("Giá bán / Ưu đãi", placeholder="Chỉ hơn 149k kèm mã freeship hôm nay")

        user_api_key = ""
        if allow_keys:
            ph = "Đã có key mặc định từ server (để trống để dùng)" if SERVER_GEMINI_KEY else "Dán Gemini API Key miễn phí từ aistudio.google.com"
            user_api_key = d_c2.text_input("Gemini API Key (tùy chọn)", type="password", placeholder=ph)

        ht_c1, ht_c2 = st.columns(2)
        brand_tags_in = ht_c1.text_input("🏷️ Hashtag luôn gắn vào bài", key="brand_tags_w")
        blocked_tags_in = ht_c2.text_input("🚫 Hashtag muốn loại bỏ", key="blocked_tags_w")

        b_ai, b_tpl = st.columns([1.4, 1])
        if b_ai.button("✨ AI Gemini viết trọn bộ kịch bản + Caption + Hashtag", type="primary"):
            active_key = user_api_key.strip() or SERVER_GEMINI_KEY
            if not product_name.strip():
                st.error("Vui lòng nhập Tên sản phẩm trước.")
            else:
                with st.spinner("🤖 AI đang viết kịch bản chốt đơn..."):
                    try:
                        pack = generate_ai_affiliate_pack(
                            api_key=active_key,
                            product=product_name,
                            highlights=highlights,
                            deal_info=deal_info,
                            style=script_style,
                            duration_sec=target_sec,
                            model=SITE_CFG["gemini_model"],
                            system_prompt=SITE_CFG["gemini_system_prompt"],
                            brand_hashtags=brand_tags_in,
                            blocked_hashtags=blocked_tags_in,
                        )
                        record_stat("ai_scripts_generated", 1)
                        st.session_state["ai_pack"] = pack
                        _queue_state_updates({
                            "script_text": pack["script"],
                            "hook_text_val": pack["hook_banner"],
                            "deal_text_val": pack["deal_badge"],
                            "cta_text_val": pack["cta_text"],
                            "caption_text_val": pack["caption"],
                            "hashtags_text_val": pack["hashtags"],
                        }, "AI đã viết xong trọn bộ kịch bản & nội dung chốt đơn!")
                    except Exception as e:
                        st.error(str(e))

        if b_tpl.button("⚡ Tạo nhanh bản mẫu (Không cần API Key)"):
            pack = generate_offline_pack(
                product_name, highlights, deal_info, script_style,
                brand_hashtags=brand_tags_in, blocked_hashtags=blocked_tags_in,
            )
            st.session_state["ai_pack"] = pack
            _queue_state_updates({
                "script_text": pack["script"],
                "hook_text_val": pack["hook_banner"],
                "deal_text_val": pack["deal_badge"],
                "cta_text_val": pack["cta_text"],
                "caption_text_val": pack["caption"],
                "hashtags_text_val": pack["hashtags"],
            }, "Đã tạo nhanh bản mẫu!")

    script_input = st.text_area(
        f"Lời thoại đọc trong video (tối đa {SITE_CFG['max_script_chars']} ký tự — câu ngắn ngắt bằng dấu chấm)",
        height=160,
        key="script_text",
        max_chars=int(SITE_CFG["max_script_chars"]),
        placeholder="VD: Mọi người nhìn chiếc áo mình đang mặc đi, chất vải cực mát và đứng form luôn...",
    )

    pk = st.session_state.get("ai_pack") or {}
    exp_title = (
        f"✍️ Chỉnh sửa Caption, Hashtag & Comment Seeding ({pk.get('model_used', 'Tự nhập')})"
        if pk
        else "✍️ Chỉnh sửa Caption & Hashtag đăng bài"
    )
    with st.expander(exp_title, expanded=bool(pk)):
        st.text_area("Nội dung Caption đăng bài", height=90, key="caption_text_val")
        hc1, hc2 = st.columns([3, 1])
        hc1.text_input("Danh sách Hashtag", key="hashtags_text_val")
        if hc2.button("🔄 Lọc & gắn lại Hashtag"):
            _queue_state_updates({
                "hashtags_text_val": normalize_hashtags(
                    st.session_state["hashtags_text_val"], brand_tags=brand_tags_in, blocked_tags=blocked_tags_in
                )
            }, "Đã lọc và gắn lại Hashtag!")

        combined_post = f"{st.session_state['caption_text_val'].strip()}\n\n{st.session_state['hashtags_text_val'].strip()}".strip()
        if combined_post:
            st.caption("📋 Bản hoàn chỉnh (bấm biểu tượng góc phải khung để copy nhanh):")
            st.code(combined_post, language=None)
        if pk.get("seeding_comments"):
            st.markdown("**Gợi ý Comment Seeding:**")
            for cm in pk["seeding_comments"]:
                st.write(f"• {cm}")

# ---------------- TAB 2: BỘ CHỐT ĐƠN, PHỤ ĐỀ & LƯU ĐẶC TRƯNG KÊNH ----------------
with tab_design:
    d_left, d_right = st.columns([1.4, 0.88], gap="large")
    sections_store = PRESETS_DATA.get("sections", {})

    with d_left:
        # ---- KHỐI A: PHỤ ĐỀ (CAPTION) + LƯU RIÊNG MẪU PHỤ ĐỀ ----
        st.subheader("💬 Tùy chỉnh Phụ đề (Caption) trên video")
        enable_sub = st.checkbox("Bật phụ đề tự động", key="enable_sub_w")

        selected_font_path = None
        if FONT_KEYS:
            if st.session_state.get("sub_font_w") not in FONT_KEYS:
                st.session_state["sub_font_w"] = FONT_KEYS[0]
            font_choice = st.selectbox("Font chữ tiếng Việt", FONT_KEYS, key="sub_font_w")
            selected_font_path = FONTS_MAP[font_choice]
        else:
            font_choice = ""

        s1, s2 = st.columns(2)
        sub_style = s1.selectbox("Kiểu hiệu ứng phụ đề", STYLE_OPTS, key="sub_style_w")
        sub_pos_preset = s2.selectbox("📍 Vị trí hiển thị Phụ đề", POS_PRESET_KEYS, key="sub_pos_preset_w")

        p1, p2, p3 = st.columns(3)
        if POS_PRESETS[sub_pos_preset] is None:
            sub_y_ratio = p1.slider("Vị trí dọc Y (10%–88%)", 0.10, 0.88, step=0.02, key="sub_y_ratio_w")
        else:
            sub_y_ratio = float(POS_PRESETS[sub_pos_preset])
            p1.metric("Tọa độ dọc Y", f"{int(sub_y_ratio * 100)}%")

        sub_align = p2.selectbox("Căn lề ngang", ALIGN_OPTS, key="sub_align_w")
        sub_words = p3.slider("Số từ mỗi nhịp chữ", 2, 9, key="sub_words_w")

        f1, f2, f3 = st.columns(3)
        sub_scale = f1.slider("Cỡ chữ", 0.65, 1.50, step=0.05, key="sub_scale_w")
        sub_stroke_width = f2.slider("Độ dày viền chữ", 0, 8, key="sub_stroke_width_w")
        sub_uppercase = f3.checkbox("Viết IN HOA toàn bộ", key="sub_uppercase_w")

        cl1, cl2, cl3, cl4 = st.columns(4)
        sub_text_color = cl1.color_picker("Màu chữ chính", key="sub_text_color_w")
        sub_highlight_color = cl2.color_picker("Màu Highlight từ", key="sub_highlight_color_w")
        sub_stroke_color = cl3.color_picker("Màu viền chữ", key="sub_stroke_color_w")
        sub_box_color = cl4.color_picker("Màu khung nền", key="sub_box_color_w")

        bx1, bx2 = st.columns(2)
        sub_box_bg = bx1.checkbox("Hiện khung hộp sau phụ đề", key="sub_box_bg_w")
        sub_box_opacity = bx2.slider("Độ đậm khung nền", 0.0, 1.0, step=0.05, key="sub_box_opacity_w")

        sub_payload = {
            "enable_sub_w": enable_sub,
            "sub_font_w": font_choice,
            "sub_style_w": sub_style,
            "sub_pos_preset_w": sub_pos_preset,
            "sub_y_ratio_w": float(sub_y_ratio),
            "sub_align_w": sub_align,
            "sub_words_w": int(sub_words),
            "sub_scale_w": float(sub_scale),
            "sub_stroke_width_w": int(sub_stroke_width),
            "sub_uppercase_w": bool(sub_uppercase),
            "sub_text_color_w": sub_text_color,
            "sub_highlight_color_w": sub_highlight_color,
            "sub_stroke_color_w": sub_stroke_color,
            "sub_box_bg_w": bool(sub_box_bg),
            "sub_box_color_w": sub_box_color,
            "sub_box_opacity_w": float(sub_box_opacity),
        }

        with st.expander("💾 Lưu / Nạp riêng mẫu Phụ đề"):
            sub_saved = sections_store.get("subtitle", {})
            sp1, sp2, sp3 = st.columns([2.2, 1, 0.8])
            sel_sub_p = sp1.selectbox("Mẫu phụ đề đã lưu", ["(Chọn mẫu)"] + list(sub_saved.keys()), key="sel_sub_preset")
            sp2.write("")
            if sp2.button("Áp dụng", key="apply_sub_p") and sel_sub_p in sub_saved:
                _queue_state_updates(sub_saved[sel_sub_p], f"Đã nạp mẫu phụ đề: {sel_sub_p}")
            sp3.write("")
            if sp3.button("🗑️", key="del_sub_p") and sel_sub_p in sub_saved:
                delete_section_preset("subtitle", sel_sub_p)
                st.rerun()

            sn1, sn2 = st.columns([2.2, 1])
            new_sub_name = sn1.text_input("Đặt tên mẫu phụ đề mới", placeholder="VD: Sub Vàng Gia Đình Sudo", key="new_sub_p_name")
            sn2.write("")
            if sn2.button("💾 Lưu mẫu Phụ đề", key="save_sub_p"):
                try:
                    save_section_preset("subtitle", new_sub_name, sub_payload)
                    st.toast(f"Đã lưu mẫu phụ đề «{new_sub_name}»!", icon="💾")
                    st.rerun()
                except Exception as e:
                    st.error(str(e))

        sub_engine = "fast"
        whisper_model = "base"
        if has_whisper:
            wm1, wm2 = st.columns(2)
            sub_sync_opt = wm1.selectbox("Nguồn căn nhịp chữ", ["Tự đồng bộ TTS (Nhanh, chuẩn 100%)", "Whisper AI (Cho giọng tự thu)"])
            if "Whisper" in sub_sync_opt or selected_engine == "upload":
                sub_engine = "whisper"
                whisper_model = wm2.selectbox("Model Whisper", ["tiny", "base", "small"], index=1)

        st.divider()
        st.subheader("🔥 Bộ Chốt Đơn Affiliate (Hook • Tem Giá • CTA • Watermark)")

        # ---- 1. BANNER HOOK + NÚT LƯU RIÊNG ----
        with st.expander("1. Banner Hook 3–5 giây đầu", expanded=True):
            hook_text = st.text_input("Nội dung Hook Banner (để trống = ẩn)", key="hook_text_val")
            hk1, hk2, hk3, hk4, hk5 = st.columns([1.1, 1.3, 0.9, 0.9, 0.9])
            hook_duration = hk1.number_input("Hiện (giây)", 1.0, 10.0, step=0.5, key="hook_duration_w")
            hook_y_ratio = hk2.slider("Vị trí dọc Hook", 0.05, 0.35, step=0.01, key="hook_y_ratio_w")
            hook_bg_color = hk3.color_picker("Nền Hook", key="hook_bg_color_w")
            hook_fg_color = hk4.color_picker("Chữ Hook", key="hook_fg_color_w")
            hook_border = hk5.checkbox("Viền nổi", key="hook_border_w")

            hook_payload = {
                "hook_duration_w": float(hook_duration),
                "hook_y_ratio_w": float(hook_y_ratio),
                "hook_bg_color_w": hook_bg_color,
                "hook_fg_color_w": hook_fg_color,
                "hook_border_w": bool(hook_border),
            }

            st.caption("💾 Lưu / Nạp riêng tùy chọn Hook:")
            hook_saved = sections_store.get("hook", {})
            hl1, hl2, hl3 = st.columns([2.2, 1, 0.7])
            sel_hook_p = hl1.selectbox("Mẫu Hook đã lưu", ["(Chọn mẫu)"] + list(hook_saved.keys()), key="sel_hook_p", label_visibility="collapsed")
            if hl2.button("Áp dụng Hook", key="apply_hook_p") and sel_hook_p in hook_saved:
                _queue_state_updates(hook_saved[sel_hook_p], f"Đã nạp mẫu Hook: {sel_hook_p}")
            if hl3.button("🗑️", key="del_hook_p") and sel_hook_p in hook_saved:
                delete_section_preset("hook", sel_hook_p)
                st.rerun()

            hs1, hs2, hs3 = st.columns([1.8, 1.2, 1])
            new_hook_name = hs1.text_input("Tên mẫu Hook", placeholder="VD: Hook Vàng Kênh Sudo", key="new_hook_p_name", label_visibility="collapsed")
            save_hook_with_txt = hs2.checkbox("Lưu kèm chữ", value=False, key="save_hook_txt_cb")
            if hs3.button("💾 Lưu Hook", key="save_hook_p"):
                try:
                    p_to_save = dict(hook_payload)
                    if save_hook_with_txt and hook_text.strip():
                        p_to_save["hook_text_val"] = hook_text.strip()
                    save_section_preset("hook", new_hook_name, p_to_save)
                    st.toast(f"Đã lưu mẫu Hook «{new_hook_name}»!", icon="💾")
                    st.rerun()
                except Exception as e:
                    st.error(str(e))

        # ---- 2. TEM GIÁ & CTA GIỎ HÀNG + NÚT LƯU RIÊNG ----
        with st.expander("2. Tem Giá / Deal & Mũi tên Giỏ hàng 5s cuối", expanded=True):
            dl1, dl2, dl3, dl4 = st.columns([2.0, 1.3, 0.8, 0.8])
            deal_text = dl1.text_input("Nội dung Tem Giá / Deal (trống = ẩn)", key="deal_text_val")
            deal_position = dl2.selectbox("Vị trí Tem Giá", DEAL_POS_OPTS, key="deal_position_w")
            deal_bg_color = dl3.color_picker("Nền Tem", key="deal_bg_color_w")
            deal_fg_color = dl4.color_picker("Chữ Tem", key="deal_fg_color_w")

            ct1, ct2, ct3, ct4 = st.columns([1.1, 2.0, 1.0, 0.8])
            enable_cta = ct1.checkbox("Bật CTA Giỏ", key="enable_cta_w")
            cta_text = ct2.text_input("Chữ nút CTA", key="cta_text_val")
            cta_duration = ct3.number_input("Hiện cuối (s)", 2.0, 10.0, step=0.5, key="cta_duration_w")
            cta_color = ct4.color_picker("Màu CTA", key="cta_color_w")

            ct5, ct6 = st.columns([1.6, 1.0])
            cta_y_ratio = ct5.slider("Vị trí dọc nút CTA (tránh đè phụ đề)", 0.68, 0.88, step=0.01, key="cta_y_ratio_w")
            cta_bounce = ct6.checkbox("Hiệu ứng nhún nhảy hút mắt", key="cta_bounce_w")

            deal_cta_payload = {
                "deal_position_w": deal_position,
                "deal_bg_color_w": deal_bg_color,
                "deal_fg_color_w": deal_fg_color,
                "enable_cta_w": bool(enable_cta),
                "cta_text_val": cta_text,
                "cta_duration_w": float(cta_duration),
                "cta_color_w": cta_color,
                "cta_y_ratio_w": float(cta_y_ratio),
                "cta_bounce_w": bool(cta_bounce),
            }

            st.caption("💾 Lưu / Nạp riêng tùy chọn Tem Giá & CTA:")
            dc_saved = sections_store.get("deal_cta", {})
            dcl1, dcl2, dcl3 = st.columns([2.2, 1, 0.7])
            sel_dc_p = dcl1.selectbox("Mẫu Deal/CTA đã lưu", ["(Chọn mẫu)"] + list(dc_saved.keys()), key="sel_dc_p", label_visibility="collapsed")
            if dcl2.button("Áp dụng CTA", key="apply_dc_p") and sel_dc_p in dc_saved:
                _queue_state_updates(dc_saved[sel_dc_p], f"Đã nạp mẫu Tem & CTA: {sel_dc_p}")
            if dcl3.button("🗑️", key="del_dc_p") and sel_dc_p in dc_saved:
                delete_section_preset("deal_cta", sel_dc_p)
                st.rerun()

            dcs1, dcs2, dcs3 = st.columns([1.8, 1.2, 1])
            new_dc_name = dcs1.text_input("Tên mẫu CTA", placeholder="VD: Deal Đỏ + CTA Kênh Sudo", key="new_dc_p_name", label_visibility="collapsed")
            save_deal_with_txt = dcs2.checkbox("Lưu kèm chữ Tem", value=False, key="save_deal_txt_cb")
            if dcs3.button("💾 Lưu CTA", key="save_dc_p"):
                try:
                    p_to_save = dict(deal_cta_payload)
                    if save_deal_with_txt and deal_text.strip():
                        p_to_save["deal_text_val"] = deal_text.strip()
                    save_section_preset("deal_cta", new_dc_name, p_to_save)
                    st.toast(f"Đã lưu mẫu Tem & CTA «{new_dc_name}»!", icon="💾")
                    st.rerun()
                except Exception as e:
                    st.error(str(e))

        # ---- 3. WATERMARK KÊNH & THANH TIẾN TRÌNH + NÚT LƯU RIÊNG ----
        with st.expander("3. Watermark kênh & Thanh tiến trình (Progress Bar)", expanded=True):
            wm_c1, wm_c2, wm_c3 = st.columns([1.6, 1.4, 1.1])
            if SITE_CFG.get("lock_watermark") and SITE_CFG.get("default_watermark") and not st.session_state["is_admin"]:
                watermark_text = SITE_CFG["default_watermark"]
                wm_c1.text_input("Watermark (khóa bởi Admin)", value=watermark_text, disabled=True)
            else:
                watermark_text = wm_c1.text_input("Tên kênh / Watermark", key="watermark_text_w", placeholder="@giadinhsudo")
            watermark_style = wm_c2.selectbox("Kiểu Watermark", WM_STYLE_OPTS, key="watermark_style_w")
            watermark_position = wm_c3.selectbox("Vị trí Watermark", WM_POS_OPTS, key="watermark_position_w")

            wm_c4, wm_c5, wm_c6 = st.columns([1.2, 1.2, 0.8])
            watermark_opacity = wm_c4.slider("Độ rõ Watermark", 0.15, 0.95, step=0.05, key="watermark_opacity_w")
            watermark_scale = wm_c5.slider("Cỡ chữ Watermark", 0.70, 1.60, step=0.05, key="watermark_scale_w")
            watermark_color = wm_c6.color_picker("Màu chữ WM", key="watermark_color_w")

            pb1, pb2, pb3 = st.columns([1.2, 1.2, 0.8])
            progress_bar = pb1.checkbox("Thanh tiến trình", key="progress_bar_w")
            progress_position = pb2.selectbox("Vị trí thanh", PB_POS_OPTS, key="progress_position_w")
            progress_color = pb3.color_picker("Màu thanh", key="progress_color_w")

            wm_payload = {
                "watermark_text_w": watermark_text,
                "watermark_style_w": watermark_style,
                "watermark_position_w": watermark_position,
                "watermark_opacity_w": float(watermark_opacity),
                "watermark_scale_w": float(watermark_scale),
                "watermark_color_w": watermark_color,
                "progress_bar_w": bool(progress_bar),
                "progress_position_w": progress_position,
                "progress_color_w": progress_color,
            }

            st.caption("💾 Lưu / Nạp riêng tùy chọn Watermark & Thanh tiến trình:")
            wm_saved = sections_store.get("watermark_bar", {})
            wml1, wml2, wml3 = st.columns([2.2, 1, 0.7])
            sel_wm_p = wml1.selectbox("Mẫu Watermark đã lưu", ["(Chọn mẫu)"] + list(wm_saved.keys()), key="sel_wm_p", label_visibility="collapsed")
            if wml2.button("Áp dụng WM", key="apply_wm_p") and sel_wm_p in wm_saved:
                _queue_state_updates(wm_saved[sel_wm_p], f"Đã nạp mẫu Watermark: {sel_wm_p}")
            if wml3.button("🗑️", key="del_wm_p") and sel_wm_p in wm_saved:
                delete_section_preset("watermark_bar", sel_wm_p)
                st.rerun()

            wms1, wms2 = st.columns([2.4, 1])
            new_wm_name = wms1.text_input("Tên mẫu WM", placeholder="VD: Thẻ kính @giadinhsudo", key="new_wm_p_name", label_visibility="collapsed")
            if wms2.button("💾 Lưu Watermark", key="save_wm_p"):
                try:
                    save_section_preset("watermark_bar", new_wm_name, wm_payload)
                    st.toast(f"Đã lưu mẫu Watermark «{new_wm_name}»!", icon="💾")
                    st.rerun()
                except Exception as e:
                    st.error(str(e))

        # ---- 4. LƯU TRỌN BỘ CHỐT ĐƠN & LƯU HỒ SƠ ĐẶC TRƯNG KÊNH (BRAND KIT) ----
        full_conversion_payload = {**hook_payload, **deal_cta_payload, **wm_payload}
        full_channel_payload = {
            "brand_tags_w": st.session_state.get("brand_tags_w", ""),
            "blocked_tags_w": st.session_state.get("blocked_tags_w", ""),
            "eq_preset_w": eq_preset,
            "enable_sfx_w": bool(enable_sfx),
            **sub_payload,
            **full_conversion_payload,
        }

        with st.container(border=True):
            st.markdown("#### ⭐ Lưu Toàn Bộ Thành Đặc Trưng Kênh (Brand Kit)")
            st.caption("Lưu gộp tất cả: Phụ đề + Bộ Chốt Đơn (Hook, Tem Giá, CTA, Watermark, Progress Bar) + Hashtag + Âm thanh.")

            ck1, ck2, ck3 = st.columns([2.0, 1.1, 1.1])
            new_ch_name = ck1.text_input("Đặt tên Hồ sơ Kênh mới (hoặc trùng tên cũ để cập nhật)", placeholder="VD: Gia Đình Sudo – Review Áo", key="new_channel_name_in")
            ck2.write("")
            if ck2.button("💾 Lưu Bộ Chốt Đơn", use_container_width=True, key="save_conv_only_btn"):
                try:
                    save_section_preset("conversion", new_ch_name or f"BoChotDon_{datetime.now(VN_TZ).strftime('%H%M')}", full_conversion_payload)
                    st.toast("Đã lưu trọn bộ Chốt Đơn!", icon="💾")
                    st.rerun()
                except Exception as e:
                    st.error(str(e))
            ck3.write("")
            if ck3.button("⭐ Lưu Hồ Sơ Kênh", type="primary", use_container_width=True, key="save_full_ch_btn"):
                try:
                    save_channel_preset(new_ch_name, full_channel_payload)
                    st.toast(f"Đã lưu Hồ sơ Kênh «{new_ch_name}»!", icon="⭐")
                    st.rerun()
                except Exception as e:
                    st.error(str(e))

            # Quản lý danh sách Hồ sơ Kênh & Bộ Chốt Đơn đã lưu
            mg1, mg2, mg3, mg4 = st.columns([2.0, 0.9, 1.1, 0.7])
            all_chs = list(PRESETS_DATA.get("channels", {}).keys())
            sel_manage_ch = mg1.selectbox("Quản lý Hồ sơ Kênh đã lưu", ["(Chọn kênh)"] + all_chs, key="manage_ch_sel")
            mg2.write("")
            if mg2.button("Áp dụng", key="mg_apply_ch") and sel_manage_ch in PRESETS_DATA.get("channels", {}):
                ch_data = dict(PRESETS_DATA["channels"][sel_manage_ch])
                if ch_data.get("brand_tags_w"):
                    ch_data["hashtags_text_val"] = ch_data["brand_tags_w"]
                _queue_state_updates(ch_data, f"Đã nạp Hồ sơ Kênh: {sel_manage_ch}")
            mg3.write("")
            if mg3.button("Đặt mặc định", key="mg_def_ch") and sel_manage_ch in PRESETS_DATA.get("channels", {}):
                set_default_channel(sel_manage_ch)
                st.toast(f"Đã đặt «{sel_manage_ch}» làm mặc định khi mở web!", icon="⭐")
                st.rerun()
            mg4.write("")
            if mg4.button("🗑️", key="mg_del_ch") and sel_manage_ch in PRESETS_DATA.get("channels", {}):
                delete_channel_preset(sel_manage_ch)
                st.rerun()

            conv_saved = sections_store.get("conversion", {})
            if conv_saved:
                cv1, cv2, cv3 = st.columns([2.4, 1.0, 0.7])
                sel_cv = cv1.selectbox("Hoặc nạp riêng Bộ Chốt Đơn đã lưu", ["(Chọn Bộ Chốt Đơn)"] + list(conv_saved.keys()), key="sel_conv_p")
                cv2.write("")
                if cv2.button("Áp dụng Bộ", key="apply_conv_p") and sel_cv in conv_saved:
                    _queue_state_updates(conv_saved[sel_cv], f"Đã nạp Bộ Chốt Đơn: {sel_cv}")
                cv3.write("")
                if cv3.button("🗑️", key="del_conv_p") and sel_cv in conv_saved:
                    delete_section_preset("conversion", sel_cv)
                    st.rerun()

            with st.expander("📦 Xuất / Nhập file Đặc trưng Kênh (.json) – Giữ vĩnh viễn trên Web Cloud"):
                st.caption("Tải file `.json` về máy để sao lưu hoặc nạp lại bất cứ lúc nào kể cả khi server miễn phí khởi động lại.")
                ex1, ex2 = st.columns(2)
                ex1.download_button(
                    "⬇️ Tải file đặc trưng kênh (.json)",
                    data=export_presets_json(PRESETS_DATA),
                    file_name="channel_presets.json",
                    mime="application/json",
                    use_container_width=True,
                )
                up_preset_json = ex2.file_uploader("Nạp lại từ file .json", type=["json"], key="up_preset_json_file", label_visibility="collapsed")
                if up_preset_json is not None and ex2.button("📥 Nhập & Gộp mẫu đã lưu", use_container_width=True):
                    try:
                        import_presets_json(up_preset_json.getvalue().decode("utf-8"), merge=True)
                        st.toast("Đã nạp toàn bộ Hồ sơ Kênh & mẫu từ file!", icon="✅")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Lỗi file JSON: {e}")

    overlay_cfg = {
        "enable_sub": enable_sub,
        "sub_style": sub_style,
        "sub_y_ratio": sub_y_ratio,
        "sub_align": sub_align,
        "sub_scale": sub_scale,
        "sub_uppercase": sub_uppercase,
        "sub_text_color": sub_text_color,
        "sub_highlight_color": sub_highlight_color,
        "sub_stroke_color": sub_stroke_color,
        "sub_stroke_width": sub_stroke_width,
        "sub_box_bg": sub_box_bg,
        "sub_box_color": sub_box_color,
        "sub_box_opacity": sub_box_opacity,
        "hook_text": hook_text,
        "hook_duration": hook_duration,
        "hook_y_ratio": hook_y_ratio,
        "hook_bg_color": hook_bg_color,
        "hook_fg_color": hook_fg_color,
        "hook_border": hook_border,
        "deal_text": deal_text,
        "deal_position": deal_position,
        "deal_bg_color": deal_bg_color,
        "deal_fg_color": deal_fg_color,
        "enable_cta": enable_cta,
        "cta_text": cta_text,
        "cta_duration": cta_duration,
        "cta_color": cta_color,
        "cta_y_ratio": cta_y_ratio,
        "cta_bounce": cta_bounce,
        "watermark_text": watermark_text,
        "watermark_style": watermark_style,
        "watermark_position": watermark_position,
        "watermark_opacity": watermark_opacity,
        "watermark_scale": watermark_scale,
        "watermark_color": watermark_color,
        "progress_bar": progress_bar,
        "progress_position": progress_position,
        "progress_color": progress_color,
    }

    with d_right:
        st.subheader("📱 Xem trước bố cục trực tiếp")
        show_guides = st.checkbox("Hiện khung đỏ vùng nút bấm TikTok", value=True)
        prev_img = render_layout_preview(out_size, selected_font_path, overlay_cfg, show_safe_zones=show_guides)
        st.image(prev_img, caption="Mọi thay đổi màu/vị trí hoặc nạp Hồ sơ Kênh cập nhật tức thì tại đây", use_container_width=False, width=320)

# ---------------- TAB 3: NGUYÊN LIỆU MC ẢO / VIDEO / ẢNH ----------------
with tab_media:
    max_var = 5 if st.session_state["is_admin"] else int(SITE_CFG["max_variants_guest"])
    uploaded_hook_vid = None
    hook_clip_dur = 3.5
    transition_style = DEFAULTS.get("transition_style", "Zoom Punch (Giật nhẹ TikTok)")
    num_variants = 1

    avatar_media_up = None
    avatar_model_label = list(AVATAR_MODELS.keys())[0]
    custom_fal_ep = ""
    active_fal_key = ""
    avatar_prompt_text = ""
    avatar_layout_mode = "MC Toàn màn hình xuyên suốt"
    avatar_hook_sec = 8.0
    pip_pos = "Góc dưới phải"
    pip_size_ratio = 0.34
    extra_prod_vids = None
    extra_prod_imgs = None
    use_colab_gpu = True
    colab_url_in = ""
    colab_pose_id = "gesture_1"
    colab_steps = 6

    if is_avatar:
        av_left, av_right = st.columns(2, gap="large")
        with av_left:
            st.subheader("🧑‍🎤 1. Ảnh / Ảnh động người mẫu mặc sản phẩm")
            avatar_media_up = st.file_uploader(
                "Tải 1 Ảnh rõ mặt + thân trên (.jpg/.png) hoặc Ảnh động/Clip (.gif/.mp4)",
                type=["jpg", "jpeg", "png", "webp", "gif", "mp4", "mov"],
                key="avatar_src_up",
            )
            if avatar_media_up is not None:
                if Path(avatar_media_up.name).suffix.lower() in (".mp4", ".mov"):
                    # _AUTO_SYNC_TO_TAB8_
                    try:
                        from studio_all_in_one.shopee_video_scheduler import auto_register_exported_video as _reg_tab8
                        _t8_cand = (avatar_media_up)
                        if isinstance(_t8_cand, (str, Path)) and Path(str(_t8_cand)).suffix.lower() in {'.mp4', '.mov', '.mkv', '.webm'}:
                            _t8_title = str(st.session_state.get('rmx_hook_title') or st.session_state.get('fb7_hook_title') or st.session_state.get('hook_title') or st.session_state.get('video_title') or '').strip()
                            _t8_cap = str(st.session_state.get('rmx_caption') or st.session_state.get('fb7_caption') or st.session_state.get('fb7_post_caption') or st.session_state.get('post_caption') or st.session_state.get('caption_text') or st.session_state.get('script_input') or '').strip()
                            _t8_prod = str(st.session_state.get('rmx_product_name') or st.session_state.get('fb7_product_name') or st.session_state.get('product_name') or st.session_state.get('affiliate_product') or '').strip()
                            _reg_tab8(_t8_cand, title=_t8_title, caption=_t8_cap, product_ref=_t8_prod, source_tab='Affiliate Studio Pro')
                    except Exception:
                        pass
                    st.video(avatar_media_up)
                else:
                    st.image(avatar_media_up, width=220, caption="Ảnh mẫu đầu vào")

            st.subheader("🤖 2. Máy chủ GPU dựng cử động Tay – Mắt – Miệng")
            avatar_backend = st.radio(
                "Chọn máy chủ xử lý GPU",
                [
                    "🟢 Google Colab / Kaggle GPU Miễn phí 100% (EchoMimic V2)",
                    "⚡ fal.ai Cloud GPU (Trả phí – Chạy 24/7)",
                ],
                key="av_backend_radio",
            )
            use_colab_gpu = avatar_backend.startswith("🟢")

            if use_colab_gpu:
                saved_colab = SITE_CFG.get("colab_avatar_url", "") or get_secret("COLAB_AVATAR_URL", "")
                colab_url_in = st.text_input(
                    "Dán link Colab / Kaggle GPU (dạng https://xxxx.trycloudflare.com)",
                    value=saved_colab,
                    placeholder="Chạy file colab_avatar_server.ipynb rồi dán link vào đây",
                )
                cc1, cc2 = st.columns([1.4, 1])
                pose_map = {
                    "Cử chỉ 1: Tay chỉ nhẹ giới thiệu áo/sản phẩm": "gesture_1",
                    "Cử chỉ 2: Vung tay review tự nhiên": "gesture_2",
                    "Cử chỉ 3: Nhấn mạnh & chốt đơn": "gesture_3",
                }
                pose_lbl = cc1.selectbox("Mẫu cử động tay & thân trên", list(pose_map.keys()))
                colab_pose_id = pose_map[pose_lbl]
                colab_steps = cc2.slider("Độ mịn (6 = nhanh trên T4)", 4, 12, 6)

                cb1, cb2 = st.columns(2)
                if cb1.button("🔌 Kiểm tra kết nối GPU"):
                    ok, msg = check_colab_server(colab_url_in)
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)
                if st.session_state["is_admin"] and cb2.button("💾 [Admin] Lưu link GPU cho cả web"):
                    SITE_CFG["colab_avatar_url"] = colab_url_in.strip()
                    save_site_config(SITE_CFG)
                    st.success("Đã lưu link GPU mặc định!")
            else:
                avatar_model_label = st.selectbox("Chọn công nghệ AI", list(AVATAR_MODELS.keys()))
                av_meta = AVATAR_MODELS[avatar_model_label]
                if av_meta["supports_prompt"]:
                    p_choice = st.selectbox("Kịch bản cử chỉ Tay & Mắt", list(AVATAR_ACTION_PROMPTS.keys()))
                    avatar_prompt_text = st.text_area("Mô tả hành động chi tiết (tiếng Anh)", value=AVATAR_ACTION_PROMPTS[p_choice], height=85)
                user_fal = st.text_input("fal.ai API Key (FAL_KEY)", type="password", placeholder="Đã có trên server" if SERVER_FAL_KEY else "Dán FAL_KEY", key="in_fal_key") if allow_keys else ""
                active_fal_key = user_fal.strip() or SERVER_FAL_KEY
                custom_fal_ep = st.text_input("Endpoint fal.ai tùy chỉnh (tùy chọn)", placeholder="Để trống nếu dùng mặc định")

        with av_right:
            st.subheader("🎬 3. Kiểu dàn dựng bán hàng")
            avatar_layout_mode = st.radio(
                "Cách kết hợp MC Ảo vào video",
                [
                    "MC Toàn màn hình xuyên suốt",
                    "MC Dẫn Hook đầu + Cận cảnh Video/Ảnh sản phẩm sau (Tiết kiệm GPU ⭐)",
                    "MC Góc màn hình (Picture-in-Picture) đè lên Video/Ảnh sản phẩm",
                ],
            )
            if "Hook đầu" in avatar_layout_mode:
                avatar_hook_sec = st.slider("Thời lượng MC nói ở đầu video (giây)", 3.0, 15.0, 6.0, 0.5)
            elif "Góc màn hình" in avatar_layout_mode:
                avatar_hook_sec = st.slider("Thời lượng tối đa MC xuất hiện (giây)", 4.0, 25.0, 12.0, 1.0)
                pc1, pc2 = st.columns(2)
                pip_pos = pc1.selectbox("Vị trí khung MC", ["Góc dưới phải", "Góc dưới trái", "Góc trên phải", "Góc trên trái"])
                pip_size_ratio = pc2.slider("Kích thước khung MC", 0.24, 0.45, 0.34, 0.02)

            if "Toàn màn hình" not in avatar_layout_mode:
                st.markdown("**Tải thêm nguyên liệu sản phẩm (Video hoặc Ảnh cận cảnh):**")
                extra_prod_vids = st.file_uploader("Video quay cận áo/sản phẩm (.mp4/.mov)", accept_multiple_files=True, type=["mp4", "mov"], key="av_ext_v")
                extra_prod_imgs = st.file_uploader("Hoặc bộ Ảnh cận sản phẩm (.jpg/.png)", accept_multiple_files=True, type=["jpg", "jpeg", "png", "webp"], key="av_ext_i")

    elif is_remix:
        m_left, m_right = st.columns(2, gap="large")
        with m_left:
            st.subheader("🎯 Ghim Clip Hook 3–5s đầu (Tùy chọn)")
            uploaded_hook_vid = st.file_uploader("Clip ăn tiền nhất ghim cứng ở đầu video", type=["mp4", "mov", "mkv"], key="hook_vid_up")
            hook_clip_dur = st.slider("Thời lượng clip Hook đầu (giây)", 1.5, 6.0, 3.5, 0.5)

            st.subheader("🎞️ Kho Video sản phẩm để Remix")
            uploaded_videos = st.file_uploader("Tải lên 1 hoặc nhiều video (.mp4 / .mov)", accept_multiple_files=True, type=["mp4", "mov", "mkv"])
            only_new_vid = st.checkbox("Chỉ dùng video vừa tải (xóa video cũ trong phiên)", value=True)
            existing_vids = list_media(USER_VID_DIR, VIDEO_EXTS)
            if existing_vids:
                st.caption(f"Đang có {len(existing_vids)} video trong phiên: " + ", ".join(p.name for p in existing_vids[:5]))

        with m_right:
            st.subheader("✂️ Nhịp cắt, Chuyển cảnh & Anti-Duplicate")
            tr_opts = [
                "Zoom Punch (Giật nhẹ TikTok)",
                "Cắt nhanh (Hard Cut)",
                "Flash trắng (Chớp sáng)",
                "Mờ dần (CrossFade)",
            ]
            def_t_idx = tr_opts.index(transition_style) if transition_style in tr_opts else 0
            transition_style = st.selectbox("Hiệu ứng chuyển cảnh", tr_opts, index=def_t_idx)

            r1, r2, r3 = st.columns(3)
            clip_min = r1.slider("Cắt tối thiểu (s)", 0.8, 3.0, 1.4, 0.1)
            clip_max = r2.slider("Cắt tối đa (s)", 1.4, 5.0, 2.5, 0.1)
            fade_sec = r3.slider("CrossFade (s)", 0.0, 0.8, 0.25, 0.05)

            a1, a2 = st.columns(2)
            ad_zoom = a1.checkbox("Zoom nhẹ ngẫu nhiên (1.03–1.09x)", value=True)
            ad_speed = a1.checkbox("Đổi nhẹ tốc độ (1.02–1.08x)", value=True)
            ad_color = a2.checkbox("Tinh chỉnh nhẹ sáng/tương phản", value=True)
            ad_flip = a2.checkbox("Lật ngang ngẫu nhiên (tắt nếu clip có chữ)", value=False)

            num_variants = st.slider("📦 Xuất hàng loạt số biến thể khác nhau", 1, max_var, 1)
    else:
        st.subheader("🖼️ Kho Ảnh sản phẩm / Minh họa")
        uploaded_images = st.file_uploader("Tải lên nhiều ảnh (.jpg / .png)", accept_multiple_files=True, type=["jpg", "jpeg", "png", "webp"])
        if paste_image_button is not None:
            paste = paste_image_button("📋 Dán ảnh từ clipboard")
            if paste.image_data is not None:
                buf = io.BytesIO()
                paste.image_data.convert("RGB").save(buf, format="PNG")
                png = buf.getvalue()
                h = hashlib.md5(png).hexdigest()
                if h not in st.session_state["pasted_hashes"]:
                    st.session_state["pasted_hashes"].append(h)
                    st.session_state["pasted_imgs"].append(png)

        if st.session_state["pasted_imgs"]:
            st.write(f"Đã dán **{len(st.session_state['pasted_imgs'])}** ảnh:")
            cols = st.columns(min(len(st.session_state["pasted_imgs"]), 6))
            for idx, png in enumerate(st.session_state["pasted_imgs"]):
                cols[idx % len(cols)].image(png, caption=f"paste {idx + 1}", width=95)
            if st.button("🗑️ Xóa ảnh đã dán"):
                st.session_state["pasted_imgs"] = []
                st.session_state["pasted_hashes"] = []
                st.rerun()

        only_new_img = st.checkbox("Chỉ dùng ảnh vừa tải/dán (xóa ảnh cũ trong phiên)", value=True)
        sc1, sc2 = st.columns(2)
        fade_sec = sc1.slider("Chuyển cảnh mờ (giây)", 0.0, 1.2, 0.45, 0.05)
        num_variants = sc2.slider("📦 Xuất số biến thể (đảo thứ tự & hiệu ứng)", 1, max_var, 1)

st.divider()

if st.button("🚀 Bắt đầu tạo Video Hoàn Chỉnh", type="primary"):
    voice_input_obj = recorded_voice if recorded_voice is not None else uploaded_voice
    if selected_engine == "upload" and voice_input_obj is None:
        st.error("Hãy bấm micro thu âm hoặc tải lên 1 file ghi âm (.mp3/.wav/.m4a) ở cột bên trái.")
        st.stop()
    if selected_engine != "upload" and not clean_text(script_input):
        st.error("Chưa có lời thoại. Hãy sang Tab 1 nhập lời thoại hoặc bấm AI viết kịch bản.")
        st.stop()

    hook_vid_path = None
    avatar_src_path = None
    source_videos: list[Path] = []
    source_images: list[Path] = []

    if is_avatar:
        if avatar_media_up is None:
            st.error("Hãy sang Tab 3 tải lên 1 Ảnh hoặc Ảnh động/Clip người mẫu trước.")
            st.stop()
        avatar_src_path = USER_DATA_DIR / f"avatar_in{Path(avatar_media_up.name).suffix.lower()}"
        avatar_src_path.write_bytes(avatar_media_up.getbuffer())

        if "Toàn màn hình" not in avatar_layout_mode:
            if extra_prod_vids:
                for old in list_media(USER_VID_DIR, VIDEO_EXTS):
                    old.unlink(missing_ok=True)
                for vf in extra_prod_vids:
                    (USER_VID_DIR / Path(vf.name).name).write_bytes(vf.getbuffer())
                source_videos = list_media(USER_VID_DIR, VIDEO_EXTS)
            if extra_prod_imgs:
                for old in list_media(USER_IMG_DIR, IMAGE_EXTS):
                    old.unlink(missing_ok=True)
                for im in extra_prod_imgs:
                    (USER_IMG_DIR / Path(im.name).name).write_bytes(im.getbuffer())
                source_images = list_media(USER_IMG_DIR, IMAGE_EXTS)
            if not source_videos and not source_images:
                st.error("Chế độ MC kết hợp cần tải thêm ít nhất 1 Video hoặc 1 Ảnh sản phẩm ở cột bên phải Tab 3.")
                st.stop()

    elif is_remix:
        if uploaded_hook_vid is not None:
            hook_vid_path = USER_DATA_DIR / f"hook_clip{Path(uploaded_hook_vid.name).suffix}"
            hook_vid_path.write_bytes(uploaded_hook_vid.getbuffer())
        if uploaded_videos:
            if only_new_vid:
                for old in list_media(USER_VID_DIR, VIDEO_EXTS):
                    old.unlink(missing_ok=True)
            for vf in uploaded_videos:
                (USER_VID_DIR / Path(vf.name).name).write_bytes(vf.getbuffer())
        source_videos = list_media(USER_VID_DIR, VIDEO_EXTS)
        if not source_videos and hook_vid_path is None:
            st.error("Chưa có video sản phẩm nào. Hãy sang Tab 3 tải lên ít nhất 1 video.")
            st.stop()
    else:
        pasted = st.session_state["pasted_imgs"]
        if uploaded_images or pasted:
            if only_new_img:
                for old in list_media(USER_IMG_DIR, IMAGE_EXTS):
                    old.unlink(missing_ok=True)
            for img in uploaded_images or []:
                (USER_IMG_DIR / Path(img.name).name).write_bytes(img.getbuffer())
            for i, png in enumerate(pasted):
                (USER_IMG_DIR / f"paste_{i + 1:03d}.png").write_bytes(png)
        source_images = list_media(USER_IMG_DIR, IMAGE_EXTS)
        if not source_images:
            st.error("Chưa có ảnh nào. Hãy sang Tab 3 tải lên ít nhất 1 ảnh.")
            st.stop()

    bgm_path = None
    if uploaded_bgm is not None:
        bgm_path = USER_DATA_DIR / f"uploaded_bgm{Path(uploaded_bgm.name).suffix}"
        bgm_path.write_bytes(uploaded_bgm.getbuffer())
    elif bgm_choice != "Không dùng nhạc nền":
        bgm_path = ASSETS_MUSIC_DIR / bgm_choice

    voice_wav = USER_DATA_DIR / "voice.wav"
    mixed_wav = USER_DATA_DIR / "final_audio.wav"
    segments: list[dict] = []

    try:
        if selected_engine == "upload":
            v_ext = Path(getattr(voice_input_obj, "name", "recorded.wav")).suffix or ".wav"
            raw_v = USER_DATA_DIR / f"user_voice{v_ext}"
            raw_v.write_bytes(voice_input_obj.getvalue())
            with st.spinner("Đang chuẩn hóa file giọng thu âm..."):
                voice_dur = prepare_uploaded_voice(raw_v, voice_wav)
            st.success(f"✅ Đã nạp giọng thu âm thật ({voice_dur:.1f}s)")
            if clean_text(script_input):
                sents = split_sentences(script_input)
                wts = [max(1, len(s.replace(" ", ""))) for s in sents]
                tot_w = sum(wts)
                cur_t = 0.0
                for s_txt, wt in zip(sents, wts):
                    sd = voice_dur * (wt / tot_w)
                    segments.append({"text": s_txt, "start": cur_t, "end": cur_t + sd})
                    cur_t += sd
        else:
            narration = clean_text(script_input)
            bar = st.progress(0.0, text=f"Đang tạo giọng đọc ({selected_engine.upper()})...")
            voice_dur, segments = create_voice_with_timings(
                text=narration,
                engine=selected_engine,
                voice_id=selected_voice_id,
                speed_pct=speed_pct,
                pause_sec=pause_sec,
                out_wav=voice_wav,
                pitch_hz=pitch_hz,
                api_key=active_tts_key,
                vbee_app_id=active_vbee_app_id,
                eleven_cfg=eleven_cfg,
                auto_fallback_piper=True,
                progress=lambda i, n: bar.progress(i / n, text=f"Đang tạo giọng đọc: câu {i + 1}/{n}"),
            )
            bar.empty()
            st.success(f"✅ Đã tạo giọng đọc ({voice_dur:.1f}s)")

        sfx_cta_t = (
            max(0.5, voice_dur - min(float(cta_duration), voice_dur * 0.6))
            if (enable_cta and cta_text.strip())
            else None
        )
        with st.spinner(f"Đang xử lý âm thanh ({eq_preset}, nhạc nền & SFX)..."):
            mix_voice_and_bgm(
                voice_wav=voice_wav,
                out_wav=mixed_wav,
                bgm_path=bgm_path,
                bgm_volume=bgm_volume,
                eq_preset=eq_preset,
                enable_sfx=enable_sfx,
                sfx_hook=bool(hook_text.strip()),
                sfx_cta_start=sfx_cta_t,
            )
        st.success("✅ Đã hoàn tất âm thanh phòng thu")

        avatar_raw_mp4 = USER_DATA_DIR / "avatar_generated.mp4"
        if is_avatar:
            max_av_dur = (
                min(voice_dur, 12.0) if (use_colab_gpu and "Toàn màn hình" in avatar_layout_mode)
                else (None if "Toàn màn hình" in avatar_layout_mode else min(voice_dur, float(avatar_hook_sec)))
            )
            av_status = st.empty()
            if use_colab_gpu:
                av_status.info("🟢 Đang gửi ảnh & giọng sang Google Colab / Kaggle GPU (EchoMimic V2)...")
                generate_avatar_via_colab(
                    media_path=avatar_src_path,
                    voice_wav=voice_wav,
                    out_mp4=avatar_raw_mp4,
                    colab_url=colab_url_in,
                    pose_style=colab_pose_id,
                    steps=colab_steps,
                    max_duration=max_av_dur,
                    status_cb=lambda msg: av_status.info(f"🟢 {msg}"),
                )
            else:
                av_meta = AVATAR_MODELS[avatar_model_label]
                ep_to_use = custom_fal_ep.strip() or av_meta["endpoint"]
                av_status.info("⚡ Đang kết nối fal.ai Cloud GPU...")
                generate_talking_avatar_video(
                    media_path=avatar_src_path,
                    voice_wav=voice_wav,
                    out_mp4=avatar_raw_mp4,
                    api_key=active_fal_key,
                    endpoint=ep_to_use,
                    input_mode=av_meta["mode"],
                    action_prompt=avatar_prompt_text,
                    max_duration=max_av_dur,
                    status_cb=lambda msg: av_status.info(f"⚡ {msg}"),
                )
            av_status.empty()
            st.success("✅ Đã tạo xong video MC Ảo cử động Tay – Mắt – Miệng!")

        cues: list[dict] = []
        if enable_sub:
            if sub_engine == "whisper" and has_whisper:
                with st.spinner(f"Đang chạy Whisper ({whisper_model}) căn nhịp phụ đề..."):
                    cues = build_cues_from_whisper(voice_wav, model_size=whisper_model, max_words=sub_words)
            elif segments:
                cues = build_cues_from_tts_segments(segments, max_words=sub_words)
            if cues:
                st.success(f"✅ Đã đồng bộ {len(cues)} nhịp phụ đề Karaoke")

        timestamp = datetime.now(VN_TZ).strftime("%Y%m%d_%H%M%S")
        generated_files: list[Path] = []
        compositor = OverlayCompositor(
            cues=cues,
            total_duration=voice_dur,
            out_size=out_size,
            font_path=selected_font_path,
            config=overlay_cfg,
        )

        for v_idx in range(num_variants):
            out_file = USER_OUT_DIR / f"video_{timestamp}_v{v_idx + 1}.mp4"
            with st.spinner(f"🎬 Đang hoàn thiện video {v_idx + 1}/{num_variants}..."):
                sources_to_close = []

                if is_avatar:
                    if "Toàn màn hình" in avatar_layout_mode:
                        base_track, srcs = build_avatar_fullscreen_track(avatar_raw_mp4, voice_dur, out_size, reframe_mode)
                        sources_to_close.extend(srcs)
                    elif "Hook đầu" in avatar_layout_mode:
                        if source_videos:
                            base_track, srcs = build_remix_track(
                                video_files=source_videos,
                                target_duration=voice_dur,
                                out_size=out_size,
                                clip_min=1.5,
                                clip_max=2.6,
                                fade=0.2,
                                reframe_mode=reframe_mode,
                                anti_dup={"zoom": True, "speed": True, "color": True, "flip": False},
                                hook_video=avatar_raw_mp4,
                                hook_clip_dur=float(avatar_hook_sec),
                                transition_style="Zoom Punch (Giật nhẹ TikTok)",
                            )
                            sources_to_close.extend(srcs)
                        else:
                            av_track, av_srcs = build_avatar_fullscreen_track(avatar_raw_mp4, min(voice_dur, float(avatar_hook_sec)), out_size, reframe_mode)
                            sources_to_close.extend(av_srcs)
                            rem = max(0.0, voice_dur - av_track.duration)
                            if rem > 0.3:
                                from moviepy import concatenate_videoclips
                                sl_track = build_slideshow_track(source_images, rem, out_size, fade=0.4, reframe_mode=reframe_mode)
                                base_track = concatenate_videoclips([av_track, sl_track], method="compose")
                            else:
                                base_track = av_track
                    else:
                        if source_videos:
                            prod_track, p_srcs = build_remix_track(
                                video_files=source_videos,
                                target_duration=voice_dur,
                                out_size=out_size,
                                reframe_mode=reframe_mode,
                                anti_dup={"zoom": True, "speed": True, "color": False, "flip": False},
                            )
                            sources_to_close.extend(p_srcs)
                        else:
                            prod_track = build_slideshow_track(source_images, voice_dur, out_size, fade=0.4, reframe_mode=reframe_mode)
                        base_track, av_srcs = build_avatar_pip_track(
                            base_track=prod_track,
                            avatar_mp4=avatar_raw_mp4,
                            target_duration=voice_dur,
                            out_size=out_size,
                            pip_position=pip_pos,
                            pip_width_ratio=pip_size_ratio,
                        )
                        sources_to_close.extend(av_srcs)

                elif is_remix:
                    anti_dup_cfg = {"zoom": ad_zoom, "speed": ad_speed, "color": ad_color, "flip": ad_flip}
                    base_track, srcs = build_remix_track(
                        video_files=source_videos,
                        target_duration=voice_dur,
                        out_size=out_size,
                        clip_min=min(clip_min, clip_max),
                        clip_max=max(clip_min, clip_max),
                        fade=fade_sec,
                        reframe_mode=reframe_mode,
                        anti_dup=anti_dup_cfg,
                        hook_video=hook_vid_path,
                        hook_clip_dur=hook_clip_dur,
                        transition_style=transition_style,
                    )
                    sources_to_close.extend(srcs)
                else:
                    base_track = build_slideshow_track(
                        images=source_images,
                        target_duration=voice_dur,
                        out_size=out_size,
                        fade=fade_sec,
                        reframe_mode=reframe_mode,
                        shuffle_order=(v_idx > 0),
                    )

                render_final_video(
                    base_track=base_track,
                    audio_path=mixed_wav,
                    compositor=compositor,
                    out_path=out_file,
                    fps=30,
                    sources_to_close=sources_to_close,
                )
                generated_files.append(out_file)

        record_stat("videos_generated", len(generated_files))
        st.success(f"🎉 Hoàn tất! Đã tạo {len(generated_files)} video.")

    except Exception as e:
        st.error(f"Lỗi trong quá trình dựng video: {e}")
        st.stop()

    preview_cols = st.columns(min(len(generated_files), 3))
    for i, fpath in enumerate(generated_files):
        with preview_cols[i % len(preview_cols)]:
            st.markdown(f"**Biến thể {i + 1}** (`{fpath.name}`)")
            # _AUTO_SYNC_TO_TAB8_
            try:
                from studio_all_in_one.shopee_video_scheduler import auto_register_exported_video as _reg_tab8
                _t8_cand = (str(fpath))
                if isinstance(_t8_cand, (str, Path)) and Path(str(_t8_cand)).suffix.lower() in {'.mp4', '.mov', '.mkv', '.webm'}:
                    _t8_title = str(st.session_state.get('rmx_hook_title') or st.session_state.get('fb7_hook_title') or st.session_state.get('hook_title') or st.session_state.get('video_title') or '').strip()
                    _t8_cap = str(st.session_state.get('rmx_caption') or st.session_state.get('fb7_caption') or st.session_state.get('fb7_post_caption') or st.session_state.get('post_caption') or st.session_state.get('caption_text') or st.session_state.get('script_input') or '').strip()
                    _t8_prod = str(st.session_state.get('rmx_product_name') or st.session_state.get('fb7_product_name') or st.session_state.get('product_name') or st.session_state.get('affiliate_product') or '').strip()
                    _reg_tab8(_t8_cand, title=_t8_title, caption=_t8_cap, product_ref=_t8_prod, source_tab='Affiliate Studio Pro')
            except Exception:
                pass
            st.video(str(fpath))
            st.download_button(
                f"⬇️ Tải biến thể {i + 1}",
                data=fpath.read_bytes(),
                file_name=fpath.name,
                mime="video/mp4",
                key=f"dl_{fpath.name}",
            )

    if len(generated_files) > 1:
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for fp in generated_files:
                zf.write(fp, arcname=fp.name)
        st.download_button(
            f"📦 Tải tất cả {len(generated_files)} biến thể (.ZIP)",
            data=zip_buf.getvalue(),
            file_name=f"affiliate_batch_{timestamp}.zip",
            mime="application/zip",
        )
