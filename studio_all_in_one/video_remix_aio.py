import base64
import json
import math
import random
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path
from typing import Any, Optional

import numpy as np
import requests
from moviepy import AudioFileClip, VideoClip, VideoFileClip, concatenate_videoclips, vfx
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from core.config import FFMPEG
from studio_all_in_one.mc_avatar_aio import synth_voice_mp3

REWRITE_STYLES = [
    "Trẻ trung, bắt trend TikTok/Reels",
    "Review chân thật, gần gũi đời thường",
    "Ngắn gọn, đánh thẳng Hook & Chốt đơn",
    "Kể chuyện tự nhiên, cuốn hút",
    "Chuyên nghiệp, súc tích rõ ràng",
]

SUB_POS_PRESETS = {
    "Dưới – Chuẩn TikTok/Reels (76%)": 76,
    "Thấp sát đáy (86%)": 86,
    "Giữa khung hình (50%)": 50,
    "Trên cao (18%)": 18,
    "Tùy chỉnh thanh trượt": -1,
}

WM_MODES = [
    "Chạy xung quanh viền",
    "Nảy DVD tự do",
    "Chạy ngang (Marquee)",
    "Quỹ đạo elip",
    "Đảo góc theo phân đoạn",
    "Góc trên trái",
    "Góc trên phải",
    "Góc dưới trái",
    "Góc dưới phải",
    "Chính giữa",
    "Tùy chỉnh (X%, Y%)",
]


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = (hex_color or "#FFFFFF").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except Exception:
        r, g, b = 255, 255, 255
    return (r, g, b, max(0, min(255, int(alpha))))


def _paste_rgba_clipped(base_rgba: Image.Image, patch_rgba: Image.Image, x: int, y: int) -> None:
    bw, bh = base_rgba.size
    pw, ph = patch_rgba.size
    src_x0, src_y0 = max(0, -x), max(0, -y)
    dst_x0, dst_y0 = max(0, x), max(0, y)
    w = min(pw - src_x0, bw - dst_x0)
    h = min(ph - src_y0, bh - dst_y0)
    if w <= 0 or h <= 0:
        return
    sub = patch_rgba.crop((src_x0, src_y0, src_x0 + w, src_y0 + h))
    base_rgba.alpha_composite(sub, dest=(dst_x0, dst_y0))


def extract_combined_audio_mp3(video_paths: list[Path], out_mp3: Path, max_sec: int = 90) -> Optional[Path]:
    valid = [Path(p) for p in video_paths if p and Path(p).exists()]
    if not valid:
        return None
    with tempfile.TemporaryDirectory(prefix="remix_aud_") as td:
        tmp = Path(td)
        parts: list[Path] = []
        for idx, vp in enumerate(valid):
            seg_wav = tmp / f"a_{idx}.wav"
            res = subprocess.run(
                [FFMPEG, "-y", "-v", "error", "-i", str(vp), "-vn", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(seg_wav)],
                capture_output=True, text=True,
            )
            if res.returncode == 0 and seg_wav.exists() and seg_wav.stat().st_size > 1000:
                parts.append(seg_wav)
        if not parts:
            return None
        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        if len(parts) == 1:
            cmd_out = [FFMPEG, "-y", "-v", "error", "-i", str(parts[0]), "-t", str(max_sec), "-b:a", "48k", str(out_mp3)]
        else:
            list_txt = tmp / "aud_list.txt"
            list_txt.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in parts), encoding="utf-8")
            cmd_out = [FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(list_txt), "-t", str(max_sec), "-b:a", "48k", str(out_mp3)]
        r2 = subprocess.run(cmd_out, capture_output=True, text=True)
        if r2.returncode == 0 and out_mp3.exists() and out_mp3.stat().st_size > 500:
            return out_mp3
    return None


def _list_available_gemini_models(api_key: str) -> list[str]:
    preferred = [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.5-pro",
        "gemini-3-flash-preview",
        "gemini-2.0-flash",
    ]
    try:
        r = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}", timeout=15)
        if r.status_code != 200:
            return preferred
        avail = []
        for m in r.json().get("models", []):
            methods = m.get("supportedGenerationMethods") or []
            name = str(m.get("name") or "").replace("models/", "").strip()
            if "generateContent" in methods and "gemini" in name and "image" not in name and "tts" not in name:
                avail.append(name)
        if not avail:
            return preferred
        ordered = [m for m in preferred if m in avail]
        for m in avail:
            if "flash" in m and m not in ordered:
                ordered.append(m)
        return ordered[:5] if ordered else avail[:5]
    except Exception:
        return preferred


