import json
import os
import re
import unicodedata
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

VN_TZ = timezone(timedelta(hours=7))

VAGUE_NAMES = {
    "san pham hot trend",
    "san pham tien ich",
    "review san pham",
    "san pham gia dung",
    "san pham ban chay",
    "video review",
}


def now_vn(fmt: str = "%d-%m-%Y_%Hh%M") -> str:
    return datetime.now(VN_TZ).strftime(fmt)


def slugify_vn(text: str, max_len: int = 48) -> str:
    s = str(text or "").strip().replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_")
    return s[:max_len].strip("_")


def is_vague_or_code_name(name: str) -> bool:
    s = str(name or "").strip()
    if not s:
        return True
    if re.match(r"^(fbreel|fb_reel|reel|remix|rmx|shopee|sp|video|vid|out|final|clip)[-_0-9a-f]*$", s, re.I):
        return True
    norm = slugify_vn(s, 80).lower().replace("_", " ")
    return norm in VAGUE_NAMES


def get_gemini_api_key() -> str:
    try:
        from studio_all_in_one.admin_config import get_secret
        k = str(get_secret("GEMINI_API_KEY") or "").strip()
        if k:
            return k
    except Exception:
        pass
    for env_k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        v = (os.environ.get(env_k) or "").strip()
        if v:
            return v
    sec = Path(".streamlit/secrets.toml")
    if sec.exists():
        m = re.search(r'GEMINI_API_KEY\s*=\s*["\']([^"\']+)["\']', sec.read_text(encoding="utf-8", errors="ignore"))
        if m:
            return m.group(1).strip()
    return ""


def extract_product_label_and_stem(script_or_sub: str = "", explicit_name: str = "") -> tuple[str, str]:
    # Tra ve (Ten San Pham Co Dau, Ten_File_Slug_DD-MM-YYYY_HHhMM)
    ts_file = now_vn("%d-%m-%Y_%Hh%M")

    exp = str(explicit_name or "").strip()
    if exp and not is_vague_or_code_name(exp):
        slug = slugify_vn(exp) or "Video_San_Pham"
        return exp, f"{slug}_{ts_file}"

    raw_txt = str(script_or_sub or "").strip()
    if len(raw_txt) < 10:
        try:
            import streamlit as st
            chunks = []
            for k, v in st.session_state.items():
                kl = str(k).lower()
                if isinstance(v, str) and len(v.strip()) >= 8 and any(
                    t in kl for t in ("script", "kich_ban", "sub", "srt", "voice", "caption", "title", "hook")
                ):
                    chunks.append(v.strip()[:1200])
                elif isinstance(v, list) and any(t in kl for t in ("script", "sub", "segment", "lines")):
                    for item in v[:20]:
                        if isinstance(item, dict):
                            for dv in item.values():
                                if isinstance(dv, str) and len(dv.strip()) > 4:
                                    chunks.append(dv.strip())
                        elif isinstance(item, str) and len(item.strip()) > 4:
                            chunks.append(item.strip())
            raw_txt = "\n".join(chunks)[:3200]
        except Exception:
            pass

    api_key = get_gemini_api_key()
    if api_key and len(raw_txt) >= 8:
        prompt = (
            "Đọc đoạn kịch bản / phụ đề video review sau và trích xuất DUY NHẤT tên sản phẩm cụ thể bằng tiếng Việt có dấu (3-7 từ, ví dụ: 'Máy hút bụi giường nệm', 'Sáp thơm phòng Nhật Bản'). "
            "Tuyệt đối cấm dùng từ chung chung như 'Sản phẩm hot trend'. Chỉ trả về đúng tên sản phẩm, không giải thích:\n\n"
            f"{raw_txt[:2600]}"
        )
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 40},
        }
        for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=12) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                ans = body["candidates"][0]["content"]["parts"][0]["text"].strip().strip('"\'.')
                if ans and not is_vague_or_code_name(ans):
                    slug = slugify_vn(ans) or "Video_San_Pham"
                    return ans, f"{slug}_{ts_file}"
            except Exception:
                continue

    if raw_txt:
        first_line = re.split(r"[.!?\n]", raw_txt)[0].strip()
        words = [w for w in first_line.split() if len(w) > 1][:5]
        if words:
            label = " ".join(words).capitalize()
            slug = slugify_vn(label) or "Video_San_Pham"
            return label, f"{slug}_{ts_file}"

    return "Video Sản Phẩm", f"Video_San_Pham_{ts_file}"
