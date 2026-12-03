import re


def clean_text(text: str) -> str:
    """Loại bỏ ký tự điều khiển, emoji; giữ dấu câu chuẩn cho TTS."""
    if not text:
        return ""
    text = re.sub(r"[\x00-\x1f\x7f]", " ", text)
    text = re.sub(r"[^\w\s,.;:!?()\-%/'\"…đĐ]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def split_sentences(text: str) -> list[str]:
    """Tách câu theo dấu kết thúc câu, đồng thời chia nhỏ nếu câu quá dài."""
    cleaned = clean_text(text)
    if not cleaned:
        return []
    raw_parts = re.split(r"(?<=[.!?…])\s+", cleaned)
    sentences: list[str] = []
    for part in raw_parts:
        part = part.strip()
        if not part:
            continue
        if len(part) > 180 and ("," in part or ";" in part):
            sub_parts = [s.strip() for s in re.split(r"(?<=[,;])\s+", part) if s.strip()]
            buf = ""
            for sp in sub_parts:
                if len(buf) + len(sp) <= 140:
                    buf = f"{buf} {sp}".strip()
                else:
                    if buf:
                        sentences.append(buf)
                    buf = sp
            if buf:
                sentences.append(buf)
        else:
            sentences.append(part)
    return sentences


def generate_affiliate_script(
    product: str,
    highlights: str = "",
    deal_info: str = "",
    style: str = "Review chân thật",
) -> str:
    """Tạo nhanh kịch bản TikTok Affiliate theo cấu trúc Hook -> Pain -> Demo -> CTA."""
    prod = clean_text(product) or "món đồ này"
    hl = clean_text(highlights)
    deal = clean_text(deal_info)

    hl_line = (
        f"Điểm ăn tiền nhất là {hl}. "
        if hl
        else "Thiết kế gọn gàng, hoàn thiện chắc chắn và cực kỳ dễ dùng mỗi ngày. "
    )
    deal_line = (
        f"Hiện tại đang có ưu đãi {deal}, giá hời hơn hẳn bình thường. "
        if deal
        else "Mức giá hôm nay đang được trợ giá cực tốt trong giỏ hàng. "
    )

    if style == "Săn deal FOMO":
        return (
            f"Dừng lại 3 giây nếu bạn đang tìm mua {prod}! "
            f"Mình thật sự bất ngờ khi cầm trên tay em này. "
            f"{hl_line}"
            f"Dùng thực tế thấy tiết kiệm được khối thời gian và công sức. "
            f"{deal_line}"
            f"Số lượng ưu đãi không còn nhiều, bạn bấm ngay giỏ hàng góc trái màn hình để chốt trước khi hết mã nhé!"
        )

    if style == "Cảnh báo / Đừng mua vội":
        return (
            f"Khoan hãy mua {prod} nếu bạn chưa biết điều này! "
            f"Rất nhiều người mua nhầm hàng kém chất lượng, dùng vài bữa đã hỏng. "
            f"Còn với mẫu {prod} mình đang cầm trên tay, trải nghiệm khác hẳn hoàn toàn. "
            f"{hl_line}"
            f"{deal_line}"
            f"Mình đã gắn sẵn link chính hãng ở giỏ hàng góc trái, bạn bấm vào xem đánh giá thực tế rồi hãy quyết định nhé!"
        )

    return (
        f"Mình đã ước biết tới {prod} sớm hơn! "
        f"Trước đây mỗi lần cần xử lý việc này đều cực kỳ bất tiện và mất thời gian. "
        f"Từ lúc chuyển sang dùng em {prod} này thì mọi thứ nhẹ nhàng hơn hẳn. "
        f"{hl_line}"
        f"{deal_line}"
        f"Ai đang cần thì bấm ngay vào giỏ hàng góc trái màn hình để tham khảo nha!"
    )