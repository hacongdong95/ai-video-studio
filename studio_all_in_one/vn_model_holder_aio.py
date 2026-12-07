import base64
from io import BytesIO
from typing import Optional

import requests
from PIL import Image, ImageDraw

try:
    from rembg import remove as _rembg_remove
except Exception:
    _rembg_remove = None

TREND_MODEL_PROMPTS = {
    "Trend 1 – POV Review Chân Thật (Nắng tự nhiên)": (
        "Candid vertical 9:16 smartphone photo of a charming young Vietnamese woman in her early 20s "
        "with a bright natural smile and neat glossy dark hair, casually holding the exact product from "
        "the reference image in her hand, presenting it naturally toward the camera. Bright natural daylight, "
        "authentic skin texture, realistic hand grip, faithful product shape and details, no text, no watermark."
    ),
    "Trend 2 – Cafe / Lifestyle Sáng Đẹp (Ánh nắng chiều/sáng)": (
        "Aesthetic vertical 9:16 lifestyle photograph of a pretty young Vietnamese woman in her early 20s "
        "wearing a trendy casual outfit, smiling warmly while holding the product from the reference image "
        "naturally in a bright modern space. Soft natural window light, gentle bokeh background, crisp focus "
        "on both her friendly face and the product, photorealistic, no text, no watermark."
    ),
    "Trend 3 – Minimalist / Studio Sạch Đẹp (Bán hàng / Reels)": (
        "Clean vertical 9:16 portrait of a young Vietnamese woman in her early 20s with a fresh cheerful look, "
        "holding the product from the reference image clearly in her hand with natural posture and realistic "
        "lighting. Clean bright minimalist background, sharp focus on product texture and label, high realism, "
        "no text, no watermark."
    ),
}


def cutout_product_bytes(product_bytes: bytes) -> bytes:
    """Tach nen san pham de ghep ro net."""
    if _rembg_remove is not None:
        try:
            res = _rembg_remove(product_bytes)
            if res:
                return res
        except Exception:
            pass
    img = Image.open(BytesIO(product_bytes)).convert("RGBA")
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _compose_fallback_portrait(
    product_bytes: bytes,
    outfit_note: str = "trang phục trẻ trung hiện đại",
    scene_note: str = "ánh sáng tự nhiên sáng đẹp",
    out_size: tuple[int, int] = (720, 1280),
) -> bytes:
    """Anh du phong khi chua co Gemini API key hoac gap loi mang/quota."""
    ow, oh = out_size
    canvas = Image.new("RGB", (ow, oh), (246, 238, 232))
    draw = ImageDraw.Draw(canvas)

    for y in range(oh):
        r = int(248 - 22 * (y / max(1, oh)))
        g = int(236 - 26 * (y / max(1, oh)))
        b = int(226 - 24 * (y / max(1, oh)))
        draw.line([(0, y), (ow, y)], fill=(r, g, b))

    cx = ow // 2
    draw.rounded_rectangle([(cx - 190, int(oh * 0.42)), (cx + 190, int(oh * 0.92))], radius=120, fill=(235, 196, 178))
    draw.ellipse([(cx - 105, int(oh * 0.18)), (cx + 105, int(oh * 0.43))], fill=(252, 224, 206))
    draw.arc([(cx - 125, int(oh * 0.14)), (cx + 125, int(oh * 0.46))], start=165, end=375, fill=(32, 26, 28), width=42)
    draw.rounded_rectangle([(cx - 130, int(oh * 0.25)), (cx - 88, int(oh * 0.62))], radius=22, fill=(32, 26, 28))
    draw.rounded_rectangle([(cx + 88, int(oh * 0.25)), (cx + 130, int(oh * 0.62))], radius=22, fill=(32, 26, 28))

    cut_bytes = cutout_product_bytes(product_bytes)
    prod_img = Image.open(BytesIO(cut_bytes)).convert("RGBA")
    prod_img.thumbnail((int(ow * 0.44), int(oh * 0.30)), Image.Resampling.LANCZOS)
    px = (ow - prod_img.width) // 2
    py = int(oh * 0.48)
    canvas_rgba = canvas.convert("RGBA")
    canvas_rgba.paste(prod_img, (px, py), prod_img)

    info_box = Image.new("RGBA", (ow - 80, 96), (25, 22, 24, 185))
    canvas_rgba.paste(info_box, (40, oh - 136), info_box)
    d2 = ImageDraw.Draw(canvas_rgba)
    d2.text((62, oh - 120), "Mau nu Viet Nam tre trung, xinh xan dang cam san pham", fill=(255, 232, 130, 255))
    d2.text((62, oh - 88), f"{outfit_note} - {scene_note}"[:68], fill=(240, 240, 240, 255))

    out_buf = BytesIO()
    canvas_rgba.convert("RGB").save(out_buf, format="JPEG", quality=92)
    return out_buf.getvalue()


