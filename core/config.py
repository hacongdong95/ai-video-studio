import json
import os
from copy import deepcopy
from pathlib import Path

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parent.parent

UPLOAD_IMG_DIR = ROOT / "uploads"
UPLOAD_VID_DIR = ROOT / "uploads_video"
DATA_DIR = ROOT / "data"
TMP_DIR = ROOT / "temp"
OUTPUT_DIR = ROOT / "output"
ASSETS_MUSIC_DIR = ROOT / "assets" / "music"
ASSETS_FONTS_DIR = ROOT / "assets" / "fonts"

for d in (
    UPLOAD_IMG_DIR,
    UPLOAD_VID_DIR,
    DATA_DIR,
    TMP_DIR,
    OUTPUT_DIR,
    ASSETS_MUSIC_DIR,
    ASSETS_FONTS_DIR,
):
    d.mkdir(parents=True, exist_ok=True)

SITE_CONFIG_FILE = ROOT / "site_config.json"
STATS_FILE = DATA_DIR / "usage_stats.json"

PIPER_EXE = ROOT / "piper" / "piper" / "piper.exe"
PIPER_MODEL = ROOT / "piper" / "models" / "vi_VN-vais1000-medium.onnx"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".avi")
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".aac")

EDGE_VOICES = {
    "Hoài My (Nữ - Truyền cảm)": "vi-VN-HoaiMyNeural",
    "Nam Minh (Nam - Rõ ràng)": "vi-VN-NamMinhNeural",
}

FORMATS = {
    "9:16 Dọc – TikTok/Reels/Shorts (720×1280)": (720, 1280),
    "9:16 Dọc Full HD (1080×1920, dựng lâu hơn)": (1080, 1920),
    "16:9 Ngang – YouTube (1280×720)": (1280, 720),
}

GEMINI_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-4-hydrogen",
    "gemini-4-argon",
]

RETIRED_GEMINI_MODELS = {
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.5-pro",
}

DEFAULT_SYSTEM_PROMPT = (
    "Bạn là chuyên gia viết kịch bản TikTok Affiliate chốt đơn cao tại Việt Nam. "
    "Viết theo văn phong nói chuyện tự nhiên, cuốn hút, câu ngắn dứt khoát (tối đa 14 từ/câu), "
    "không dùng từ sáo rỗng hay emoji trong lời thoại. "
    "Cấu trúc chặt chẽ: 3 giây đầu Hook gây tò mò -> Nỗi đau thực tế -> Demo điểm ăn tiền -> Deal hời -> Kêu gọi bấm giỏ hàng góc trái."
)

DEFAULT_SITE_CONFIG = {
    "site_title": "🎬 AI Video & TikTok Affiliate Studio Pro",
    "site_subtitle": "Tạo video bán hàng AI sống động: Kịch bản Gemini • Phụ đề Karaoke • Chốt đơn tự động",
    "announcement": "",
    "maintenance_mode": False,
    "allow_user_api_key": True,
    "gemini_model": "gemini-3.8-flash",
    "gemini_system_prompt": DEFAULT_SYSTEM_PROMPT,
    "max_variants_guest": 3,
    "max_script_chars": 1500,
    "default_watermark": "",
    "lock_watermark": False,
    "brand_hashtags": "#giadinhsudo",
    "blocked_hashtags": "#tiktokshop",
    "defaults": {
        "voice": "Hoài My (Nữ - Truyền cảm)",
        "speed_pct": 8,
        "pause_sec": 0.22,
        "mastering": True,
        "enable_sfx": True,
        "sub_style": "Karaoke tô màu từ (CapCut)",
        "sub_pos_preset": "Vùng an toàn TikTok (70%)",
        "sub_y_ratio": 0.70,
        "sub_align": "Giữa",
        "sub_words": 5,
        "sub_scale": 1.0,
        "sub_uppercase": True,
        "sub_text_color": "#FFFFFF",
        "sub_highlight_color": "#FFE600",
        "sub_stroke_color": "#000000",
        "sub_stroke_width": 4,
        "sub_box_bg": True,
        "sub_box_color": "#000000",
        "sub_box_opacity": 0.58,
        "progress_bar": True,
        "progress_color": "#FFE600",
        "transition_style": "Zoom Punch (Giật nhẹ TikTok)",
    },
}


def load_site_config() -> dict:
    cfg = deepcopy(DEFAULT_SITE_CONFIG)
    if SITE_CONFIG_FILE.exists():
        try:
            saved = json.loads(SITE_CONFIG_FILE.read_text(encoding="utf-8"))
            for k, v in saved.items():
                if k == "defaults" and isinstance(v, dict):
                    cfg["defaults"].update(v)
                else:
                    cfg[k] = v
        except Exception:
            pass
    if cfg.get("gemini_model") in RETIRED_GEMINI_MODELS:
        cfg["gemini_model"] = "gemini-3.8-flash"
    return cfg


def save_site_config(cfg: dict) -> None:
    SITE_CONFIG_FILE.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def get_secret(key: str, default: str = "") -> str:
    val = os.environ.get(key, "")
    if val:
        return val
    try:
        import streamlit as st
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return default


def record_stat(event_key: str, count: int = 1) -> None:
    stats = {"videos_generated": 0, "ai_scripts_generated": 0}
    if STATS_FILE.exists():
        try:
            stats.update(json.loads(STATS_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    stats[event_key] = int(stats.get(event_key, 0)) + count
    try:
        STATS_FILE.write_text(json.dumps(stats, indent=2), encoding="utf-8")
    except Exception:
        pass


def load_stats() -> dict:
    stats = {"videos_generated": 0, "ai_scripts_generated": 0}
    if STATS_FILE.exists():
        try:
            stats.update(json.loads(STATS_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    return stats