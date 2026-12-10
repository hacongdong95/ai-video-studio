from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
PREFERRED_LOGO_REL = "studio_all_in_one/brand_logo_sudo_clean.png"

def resolve_default_logo_path(user_logo=None) -> str:
    """Luon tra ve duong dan file logo hop le (uu tien logo nguoi dung chon, fallback ve logo mac dinh)."""
    if user_logo:
        p = Path(str(user_logo))
        if p.exists() and p.is_file() and p.stat().st_size > 100:
            return str(p.resolve())
    if PREFERRED_LOGO_REL:
        p_def = ROOT_DIR / PREFERRED_LOGO_REL
        if p_def.exists() and p_def.is_file():
            return str(p_def.resolve())
    for folder in (ROOT_DIR, ROOT_DIR / "presets", ROOT_DIR / "assets", ROOT_DIR / "studio_all_in_one"):
        if not folder.exists():
            continue
        for f in folder.glob("*.png"):
            if any(k in f.name.lower() for k in ("logo", "brand", "watermark", "sudo")):
                return str(f.resolve())
    return ""

def clamp_logo_overlay_xy(x: int, y: int, video_w: int = 1080, video_h: int = 1920, logo_w: int = 160, logo_h: int = 160) -> tuple[int, int]:
    """Dam bao toa do logo luon nam gon ben trong khung hinh video, khong bi lech ra ngoai."""
    max_x = max(16, int(video_w - logo_w - 16))
    max_y = max(16, int(video_h - logo_h - 16))
    safe_x = max(16, min(int(x), max_x))
    safe_y = max(16, min(int(y), max_y))
    return safe_x, safe_y
