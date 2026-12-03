import importlib.util
import math
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .config import ASSETS_FONTS_DIR


def whisper_available() -> bool:
    return importlib.util.find_spec("whisper") is not None


def hex_to_rgba(hex_str: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = (hex_str or "#FFFFFF").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (255, 255, 255, alpha)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(alpha))


def list_fonts() -> dict[str, Path]:
    fonts: dict[str, Path] = {}
    for p in sorted(ASSETS_FONTS_DIR.glob("*")):
        if p.suffix.lower() in (".ttf", ".otf"):
            fonts[f"Custom: {p.stem}"] = p

    candidates = [
        ("Noto Sans Bold (Linux)", Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf")),
        ("DejaVu Sans Bold (Linux)", Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
        ("Liberation Sans Bold (Linux)", Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf")),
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
        return ImageFont.truetype(str(font_path), size=max(12, int(size)))
    return ImageFont.load_default()


def build_cues_from_tts_segments(segments: list[dict], max_words: int = 5) -> list[dict]:
    cues: list[dict] = []
    for seg in segments:
        words = seg.get("words") or []
        if not words:
            raw = seg["text"].split()
            if not raw:
                continue
            s0, e0 = float(seg["start"]), float(seg["end"])
            d = max(0.2, e0 - s0)
            wts = [max(1, len(w)) for w in raw]
            tot = sum(wts)
            cur = s0
            for w, wt in zip(raw, wts):
                wd = d * (wt / tot)
                words.append({"text": w, "start": cur, "end": cur + wd})
                cur += wd

        chunks: list[list[dict]] = []
        for i in range(0, len(words), max_words):
            chunks.append(words[i : i + max_words])

        if len(chunks) >= 2 and len(chunks[-1]) <= 2:
            merged = chunks[-2] + chunks[-1]
            mid = len(merged) // 2
            chunks[-2] = merged[:mid]
            chunks[-1] = merged[mid:]

        for ch in chunks:
            if not ch:
                continue
            cues.append({
                "text": " ".join(w["text"] for w in ch),
                "start": float(ch[0]["start"]),
                "end": float(ch[-1]["end"]),
                "words": ch,
            })
    return cues


def build_cues_from_whisper(audio_path: Path, model_size: str = "base", max_words: int = 5) -> list[dict]:
    import whisper

    model = whisper.load_model(model_size)
    result = model.transcribe(str(audio_path), language="vi", word_timestamps=True, fp16=False)

    segments = []
    for seg in result.get("segments", []):
        w_list = []
        for w in seg.get("words") or []:
            tok = (w.get("word") or "").strip()
            if tok:
                w_list.append({"text": tok, "start": float(w["start"]), "end": float(w["end"])})
        segments.append({
            "text": (seg.get("text") or "").strip(),
            "start": float(seg["start"]),
            "end": float(seg["end"]),
            "words": w_list,
        })
    return build_cues_from_tts_segments(segments, max_words=max_words)


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int, stroke_w: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        test = f"{cur} {w}".strip()
        bb = draw.textbbox((0, 0), test, font=font, stroke_width=stroke_w)
        if bb[2] - bb[0] <= max_width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def render_karaoke_subtitle_img(
    words_list: list[str],
    active_idx: int,
    out_size: tuple[int, int],
    font_path: Optional[Path],
    style: dict,
) -> Image.Image:
    vw, _ = out_size
    sub_style = style.get("sub_style", "Karaoke tô màu từ (CapCut)")
    scale = float(style.get("sub_scale", 1.0))
    uppercase = bool(style.get("sub_uppercase", True))
    stroke_w = int(style.get("sub_stroke_width", 4))

    text_rgba = hex_to_rgba(style.get("sub_text_color", "#FFFFFF"), 255)
    hi_rgba = hex_to_rgba(style.get("sub_highlight_color", "#FFE600"), 255)
    stroke_rgba = hex_to_rgba(style.get("sub_stroke_color", "#000000"), 255)
    box_alpha = int(max(0.0, min(1.0, float(style.get("sub_box_opacity", 0.58)))) * 255)
    box_rgba = hex_to_rgba(style.get("sub_box_color", "#000000"), box_alpha)
    draw_box = bool(style.get("sub_box_bg", True)) and sub_style != "Tối giản không khung nền"

    base_fs = max(18, int(vw * 0.056 * scale))
    font = _load_font(font_path, base_fs)
    eff_stroke = max(0, int(stroke_w * (vw / 720.0)))

    display_words = [w.upper() if uppercase else w for w in words_list]
    dummy = Image.new("RGBA", (vw, 300), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)
    max_w = int(vw * 0.86)
    space_w = max(8, int(base_fs * 0.28))

    lines: list[list[tuple[int, str, int, int]]] = []
    cur_line: list[tuple[int, str, int, int]] = []
    cur_w = 0
    for idx, tok in enumerate(display_words):
        bb = draw.textbbox((0, 0), tok, font=font, stroke_width=eff_stroke)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        add_w = tw if not cur_line else (space_w + tw)
        if cur_line and cur_w + add_w > max_w:
            lines.append(cur_line)
            cur_line = [(idx, tok, tw, th)]
            cur_w = tw
        else:
            cur_line.append((idx, tok, tw, th))
            cur_w += add_w
    if cur_line:
        lines.append(cur_line)

    line_gap = int(base_fs * 0.34)
    line_heights = [max((item[3] for item in ln), default=base_fs) for ln in lines]
    line_widths = [sum(item[2] for item in ln) + space_w * max(0, len(ln) - 1) for ln in lines]

    pad_x = int(base_fs * 0.55)
    pad_y = int(base_fs * 0.36)
    cw = min(vw, max(line_widths, default=20) + pad_x * 2 + 16)
    ch = sum(line_heights) + line_gap * max(0, len(lines) - 1) + pad_y * 2 + 16

    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    if draw_box and box_alpha > 0:
        d.rounded_rectangle([(4, 4), (cw - 4, ch - 4)], radius=max(10, base_fs // 3), fill=box_rgba)

    align = style.get("sub_align", "Giữa")
    y = pad_y + 4
    for ln, lw, lh in zip(lines, line_widths, line_heights):
        if align == "Trái":
            x = pad_x + 4
        elif align == "Phải":
            x = cw - pad_x - lw - 4
        else:
            x = (cw - lw) // 2

        for idx, tok, tw, th in ln:
            is_active = (idx == active_idx) and ("Karaoke" in sub_style)
            if is_active and "khung nền từ" in sub_style:
                pill_pad_x = max(5, base_fs // 6)
                pill_pad_y = max(3, base_fs // 9)
                d.rounded_rectangle(
                    [(x - pill_pad_x, y - pill_pad_y), (x + tw + pill_pad_x, y + lh + pill_pad_y)],
                    radius=max(6, base_fs // 5),
                    fill=hi_rgba,
                )
                d.text((x, y), tok, font=font, fill=(15, 15, 15, 255))
            else:
                fill_col = hi_rgba if is_active else text_rgba
                d.text(
                    (x, y),
                    tok,
                    font=font,
                    fill=fill_col,
                    stroke_width=eff_stroke,
                    stroke_fill=stroke_rgba,
                )
            x += tw + space_w
        y += lh + line_gap

    return img


def render_badge_img(
    text: str,
    out_size: tuple[int, int],
    font_path: Optional[Path],
    bg_hex: str,
    fg_hex: str,
    font_ratio: float = 0.052,
    max_width_ratio: float = 0.84,
    alpha: int = 238,
    radius: int = 16,
    border: bool = False,
) -> Image.Image:
    vw, _ = out_size
    fs = max(16, int(vw * font_ratio))
    font = _load_font(font_path, fs)
    bg_col = hex_to_rgba(bg_hex, alpha)
    fg_col = hex_to_rgba(fg_hex, 255)

    dummy = Image.new("RGBA", (vw, 400), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)
    lines = _wrap_text(draw, text.strip().upper(), font, int(vw * max_width_ratio), 0)

    sizes = []
    for ln in lines:
        bb = draw.textbbox((0, 0), ln, font=font)
        sizes.append((bb[2] - bb[0], bb[3] - bb[1]))

    gap = int(fs * 0.28)
    total_h = sum(h for _, h in sizes) + gap * max(0, len(lines) - 1)
    max_w = max((w for w, _ in sizes), default=20)
    pad_x, pad_y = int(fs * 0.65), int(fs * 0.42)

    cw = min(int(vw * 0.94), max_w + pad_x * 2)
    ch = total_h + pad_y * 2

    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    outline_col = (255, 255, 255, 235) if border else None
    bw = max(2, vw // 240) if border else 0
    d.rounded_rectangle([(bw, bw), (cw - 1 - bw, ch - 1 - bw)], radius=radius, fill=bg_col, outline=outline_col, width=bw)

    y = pad_y
    for ln, (lw, lh) in zip(lines, sizes):
        d.text(((cw - lw) // 2, y), ln, font=font, fill=fg_col)
        y += lh + gap
    return img


def render_watermark_img(
    text: str,
    out_size: tuple[int, int],
    font_path: Optional[Path],
    opacity: float = 0.65,
    scale: float = 1.0,
    color_hex: str = "#FFFFFF",
    wm_style: str = "Chữ viền mờ",
) -> Image.Image:
    vw, _ = out_size
    fs = max(13, int(vw * 0.032 * scale))
    font = _load_font(font_path, fs)
    dummy = Image.new("RGBA", (vw, 150), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)
    bb = draw.textbbox((0, 0), text, font=font, stroke_width=2)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    a = int(max(0.1, min(1.0, opacity)) * 255)
    fg = hex_to_rgba(color_hex, a)

    if "Thẻ kính" in wm_style or "Glass" in wm_style:
        px, py = int(fs * 0.65), int(fs * 0.38)
        cw, ch = tw + px * 2 + 4, th + py * 2 + 4
        img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle(
            [(2, 2), (cw - 2, ch - 2)],
            radius=ch // 2,
            fill=(0, 0, 0, int(a * 0.58)),
            outline=(255, 255, 255, int(a * 0.45)),
            width=max(1, vw // 420),
        )
        d.text((px + 2, py + 1), text, font=font, fill=fg)
        return img

    cw, ch = tw + 16, th + 14
    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.text((8, 6), text, font=font, fill=fg, stroke_width=2, stroke_fill=(0, 0, 0, int(a * 0.8)))
    return img


def render_cta_cart_img(text: str, out_size: tuple[int, int], font_path: Optional[Path], bg_hex: str = "#FF2D55") -> Image.Image:
    vw, _ = out_size
    badge = render_badge_img(
        f"🛒 {text}" if "🛒" not in text else text,
        out_size,
        font_path,
        bg_hex=bg_hex,
        fg_hex="#FFFFFF",
        font_ratio=0.036,
        max_width_ratio=0.58,
        alpha=245,
        radius=14,
        border=True,
    )
    arrow_h = max(24, int(vw * 0.045))
    cw, ch = badge.width, badge.height + arrow_h + 6
    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    img.paste(badge, (0, 0), badge)
    d = ImageDraw.Draw(img)
    ax = min(cw // 3, int(vw * 0.14))
    ay0 = badge.height + 2
    ay1 = ch - 2
    aw = max(14, int(vw * 0.028))
    arrow_col = hex_to_rgba(bg_hex, 250)
    d.polygon([(ax - aw, ay0), (ax + aw, ay0), (ax, ay1)], fill=arrow_col, outline=(255, 255, 255, 255))
    return img


class OverlayCompositor:
    def __init__(
        self,
        cues: list[dict],
        total_duration: float,
        out_size: tuple[int, int],
        font_path: Optional[Path],
        config: dict,
    ):
        self.cues = cues or []
        self.total_duration = max(0.1, float(total_duration))
        self.out_size = out_size
        self.font_path = font_path
        self.cfg = config
        self._sub_cache: dict[tuple[int, int], Image.Image] = {}

        vw, vh = out_size

        # 1. Hook banner
        self.hook_img = None
        self.hook_dur = float(config.get("hook_duration", 4.0))
        self.hook_y = int(vh * float(config.get("hook_y_ratio", 0.11)))
        if str(config.get("hook_text", "")).strip():
            self.hook_img = render_badge_img(
                config["hook_text"],
                out_size,
                font_path,
                bg_hex=config.get("hook_bg_color", "#FFD700"),
                fg_hex=config.get("hook_fg_color", "#111111"),
                font_ratio=0.052,
                max_width_ratio=0.84,
                border=bool(config.get("hook_border", True)),
            )

        # 2. Deal badge
        self.deal_img = None
        self.deal_pos = (0, 0)
        if str(config.get("deal_text", "")).strip():
            self.deal_img = render_badge_img(
                config["deal_text"],
                out_size,
                font_path,
                bg_hex=config.get("deal_bg_color", "#E5232D"),
                fg_hex=config.get("deal_fg_color", "#FFFFFF"),
                font_ratio=0.036,
                max_width_ratio=0.55,
                radius=12,
            )
            pos_key = config.get("deal_position", "Góc trên phải")
            dy = int(vh * 0.04)
            if pos_key == "Góc trên trái":
                self.deal_pos = (int(vw * 0.04), dy)
            elif pos_key == "Giữa trên":
                self.deal_pos = ((vw - self.deal_img.width) // 2, dy)
            elif pos_key == "Góc dưới phải":
                self.deal_pos = (vw - self.deal_img.width - int(vw * 0.04), int(vh * 0.80))
            else:
                self.deal_pos = (vw - self.deal_img.width - int(vw * 0.04), dy)

        # 3. Watermark
        self.wm_img = None
        self.wm_pos = (0, 0)
        if str(config.get("watermark_text", "")).strip():
            self.wm_img = render_watermark_img(
                config["watermark_text"].strip(),
                out_size,
                font_path,
                opacity=float(config.get("watermark_opacity", 0.65)),
                scale=float(config.get("watermark_scale", 1.0)),
                color_hex=config.get("watermark_color", "#FFFFFF"),
                wm_style=config.get("watermark_style", "Chữ viền mờ"),
            )
            wpos = config.get("watermark_position", "Góc trên trái")
            if wpos == "Góc trên phải":
                self.wm_pos = (vw - self.wm_img.width - int(vw * 0.04), int(vh * 0.04))
            elif wpos == "Giữa mờ":
                self.wm_pos = ((vw - self.wm_img.width) // 2, (vh - self.wm_img.height) // 2)
            elif wpos == "Góc dưới phải":
                self.wm_pos = (vw - self.wm_img.width - int(vw * 0.04), int(vh * 0.90))
            else:
                self.wm_pos = (int(vw * 0.04), int(vh * 0.04))

        # 4. CTA Cart
        self.cta_img = None
        self.cta_start = self.total_duration
        self.cta_y_ratio = float(config.get("cta_y_ratio", 0.80))
        self.cta_bounce = bool(config.get("cta_bounce", True))
        if config.get("enable_cta", False) and str(config.get("cta_text", "")).strip():
            cta_dur = min(float(config.get("cta_duration", 5.0)), self.total_duration * 0.6)
            self.cta_start = max(0.0, self.total_duration - cta_dur)
            self.cta_img = render_cta_cart_img(
                config["cta_text"].strip(),
                out_size,
                font_path,
                bg_hex=config.get("cta_color", "#FF2D55"),
            )

        # 5. Progress bar
        self.progress_bar = bool(config.get("progress_bar", True))
        self.progress_rgb = np.array(hex_to_rgba(config.get("progress_color", "#FFE600"))[:3], dtype=np.uint8)
        self.progress_pos = config.get("progress_position", "Trên cùng")

    def _find_active_sub(self, t: float) -> Optional[Image.Image]:
        for idx, cue in enumerate(self.cues):
            if cue["start"] <= t <= cue["end"]:
                words = cue.get("words") or []
                active_w = -1
                for wi, w in enumerate(words):
                    if w["start"] <= t <= w["end"]:
                        active_w = wi
                        break
                if active_w == -1 and words:
                    for wi, w in enumerate(words):
                        if t >= w["start"]:
                            active_w = wi
                key = (idx, active_w)
                if key not in self._sub_cache:
                    w_texts = [w["text"] for w in words] if words else cue["text"].split()
                    self._sub_cache[key] = render_karaoke_subtitle_img(
                        w_texts, active_w, self.out_size, self.font_path, self.cfg
                    )
                return self._sub_cache[key]
        return None

    def apply(self, frame: np.ndarray, t: float) -> np.ndarray:
        vw, vh = self.out_size
        base = Image.fromarray(frame)

        if self.wm_img is not None:
            base.paste(self.wm_img, self.wm_pos, self.wm_img)

        if self.deal_img is not None:
            base.paste(self.deal_img, self.deal_pos, self.deal_img)

        if self.hook_img is not None and t <= self.hook_dur:
            hx = (vw - self.hook_img.width) // 2
            base.paste(self.hook_img, (hx, self.hook_y), self.hook_img)

        sub_img = self._find_active_sub(t)
        if sub_img is not None:
            align = self.cfg.get("sub_align", "Giữa")
            if align == "Trái":
                sx = int(vw * 0.05)
            elif align == "Phải":
                sx = max(0, vw - sub_img.width - int(vw * 0.05))
            else:
                sx = (vw - sub_img.width) // 2
            sy = min(max(0, int(vh * float(self.cfg.get("sub_y_ratio", 0.70)))), vh - sub_img.height)
            base.paste(sub_img, (sx, sy), sub_img)

        if self.cta_img is not None and t >= self.cta_start:
            bounce = int(math.sin((t - self.cta_start) * 7.5) * (vh * 0.008)) if self.cta_bounce else 0
            cx = int(vw * 0.04)
            cy = min(vh - self.cta_img.height - 6, int(vh * self.cta_y_ratio) + bounce)
            base.paste(self.cta_img, (cx, max(0, cy)), self.cta_img)

        arr = np.asarray(base, dtype=np.uint8).copy()

        if self.progress_bar:
            bar_h = max(6, int(vh * 0.007))
            bar_w = int(vw * min(1.0, max(0.0, t / self.total_duration)))
            if bar_w > 0:
                if self.progress_pos == "Dưới cùng":
                    arr[vh - bar_h : vh, 0:bar_w] = self.progress_rgb
                else:
                    arr[0:bar_h, 0:bar_w] = self.progress_rgb

        return arr


def render_layout_preview(
    out_size: tuple[int, int],
    font_path: Optional[Path],
    config: dict,
    show_safe_zones: bool = True,
) -> Image.Image:
    scale = 360.0 / out_size[0]
    pw, ph = 360, max(200, int(out_size[1] * scale))

    y_grad = np.linspace(28, 64, ph, dtype=np.uint8)[:, None]
    bg_arr = np.zeros((ph, pw, 3), dtype=np.uint8)
    bg_arr[:, :, 0] = y_grad
    bg_arr[:, :, 1] = np.clip(y_grad + 8, 0, 255)
    bg_arr[:, :, 2] = np.clip(y_grad + 22, 0, 255)

    sample_cues = [{
        "text": "ĐIỂM ĂN TIỀN NHẤT LÀ ĐÂY",
        "start": 0.0,
        "end": 10.0,
        "words": [
            {"text": "ĐIỂM", "start": 0.0, "end": 1.0},
            {"text": "ĂN", "start": 1.0, "end": 2.0},
            {"text": "TIỀN", "start": 2.0, "end": 3.0},
            {"text": "NHẤT", "start": 3.0, "end": 4.0},
            {"text": "LÀ", "start": 4.0, "end": 5.0},
            {"text": "ĐÂY", "start": 5.0, "end": 10.0},
        ],
    }] if config.get("enable_sub", True) else []

    preview_cfg = dict(config)
    preview_cfg["hook_duration"] = 10.0
    preview_cfg["cta_duration"] = 10.0
    if not str(preview_cfg.get("hook_text", "")).strip():
        preview_cfg["hook_text"] = "MẪU HOOK 3 GIÂY ĐẦU VIDEO"
    if not str(preview_cfg.get("deal_text", "")).strip():
        preview_cfg["deal_text"] = "GIẢM 45% • 99K"

    comp = OverlayCompositor(sample_cues, total_duration=10.0, out_size=(pw, ph), font_path=font_path, config=preview_cfg)
    out_arr = comp.apply(bg_arr, t=2.5)
    img = Image.fromarray(out_arr).convert("RGBA")

    if show_safe_zones and out_size[1] > out_size[0]:
        ov = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        d.rectangle([(int(pw * 0.84), int(ph * 0.48)), (pw - 4, int(ph * 0.88))], outline=(255, 100, 100, 150), width=1)
        d.rectangle([(4, int(ph * 0.86)), (pw - 4, ph - 4)], fill=(255, 80, 80, 40), outline=(255, 100, 100, 160), width=1)
        img = Image.alpha_composite(img, ov)

    return img.convert("RGB")