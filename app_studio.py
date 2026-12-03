import hashlib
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
from core.config import (
    ASSETS_FONTS_DIR,
    ASSETS_MUSIC_DIR,
    AUDIO_EXTS,
    DEFAULT_SITE_CONFIG,
    EDGE_VOICE_PRESETS,
    ELEVENLABS_MODELS,
    ELEVENLABS_VOICES,
    FORMATS,
    FPT_VOICES,
    GEMINI_MODELS,
    IMAGE_EXTS,
    TMP_DIR,
    VIDEO_EXTS,
    VIETTEL_VOICES,
    VOCAL_EQ_PRESETS,
    get_secret,
    load_site_config,
    load_stats,
    record_stat,
    save_site_config,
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

st.set_page_config(page_title=SITE_CFG["site_title"], layout="wide")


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
    total = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return total / (1024 * 1024)


st.session_state.setdefault("session_id", uuid.uuid4().hex[:12])
st.session_state.setdefault("is_admin", False)
st.session_state.setdefault("script_text", "")
st.session_state.setdefault("hook_text_val", "")
st.session_state.setdefault("deal_text_val", "")
st.session_state.setdefault("cta_text_val", "BẤM GIỎ HÀNG GÓC TRÁI!")
st.session_state.setdefault("caption_text_val", "")
st.session_state.setdefault("hashtags_text_val", SITE_CFG.get("brand_hashtags", "#giadinhsudo"))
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
SERVER_FPT_KEY = get_secret("FPT_TTS_API_KEY", "")
SERVER_VIETTEL_TOKEN = get_secret("VIETTEL_TTS_TOKEN", "")
SERVER_ELEVEN_KEY = get_secret("ELEVENLABS_API_KEY", "")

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
    st.caption("Quản lý thương hiệu, hashtag, API Key giọng đọc/AI, giới hạn khách và kho nhạc/font.")

    stats = load_stats()
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Video đã xuất", stats.get("videos_generated", 0))
    m2.metric("Kịch bản AI đã tạo", stats.get("ai_scripts_generated", 0))
    m3.metric("Phiên người dùng đang lưu", len([p for p in SESSIONS_ROOT.iterdir() if p.is_dir()]))
    m4.metric("Dung lượng file tạm", f"{_folder_size_mb(SESSIONS_ROOT):.1f} MB")

    t_brand, t_ai, t_assets, t_sys = st.tabs([
        "🏷️ Thương hiệu, Hashtag & Giới hạn",
        "🤖 Cấu hình Gemini AI & Giọng đọc API",
        "🎵 Kho Nhạc & Font",
        "🧹 Hệ thống & Backup Config",
    ])

    with t_brand:
        new_title = st.text_input("Tiêu đề trang web", value=SITE_CFG["site_title"])
        new_sub = st.text_input("Mô tả ngắn dưới tiêu đề", value=SITE_CFG["site_subtitle"])
        new_ann = st.text_input("Banner thông báo đầu trang (để trống = ẩn)", value=SITE_CFG["announcement"])
        c1, c2 = st.columns(2)
        new_maint = c1.checkbox("Bật chế độ bảo trì (chặn khách tạo video)", value=SITE_CFG["maintenance_mode"])
        new_allow_key = c2.checkbox("Cho phép khách tự nhập API Key riêng (Gemini/FPT/ElevenLabs)", value=SITE_CFG["allow_user_api_key"])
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
            st.success("Đã lưu cài đặt thương hiệu & Hashtag!")

    with t_ai:
        st.subheader("🔑 Trạng thái API Keys trong Streamlit Secrets")
        ks1, ks2, ks3, ks4 = st.columns(4)
        ks1.metric("GEMINI_API_KEY", "Đã bật ✅" if SERVER_GEMINI_KEY else "Chưa cài")
        ks2.metric("FPT_TTS_API_KEY", "Đã bật ✅" if SERVER_FPT_KEY else "Chưa cài")
        ks3.metric("ELEVENLABS_API_KEY", "Đã bật ✅" if SERVER_ELEVEN_KEY else "Chưa cài")
        ks4.metric("VIETTEL_TTS_TOKEN", "Đã bật ✅" if SERVER_VIETTEL_TOKEN else "Chưa cài")

        cur_m_idx = GEMINI_MODELS.index(SITE_CFG["gemini_model"]) if SITE_CFG["gemini_model"] in GEMINI_MODELS else 0
        sel_model = st.selectbox("Model Gemini mặc định", GEMINI_MODELS, index=cur_m_idx)
        sys_prompt = st.text_area("System Prompt chỉ đạo AI viết kịch bản", value=SITE_CFG["gemini_system_prompt"], height=160)
        if st.button("💾 Lưu cấu hình AI", type="primary"):
            SITE_CFG["gemini_model"] = sel_model
            SITE_CFG["gemini_system_prompt"] = sys_prompt
            save_site_config(SITE_CFG)
            st.success("Đã lưu cấu hình AI!")

        if SERVER_GEMINI_KEY and st.button("🧪 Test kết nối Gemini API"):
            with st.spinner("Đang kiểm tra kết nối Gemini..."):
                try:
                    res = generate_ai_affiliate_pack(
                        SERVER_GEMINI_KEY, "Bình giữ nhiệt 1L", "giữ lạnh 24h", "99k",
                        "Review chân thật", 15, sel_model, sys_prompt,
                        SITE_CFG.get("brand_hashtags", ""), SITE_CFG.get("blocked_hashtags", ""),
                    )
                    st.success(f"Kết nối thành công với model: {res['model_used']}")
                    st.json(res)
                except Exception as e:
                    st.error(str(e))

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
                "⬇️ Tải file cấu hình site_config.json",
                data=json.dumps(SITE_CFG, ensure_ascii=False, indent=2),
                file_name="site_config.json",
                mime="application/json",
            )
            imp_cfg = st.file_uploader("Nạp lại từ file site_config.json", type=["json"])
            if imp_cfg and st.button("Áp dụng file cấu hình"):
                try:
                    save_site_config(json.loads(imp_cfg.getvalue().decode("utf-8")))
                    st.success("Đã nạp cấu hình thành công!")
                    st.rerun()
                except Exception as e:
                    st.error(f"File JSON không hợp lệ: {e}")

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

