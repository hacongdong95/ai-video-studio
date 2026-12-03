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

PIPER_EXE = ROOT / "piper" / "piper" / "piper.exe"
PIPER_MODEL = ROOT / "piper" / "models" / "vi_VN-vais1000-medium.onnx"

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".avi")
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".aac")

EDGE_VOICES = {
    "Hoài My (Nữ - Edge Online)": "vi-VN-HoaiMyNeural",
    "Nam Minh (Nam - Edge Online)": "vi-VN-NamMinhNeural",
}

FORMATS = {
    "9:16 Dọc – TikTok/Reels/Shorts (720×1280)": (720, 1280),
    "9:16 Dọc Full HD (1080×1920, dựng lâu hơn)": (1080, 1920),
    "16:9 Ngang – YouTube (1280×720)": (1280, 720),
}