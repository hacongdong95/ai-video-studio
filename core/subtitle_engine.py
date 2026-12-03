import importlib.util
from pathlib import Path
from typing import Optional

import numpy as np
from moviepy import ImageClip
from PIL import Image, ImageDraw, ImageFont

from .config import ASSETS_FONTS_DIR


def whisper_available() -> bool:
    return importlib.util.find_spec("whisper") is not None


def list_fonts() -> dict[str, Path]:
    fonts: dict[str, Path] = {}
    for p in sorted(ASSETS_FONTS_DIR.glob("*")):
        if p.suffix.lower() in (".ttf", ".otf"):
            fonts[f"Custom: {p.stem}"] = p

    candidates = [
        # Linux (Streamlit Cloud / Posit / Docker)
        ("Noto Sans Bold (Linux)", Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf")),
        ("DejaVu Sans Bold (Linux)", Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
        ("Liberation Sans Bold (Linux)", Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf")),
        # Windows
        ("Segoe UI Bold (Windows)", Path(r"C:\Windows\Fonts\segoeuib.ttf")),
        ("Arial Bold (Windows)", Path(r"C:\Windows\Fonts\arialbd.ttf")),
        ("Tahoma Bold (Windows)", Path(r"C:\Windows\Fonts\tahomabd.ttf")),
        ("Arial Regular (Windows)", Path(r"C:\Windows\Fonts\arial.ttf")),
    ]
    for label, p in candidates:
        if p.exists():
            fonts[label] = p
    return fonts


def _load_font(font_path: Optional[Path], size: int) -> ImageFont.FreeTypeFont:
    if font_path and font_path.exists():
        return ImageFont.truetype(str(font_path), size=size)
    return ImageFont.load_default()


def build_cues_from_tts_segments(segments: list[dict], max_words: int = 6) -> list[dict]:
    cues: list[dict] = []
    for seg in segments:
        words = seg["text"].split()
        if not words:
            continue
        start, end = seg["start"], seg["end"]
        dur = max(0.2, end - start)

        groups: list[str] = []
        for i in range(0, len(words), max_words):
            groups.append(" ".join(words[i : i + max_words]))

        if len(groups) >= 2 and len(groups[-1].split()) <= 2:
            merged = (groups[-2] + " " + groups[-1]).split()
            mid = len(merged) // 2
            groups[-2] = " ".join(merged[:mid])
            groups[-1] = " ".join(merged[mid:])

        weights = [max(1, len(g.replace(" ", ""))) for g in groups]
        total_w = sum(weights)
        cur = start
        for g, w in zip(groups, weights):
            seg_d = dur * (w / total_w)
            cues.append({"text": g, "start": cur, "end": cur + seg_d})
            cur += seg_d
    return cues


def build_cues_from_whisper(audio_path: Path, model_size: str = "base", max_words: int = 6) -> list[dict]:
    import whisper

    model = whisper.load_model(model_size)
    result = model.transcribe(str(audio_path), language="vi", word_timestamps=True, fp16=False)

    cues: list[dict] = []
    for seg in result.get("segments", []):
        words = seg.get("words") or []
        if words:
            buf_words, buf_start = [], None
            for w in words:
                token = (w.get("word") or "").strip()
                if not token:
                    continue
                if buf_start is None:
                    buf_start = float(w["start"])
                buf_words.append(token)
                if len(buf_words) >= max_words or token[-1] in ".!?…,":
                    cues.append({"text": " ".join(buf_words), "start": buf_start, "end": float(w["end"])})
                    buf_words, buf_start = [], None
            if buf_words and buf_start is not None:
                cues.append({"text": " ".join(buf_words), "start": buf_start, "end": float(words[-1]["end"])})
        else:
            txt = (seg.get("text") or "").strip()
            if txt:
                cues.append({"text": txt, "start": float(seg["start"]), "end": float(seg["end"])})
    return cues


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int, stroke_w: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        test = f"{cur} {w}".strip()
        bbox = draw.textbbox((0, 0), test, font=font, stroke_width=stroke_w)
        if bbox[2] - bbox[0] <= max_width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def render_subtitle_rgba(
    text: str,
    out_size: tuple[int, int],
    font_path: Optional[Path],
    font_scale: float = 1.0,
    text_color: tuple[int, int, int, int] = (255, 230, 0, 255),
    box_bg: bool = True,
) -> np.ndarray:
    vw, vh = out_size
    base_fs = int(vw * 0.058 * font_scale)
    font = _load_font(font_path, max(20, base_fs))
    stroke_w = max(3, base_fs // 11)

    dummy = Image.new("RGBA", (vw, vh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)
    lines = _wrap_text(draw, text.upper(), font, int(vw * 0.84), stroke_w)

    line_sizes = []
    for ln in lines:
        bb = draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_w)
        line_sizes.append((bb[2] - bb[0], bb[3] - bb[1]))

    line_gap = int(base_fs * 0.28)
    total_h = sum(h for _, h in line_sizes) + line_gap * max(0, len(lines) - 1)
    max_line_w = max((w for w, _ in line_sizes), default=10)

    pad_x, pad_y = int(base_fs * 0.55), int(base_fs * 0.35)
    canvas_w = min(vw, max_line_w + pad_x * 2 + 12)
    canvas_h = total_h + pad_y * 2 + 12

    img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    if box_bg:
        d.rounded_rectangle([(4, 4), (canvas_w - 4, canvas_h - 4)], radius=max(10, base_fs // 3), fill=(0, 0, 0, 155))

    y = pad_y + 4
    for ln, (lw, lh) in zip(lines, line_sizes):
        d.text(((canvas_w - lw) // 2, y), ln, font=font, fill=text_color, stroke_width=stroke_w, stroke_fill=(0, 0, 0, 255))
        y += lh + line_gap

    return np.asarray(img, dtype=np.uint8)


def render_hook_banner_rgba(title: str, out_size: tuple[int, int], font_path: Optional[Path], theme: str = "Vàng – Đen (Nổi bật)") -> np.ndarray:
    vw, _ = out_size
    fs = int(vw * 0.056)
    font = _load_font(font_path, max(22, fs))

    themes = {
        "Vàng – Đen (Nổi bật)": ((255, 215, 0, 240), (15, 15, 15, 255)),
        "Đỏ – Trắng (Săn Deal)": ((225, 35, 45, 240), (255, 255, 255, 255)),
        "Trắng – Đen (Tối giản)": ((255, 255, 255, 238), (20, 20, 20, 255)),
    }
    bg_col, fg_col = themes.get(theme, ((255, 215, 0, 240), (15, 15, 15, 255)))

    dummy = Image.new("RGBA", (vw, 400), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)
    lines = _wrap_text(draw, title.strip().upper(), font, int(vw * 0.80), 0)

    sizes = []
    for ln in lines:
        bb = draw.textbbox((0, 0), ln, font=font)
        sizes.append((bb[2] - bb[0], bb[3] - bb[1]))

    gap = int(fs * 0.30)
    total_h = sum(h for _, h in sizes) + gap * max(0, len(lines) - 1)
    max_w = max((w for w, _ in sizes), default=20)
    pad_x, pad_y = int(fs * 0.7), int(fs * 0.45)

    cw = min(int(vw * 0.92), max_w + pad_x * 2)
    ch = total_h + pad_y * 2

    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([(0, 0), (cw - 1, ch - 1)], radius=18, fill=bg_col)

    y = pad_y
    for ln, (lw, lh) in zip(lines, sizes):
        d.text(((cw - lw) // 2, y), ln, font=font, fill=fg_col)
        y += lh + gap

    return np.asarray(img, dtype=np.uint8)


def build_overlay_clips(
    cues: list[dict],
    total_duration: float,
    out_size: tuple[int, int],
    font_path: Optional[Path],
    sub_y_ratio: float = 0.72,
    sub_scale: float = 1.0,
    sub_color_name: str = "Vàng TikTok",
    sub_box_bg: bool = True,
    hook_text: str = "",
    hook_duration: float = 4.0,
    hook_theme: str = "Vàng – Đen (Nổi bật)",
) -> list[ImageClip]:
    colors = {
        "Vàng TikTok": (255, 232, 30, 255),
        "Trắng tinh": (255, 255, 255, 255),
        "Xanh Neon": (80, 255, 180, 255),
    }
    text_rgba = colors.get(sub_color_name, (255, 232, 30, 255))
    _, vh = out_size
    overlays: list[ImageClip] = []

    if hook_text.strip():
        banner_arr = render_hook_banner_rgba(hook_text, out_size, font_path, hook_theme)
        hdur = min(max(1.0, hook_duration), total_duration)
        overlays.append(
            ImageClip(banner_arr, transparent=True)
            .with_start(0.0)
            .with_duration(hdur)
            .with_position(("center", int(vh * 0.11)))
        )

    sub_y = int(vh * sub_y_ratio)
    for cue in cues:
        s, e = max(0.0, float(cue["start"])), min(total_duration, float(cue["end"]))
        if e - s < 0.08 or not cue["text"].strip():
            continue
        arr = render_subtitle_rgba(cue["text"], out_size, font_path, font_scale=sub_scale, text_color=text_rgba, box_bg=sub_box_bg)
        overlays.append(
            ImageClip(arr, transparent=True)
            .with_start(s)
            .with_duration(e - s)
            .with_position(("center", sub_y))
        )
    return overlays