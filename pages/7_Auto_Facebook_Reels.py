
def _get_smooth_1pct_progress(job_id: str, real_pct: int, is_done: bool, is_error: bool) -> int:
    import time
    if is_done or is_error:
        return 100
    state_key = f"_smooth_pct_state_{job_id}"
    now = time.time()
    st_obj = st.session_state.get(state_key)
    target = max(1, min(99, int(real_pct or 1)))
    if not st_obj:
        st.session_state[state_key] = {"pct": target, "last_ts": now}
        return target
    cur = int(st_obj["pct"])
    # Tang tung 1% mot moi 0.35s de duoi kip real_pct hoac nhich dan trong luc cho render/upload
    if cur < target:
        step = max(1, int((now - st_obj["last_ts"]) / 0.15))
        cur = min(target, cur + step)
        st_obj["last_ts"] = now
    elif cur < 98 and (now - st_obj["last_ts"]) >= 0.8:
        cur += 1
        st_obj["last_ts"] = now
    st_obj["pct"] = cur
    return cur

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
import studio_all_in_one.fb_reels_publisher as _fb_pub

_slugify_key = _fb_pub._slugify_key
delete_fb_job = _fb_pub.delete_fb_job
get_fb_credentials = _fb_pub.get_fb_credentials
list_fb_jobs = _fb_pub.list_fb_jobs
load_link_rules = _fb_pub.load_link_rules
load_post_history = _fb_pub.load_post_history
resolve_product_link = _fb_pub.resolve_product_link
save_link_rules = _fb_pub.save_link_rules
submit_fb_reels_job = _fb_pub.submit_fb_reels_job

upload_rule_image_to_github = getattr(_fb_pub, "upload_rule_image_to_github", lambda *a, **kw: (False, "Chưa hỗ trợ upload ảnh"))
load_pages_vault = getattr(_fb_pub, "load_pages_vault", lambda: {})
add_protected_page = getattr(_fb_pub, "add_protected_page", lambda *a, **kw: (False, "Chưa hỗ trợ thêm Fanpage"))
verify_and_get_page = getattr(_fb_pub, "verify_and_get_page", lambda *a, **kw: (False, "Không tìm thấy trang", "", ""))
remove_protected_page = getattr(_fb_pub, "remove_protected_page", lambda *a, **kw: (False, "Chưa hỗ trợ xóa"))
load_pending_draft_comments = getattr(_fb_pub, "load_pending_draft_comments", lambda: {})
check_and_flush_published_drafts = getattr(_fb_pub, "check_and_flush_published_drafts", lambda *a, **kw: [])
ensure_draft_watcher_running = getattr(_fb_pub, "ensure_draft_watcher_running", lambda: None)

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


def _collect_ui_script_and_caption() -> tuple[str, str]:
    s_candidates = [
        st.session_state.get("fb7_voice_script"),
        st.session_state.get("fb7_script"),
        st.session_state.get("voice_script"),
        st.session_state.get("script_text"),
        st.session_state.get("fb_voice_script"),
    ]
    for k, v in st.session_state.items():
        if isinstance(v, str) and v.strip() and ("script" in k.lower() or "thoai" in k.lower()) and "caption" not in k.lower():
            s_candidates.append(v)
    found_s = next((str(x).strip() for x in s_candidates if x and str(x).strip()), "")

    c_candidates = [
        st.session_state.get("fb7_caption"),
        st.session_state.get("caption_text"),
        st.session_state.get("fb_caption"),
    ]
    for k, v in st.session_state.items():
        if isinstance(v, str) and v.strip() and "caption" in k.lower():
            c_candidates.append(v)
    found_c = next((str(x).strip() for x in c_candidates if x and str(x).strip()), "")
    return found_s, found_c


def _jb_get(jb, *keys, default=""):
    for k in keys:
        val = jb.get(k) if isinstance(jb, dict) else getattr(jb, k, None)
        if val not in (None, ""):
            return val
    return default