def transcribe_and_rewrite_subs(
    audio_mp3: Optional[Path],
    gemini_api_key: str,
    rewrite_style: str = "Trẻ trung, bắt trend TikTok/Reels",
    num_segments: int = 4,
    extra_note: str = "",
) -> dict:
    n = max(2, min(10, int(num_segments)))
    fallback = {
        "original_transcript": "(Chưa tách được lời thoại gốc hoặc chưa nhập Gemini API Key.)",
        "caption": "Video phiên bản mới cực cuốn, xem hết để không bỏ lỡ nhé! ✨ #reels #tiktok #xuhuong",
        "subs": [f"Phân đoạn {i + 1}: Nhập hoặc chỉnh sửa lời thoại mới tại đây." for i in range(n)],
        "source": "Fallback",
    }

    key = (gemini_api_key or "").strip()
    if not key:
        fallback["source"] = "Fallback (Chưa nhập Gemini API Key)"
        return fallback

    parts: list[dict] = []
    if audio_mp3 is not None and audio_mp3.exists() and audio_mp3.stat().st_size <= 14 * 1024 * 1024:
        b64_aud = base64.b64encode(audio_mp3.read_bytes()).decode("ascii")
        parts.append({"inline_data": {"mime_type": "audio/mpeg", "data": b64_aud}})
        source_desc = "Dựa trên âm thanh video gốc đính kèm, hãy chép lại nội dung gốc (original_transcript), sau đó viết lại hoàn toàn mới."
    else:
        source_desc = "Video gốc không có lời thoại rõ ràng. Hãy tạo kịch bản mới dựa trên ghi chú người dùng."

    prompt = f"""
Bạn là biên tập viên video ngắn (TikTok/Reels).
{source_desc}
Phong cách viết lại: "{rewrite_style}".
Ghi chú thêm của người dùng: "{extra_note or 'Giữ đúng ý chính nhưng đổi cách diễn đạt tự nhiên, mới mẻ, không trùng câu chữ cũ'}".
Số phân đoạn phụ đề (sub) cần chia: đúng {n} câu ngắn gọn, khớp nhịp đọc nhanh.

Trả về duy nhất JSON hợp lệ theo cấu trúc:
{{
  "original_transcript": "Nội dung lời thoại gốc nghe được từ video",
  "caption": "1 caption tiếng Việt mới mẻ kèm 4-6 hashtag để đăng ngay",
  "subs": ["Câu sub mới 1", "Câu sub mới 2", "... đúng {n} phần tử"]
}}
Không dùng markdown codeblock, chỉ trả về JSON thuần túy.
""".strip()
    parts.append({"text": prompt})

    errors: list[str] = []
    for model_name in _list_available_gemini_models(key):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={key}"
            r = requests.post(
                url,
                json={
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"temperature": 0.75, "responseMimeType": "application/json"},
                },
                timeout=90,
            )
            if r.status_code == 200:
                cands = r.json().get("candidates") or []
                if not cands:
                    errors.append(f"{model_name}: không có candidates")
                    continue
                raw = "".join(p.get("text", "") for p in (cands[0].get("content") or {}).get("parts", [])).strip()
                raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                i0, i1 = raw.find("{"), raw.rfind("}")
                if i0 != -1 and i1 != -1:
                    data = json.loads(raw[i0 : i1 + 1])
                    subs = [str(x).strip() for x in (data.get("subs") or []) if str(x).strip()]
                    if subs:
                        while len(subs) < n:
                            subs.append(subs[-1])
                        return {
                            "original_transcript": str(data.get("original_transcript") or "").strip(),
                            "caption": str(data.get("caption") or fallback["caption"]).strip(),
                            "subs": subs[:n],
                            "source": model_name,
                        }
                errors.append(f"{model_name}: JSON không hợp lệ")
            else:
                try:
                    msg = (r.json().get("error") or {}).get("message", "")[:100]
                except Exception:
                    msg = r.text[:100]
                errors.append(f"{model_name}: HTTP {r.status_code} ({msg})")
        except Exception as e:
            errors.append(f"{model_name}: {str(e)[:90]}")

    fallback["source"] = "Fallback | " + " ; ".join(errors[:3]) if errors else "Fallback"
    return fallback


