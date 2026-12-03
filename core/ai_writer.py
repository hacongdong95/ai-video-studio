import json
import re
import requests

from .config import DEFAULT_SYSTEM_PROMPT, GEMINI_MODELS, RETIRED_GEMINI_MODELS
from .script_gen import clean_text, generate_affiliate_script


def _extract_json(raw: str) -> dict:
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    return json.loads(text)


def _parse_tag_list(raw: str) -> list[str]:
    if not raw:
        return []
    tokens = re.split(r"[\s,;]+", raw.strip())
    out = []
    for tok in tokens:
        t = tok.strip().lstrip("#")
        if t:
            out.append(t)
    return out


def normalize_hashtags(raw_tags: str, brand_tags: str = "", blocked_tags: str = "") -> str:
    """Loại bỏ các hashtag bị chặn và luôn chèn hashtag thương hiệu (không trùng lặp)."""
    blocked_set = {t.lower() for t in _parse_tag_list(blocked_tags)}
    result: list[str] = []
    seen: set[str] = set()

    for tag in _parse_tag_list(brand_tags) + _parse_tag_list(raw_tags):
        key = tag.lower()
        if key in blocked_set or key in seen:
            continue
        seen.add(key)
        result.append(f"#{tag}")
    return " ".join(result)


def _discover_active_flash_models(api_key: str) -> list[str]:
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key.strip()}"
        resp = requests.get(url, timeout=15)
        if resp.status_code != 200:
            return []
        found = []
        for item in resp.json().get("models", []):
            methods = item.get("supportedGenerationMethods") or []
            if "generateContent" not in methods:
                continue
            name = str(item.get("name", "")).replace("models/", "")
            if not name.startswith("gemini-"):
                continue
            if any(bad in name for bad in ("tts", "image", "live", "transcribe", "embedding", "omni", "audio")):
                continue
            if name in RETIRED_GEMINI_MODELS:
                continue
            found.append(name)
        found.sort()
        flash_only = [m for m in found if "flash" in m]
        others = [m for m in found if "flash" not in m]
        return list(reversed(flash_only)) + list(reversed(others))
    except Exception:
        return []