def _job_pct(jb) -> int:
    if isinstance(jb, dict):
        return int(jb.get("progress_pct", jb.get("progress", 0)) or 0)
    return int(getattr(jb, "progress_pct", getattr(jb, "progress", 0)) or 0)


def _init_fb_state() -> None:
    st.session_state.setdefault("fb7_voice_script", "")
    st.session_state.setdefault("fb7_caption", "")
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
ensure_draft_watcher_running()
_auto_flushed_logs = check_and_flush_published_drafts()
for _lg in _auto_flushed_logs:
    st.toast(_lg, icon="💬")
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
    st.success("🔒 Đã kết nối Fanpage Facebook bảo mật qua Server (Sẵn sàng tự động đăng Reels & gắn link)")
else:
    st.warning("⚠️ Server chưa cấu hình khóa kết nối Fanpage trong Streamlit Secrets. Hiện chỉ chạy chế độ dựng & tải video.")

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
            ic = {"queued": "⏳", "running": "⚙️", "done": "✅", "error": "❌"}.get(_jb_get(jb, 'status', default='running'), "•")
            c1.markdown(f"{ic} **{_jb_get(jb, 'title', default='Reels Video')}** (`{jb.created_at}`) | Link: `{_jb_get(jb, 'matched_rule', 'matched_rule_label', 'rule_name', default='Tự động')}` — {jb.stage}")
            if _jb_get(jb, 'status', default='running') in ("queued", "running"):
                c1.progress(max(5, min(99, int(jb.progress_pct))))
            elif _jb_get(jb, 'status', default='running') == "error" and _jb_get(jb, 'error', 'error_msg', default=''):
                c1.error(_jb_get(jb, 'error', 'error_msg', default='')[:220])
            elif _jb_get(jb, 'status', default='running') == "done":
                if jb.reel_url:
                    c1.markdown(f"🔗 **Link Reels đã đăng:** {jb.reel_url} ({jb.comment_note})")
                if jb.product_url:
                    c1.caption(f"🛒 Link sản phẩm gắn kèm: {jb.product_url}")

            if _jb_get(jb, 'status', default='running') == "done" and jb.out_mp4 and Path(jb.out_mp4).exists():
                c2.download_button(
                    "⬇️ Tải MP4",
                    data=Path(jb.out_mp4).read_bytes(),
                    file_name=f"fbreel_{_jb_get(jb, 'job_id', 'id', default='')}.mp4",
                    mime="video/mp4",
                    key=f"fb7_dl_{_jb_get(jb, 'job_id', 'id', default='')}",
                    use_container_width=True,
                )
            if _jb_get(jb, 'status', default='running') in ("done", "error"):
                if c3.button("🗑️ Xóa", key=f"fb7_del_{_jb_get(jb, 'job_id', 'id', default='')}", use_container_width=True):
                    delete_fb_job(_jb_get(jb, 'job_id', 'id', default=''))
                    st.rerun()