def _load_font(size: int, style: str = "bold") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    sz = max(12, int(size))
    bold_paths = [
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/tahomabd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    reg_paths = [
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/tahoma.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    ]
    for fp in (bold_paths + reg_paths if style == "bold" else reg_paths + bold_paths):
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=sz)
            except Exception:
                pass
    return ImageFont.load_default()


def _wrap_lines(draw: ImageDraw.ImageDraw, text: str, font, max_w: int, stroke_w: int = 0) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        trial = f"{cur} {w}"
        bb = draw.textbbox((0, 0), trial, font=font, stroke_width=stroke_w)
        if (bb[2] - bb[0]) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _draw_sub_styled(base_rgba: Image.Image, text: str, sub_cfg: dict[str, Any], t_local: float = 1.0) -> None:
    txt = (text or "").strip()
    if not txt:
        return
    if sub_cfg.get("uppercase", False):
        txt = txt.upper()

    ow, oh = base_rgba.size
    font_size = int(sub_cfg.get("font_size", 36))
    font_style = "bold" if sub_cfg.get("bold", True) else "regular"
    anim = str(sub_cfg.get("animation", "Tĩnh"))

    alpha_mul, scale_mul = 1.0, 1.0
    if "Fade" in anim and t_local < 0.30:
        alpha_mul = max(0.05, t_local / 0.30)
    elif "Pop" in anim and t_local < 0.22:
        scale_mul = 0.85 + 0.15 * math.sin((t_local / 0.22) * math.pi * 0.5)

    eff_size = max(14, int(font_size * scale_mul))
    font = _load_font(eff_size, style=font_style)
    stroke_w = max(0, int(sub_cfg.get("stroke_width", 2)))
    max_w = int(ow * max(45, min(95, int(sub_cfg.get("max_width_pct", 86)))) / 100.0)

    ov = Image.new("RGBA", (ow, oh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ov)
    lines = _wrap_lines(draw, txt, font, max_w, stroke_w=stroke_w)
    if not lines:
        return

    lh = max(eff_size + 4, int(eff_size * float(sub_cfg.get("line_spacing", 1.28))))
    widths = [draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_w)[2] - draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_w)[0] for ln in lines]
    pad_x, pad_y = 22, 14
    box_w = min(ow - 24, max(widths) + pad_x * 2)
    box_h = lh * len(lines) + pad_y * 2

    align = str(sub_cfg.get("align", "Giữa"))
    if align == "Trái":
        bx0 = 28
    elif align == "Phải":
        bx0 = max(28, ow - 28 - box_w)
    else:
        bx0 = (ow - box_w) // 2

    y_pct = max(6, min(94, int(sub_cfg.get("y_pct", 76))))
    by0 = max(12, min(oh - box_h - 12, int(oh * y_pct / 100.0) - box_h // 2))

    if sub_cfg.get("bg_enabled", True):
        bg_alpha = int(255 * (max(0, min(100, int(sub_cfg.get("bg_opacity", 72)))) / 100.0) * alpha_mul)
        bg_rgba = _hex_to_rgba(str(sub_cfg.get("bg_color", "#0E0E12")), bg_alpha)
        radius = max(0, min(40, int(sub_cfg.get("bg_radius", 16))))
        draw.rounded_rectangle([(bx0, by0), (bx0 + box_w, by0 + box_h)], radius=radius, fill=bg_rgba)

    text_alpha = int(255 * alpha_mul)
    txt_rgba = _hex_to_rgba(str(sub_cfg.get("text_color", "#FFF59B")), text_alpha)
    stroke_rgba = _hex_to_rgba(str(sub_cfg.get("stroke_color", "#000000")), text_alpha)
    shadow_on = bool(sub_cfg.get("shadow", True))
    shadow_rgba = (0, 0, 0, int(200 * alpha_mul))

    y_cur = by0 + pad_y
    for ln, lw in zip(lines, widths):
        lx = bx0 + pad_x if align == "Trái" else (bx0 + box_w - pad_x - lw if align == "Phải" else bx0 + (box_w - lw) // 2)
        if shadow_on:
            draw.text((lx + 3, y_cur + 3), ln, font=font, fill=shadow_rgba)
        draw.text((lx, y_cur), ln, font=font, fill=txt_rgba, stroke_width=stroke_w, stroke_fill=stroke_rgba if stroke_w > 0 else None)
        y_cur += lh

    base_rgba.alpha_composite(ov)


def _prepare_watermark_patch(wm_cfg: dict[str, Any], out_size: tuple[int, int]) -> Optional[Image.Image]:
    wm_type = str(wm_cfg.get("type", "Tắt"))
    if wm_type == "Tắt":
        return None
    alpha_scale = max(5, min(100, int(wm_cfg.get("opacity", 55)))) / 100.0
    angle = float(wm_cfg.get("angle", 0))
    ow, _ = out_size
    patch: Optional[Image.Image] = None

    if wm_type == "Ảnh Logo":
        logo_bytes = wm_cfg.get("logo_bytes")
        if not logo_bytes:
            return None
        try:
            logo = Image.open(BytesIO(logo_bytes)).convert("RGBA")
        except Exception:
            return None
        tw = max(24, int(ow * max(8, min(60, int(wm_cfg.get("logo_width_pct", 22)))) / 100.0))
        th = max(16, int(logo.height * (tw / max(1, logo.width))))
        patch = logo.resize((tw, th), Image.Resampling.LANCZOS)
        r, g, b, a = patch.split()
        patch = Image.merge("RGBA", (r, g, b, a.point(lambda v: int(v * alpha_scale))))
    else:
        wm_text = str(wm_cfg.get("text", "")).strip()
        if not wm_text:
            return None
        font = _load_font(max(14, min(72, int(wm_cfg.get("font_size", 26)))), style="bold")
        stroke_w = max(0, min(4, int(wm_cfg.get("stroke_width", 1))))
        dd = ImageDraw.Draw(Image.new("RGBA", (10, 10), (0, 0, 0, 0)))
        bb = dd.textbbox((0, 0), wm_text, font=font, stroke_width=stroke_w)
        patch = Image.new("RGBA", (max(1, (bb[2] - bb[0]) + 16), max(1, (bb[3] - bb[1]) + 14)), (0, 0, 0, 0))
        dp = ImageDraw.Draw(patch)
        a_val = int(255 * alpha_scale)
        dp.text(
            (8 - bb[0], 7 - bb[1]),
            wm_text,
            font=font,
            fill=_hex_to_rgba(str(wm_cfg.get("color", "#FFFFFF")), a_val),
            stroke_width=stroke_w,
            stroke_fill=_hex_to_rgba("#000000", int(a_val * 0.85)) if stroke_w > 0 else None,
        )

    if patch is not None and abs(angle) > 0.1:
        patch = patch.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
    return patch


def _compute_wm_xy(mode: str, t_global: float, seg_idx: int, out_size: tuple[int, int], patch_size: tuple[int, int], wm_cfg: dict[str, Any]) -> tuple[int, int]:
    ow, oh = out_size
    pw, ph = patch_size
    m = max(8, min(120, int(wm_cfg.get("margin", 24))))
    max_x, max_y = max(m, ow - pw - m), max(m, oh - ph - m)
    span_x, span_y = max(1, max_x - m), max(1, max_y - m)
    speed = max(0.2, min(4.0, float(wm_cfg.get("speed", 1.0))))

    if mode == "Góc trên trái":
        return m, m
    if mode == "Góc trên phải":
        return max_x, m
    if mode == "Góc dưới trái":
        return m, max_y
    if mode == "Góc dưới phải":
        return max_x, max_y
    if mode == "Chính giữa":
        return (ow - pw) // 2, (oh - ph) // 2
    if mode == "Tùy chỉnh (X%, Y%)":
        xp = max(0, min(100, int(wm_cfg.get("x_pct", 50))))
        yp = max(0, min(100, int(wm_cfg.get("y_pct", 12))))
        return int(m + span_x * xp / 100.0), int(m + span_y * yp / 100.0)
    if mode == "Đảo góc theo phân đoạn":
        return [(m, m), (max_x, m), (max_x, max_y), (m, max_y)][seg_idx % 4]
    if mode == "Chạy ngang (Marquee)":
        yp = max(0, min(100, int(wm_cfg.get("y_pct", 12))))
        return int(ow - ((t_global * 140.0 * speed) % max(1, ow + pw))), int(m + span_y * yp / 100.0)
    if mode == "Quỹ đạo elip":
        om = 0.65 * speed
        return int((ow - pw) / 2 + (span_x * 0.44) * math.cos(t_global * om)), int((oh - ph) / 2 + (span_y * 0.40) * math.sin(t_global * om))
    if mode == "Nảy DVD tự do":
        px = (t_global * 155.0 * speed) % (2 * span_x)
        py = (t_global * 118.0 * speed) % (2 * span_y)
        return int(m + (px if px <= span_x else 2 * span_x - px)), int(m + (py if py <= span_y else 2 * span_y - py))

    perim = 2 * (span_x + span_y)
    dist = (t_global * 240.0 * speed) % max(1, perim)
    if dist < span_x:
        return int(m + dist), m
    dist -= span_x
    if dist < span_y:
        return max_x, int(m + dist)
    dist -= span_y
    if dist < span_x:
        return int(max_x - dist), max_y
    return m, int(max_y - (dist - span_x))


def render_style_preview_png(sample_sub: str, sub_cfg: dict[str, Any], wm_cfg: dict[str, Any], burn_sub: bool = True, t_preview: float = 2.0, out_size: tuple[int, int] = (720, 1280)) -> bytes:
    ow, oh = out_size
    base = Image.new("RGBA", (ow, oh), (28, 34, 46, 255))
    d = ImageDraw.Draw(base)
    for y in range(0, oh, 4):
        d.rectangle([(0, y), (ow, y + 4)], fill=(int(28 + 38 * y / oh), int(34 + 32 * y / oh), int(52 + 44 * y / oh), 255))
    d.rectangle([(ow - 105, int(oh * 0.45)), (ow - 12, int(oh * 0.85))], outline=(255, 255, 255, 70), width=2)
    d.rectangle([(12, int(oh * 0.88)), (ow - 12, oh - 12)], outline=(255, 255, 255, 70), width=2)

    if burn_sub and (sample_sub or "").strip():
        _draw_sub_styled(base, sample_sub, sub_cfg, t_local=1.0)
    wm_patch = _prepare_watermark_patch(wm_cfg, out_size)
    if wm_patch is not None:
        wx, wy = _compute_wm_xy(str(wm_cfg.get("mode", "Chạy xung quanh viền")), t_preview, 0, out_size, wm_patch.size, wm_cfg)
        _paste_rgba_clipped(base, wm_patch, wx, wy)

    buf = BytesIO()
    base.convert("RGB").resize((360, 640), Image.Resampling.LANCZOS).save(buf, format="PNG")
    return buf.getvalue()


def _transform_frame(frame: np.ndarray, out_size: tuple[int, int], reframe_mode: str = "crop", zoom: float = 1.05, mirror: bool = False, auto_grade: bool = True) -> Image.Image:
    if frame.ndim == 3 and frame.shape[2] == 4:
        frame = frame[:, :, :3]
    img = Image.fromarray(frame).convert("RGB")
    if mirror:
        img = ImageOps.mirror(img)
    if auto_grade:
        img = ImageEnhance.Brightness(ImageEnhance.Color(ImageEnhance.Contrast(img).enhance(1.07)).enhance(1.10)).enhance(1.02)

    ow, oh = out_size
    iw, ih = img.size
    if reframe_mode == "blur":
        bg_s = max(ow / iw, oh / ih)
        bg = img.resize((max(1, int(iw * bg_s)), max(1, int(ih * bg_s))), Image.Resampling.BILINEAR)
        bl, bt = max(0, (bg.width - ow) // 2), max(0, (bg.height - oh) // 2)
        bg = Image.eval(bg.crop((bl, bt, bl + ow, bt + oh)).filter(ImageFilter.GaussianBlur(16)), lambda v: int(v * 0.55))
        fg_s = min(ow / iw, oh / ih) * zoom
        fg = img.resize((max(1, int(iw * fg_s)), max(1, int(ih * fg_s))), Image.Resampling.LANCZOS)
        if fg.width > ow or fg.height > oh:
            fl, ft = max(0, (fg.width - ow) // 2), max(0, (fg.height - oh) // 2)
            fg = fg.crop((fl, ft, min(fg.width, fl + ow), min(fg.height, ft + oh)))
        bg.paste(fg, ((ow - fg.width) // 2, (oh - fg.height) // 2))
        return bg.convert("RGBA")

    sc = max(ow / iw, oh / ih) * zoom
    rz = img.resize((max(1, int(iw * sc)), max(1, int(ih * sc))), Image.Resampling.BILINEAR)
    if rz.width >= ow and rz.height >= oh:
        l, t = max(0, (rz.width - ow) // 2), max(0, (rz.height - oh) // 2)
        return rz.crop((l, t, l + ow, t + oh)).convert("RGBA")
    out = Image.new("RGB", (ow, oh), (0, 0, 0))
    out.paste(rz, ((ow - rz.width) // 2, (oh - rz.height) // 2))
    return out.convert("RGBA")


def remix_videos_auto(
    video_paths: list[Path],
    new_subs: list[str],
    out_mp4: Path,
    target_duration_sec: float = 18.0,
    num_segments: int = 4,
    shuffle_segments: bool = True,
    mirror_flip: bool = True,
    auto_grade: bool = True,
    zoom_effect: bool = True,
    reframe_mode: str = "crop",
    fade_sec: float = 0.30,
    burn_sub: bool = True,
    enable_tts: bool = True,
    voice_label: str = "🇻🇳 Hoài My – Nữ miền Nam (Tự nhiên)",
    speed_pct: int = 0,
    pitch_hz: int = 0,
    sub_cfg: Optional[dict[str, Any]] = None,
    wm_cfg: Optional[dict[str, Any]] = None,
    bgm_path: Optional[Path] = None,
    bgm_volume: float = 0.14,
    out_size: tuple[int, int] = (720, 1280),
) -> Path:
    valid = [Path(p) for p in video_paths if p and Path(p).exists()]
    if not valid:
        raise ValueError("Vui lòng tải lên ít nhất 1 video gốc.")

    s_cfg = sub_cfg or {}
    w_cfg = wm_cfg or {"type": "Tắt"}
    wm_patch = _prepare_watermark_patch(w_cfg, out_size)
    wm_mode = str(w_cfg.get("mode", "Chạy xung quanh viền"))
    n_seg = max(2, min(10, int(num_segments)))
    target_dur = max(6.0, float(target_duration_sec))

    loaded: list[VideoFileClip] = []
    audio_clip: Optional[AudioFileClip] = None
    final_clip = None

    with tempfile.TemporaryDirectory(prefix="remix_run_") as td:
        tmp = Path(td)
        try:
            for p in valid:
                vc = VideoFileClip(str(p))
                if (vc.duration or 0.0) >= 0.5:
                    loaded.append(vc)
                else:
                    vc.close()
            if not loaded:
                raise RuntimeError("Không đọc được video hợp lệ.")

            pool: list[tuple[VideoFileClip, float, float]] = []
            per_vid = n_seg if len(loaded) == 1 else max(1, int(np.ceil(n_seg / len(loaded))))
            for src in loaded:
                d = float(src.duration)
                step = d / per_vid
                for i in range(per_vid):
                    pool.append((src, i * step, min(d, (i + 1) * step)))

            if shuffle_segments and len(pool) > 1:
                random.Random().shuffle(pool)

            chosen = [pool[i % len(pool)] for i in range(n_seg)]
            subs_clean = [(new_subs[i] if i < len(new_subs) else "").strip() for i in range(n_seg)]
            eff_fade = max(0.0, min(float(fade_sec), (target_dur / n_seg) * 0.25)) if n_seg > 1 else 0.0
            per_seg_dur = (target_dur + eff_fade * (n_seg - 1)) / n_seg

            seg_wavs: list[Path] = []
            if enable_tts and any(subs_clean):
                for i, s_txt in enumerate(subs_clean):
                    w_p = tmp / f"tts_{i}.wav"
                    if s_txt:
                        m_p = tmp / f"tts_{i}.mp3"
                        m_p.write_bytes(synth_voice_mp3(s_txt, voice_label=voice_label, speed_pct=speed_pct, pitch_hz=pitch_hz, out_mp3=m_p))
                        subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(m_p), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(w_p)], check=True)
                    else:
                        subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", f"{per_seg_dur:.2f}", "-c:a", "pcm_s16le", str(w_p)], check=True)
                    seg_wavs.append(w_p)

            built: list[VideoClip] = []
            for idx, (src, st, en) in enumerate(chosen):
                span = max(0.1, en - st)
                max_t = max(0.05, float(src.duration) - 0.05)
                sb = subs_clean[idx]
                do_mirror = mirror_flip and (idx % 2 == 0 or len(loaded) == 1)
                g_start = idx * max(0.0, per_seg_dur - eff_fade)

                def _make_fn(s=src, t0=st, sp=span, sd=per_seg_dur, mt=max_t, sub_t=sb, mir=do_mirror, gs=g_start, s_idx=idx):
                    def _fn(t: float) -> np.ndarray:
                        prog = min(max(t / max(sd, 0.1), 0.0), 1.0)
                        zm = (1.04 + 0.06 * prog) if zoom_effect else 1.0
                        rgba = _transform_frame(s.get_frame(min(t0 + prog * sp, mt)), out_size=out_size, reframe_mode=reframe_mode, zoom=zm, mirror=mir, auto_grade=auto_grade)
                        if burn_sub and sub_t:
                            _draw_sub_styled(rgba, sub_t, s_cfg, t_local=t)
                        if wm_patch is not None:
                            wx, wy = _compute_wm_xy(wm_mode, gs + t, s_idx, out_size, wm_patch.size, w_cfg)
                            _paste_rgba_clipped(rgba, wm_patch, wx, wy)
                        return np.asarray(rgba.convert("RGB"), dtype=np.uint8)
                    return _fn

                vc = VideoClip(frame_function=_make_fn(), duration=per_seg_dur)
                if idx > 0 and eff_fade > 0:
                    vc = vc.with_effects([vfx.CrossFadeIn(eff_fade)])
                built.append(vc)

            merged = concatenate_videoclips(built, method="compose", padding=-eff_fade if eff_fade > 0 else 0.0)
            if merged.duration > target_dur:
                merged = merged.subclipped(0, target_dur)

            final_audio_wav: Optional[Path] = None
            if seg_wavs:
                list_txt = tmp / "concat_tts.txt"
                list_txt.write_text("\n".join(f"file '{w.resolve().as_posix()}'" for w in seg_wavs), encoding="utf-8")
                joined_wav = tmp / "joined.wav"
                subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(list_txt), "-c:a", "pcm_s16le", str(joined_wav)], check=True)
                if bgm_path is not None and bgm_path.exists() and bgm_volume > 0.005:
                    mixed_wav = tmp / "mixed.wav"
                    flt = (
                        f"[0:a]aresample=24000,aformat=channel_layouts=mono[v0];"
                        f"[1:a]aresample=24000,aformat=channel_layouts=mono,volume={float(bgm_volume):.3f}[b0];"
                        f"[v0][b0]amix=inputs=2:duration=first:dropout_transition=2[out]"
                    )
                    subprocess.run(
                        [FFMPEG, "-y", "-v", "error", "-i", str(joined_wav), "-stream_loop", "-1", "-i", str(bgm_path), "-filter_complex", flt, "-map", "[out]", "-c:a", "pcm_s16le", str(mixed_wav)],
                        check=True,
                    )
                    final_audio_wav = mixed_wav
                else:
                    final_audio_wav = joined_wav
            elif bgm_path is not None and bgm_path.exists() and bgm_volume > 0.005:
                bgm_only = tmp / "bgm_only.wav"
                subprocess.run(
                    [FFMPEG, "-y", "-v", "error", "-stream_loop", "-1", "-i", str(bgm_path), "-t", f"{merged.duration:.2f}", "-af", f"volume={float(bgm_volume):.3f}", "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(bgm_only)],
                    check=True,
                )
                final_audio_wav = bgm_only

            if final_audio_wav is not None and final_audio_wav.exists():
                audio_clip = AudioFileClip(str(final_audio_wav))
                a_dur = float(audio_clip.duration or merged.duration)
                if a_dur > 0:
                    if seg_wavs and abs(a_dur - merged.duration) > 0.25 and a_dur <= target_dur * 1.45:
                        merged = merged.with_effects([vfx.MultiplySpeed(merged.duration / a_dur)])
                    f_dur = min(merged.duration, a_dur)
                    final_clip = merged.subclipped(0, f_dur).with_audio(audio_clip.subclipped(0, f_dur))
                else:
                    final_clip = merged
            else:
                final_clip = merged

            out_mp4.parent.mkdir(parents=True, exist_ok=True)
            final_clip.write_videofile(
                str(out_mp4),
                fps=30,
                codec="libx264",
                audio_codec="aac" if final_clip.audio is not None else None,
                audio_bitrate="192k" if final_clip.audio is not None else None,
                preset="veryfast",
                threads=4,
                logger=None,
                ffmpeg_params=["-pix_fmt", "yuv420p", "-movflags", "+faststart"],
            )
            return out_mp4
        finally:
            for obj in (final_clip, audio_clip, *loaded):
                if obj is not None:
                    try:
                        obj.close()
                    except Exception:
                        pass