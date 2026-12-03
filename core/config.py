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

VBEE_VOICES = {
    "Ngọc Huyền – Nữ Hà Nội (Review TikTok cực thật)": "hn_female_ngochuyen_full_48k-fhg",
    "Thảo Trinh – Nữ Sài Gòn (Ngọt ngào bán hàng)": "sg_female_thaotrinh_full_48k-fhg",
    "Mai Phương – Nữ Hà Nội (Tự nhiên, truyền cảm)": "hn_female_maiphuong_vdts_48k-fhg",
    "Tường Vy – Nữ Sài Gòn (Trẻ trung, năng lượng)": "sg_female_tuongvy_call_48k-fhg",
    "Mạnh Dũng – Nam Hà Nội (Trầm ấm, uy tín)": "hn_male_manhdung_news_48k-fhg",
    "Minh Hoàng – Nam Sài Gòn (Thân thiện review)": "sg_male_minhhoang_full_48k-fhg",
    "Hương Giang – Nữ Huế (Dịu dàng, dễ nghe)": "hue_female_huonggiang_full_48k-fhg",
    "Thu Trang – Nữ Hà Nội (Sắc nét, chốt đơn)": "hn_female_thutrang_phrase_48k-fhg",
}

EDGE_VOICE_PRESETS = {
    "Hoài My – Review Tự Nhiên (Nữ)": {"voice": "vi-VN-HoaiMyNeural", "pitch": 0, "rate_offset": 0},
    "Hoài My – Săn Deal Năng Lượng (Nữ trẻ)": {"voice": "vi-VN-HoaiMyNeural", "pitch": 5, "rate_offset": 6},
    "Hoài My – Kể Chuyện Trầm Ấm (Nữ dịu)": {"voice": "vi-VN-HoaiMyNeural", "pitch": -4, "rate_offset": -5},
    "Nam Minh – Reviewer Chuẩn (Nam)": {"voice": "vi-VN-NamMinhNeural", "pitch": 0, "rate_offset": 0},
    "Nam Minh – Podcast Trầm Dày (Nam uy tín)": {"voice": "vi-VN-NamMinhNeural", "pitch": -6, "rate_offset": -4},
    "Nam Minh – Chốt Đơn Nhanh (Nam sôi nổi)": {"voice": "vi-VN-NamMinhNeural", "pitch": 4, "rate_offset": 7},
    "Ava Multilingual – Nữ Hiện Đại (Đa ngôn ngữ)": {"voice": "en-US-AvaMultilingualNeural", "pitch": 0, "rate_offset": 0},
    "Emma Multilingual – Nữ Nhẹ Nhàng (Đa ngôn ngữ)": {"voice": "en-US-EmmaMultilingualNeural", "pitch": 0, "rate_offset": 0},
    "Andrew Multilingual – Nam Ấm Áp (Đa ngôn ngữ)": {"voice": "en-US-AndrewMultilingualNeural", "pitch": 0, "rate_offset": 0},
    "Brian Multilingual – Nam Kể Chuyện (Đa ngôn ngữ)": {"voice": "en-US-BrianMultilingualNeural", "pitch": 0, "rate_offset": 0},
    "Vivienne Multilingual – Nữ Sang Trọng (Đa ngôn ngữ)": {"voice": "fr-FR-VivienneMultilingualNeural", "pitch": 0, "rate_offset": 0},
    "Remy Multilingual – Nam Trẻ Trung (Đa ngôn ngữ)": {"voice": "fr-FR-RemyMultilingualNeural", "pitch": 0, "rate_offset": 0},
}

EDGE_VOICES = {k: v["voice"] for k, v in EDGE_VOICE_PRESETS.items()}

FPT_VOICES = {
    "Ban Mai – Nữ Miền Bắc (Tự nhiên, phổ biến)": "banmai",
    "Lan Nhi – Nữ Miền Nam (Ngọt ngào bán hàng)": "lannhi",
    "Linh San – Nữ Miền Nam (Trẻ trung năng động)": "linhsan",
    "Thu Minh – Nữ Miền Bắc (Sắc nét, dứt khoát)": "thuminh",
    "Mỹ An – Nữ Miền Trung (Nhẹ nhàng)": "myan",
    "Ngọc Lam – Nữ Miền Trung (Huế truyền cảm)": "ngoclam",
    "Lê Minh – Nam Miền Bắc (Trầm ấm, uy tín)": "leminh",
    "Minh Quang – Nam Miền Nam (Thân thiện)": "minhquang",
    "Gia Huy – Nam Miền Trung (Rõ ràng)": "giahuy",
}