def generate_ai_affiliate_pack(
    api_key: str,
    product: str,
    highlights: str,
    deal_info: str,
    style: str,
    duration_sec: int = 30,
    model: str = "gemini-3.8-flash",
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    brand_hashtags: str = "",
    blocked_hashtags: str = "",
) -> dict:
    if not api_key or not api_key.strip():
        raise RuntimeError("Chưa cấu hình GEMINI_API_KEY (trong Streamlit Secrets, trang Admin hoặc ô nhập key).")

    brand_rule = f"- Bắt buộc bao gồm các hashtag thương hiệu: {brand_hashtags}" if brand_hashtags.strip() else ""
    block_rule = f"- TUYỆT ĐỐI KHÔNG dùng các hashtag/từ khóa sau: {blocked_hashtags}" if blocked_hashtags.strip() else ""

    word_target = max(45, int(duration_sec * 2.8))
    user_prompt = f"""
Hãy tạo trọn bộ nội dung bán hàng TikTok Affiliate cho sản phẩm sau:
- Tên sản phẩm: {product}
- Điểm nổi bật / công dụng: {highlights or "Chưa cung cấp chi tiết, tự suy luận hợp lý theo sản phẩm"}
- Giá bán / Ưu đãi: {deal_info or "Đang có mã trợ giá tốt trong giỏ hàng"}
- Phong cách nội dung: {style}
- Độ dài lời thoại mục tiêu: khoảng {duration_sec} giây (~{word_target} từ tiếng Việt).
{brand_rule}
{block_rule}

BẮT BUỘC trả về đúng 1 object JSON hợp lệ (không thêm chữ ngoài JSON) gồm các key sau:
{{
  "script": "Lời thoại đọc voiceover tiếng Việt tự nhiên, không emoji, không ngoặc vuông mô tả cảnh, ngắt câu rõ bằng dấu chấm hoặc dấu chấm than.",
  "hook_banner": "Câu tiêu đề giật tít ngắn tối đa 9 từ để hiện 4 giây đầu video.",
  "deal_badge": "Tem giá ngắn tối đa 5 từ, ví dụ: GIẢM 45% • CHỈ 99K",
  "cta_text": "Lời kêu gọi ngắn dưới 6 từ chỉ vào giỏ hàng, ví dụ: BẤM GIỎ HÀNG CHỐT DEAL!",
  "caption": "Caption đăng TikTok ngắn gọn 2-3 dòng kích thích tương tác.",
  "hashtags": "#review #xuhuong #sanpham ...",
  "seeding_comments": ["Bình luận mồi 1 hỏi mua/khen", "Bình luận mồi 2 xác nhận chất lượng", "Bình luận mồi 3 chốt đơn"]
}}
""".strip()

    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.85,
            "responseMimeType": "application/json",
        },
    }

    start_model = "gemini-3.8-flash" if model in RETIRED_GEMINI_MODELS else model
    models_to_try = [start_model] + [m for m in GEMINI_MODELS if m != start_model]
    tried: set[str] = set()
    last_err = ""

    def _attempt_list(candidates_list: list[str]):
        nonlocal last_err
        for m_name in candidates_list:
            if m_name in tried:
                continue
            tried.add(m_name)
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent?key={api_key.strip()}"
            try:
                resp = requests.post(url, json=payload, timeout=45)
                if resp.status_code == 200:
                    data = resp.json()
                    cands = data.get("candidates") or []
                    if not cands:
                        last_err = "Gemini không trả về nội dung."
                        continue
                    parts = cands[0].get("content", {}).get("parts", [])
                    raw_text = "".join(p.get("text", "") for p in parts)
                    parsed = _extract_json(raw_text)
                    clean_tags = normalize_hashtags(
                        str(parsed.get("hashtags", "")),
                        brand_tags=brand_hashtags,
                        blocked_tags=blocked_hashtags,
                    )
                    return {
                        "script": clean_text(parsed.get("script", "")),
                        "hook_banner": str(parsed.get("hook_banner", "")).strip()[:80],
                        "deal_badge": str(parsed.get("deal_badge", "")).strip()[:40],
                        "cta_text": str(parsed.get("cta_text", "BẤM GIỎ HÀNG NGAY!")).strip()[:45],
                        "caption": str(parsed.get("caption", "")).strip(),
                        "hashtags": clean_tags,
                        "seeding_comments": parsed.get("seeding_comments") or [],
                        "model_used": m_name,
                    }
                try:
                    err_msg = resp.json().get("error", {}).get("message", resp.text[:250])
                except Exception:
                    err_msg = resp.text[:250]
                last_err = f"HTTP {resp.status_code} ({m_name}): {err_msg}"
                if resp.status_code in (401, 403):
                    return None
            except Exception as e:
                last_err = str(e)
        return None

    res = _attempt_list(models_to_try)
    if res is not None:
        return res

    if "HTTP 401" not in last_err and "HTTP 403" not in last_err:
        discovered = _discover_active_flash_models(api_key)
        res = _attempt_list(discovered[:4])
        if res is not None:
            return res

    raise RuntimeError(f"Gọi Gemini API thất bại ({last_err})")


def generate_offline_pack(
    product: str,
    highlights: str,
    deal_info: str,
    style: str,
    brand_hashtags: str = "",
    blocked_hashtags: str = "",
) -> dict:
    prod = clean_text(product) or "sản phẩm hot này"
    clean_tags = normalize_hashtags(
        "#review #affiliate #xuhuong #giadung",
        brand_tags=brand_hashtags,
        blocked_tags=blocked_hashtags,
    )
    return {
        "script": generate_affiliate_script(product, highlights, deal_info, style),
        "hook_banner": f"ĐỪNG MUA {prod.upper()[:28]} NẾU CHƯA XEM!",
        "deal_badge": (deal_info.upper()[:26] if deal_info.strip() else "TRỢ GIÁ HÔM NAY"),
        "cta_text": "BẤM GIỎ HÀNG GÓC TRÁI!",
        "caption": f"Review nhanh {prod} dùng thực tế cực ổn áp. Link chính hãng mình gắn sẵn ở giỏ hàng góc trái nhé!",
        "hashtags": clean_tags,
        "seeding_comments": [
            f"Mình mới nhận {prod} hôm qua, dùng thích hơn mong đợi thật!",
            "Đang có mã freeship luôn mọi người ơi, chốt nhanh kẻo hết.",
            "Shop giao nhanh, đóng gói chắc chắn, đáng tiền nha.",
        ],
        "model_used": "Template nhanh (không dùng API)",
    }