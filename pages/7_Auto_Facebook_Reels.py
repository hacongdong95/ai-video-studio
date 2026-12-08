import os
import tempfile
from pathlib import Path

import streamlit as st

# Ke thua toan bo import da chay on dinh tu 6_Remix_Video_AI.py
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from studio_all_in_one.admin_config import get_secret
from studio_all_in_one.bgm_helper import (
    BGM_MOOD_PRESETS,
    download_bgm_bytes,
    list_local_bgm,
    save_bgm_to_library,
    search_freesound_cc0,
)
from studio_all_in_one.mc_avatar_aio import get_voice_labels, synth_voice_mp3
from studio_all_in_one.preset_manager import (
    DEFAULT_REMIX_VALUES,
    decode_logo_bytes,
    delete_preset,
    encode_logo_bytes,
    export_preset_json,
    get_default_preset_name,
    get_preset_data,
    get_preset_history,
    get_storage_status,
    restore_preset_version,
    import_preset_json,
    list_presets,
    save_preset,
    set_default_preset_name,
)
from studio_all_in_one.video_remix_aio import (
    COLOR_PRESETS,
    RESOLUTION_PRESETS,
    REWRITE_STYLES,
    SHUFFLE_MODES,
    SUB_POS_PRESETS,
    TRANSITION_MODES,
    WM_MODES,
    extract_combined_audio_mp3,
    remix_videos_auto,
    render_style_preview_png,
    transcribe_and_rewrite_subs,
)

# Import module dang Facebook Reels
from studio_all_in_one.fb_reels_publisher import (
    _slugify_key,
    delete_fb_job,
    get_fb_credentials,
    list_fb_jobs,
    load_link_rules,
    load_post_history,
    resolve_product_link,
    save_link_rules,
    submit_fb_reels_job,
)

# Cung cap ham du phong neu preset_manager khong co ten ham tuong ung
try:
    from studio_all_in_one.preset_manager import delete_preset
except Exception:
    def delete_preset(name: str) -> None:
        pass

try:
    from studio_all_in_one.preset_manager import preset_storage_status
except Exception:
    def preset_storage_status() -> str:
        return "Local / GitHub Sync"

try:
    from core.config import AUDIO_DIR
except Exception:
    AUDIO_DIR = Path(tempfile.gettempdir()) / "ai_video_studio_audio"
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)

try:
    EDGE_VOICES
except NameError:
    EDGE_VOICES = [
        "🇻🇳 Hoài My – Nữ miền Nam (Tự nhiên)",
        "🇻🇳 Nam Minh – Nam miền Bắc (Trầm ấm)",
    ]

st.set_page_config(page_title="Auto Facebook Reels & Gắn Link", page_icon="📲", layout="wide")


try:
    from studio_all_in_one.preset_manager import DEFAULT_REMIX_PRESET
except Exception:
    try:
        from studio_all_in_one.preset_manager import DEFAULT_PRESET as DEFAULT_REMIX_PRESET
    except Exception:
        DEFAULT_REMIX_PRESET = {
            "num_segments": 4,
            "target_duration_sec": 18,
            "voice_label": "🇻🇳 Hoài My – Nữ miền Nam (Tự nhiên)",
            "speed_pct": 4,
            "pitch_hz": 0,
            "enable_tts": True,
            "bgm_volume": 0.14,
            "shuffle_mode": "Giữ nguyên thứ tự cảnh",
            "reframe_mode": "crop",
            "transition_mode": "Tự động xen kẽ",
            "color_preset": "Ngẫu nhiên tự nhiên",
            "fade_sec": 0.25,
            "use_scene_detect": True,
            "zoom_effect": True,
            "mirror_flip": False,
            "cover_old_sub": False,
            "old_y0": 72,
            "old_y1": 88,
            "hook_title": "",
            "channel_slogan": "Theo dõi Gia Đình Su Đô để có thêm nhiều deal hời",
            "out_res_label": "1080p Full HD (1080x1920)",
            "sharpen": True,
            "burn_sub": True,
            "sub_chunk": True,
            "sub_words": 5,
            "sub_pos_preset": "Dưới chuẩn TikTok",
            "sub_y_pct": 76,
            "sub_max_w": 86,
            "sub_align": "Giữa",
            "sub_font_size": 34,
            "sub_bold": True,
            "sub_upper": False,
            "sub_color": "#FFFFFF",
            "sub_stroke_w": 3,
            "sub_stroke_color": "#000000",
            "sub_shadow": True,
            "sub_bg_on": False,
            "sub_bg_color": "#000000",
            "sub_bg_op": 60,
            "sub_bg_rad": 12,
            "sub_anim": "Pop nhẹ",
            "wm_type": "Tắt",
            "wm_mode": "Góc cố định",
            "wm_text": "Gia Đình Su Đô",
            "wm_size": 24,
            "wm_color": "#FFFFFF",
            "wm_stroke": 2,
            "wm_logo_w": 18,
            "wm_op": 65,
            "wm_angle": 0,
            "wm_speed": 1.0,
            "wm_margin": 24,
            "wm_xp": 82,
            "wm_yp": 12,
        }

try:
    from studio_all_in_one.preset_manager import load_presets