# --- KHO LINK THEO TEN THU MUC / TU KHOA ---
rules_data = load_link_rules()
with st.expander("🗂️ Kho Link sản phẩm theo Tên Thư Mục / Tên File (Lưu vĩnh viễn trên GitHub)", expanded=False):
    st.caption(
        "Đặt mã thư mục / từ khóa (VD: `noi_chien`, `sua_rua_mat`, `ao_chong_nang`). "
        "Khi bạn nhập tên thư mục hoặc tải file video có tên chứa từ khóa đó, hệ thống tự lấy đúng link tương ứng."
    )
    rk1, rk2, rk3, rk4 = st.columns([1.0, 1.2, 1.6, 1.5])
    new_rule_key = rk1.text_input("Mã thư mục / từ khóa", placeholder="VD: noi_chien", key="fb7_rk_key")
    new_rule_lbl = rk2.text_input("Tên gợi nhớ sản phẩm", placeholder="VD: Nồi chiên không dầu 6L", key="fb7_rk_lbl")
    new_rule_url = rk3.text_input("Link Affiliate / Sản phẩm", placeholder="https://s.shopee.vn/...", key="fb7_rk_url")
    new_rule_pref = rk4.text_input(
        "Câu dẫn bình luận gắn link",
        value="(Tự động random câu dẫn mỗi bài)",
        key="fb7_rk_pref",
    )
    new_rule_img = st.file_uploader(
        "🖼️ Ảnh sản phẩm đính kèm bình luận (lưu cố định theo mã thư mục này)",
        type=["jpg", "jpeg", "png", "webp"],
        key="fb7_rk_img",
    )
    rb_save, rb_del = st.columns([1.2, 1.0])
    if rb_save.button("💾 Lưu / Cập nhật quy tắc link & ảnh", use_container_width=True):
        slug = _slugify_key(new_rule_key)
        if not slug or (not new_rule_url.strip() and new_rule_img is None):
            st.warning("Vui lòng nhập Mã thư mục/từ khóa và Link sản phẩm (hoặc ảnh đính kèm).")
        else:
            old_img_ref = str((rules_data.get(slug) or {}).get("image_ref") or "")
            img_ref_saved = old_img_ref
            if new_rule_img is not None:
                ok_img, res_img = upload_rule_image_to_github(slug, new_rule_img.name, new_rule_img.getvalue())
                if ok_img:
                    img_ref_saved = res_img
                else:
                    st.warning(f"Chưa lưu được ảnh lên GitHub: {res_img}")
            rules_data[slug] = {
                "label": new_rule_lbl.strip() or slug,
                "url": new_rule_url.strip(),
                "comment_prefix": new_rule_pref.strip() or "(Tự động random câu dẫn mỗi bài)",
                "image_ref": img_ref_saved,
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
        st.markdown(f"- `{k}` (**{info.get('label', k)}**): `{info.get('url') or '(chưa đặt link)'}` | Ảnh: `{'✅ Có ảnh' if info.get('image_ref') else 'Không'}` — _{info.get('comment_prefix', '')}_")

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
manual_cmt_img = up2.file_uploader(
    "🖼️ Ảnh đính kèm bình luận (tùy chọn — ghi đè ảnh mặc định của thư mục)",
    type=["jpg", "jpeg", "png", "webp"],
    key="fb7_manual_cmt_img",
)

up_names = [f.name for f in uploaded] if uploaded else []
folder_tag_val = "" if picked_folder_rule == "(Tự dò theo tên file video)" else picked_folder_rule
matched_rule_lbl, resolved_url, resolved_comment, resolved_img_ref = resolve_product_link(
    rules=rules_data,
    folder_or_key=folder_tag_val,
    filenames=up_names,
    manual_url=manual_link_url,
)
has_any_cmt_img = bool(manual_cmt_img is not None or resolved_img_ref)
if resolved_url or has_any_cmt_img:
    img_badge = " + 🖼️ Đính kèm ảnh sản phẩm" if has_any_cmt_img else ""
    st.info(f"🎲 **Bình luận tự động dưới Reels (Random mỗi lần đăng){img_badge}:** `{resolved_comment}` *(Khớp theo: {matched_rule_lbl})*")
else:
    st.caption("ℹ️ Chưa khớp link/ảnh sản phẩm nào — video vẫn sẽ được đăng lên Reels nếu bật đăng tự động.")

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

    old_y0, old_y1 = int(st.session_state.get("fb7_old_y0", 72)), int(st.session_state.get("fb7_old_y1", 88))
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
    sub_bg_color = st.session_state.get("fb7_sub_bg_color", '#000000')
    sub_bg_op = int(st.session_state.get("fb7_sub_bg_op", 60))
    sub_bg_rad = int(st.session_state.get("fb7_sub_bg_rad", 12))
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

# --- BUOC 3: CHAY NGAM & TU DONG DANG FACEBOOK REELS (MULTI-PAGE + DRAFT AFFILIATE + AUTO COMMENT) ---
st.markdown("### 3️⃣ Chọn Fanpage đích, Chế độ xuất bản & Chạy ngầm")
pages_vault = load_pages_vault()

with st.container(border=True):
    m1, m2 = st.columns([1.4, 1.3])
    auto_pub_chk = m1.checkbox(
        "📲 Tự động đẩy video lên Fanpage Facebook Reels sau khi dựng xong",
        value=True,
        key="fb7_auto_pub",
    )
    pub_mode_pick = m2.selectbox(
        "Chế độ xuất bản trên Fanpage",
        [
            "DRAFT — Lưu vào Bản nháp (Để bạn bấm 'Thêm liên kết' gắn thẳng lên video & hẹn giờ Đăng)",
            "PUBLISHED — Đăng công khai ngay lập tức (Tự động 100%)",
        ],
        disabled=not auto_pub_chk,
        key="fb7_pub_mode",
    )
    is_draft_mode = pub_mode_pick.startswith("DRAFT")
    auto_cmt_chk = st.checkbox(
        "💬 Tự động bình luận gắn Link + Ảnh sản phẩm dưới video (Nếu lưu Bản nháp: sẽ tự động bình luận ngay khi bạn bấm Đăng!)",
        value=True,
        disabled=not auto_pub_chk,
        key="fb7_auto_cmt",
    )
    if auto_pub_chk and is_draft_mode:
        st.caption(
            "💡 **Quy trình Affiliate chuẩn:** Server dựng xong video, điền sẵn Caption và đẩy vào **Bản nháp (Drafts)** của Fanpage. "
            "Khi bạn mở Facebook / Meta Business Suite gắn thẻ Affiliate lên video & bấm **Đăng** (hoặc đến giờ hẹn lịch), hệ thống sẽ tự động bắn bình luận Link + Ảnh vào dưới bài."
        )

    st.markdown("---")
    page_choices: list[tuple[str, str]] = []
    if fb_page_id_cfg and fb_token_cfg:
        page_choices.append(("__server_default__", "🔒 Kênh mặc định Server (Gia Đình Su Đô)"))
    for pk, pinfo in pages_vault.items():
        page_choices.append((pk, f"🔐 {pinfo.get('label', pk)} (Yêu cầu mã PIN chủ kênh)"))
    page_choices.append(("__session_once__", "⚡ Nhập Page ID & Token dùng 1 lần (Không lưu lên Server)"))

    choice_keys = [c[0] for c in page_choices]
    choice_labels = {c[0]: c[1] for c in page_choices}

    sc_col1, sc_col2 = st.columns([1.5, 1.2])
    picked_page_key = sc_col1.selectbox(
        "Chọn Fanpage muốn đăng Reels",
        choice_keys,
        format_func=lambda k: choice_labels.get(k, k),
        disabled=not auto_pub_chk,
        key="fb7_target_page_choice",
    )

    target_pin_input = ""
    once_page_id = ""
    once_token = ""
    if auto_pub_chk:
        if picked_page_key == "__session_once__":
            oc1, oc2 = st.columns(2)
            once_page_id = oc1.text_input("FB Page ID (chỉ dùng cho phiên của bạn)", key="fb7_once_pid")
            once_token = oc2.text_input("FB Page Access Token (ẩn ký tự)", type="password", key="fb7_once_tok")
        elif picked_page_key != "__server_default__":
            target_pin_input = sc_col2.text_input(
                "Nhập mã PIN của Fanpage này",
                type="password",
                placeholder="Nhập PIN 4+ số...",
                key="fb7_target_pin",
            )
        else:
            sc_col2.caption("✅ Dùng khóa bảo mật có sẵn trên Server.")

with st.expander("➕ Thêm / Xóa Fanpage cá nhân vào danh sách (Bảo vệ bằng mã PIN riêng)", expanded=False):
    st.caption(
        "Mỗi người có thể thêm Fanpage riêng kèm **Mã PIN**. Hệ thống ẩn hoàn toàn ID & Token trên giao diện; "
        "người khác không có mã PIN của bạn sẽ không thể đăng nhầm vào trang của bạn."
    )
    ap1, ap2, ap3, ap4 = st.columns([1.2, 1.1, 1.5, 0.9])
    new_pg_label = ap1.text_input("Tên gợi nhớ Fanpage", placeholder="VD: Shop Mẹ Bỉm", key="fb7_new_pg_lbl")
    new_pg_id = ap2.text_input("FB Page ID", placeholder="Dãy số ID trang", key="fb7_new_pg_id")
    new_pg_tok = ap3.text_input("FB Page Access Token", type="password", placeholder="EAA...", key="fb7_new_pg_tok")
    new_pg_pin = ap4.text_input("Đặt mã PIN (4+ số)", type="password", placeholder="VD: 1234", key="fb7_new_pg_pin")

    if st.button("💾 Lưu Fanpage mới vào kho bảo mật", key="fb7_save_new_pg"):
        ok_add, msg_add = add_protected_page(new_pg_label, new_pg_id, new_pg_tok, new_pg_pin)
        (st.success if ok_add else st.error)(msg_add)
        if ok_add:
            st.rerun()

    if pages_vault:
        st.markdown("---")
        dp1, dp2, dp3 = st.columns([1.4, 1.0, 0.8])
        del_pg_key = dp1.selectbox(
            "Chọn Fanpage muốn xóa khỏi kho",
            list(pages_vault.keys()),
            format_func=lambda k: pages_vault[k].get("label", k),
            key="fb7_del_pg_pick",
        )
        del_pg_pin = dp2.text_input("Nhập mã PIN để xác nhận xóa", type="password", key="fb7_del_pg_pin")
        if dp3.button("🗑️ Xóa Fanpage", key="fb7_del_pg_btn", use_container_width=True):
            ok_del, msg_del = remove_protected_page(del_pg_key, del_pg_pin)
            (st.success if ok_del else st.error)(msg_del)
            if ok_del:
                st.rerun()

if st.button("🚀 Bắt đầu Dựng Video & Đẩy Facebook Reels (Chạy ngầm)", type="primary", use_container_width=True, key="fb7_submit_btn"):
    if not uploaded:
        st.error("Vui lòng chọn ít nhất 1 video ở Bước 1.")
    elif False:
        pass  # All-in-One: tự động dùng lời thoại đã nhập hoặc AI tự tạo
    else:
        resolved_fb_pid = ""
        resolved_fb_tok = ""
        auth_ok = True

        if auto_pub_chk:
            if picked_page_key == "__server_default__":
                if not fb_page_id_cfg or not fb_token_cfg:
                    st.error("Server chưa cấu hình khóa Fanpage mặc định.")
                    auth_ok = False
                else:
                    resolved_fb_pid = fb_page_id_cfg
                    resolved_fb_tok = fb_token_cfg
            elif picked_page_key == "__session_once__":
                if not once_page_id.strip() or not once_token.strip():
                    st.error("Vui lòng nhập đủ FB Page ID và Page Access Token cho phiên này.")
                    auth_ok = False
                else:
                    resolved_fb_pid = once_page_id.strip()
                    resolved_fb_tok = once_token.strip()
            else:
                v_ok, v_msg, v_pid, v_tok = verify_and_get_page(picked_page_key, target_pin_input)
                if not v_ok:
                    st.error(v_msg)
                    auth_ok = False
                else:
                    resolved_fb_pid = v_pid
                    resolved_fb_tok = v_tok

        if auth_ok:
            up_payload = [(f.name, f.getvalue()) for f in uploaded]
            bgm_payload = (bgm_up.name, bgm_up.getvalue()) if (bgm_source == "Tải file nhạc từ máy" and bgm_up is not None) else None
            cmt_img_payload = (manual_cmt_img.name, manual_cmt_img.getvalue()) if manual_cmt_img is not None else None
            job_title = (str(st.session_state.get("fb7_caption") or "").splitlines()[0] if str(st.session_state.get("fb7_caption") or "").strip() else up_names[0])[:65]

            job = submit_fb_reels_job(
                uploaded_files=up_payload,
                bgm_file=bgm_payload,
                title=job_title,
                folder_tag=folder_tag_val or (Path(up_names[0]).stem if up_names else ""),
                matched_rule=matched_rule_lbl,
                product_url=resolved_url,
                comment_image_file=cmt_img_payload,
                params={
                    "script": _collect_ui_script_and_caption()[0],
                    "fb_caption": _collect_ui_script_and_caption()[1],
                    "auto_publish_fb": bool(auto_pub_chk),
                    "fb_video_state": "DRAFT" if is_draft_mode else "PUBLISHED",
                    "fb_enable_comment": bool(auto_cmt_chk),
                    "fb_page_id": resolved_fb_pid,
                    "fb_access_token": resolved_fb_tok,
                    "comment_with_link": resolved_comment,
                    "comment_image_ref": resolved_img_ref,
                    "num_segments": int(st.session_state.get("fb7_num_segments", 4)),
                    "target_duration_sec": int(st.session_state.get("fb7_target_duration", 18)),
                    "voice_label": st.session_state.get("fb7_voice_label", '🇻🇳 Hoài My – Nữ miền Nam (Tự nhiên)'),
                    "speed_pct": int(st.session_state.get("fb7_speed_pct", 4)),
                    "pitch_hz": int(st.session_state.get("fb7_pitch_hz", 0)),
                    "enable_tts": bool(st.session_state.get("fb7_enable_tts", True)),
                    "bgm_choice": locals().get("bgm_choice") or st.session_state.get("fb7_bgm_choice") or "Tắt nhạc nền",
                    "bgm_volume": float(st.session_state.get("fb7_bgm_volume", 0.14)),
                    "shuffle_mode": st.session_state.get("fb7_shuffle_mode", 'Giữ nguyên thứ tự cảnh'),
                    "reframe_mode": st.session_state.get("fb7_reframe_mode", 'crop'),
                    "transition_mode": st.session_state.get("fb7_transition_mode", 'Tự động xen kẽ'),
                    "color_preset": st.session_state.get("fb7_color_preset", 'Ngẫu nhiên tự nhiên'),
                    "fade_sec": float(st.session_state.get("fb7_fade_sec", 0.25)),
                    "use_scene_detect": bool(st.session_state.get("fb7_use_scene_detect", True)),
                    "zoom_effect": bool(st.session_state.get("fb7_zoom_effect", True)),
                    "mirror_flip": bool(st.session_state.get("fb7_mirror_flip", False)),
                    "cover_old_sub": bool(st.session_state.get("fb7_cover_old_sub", False)),
                    "old_y0": int(st.session_state.get("fb7_old_y0", 72)),
                    "old_y1": int(st.session_state.get("fb7_old_y1", 88)),
                    "hook_title": st.session_state.get("fb7_hook_title", ''),
                    "channel_slogan": st.session_state.get("fb7_channel_slogan", 'Theo dõi Gia Đình Su Đô để có thêm nhiều deal hời'),
                    "out_res_label": st.session_state.get("fb7_out_res_label", '1080p Full HD (1080x1920)'),
                    "sharpen": bool(st.session_state.get("fb7_sharpen", True)),
                    "burn_sub": bool(st.session_state.get("fb7_burn_sub", True)),
                    "sub_chunk": bool(st.session_state.get("fb7_sub_chunk", True)),
                    "sub_words": int(st.session_state.get("fb7_sub_words", 5)),
                    "sub_pos_preset": st.session_state.get("fb7_sub_pos_preset", 'Dưới chuẩn TikTok'),
                    "sub_y_pct": int(st.session_state.get("fb7_sub_y_pct", 76)),
                    "sub_max_w": int(st.session_state.get("fb7_sub_max_w", 86)),
                    "sub_align": st.session_state.get("fb7_sub_align", 'Giữa'),
                    "sub_font_size": int(st.session_state.get("fb7_sub_font_size", 34)),
                    "sub_bold": bool(st.session_state.get("fb7_sub_bold", True)),
                    "sub_upper": bool(st.session_state.get("fb7_sub_upper", False)),
                    "sub_color": st.session_state.get("fb7_sub_color", '#FFFFFF'),
                    "sub_stroke_w": int(st.session_state.get("fb7_sub_stroke_w", 3)),
                    "sub_stroke_color": st.session_state.get("fb7_sub_stroke_color", '#000000'),
                    "sub_shadow": bool(st.session_state.get("fb7_sub_shadow", True)),
                    "sub_bg_on": bool(st.session_state.get("fb7_sub_bg_on", False)),
                    "sub_bg_color": st.session_state.get("fb7_sub_bg_color", '#000000'),
                    "sub_bg_op": int(st.session_state.get("fb7_sub_bg_op", 60)),
                    "sub_bg_rad": int(st.session_state.get("fb7_sub_bg_rad", 12)),
                    "sub_anim": st.session_state.get("fb7_sub_anim", 'Pop nhẹ'),
                    "wm_type": st.session_state.get("fb7_wm_type", 'Tắt'),
                    "wm_mode": st.session_state.get("fb7_wm_mode", 'Góc cố định'),
                    "wm_text": st.session_state.get("fb7_wm_text", 'Gia Đình Su Đô'),
                    "wm_size": int(st.session_state.get("fb7_wm_size", 24)),
                    "wm_color": st.session_state.get("fb7_wm_color", '#FFFFFF'),
                    "wm_stroke": int(st.session_state.get("fb7_wm_stroke", 2)),
                    "wm_logo_bytes": locals().get("wm_logo_up").getvalue() if locals().get("wm_logo_up") is not None else b"",
                    "wm_logo_w": int(st.session_state.get("fb7_wm_logo_w", 18)),
                    "wm_op": int(st.session_state.get("fb7_wm_op", 65)),
                    "wm_angle": int(st.session_state.get("fb7_wm_angle", 0)),
                    "wm_speed": float(st.session_state.get("fb7_wm_speed", 1.0)),
                    "wm_margin": int(st.session_state.get("fb7_wm_margin", 24)),
                    "wm_xp": int(st.session_state.get("fb7_wm_xp", 82)),
                    "wm_yp": int(st.session_state.get("fb7_wm_yp", 12)),
                    "gemini_api_key": _get_gemini_key(),
                },
            )
            st.success(f"✅ Đã đưa tác vụ `#{job.job_id}` vào hàng đợi chạy ngầm! Bạn có thể đóng trình duyệt hoặc thêm tiếp video khác.")
            st.rerun()

# --- BANG THEO DOI TIEN DO CHAY NGAM ---
jobs_list = list_fb_jobs()
if jobs_list:
    st.markdown("### ⏳ Tiến độ Dựng & Đẩy Facebook Reels chạy ngầm")
    has_running = any(j.status in ("queued", "running") for j in jobs_list)
    if has_running:
        st.caption("🔄 Đang xử lý ngầm... Bấm **Làm mới tiến độ** để cập nhật trạng thái mới nhất.")
        if st.button("🔄 Làm mới tiến độ", key="fb7_refresh_jobs_2"):
            st.rerun()

    for jb in jobs_list:
        with st.container(border=True):
            c1, c2 = st.columns([3.2, 1.2])
            status_badge = {
                "queued": "🕒 Đang chờ lượt",
                "running": "⚙️ Đang xử lý",
                "done": "✅ Hoàn thành",
                "error": "❌ Lỗi",
            }.get(_jb_get(jb, 'status', default='running'), _jb_get(jb, 'status', default='running'))
            c1.markdown(f"**#{_jb_get(jb, 'job_id', 'id', default='')} — {_jb_get(jb, 'title', default='Reels Video')}** | {status_badge} ({_job_pct(jb)}%)")
            c1.progress(max(0, min(100, int(_job_pct(jb)))) / 100.0)
            c1.caption(f"{_jb_get(jb, 'step_text', 'status_text', 'message', default='Đang xử lý...')} • Quy tắc link: `{_jb_get(jb, 'matched_rule', 'matched_rule_label', 'rule_name', default='Tự động')}`")
            if jb.product_url:
                c1.code(jb.product_url, language=None)
            if jb.comment_note:
                c1.info(jb.comment_note)
            if _jb_get(jb, 'error_msg', 'error', default=''):
                c1.error(_jb_get(jb, 'error_msg', 'error', default=''))

            if _jb_get(jb, 'status', default='running') == "done" and _jb_get(jb, 'output_path', 'video_path', default='') and Path(_jb_get(jb, 'output_path', 'video_path', default='')).exists():
                c2.download_button(
                    "⬇️ Tải MP4",
                    data=Path(_jb_get(jb, 'output_path', 'video_path', default='')).read_bytes(),
                    file_name=f"fb_reel_{_jb_get(jb, 'job_id', 'id', default='')}.mp4",
                    mime="video/mp4",
                    key=f"dl_fb_{_jb_get(jb, 'job_id', 'id', default='')}",
                    use_container_width=True,
                )
                if jb.reel_url:
                    c2.link_button("🔗 Mở Meta / Reels", jb.reel_url, use_container_width=True)
            if _jb_get(jb, 'status', default='running') in ("done", "error"):
                if c2.button("🗑️ Xóa dòng", key=f"del_fb_{_jb_get(jb, 'job_id', 'id', default='')}", use_container_width=True):
                    delete_fb_job(_jb_get(jb, 'job_id', 'id', default=''))
                    st.rerun()

# --- DANH SACH BAN NHAP DANG CHO TU DONG BINH LUAN KHI BAM DANG ---
pending_drafts = load_pending_draft_comments()
if pending_drafts:
    with st.expander(f"⏳ Đang theo dõi {len(pending_drafts)} Bản nháp chờ bạn bấm Đăng (Tự động bình luận Link + Ảnh ngay khi lên sóng)", expanded=True):
        st.caption(
            "Hệ thống tự kiểm tra mỗi 90 giây (và ngay khi mở trang). Ngay khi bạn gắn thẻ Affiliate & bấm **Đăng** (hoặc đến giờ hẹn lịch) "
            "trên Facebook / Meta Business Suite, bình luận kèm Link + Ảnh sẽ tự động nhảy vào bài."
        )
        for p_vid, p_item in list(pending_drafts.items()):
            pc1, pc2 = st.columns([3.2, 1.2])
            pc1.markdown(
                f"🎬 **{p_item.get('title') or p_vid}** — Video ID: `{p_vid}`  \n"
                f"💬 _{p_item.get('comment_with_link', '')}_ {'(+ 🖼️ Ảnh)' if p_item.get('comment_image_ref') else ''}"
            )
            if pc2.button("💬 Vừa đăng xong? Bắn CMT ngay", key=f"flush_cmt_{p_vid}", use_container_width=True):
                res_logs = check_and_flush_published_drafts(target_video_id=p_vid)
                for rl in res_logs:
                    (st.success if rl.startswith("✅") else st.warning)(rl)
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
    crop_gemini_logo = st.checkbox(
        "✂️ Tự động xóa logo góc Gemini / Veo (Zoom crop 6%)",
        value=True,
        key="aio_crop_gemini_logo",
        help="Tự động zoom nhẹ 6% và căn khung 1080x1920 để cắt sạch watermark ở góc dưới bên phải video tạo từ Gemini/Veo.",
    )
    import os as _os_crop
    _os_crop.environ["AIO_CROP_GEMINI_LOGO"] = "1" if crop_gemini_logo else "0"