# ---- SIDEBAR: KHUNG HÌNH, 35+ GIỌNG ĐỌC, NGHE THỬ & NHẠC NỀN ----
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
    st.subheader("🎙️ Studio Giọng Đọc (35+ Giọng)")

    tts_engine_options = [
        "Edge-TTS Pro (12 giọng miễn phí 100%)",
        "FPT.AI (9 giọng Việt 3 miền cực thật)",
        "ElevenLabs AI (Giọng cảm xúc thật nhất)",
        "Viettel AI (10 giọng Việt 3 miền)",
    ]
    if has_piper:
        tts_engine_options.append("Piper Offline (Không cần mạng)")
    tts_engine_options.append("Tự upload file giọng thu âm")

    tts_mode = st.selectbox("Chọn nền tảng giọng đọc", tts_engine_options)

    selected_engine = "edge"
    selected_voice_id = "vi-VN-HoaiMyNeural"
    selected_voice_label = DEFAULTS.get("voice", list(EDGE_VOICE_PRESETS.keys())[0])
    active_tts_key = ""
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
        st.caption("💡 Dán chữ lời thoại vào Tab 1 để tự động chạy phụ đề Karaoke khớp giọng thu âm!")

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
        f_keys = list(FPT_VOICES.keys())
        f_choice = st.selectbox("Giọng Việt 3 miền FPT.AI", f_keys)
        selected_voice_id = FPT_VOICES[f_choice]
        user_fpt_key = ""
        if allow_keys:
            ph = "Đã có key sẵn trên server (để trống để dùng)" if SERVER_FPT_KEY else "Nhập FPT.AI API Key (miễn phí 100k ký tự/tháng)"
            user_fpt_key = st.text_input("FPT.AI API Key", type="password", placeholder=ph, key="in_fpt_key")
        active_tts_key = user_fpt_key.strip() or SERVER_FPT_KEY
        speed_pct = st.slider("Tốc độ đọc (%)", -20, 25, 5)
        pause_sec = st.slider("Nghỉ giữa câu (giây)", 0.0, 0.8, 0.20, 0.05)

    elif "Viettel AI" in tts_mode:
        selected_engine = "viettel"
        v_keys = list(VIETTEL_VOICES.keys())
        v_choice = st.selectbox("Giọng Việt 3 miền Viettel AI", v_keys)
        selected_voice_id = VIETTEL_VOICES[v_choice]
        user_vt_token = ""
        if allow_keys:
            ph = "Đã có token sẵn trên server (để trống để dùng)" if SERVER_VIETTEL_TOKEN else "Nhập Viettel AI Token từ viettelai.vn"
            user_vt_token = st.text_input("Viettel AI Token", type="password", placeholder=ph, key="in_vt_key")
        active_tts_key = user_vt_token.strip() or SERVER_VIETTEL_TOKEN
        speed_pct = st.slider("Tốc độ đọc (%)", -20, 20, 5)
        pause_sec = st.slider("Nghỉ giữa câu (giây)", 0.0, 0.8, 0.20, 0.05)

    elif "ElevenLabs" in tts_mode:
        selected_engine = "elevenlabs"
        user_el_key = ""
        if allow_keys:
            ph = "Đã có key sẵn trên server (để trống để dùng)" if SERVER_ELEVEN_KEY else "Nhập ElevenLabs API Key từ elevenlabs.io"
            user_el_key = st.text_input("ElevenLabs API Key", type="password", placeholder=ph, key="in_el_key")
        active_tts_key = user_el_key.strip() or SERVER_ELEVEN_KEY

        all_el_voices = dict(ELEVENLABS_VOICES)
        all_el_voices.update(st.session_state["custom_el_voices"])
        el_choice = st.selectbox("Chọn giọng ElevenLabs", list(all_el_voices.keys()))
        selected_voice_id = all_el_voices[el_choice]

        custom_vid = st.text_input("Hoặc dán Voice ID riêng (giọng Việt trên Voice Library)", placeholder="Để trống nếu dùng giọng đã chọn")
        if custom_vid.strip():
            selected_voice_id = custom_vid.strip()

        if active_tts_key and st.button("🔄 Tải danh sách giọng riêng từ tài khoản ElevenLabs"):
            try:
                st.session_state["custom_el_voices"] = fetch_elevenlabs_voices(active_tts_key)
                st.success(f"Đã nạp {len(st.session_state['custom_el_voices'])} giọng!")
                st.rerun()
            except Exception as e:
                st.error(str(e))

        el_model_lbl = st.selectbox("Model ElevenLabs", list(ELEVENLABS_MODELS.keys()))
        el_stab = st.slider("Độ ổn định (thấp = giàu cảm xúc hơn)", 0.20, 0.90, 0.45, 0.05)
        el_sim = st.slider("Độ rõ nét giọng gốc", 0.40, 1.00, 0.78, 0.05)
        el_style = st.slider("Cường độ diễn cảm (Style)", 0.00, 0.80, 0.35, 0.05)
        speed_pct = st.slider("Tốc độ đọc (%)", -15, 25, 5)
        pause_sec = st.slider("Nghỉ giữa câu (giây)", 0.0, 0.8, 0.18, 0.05)
        eleven_cfg = {
            "model_id": ELEVENLABS_MODELS[el_model_lbl],
            "stability": el_stab,
            "similarity": el_sim,
            "style": el_style,
        }

    elif "Piper Offline" in tts_mode:
        selected_engine = "piper"
        speed_pct = st.slider("Tốc độ đọc (%)", -20, 25, 5)
        pause_sec = st.slider("Nghỉ giữa câu (giây)", 0.0, 0.8, 0.22, 0.05)

    def_eq = DEFAULTS.get("eq_preset", VOCAL_EQ_PRESETS[0])
    eq_idx = VOCAL_EQ_PRESETS.index(def_eq) if def_eq in VOCAL_EQ_PRESETS else 0
    eq_preset = st.selectbox("🎧 Bộ lọc phòng thu (Vocal EQ)", VOCAL_EQ_PRESETS, index=eq_idx)
    enable_sfx = st.checkbox("✨ Chèn SFX tự động (Pop Hook / Ding CTA)", value=bool(DEFAULTS.get("enable_sfx", True)))

    if selected_engine != "upload":
        if st.button("🎧 Nghe thử giọng đang chọn"):
            with st.spinner("Đang tạo mẫu nghe thử..."):
                try:
                    sample_src = st.session_state.get("script_text", "").strip()
                    st.session_state["voice_preview_bytes"] = synth_preview_wav(
                        sample_text=sample_src,
                        engine=selected_engine,
                        voice_id=selected_voice_id,
                        speed_pct=speed_pct,
                        pitch_hz=pitch_hz,
                        api_key=active_tts_key,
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

mode = st.radio(
    "Chế độ sản xuất",
    ["🔥 Remix Video Affiliate (từ nhiều clip sản phẩm)", "🖼️ Slideshow Ảnh Ken Burns (từ bộ ảnh)"],
    horizontal=True,
)
is_remix = mode.startswith("🔥")

tab_content, tab_design, tab_media = st.tabs([
    "1️⃣ Kịch bản AI & Caption đăng bài",
    "2️⃣ Tùy chỉnh Phụ đề, Vị trí & Xem trước 9:16",
    "3️⃣ Nguyên liệu Video/Ảnh & Xuất bản",
])

# ---------------- TAB 1: KỊCH BẢN AI & CAPTION ĐĂNG BÀI ----------------
with tab_content:
    with st.container(border=True):
        st.subheader("🤖 Trợ lý AI viết kịch bản & Gói đăng bài")
        ai_c1, ai_c2, ai_c3 = st.columns([2, 1.3, 1])
        product_name = ai_c1.text_input("Tên sản phẩm *", placeholder="VD: Quạt cầm tay mini sò lạnh làm mát tức thì")
        script_style = ai_c2.selectbox(
            "Phong cách bán hàng",
            ["Review chân thật", "Săn deal FOMO", "Cảnh báo / Đừng mua vội", "Kể chuyện (Storytelling)", "So sánh trước & sau"],
        )
        target_sec = ai_c3.slider("Độ dài mục tiêu (giây)", 15, 60, 30, 5)

        highlights = st.text_area(
            "Điểm nổi bật / Mô tả sản phẩm (có thể copy mô tả sản phẩm dán vào đây)",
            height=80,
            placeholder="Pin trâu 12 tiếng, sò lạnh giảm 15 độ trong 3 giây, 100 cấp gió, màn hình LED hiển thị pin...",
        )

        d_c1, d_c2 = st.columns([1.4, 1.2])
        deal_info = d_c1.text_input("Giá bán / Ưu đãi", placeholder="Chỉ hơn 100k kèm mã freeship hôm nay")

        user_api_key = ""
        if allow_keys:
            ph = "Đã có key mặc định từ server (để trống để dùng miễn phí)" if SERVER_GEMINI_KEY else "Dán Gemini API Key miễn phí từ aistudio.google.com"
            user_api_key = d_c2.text_input("Gemini API Key (tùy chọn)", type="password", placeholder=ph)

        ht_c1, ht_c2 = st.columns(2)
        brand_tags_in = ht_c1.text_input(
            "🏷️ Hashtag luôn gắn vào bài",
            value=SITE_CFG.get("brand_hashtags", "#giadinhsudo"),
            placeholder="VD: #giadinhsudo #review",
        )
        blocked_tags_in = ht_c2.text_input(
            "🚫 Hashtag muốn loại bỏ",
            value=SITE_CFG.get("blocked_hashtags", "#tiktokshop"),
            placeholder="VD: #tiktokshop #affiliate",
        )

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
                        st.session_state["script_text"] = pack["script"]
                        st.session_state["hook_text_val"] = pack["hook_banner"]
                        st.session_state["deal_text_val"] = pack["deal_badge"]
                        st.session_state["cta_text_val"] = pack["cta_text"]
                        st.session_state["caption_text_val"] = pack["caption"]
                        st.session_state["hashtags_text_val"] = pack["hashtags"]
                        st.rerun()
                    except Exception as e:
                        st.error(str(e))

        if b_tpl.button("⚡ Tạo nhanh bản mẫu (Không cần API Key)"):
            pack = generate_offline_pack(
                product_name, highlights, deal_info, script_style,
                brand_hashtags=brand_tags_in, blocked_hashtags=blocked_tags_in,
            )
            st.session_state["ai_pack"] = pack
            st.session_state["script_text"] = pack["script"]
            st.session_state["hook_text_val"] = pack["hook_banner"]
            st.session_state["deal_text_val"] = pack["deal_badge"]
            st.session_state["cta_text_val"] = pack["cta_text"]
            st.session_state["caption_text_val"] = pack["caption"]
            st.session_state["hashtags_text_val"] = pack["hashtags"]
            st.rerun()

    script_input = st.text_area(
        f"Lời thoại đọc trong video (tối đa {SITE_CFG['max_script_chars']} ký tự — câu ngắn ngắt bằng dấu chấm)",
        height=165,
        key="script_text",
        max_chars=int(SITE_CFG["max_script_chars"]),
        placeholder="Nhập lời thoại hoặc bấm nút AI viết ở trên...",
    )

    pk = st.session_state.get("ai_pack") or {}
    exp_title = (
        f"✍️ Chỉnh sửa Caption, Hashtag & Comment Seeding ({pk.get('model_used', 'Tự nhập')})"
        if pk
        else "✍️ Chỉnh sửa Caption & Hashtag đăng bài"
    )
    with st.expander(exp_title, expanded=bool(pk)):
        st.text_area(
            "Nội dung Caption đăng bài (sửa trực tiếp theo ý bạn)",
            height=90,
            key="caption_text_val",
            placeholder="Nhập hoặc sửa caption đăng video tại đây...",
        )
        hc1, hc2 = st.columns([3, 1])
        hc1.text_input(
            "Danh sách Hashtag (sửa trực tiếp hoặc thêm hashtag riêng)",
            key="hashtags_text_val",
            placeholder="#giadinhsudo #review #xuhuong",
        )
        if hc2.button("🔄 Lọc & gắn lại Hashtag"):
            st.session_state["hashtags_text_val"] = normalize_hashtags(
                st.session_state["hashtags_text_val"],
                brand_tags=brand_tags_in,
                blocked_tags=blocked_tags_in,
            )
            st.rerun()

        combined_post = f"{st.session_state['caption_text_val'].strip()}\n\n{st.session_state['hashtags_text_val'].strip()}".strip()
        if combined_post:
            st.caption("📋 Bản hoàn chỉnh (bấm biểu tượng góc phải khung để copy nhanh):")
            st.code(combined_post, language=None)

        if pk.get("seeding_comments"):
            st.markdown("**Gợi ý Comment Seeding tăng tương tác:**")
            for cm in pk["seeding_comments"]:
                st.write(f"• {cm}")

# ---------------- TAB 2: TÙY CHỈNH PHỤ ĐỀ, VỊ TRÍ & XEM TRƯỚC ----------------
with tab_design:
    d_left, d_right = st.columns([1.35, 0.9], gap="large")

    with d_left:
        st.subheader("💬 Tùy chỉnh Phụ đề (Caption) trên video")
        enable_sub = st.checkbox("Bật phụ đề tự động", value=True)

        fonts_map = list_fonts()
        selected_font_path = None
        if fonts_map:
            font_choice = st.selectbox("Font chữ tiếng Việt", list(fonts_map.keys()))
            selected_font_path = fonts_map[font_choice]

        s1, s2 = st.columns(2)
        style_opts = [
            "Karaoke tô màu từ (CapCut)",
            "Karaoke khung nền từ (Pop Box)",
            "Phụ đề cổ điển (Cả cụm)",
            "Tối giản không khung nền",
        ]
        def_s_idx = style_opts.index(DEFAULTS.get("sub_style")) if DEFAULTS.get("sub_style") in style_opts else 0
        sub_style = s1.selectbox("Kiểu hiệu ứng phụ đề", style_opts, index=def_s_idx)

        pos_presets = {
            "Trên cùng (22%)": 0.22,
            "Giữa trên (38%)": 0.38,
            "Chính giữa màn hình (50%)": 0.50,
            "Vùng an toàn TikTok (70%)": 0.70,
            "Dưới thấp (80%)": 0.80,
            "Tùy chỉnh tự do (Slider)": None,
        }
        preset_keys = list(pos_presets.keys())
        def_p_idx = preset_keys.index(DEFAULTS.get("sub_pos_preset")) if DEFAULTS.get("sub_pos_preset") in preset_keys else 3
        sub_pos_preset = s2.selectbox("📍 Vị trí hiển thị Phụ đề", preset_keys, index=def_p_idx)

        p1, p2, p3 = st.columns(3)
        if pos_presets[sub_pos_preset] is None:
            sub_y_ratio = p1.slider("Vị trí dọc Y (10%–88%)", 0.10, 0.88, float(DEFAULTS.get("sub_y_ratio", 0.70)), 0.02)
        else:
            sub_y_ratio = float(pos_presets[sub_pos_preset])
            p1.metric("Tọa độ dọc Y", f"{int(sub_y_ratio * 100)}%")

        align_opts = ["Giữa", "Trái", "Phải"]
        sub_align = p2.selectbox("Căn lề ngang", align_opts, index=align_opts.index(DEFAULTS.get("sub_align", "Giữa")))
        sub_words = p3.slider("Số từ mỗi nhịp chữ", 2, 9, int(DEFAULTS.get("sub_words", 5)))

        f1, f2, f3 = st.columns(3)
        sub_scale = f1.slider("Cỡ chữ", 0.65, 1.50, float(DEFAULTS.get("sub_scale", 1.0)), 0.05)
        sub_stroke_width = f2.slider("Độ dày viền chữ", 0, 8, int(DEFAULTS.get("sub_stroke_width", 4)))
        sub_uppercase = f3.checkbox("Viết IN HOA toàn bộ", value=bool(DEFAULTS.get("sub_uppercase", True)))

        cl1, cl2, cl3, cl4 = st.columns(4)
        sub_text_color = cl1.color_picker("Màu chữ chính", value=DEFAULTS.get("sub_text_color", "#FFFFFF"))
        sub_highlight_color = cl2.color_picker("Màu Highlight từ", value=DEFAULTS.get("sub_highlight_color", "#FFE600"))
        sub_stroke_color = cl3.color_picker("Màu viền chữ", value=DEFAULTS.get("sub_stroke_color", "#000000"))
        sub_box_color = cl4.color_picker("Màu khung nền", value=DEFAULTS.get("sub_box_color", "#000000"))

        bx1, bx2 = st.columns(2)
        sub_box_bg = bx1.checkbox("Hiện khung hộp sau phụ đề", value=bool(DEFAULTS.get("sub_box_bg", True)))
        sub_box_opacity = bx2.slider("Độ đậm khung nền", 0.0, 1.0, float(DEFAULTS.get("sub_box_opacity", 0.58)), 0.05)

        sub_engine = "fast"
        whisper_model = "base"
        if has_whisper:
            wm1, wm2 = st.columns(2)
            sub_sync_opt = wm1.selectbox("Nguồn căn nhịp chữ", ["Tự đồng bộ TTS (Nhanh, đúng 100% chính tả)", "Whisper AI (Cho giọng tự thu)"])
            if "Whisper" in sub_sync_opt or selected_engine == "upload":
                sub_engine = "whisper"
                whisper_model = wm2.selectbox("Model Whisper", ["tiny", "base", "small"], index=1)

        st.divider()
        st.subheader("🔥 Bộ Chốt Đơn Affiliate (Hook • Tem Giá • CTA Giỏ Hàng • Watermark)")

        with st.expander("1. Banner Hook 3–5 giây đầu", expanded=True):
            hook_text = st.text_input("Nội dung Hook Banner (để trống = ẩn)", key="hook_text_val", placeholder="VD: ĐỪNG MUA QUẠT MINI NẾU CHƯA XEM!")
            hk1, hk2, hk3, hk4 = st.columns(4)
            hook_duration = hk1.number_input("Hiện (giây)", 1.0, 10.0, 4.0, 0.5)
            hook_y_ratio = hk2.slider("Vị trí dọc Hook", 0.05, 0.35, 0.11, 0.01)
            hook_bg_color = hk3.color_picker("Nền Hook", "#FFD700")
            hook_fg_color = hk4.color_picker("Chữ Hook", "#111111")

        with st.expander("2. Tem Giá / Deal & Mũi tên Giỏ hàng 5s cuối"):
            dl1, dl2, dl3 = st.columns([2, 1.2, 0.8])
            deal_text = dl1.text_input("Nội dung Tem Giá / Deal (để trống = ẩn)", key="deal_text_val", placeholder="VD: GIẢM 45% • CHỈ 99K")
            deal_position = dl2.selectbox("Vị trí Tem Giá", ["Góc trên phải", "Góc trên trái", "Giữa trên"])
            deal_bg_color = dl3.color_picker("Màu Tem", "#E5232D")

            ct1, ct2, ct3, ct4 = st.columns([1.1, 2, 1, 0.8])
            enable_cta = ct1.checkbox("Bật CTA Giỏ hàng", value=True)
            cta_text = ct2.text_input("Chữ nút CTA", key="cta_text_val")
            cta_duration = ct3.number_input("Hiện cuối (s)", 2.0, 10.0, 5.0, 0.5)
            cta_color = ct4.color_picker("Màu CTA", "#FF2D55")

        with st.expander("3. Watermark kênh & Thanh tiến trình (Progress Bar)"):
            wm_c1, wm_c2, wm_c3 = st.columns([1.8, 1.2, 1])
            if SITE_CFG.get("lock_watermark") and SITE_CFG.get("default_watermark") and not st.session_state["is_admin"]:
                watermark_text = SITE_CFG["default_watermark"]
                wm_c1.text_input("Watermark (khóa bởi Admin)", value=watermark_text, disabled=True)
            else:
                watermark_text = wm_c1.text_input("Tên kênh / Watermark", value=SITE_CFG.get("default_watermark", ""), placeholder="@giadinhsudo")
            watermark_position = wm_c2.selectbox("Vị trí Watermark", ["Góc trên trái", "Góc trên phải", "Giữa mờ", "Góc dưới phải"])
            watermark_opacity = wm_c3.slider("Độ rõ Watermark", 0.15, 0.95, 0.55, 0.05)

            pb1, pb2, pb3 = st.columns(3)
            progress_bar = pb1.checkbox("Thanh tiến trình", value=bool(DEFAULTS.get("progress_bar", True)))
            progress_position = pb2.selectbox("Vị trí thanh", ["Trên cùng", "Dưới cùng"])
            progress_color = pb3.color_picker("Màu thanh", value=DEFAULTS.get("progress_color", "#FFE600"))

        if st.session_state["is_admin"]:
            if st.button("📌 [Admin] Lưu kiểu phụ đề & giọng mặc định toàn trang"):
                SITE_CFG["defaults"].update({
                    "voice": selected_voice_label,
                    "speed_pct": speed_pct,
                    "pitch_hz": pitch_hz,
                    "pause_sec": pause_sec,
                    "eq_preset": eq_preset,
                    "enable_sfx": enable_sfx,
                    "sub_style": sub_style,
                    "sub_pos_preset": sub_pos_preset,
                    "sub_y_ratio": sub_y_ratio,
                    "sub_align": sub_align,
                    "sub_words": sub_words,
                    "sub_scale": sub_scale,
                    "sub_uppercase": sub_uppercase,
                    "sub_text_color": sub_text_color,
                    "sub_highlight_color": sub_highlight_color,
                    "sub_stroke_color": sub_stroke_color,
                    "sub_stroke_width": sub_stroke_width,
                    "sub_box_bg": sub_box_bg,
                    "sub_box_opacity": sub_box_opacity,
                    "sub_box_color": sub_box_color,
                    "progress_bar": progress_bar,
                    "progress_color": progress_color,
                })
                save_site_config(SITE_CFG)
                st.success("Đã lưu làm cấu hình mặc định cho tất cả người dùng mới!")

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
        "deal_text": deal_text,
        "deal_position": deal_position,
        "deal_bg_color": deal_bg_color,
        "enable_cta": enable_cta,
        "cta_text": cta_text,
        "cta_duration": cta_duration,
        "cta_color": cta_color,
        "watermark_text": watermark_text,
        "watermark_position": watermark_position,
        "watermark_opacity": watermark_opacity,
        "progress_bar": progress_bar,
        "progress_position": progress_position,
        "progress_color": progress_color,
    }

    with d_right:
        st.subheader("📱 Xem trước bố cục trực tiếp")
        show_guides = st.checkbox("Hiện khung đỏ vùng nút bấm TikTok", value=True)
        prev_img = render_layout_preview(out_size, selected_font_path, overlay_cfg, show_safe_zones=show_guides)
        st.image(prev_img, caption="Mọi thay đổi màu/vị trí bên trái cập nhật tức thì tại đây", use_container_width=False, width=320)