except Exception:
    def load_presets() -> dict:
        return {"Mặc định TikTok chuẩn": DEFAULT_REMIX_PRESET}

try:
    from studio_all_in_one.preset_manager import save_preset
except Exception:
    def save_preset(name: str, data: dict) -> tuple[bool, str]:
        return False, "Chưa hỗ trợ lưu preset."

def _get_gemini_key() -> str:
    env_k = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_k:
        return env_k
    try:
        if "GEMINI_API_KEY" in st.secrets:
            return str(st.secrets["GEMINI_API_KEY"]).strip()
    except Exception:
        pass
    return ""


def _safe_choice(val: object, options: list[str]) -> str:
    s = str(val or "")
    return s if s in options else options[0]


def _init_fb_state() -> None:
    d = DEFAULT_REMIX_PRESET
    defaults: dict[str, object] = {
        "fb7_preset_loaded": False,
        "fb7_num_segs": 4,
        "fb7_target_dur": 18,
        "fb7_voice": EDGE_VOICES[0],
        "fb7_speed": 4,
        "fb7_pitch": 0,
        "fb7_tts": True,
        "fb7_bgm_vol": 0.14,
        "fb7_shuffle_mode": d["shuffle_mode"],
        "fb7_reframe": d["reframe_mode"],
        "fb7_transition": d["transition_mode"],
        "fb7_color_preset": d["color_preset"],
        "fb7_fade_sec": float(d["fade_sec"]),
        "fb7_use_scene_detect": bool(d["use_scene_detect"]),
        "fb7_zoom": bool(d["zoom_effect"]),
        "fb7_mirror": bool(d["mirror_flip"]),
        "fb7_cover_old_sub": bool(d["cover_old_sub"]),
        "fb7_old_y0": int(d["old_y0"]),
        "fb7_old_y1": int(d["old_y1"]),
        "fb7_hook_title": str(d["hook_title"]),
        "fb7_channel_slogan": str(d.get("channel_slogan", "Theo dõi Gia Đình Su Đô để có thêm nhiều deal hời")),
        "fb7_out_res": _safe_choice(d.get("out_res_label"), list(RESOLUTION_PRESETS.keys())),
        "fb7_sharpen": bool(d.get("sharpen", True)),
        "fb7_burn_sub": bool(d["burn_sub"]),
        "fb7_sub_chunk": bool(d["sub_chunk"]),
        "fb7_sub_words": int(d["sub_words"]),
        "fb7_sub_pos_preset": _safe_choice(d["sub_pos_preset"], list(SUB_POS_PRESETS.keys())),
        "fb7_sub_y_pct": int(d["sub_y_pct"]),
        "fb7_sub_max_w": int(d["sub_max_w"]),
        "fb7_sub_align": _safe_choice(d["sub_align"], ["Giữa", "Trái", "Phải"]),
        "fb7_sub_font_size": int(d["sub_font_size"]),
        "fb7_sub_bold": bool(d["sub_bold"]),
        "fb7_sub_upper": bool(d["sub_upper"]),
        "fb7_sub_color": str(d["sub_color"]),
        "fb7_sub_stroke_w": int(d["sub_stroke_w"]),
        "fb7_sub_stroke_color": str(d["sub_stroke_color"]),
        "fb7_sub_shadow": bool(d["sub_shadow"]),
        "fb7_sub_bg_on": bool(d["sub_bg_on"]),
        "fb7_sub_bg_color": str(d["sub_bg_color"]),
        "fb7_sub_bg_op": int(d["sub_bg_op"]),
        "fb7_sub_bg_rad": int(d["sub_bg_rad"]),
        "fb7_sub_anim": _safe_choice(d["sub_anim"], ["Tĩnh", "Fade nhẹ", "Pop nhẹ"]),
        "fb7_wm_type": _safe_choice(d["wm_type"], ["Tắt", "Chữ / Kênh", "Ảnh Logo"]),
        "fb7_wm_mode": _safe_choice(d["wm_mode"], WM_MODES),
        "fb7_wm_text": str(d["wm_text"]),
        "fb7_wm_size": int(d["wm_size"]),
        "fb7_wm_color": str(d["wm_color"]),
        "fb7_wm_stroke": int(d["wm_stroke"]),
        "fb7_wm_logo_w": int(d["wm_logo_w"]),
        "fb7_wm_op": int(d["wm_op"]),
        "fb7_wm_angle": int(d["wm_angle"]),
        "fb7_wm_speed": float(d["wm_speed"]),
        "fb7_wm_margin": int(d["wm_margin"]),
        "fb7_wm_xp": int(d["wm_xp"]),
        "fb7_wm_yp": int(d["wm_yp"]),
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _apply_preset_fb7(p: dict) -> None:
    d = {**DEFAULT_REMIX_PRESET, **(p or {})}
    st.session_state["fb7_num_segs"] = int(d["num_segments"])
    st.session_state["fb7_target_dur"] = int(d["target_duration_sec"])
    st.session_state["fb7_voice"] = _safe_choice(d["voice_label"], EDGE_VOICES)
    st.session_state["fb7_speed"] = int(d["speed_pct"])
    st.session_state["fb7_pitch"] = int(d["pitch_hz"])
    st.session_state["fb7_tts"] = bool(d["enable_tts"])
    st.session_state["fb7_bgm_vol"] = float(d["bgm_volume"])
    st.session_state["fb7_shuffle_mode"] = _safe_choice(d["shuffle_mode"], SHUFFLE_MODES)
    st.session_state["fb7_reframe"] = _safe_choice(d["reframe_mode"], ["crop", "card", "blur"])
    st.session_state["fb7_transition"] = _safe_choice(d["transition_mode"], TRANSITION_MODES)
    st.session_state["fb7_color_preset"] = _safe_choice(d["color_preset"], COLOR_PRESETS)
    st.session_state["fb7_fade_sec"] = float(d["fade_sec"])
    st.session_state["fb7_use_scene_detect"] = bool(d["use_scene_detect"])
    st.session_state["fb7_zoom"] = bool(d["zoom_effect"])
    st.session_state["fb7_mirror"] = bool(d["mirror_flip"])
    st.session_state["fb7_cover_old_sub"] = bool(d["cover_old_sub"])
    st.session_state["fb7_old_y0"] = int(d["old_y0"])
    st.session_state["fb7_old_y1"] = int(d["old_y1"])
    st.session_state["fb7_hook_title"] = str(d.get("hook_title") or "")
    st.session_state["fb7_channel_slogan"] = str(d.get("channel_slogan", "Theo dõi Gia Đình Su Đô để có thêm nhiều deal hời"))
    st.session_state["fb7_out_res"] = _safe_choice(d.get("out_res_label"), list(RESOLUTION_PRESETS.keys()))
    st.session_state["fb7_sharpen"] = bool(d.get("sharpen", True))
    st.session_state["fb7_burn_sub"] = bool(d["burn_sub"])
    st.session_state["fb7_sub_chunk"] = bool(d["sub_chunk"])
    st.session_state["fb7_sub_words"] = int(d["sub_words"])
    st.session_state["fb7_sub_pos_preset"] = _safe_choice(d["sub_pos_preset"], list(SUB_POS_PRESETS.keys()))
    st.session_state["fb7_sub_y_pct"] = int(d["sub_y_pct"])
    st.session_state["fb7_sub_max_w"] = int(d["sub_max_w"])
    st.session_state["fb7_sub_align"] = _safe_choice(d["sub_align"], ["Giữa", "Trái", "Phải"])
    st.session_state["fb7_sub_font_size"] = int(d["sub_font_size"])
    st.session_state["fb7_sub_bold"] = bool(d["sub_bold"])
    st.session_state["fb7_sub_upper"] = bool(d["sub_upper"])
    st.session_state["fb7_sub_color"] = str(d["sub_color"])
    st.session_state["fb7_sub_stroke_w"] = int(d["sub_stroke_w"])
    st.session_state["fb7_sub_stroke_color"] = str(d["sub_stroke_color"])
    st.session_state["fb7_sub_shadow"] = bool(d["sub_shadow"])
    st.session_state["fb7_sub_bg_on"] = bool(d["sub_bg_on"])
    st.session_state["fb7_sub_bg_color"] = str(d["sub_bg_color"])
    st.session_state["fb7_sub_bg_op"] = int(d["sub_bg_op"])
    st.session_state["fb7_sub_bg_rad"] = int(d["sub_bg_rad"])
    st.session_state["fb7_sub_anim"] = _safe_choice(d["sub_anim"], ["Tĩnh", "Fade nhẹ", "Pop nhẹ"])
    st.session_state["fb7_wm_type"] = _safe_choice(d["wm_type"], ["Tắt", "Chữ / Kênh", "Ảnh Logo"])
    st.session_state["fb7_wm_mode"] = _safe_choice(d["wm_mode"], WM_MODES)
    st.session_state["fb7_wm_text"] = str(d["wm_text"])
    st.session_state["fb7_wm_size"] = int(d["wm_size"])
    st.session_state["fb7_wm_color"] = str(d["wm_color"])
    st.session_state["fb7_wm_stroke"] = int(d["wm_stroke"])
    st.session_state["fb7_wm_logo_w"] = int(d["wm_logo_w"])
    st.session_state["fb7_wm_op"] = int(d["wm_op"])
    st.session_state["fb7_wm_angle"] = int(d["wm_angle"])
    st.session_state["fb7_wm_speed"] = float(d["wm_speed"])
    st.session_state["fb7_wm_margin"] = int(d["wm_margin"])
    st.session_state["fb7_wm_xp"] = int(d["wm_xp"])
    st.session_state["fb7_wm_yp"] = int(d["wm_yp"])


_init_fb_state()
if not st.session_state["fb7_preset_loaded"]:
    _all_p = load_presets()
    if "Mặc định TikTok chuẩn" in _all_p:
        _apply_preset_fb7(_all_p["Mặc định TikTok chuẩn"])
    st.session_state["fb7_preset_loaded"] = True

st.title("📲 Auto Remix & Đăng Facebook Reels + Gắn Link")
st.caption(
    "Tab chuyên biệt cho quy trình khép kín: Remix video chuẩn Reels → AI viết sub độc quyền & slogan kênh → "
    "Tự khớp link theo tên thư mục/tên file → Chạy ngầm đăng thẳng lên Fanpage Facebook Reels & bình luận gắn link."
)

# --- TRANG THAI KET NOI FACEBOOK GRAPH API ---
fb_page_id_cfg, fb_token_cfg = get_fb_credentials()
if fb_page_id_cfg and fb_token_cfg:
    st.success(f"✅ Đã kết nối Fanpage Facebook ID: `{fb_page_id_cfg}` (Sẵn sàng tự động đăng Reels & gắn link)")
else:
    st.warning(
        "⚠️ Chưa cấu hình `FB_PAGE_ID` và `FB_PAGE_ACCESS_TOKEN` trong Streamlit Secrets. "
        "Bạn vẫn có thể dựng video chạy ngầm & tải về, hoặc dán tạm thông tin Fanpage ở khung bên dưới để đăng ngay."
    )

# --- BANG HANG DOI CHAY NGAM TREN SERVER ---
_fb_jobs = list_fb_jobs()
if _fb_jobs:
    with st.container(border=True):
        jh1, jh2 = st.columns([3.0, 1.0])
        jh1.markdown("**📡 Hàng đợi dựng & đăng Facebook Reels chạy ngầm (thoát tab điện thoại quay lại vẫn nhận kết quả)**")
        if jh2.button("🔄 Cập nhật tiến độ", key="fb7_refresh_jobs", use_container_width=True):
            st.rerun()

        for jb in _fb_jobs[:8]:
            c1, c2, c3 = st.columns([2.5, 1.2, 0.8])
            ic = {"queued": "⏳", "running": "⚙️", "done": "✅", "error": "❌"}.get(jb.status, "•")
            c1.markdown(f"{ic} **{jb.title}** (`{jb.created_at}`) | Link: `{jb.matched_rule}` — {jb.stage}")
            if jb.status in ("queued", "running"):
                c1.progress(max(5, min(99, int(jb.progress_pct))))
            elif jb.status == "error" and jb.error:
                c1.error(jb.error[:220])
            elif jb.status == "done":
                if jb.reel_url:
                    c1.markdown(f"🔗 **Link Reels đã đăng:** {jb.reel_url} ({jb.comment_note})")
                if jb.product_url:
                    c1.caption(f"🛒 Link sản phẩm gắn kèm: {jb.product_url}")

            if jb.status == "done" and jb.out_mp4 and Path(jb.out_mp4).exists():
                c2.download_button(
                    "⬇️ Tải MP4",
                    data=Path(jb.out_mp4).read_bytes(),
                    file_name=f"fbreel_{jb.job_id}.mp4",
                    mime="video/mp4",
                    key=f"fb7_dl_{jb.job_id}",
                    use_container_width=True,
                )
            if jb.status in ("done", "error"):
                if c3.button("🗑️ Xóa", key=f"fb7_del_{jb.job_id}", use_container_width=True):
                    delete_fb_job(jb.job_id)
                    st.rerun()

# --- KHO LINK THEO TEN THU MUC / TU KHOA ---
rules_data = load_link_rules()
with st.expander("🗂️ Kho Link sản phẩm theo Tên Thư Mục / Tên File (Lưu vĩnh viễn trên GitHub)", expanded=False):
    st.caption(
        "Đặt mã thư mục / từ khóa (VD: `noi_chien`, `sua_rua_mat`, `ao_chong_nang`). "
        "Khi bạn nhập tên thư mục hoặc tải file video có tên chứa từ khóa đó, hệ thống tự lấy đúng link tương ứng."
    )
    rk1, rk2, rk3, rk4 = st.columns([1.0, 1.2, 1.8, 1.6])
    new_rule_key = rk1.text_input("Mã thư mục / từ khóa", placeholder="VD: noi_chien", key="fb7_rk_key")
    new_rule_lbl = rk2.text_input("Tên gợi nhớ sản phẩm", placeholder="VD: Nồi chiên không dầu 6L", key="fb7_rk_lbl")
    new_rule_url = rk3.text_input("Link Affiliate / Sản phẩm", placeholder="https://s.shopee.vn/...", key="fb7_rk_url")
    new_rule_pref = rk4.text_input(
        "Câu dẫn bình luận gắn link",
        value="🛒 Săn deal chính hãng giá mềm ở đây nha cả nhà:",
        key="fb7_rk_pref",
    )
    rb_save, rb_del = st.columns([1.2, 1.0])
    if rb_save.button("💾 Lưu / Cập nhật quy tắc link", use_container_width=True):
        slug = _slugify_key(new_rule_key)
        if not slug or not new_rule_url.strip():
            st.warning("Vui lòng nhập cả Mã thư mục/từ khóa và Link sản phẩm.")
        else:
            rules_data[slug] = {
                "label": new_rule_lbl.strip() or slug,
                "url": new_rule_url.strip(),
                "comment_prefix": new_rule_pref.strip() or "🛒 Link săn deal chính hãng:",
            }
            ok, msg = save_link_rules(rules_data)
            (st.success if ok else st.warning)(msg)
            st.rerun()

    existing_keys = [k for k in rules_data.keys() if k != "default"]
    if existing_keys:
        del_pick = rb_del.selectbox("Chọn mã để xóa", ["(Chọn mã)"] + existing_keys, key="fb7_rk_del_pick")
        if del_pick != "(Chọn mã)" and st.button("🗑️ Xóa mã đã chọn", key="fb7_rk_del_btn"):
            rules_data.pop(del_pick, None)
            save_link_rules(rules_data)
            st.rerun()

    st.markdown("**Danh sách quy tắc link hiện có:**")
    for k, info in rules_data.items():
        st.markdown(f"- `{k}` (**{info.get('label', k)}**): `{info.get('url') or '(chưa đặt link)'}` — _{info.get('comment_prefix', '')}_")

# --- THANH QUAN LY PRESET ---
with st.container(border=True):
    st.caption(f"☁️ Kho lưu Preset: **{preset_storage_status()}**")
    presets = load_presets()
    p_names = list(presets.keys())
    pc1, pc2, pc3 = st.columns([1.8, 1.0, 1.0])
    picked_preset = pc1.selectbox("Bộ cấu hình hiển thị (Preset)", p_names, key="fb7_preset_pick")
    if pc2.button("📥 Nạp cấu hình", use_container_width=True, key="fb7_load_preset"):
        _apply_preset_fb7(presets.get(picked_preset, {}))
        st.rerun()
    if pc3.button("🗑️ Xóa mẫu", use_container_width=True, key="fb7_del_preset"):
        if picked_preset != "Mặc định TikTok chuẩn":
            delete_preset(picked_preset)
            st.rerun()

# --- BUOC 1: TAI VIDEO & CHON THU MUC LINK ---
st.markdown("### 1️⃣ Tải video nguồn & Khớp link sản phẩm")
up1, up2 = st.columns([1.6, 1.2])
uploaded = up1.file_uploader(
    "Tải lên 1 hoặc nhiều video gốc (MP4 / MOV / MKV)",
    type=["mp4", "mov", "mkv", "avi", "webm"],
    accept_multiple_files=True,
    key="fb7_uploader",
)

folder_options = ["(Tự dò theo tên file video)"] + [k for k in rules_data.keys() if k != "default"]
picked_folder_rule = up2.selectbox(
    "Chọn Thư mục / Mã sản phẩm để gắn link",
    folder_options,
    key="fb7_folder_pick",
)
manual_link_url = up2.text_input(
    "Hoặc dán trực tiếp Link sản phẩm cho video này (ưu tiên cao nhất)",
    placeholder="https://s.shopee.vn/...",
    key="fb7_manual_url",
)

up_names = [f.name for f in uploaded] if uploaded else []
folder_tag_val = "" if picked_folder_rule == "(Tự dò theo tên file video)" else picked_folder_rule
matched_rule_lbl, resolved_url, resolved_comment = resolve_product_link(
    rules=rules_data,
    folder_or_key=folder_tag_val,
    filenames=up_names,
    manual_url=manual_link_url,
)
if resolved_url:
    st.info(f"🔗 **Link sẽ tự động bình luận dưới Reels:** `{resolved_comment}` *(Khớp theo: {matched_rule_lbl})*")
else:
    st.caption("ℹ️ Chưa khớp link sản phẩm nào — video vẫn sẽ được đăng lên Reels nếu bật đăng tự động (không kèm bình luận link).")

# --- CAU HINH AI VIET SUB & CAPTION ---
gem_key = _get_gemini_key()
c_ai1, c_ai2, c_ai3 = st.columns([1.4, 0.8, 0.9])
style_pick = c_ai1.selectbox("Phong cách viết lại sub & caption", REWRITE_STYLES, key="fb7_style")
num_segs = int(c_ai2.slider("Số phân đoạn cảnh", 2, 8, step=1, key="fb7_num_segs"))
similarity_pct = int(c_ai3.slider("Mức bám ý gốc (%)", 35, 85, value=60, step=5, key="fb7_sim_pct"))

en1, en2 = st.columns([1.2, 1.3])
extra_note = en1.text_input(
    "Ghi chú thêm cho AI (tuỳ chọn)",
    placeholder="VD: Nhấn mạnh freeship, chất liệu dày dặn...",
    key="fb7_extra_note",
)
channel_slogan = en2.text_input(
    "Câu Slogan / CTA kênh chốt cuối video (AI tự biến tấu mỗi video)",
    key="fb7_channel_slogan",
)

if "fb7_subs" not in st.session_state:
    st.session_state["fb7_subs"] = [""] * num_segs
if "fb7_caption" not in st.session_state:
    st.session_state["fb7_caption"] = ""

if st.button("✨ Tạo trước Sub & Caption bằng AI (Hoặc bỏ qua để chạy ngầm tự động)", disabled=not uploaded, key="fb7_gen_ai"):
    if not gem_key:
        st.error("Chưa cấu hình GEMINI_API_KEY trong Secrets.")
    else:
        with st.spinner("Đang nghe âm thanh gốc & viết kịch bản mới..."):
            with tempfile.TemporaryDirectory(prefix="fb7_pre_") as td:
                tmp = Path(td)
                paths = []
                for idx, uf in enumerate(uploaded):
                    p = tmp / f"in_{idx}{Path(uf.name).suffix or '.mp4'}"
                    p.write_bytes(uf.getvalue())
                    paths.append(p)
                aud = extract_combined_audio_mp3(paths, tmp / "aud.mp3", max_sec=90)
                res = transcribe_and_rewrite_subs(
                    audio_mp3=aud,
                    gemini_api_key=gem_key,
                    rewrite_style=style_pick,
                    num_segments=num_segs,
                    extra_note=extra_note,
                    similarity_pct=similarity_pct,
                    channel_slogan=channel_slogan,
                )
                st.session_state["fb7_subs"] = res["subs"]
                st.session_state["fb7_caption"] = res["caption"]
                for i, s_txt in enumerate(res["subs"]):
                    st.session_state[f"fb7_sub_box_{i}"] = s_txt
                st.success(f"Đã tạo kịch bản ({res['source']})")

caption_edit = st.text_area(
    "Caption đăng Facebook Reels (để trống nếu muốn luồng chạy ngầm tự tạo)",
    value=st.session_state.get("fb7_caption", ""),
    height=75,
    key="fb7_caption_box",
)
st.session_state["fb7_caption"] = caption_edit

edited_subs: list[str] = []
for i in range(num_segs):
    k_box = f"fb7_sub_box_{i}"
    if k_box not in st.session_state:
        cur_list = st.session_state.get("fb7_subs", [])
        st.session_state[k_box] = cur_list[i] if i < len(cur_list) else ""
    edited_subs.append(st.text_input(f"Sub phân đoạn {i + 1}", key=k_box))

# --- BUOC 2: TUY BIEN HINH ANH, SUB, GIONG DOC & WATERMARK ---
st.markdown("### 2️⃣ Cấu hình hiển thị, độ nét & giọng đọc")
t_vid, t_sub, t_aud, t_wm = st.tabs(["🎞️ Hình ảnh & 1080p", "💬 Phụ đề (Tối đa 2 dòng)", "🎙️ Giọng đọc & Nhạc nền", "🛡️ Watermark kênh"])

with t_vid:
    v1, v2, v3 = st.columns(3)
    out_res_label = v1.selectbox("Chất lượng xuất video", list(RESOLUTION_PRESETS.keys()), key="fb7_out_res")
    shuffle_mode = v2.selectbox("Xáo trộn phân cảnh", SHUFFLE_MODES, key="fb7_shuffle_mode")
    reframe_mode = v3.selectbox(
        "Bố cục khung 9:16",
        ["crop", "card", "blur"],
        format_func=lambda x: {"crop": "Full 9:16 (Tràn viền)", "card": "Thẻ nổi bo góc", "blur": "Viền mờ nền"}[x],
        key="fb7_reframe",
    )
    v4, v5, v6 = st.columns(3)
    color_preset = v4.selectbox("Tông màu", COLOR_PRESETS, key="fb7_color_preset")
    transition_mode = v5.selectbox("Hiệu ứng chuyển cảnh", TRANSITION_MODES, key="fb7_transition")
    fade_sec = float(v6.slider("Độ dài Crossfade", 0.0, 0.5, step=0.05, key="fb7_fade_sec"))

    b1, b2, b3, b4, b5 = st.columns(5)
    sharpen_chk = b1.checkbox("Tăng nét (Sharpen HD)", key="fb7_sharpen")
    scene_detect_chk = b2.checkbox("Cắt cảnh thật (FFmpeg)", key="fb7_use_scene_detect")
    zoom_chk = b3.checkbox("Camera Motion", key="fb7_zoom")
    mirror_chk = b4.checkbox("Lật gương", key="fb7_mirror")
    cover_old_sub_chk = b5.checkbox("Che sub cứng cũ", key="fb7_cover_old_sub")

    old_y0, old_y1 = int(st.session_state["fb7_old_y0"]), int(st.session_state["fb7_old_y1"])
    if cover_old_sub_chk:
        oy1, oy2 = st.columns(2)
        old_y0 = int(oy1.slider("Vùng che từ (%)", 50, 92, key="fb7_old_y0"))
        old_y1 = int(oy2.slider("Vùng che đến (%)", 55, 98, key="fb7_old_y1"))
    hook_title = st.text_input("Banner tiêu đề Hook trên cùng (tùy chọn)", key="fb7_hook_title")

with t_sub:
    sc1, sc2, sc3 = st.columns(3)
    burn_sub_chk = sc1.checkbox("Chèn sub lên video", key="fb7_burn_sub")
    sub_chunk_chk = sc2.checkbox("Ngắt nhịp sub ngắn (Tối đa 2 dòng)", key="fb7_sub_chunk")
    sub_words = int(sc3.slider("Số từ gợi ý mỗi dòng", 3, 8, key="fb7_sub_words"))

    sc4, sc5, sc6 = st.columns(3)
    sub_font_size = int(sc4.slider("Cỡ chữ", 24, 54, key="fb7_sub_font_size"))
    sub_y_pct = int(sc5.slider("Vị trí dọc Y (%)", 10, 90, key="fb7_sub_y_pct"))
    sub_max_w = int(sc6.slider("Độ rộng khung (%)", 55, 95, key="fb7_sub_max_w"))

    sc7, sc8, sc9, sc10 = st.columns(4)
    sub_color = sc7.color_picker("Màu chữ", key="fb7_sub_color")
    sub_stroke_color = sc8.color_picker("Màu viền", key="fb7_sub_stroke_color")
    sub_stroke_w = int(sc9.slider("Độ dày viền", 0, 5, key="fb7_sub_stroke_w"))
    sub_bg_on = sc10.checkbox("Hộp nền chữ", key="fb7_sub_bg_on")
    sub_bg_color = st.session_state["fb7_sub_bg_color"]
    sub_bg_op = int(st.session_state["fb7_sub_bg_op"])
    sub_bg_rad = int(st.session_state["fb7_sub_bg_rad"])
    if sub_bg_on:
        bg1, bg2, bg3 = st.columns(3)
        sub_bg_color = bg1.color_picker("Màu nền hộp", key="fb7_sub_bg_color")
        sub_bg_op = int(bg2.slider("Độ đậm nền (%)", 10, 100, key="fb7_sub_bg_op"))
        sub_bg_rad = int(bg3.slider("Bo góc (px)", 0, 32, key="fb7_sub_bg_rad"))

with t_aud:
    a1, a2, a3 = st.columns([1.5, 0.8, 0.8])
    voice_pick = a1.selectbox("Giọng đọc AI (Edge-TTS)", EDGE_VOICES, key="fb7_voice")
    speed_pct = int(a2.slider("Tốc độ (%)", -20, 35, key="fb7_speed"))
    pitch_hz = int(a3.slider("Cao độ (Hz)", -15, 15, key="fb7_pitch"))
    a4, a5 = st.columns(2)
    tts_chk = a4.checkbox("Bật lồng tiếng AI", key="fb7_tts")
    target_dur = int(a5.slider("Thời lượng dự kiến nếu tắt TTS (giây)", 8, 60, key="fb7_target_dur"))

    bgm_files = sorted(AUDIO_DIR.glob("*.mp3")) + sorted(AUDIO_DIR.glob("*.wav")) if AUDIO_DIR.exists() else []
    bgm_source = st.radio(
        "Nhạc nền",
        ["Không dùng nhạc nền", "Thư viện nhạc có sẵn", "Tải file nhạc từ máy"],
        horizontal=True,
        key="fb7_bgm_src",
    )
    picked_bgm_path = None
    bgm_up = None
    if bgm_source == "Thư viện nhạc có sẵn" and bgm_files:
        picked_bgm_path = st.selectbox("Chọn bản nhạc", bgm_files, format_func=lambda p: p.name, key="fb7_bgm_lib")
    elif bgm_source == "Tải file nhạc từ máy":
        bgm_up = st.file_uploader("Tải nhạc nền (MP3/WAV)", type=["mp3", "wav"], key="fb7_bgm_up")
    bgm_vol = float(st.slider("Âm lượng nhạc nền", 0.0, 0.5, step=0.02, key="fb7_bgm_vol"))

with t_wm:
    w1, w2, w3 = st.columns(3)
    wm_type = w1.selectbox("Loại Watermark", ["Tắt", "Chữ / Kênh", "Ảnh Logo"], key="fb7_wm_type")
    wm_mode = w2.selectbox("Hiệu ứng chạy", WM_MODES, key="fb7_wm_mode")
    wm_op = int(w3.slider("Độ rõ (%)", 10, 100, key="fb7_wm_op"))
    wm_logo_bytes = None
    if wm_type == "Chữ / Kênh":
        wc1, wc2, wc3 = st.columns(3)
        wm_text = wc1.text_input("Nội dung Watermark", key="fb7_wm_text")
        wm_size = int(wc2.slider("Cỡ chữ WM", 16, 56, key="fb7_wm_size"))
        wm_color = wc3.color_picker("Màu chữ WM", key="fb7_wm_color")
    elif wm_type == "Ảnh Logo":
        logo_up = st.file_uploader("Tải logo PNG", type=["png", "jpg", "jpeg", "webp"], key="fb7_wm_logo")
        if logo_up:
            wm_logo_bytes = logo_up.getvalue()

# --- BUOC 3: CHAY NGAM & TU DONG DANG FACEBOOK REELS ---
st.markdown("### 3️⃣ Chạy ngầm & Tự động đăng Facebook Reels")
with st.container(border=True):
    fb1, fb2, fb3 = st.columns([1.0, 1.2, 1.3])
    auto_pub_chk = fb1.checkbox("Tự động đăng lên Facebook Reels sau khi dựng xong", value=True, key="fb7_auto_pub")
    page_id_input = fb2.text_input("FB Page ID", value=fb_page_id_cfg, key="fb7_page_id")
    token_input = fb3.text_input("FB Page Access Token", value=fb_token_cfg, type="password", key="fb7_page_token")

if st.button("🚀 Bắt đầu Dựng Video & Tự Động Đăng Facebook Reels (Chạy ngầm)", type="primary", use_container_width=True, key="fb7_submit_btn"):
    if not uploaded:
        st.error("Vui lòng tải lên ít nhất 1 video gốc ở bước 1️⃣.")
    elif auto_pub_chk and (not page_id_input.strip() or not token_input.strip()):
        st.error("Bạn đang bật tự động đăng Facebook Reels nhưng thiếu FB Page ID hoặc Page Access Token.")
    else:
        cur_subs_clean = [s.strip() for s in edited_subs]
        need_ai = not any(cur_subs_clean)
        if need_ai and not gem_key:
            st.error("Chưa có sub và chưa cấu hình GEMINI_API_KEY.")
        else:
            sub_cfg = {
                "chunk_sub": bool(sub_chunk_chk),
                "words_per_chunk": int(sub_words),
                "y_pct": int(sub_y_pct),
                "max_width_pct": int(sub_max_w),
                "align": st.session_state["fb7_sub_align"],
                "font_size": int(sub_font_size),
                "bold": bool(st.session_state["fb7_sub_bold"]),
                "uppercase": bool(st.session_state["fb7_sub_upper"]),
                "text_color": sub_color,
                "stroke_width": int(sub_stroke_w),
                "stroke_color": sub_stroke_color,
                "shadow": bool(st.session_state["fb7_sub_shadow"]),
                "bg_enabled": bool(sub_bg_on),
                "bg_color": sub_bg_color,
                "bg_opacity": int(sub_bg_op),
                "bg_radius": int(sub_bg_rad),
                "animation": st.session_state["fb7_sub_anim"],
            }
            wm_cfg = {
                "type": wm_type,
                "mode": wm_mode,
                "text": st.session_state["fb7_wm_text"],
                "font_size": int(st.session_state["fb7_wm_size"]),
                "color": st.session_state["fb7_wm_color"],
                "stroke_width": int(st.session_state["fb7_wm_stroke"]),
                "logo_bytes": wm_logo_bytes,
                "logo_width_pct": int(st.session_state["fb7_wm_logo_w"]),
                "opacity": int(wm_op),
                "angle": int(st.session_state["fb7_wm_angle"]),
                "speed": float(st.session_state["fb7_wm_speed"]),
                "margin": int(st.session_state["fb7_wm_margin"]),
                "x_pct": int(st.session_state["fb7_wm_xp"]),
                "y_pct": int(st.session_state["fb7_wm_yp"]),
            }
            up_payload = [(f.name, f.getvalue()) for f in uploaded]
            bgm_payload = (bgm_up.name, bgm_up.getvalue()) if (bgm_source == "Tải file nhạc từ máy" and bgm_up is not None) else None
            ex_bgm = str(picked_bgm_path) if (bgm_source == "Thư viện nhạc có sẵn" and picked_bgm_path is not None) else ""

            jb = submit_fb_reels_job(
                uploaded_files=up_payload,
                bgm_file=bgm_payload,
                title=uploaded[0].name,
                folder_tag=folder_tag_val or (Path(uploaded[0].name).stem),
                matched_rule=matched_rule_lbl,
                product_url=resolved_url,
                params={
                    "auto_ai_rewrite": need_ai,
                    "gemini_api_key": gem_key,
                    "rewrite_style": style_pick,
                    "num_segments": int(num_segs),
                    "extra_note": extra_note,
                    "similarity_pct": int(similarity_pct),
                    "channel_slogan": channel_slogan,
                    "new_subs": cur_subs_clean,
                    "custom_caption": caption_edit.strip(),
                    "target_duration_sec": float(target_dur),
                    "shuffle_mode": shuffle_mode,
                    "use_scene_detect": bool(scene_detect_chk),
                    "mirror_flip": bool(mirror_chk),
                    "color_preset": color_preset,
                    "zoom_effect": bool(zoom_chk),
                    "reframe_mode": reframe_mode,
                    "transition_mode": transition_mode,
                    "fade_sec": float(fade_sec),
                    "cover_old_sub": bool(cover_old_sub_chk),
                    "old_sub_band": (int(old_y0), int(old_y1)),
                    "hook_title": hook_title,
                    "burn_sub": bool(burn_sub_chk),
                    "enable_tts": bool(tts_chk),
                    "voice_label": voice_pick,
                    "speed_pct": int(speed_pct),
                    "pitch_hz": int(pitch_hz),
                    "sub_cfg": sub_cfg,
                    "wm_cfg": wm_cfg,
                    "existing_bgm_path": ex_bgm,
                    "bgm_volume": float(bgm_vol),
                    "out_size": RESOLUTION_PRESETS.get(out_res_label, (720, 1280)),
                    "sharpen": bool(sharpen_chk),
                    "auto_publish_fb": bool(auto_pub_chk),
                    "fb_page_id": page_id_input.strip(),
                    "fb_access_token": token_input.strip(),
                    "comment_with_link": resolved_comment,
                },
            )
            st.toast(f"Đã đưa '{jb.title}' vào hàng đợi chạy ngầm & đăng Facebook Reels!", icon="📲")
            st.rerun()

# --- NHAT KY CAC BAI REELS DA DANG ---
hist = load_post_history()
if hist:
    with st.expander("📜 Nhật ký Facebook Reels đã đăng tự động", expanded=False):
        for item in hist[:15]:
            st.markdown(
                f"- `{item.get('time')}` | **{item.get('title')}** (`{item.get('folder_tag')}`) "
                f"→ [Xem Reels]({item.get('reel_url')}) | Link gắn: `{item.get('product_url') or 'Không'}` ({item.get('comment_note', '')})"
            )