def generate_vn_model_holding_product(
    product_bytes: bytes,
    gemini_api_key: str = "",
    outfit_note: str = "ao so mi / ao thun tre trung, phong cach nang dong",
    scene_note: str = "anh sang tu nhien sang dep, khung doc 9:16",
    pose_note: str = "mim cuoi tuoi tan, tay cam san pham dua ra phia truoc tu nhien",
    aspect_ratio: str = "9:16",
    trend_preset: Optional[str] = None,
) -> tuple[bytes, str]:
    """
    Dung Gemini API de tao anh nguoi mau Viet Nam tre trung, xinh xan cam san pham theo prompt trend.
    """
    cut_bytes = cutout_product_bytes(product_bytes)
    key = (gemini_api_key or "").strip()

    base_trend = TREND_MODEL_PROMPTS.get(
        trend_preset or "",
        (
            "Photorealistic vertical 9:16 portrait of a charming young Vietnamese woman in her early 20s, "
            "pretty natural facial features, bright friendly smile, neat glossy dark hair, "
            "holding the exact product from the reference image naturally in her hand."
        ),
    )

    prompt = (
        f"{base_trend} "
        f"Outfit detail: {outfit_note}. "
        f"Setting & lighting: {scene_note}. "
        f"Pose & expression: {pose_note}. "
        "Keep the product's shape, color, and details faithful to the input image, natural realism, no text."
    )

    size_map = {"9:16": (720, 1280), "3:4": (900, 1200), "1:1": (1024, 1024)}
    out_sz = size_map.get(aspect_ratio, (720, 1280))

    last_err = ""
    if key:
        b64_prod = base64.b64encode(cut_bytes).decode("ascii")
        headers = {"x-goog-api-key": key, "Content-Type": "application/json"}
        for m_name in ("gemini-2.5-flash-image", "gemini-3.1-flash-image-preview"):
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent"
                payload = {
                    "contents": [{
                        "role": "user",
                        "parts": [
                            {"inlineData": {"mimeType": "image/png", "data": b64_prod}},
                            {"text": prompt},
                        ],
                    }],
                    "generationConfig": {
                        "responseModalities": ["IMAGE", "TEXT"],
                        "imageConfig": {"aspectRatio": aspect_ratio},
                    },
                }
                r = requests.post(url, headers=headers, json=payload, timeout=90)
                if r.status_code == 200:
                    for cand in r.json().get("candidates", []):
                        for part in (cand.get("content") or {}).get("parts", []):
                            inline = part.get("inlineData") or part.get("inline_data")
                            if isinstance(inline, dict) and inline.get("data"):
                                return base64.b64decode(inline["data"]), m_name
                last_err = f"{m_name}: HTTP {r.status_code}"
            except Exception as e:
                last_err = str(e)[:120]

    fallback_bytes = _compose_fallback_portrait(
        product_bytes=product_bytes,
        outfit_note=outfit_note,
        scene_note=scene_note,
        out_size=out_sz,
    )
    src_note = f"Fallback ({last_err})" if last_err else "Fallback (chua nhap Gemini API Key)"
    return fallback_bytes, src_note