VIETTEL_VOICES = {
    "Quỳnh Anh – Nữ Miền Bắc (Review tự nhiên)": "hn-quynhanh",
    "Diễm My – Nữ Miền Nam (Dễ thương, cuốn hút)": "hcm-diemmy",
    "Phương Trang – Nữ Miền Bắc (Trẻ trung)": "hn-phuongtrang",
    "Thảo Chi – Nữ Miền Bắc (Sôi nổi)": "hn-thaochi",
    "Phương Ly – Nữ Miền Nam (Ngọt ngào)": "hcm-phuongly",
    "Thùy Dung – Nữ Miền Nam (Thanh lịch)": "hcm-thuydung",
    "Mai Ngọc – Nữ Miền Trung (Huế)": "hue-maingoc",
    "Minh Quân – Nam Miền Nam (Thân thiện)": "hcm-minhquan",
    "Thanh Tùng – Nam Miền Bắc (Trầm ấm)": "hn-thanhtung",
    "Bảo Quốc – Nam Miền Trung (Rõ ràng)": "hue-baoquoc",
}

ELEVENLABS_VOICES = {
    "Jessica – Nữ Review Năng Lượng": "cgSgspJ2msm6clMCkdW9",
    "Rachel – Nữ Tự Nhiên Kể Chuyện": "21m00Tcm4TlvDq8ikWAM",
    "Aria – Nữ Biểu Cảm Hiện Đại": "9BWtsMINqrJLrRacOk9x",
    "Sarah – Nữ Nhẹ Nhàng Tin Cậy": "EXAVITQu4vr4xnSDxMaL",
    "Liam – Nam Trẻ Trung Review": "TX3LPaxmHKxFdv7VOQHJ",
    "Adam – Nam Trầm Ấm Podcast": "pNInz6obpgDQGcFmaJgB",
    "Chris – Nam Đời Thường Thân Thiện": "iP95p4xoKVk53GoZ742B",
    "Brian – Nam Chuyên Nghiệp": "nPczCjzI2devNBz1zQrb",
}

ELEVENLABS_MODELS = {
    "Eleven Flash v2.5 (Nhanh, tiết kiệm credit)": "eleven_flash_v2_5",
    "Eleven Multilingual v2 (Cảm xúc tự nhiên nhất)": "eleven_multilingual_v2",
}

AVATAR_MODELS = {
    "Kling AI Avatar Standard (1 Ảnh → Cử động Tay, Mắt, Miệng + Prompt)": {
        "endpoint": "fal-ai/kling-video/v1/standard/ai-avatar",
        "mode": "image",
        "supports_prompt": True,
    },
    "Kling AI Avatar Pro (1 Ảnh → Cử chỉ tay & khuôn mặt siêu thật)": {
        "endpoint": "fal-ai/kling-video/v1/pro/ai-avatar",
        "mode": "image",
        "supports_prompt": True,
    },
    "ByteDance OmniHuman (1 Ảnh → Biểu cảm mắt, đầu, tay tự nhiên)": {
        "endpoint": "fal-ai/bytedance/omnihuman",
        "mode": "image",
        "supports_prompt": False,
    },
    "Creatify Aurora (1 Ảnh → Nói chuyện & cử động thân trên nhanh)": {
        "endpoint": "fal-ai/creatify/aurora",
        "mode": "image",
        "supports_prompt": True,
    },
    "LatentSync (Từ Ảnh động GIF / Clip mẫu → Khớp miệng nói theo giọng)": {
        "endpoint": "fal-ai/latentsync",
        "mode": "video",
        "supports_prompt": False,
    },
}

AVATAR_ACTION_PROMPTS = {
    "Giới thiệu áo đang mặc (tay chỉ nhẹ vào áo, mỉm cười)": (
        "A friendly fashion host smiling warmly at the camera, gesturing naturally with both hands "
        "toward the shirt they are wearing to show off the fabric and fit, subtle head nods, natural eye blinking, realistic lighting"
    ),
    "Review sản phẩm sôi nổi (vung tay diễn giải tự nhiên)": (
        "An enthusiastic TikTok reviewer speaking directly to the camera with expressive natural hand gestures, "
        "bright smile, natural eye contact and subtle upper-body movement, authentic social media style"
    ),
    "Kể chuyện gần gũi (nhẹ nhàng, gật đầu, chớp mắt)": (
        "A warm relatable host talking naturally to the camera, gentle hand movements, soft smile, "
        "natural blinking and relaxed head sway, candid smartphone video feel"
    ),
    "Chốt đơn năng lượng cao (vẫy tay, chỉ xuống giỏ hàng)": (
        "An energetic livestream host talking excitedly to the camera, lively hand gestures pointing gently downward "
        "to encourage clicking the shopping cart, confident smile and natural eye contact"
    ),
}

VOCAL_EQ_PRESETS = [
    "TikTok Review (Sáng & Nổi bật)",
    "Studio Podcast (Trầm ấm & Dày tiếng)",
    "Kể chuyện (Mềm mại & Dễ nghe)",
    "Nguyên bản (Không chỉnh EQ)",
]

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
    "site_subtitle": "Kịch bản Gemini • Giọng thu âm & AI • MC Ảo cử động • Phụ đề Karaoke",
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
        "voice": "Hoài My – Review Tự Nhiên (Nữ)",
        "speed_pct": 8,
        "pitch_hz": 0,
        "pause_sec": 0.22,
        "eq_preset": "TikTok Review (Sáng & Nổi bật)",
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