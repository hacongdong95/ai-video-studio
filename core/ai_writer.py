import json
import re
import requests

from .config import DEFAULT_SYSTEM_PROMPT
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


def generate_ai_affiliate_pack(
    api_key: str,
    product: str,
    highlights: str,
    deal_info: str,
    style: str,
    duration_sec: int = 30,
    model: str = "gemini-2.5-flash",
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
) -> dict:
    """Gọi Gemini REST API tạo trọn gói: lời thoại, hook 3s, tem giá, caption, hashtag, comment seeding."""
    if not api_key or not api_key.strip():
        raise RuntimeError("Chưa cấu hình GEMINI_API_KEY (trong Streamlit Secrets, trang Admin hoặc ô nhập key).")

    word_target = max(45, int(duration_sec * 2.8))
    user_prompt = f"""
Hãy tạo trọn bộ nội dung bán hàng TikTok Affiliate cho sản phẩm sau:
- Tên sản phẩm: {product}
- Điểm nổi bật / công dụng: {highlights or "Chưa cung cấp chi tiết, tự suy luận hợp lý theo sản phẩm"}
- Giá bán / Ưu đãi: {deal_info or "Đang có mã trợ giá tốt trong giỏ hàng"}
- Phong cách nội dung: {style}
- Độ dài lời thoại mục tiêu: khoảng {duration_sec} giây (~{word_target} từ tiếng Việt).

BẮT BUỘC trả về đúng 1 object JSON hợp lệ (không thêm chữ ngoài JSON) gồm các key sau:
{{
  "script": "Lời thoại đọc voiceover tiếng Việt tự nhiên, không emoji, không ngoặc vuông mô tả cảnh, ngắt câu rõ bằng dấu chấm hoặc dấu chấm than.",
  "hook_banner": "Câu tiêu đề giật tít ngắn tối đa 9 từ để hiện 4 giây đầu video.",
  "deal_badge": "Tem giá ngắn tối đa 5 từ, ví dụ: GIẢM 45% • CHỈ 99K",
  "cta_text": "Lời kêu gọi ngắn dưới 6 từ chỉ vào giỏ hàng, ví dụ: BẤM GIỎ HÀNG CHỐT DEAL!",
  "caption": "Caption đăng TikTok ngắn gọn 2-3 dòng kích thích tương tác.",
  "hashtags": "#tiktokshop #review #sanpham ...",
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

    models_to_try = [model] + [m for m in ("gemini-2.5-flash", "gemini-2.0-flash") if m != model]
    last_err = ""

    for m_name in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent?key={api_key.strip()}"
        try:
            resp = requests.post(url, json=payload, timeout=45)
            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates") or []
                if not candidates:
                    last_err = "Gemini không trả về nội dung."
                    continue
                parts = candidates[0].get("content", {}).get("parts", [])
                raw_text = "".join(p.get("text", "") for p in parts)
                parsed = _extract_json(raw_text)
                return {
                    "script": clean_text(parsed.get("script", "")),
                    "hook_banner": str(parsed.get("hook_banner", "")).strip()[:80],
                    "deal_badge": str(parsed.get("deal_badge", "")).strip()[:40],
                    "cta_text": str(parsed.get("cta_text", "BẤM GIỎ HÀNG NGAY!")).strip()[:45],
                    "caption": str(parsed.get("caption", "")).strip(),
                    "hashtags": str(parsed.get("hashtags", "")).strip(),
                    "seeding_comments": parsed.get("seeding_comments") or [],
                    "model_used": m_name,
                }
            else:
                try:
                    err_msg = resp.json().get("error", {}).get("message", resp.text[:250])
                except Exception:
                    err_msg = resp.text[:250]
                last_err = f"HTTP {resp.status_code}: {err_msg}"
                if resp.status_code in (400, 401, 403):
                    break
        except Exception as e:
            last_err = str(e)

    raise RuntimeError(f"Gọi Gemini API thất bại ({last_err})")


def generate_offline_pack(product: str, highlights: str, deal_info: str, style: str) -> dict:
    prod = clean_text(product) or "sản phẩm hot này"
    return {
        "script": generate_affiliate_script(product, highlights, deal_info, style),
        "hook_banner": f"ĐỪNG MUA {prod.upper()[:28]} NẾU CHƯA XEM!",
        "deal_badge": (deal_info.upper()[:26] if deal_info.strip() else "TRỢ GIÁ HÔM NAY"),
        "cta_text": "BẤM GIỎ HÀNG GÓC TRÁI!",
        "caption": f"Review nhanh {prod} dùng thực tế cực ổn áp. Link chính hãng mình gắn sẵn ở giỏ hàng góc trái nhé!",
        "hashtags": "#review #tiktokshop #affiliate #xuhuong #giadung",
        "seeding_comments": [
            f"Mình mới nhận {prod} hôm qua, dùng thích hơn mong đợi thật!",
            "Đang có mã freeship luôn mọi người ơi, chốt nhanh kẻo hết.",
            "Shop giao nhanh, đóng gói chắc chắn, đáng tiền nha.",
        ],
        "model_used": "Template nhanh (không dùng API)",
    }