# ---------------- TAB 3: NGUYÊN LIỆU VIDEO/ẢNH & XUẤT BẢN ----------------
with tab_media:
    max_var = 5 if st.session_state["is_admin"] else int(SITE_CFG["max_variants_guest"])
    uploaded_hook_vid = None
    hook_clip_dur = 3.5
    transition_style = DEFAULTS.get("transition_style", "Zoom Punch (Giật nhẹ TikTok)")

    if is_remix:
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
    if is_remix:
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
            # Tự chia mốc phụ đề Karaoke nếu người dùng có dán chữ ở Tab 1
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

        cues: list[dict] = []
        if enable_sub:
            if sub_engine == "whisper" and has_whisper:
                with st.spinner(f"Đang chạy Whisper ({whisper_model}) căn nhịp phụ đề..."):
                    cues = build_cues_from_whisper(voice_wav, model_size=whisper_model, max_words=sub_words)
            elif segments:
                cues = build_cues_from_tts_segments(segments, max_words=sub_words)
            if cues:
                st.success(f"✅ Đã đồng bộ {len(cues)} nhịp phụ đề Karaoke")

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        generated_files: list[Path] = []
        anti_dup_cfg = (
            {"zoom": ad_zoom, "speed": ad_speed, "color": ad_color, "flip": ad_flip}
            if is_remix
            else {}
        )

        compositor = OverlayCompositor(
            cues=cues,
            total_duration=voice_dur,
            out_size=out_size,
            font_path=selected_font_path,
            config=overlay_cfg,
        )

        for v_idx in range(num_variants):
            out_file = USER_OUT_DIR / f"video_{timestamp}_v{v_idx + 1}.mp4"
            with st.spinner(f"🎬 Đang dựng biến thể {v_idx + 1}/{num_variants}..."):
                sources_to_close = None
                if is_remix:
                    base_track, sources_to_close = build_remix_track(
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