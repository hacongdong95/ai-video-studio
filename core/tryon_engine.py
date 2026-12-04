import base64
import io
import os
from typing import Optional

import requests
from PIL import Image

FALLBACK_IMAGE_MODELS = [
    "gemini-2.5-flash-image",
    "gemini-2.5-flash-image-preview",
    "gemini-3.1-flash-image-preview",
    "gemini-3-pro-image-preview",
]

SCENE_PRESETS = {
    "Giữ nền gốc (Studio gọn sạch)": "Keep the same clean neutral studio background and soft even lighting as image 1.",
    "Quán cà phê sáng đẹp": "Place the woman in a bright, aesthetic modern Vietnamese cafe with soft natural window light and gently blurred background.",
    "Phòng ngủ tối giản (Reels bán hàng)": "Place the woman in a cozy, bright minimalist bedroom with warm natural daylight, full-length mirror aesthetic, realistic smartphone photo look.",
    "Ngoài phố / Công viên nắng nhẹ": "Place the woman outdoors on a clean sunlit city sidewalk with soft bokeh background and natural daylight.",
    "Showroom thời trang sang trọng": "Place the woman in a bright luxury fashion boutique with soft warm studio lighting and clean blurred racks behind her.",
}

FRAMING_PRESETS = {
    "Bán thân / 3/4 người (Chuẩn nhất cho MC Ảo & Hát nhép)": "Medium 3/4 shot from mid-thigh up, clearly showing her face, upper body, outfit details, and both arms relaxed naturally.",
    "Toàn thân (Chuẩn cho Video Nhảy / Dáng đồ)": "Full-body shot from head to toe, standing naturally facing the camera, showing the complete outfit and footwear.",
}


def resolve_gemini_api_key(st_module=None) -> str:
    env_names = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_KEY")
    for name in env_names:
        val = (os.environ.get(name) or "").strip()
        if val:
            return val

    if st_module is not None:
        for k in ("gemini_api_key", "GEMINI_API_KEY", "api_key", "google_api_key"):
            val = str(st_module.session_state.get(k, "") or "").strip()
            if val.startswith("AIza"):
                return val
        try:
            for name in env_names:
                if name in st_module.secrets and str(st_module.secrets[name]).strip():
                    return str(st_module.secrets[name]).strip()
        except Exception:
            pass

    try:
        from . import config as cfg
        for attr in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "API_KEY"):
            val = str(getattr(cfg, attr, "") or "").strip()
            if val:
                return val
    except Exception:
        pass

    return ""


def _discover_image_models(api_key: str) -> list[str]:
    """Tự động gọi ListModels để lấy đúng các model hỗ trợ tạo ảnh trên API Key hiện tại."""
    found: list[str] = []
    try:
        r = requests.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            headers={"x-goog-api-key": api_key},
            params={"pageSize": 100},
            timeout=15,
        )
        if r.status_code == 200:
            for m in r.json().get("models", []):
                name = str(m.get("name", "")).replace("models/", "")
                methods = m.get("supportedGenerationMethods", []) or []
                if "generateContent" in methods and "image" in name.lower():
                    found.append(name)
    except Exception:
        pass

    # Ưu tiên các model mới và ổn định lên đầu
    ordered: list[str] = []
    for m in FALLBACK_IMAGE_MODELS + found:
        if m not in ordered:
            if not found or m in found:
                ordered.append(m)
    return ordered or FALLBACK_IMAGE_MODELS


def _image_bytes_to_b64_jpeg(raw_bytes: bytes, max_side: int = 1280) -> str:
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _extract_image_bytes(resp_json: dict) -> Optional[bytes]:
    for cand in resp_json.get("candidates", []):
        content = cand.get("content") or {}
        for part in content.get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if isinstance(inline, dict) and inline.get("data"):
                return base64.b64decode(inline["data"])
    return None


def generate_virtual_tryon(
    model_bytes: bytes,
    garment_bytes: bytes,
    api_key: str,
    scene_label: str = "Quán cà phê sáng đẹp",
    framing_label: str = "Bán thân / 3/4 người (Chuẩn nhất cho MC Ảo & Hát nhép)",
    extra_note: str = "",
    aspect_ratio: str = "9:16",
) -> tuple[bytes, str]:
    key = (api_key or "").strip()
    if not key:
        raise RuntimeError("Chưa tìm thấy Gemini API Key. Hãy nhập key vào ô Cấu hình hoặc Streamlit Secrets.")

    b64_model = _image_bytes_to_b64_jpeg(model_bytes)
    b64_garment = _image_bytes_to_b64_jpeg(garment_bytes)

    scene_prompt = SCENE_PRESETS.get(scene_label, SCENE_PRESETS["Quán cà phê sáng đẹp"])
    framing_prompt = FRAMING_PRESETS.get(framing_label, list(FRAMING_PRESETS.values())[0])
    extra = f" Additional styling note: {extra_note.strip()}." if (extra_note or "").strip() else ""

    prompt = (
        "Virtual try-on fashion photography. "
        "Image 1 is the reference model. Preserve 100% of the woman's exact facial identity, facial features, "
        "skin tone, hairstyle, hair color, expression, and body proportions from image 1. "
        "Image 2 is the target outfit/garment. Dress the woman from image 1 in the exact clothing shown in image 2, "
        "faithfully preserving the garment's color, fabric texture, pattern, cut, and fit. "
        f"{framing_prompt} {scene_prompt} "
        "Photorealistic, natural skin texture, sharp focus, authentic smartphone/DSLR photography, no text, no watermark."
        f"{extra}"
    )

    models_to_try = _discover_image_models(key)
    errors: list[str] = []
    headers = {"x-goog-api-key": key, "Content-Type": "application/json"}

    for model_name in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        for use_img_cfg in (True, False):
            gen_cfg = {"responseModalities": ["IMAGE", "TEXT"]}
            if use_img_cfg:
                gen_cfg["imageConfig"] = {"aspectRatio": aspect_ratio}

            payload = {
                "contents": [
                    {
                        "role": "user",
                        "parts": [
                            {"inlineData": {"mimeType": "image/jpeg", "data": b64_model}},
                            {"inlineData": {"mimeType": "image/jpeg", "data": b64_garment}},
                            {"text": prompt},
                        ],
                    }
                ],
                "generationConfig": gen_cfg,
            }

            try:
                resp = requests.post(url, headers=headers, json=payload, timeout=120)
            except Exception as e:
                errors.append(f"{model_name}: lỗi mạng ({e})")
                break

            if resp.status_code == 200:
                img_out = _extract_image_bytes(resp.json())
                if img_out:
                    return img_out, model_name
                errors.append(f"{model_name}: trả về 200 nhưng không có ảnh (có thể bị bộ lọc an toàn chặn).")
                break

            err_msg = resp.text[:260].replace("\n", " ")
            if resp.status_code == 400 and use_img_cfg and "imageConfig" in err_msg:
                continue
            errors.append(f"{model_name} (HTTP {resp.status_code}): {err_msg}")
            break

    raise RuntimeError("Không tạo được ảnh thử đồ:\n- " + "\n- ".join(errors))