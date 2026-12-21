from __future__ import annotations

import asyncio
import base64
import concurrent.futures
import csv
import inspect
import io
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.parse
from pathlib import Path
from typing import Any

import requests
import streamlit as st
from PIL import Image, ImageDraw, ImageFont

try:
    import imageio_ffmpeg
except Exception:
    imageio_ffmpeg = None

try:
    from studio_all_in_one import preset_manager as _pm
except Exception:
    _pm = None

try:
    from studio_all_in_one.logo_helper import resolve_default_logo_path as _resolve_logo_helper
except Exception:
    _resolve_logo_helper = None

try:
    from studio_all_in_one.admin_config import get_secret as _ac_get_secret
except Exception:
    _ac_get_secret = None

st.set_page_config(
    page_title="Auto Product Mashup (Shopee Aff)",
    page_icon="🔥",
    layout="wide",
)

ROOT_DIR = Path(__file__).resolve().parent.parent
REMIX_PRESETS_PATH = ROOT_DIR / "remix_presets.json"

_LAST_SEARCH_ERRORS: list[str] = []
_LAST_REJECTED_CANDIDATES: list[str] = []
_LAST_DOWNLOAD_ERRORS: list[str] = []

_STOPWORDS_VI = {
    "review", "chinh", "hang", "shopee", "tiktok", "video", "gia", "re", "tot",
    "mua", "ban", "link", "san", "pham", "hot", "trend", "cua", "cho", "voi",
    "nha", "em", "nay", "nhe", "moi", "nhat", "ve", "la", "co", "khong", "duoc",
    "dung", "thu", "ngay", "qua", "rat", "nhieu", "combo", "set", "loai", "chuan",
    "tu", "den", "va", "hay", "cuc", "sieu", "dep", "ngon", "bo",
}

_DEFAULT_CFG: dict[str, Any] = {
    "burn_sub": True,
    "tts_chk": True,
    "voice_pick": "Hoài My - Nữ miền Nam (Tự nhiên)",
    "speed_pct": 8,
    "pitch_hz": 0,
    "tts_vol": 1.15,
    "bgm_under_voice_vol": 0.14,
    "ai_highlight_cut": True,
    "sub_y_pct": 86,
    "sub_font_size": 32,
    "sub_max_w": 86,
    "sub_stroke_w": 2,
    "sub_text_color": "#FFF59B",
    "sub_stroke_color": "#000000",
    "sub_bg_color": "#0000ff",
    "sub_bg_op": 12,
    "sub_bg_on": True,
    "sub_bg_radius": 16,
    "sub_bold": True,
    "sub_upper": False,
    "sub_shadow": True,
    "words_per_chunk": 5,
    "wm_type": "Cả 2 (Logo góc dưới phải + Chữ chạy)",
    "wm_mode": "Chạy xung quanh viền",
    "wm_text": "GiaDinhSuDo",
    "wm_font_sz": 26,
    "wm_color": "#ff0000",
    "wm_stroke": 3,
    "wm_logo_w": 15,
    "wm_opacity": 35,
    "wm_logo_opacity": 75,
    "wm_margin": 24,
    "wm_logo_pos": "bottom_right",
    "wm_logo_x": 82,
    "wm_logo_y": 84,
    "wm_logo_b64": "",
    "bgm_vol": 0.40,
    "bgm_local_name": "",
    "bgm_mix_mode": "Chỉ nhạc nền (Tắt tiếng gốc cho sạch)",
    "orig_audio_vol": 0.18,
    "channel_slogan": "Theo dõi Gia Đình Su Đô để có thêm nhiều deal hời",
}


# ========================== TIỆN ÍCH CƠ BẢN ==========================

def _get_ffmpeg_exe() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    if imageio_ffmpeg is not None:
        try:
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            pass
    return "ffmpeg"


def _strip_accents(s: str) -> str:
    s = (s or "").replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", s)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _sanitize_for_shopee(text: str) -> str:
    if not text:
        return ""
    banned = [
        r"(?i)\btik\s*tok\b", r"(?i)\bdou\s*yin\b", r"(?i)\bface\s*book\b",
        r"(?i)\bf\s*b\b", r"(?i)\bz\s*a\s*l\s*o\b", r"(?i)\binsta\w*\b",
        r"(?i)\byou\s*tube\b", r"(?i)\blazada\b", r"(?i)\btiki\b",
        r"@[A-Za-z0-9._-]+", r"#\S+", r"https?://\S+",
    ]
    out = text
    for pat in banned:
        out = re.sub(pat, " ", out)
    out = re.sub(r"\s+", " ", out).strip(" -|•,.;:")
    return out


def _get_gemini_key(user_key: str) -> str:
    if user_key and user_key.strip():
        return user_key.strip()
    if _ac_get_secret is not None:
        try:
            for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
                val = _ac_get_secret(k)
                if val:
                    return str(val).strip()
        except Exception:
            pass
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        if os.environ.get(k):
            return os.environ[k].strip()
        try:
            if k in st.secrets:
                return str(st.secrets[k]).strip()
        except Exception:
            pass
    return ""


def _hex_to_rgba(hex_color: str, alpha_0_255: int = 255) -> tuple[int, int, int, int]:
    h = (hex_color or "#FFFFFF").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    try:
        r = int(h[0:2], 16)
        g = int(h[2:4], 16)
        b = int(h[4:6], 16)
    except Exception:
        r, g, b = 255, 255, 255
    return (r, g, b, max(0, min(255, int(alpha_0_255))))


def _load_vietnamese_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        ROOT_DIR / "assets" / "fonts" / ("Roboto-Bold.ttf" if bold else "Roboto-Regular.ttf"),
        ROOT_DIR / "assets" / "fonts" / "BeVietnamPro-Bold.ttf",
        Path("C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/seguisb.ttf"),
        Path("C:/Windows/Fonts/tahoma.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ]
    for p in candidates:
        if p.exists():
            try:
                return ImageFont.truetype(str(p), max(12, int(size)))
            except Exception:
                continue
    return ImageFont.load_default()


# ========================== PRESET, LOGO & BGM HỆ THỐNG ==========================

def _load_all_presets() -> tuple[dict[str, dict[str, Any]], str]:
    presets: dict[str, dict[str, Any]] = {}
    default_name = "Gia Đình Su Đô"
    if _pm is not None:
        try:
            raw = _pm.list_presets() or {}
            if isinstance(raw, dict):
                presets = raw
            dn = _pm.get_default_preset_name()
            if dn:
                default_name = dn
        except Exception:
            pass
    if not presets and REMIX_PRESETS_PATH.exists():
        try:
            jd = json.loads(REMIX_PRESETS_PATH.read_text(encoding="utf-8"))
            if isinstance(jd, dict):
                presets = jd.get("presets") or {}
                default_name = jd.get("default_preset") or default_name
        except Exception:
            pass
    if not presets:
        presets = {default_name: {"owner": "Đông", "data": dict(_DEFAULT_CFG)}}
    if default_name not in presets:
        default_name = next(iter(presets.keys()))
    return presets, default_name


def _get_preset_merged_cfg(preset_name: str) -> dict[str, Any]:
    cfg = dict(_DEFAULT_CFG)
    data: dict[str, Any] | None = None
    if _pm is not None:
        try:
            data = _pm.get_preset_data(preset_name)
        except Exception:
            data = None
    if not data:
        presets, _ = _load_all_presets()
        entry = presets.get(preset_name) or {}
        data = entry.get("data") if isinstance(entry, dict) else None
    if isinstance(data, dict):
        for k, v in data.items():
            if v is not None:
                cfg[k] = v
    return cfg


def _save_preset_cfg(preset_name: str, updated_fields: dict[str, Any], owner: str = "Đông") -> tuple[bool, str]:
    presets, _ = _load_all_presets()
    base_data: dict[str, Any] = {}
    if preset_name in presets and isinstance(presets[preset_name], dict):
        base_data = dict(presets[preset_name].get("data") or {})
        owner = str(presets[preset_name].get("owner") or owner)
    base_data.update(updated_fields)

    if _pm is not None:
        try:
            sig = inspect.signature(_pm.save_preset)
            kwargs: dict[str, Any] = {}
            params = list(sig.parameters.keys())
            if "name" in params:
                kwargs["name"] = preset_name
            if "data" in params:
                kwargs["data"] = base_data
            if "owner" in params:
                kwargs["owner"] = owner
            if "set_default" in params:
                kwargs["set_default"] = True
            _pm.save_preset(**kwargs)
            return True, f"Đã lưu cấu hình vào preset '{preset_name}' (đồng bộ qua preset_manager)."
        except Exception:
            pass

    try:
        store = {"schema_version": 2, "default_preset": preset_name, "presets": {}, "trash": {}}
        if REMIX_PRESETS_PATH.exists():
            try:
                old = json.loads(REMIX_PRESETS_PATH.read_text(encoding="utf-8"))
                if isinstance(old, dict):
                    store.update(old)
            except Exception:
                pass
        store.setdefault("presets", {})
        old_entry = store["presets"].get(preset_name) or {}
        store["presets"][preset_name] = {
            "owner": owner,
            "updated_at": time.strftime("%Y-%m-%d %H:%M"),
            "data": base_data,
            "history": old_entry.get("history") or [],
        }
        store["default_preset"] = preset_name
        REMIX_PRESETS_PATH.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
        return True, f"Đã lưu cấu hình vào '{REMIX_PRESETS_PATH.name}' (preset '{preset_name}')."
    except Exception as e:
        return False, f"Lỗi khi lưu preset: {e}"


def _resolve_logo_bytes(cfg: dict[str, Any], uploaded_bytes: bytes | None = None) -> tuple[bytes | None, str]:
    if uploaded_bytes:
        return uploaded_bytes, "Logo mới tải lên"
    b64 = str(cfg.get("wm_logo_b64") or "").strip()
    if b64:
        try:
            raw = base64.b64decode(b64)
            if len(raw) > 200:
                return raw, "Logo lưu trong Preset"
        except Exception:
            pass
    if _resolve_logo_helper is not None:
        try:
            p_str = _resolve_logo_helper(None)
            if p_str and Path(p_str).exists():
                return Path(p_str).read_bytes(), Path(p_str).name
        except Exception:
            pass
    for cand in (
        ROOT_DIR / "studio_all_in_one" / "brand_logo_sudo_clean.png",
        ROOT_DIR / "studio_all_in_one" / "brand_logo_sudo.png",
        ROOT_DIR / "studio_all_in_one" / "brand_logo_sudo.jpg",
        ROOT_DIR / "assets" / "brand_logo_sudo_clean.png",
    ):
        if cand.exists():
            return cand.read_bytes(), cand.name
    return None, "Chưa có file logo"


def _audio_mime_for_path(p: Path) -> str:
    ext = p.suffix.lower()
    return {
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".m4a": "audio/mp4",
        ".aac": "audio/aac",
        ".ogg": "audio/ogg",
    }.get(ext, "audio/mpeg")


def _list_all_bgms() -> list[Path]:
    exts = {".mp3", ".wav", ".m4a", ".aac", ".ogg"}
    dirs = [
        ROOT_DIR / "assets" / "bgm_drops",
        ROOT_DIR / "studio_all_in_one" / "bgm",
        ROOT_DIR / "bgm",
    ]
    seen: set[str] = set()
    found: list[Path] = []
    for d in dirs:
        if not d.exists():
            continue
        for p in sorted(d.rglob("*")):
            if p.is_file() and p.suffix.lower() in exts and p.stat().st_size > 10_000:
                key = str(p.resolve())
                if key not in seen:
                    seen.add(key)
                    found.append(p)
    return found


# ========================== TÌM & LỌC VIDEO TIKTOK CHUẨN SẢN PHẨM (TỰ XOAY VÒNG TỪ KHÓA) ==========================

_GENERIC_CATEGORY_WORDS = {
    "sua", "hat", "loi", "bot", "kem", "nuoc", "dau", "vien", "uong", "tra",
    "banh", "keo", "noi", "chien", "khong", "may", "ao", "quan", "vay", "giay",
    "dep", "tui", "xach", "son", "phan", "mat", "na", "serum", "toner", "cham",
    "soc", "da", "toc", "be", "me", "bau", "sau", "sinh", "ngu", "coc", "an",
    "dam", "binh", "ta", "bim", "khan", "den", "quat", "gia", "dung", "phu",
    "kien", "bo", "do", "choi", "sach", "ghe", "ban", "tu", "ke", "hop", "chai",
    "lo", "goi", "thung", "chinh", "hang", "mini", "cao", "cap",
    # Mở rộng từ mô tả ngành hàng phổ biến trên Shopee/TikTok để tách chuẩn tên hãng mọi sản phẩm
    "rua", "chong", "nang", "tay", "trang", "duong", "am", "mun", "nam", "tham",
    "nhon", "kho", "nhay", "cam", "hut", "bui", "thong", "minh", "dien", "nhap",
    "khau", "tre", "nguoi", "lon", "giam", "can", "tang", "chieu", "sung", "duong",
    "tieu", "hoa", "nang", "giu", "nhiet", "tai", "nghe", "day", "sac", "phong",
    "nhanh", "sieu", "ben", "cho", "so", "gai", "trai", "nu", "unisex", "form",
    "rong", "dinh", "nha", "bep", "noi", "dia", "trung", "han", "nhat", "my",
    "duc", "uc", "phap", "thai", "lan", "goi", "xa", "tam", "body", "moi", "chan",
    "toan", "than", "khu", "mui", "lan", "nach", "xit", "khoang", "gel", "tinh",
    "chat", "colagen", "collagen", "vitamin", "canxi", "sat", "kem", "huong",
    "vi", "thao", "moc", "tu", "nhien", "huu", "co", "organic", "chong", "tham",
    "inox", "thuy", "nhua", "vai", "cotton", "lua", "jean", "kaki", "len", "ni",
    "ngan", "dai", "mong", "nhe", "em", "diu", "sach", "sau", "ki", "kiem", "soat",
    "lao", "trang", "sang", "min", "mem", "muot", "chac", "khoe", "phong", "ngu",
    "xe", "hoi", "thoai", "may", "ep", "cham", "xay", "sinh", "to", "nau", "com",
    "am", "sieu", "toc", "ban", "ui", "la", "say", "loc", "khi", "nuoc",
}


def _build_keyword_plan(query: str) -> dict[str, Any]:
    q_clean = re.sub(r"\s+", " ", query).strip()
    q_no_acc = _strip_accents(q_clean).lower()
    raw_tokens = [t for t in re.findall(r"[a-z0-9]+", q_no_acc) if len(t) >= 2]

    core: list[str] = []
    for t in raw_tokens:
        if t not in _STOPWORDS_VI and t not in core:
            core.append(t)
    if not core:
        core = list(dict.fromkeys(raw_tokens))

    brand_tokens = [t for t in core if t not in _GENERIC_CATEGORY_WORDS]
    category_tokens = [t for t in core if t in _GENERIC_CATEGORY_WORDS]

    brand_spaced = " ".join(brand_tokens[:3]).strip()
    brand_fused = "".join(brand_tokens[:3]).strip()
    category_phrase = " ".join(category_tokens[:3]).strip()

    full_fused = q_no_acc
    if brand_spaced and brand_fused and brand_spaced != brand_fused:
        full_fused = re.sub(re.escape(brand_spaced), brand_fused, full_fused).strip()

    # Các từ khóa biến thể tìm ĐÚNG SẢN PHẨM / THƯƠNG HIỆU (không mở rộng sang video sai hãng)
    primary_queries: list[str] = []
    candidates_q = [q_clean, full_fused]
    if category_phrase and brand_spaced:
        candidates_q.append(f"{category_phrase} {brand_spaced}")
    if category_phrase and brand_fused and brand_fused != brand_spaced:
        candidates_q.append(f"{category_phrase} {brand_fused}")
    candidates_q += [brand_spaced, brand_fused]
    if brand_fused and len(brand_fused) >= 4:
        candidates_q.append(f"review {brand_fused}")
    if brand_spaced and brand_spaced != brand_fused and len(brand_spaced) >= 4:
        candidates_q.append(f"review {brand_spaced}")
    # Thêm biến thể ghép 2 từ đầu của loại sản phẩm + tên hãng (VD: "sua hat cari mum", "sua rua mat cerave")
    if len(category_tokens) >= 2 and brand_spaced:
        candidates_q.append(f"{' '.join(category_tokens[:2])} {brand_spaced}")

    for qv in candidates_q:
        qv = re.sub(r"\s+", " ", qv).strip()
        if qv and len(qv) >= 3 and qv.lower() not in [x.lower() for x in primary_queries]:
            primary_queries.append(qv)

    discover_slugs: list[str] = []
    for src in (q_no_acc, full_fused, f"{category_phrase} {brand_spaced}".strip(), brand_spaced, brand_fused):
        slug = re.sub(r"[^a-z0-9]+", "-", src).strip("-")
        if slug and len(slug) >= 3 and slug not in discover_slugs:
            discover_slugs.append(slug)

    tag_slugs: list[str] = []
    for src in (brand_fused, "".join(category_tokens[:2]) + brand_fused, "".join(core)):
        ts = re.sub(r"[^a-z0-9]", "", src)
        if ts and 3 <= len(ts) <= 35 and ts not in tag_slugs:
            tag_slugs.append(ts)

    return {
        "q_clean": q_clean,
        "q_no_acc": q_no_acc,
        "core": core,
        "brand_tokens": brand_tokens,
        "brand_spaced": brand_spaced,
        "brand_fused": brand_fused,
        "category_tokens": category_tokens,
        "category_phrase": category_phrase,
        "primary_queries": primary_queries[:7],
        "expand_queries": [],
        "discover_slugs": discover_slugs[:5],
        "tag_slugs": tag_slugs[:4],
    }


def _score_product_match(plan: dict[str, Any], real_text: str, author: str = "") -> tuple[float, str]:
    """Lọc CHÍNH XÁC 100% theo sản phẩm trên CAPTION/TIÊU ĐỀ THẬT (tuyệt đối không trộn video sai hãng)."""
    if not (real_text or "").strip():
        return 0.0, ""

    core = plan["core"]
    brand_tokens = plan["brand_tokens"]
    brand_spaced = plan["brand_spaced"]
    brand_fused = plan["brand_fused"]
    cat_tokens = plan["category_tokens"]

    hay_norm = _strip_accents(f"{real_text} {author}").lower()
    hay_compact = re.sub(r"[^a-z0-9]", "", hay_norm)
    hay_words = set(re.findall(r"[a-z0-9]+", hay_norm))
    if not hay_compact:
        return 0.0, ""

    matched_core = sum(1 for t in core if (t in hay_words or (len(t) >= 3 and t in hay_compact)))
    matched_cat = sum(1 for t in cat_tokens if (t in hay_words or (len(t) >= 3 and t in hay_compact)))
    ratio_core = matched_core / max(1, len(core))

    if brand_tokens:
        brand_exact_hit = bool(
            (brand_fused and len(brand_fused) >= 4 and brand_fused in hay_compact)
            or (brand_spaced and len(brand_spaced) >= 4 and brand_spaced in hay_norm)
        )
        matched_brand = sum(1 for t in brand_tokens if (t in hay_words or (len(t) >= 4 and t in hay_compact)))
        all_brand_hit = (matched_brand == len(brand_tokens))
        long_brand_hit = len(brand_tokens) >= 3 and matched_brand >= len(brand_tokens) - 1

        if brand_exact_hit or all_brand_hit or long_brand_hit:
            return round(min(1.0, 0.78 + 0.22 * ratio_core), 3), "exact"

        # Nếu tên sản phẩm kèm mã model có số (VD: 'lock ejf351', 'kalite q10'):
        # cho phép khớp đúng tên hãng chính + từ khóa ngành hàng (điểm thấp hơn để ưu tiên đúng mã model trước)
        non_digit_brands = [t for t in brand_tokens if not any(ch.isdigit() for ch in t)]
        has_digit_model = len(non_digit_brands) < len(brand_tokens)
        if has_digit_model and non_digit_brands:
            nd_matched = sum(1 for t in non_digit_brands if (t in hay_words or (len(t) >= 4 and t in hay_compact)))
            if nd_matched == len(non_digit_brands) and (matched_cat >= 1 or not cat_tokens):
                return round(0.70 + 0.12 * ratio_core, 3), "exact"

        return 0.0, ""

    # Sản phẩm không có tên hãng riêng (VD: "nồi chiên không dầu")
    needed = len(core) if len(core) <= 3 else max(3, math.ceil(len(core) * 0.75))
    if matched_core >= needed:
        return round(0.70 + 0.30 * ratio_core, 3), "exact"
    return 0.0, ""


def _decode_redirect_url(href: str) -> str:
    if not href:
        return ""
    if "bing.com/ck/a" in href:
        try:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
            u_val = (qs.get("u") or [""])[0]
            if u_val.startswith("a1"):
                b64 = u_val[2:]
                b64 += "=" * (-len(b64) % 4)
                return base64.urlsafe_b64decode(b64).decode("utf-8", errors="ignore")
        except Exception:
            pass
    if "search.yahoo.com" in href and "/RU=" in href:
        m = re.search(r"/RU=([^/]+)/R[KT]=", href)
        if m:
            try:
                return urllib.parse.unquote(m.group(1))
            except Exception:
                pass
    return href


def _normalize_tiktok_video_url(url: str) -> str:
    if not url:
        return ""
    url = _decode_redirect_url(url)
    try:
        url = urllib.parse.unquote(url)
    except Exception:
        pass
    m = re.search(r"https?://(?:www\.|m\.)?tiktok\.com/@[A-Za-z0-9._-]+/video/\d{15,}", url)
    if not m:
        return ""
    return m.group(0).replace("://m.tiktok.com", "://www.tiktok.com").split("?")[0].rstrip("/")


def _normalize_tiktok_seed_page(url: str) -> str:
    if not url:
        return ""
    url = _decode_redirect_url(url)
    try:
        url = urllib.parse.unquote(url)
    except Exception:
        pass
    m = re.search(r"https?://(?:www\.|m\.)?tiktok\.com/(?:discover|tag)/[A-Za-z0-9._%-]+", url)
    if m:
        return m.group(0).replace("://m.tiktok.com", "://www.tiktok.com").split("?")[0].rstrip("/")
    return ""


def _http_req_chrome(
    method: str,
    url: str,
    params: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    extra_headers: dict[str, str] | None = None,
    timeout: int = 18,
) -> tuple[int, str]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8",
    }
    if extra_headers:
        headers.update(extra_headers)
    try:
        import primp
        for imp in ("chrome_131", "chrome_128", "chrome_120"):
            try:
                client = primp.Client(impersonate=imp, timeout=timeout)
                if method.upper() == "POST":
                    r = client.post(url, params=params, data=data, headers=headers)
                else:
                    r = client.get(url, params=params, headers=headers)
                return int(getattr(r, "status_code", 0)), str(getattr(r, "text", ""))
            except Exception:
                continue
    except Exception:
        pass
    if method.upper() == "POST":
        r = requests.post(url, params=params, data=data, headers=headers, timeout=timeout)
    else:
        r = requests.get(url, params=params, headers=headers, timeout=timeout)
    return r.status_code, r.text


def _http_get_chrome(url: str, params: dict[str, Any] | None = None, timeout: int = 18) -> tuple[int, str]:
    return _http_req_chrome("GET", url, params=params, timeout=timeout)


def _extract_videos_from_tiktok_html(html_text: str) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    seen: set[str] = set()
    if not html_text:
        return found

    def _walk(obj: Any) -> None:
        if isinstance(obj, dict):
            vid_id = obj.get("id")
            desc = obj.get("desc")
            author = obj.get("author")
            if isinstance(vid_id, str) and vid_id.isdigit() and len(vid_id) >= 15 and isinstance(desc, str) and desc.strip():
                uid = ""
                nick = ""
                if isinstance(author, dict):
                    uid = str(author.get("uniqueId") or author.get("unique_id") or "")
                    nick = str(author.get("nickname") or uid)
                elif isinstance(author, str):
                    uid = author
                    nick = author
                if uid:
                    u = f"https://www.tiktok.com/@{uid}/video/{vid_id}"
                    if u not in seen:
                        seen.add(u)
                        found.append({"url": u, "title": desc.strip(), "author": nick.strip()})
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    _walk(v)
        elif isinstance(obj, list):
            for el in obj:
                if isinstance(el, (dict, list)):
                    _walk(el)

    for script_id in ("__UNIVERSAL_DATA_FOR_REHYDRATION__", "SIGI_STATE"):
        m = re.search(rf'<script[^>]*id="{script_id}"[^>]*>(.*?)</script>', html_text, re.S)
        if m:
            try:
                _walk(json.loads(m.group(1)))
            except Exception:
                pass
    return found


def _fetch_tiktok_oembed(url: str) -> tuple[str, str]:
    try:
        r = requests.get(
            "https://www.tiktok.com/oembed",
            params={"url": url},
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0"},
            timeout=9,
        )
        if r.status_code == 200:
            jd = r.json()
            return str(jd.get("title") or "").strip(), str(jd.get("author_name") or "").strip()
    except Exception:
        pass
    return "", ""


def _fetch_tiktok_meta_ytdlp(url: str) -> tuple[str, str]:
    try:
        proc = subprocess.run(
            [
                sys.executable, "-m", "yt_dlp",
                "--skip-download", "--no-warnings", "--no-playlist",
                "--print", "%(description).200s ||| %(title).200s ||| %(uploader)s",
                url,
            ],
            capture_output=True, text=True, timeout=14,
        )
        lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if "|||" in ln]
        if lines:
            parts = [p.strip() for p in lines[0].split("|||")]
            desc = parts[0] if parts[0] and parts[0] != "NA" else ""
            title = parts[1] if len(parts) > 1 and parts[1] != "NA" else ""
            uploader = parts[2] if len(parts) > 2 and parts[2] != "NA" else ""
            return (desc or title).strip(), uploader
    except Exception:
        pass
    return "", ""


def _search_tiktok_videos(query: str, max_results: int = 8, auto_expand: bool = True) -> list[dict[str, Any]]:
    """
    Tìm ĐỦ số lượng video TikTok ĐÚNG SẢN PHẨM (chỉ dừng khi số video ĐÃ XÁC THỰC đủ max_results,
    tuyệt đối không dừng sớm vì số ứng viên thô/rác).
    """
    _LAST_SEARCH_ERRORS.clear()
    _LAST_REJECTED_CANDIDATES.clear()

    plan = _build_keyword_plan(query)
    candidates: dict[str, dict[str, Any]] = {}
    verified_exact: dict[str, dict[str, Any]] = {}
    checked_urls: set[str] = set()
    seed_pages: list[str] = []
    ytdlp_checks = 0

    def _add_seed_page(page_url: str) -> None:
        su = _normalize_tiktok_seed_page(page_url)
        if su and su not in seed_pages and len(seed_pages) < 10:
            seed_pages.append(su)

    def _add_candidate(
        source: str,
        url: str,
        real_caption: str = "",
        search_snippet: str = "",
        author: str = "",
        direct_mp4: str = "",
        duration: int = 0,
    ) -> None:
        u = _normalize_tiktok_video_url(url)
        if not u:
            _add_seed_page(url)
            return
        if u not in candidates:
            candidates[u] = {
                "url": u,
                "source": source,
                "real_caption": (real_caption or "").strip(),
                "search_snippet": (search_snippet or "").strip(),
                "author": (author or "").strip(),
                "direct_mp4": direct_mp4,
                "duration": duration,
            }
        else:
            if real_caption and not candidates[u]["real_caption"]:
                candidates[u]["real_caption"] = real_caption.strip()
                checked_urls.discard(u)
            if search_snippet and not candidates[u]["search_snippet"]:
                candidates[u]["search_snippet"] = search_snippet.strip()
            if author and not candidates[u]["author"]:
                candidates[u]["author"] = author.strip()
            if direct_mp4 and not candidates[u]["direct_mp4"]:
                candidates[u]["direct_mp4"] = direct_mp4
                if u in verified_exact:
                    verified_exact[u]["direct_mp4"] = direct_mp4

    def _verify_unchecked() -> list[dict[str, Any]]:
        nonlocal ytdlp_checks
        for u, item in list(candidates.items()):
            if u in checked_urls:
                continue
            checked_urls.add(u)
            real_cap = item.get("real_caption", "")
            author = item.get("author", "")
            if not real_cap:
                oe_title, oe_author = _fetch_tiktok_oembed(u)
                if oe_title:
                    real_cap = oe_title
                    item["real_caption"] = oe_title
                if oe_author:
                    author = oe_author
                    item["author"] = oe_author
            if not real_cap and ytdlp_checks < 10:
                ytdlp_checks += 1
                yd_title, yd_author = _fetch_tiktok_meta_ytdlp(u)
                if yd_title:
                    real_cap = yd_title
                    item["real_caption"] = yd_title
                if yd_author and not author:
                    author = yd_author
                    item["author"] = yd_author

            text_to_check = real_cap if real_cap else item.get("search_snippet", "")
            score, tier = _score_product_match(plan, real_text=text_to_check, author=author)
            if score > 0.0 and tier == "exact":
                enriched = dict(item)
                enriched["title"] = (real_cap or item.get("search_snippet") or "")[:160]
                enriched["score"] = score
                enriched["match_tier"] = "exact"
                verified_exact[u] = enriched
            else:
                if len(_LAST_REJECTED_CANDIDATES) < 25:
                    msg = f"[LOẠI - {item.get('source')}] {u} | Caption: {(real_cap or item.get('search_snippet') or '(trống)')[:90]}"
                    if msg not in _LAST_REJECTED_CANDIDATES:
                        _LAST_REJECTED_CANDIDATES.append(msg)

        res = list(verified_exact.values())
        res.sort(key=lambda x: (x["score"], 1 if x.get("direct_mp4") else 0), reverse=True)
        return res

    def _run_tikwm(kw_list: list[str]) -> None:
        req_count = 0
        for kw in kw_list:
            if len(_verify_unchecked()) >= max_results:
                break
            for sort_t, cur_val in (("0", "0"), ("0", "30"), ("1", "0")):
                if len(_verify_unchecked()) >= max_results:
                    break
                if req_count > 0:
                    time.sleep(1.15)
                req_count += 1
                try:
                    st_code, body = _http_req_chrome(
                        "POST",
                        "https://www.tikwm.com/api/feed/search",
                        data={"keywords": kw, "count": "30", "cursor": cur_val, "publish_time": "0", "sort_type": sort_t},
                        extra_headers={
                            "Referer": "https://www.tikwm.com/",
                            "Origin": "https://www.tikwm.com",
                            "X-Requested-With": "XMLHttpRequest",
                        },
                        timeout=18,
                    )
                    if st_code != 200 or not body.strip().startswith("{"):
                        st_code, body = _http_get_chrome(
                            "https://www.tikwm.com/api/feed/search",
                            params={"keywords": kw, "count": "30", "cursor": cur_val},
                            timeout=18,
                        )
                    if st_code == 200 and body.strip().startswith("{"):
                        jd = json.loads(body)
                        if jd.get("code") != 0:
                            _LAST_SEARCH_ERRORS.append(f"TikWM ({kw}): {jd.get('msg')}")
                            break
                        vids = ((jd or {}).get("data") or {}).get("videos") or []
                        if not vids:
                            break
                        for v in vids:
                            vid_id = str(v.get("video_id") or v.get("aweme_id") or "")
                            uid = str(((v.get("author") or {}).get("unique_id")) or "")
                            cap = str(v.get("title") or "").strip()
                            nick = str(((v.get("author") or {}).get("nickname")) or uid)
                            play_u = str(v.get("play") or "")
                            if play_u.startswith("/"):
                                play_u = "https://www.tikwm.com" + play_u
                            if vid_id and uid:
                                u_full = f"https://www.tiktok.com/@{uid}/video/{vid_id}"
                                # Chấm điểm ngay trên caption thật từ TikWM để rác không làm nghẽn bộ đệm
                                sc_pre, tr_pre = _score_product_match(plan, real_text=cap, author=nick)
                                if sc_pre > 0.0 and tr_pre == "exact":
                                    _add_candidate(
                                        "tikwm", u_full, real_caption=cap, author=nick,
                                        direct_mp4=play_u, duration=int(v.get("duration") or 0),
                                    )
                                elif len(_LAST_REJECTED_CANDIDATES) < 20:
                                    _LAST_REJECTED_CANDIDATES.append(f"[LOẠI - tikwm] {u_full} | Caption: {cap[:85]}")
                        if len(vids) < 12 and sort_t == "0":
                            break
                    else:
                        _LAST_SEARCH_ERRORS.append(f"TikWM HTTP {st_code} ({kw})")
                        break
                except Exception as _e:
                    _LAST_SEARCH_ERRORS.append(f"TikWM ({kw}): {_e}")
                    break

    def _run_yahoo(kw_list: list[str]) -> None:
        for kw in kw_list:
            if len(_verify_unchecked()) >= max_results:
                break
            for yq in (f"site:tiktok.com {kw}", f"tiktok.com/@ {kw}"):
                if len(_verify_unchecked()) >= max_results:
                    break
                try:
                    st_code, body = _http_get_chrome("https://vn.search.yahoo.com/search", params={"p": yq, "n": "20"}, timeout=16)
                    if st_code == 200 and body:
                        import lxml.html as _lh
                        tree = _lh.fromstring(body)
                        for box in tree.xpath("//div[contains(@class,'algo')]"):
                            links = box.xpath(".//h3//a[@href] | .//a[@href]")
                            snip = " ".join(box.xpath(".//p//text()")).strip()
                            for a in links:
                                raw_href = str(a.get("href") or "")
                                anchor_txt = " ".join(a.xpath(".//text()")).strip()
                                u_vid = _normalize_tiktok_video_url(raw_href)
                                if u_vid:
                                    _add_candidate("yahoo", u_vid, search_snippet=f"{anchor_txt} {snip}".strip())
                                    break
                                u_seed = _normalize_tiktok_seed_page(raw_href)
                                if u_seed:
                                    _add_seed_page(u_seed)
                                    break
                except Exception as _ey:
                    _LAST_SEARCH_ERRORS.append(f"Yahoo ({yq}): {_ey}")

    def _run_ddgs(kw_list: list[str]) -> None:
        DDGS_cls = None
        try:
            from ddgs import DDGS as DDGS_cls
        except Exception:
            try:
                from duckduckgo_search import DDGS as DDGS_cls
            except Exception as _e:
                _LAST_SEARCH_ERRORS.append(f"DDGS import: {_e}")
                return
        try:
            with DDGS_cls() as ddgs:
                for kw in kw_list:
                    if len(_verify_unchecked()) >= max_results:
                        break
                    for dq in (f"site:tiktok.com {kw}", f"tiktok {kw}"):
                        if len(_verify_unchecked()) >= max_results:
                            break
                        try:
                            for item in (ddgs.text(dq, region="vn-vi", max_results=15) or []):
                                href = str(item.get("href") or item.get("url") or "")
                                u_vid = _normalize_tiktok_video_url(href)
                                if u_vid:
                                    _add_candidate("ddgs", u_vid, search_snippet=f"{item.get('title', '')} {item.get('body', '')}")
                                else:
                                    _add_seed_page(href)
                        except Exception as _edt:
                            _LAST_SEARCH_ERRORS.append(f"DDGS text ({dq}): {_edt}")
                        try:
                            for item in (ddgs.videos(dq, region="vn-vi", max_results=12) or []):
                                blob = str(item.get("content") or item.get("embed_url") or item.get("url") or "")
                                u_vid = _normalize_tiktok_video_url(blob)
                                if u_vid:
                                    _add_candidate("ddgs", u_vid, search_snippet=str(item.get("title") or ""))
                        except Exception as _edv:
                            _LAST_SEARCH_ERRORS.append(f"DDGS videos ({dq}): {_edv}")
        except Exception as _e_ddgs:
            _LAST_SEARCH_ERRORS.append(f"DDGS init: {_e_ddgs}")

    def _run_bing(kw_list: list[str]) -> None:
        for kw in kw_list:
            if len(_verify_unchecked()) >= max_results:
                break
            for bq in (f"site:tiktok.com {kw}", f"tiktok.com/@ {kw}"):
                if len(_verify_unchecked()) >= max_results:
                    break
                try:
                    st_code, body = _http_get_chrome(
                        "https://www.bing.com/search",
                        params={"q": bq, "count": "25", "setlang": "vi", "cc": "VN"},
                        timeout=16,
                    )
                    if st_code == 200 and body:
                        import lxml.html as _lh
                        tree = _lh.fromstring(body)
                        for li in tree.xpath("//li[contains(@class,'b_algo')]"):
                            links = li.xpath(".//h2//a[@href]") or li.xpath(".//a[@href]")
                            snip = " ".join(li.xpath(".//p//text()")).strip()
                            for a in links:
                                raw_href = str(a.get("href") or "")
                                anchor_txt = " ".join(a.xpath(".//text()")).strip()
                                u_vid = _normalize_tiktok_video_url(raw_href)
                                if u_vid:
                                    _add_candidate("bing", u_vid, search_snippet=f"{anchor_txt} {snip}".strip())
                                    break
                                u_seed = _normalize_tiktok_seed_page(raw_href)
                                if u_seed:
                                    _add_seed_page(u_seed)
                                    break
                except Exception as _eb:
                    _LAST_SEARCH_ERRORS.append(f"Bing ({bq}): {_eb}")

    def _harvest_seed_pages() -> None:
        for sl in plan["discover_slugs"]:
            _add_seed_page(f"https://www.tiktok.com/discover/{sl}")
        for ts in plan["tag_slugs"]:
            _add_seed_page(f"https://www.tiktok.com/tag/{ts}")
        for page_u in seed_pages[:7]:
            if len(_verify_unchecked()) >= max_results:
                break
            try:
                st_code, body = _http_get_chrome(page_u, timeout=14)
                if st_code == 200 and body:
                    for it in _extract_videos_from_tiktok_html(body):
                        _add_candidate("tiktok_page", it["url"], real_caption=it.get("title", ""), author=it.get("author", ""))
            except Exception as _es:
                _LAST_SEARCH_ERRORS.append(f"TikTok page ({page_u[:50]}): {_es}")

    # CHỈ DỪNG KHI SỐ VIDEO ĐÃ XÁC THỰC KHỚP SẢN PHẨM ĐỦ max_results
    _run_tikwm(plan["primary_queries"][:6])
    exact_found = _verify_unchecked()
    if len(exact_found) >= max_results:
        return exact_found[:max_results]

    _run_yahoo(plan["primary_queries"][:4])
    exact_found = _verify_unchecked()
    if len(exact_found) >= max_results:
        return exact_found[:max_results]

    _run_ddgs(plan["primary_queries"][:4])
    exact_found = _verify_unchecked()
    if len(exact_found) >= max_results:
        return exact_found[:max_results]

    _run_bing(plan["primary_queries"][:4])
    exact_found = _verify_unchecked()
    if len(exact_found) >= max_results:
        return exact_found[:max_results]

    _harvest_seed_pages()
    exact_found = _verify_unchecked()
    if len(exact_found) >= max_results:
        return exact_found[:max_results]

    # Dự phòng Playwright nếu cả 5 nguồn trên vẫn chưa đủ số video xác thực
    try:
        from playwright.sync_api import sync_playwright
        launch_kwargs: dict[str, Any] = {
            "headless": True,
            "args": ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
        }
        for sys_chrome in ("/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome"):
            if Path(sys_chrome).exists():
                launch_kwargs["executable_path"] = sys_chrome
                break
        with sync_playwright() as p:
            browser = p.chromium.launch(**launch_kwargs)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                locale="vi-VN",
            )
            page = context.new_page()
            for q_pw in plan["primary_queries"][:3]:
                if len(_verify_unchecked()) >= max_results:
                    break
                try:
                    page.goto(
                        f"https://www.bing.com/search?q={urllib.parse.quote('site:tiktok.com ' + q_pw)}&setlang=vi",
                        wait_until="domcontentloaded",
                        timeout=22000,
                    )
                    page.wait_for_timeout(2000)
                    rows = page.eval_on_selector_all(
                        "li.b_algo",
                        "els => els.map(li => { const a = li.querySelector('h2 a') || li.querySelector('a'); const p = li.querySelector('p'); return {href: a ? a.href : '', text: ((a ? a.innerText : '') + ' ' + (p ? p.innerText : '')).trim()}; })",
                    )
                    for r_it in rows:
                        u_vid = _normalize_tiktok_video_url(str(r_it.get("href") or ""))
                        if u_vid:
                            _add_candidate("playwright", u_vid, search_snippet=str(r_it.get("text") or ""))
                except Exception:
                    continue
            for t_u in (
                f"https://www.tiktok.com/discover/{plan['discover_slugs'][0]}" if plan["discover_slugs"] else "",
                f"https://www.tiktok.com/search/video?q={urllib.parse.quote(plan['primary_queries'][0])}",
            ):
                if not t_u or len(_verify_unchecked()) >= max_results:
                    break
                try:
                    page.goto(t_u, wait_until="domcontentloaded", timeout=25000)
                    page.wait_for_timeout(4000)
                    for it in _extract_videos_from_tiktok_html(page.content()):
                        _add_candidate("playwright", it["url"], real_caption=it.get("title", ""), author=it.get("author", ""))
                except Exception:
                    continue
            browser.close()
        exact_found = _verify_unchecked()
    except Exception as _e_pw:
        _LAST_SEARCH_ERRORS.append(f"Playwright: {_e_pw}")

    return exact_found[:max_results]


def _is_valid_video_file(path: Path) -> bool:
    """Xác thực file tải về đúng là video có luồng hình hợp lệ (loại trang HTML/JSON lỗi hoặc file hỏng)."""
    try:
        if not path.exists() or path.stat().st_size < 30_000:
            return False
        head = path.read_bytes()[:64].lstrip().lower()
        if head.startswith((b"<html", b"<!doc", b"{", b"[", b"<?xml")):
            return False
        proc = subprocess.run(
            [_get_ffmpeg_exe(), "-i", str(path)],
            capture_output=True, text=True, timeout=15,
        )
        stderr = proc.stderr or ""
        return ("Video:" in stderr) and ("Invalid data found" not in stderr)
    except Exception:
        return False


def _download_video(item: dict[str, Any], out_path: Path) -> bool:
    url = str(item.get("url") or "")
    direct_mp4 = str(item.get("direct_mp4") or "")

    def _save_direct_mp4(mp4_url: str) -> bool:
        if not mp4_url:
            return False
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            }
            if "tikwm.com" in mp4_url:
                headers["Referer"] = "https://www.tikwm.com/"
            if out_path.exists():
                out_path.unlink(missing_ok=True)
            with requests.get(mp4_url, stream=True, headers=headers, timeout=45) as r:
                ct = (r.headers.get("content-type") or "").lower()
                if r.status_code == 200 and not ct.startswith(("text/html", "application/json")):
                    with open(out_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1024 * 256):
                            if chunk:
                                f.write(chunk)
                    if _is_valid_video_file(out_path):
                        return True
            if out_path.exists():
                out_path.unlink(missing_ok=True)
        except Exception as _ed:
            _LAST_DOWNLOAD_ERRORS.append(f"Direct MP4 ({mp4_url[:50]}): {_ed}")
            if out_path.exists():
                out_path.unlink(missing_ok=True)
        return False

    # 1. Ưu tiên link MP4 không logo từ TikWM Search (chỉ chấp nhận nếu là video hợp lệ)
    if direct_mp4 and _save_direct_mp4(direct_mp4):
        return True

    # 2. Tải qua yt-dlp
    err_yt = ""
    if url:
        cookies_file = ROOT_DIR / "cookies.txt"
        c_args = ["--cookies", str(cookies_file)] if (cookies_file.exists() and cookies_file.stat().st_size > 100) else []
        try:
            if out_path.exists():
                out_path.unlink(missing_ok=True)
            cmd = [
                sys.executable, "-m", "yt_dlp",
                *c_args,
                "--force-ipv4",
                "-f", "b[ext=mp4]/bv*[ext=mp4]+ba[ext=m4a]/b",
                "--merge-output-format", "mp4",
                "--no-playlist",
                "--no-warnings",
                "-o", str(out_path),
                url,
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            if _is_valid_video_file(out_path):
                return True
            if out_path.exists():
                out_path.unlink(missing_ok=True)
            err_yt = (proc.stderr or proc.stdout or "File tải về không hợp lệ").strip()[:250]
        except Exception as _e_dl:
            err_yt = str(_e_dl)

    # 3. Dự phòng TikWM API (thử lần lượt hdplay -> play -> wmplay)
    if url:
        try:
            st_code, body = _http_get_chrome("https://www.tikwm.com/api/", params={"url": url}, timeout=20)
            if st_code == 200 and body.strip().startswith("{"):
                jd = json.loads(body)
                data_obj = (jd or {}).get("data") or {}
                for key in ("play", "hdplay", "wmplay"):
                    play_u = str(data_obj.get(key) or "")
                    if not play_u:
                        continue
                    if play_u.startswith("/"):
                        play_u = "https://www.tikwm.com" + play_u
                    if _save_direct_mp4(play_u):
                        return True
        except Exception as _e_tw:
            err_yt = f"{err_yt} | tikwm: {_e_tw}"

    _LAST_DOWNLOAD_ERRORS.append(f"{url[:60]}: {err_yt}")
    return False


# ========================== RENDER SUB / WATERMARK / LOGO CHUẨN PRESET ==========================

def _get_duration(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        try:
            proc = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                capture_output=True, text=True, timeout=15,
            )
            val = float(proc.stdout.strip())
            if val > 0:
                return val
        except Exception:
            pass
    try:
        proc = subprocess.run([_get_ffmpeg_exe(), "-i", str(path)], capture_output=True, text=True, timeout=15)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 10.0


def _has_audio_stream(path: Path) -> bool:
    try:
        proc = subprocess.run([_get_ffmpeg_exe(), "-i", str(path)], capture_output=True, text=True, timeout=15)
        return "Audio:" in (proc.stderr or "")
    except Exception:
        return False


def _split_sub_chunks(text: str, words_per_chunk: int = 5) -> list[str]:
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if not clean:
        return []
    words = clean.split(" ")
    step = max(3, int(words_per_chunk))
    chunks: list[str] = []
    for i in range(0, len(words), step):
        chunks.append(" ".join(words[i:i + step]))
    return chunks


def _wrap_text_lines(draw: ImageDraw.ImageDraw, text: str, font, max_w: int, stroke_w: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        test = f"{cur} {w}"
        bbox = draw.textbbox((0, 0), test, font=font, stroke_width=stroke_w)
        if (bbox[2] - bbox[0]) <= max_w:
            cur = test
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines[:2]


def _render_sub_overlay_image(text: str, cfg: dict[str, Any], out_size: tuple[int, int] = (720, 1280)) -> Image.Image:
    W, H = out_size
    scale = W / 720.0
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if not text.strip():
        return canvas

    draw = ImageDraw.Draw(canvas)
    txt = text.upper() if cfg.get("sub_upper") else text
    font_sz = max(16, int(float(cfg.get("sub_font_size", 32)) * scale))
    stroke_w = max(0, int(float(cfg.get("sub_stroke_w", 2)) * scale))
    font = _load_vietnamese_font(font_sz, bold=bool(cfg.get("sub_bold", True)))

    max_w = int(W * (float(cfg.get("sub_max_w", 86)) / 100.0))
    lines = _wrap_text_lines(draw, txt, font, max_w, stroke_w)
    if not lines:
        return canvas

    line_bboxes = [draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_w) for ln in lines]
    line_ws = [b[2] - b[0] for b in line_bboxes]
    line_hs = [b[3] - b[1] for b in line_bboxes]
    line_gap = int(font_sz * 0.28)
    total_h = sum(line_hs) + line_gap * (len(lines) - 1)
    block_w = max(line_ws)

    y_center = int(H * (float(cfg.get("sub_y_pct", 86)) / 100.0))
    pad_x = int(20 * scale)
    pad_y = int(12 * scale)
    top_y = max(int(H * 0.08), min(H - total_h - pad_y * 2 - int(20 * scale), y_center - total_h // 2))

    # Khung nền bo góc giống Remix Video AI
    if cfg.get("sub_bg_on", True):
        bg_op = int(float(cfg.get("sub_bg_op", 12)) * 2.55)
        bg_rgba = _hex_to_rgba(str(cfg.get("sub_bg_color", "#0000ff")), bg_op)
        radius = int(float(cfg.get("sub_bg_radius", 16)) * scale)
        x0 = (W - block_w) // 2 - pad_x
        y0 = top_y - pad_y
        x1 = (W + block_w) // 2 + pad_x
        y1 = top_y + total_h + pad_y
        draw.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=bg_rgba)

    text_rgba = _hex_to_rgba(str(cfg.get("sub_text_color", "#FFF59B")), 255)
    stroke_rgba = _hex_to_rgba(str(cfg.get("sub_stroke_color", "#000000")), 255)
    cur_y = top_y
    for ln, lw, lh, bb in zip(lines, line_ws, line_hs, line_bboxes):
        x = (W - lw) // 2 - bb[0]
        y = cur_y - bb[1]
        if cfg.get("sub_shadow", True):
            sh_off = max(2, int(3 * scale))
            draw.text((x + sh_off, y + sh_off), ln, font=font, fill=(0, 0, 0, 155))
        draw.text((x, y), ln, font=font, fill=text_rgba, stroke_width=stroke_w, stroke_fill=stroke_rgba)
        cur_y += lh + line_gap

    return canvas


def _render_wm_text_image(cfg: dict[str, Any], out_size: tuple[int, int] = (720, 1280)) -> Image.Image | None:
    wm_text = str(cfg.get("wm_text") or "").strip()
    if not wm_text:
        return None
    scale = out_size[0] / 720.0
    font_sz = max(14, int(float(cfg.get("wm_font_sz", 26)) * scale))
    stroke_w = max(0, int(float(cfg.get("wm_stroke", 3)) * scale))
    opacity_255 = int(float(cfg.get("wm_opacity", 35)) * 2.55)
    font = _load_vietnamese_font(font_sz, bold=True)

    dummy = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    bb = dummy.textbbox((0, 0), wm_text, font=font, stroke_width=stroke_w)
    pad = max(8, stroke_w * 2 + 4)
    w = (bb[2] - bb[0]) + pad * 2
    h = (bb[3] - bb[1]) + pad * 2
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    fill_rgba = _hex_to_rgba(str(cfg.get("wm_color", "#ff0000")), opacity_255)
    stroke_rgba = (0, 0, 0, min(255, int(opacity_255 * 1.15)))
    draw.text((pad - bb[0], pad - bb[1]), wm_text, font=font, fill=fill_rgba, stroke_width=stroke_w, stroke_fill=stroke_rgba)
    return img


def _prepare_logo_image(logo_bytes: bytes | None, cfg: dict[str, Any], out_size: tuple[int, int] = (720, 1280)) -> Image.Image | None:
    if not logo_bytes:
        return None
    try:
        im = Image.open(io.BytesIO(logo_bytes)).convert("RGBA")
        bbox = im.getbbox()
        if bbox:
            im = im.crop(bbox)
        target_w = max(48, int(out_size[0] * (float(cfg.get("wm_logo_w", 15)) / 100.0)))
        target_h = max(24, int(im.height * (target_w / max(1, im.width))))
        im = im.resize((target_w, target_h), Image.Resampling.LANCZOS)
        op_factor = max(0.05, min(1.0, float(cfg.get("wm_logo_opacity", 75)) / 100.0))
        r, g, b, a = im.split()
        a = a.point(lambda px: int(px * op_factor))
        im = Image.merge("RGBA", (r, g, b, a))
        return im
    except Exception:
        return None


def _render_live_preview(cfg: dict[str, Any], logo_bytes: bytes | None, sample_sub: str) -> Image.Image:
    W, H = 360, 640
    bg = Image.new("RGBA", (W, H), (24, 28, 36, 255))
    draw = ImageDraw.Draw(bg)
    # Vẽ khung minh họa vùng an toàn TikTok/Shopee (bên phải là icon tim/comment, đáy là caption)
    draw.rectangle([0, 0, W, H], outline=(70, 75, 90, 255), width=2)
    draw.text((16, 16), "Xem trước khung 9:16 (TikTok / Shopee)", fill=(160, 170, 190, 255))

    # Sub
    if cfg.get("burn_sub", True):
        sub_full = _render_sub_overlay_image(sample_sub, cfg, (720, 1280)).resize((W, H), Image.Resampling.LANCZOS)
        bg = Image.alpha_composite(bg, sub_full)

    # Watermark chữ
    wm_im = _render_wm_text_image(cfg, (720, 1280))
    if wm_im is not None:
        wm_sm = wm_im.resize((max(1, wm_im.width // 2), max(1, wm_im.height // 2)), Image.Resampling.LANCZOS)
        bg.alpha_composite(wm_sm, (int(W * 0.28), int(H * 0.22)))

    # Logo góc dưới phải (hoặc vị trí chọn)
    lg_im = _prepare_logo_image(logo_bytes, cfg, (720, 1280))
    if lg_im is not None:
        lg_sm = lg_im.resize((max(1, lg_im.width // 2), max(1, lg_im.height // 2)), Image.Resampling.LANCZOS)
        m = max(6, int(float(cfg.get("wm_margin", 24)) / 2))
        pos = "bottom_right"  # Khoa cung goc phai duoi
        if pos == "custom" or cfg.get("wm_logo_use_xy"):
            px = max(0.0, min(100.0, float(cfg.get("wm_logo_x", 82)))) / 100.0
            py = max(0.0, min(100.0, float(cfg.get("wm_logo_y", 84)))) / 100.0
            cx = int(round((W - lg_sm.width) * px))
            cy = int(round((H - lg_sm.height) * py))
            xy = (max(0, min(W - lg_sm.width, cx)), max(0, min(H - lg_sm.height, cy)))
        elif pos == "bottom_right":
            xy = (W - lg_sm.width - m, H - lg_sm.height - m)
        elif pos == "bottom_left":
            xy = (m, H - lg_sm.height - m)
        elif pos == "top_left":
            xy = (m, m)
        else:
            xy = (W - lg_sm.width - m, m)
        bg.alpha_composite(lg_sm, xy)

    return bg.convert("RGB")


# ========================== AI VIẾT KỊCH BẢN SHOPEE SẠCH ==========================

# === TAB8_ALL_VOICES_SYNC_START ===
_TAB8_VOICE_MAP: dict[str, dict] = {}
try:
    from studio_all_in_one.mc_avatar_aio import VOICE_PRESETS_AIO as _MC_VP
    for _lbl, _spec in (_MC_VP or {}).items():
        if isinstance(_spec, dict) and _spec.get("voice"):
            _TAB8_VOICE_MAP[str(_lbl)] = {
                "engine": "edge",
                "voice": str(_spec["voice"]),
                "rate_offset": int(_spec.get("rate_offset", 0) or 0),
                "pitch": int(_spec.get("pitch", 0) or 0),
            }
except Exception:
    pass

try:
    from studio_all_in_one.voice_cloner_studio import EXTENDED_VI_VOICES as _EXT_VV
    for _item in (_EXT_VV or []):
        if not isinstance(_item, dict):
            continue
        _lbl = str(_item.get("label") or "").strip()
        _vid = str(_item.get("voice") or "").strip()
        if not _lbl or not _vid or _vid == "CLONE_MY_VOICE":
            continue
        _ro = 0
        _pt = 0
        try:
            _ro = int(str(_item.get("rate") or "0").replace("%", "").replace("+", "").strip() or 0)
        except Exception:
            _ro = 0
        try:
            _pt = int(str(_item.get("pitch") or "0").lower().replace("hz", "").replace("+", "").strip() or 0)
        except Exception:
            _pt = 0
        if _lbl not in _TAB8_VOICE_MAP:
            _TAB8_VOICE_MAP[_lbl] = {"engine": "edge", "voice": _vid, "rate_offset": _ro, "pitch": _pt}
except Exception:
    pass

_BASE_3_VOICES = [
    "Hoài My - Nữ miền Nam (Tự nhiên)",
    "Nam Minh - Nam miền Bắc (Chuẩn rõ)",
    "Google gTTS - Nữ tiếng Việt (Dự phòng)",
]
_VOICE_OPTIONS = list(dict.fromkeys(list(_TAB8_VOICE_MAP.keys()) + _BASE_3_VOICES))

def _resolve_voice_full(voice_label: str) -> tuple[str, str, int, int]:
    vl = str(voice_label or "").strip()
    if vl in _TAB8_VOICE_MAP:
        sp = _TAB8_VOICE_MAP[vl]
        return str(sp["engine"]), str(sp["voice"]), int(sp["rate_offset"]), int(sp["pitch"])
    norm = _strip_accents(vl).lower()
    if "gtts" in norm or "google" in norm:
        return "gtts", "vi", 0, 0
    for _k, _sp in _TAB8_VOICE_MAP.items():
        if _strip_accents(_k).lower() == norm:
            return str(_sp["engine"]), str(_sp["voice"]), int(_sp["rate_offset"]), int(_sp["pitch"])
    if "nam minh" in norm or "namminh" in norm or ("nam " in norm and "nu " not in norm):
        return "edge", "vi-VN-NamMinhNeural", 0, 0
    return "edge", "vi-VN-HoaiMyNeural", 0, 0

def _resolve_voice_spec(voice_label: str) -> tuple[str, str]:
    eng, vid, _, _ = _resolve_voice_full(voice_label)
    return eng, vid

def _resolve_voice_id(voice_label: str) -> str:
    return _resolve_voice_full(voice_label)[1]

def _normalize_voice_option(voice_label: str) -> str:
    vl = str(voice_label or "").strip()
    if vl in _VOICE_OPTIONS:
        return vl
    norm = _strip_accents(vl).lower()
    for opt in _VOICE_OPTIONS:
        if _strip_accents(opt).lower() == norm:
            return opt
    eng, vid, _, _ = _resolve_voice_full(vl)
    if eng == "gtts":
        return "Google gTTS - Nữ tiếng Việt (Dự phòng)"
    if vid == "vi-VN-NamMinhNeural":
        for opt in _VOICE_OPTIONS:
            if "Nam Minh" in opt:
                return opt
    return _VOICE_OPTIONS[0]
# === TAB8_ALL_VOICES_SYNC_END ===



def _run_coro_safe(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        return ex.submit(asyncio.run, coro).result()


def _call_gemini_parts(parts: list[dict[str, Any]], api_key: str, timeout: int = 45) -> str:
    """Gọi Gemini đa phương thức (ưu tiên 2.5-flash -> 2.0-flash -> 2.5-flash-lite)."""
    if not api_key:
        return ""
    for model in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-flash-lite"):
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
                json={
                    "contents": [{"parts": parts}],
                    "generationConfig": {"temperature": 0.65},
                },
                timeout=timeout,
            )
            if r.status_code == 200:
                cands = (r.json() or {}).get("candidates") or []
                if cands:
                    p_list = ((cands[0].get("content") or {}).get("parts")) or []
                    txt = "".join(str(x.get("text") or "") for x in p_list).strip()
                    if txt:
                        return txt
        except Exception:
            continue
    return ""


# === TAB8_COMPLETE_PRODUCT_AND_CLEANUP_START ===
import re as _re_t8
import unicodedata as _ud_t8

_STALE_PRODUCT_TOKENS = ('tokyolife', 'balo chong trom', 'chong tham nuoc')

def _t8_norm_ascii(s: str) -> str:
    s = _ud_t8.normalize('NFD', str(s or ''))
    s = ''.join(ch for ch in s if _ud_t8.category(ch) != 'Mn')
    s = s.replace('\u0111', 'd').replace('\u0110', 'D')
    return _re_t8.sub(r'\s+', ' ', s).strip().lower()

def _t8_infer_product_name(product_name: str = '', video_stem: str = '') -> str:
    raw = str(product_name or '').strip()
    stem = str(video_stem or '').strip()
    src_txt = raw if raw else stem
    src_txt = _re_t8.sub(r'(?i)^video[_\s-]*', '', src_txt)
    src_txt = _re_t8.sub(r'[_\s-]\d{3,6}$', '', src_txt)
    src_txt = _re_t8.sub(r'[_-]+', ' ', src_txt).strip()
    return src_txt or 's\u1ea3n ph\u1ea9m ch\u00ednh h\u00e3ng'

def _t8_scrub_stale_product(text: str, active_product: str) -> str:
    out = str(text or '').strip()
    prod = _t8_infer_product_name(active_product)
    if not out:
        return out
    active_norm = _t8_norm_ascii(prod)
    out_norm = _t8_norm_ascii(out)
    for bad in _STALE_PRODUCT_TOKENS:
        if bad not in active_norm and bad in out_norm:
            return (
                f'Tr\u1ea3i nghi\u1ec7m th\u1ef1c t\u1ebf {prod} c\u1ef1c k\u1ef3 \u01b0ng \u00fd. '
                '\u0110\u1eb7t h\u00e0ng ngay \u1edf gi\u1ecf h\u00e0ng g\u00f3c tr\u00e1i m\u00e0n h\u00ecnh \u0111\u1ec3 s\u0103n gi\u00e1 t\u1ed1t nh\u00e9!'
            )
    return _re_t8.sub(r'\s+', ' ', out).strip()
# === TAB8_COMPLETE_PRODUCT_AND_CLEANUP_END ===

def _ensure_left_cart_cta(lines: list[str], slogan: str = "") -> list[str]:
    """Đảm bảo câu cuối cùng của Sub & giọng đọc AI luôn có lời nhắc đặt hàng ở giỏ hàng góc trái."""
    cleaned = [re.sub(r"\s+", " ", str(x)).strip() for x in lines if str(x).strip()]
    if not cleaned:
        return ["Bấm đặt hàng ngay ở giỏ hàng góc trái màn hình nhé."]

    tail_norm = _strip_accents(cleaned[-1]).lower()
    has_left_cart = ("goc trai" in tail_norm) and any(
        k in tail_norm for k in ("dat hang", "dat ngay", "gio hang", "mua ngay", "san deal", "bam")
    )
    if has_left_cart:
        return cleaned

    cta_pool = [
        "Cả nhà bấm đặt hàng ngay ở giỏ hàng góc trái màn hình nhé.",
        "Đặt hàng chính hãng ngay tại giỏ hàng góc trái màn hình nha.",
        "Bấm ngay giỏ hàng góc trái màn hình để đặt hàng giá hời nhé.",
    ]
    cta_line = random.choice(cta_pool)
    if slogan:
        sl_clean = _sanitize_for_shopee(slogan).strip(" .")
        if sl_clean and "goc trai" in _strip_accents(sl_clean).lower():
            cta_line = sl_clean + "."

    if any(k in tail_norm for k in ("gio hang", "san deal", "mua ngay", "dat hang", "uu dai", "theo doi")):
        cleaned[-1] = cta_line
    else:
        cleaned.append(cta_line)
    return cleaned


def _generate_shopee_script(
    product_name: str,
    raw_captions: list[str],
    api_key: str,
    slogan: str = "",
    target_duration: int = 25,
    speed_pct: int = 8,
) -> dict[str, Any]:
    """Tạo kịch bản Shopee sạch có số câu & số từ khớp chuẩn thời lượng video, luôn có CTA đặt hàng góc trái."""
    clean_prod = _sanitize_for_shopee(product_name)
    clean_slogan = _sanitize_for_shopee(slogan) if slogan else ""
    words_per_sec = 2.85 * max(0.75, min(1.4, 1.0 + float(speed_pct) / 100.0))
    target_words = max(32, min(160, int(round(target_duration * words_per_sec))))
    num_lines = max(4, min(14, int(round(target_duration / 3.1))))
    words_per_line = max(6, min(13, int(round(target_words / max(1, num_lines)))))

    base_pool = [
        f"Ai đang tìm {clean_prod} thì xem ngay nha.",
        f"{clean_prod} đang được rất nhiều người tin dùng.",
        f"Chất lượng chuẩn xịn, đóng gói gọn gàng tiện lợi.",
        f"Mở ra dùng ngay, cực kỳ dễ dùng mỗi ngày.",
        f"Trải nghiệm thực tế rất ưng, xứng đáng đồng tiền.",
        f"Nhiều khách dùng xong đều quay lại đặt thêm.",
        f"Đợt này giá đang ưu đãi rất hời luôn.",
        f"Mình có gắn sẵn {clean_prod} ngay góc trái màn hình.",
        "Cả nhà bấm đặt hàng ngay ở giỏ hàng góc trái màn hình nhé.",
    ]
    if num_lines <= len(base_pool):
        fb_lines = base_pool[: max(1, num_lines - 1)] + [base_pool[-1]]
    else:
        fb_lines = list(base_pool)
        while len(fb_lines) < num_lines:
            fb_lines.insert(-1, f"Chọn đúng {clean_prod} chuẩn chính hãng để yên tâm sử dụng mỗi ngày.")
    fb_lines = _ensure_left_cart_cta(fb_lines, clean_slogan)

    fallback = {
        "shopee_title": f"Review {clean_prod} thực tế - Đáng mua nhất hôm nay"[:75],
        "shopee_caption": f"Trải nghiệm thực tế {clean_prod} cực kỳ ưng ý. Đặt hàng ngay ở giỏ hàng góc trái màn hình để săn giá tốt nhé!",
        "sub_lines": fb_lines,
        "sub_text": " ".join(fb_lines),
    }

    if not api_key:
        return fallback

    prompt = (
        f"Bạn là chuyên gia viết kịch bản review Shopee Video Affiliate bán hàng chuyển đổi cao.\n"
        f"Sản phẩm: {clean_prod}.\n"
        f"Thông tin tham khảo từ các clip thực tế: {' | '.join(raw_captions[:5])}\n"
        f"Thời lượng video mục tiêu: {target_duration} giây.\n"
        f"YÊU CẦU BẮT BUỘC:\n"
        f"- Viết ĐÚNG {num_lines} câu thoại ngắn (mảng sub_lines), tổng khoảng {target_words} từ (mỗi câu {max(5, words_per_line-2)} den {words_per_line+2} từ) để đọc vừa khít {target_duration} giây.\n"
        f"- Bố cục tự nhiên, cuốn hút: Câu 1 là Hook giữ chân; Câu 2 va 3 giới thiệu sản phẩm; các câu giữa nêu công dụng/điểm nổi bật/trải nghiệm thật.\n"
        f"- CÂU CUỐI CÙNG BẮT BUỘC phải kêu gọi người xem bấm ĐẶT HÀNG ngay ở GIỎ HÀNG GÓC TRÁI màn hình (phải có rõ cụm 'đặt hàng' và 'góc trái')"
        + (f" (có thể lồng nhẹ câu kết: {clean_slogan})" if clean_slogan else "")
        + ".\n"
        f"- TUYỆT ĐỐI KHÔNG nhắc tên nền tảng khác (TikTok, Douyin, Facebook, Zalo, Lazada, Tiki), không emoji, không hashtag, không @.\n"
        f"Chỉ trả về duy nhất 1 JSON hợp lệ gồm 3 trường:\n"
        f'{{"shopee_title": "tiêu đề ngắn dưới 75 ký tự", "shopee_caption": "mô tả 2 câu nhắc đặt hàng ở giỏ hàng góc trái", "sub_lines": ["câu 1", "câu 2", ...]}}'
    )

    raw_txt = _call_gemini_parts([{"text": prompt}], api_key=api_key, timeout=35)
    if raw_txt:
        m = re.search(r"\{.*\}", raw_txt, re.S)
        if m:
            try:
                jd = json.loads(m.group(0))
                raw_lines = jd.get("sub_lines") or []
                clean_lines = [_sanitize_for_shopee(str(ln)) for ln in raw_lines if _sanitize_for_shopee(str(ln))]
                if len(clean_lines) >= 3:
                    clean_lines = _ensure_left_cart_cta(clean_lines, clean_slogan)
                    cap = _sanitize_for_shopee(str(jd.get("shopee_caption") or fallback["shopee_caption"]))
                    if "goc trai" not in _strip_accents(cap).lower():
                        cap = cap.rstrip(" .") + ". Đặt hàng ngay ở giỏ hàng góc trái màn hình nhé!"
                    return {
                        "shopee_title": _sanitize_for_shopee(str(jd.get("shopee_title") or fallback["shopee_title"]))[:80],
                        "shopee_caption": _t8_scrub_stale_product(cap, clean_prod),
                        "sub_lines": clean_lines,
                        "sub_text": " ".join(clean_lines),
                    }
            except Exception:
                pass
    return fallback


def _synthesize_voice_preview(voice_label: str, speed_pct: int = 8, sample_text: str = "") -> tuple[bytes | None, str]:
    """Tạo đoạn âm thanh ngắn để người dùng nghe thử trực tiếp giọng đọc đã chọn."""
    text = (sample_text or "Xin chào, đây là giọng đọc AI đồng nhất cho video sản phẩm Shopee của bạn.").strip()
    engine, voice_id = _resolve_voice_spec(voice_label)
    tmp_dir = Path(tempfile.mkdtemp(prefix="tts_preview_"))
    mp3_p = tmp_dir / "preview.mp3"
    try:
        if engine == "edge":
            import edge_tts

            async def _gen():
                _eng_pv, _vid_pv, _ro_pv, _pt_pv = _resolve_voice_full(voice_label)
                _rate_str = f"{max(-50, min(80, int(speed_pct) + _ro_pv)):+d}%"
                _pitch_str = f"{max(-50, min(50, _pt_pv)):+d}Hz"
                comm = edge_tts.Communicate(text=text, voice=_vid_pv, rate=_rate_str, pitch=_pitch_str)
                await comm.save(str(mp3_p))

            last_e = ""
            for attempt in range(3):
                try:
                    _run_coro_safe(_gen())
                    if mp3_p.exists() and mp3_p.stat().st_size > 1_000:
                        return mp3_p.read_bytes(), f"Edge-TTS ({voice_id})"
                except Exception as _e:
                    last_e = str(_e)
                    time.sleep(0.35 * (attempt + 1))
            return None, f"Edge-TTS tạm gián đoạn ({last_e[:120]}) — hãy thử lại hoặc chọn Google Nữ Việt Nam (gTTS)."

        from gtts import gTTS
        tts = gTTS(text=text, lang="vi", slow=False)
        tts.save(str(mp3_p))
        if mp3_p.exists() and mp3_p.stat().st_size > 1_000:
            return mp3_p.read_bytes(), "Google gTTS (Nữ Việt Nam)"
        return None, "Không tạo được mẫu nghe thử gTTS."
    except Exception as exc:
        return None, str(exc)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _synthesize_tts_with_sub_cues(
    sub_lines: list[str],
    cfg: dict[str, Any],
    work_dir: Path,
) -> tuple[Path | None, list[tuple[float, float, str]], float, str]:
    """
    Tạo giọng đọc AI ĐỒNG NHẤT 100% MỘT GIỌNG DUY NHẤT cho toàn bộ video (tuyệt đối không lẫn 2 giọng).
    - Nếu chọn Edge-TTS (Hoài My / Nam Minh): thử lại tối đa 3 lần cho mỗi câu.
    - Nếu vẫn có bất kỳ câu nào lỗi Edge-TTS -> hủy toàn bộ bản dở và chuyển ĐỒNG NHẤT 100% tất cả các câu sang gTTS.
    """
    clean_lines = [re.sub(r"\s+", " ", str(s)).strip() for s in sub_lines if str(s).strip()]
    if not clean_lines:
        return None, [], 0.0, "Không có nội dung sub"

    ffmpeg = _get_ffmpeg_exe()
    engine_pref, voice_id = _resolve_voice_spec(str(cfg.get("voice_pick") or ""))
    speed_pct = int(cfg.get("speed_pct", 8))
    pitch_hz = int(cfg.get("pitch_hz", 0))
    rate_str = f"{speed_pct:+d}%"
    pitch_str = f"{pitch_hz:+d}Hz"
    words_per_chunk = max(3, int(cfg.get("words_per_chunk", 5)))
    pause_sec = 0.16

    pause_wav = work_dir / "tts_pause.wav"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-t", f"{pause_sec:.2f}", "-i", "anullsrc=r=44100:cl=stereo",
            "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2",
            str(pause_wav),
        ],
        capture_output=True, text=True, timeout=20,
    )

    async def _gen_edge_one(text: str, mp3_out: Path) -> bool:
        import edge_tts
        comm = edge_tts.Communicate(text=text, voice=voice_id, rate=rate_str, pitch=pitch_str)
        await comm.save(str(mp3_out))
        return mp3_out.exists() and mp3_out.stat().st_size > 1_000

    def _gen_gtts_one(text: str, mp3_out: Path) -> bool:
        from gtts import gTTS
        tts = gTTS(text=text, lang="vi", slow=False)
        tts.save(str(mp3_out))
        return mp3_out.exists() and mp3_out.stat().st_size > 1_000

    def _build_all_with_single_engine(engine: str) -> tuple[Path | None, list[tuple[float, float, str]], float, bool]:
        """Chỉ trả về thành công khi TẤT CẢ các câu đều tạo xong bằng ĐÚNG 1 engine duy nhất."""
        tag = f"tts_{engine}"
        line_wavs: list[Path] = []
        sub_cues: list[tuple[float, float, str]] = []
        cur_t = 0.0

        for idx, line in enumerate(clean_lines):
            mp3_p = work_dir / f"{tag}_{idx:02d}.mp3"
            wav_p = work_dir / f"{tag}_{idx:02d}.wav"
            ok_line = False

            max_tries = 3 if engine == "edge" else 2
            for attempt in range(max_tries):
                if mp3_p.exists():
                    mp3_p.unlink(missing_ok=True)
                try:
                    if engine == "edge":
                        ok_line = bool(_run_coro_safe(_gen_edge_one(line, mp3_p)))
                    else:
                        ok_line = _gen_gtts_one(line, mp3_p)
                except Exception:
                    ok_line = False
                if ok_line:
                    break
                time.sleep(0.35 * (attempt + 1))

            # Nếu bất kỳ câu nào lỗi -> dừng ngay toàn bộ lượt này để KHÔNG BAO GIỜ trộn 2 giọng
            if not ok_line:
                return None, [], 0.0, False

            # Chuẩn hóa sang WAV 44100Hz stereo sạch; áp dụng atempo nếu chạy gTTS có chỉnh tốc độ
            af_parts = ["silenceremove=start_periods=1:start_silence=0.04:start_threshold=-42dB:stop_periods=-1:stop_duration=0.12:stop_threshold=-42dB"]
            if engine == "gtts" and speed_pct != 0:
                tempo = max(0.85, min(1.30, 1.0 + float(speed_pct) / 100.0))
                af_parts.append(f"atempo={tempo:.2f}")

            p_conv = subprocess.run(
                [
                    ffmpeg, "-y",
                    "-i", str(mp3_p),
                    "-af", ",".join(af_parts),
                    "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2",
                    str(wav_p),
                ],
                capture_output=True, text=True, timeout=30,
            )
            if p_conv.returncode != 0 or not wav_p.exists() or wav_p.stat().st_size < 4_000:
                subprocess.run(
                    [ffmpeg, "-y", "-i", str(mp3_p), "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2", str(wav_p)],
                    capture_output=True, text=True, timeout=30,
                )
            if not wav_p.exists() or wav_p.stat().st_size < 4_000:
                return None, [], 0.0, False

            line_dur = max(0.5, _get_duration(wav_p))
            chunks = _split_sub_chunks(line, words_per_chunk) or [line]
            weights = [max(3, len(c)) for c in chunks]
            total_w = sum(weights)
            local_t = cur_t
            for c_i, (ch, w_val) in enumerate(zip(chunks, weights)):
                ch_dur = line_dur * (w_val / total_w)
                t_end = (cur_t + line_dur) if c_i == len(chunks) - 1 else (local_t + ch_dur)
                sub_cues.append((local_t, t_end, ch))
                local_t = t_end

            line_wavs.append(wav_p)
            cur_t += line_dur
            if idx < len(clean_lines) - 1 and pause_wav.exists():
                line_wavs.append(pause_wav)
                cur_t += pause_sec

        if not line_wavs:
            return None, [], 0.0, False

        concat_f = work_dir / f"{tag}_concat.txt"
        concat_f.write_text(
            "\n".join(f"file '{wf.resolve().as_posix()}'" for wf in line_wavs),
            encoding="utf-8",
        )
        voice_full = work_dir / f"{tag}_full.wav"
        p_join = subprocess.run(
            [
                ffmpeg, "-y",
                "-f", "concat", "-safe", "0", "-i", str(concat_f),
                "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2",
                str(voice_full),
            ],
            capture_output=True, text=True, timeout=60,
        )
        if p_join.returncode == 0 and voice_full.exists() and voice_full.stat().st_size > 10_000:
            return voice_full, sub_cues, _get_duration(voice_full), True
        return None, [], 0.0, False

    if engine_pref == "gtts":
        vf, cues, dur, ok = _build_all_with_single_engine("gtts")
        if ok:
            return vf, cues, dur, "Đồng nhất 100% Google Nữ Việt Nam (gTTS)"
        return None, [], 0.0, "Lỗi tạo giọng đọc gTTS"

    # Ưu tiên 100% Edge-TTS đúng giọng chọn; nếu rớt bất kỳ câu nào -> chuyển ĐỒNG NHẤT 100% sang gTTS (không lẫn 2 giọng)
    vf, cues, dur, ok = _build_all_with_single_engine("edge")
    if ok:
        return vf, cues, dur, f"Đồng nhất 100% Edge-TTS ({voice_id})"

    vf_g, cues_g, dur_g, ok_g = _build_all_with_single_engine("gtts")
    if ok_g:
        return vf_g, cues_g, dur_g, "Đồng nhất 100% Google gTTS (Edge-TTS gián đoạn -> đã tự đồng bộ 1 giọng)"
    return None, [], 0.0, "Không tạo được giọng đọc TTS"


def _build_video_contact_sheet(video_path: Path, video_idx: int, work_dir: Path, max_frames: int = 8) -> tuple[bytes | None, float]:
    """Trích bảng khung hình có đóng dấu mốc giây để gửi Gemini Vision chọn các đoạn giới thiệu sản phẩm hay nhất."""
    ffmpeg = _get_ffmpeg_exe()
    dur = _get_duration(video_path)
    n_f = max(3, min(max_frames, int(max(3, dur // 2.0))))
    tw, th = 160, 284
    frames: list[tuple[float, Image.Image]] = []

    for i in range(n_f):
        t_pos = min(max(0.4, (dur * (i + 0.5)) / n_f), max(0.4, dur - 0.4))
        jpg_p = work_dir / f"cs_v{video_idx}_{i:02d}.jpg"
        p = subprocess.run(
            [
                ffmpeg, "-y",
                "-ss", f"{t_pos:.2f}", "-i", str(video_path),
                "-vframes", "1",
                "-vf", f"scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th}",
                "-q:v", "6",
                str(jpg_p),
            ],
            capture_output=True, text=True, timeout=20,
        )
        if p.returncode == 0 and jpg_p.exists() and jpg_p.stat().st_size > 1_000:
            try:
                frames.append((t_pos, Image.open(jpg_p).convert("RGB")))
            except Exception:
                pass

    if not frames:
        return None, dur

    sheet = Image.new("RGB", (tw * len(frames), th), (15, 15, 15))
    draw = ImageDraw.Draw(sheet)
    font = _load_vietnamese_font(18, bold=True)
    for idx, (t_pos, im) in enumerate(frames):
        x0 = idx * tw
        sheet.paste(im, (x0, 0))
        draw.rectangle([x0 + 2, 2, x0 + tw - 2, 28], fill=(0, 0, 0))
        draw.text((x0 + 8, 5), f"V{video_idx} {t_pos:.1f}s", fill=(255, 240, 80), font=font)

    buf = io.BytesIO()
    sheet.save(buf, format="JPEG", quality=72)
    return buf.getvalue(), dur


def _plan_ai_highlight_cuts(
    video_paths: list[Path],
    product_name: str,
    target_duration: float,
    api_key: str,
    work_dir: Path,
    use_ai_vision: bool = True,
) -> tuple[list[tuple[Path, float, float, str]], str]:
    """Dùng Gemini Vision bắt cảnh giới thiệu sản phẩm/cận cảnh hay nhất và cắt nhanh đan xen qua tất cả video."""
    n_vid = len(video_paths)
    durations = [_get_duration(vp) for vp in video_paths]
    desired_cuts = max(n_vid * 2, min(12, max(5, int(round(target_duration / 3.2)))))
    ideal_seg = max(2.4, min(4.2, target_duration / max(1, desired_cuts)))

    ai_cuts: list[tuple[Path, float, float, str]] = []

    if use_ai_vision and api_key and n_vid >= 1:
        parts: list[dict[str, Any]] = []
        meta_lines: list[str] = []
        for idx, vp in enumerate(video_paths, 1):
            sheet_bytes, dur = _build_video_contact_sheet(vp, idx, work_dir, max_frames=8)
            meta_lines.append(f"- Video {idx}: dài {dur:.1f} giây")
            if sheet_bytes:
                parts.append({
                    "inline_data": {
                        "mime_type": "image/jpeg",
                        "data": base64.b64encode(sheet_bytes).decode("ascii"),
                    }
                })

        if parts:
            prompt = (
                f"Bạn là đạo diễn dựng video TikTok/Shopee Affiliate chuyên nghiệp cho sản phẩm: {product_name}.\n"
                f"Bên trên là bảng khung hình có ghi mã video và mốc giây (V1, V2...) của {n_vid} video nguồn:\n"
                + "\n".join(meta_lines)
                + f"\nHãy chọn ra ĐÚNG {desired_cuts} đoạn cắt hay nhất (mỗi đoạn dài từ 2.5 đến {min(4.2, ideal_seg+0.6):.1f} giây) để ghép thành video tổng dài khoảng {target_duration:.1f} giây.\n"
                f"TIÊU CHÍ BẮT BUỘC:\n"
                f"1. Ưu tiên cảnh quay rõ sản phẩm, mở hộp, cận cảnh bao bì/chất sản phẩm, cảnh pha chế/sử dụng thực tế, cảnh review ấn tượng.\n"
                f"2. LOẠI BỎ khung đen, hình mờ nhòe, cảnh intro/outro lê thê hoặc không thấy sản phẩm.\n"
                f"3. PHẢI SỬ DỤNG ĐỀU TẤT CẢ {n_vid} VIDEO và KHÔNG đặt 2 cảnh liên tiếp cùng 1 video (nếu có từ 2 video trở lên).\n"
                f"4. Các đoạn chọn trong cùng 1 video không được trùng mốc giây nhau.\n"
                f'Trả về duy nhất JSON array: [{{"video_idx": 1, "start": 2.0, "duration": 3.2, "reason": "Cận cảnh hộp sản phẩm"}}]'
            )
            parts.append({"text": prompt})
            raw_txt = _call_gemini_parts(parts, api_key=api_key, timeout=50)
            if raw_txt:
                m = re.search(r"\[.*\]", raw_txt, re.S)
                if m:
                    try:
                        arr = json.loads(m.group(0))
                        picked_raw: list[tuple[int, float, float, str]] = []
                        for item in arr:
                            v_i = int(item.get("video_idx", 1)) - 1
                            if not (0 <= v_i < n_vid):
                                continue
                            dur_v = durations[v_i]
                            st = max(0.0, float(item.get("start", 0.5)))
                            ln = max(2.2, min(4.8, float(item.get("duration", ideal_seg))))
                            if st >= max(0.5, dur_v - 1.5):
                                st = max(0.0, dur_v - ln)
                            ln = min(ln, max(1.8, dur_v - st))
                            picked_raw.append((v_i, st, ln, str(item.get("reason") or "Cảnh nổi bật")[:60]))

                        used_vids = {x[0] for x in picked_raw}
                        for miss_i in range(n_vid):
                            if miss_i not in used_vids:
                                d_m = durations[miss_i]
                                st_m = min(max(0.5, d_m * 0.25), max(0.0, d_m - ideal_seg))
                                picked_raw.append((miss_i, st_m, min(ideal_seg, max(2.0, d_m - st_m)), "Bổ sung góc máy sản phẩm"))

                        if picked_raw:
                            tot = sum(x[2] for x in picked_raw)
                            if tot < target_duration - 1.2:
                                extra_needed = target_duration - tot
                                idx_loop = 0
                                while extra_needed > 1.8 and len(picked_raw) < 14:
                                    vi = idx_loop % n_vid
                                    dv = durations[vi]
                                    st_x = min(max(0.4, dv * (0.15 + 0.22 * ((idx_loop // n_vid) % 3))), max(0.0, dv - 2.4))
                                    ln_x = min(ideal_seg, extra_needed, max(2.0, dv - st_x))
                                    picked_raw.append((vi, st_x, ln_x, "Cảnh bổ sung nhịp"))
                                    extra_needed -= ln_x
                                    idx_loop += 1

                            ordered: list[tuple[int, float, float, str]] = []
                            pool_p = list(picked_raw)
                            while pool_p:
                                last_vi = ordered[-1][0] if ordered else -1
                                chosen_pos = 0
                                if n_vid >= 2:
                                    for p_i, cand in enumerate(pool_p):
                                        if cand[0] != last_vi:
                                            chosen_pos = p_i
                                            break
                                ordered.append(pool_p.pop(chosen_pos))

                            acc = 0.0
                            for vi, st, ln, rsn in ordered:
                                rem = (target_duration + 0.3) - acc
                                if rem < 1.6:
                                    break
                                ln_adj = min(ln, rem) if (acc + ln > target_duration + 1.0) else ln
                                ai_cuts.append((video_paths[vi], st, max(1.8, ln_adj), rsn))
                                acc += max(1.8, ln_adj)

                            if ai_cuts:
                                return ai_cuts, f"AI Vision đã chọn {len(ai_cuts)} cảnh nổi bật đan xen từ {len({x[0] for x in ordered})}/{n_vid} video"
                    except Exception:
                        pass

    # Fallback: cắt nhanh 3.0-3.6s đan xen đều qua tất cả video
    per_vid_slots: list[list[tuple[float, float, str]]] = []
    cuts_per_v = max(2, math.ceil(desired_cuts / max(1, n_vid)))
    for v_i, (vp, dur) in enumerate(zip(video_paths, durations)):
        usable_start = min(dur * 0.10, max(0.0, dur - 2.5))
        usable_end = max(usable_start + 2.0, dur - min(dur * 0.08, 1.5))
        span = max(2.0, usable_end - usable_start)
        slots: list[tuple[float, float, str]] = []
        step = max(1.2, (span - ideal_seg) / max(1, cuts_per_v - 1)) if cuts_per_v > 1 else 0.0
        for k in range(cuts_per_v):
            st_t = min(usable_start + k * step, max(0.0, dur - 2.0))
            ln_t = min(ideal_seg, max(2.0, dur - st_t))
            slots.append((st_t, ln_t, f"Góc máy {k + 1} (Video {v_i + 1})"))
        per_vid_slots.append(slots)

    acc = 0.0
    for r_idx in range(cuts_per_v):
        for v_idx, vp in enumerate(video_paths):
            if r_idx < len(per_vid_slots[v_idx]):
                rem = (target_duration + 0.3) - acc
                if rem < 1.6 and len(ai_cuts) >= n_vid:
                    break
                st_t, ln_t, rsn = per_vid_slots[v_idx][r_idx]
                ln_use = min(ln_t, max(1.8, rem)) if acc + ln_t > target_duration + 1.0 else ln_t
                ai_cuts.append((vp, st_t, ln_use, rsn))
                acc += ln_use

    return ai_cuts, f"Đã cắt nhanh {len(ai_cuts)} cảnh đan xen từ {n_vid} video"


def _extract_ffmpeg_error(stderr_text: str) -> str:
    lines = [ln.strip() for ln in (stderr_text or "").splitlines() if ln.strip()]
    key_lines = [
        ln for ln in lines
        if any(k in ln.lower() for k in (
            "error", "invalid", "matches no streams", "no such", "failed",
            "unable", "stream specifier", "could not", "conversion failed",
        ))
    ]
    if key_lines:
        return "\n".join(key_lines[-8:])[:900]
    return "\n".join(lines[-10:])[:900]


def _prepare_clean_bgm_wav(
    preferred_bgm: Path | None,
    work_dir: Path,
    total_dur: float,
) -> tuple[Path | None, str]:
    ffmpeg = _get_ffmpeg_exe()
    pool = _list_all_bgms()
    candidates: list[Path] = []
    if preferred_bgm and preferred_bgm.exists():
        candidates.append(preferred_bgm)
    others = [p for p in pool if p != preferred_bgm]
    random.shuffle(others)
    candidates.extend(others[:25])

    once_wav = work_dir / "bgm_once.wav"
    loop_wav = work_dir / "bgm_clean.wav"
    target_len = max(2.0, total_dur + 0.5)

    for cand in candidates:
        try:
            if not cand.exists() or cand.stat().st_size < 10_000:
                continue
            for tmp in (once_wav, loop_wav):
                if tmp.exists():
                    tmp.unlink(missing_ok=True)
            p1 = subprocess.run(
                [
                    ffmpeg, "-y",
                    "-i", str(cand),
                    "-vn", "-sn", "-dn",
                    "-map", "0:a:0",
                    "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2",
                    str(once_wav),
                ],
                capture_output=True, text=True, timeout=45,
            )
            if p1.returncode != 0 or not once_wav.exists() or once_wav.stat().st_size < 40_000:
                continue
            p2 = subprocess.run(
                [
                    ffmpeg, "-y",
                    "-i", str(once_wav),
                    "-af", f"aloop=loop=-1:size=2000000000,atrim=0:{target_len:.2f},asetpts=PTS-STARTPTS",
                    "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2",
                    str(loop_wav),
                ],
                capture_output=True, text=True, timeout=45,
            )
            if (
                p2.returncode == 0
                and loop_wav.exists()
                and loop_wav.stat().st_size > 40_000
                and _has_audio_stream(loop_wav)
            ):
                return loop_wav, cand.name
        except Exception:
            continue
    return None, ""


# === TAB8_PRO_3VARIANTS_ENGINE_START ===
def _t8_strict_shopee_clean(text: str) -> str:
    s = str(text or '')
    s = re.sub(r'@[A-Za-z0-9_\.\-]+', '', s)
    s = re.sub(r'#[\w]*?(?:tiktok|douyin|fyp|xuhuongtiktok|fb|facebook|zalo|lazada|tiki|shop\w*)[\w]*', '', s, flags=re.I)
    s = re.sub(r'\b(?:tiktok|douyin|facebook|zalo|lazada|tiki|instagram|youtube|tokyolife)\b', '', s, flags=re.I)
    s = re.sub(r'\b0\d{8,10}\b', '', s)
    s = re.sub(r'\s+', ' ', s).strip(' ,.-')
    return s

def _t8_is_static_video(vp: Path, ffmpeg_exe: str) -> tuple[bool, float]:
    try:
        dur = max(1.0, float(_get_duration(vp) or 8.0))
        probe_t = min(dur, 12.0)
        proc = subprocess.run(
            [ffmpeg_exe, '-hide_banner', '-i', str(vp), '-t', f'{probe_t:.1f}',
             '-vf', 'freezedetect=n=0.005:d=1.0', '-an', '-f', 'null', '-'],
            capture_output=True, text=True, timeout=25,
        )
        err = proc.stderr or ''
        starts = [float(x) for x in re.findall(r'freeze_start:\s*([0-9\.]+)', err)]
        fdurs = [float(x) for x in re.findall(r'freeze_duration:\s*([0-9\.]+)', err)]
        total_f = sum(fdurs)
        if len(starts) > len(fdurs):
            total_f += max(0.0, probe_t - starts[-1])
        ratio = min(1.0, total_f / max(1.0, probe_t))
        return (ratio >= 0.65), ratio
    except Exception:
        return False, 0.0

def _t8_filter_static_videos(video_paths: list[Path]) -> tuple[list[Path], list[str]]:
    ffmpeg_exe = _get_ffmpeg_exe()
    kept, dropped = [], []
    for vp in video_paths:
        is_st, ratio = _t8_is_static_video(vp, ffmpeg_exe)
        if is_st:
            dropped.append(f'{vp.name} (\u0111\u1ee9ng h\u00ecnh {int(ratio*100)}%)')
        else:
            kept.append(vp)
    if not kept:
        return list(video_paths), []
    return kept, dropped

def _t8_build_variant_cut_plan(video_paths: list[Path], base_plan: list, target_duration: float, variant_idx: int) -> list:
    if variant_idx == 0 and base_plan:
        return list(base_plan)
    n = len(video_paths)
    if n == 0:
        return list(base_plan or [])
    durs = [max(3.5, float(_get_duration(vp) or 10.0)) for vp in video_paths]
    if variant_idx == 1:
        order = list(reversed(range(n)))
        seg_len, phase, tag = 2.2, 0.42, 'Bi\u1ebfn th\u1ec3 2 (\u0111\u1ea3o c\u1ea3nh + d\u1ecbch m\u1ed1c)'
    elif variant_idx == 2:
        order = [((i * 2) + 1) % n for i in range(n)]
        seg_len, phase, tag = 1.65, 0.23, 'Bi\u1ebfn th\u1ec3 3 (nh\u1ecbp nhanh xen k\u1ebd)'
    else:
        order = [(i + variant_idx) % n for i in range(n)]
        seg_len, phase, tag = 1.9, (0.17 * (variant_idx + 1)) % 0.65, f'Bi\u1ebfn th\u1ec3 {variant_idx+1}'
    plan = []
    acc = 0.0
    step = 0
    while acc < float(target_duration) + 0.5 and step < 30:
        vi = order[step % len(order)]
        vp = video_paths[vi]
        d = durs[vi]
        usable = max(0.8, d - seg_len - 0.6)
        st_t = 0.5 + ((d * phase) + (step // max(1, len(order))) * (seg_len + 0.9)) % usable
        ln_t = min(seg_len, max(1.2, d - st_t - 0.2))
        plan.append((vp, round(st_t, 2), round(ln_t, 2), tag))
        acc += ln_t
        step += 1
    return plan

def _t8_build_variant_script(product_name: str, raw_captions: list[str], api_key: str, slogan: str, target_duration: int, speed_pct: int, variant_idx: int) -> dict:
    clean_caps = [_t8_strict_shopee_clean(c) for c in (raw_captions or []) if _t8_strict_shopee_clean(c)]
    angles = [
        'G\u00f3c nh\u00ecn 1: T\u1eadp trung c\u00f4ng d\u1ee5ng n\u1ed5i b\u1eadt v\u00e0 gi\u1ea3i ph\u00e1p ngay 3 gi\u00e2y \u0111\u1ea7u',
        'G\u00f3c nh\u00ecn 2: K\u1ec3 tr\u1ea3i nghi\u1ec7m s\u1eed d\u1ee5ng th\u1ef1c t\u1ebf h\u00e0ng ng\u00e0y, t\u1ef1 nhi\u00ean, ch\u00e2n th\u1eadt',
        'G\u00f3c nh\u00ecn 3: Review ng\u1eafn g\u1ecdn s\u00fac t\u00edch, nh\u1ea5n m\u1ea1nh \u0111\u00e1ng ti\u1ec1n v\u00e0 ch\u1ed1t deal nhanh',
    ]
    angle_hint = angles[variant_idx % len(angles)]
    sd = _generate_shopee_script(
        product_name,
        [angle_hint] + clean_caps,
        api_key,
        slogan='',
        target_duration=target_duration,
        speed_pct=speed_pct,
    )
    prod = _t8_infer_product_name(product_name)
    hooks = [
        f'Ai \u0111ang t\u00ecm {prod} th\u00ec xem ngay nh\u00e9.',
        f'D\u00f9ng th\u1eed {prod} th\u1ef1c t\u1ebf m\u1edbi th\u1ea5y c\u1ef1c k\u1ef3 \u0111\u00e1ng ti\u1ec1n.',
        f'L\u00fd do r\u1ea5t nhi\u1ec1u ng\u01b0\u1eddi ch\u1ecdn {prod} m\u1ed7i ng\u00e0y.',
    ]
    lines = [_t8_strict_shopee_clean(ln) for ln in (sd.get('sub_lines') or []) if _t8_strict_shopee_clean(ln)]
    if lines and variant_idx > 0:
        lines[0] = hooks[variant_idx % len(hooks)]
    lines = _ensure_left_cart_cta(lines, '')
    sd['sub_lines'] = lines
    sd['sub_text'] = ' '.join(lines)
    sd['shopee_title'] = _t8_strict_shopee_clean(_t8_scrub_stale_product(sd.get('shopee_title', ''), prod)) or f'Review th\u1ef1c t\u1ebf {prod}'
    sd['shopee_caption'] = _t8_strict_shopee_clean(_t8_scrub_stale_product(sd.get('shopee_caption', ''), prod))
    if 'goc trai' not in _t8_norm_ascii(sd['shopee_caption']):
        sd['shopee_caption'] = sd['shopee_caption'].rstrip(' .') + '. B\u1ea5m \u0111\u1eb7t h\u00e0ng ngay \u1edf gi\u1ecf h\u00e0ng g\u00f3c tr\u00e1i m\u00e0n h\u00ecnh nh\u00e9!'
    return sd
# === TAB8_PRO_3VARIANTS_ENGINE_END ===

# === TAB8_AI_VISION_WM_CLEANER_START ===
import base64 as _b64_wm

def _t8_detect_overlay_boxes_ai(vp: Path, api_key: str, out_w: int = 720, out_h: int = 1280) -> list[tuple[int, int, int, int]]:
    if not api_key or not vp.exists():
        return []
    ffmpeg_exe = _get_ffmpeg_exe()
    dur = max(2.0, float(_get_duration(vp) or 8.0))
    sample_ts = [round(dur * p, 2) for p in (0.12, 0.36, 0.62, 0.88)]
    parts = [{
        'text': (
            'You are a strict video-cleanup detector for e-commerce videos. '
            'Inspect these 9:16 video frames and detect ALL digital overlays added on top of the video: '
            '1) Hashtags (#...), 2) Channel names / @handles / TikTok / Douyin / CapCut watermarks or IDs,  ShopeeVideo / Shopee Video / Shopee bag logos / CapCut / semi-transparent or floating watermarks, '
            '3) Text banners, white text boxes, burned-in captions or subtitles. '
            'DO NOT include text physically printed on the real product bottle, box, or packaging. '
            'Return ONLY valid JSON: {"boxes": [[ymin, xmin, ymax, xmax], ...]} using 0-1000 normalized coordinates. '
            'Make each box tightly cover the full text/banner including its background box. Return {"boxes": []} if clean.'
        )
    }]
    tmp_dir = Path(tempfile.mkdtemp(prefix='t8_aiwm_'))
    try:
        vf_norm = f'scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h},scale=360:640'
        for i, ts in enumerate(sample_ts):
            img_p = tmp_dir / f'f{i}.jpg'
            subprocess.run(
                [ffmpeg_exe, '-y', '-ss', str(ts), '-i', str(vp), '-frames:v', '1', '-vf', vf_norm, '-q:v', '4', str(img_p)],
                capture_output=True, timeout=20,
            )
            if img_p.exists() and img_p.stat().st_size > 1000:
                parts.append({'inlineData': {'mimeType': 'image/jpeg', 'data': _b64_wm.b64encode(img_p.read_bytes()).decode('ascii')}})
        if len(parts) <= 1:
            return []
        raw = _call_gemini_parts(parts, api_key=api_key, timeout=35)
        if not raw:
            return []
        m = re.search(r'\{.*\}', raw, re.S)
        if not m:
            return []
        jd = json.loads(m.group(0))
        raw_boxes = jd.get('boxes') or []
        px_boxes = []
        for b in raw_boxes:
            if not isinstance(b, (list, tuple)) or len(b) != 4:
                continue
            y1n, x1n, y2n, x2n = [float(v) for v in b]
            if y2n <= y1n or x2n <= x1n:
                continue
            # Bo qua vung qua lon (>45% dien tich khung hinh) de tranh xoa nham san pham
            if ((y2n - y1n) * (x2n - x1n)) / 1_000_000.0 > 0.45:
                continue
            pad_x, pad_y = 14, 12
            x = max(2, min(out_w - 12, int(round(x1n * out_w / 1000.0)) - pad_x))
            y = max(2, min(out_h - 12, int(round(y1n * out_h / 1000.0)) - pad_y))
            x2 = max(x + 8, min(out_w - 2, int(round(x2n * out_w / 1000.0)) + pad_x))
            y2 = max(y + 8, min(out_h - 2, int(round(y2n * out_h / 1000.0)) + pad_y))
            w, h = x2 - x, y2 - y
            if w >= 8 and h >= 8:
                px_boxes.append((x, y, w, h))
        # Gop cac box chong len nhau de tranh delogo chong cheo
        merged = []
        for bx, by, bw, bh in px_boxes:
            did_merge = False
            for idx_m, (mx, my, mw, mh) in enumerate(merged):
                if not (bx + bw < mx - 6 or mx + mw < bx - 6 or by + bh < my - 6 or my + mh < by - 6):
                    nx = max(2, min(bx, mx))
                    ny = max(2, min(by, my))
                    nx2 = min(out_w - 2, max(bx + bw, mx + mw))
                    ny2 = min(out_h - 2, max(by + bh, my + mh))
                    merged[idx_m] = (nx, ny, max(8, nx2 - nx), max(8, ny2 - ny))
                    did_merge = True
                    break
            if not did_merge:
                merged.append((bx, by, bw, bh))
        return merged[:8]
    except Exception:
        return []
    finally:
        try:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        except Exception:
            pass

def _t8_build_delogo_chain(boxes: list[tuple[int, int, int, int]], out_w: int = 720, out_h: int = 1280) -> str:
    parts = []
    for x, y, w, h in (boxes or []):
        cx = max(2, min(out_w - 10, int(x)))
        cy = max(2, min(out_h - 10, int(y)))
        cw = max(6, min(out_w - cx - 2, int(w)))
        ch = max(6, min(out_h - cy - 2, int(h)))
        parts.append(f'delogo=x={cx}:y={cy}:w={cw}:h={ch}:show=0')
    return ','.join(parts)
# === TAB8_AI_VISION_WM_CLEANER_END ===

def _build_mashup_video(
    video_paths: list[Path],
    out_path: Path,
    work_dir: Path,
    target_duration: int,
    sub_text: str,
    cfg: dict[str, Any],
    logo_bytes: bytes | None,
    bgm_path: Path | None,
    sub_cues: list[tuple[float, float, str]] | None = None,
    voice_wav_path: Path | None = None,
    cut_plan_override: list[tuple[Path, float, float, str]] | None = None,
) -> tuple[bool, str]:
    ffmpeg = _get_ffmpeg_exe()
    out_w, out_h = 720, 1280

    if cut_plan_override:
        cut_plan = [(vp, st, ln) for (vp, st, ln, _rsn) in cut_plan_override]
    else:
        fb_plan, _ = _plan_ai_highlight_cuts(
            video_paths=video_paths,
            product_name="",
            target_duration=float(target_duration),
            api_key="",
            work_dir=work_dir,
            use_ai_vision=False,
        )
        cut_plan = [(vp, st, ln) for (vp, st, ln, _rsn) in fb_plan]

    mix_mode = str(cfg.get("bgm_mix_mode") or "Chỉ nhạc nền (Tắt tiếng gốc cho sạch)")
    has_voice = bool(voice_wav_path and voice_wav_path.exists() and voice_wav_path.stat().st_size > 10_000)
    need_src_audio = (not has_voice) and ("Chỉ nhạc nền" not in mix_mode)

    seg_files: list[Path] = []
    seg_errors: list[str] = []
    for idx, (vp, start, actual_len) in enumerate(cut_plan):
        seg_out = work_dir / f"seg_{idx:02d}.mp4"
        _ai_map = cfg.get('_ai_wm_boxes_map') or {}
        _vp_boxes = _ai_map.get(str(vp)) or _ai_map.get(vp.name) or []
        _dl_chain = _t8_build_delogo_chain(_vp_boxes, out_w, out_h)
        vf = (
            f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h}"
            + (f",{_dl_chain}" if _dl_chain else "")
            + ",setsar=1,fps=30,format=yuv420p"
        )
        vp_has_audio = _has_audio_stream(vp) if need_src_audio else False

        def _build_seg_cmd(seek_mode: str, keep_audio: bool) -> list[str]:
            base = [ffmpeg, "-y", "-err_detect", "ignore_err", "-fflags", "+genpts+discardcorrupt"]
            if seek_mode == "fast":
                base += ["-ss", f"{start:.2f}", "-t", f"{actual_len:.2f}", "-i", str(vp)]
            elif seek_mode == "accurate":
                base += ["-i", str(vp), "-ss", f"{start:.2f}", "-t", f"{actual_len:.2f}"]
            else:
                base += ["-i", str(vp), "-t", f"{actual_len:.2f}"]

            if need_src_audio:
                if keep_audio:
                    return base + [
                        "-map", "0:v:0", "-map", "0:a:0?",
                        "-vf", vf,
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                        "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "128k",
                        str(seg_out),
                    ]
                return base + [
                    "-f", "lavfi", "-t", f"{actual_len:.2f}", "-i", "anullsrc=r=44100:cl=stereo",
                    "-map", "0:v:0", "-map", "1:a:0",
                    "-vf", vf,
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "128k",
                    "-shortest",
                    str(seg_out),
                ]
            return base + [
                "-map", "0:v:0", "-an",
                "-vf", vf,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                str(seg_out),
            ]

        ok_seg = False
        last_err = ""
        for seek_m, keep_a in (("fast", vp_has_audio), ("accurate", False), ("zero", False)):
            if seg_out.exists():
                seg_out.unlink(missing_ok=True)
            p = subprocess.run(_build_seg_cmd(seek_m, keep_a), capture_output=True, text=True, timeout=120)
            if p.returncode == 0 and seg_out.exists() and seg_out.stat().st_size > 2_000:
                seg_files.append(seg_out)
                ok_seg = True
                break
            last_err = _extract_ffmpeg_error(p.stderr or p.stdout)
        if not ok_seg:
            sz = vp.stat().st_size if vp.exists() else 0
            seg_errors.append(f"{vp.name} ({sz} bytes): {last_err}")

    if not seg_files:
        return False, "Không chuẩn hóa được đoạn video nguồn nào.\n" + "\n".join(seg_errors[:3])

    concat_txt = work_dir / "concat.txt"
    concat_txt.write_text(
        "\n".join(f"file '{sf.resolve().as_posix()}'" for sf in seg_files),
        encoding="utf-8",
    )
    merged_raw = work_dir / "merged_raw.mp4"
    p_cat = subprocess.run(
        [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(merged_raw)],
        capture_output=True, text=True, timeout=90,
    )
    if p_cat.returncode != 0 or not merged_raw.exists():
        return False, f"Lỗi nối clip:\n{_extract_ffmpeg_error(p_cat.stderr)}"

    video_dur = _get_duration(merged_raw)
    voice_dur = _get_duration(voice_wav_path) if has_voice and voice_wav_path else 0.0
    if has_voice and voice_dur > video_dur + 0.3:
        ext_list = list(seg_files)
        acc_d = video_dur
        i_e = 0
        while acc_d < voice_dur + 0.4 and i_e < 6:
            sf_add = seg_files[i_e % len(seg_files)]
            ext_list.append(sf_add)
            acc_d += _get_duration(sf_add)
            i_e += 1
        concat_txt.write_text(
            "\n".join(f"file '{sf.resolve().as_posix()}'" for sf in ext_list),
            encoding="utf-8",
        )
        subprocess.run(
            [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(merged_raw)],
            capture_output=True, text=True, timeout=90,
        )
        video_dur = _get_duration(merged_raw)

    total_dur = min(video_dur, max(float(target_duration), voice_dur + 0.45)) if has_voice else video_dur

    # CHẶNG A: Dựng hình (Logo + Watermark + Sub khớp mốc giây TTS)
    inputs_v: list[str] = ["-i", str(merged_raw)]
    v_filters: list[str] = []
    last_v = "[0:v]"
    next_idx = 1

    lg_img = _prepare_logo_image(logo_bytes, cfg, (out_w, out_h))
    if lg_img is not None:
        lg_path = work_dir / "overlay_logo.png"
        lg_img.save(lg_path, "PNG")
        inputs_v += ["-i", str(lg_path)]
        m = int(cfg.get("wm_margin", 24))
        pos = "bottom_right"  # Khoa cung goc phai duoi
        if pos == "bottom_right":
            pos_expr = f"W-w-{m}:H-h-{m}"
        elif pos == "bottom_left":
            pos_expr = f"{m}:H-h-{m}"
        elif pos == "top_left":
            pos_expr = f"{m}:{m}"
        else:
            pos_expr = f"W-w-{m}:{m}"
        v_filters.append(f"{last_v}[{next_idx}:v]overlay={pos_expr}:eof_action=repeat:format=auto[vlg]")
        last_v = "[vlg]"
        next_idx += 1

    # === TAB8_CLEAN_WM_AND_OLD_SUB_START ===
    if cfg.get('mirror_video', False):
        v_filters.append(f'{last_v}hflip[vmir]')
        last_v = '[vmir]'
    if cfg.get('clean_wm_corners', True):
        cw = max(16, (int(out_w * 0.96) // 2) * 2)
        ch = max(16, (int(out_h * 0.96) // 2) * 2)
        v_filters.append(f'{last_v}crop={cw}:{ch}:(iw-{cw})/2:(ih-{ch})/2,scale={out_w}:{out_h},setsar=1[vzc]')
        last_v = '[vzc]'
    # === TAB8_CLEAN_WM_AND_OLD_SUB_END ===
    # === TAB8_COMMERCIAL_GRADE_START ===
    _g_idx = int(cfg.get('variant_idx', 0) or 0) % 3
    if _g_idx == 0:
        _eq = 'eq=contrast=1.06:saturation=1.14:brightness=0.02,unsharp=3:3:0.5:3:3:0.0'
    elif _g_idx == 1:
        _eq = 'eq=contrast=1.08:saturation=1.18:brightness=0.015:gamma=1.03,unsharp=3:3:0.4:3:3:0.0'
    else:
        _eq = 'eq=contrast=1.05:saturation=1.12:brightness=0.03,unsharp=3:3:0.6:3:3:0.0'
    v_filters.append(f'{last_v}{_eq}[vgrd]')
    last_v = '[vgrd]'
    # === TAB8_COMMERCIAL_GRADE_END ===

    wm_img = _render_wm_text_image(cfg, (out_w, out_h))
    if wm_img is not None:
        wm_path = work_dir / "overlay_wm.png"
        wm_img.save(wm_path, "PNG")
        inputs_v += ["-loop", "1", "-i", str(wm_path)]
        wm_w, wm_h = wm_img.size
        wm_mode = str(cfg.get("wm_mode") or "Va cạnh màn hình (DVD mượt)")

        if "Cố định" in wm_mode:
            x_e, y_e = "(W-w)/2", "H*0.14"
        elif "elip" in wm_mode.lower():
            p1, p2 = round(random.uniform(0.5, 1.8), 2), round(random.uniform(0.5, 1.8), 2)
            x_e = f"(W-w)/2+(W-w-80)*0.42*sin(t*0.75+{p1})"
            y_e = f"(H-h)/2+(H-h-260)*0.36*cos(t*0.58+{p2})"
        else:
            # Chuyển động va cạnh màn hình mượt chuẩn DVD (chạy thẳng đều, chạm 4 mép bật ngược phản xạ mượt)
            mx = max(4, min(14, (out_w - wm_w) // 2))
            my_top = 36
            my_bot = 155
            if out_h - wm_h - my_top - my_bot < 24:
                my_top, my_bot = 12, 12
            rx = max(2, out_w - wm_w - 2 * mx)
            ry = max(2, out_h - wm_h - my_top - my_bot)

            if "viền" in wm_mode.lower():
                vx = round(random.uniform(135.0, 175.0), 1)
                vy = round(random.uniform(155.0, 200.0), 1)
            else:
                vx = round(random.uniform(95.0, 138.0), 1)
                vy = round(random.uniform(118.0, 165.0), 1)
            sx = round(random.uniform(0.0, 2.0 * rx), 1)
            sy = round(random.uniform(0.0, 2.0 * ry), 1)
            x_e = f"W-w-{mx}"  # Khoa cung goc phai
            y_e = f"H-h-{mx}"  # Khoa cung goc duoi

        v_filters.append(f"{last_v}[{next_idx}:v]overlay=x='{x_e}':y='{y_e}':eof_action=repeat:format=auto[vwm]")
        last_v = "[vwm]"
        next_idx += 1

    if cfg.get("burn_sub", True):
        effective_cues: list[tuple[float, float, str]] = []
        if sub_cues:
            effective_cues = [(t0, min(total_dur, t1), ch) for (t0, t1, ch) in sub_cues if ch.strip() and t0 < total_dur]
        elif sub_text.strip():
            chunks = _split_sub_chunks(sub_text, int(cfg.get("words_per_chunk", 5)))
            if chunks:
                weights = [max(3, len(c)) for c in chunks]
                tw = sum(weights)
                acc_t = 0.0
                for c_i, (ch, w_v) in enumerate(zip(chunks, weights)):
                    d_c = total_dur * (w_v / tw)
                    t1 = total_dur if c_i == len(chunks) - 1 else (acc_t + d_c)
                    effective_cues.append((acc_t, t1, ch))
                    acc_t = t1

        for c_idx, (t0, t1, ch) in enumerate(effective_cues):
            sub_im = _render_sub_overlay_image(ch, cfg, (out_w, out_h))
            sp = work_dir / f"sub_{c_idx:02d}.png"
            sub_im.save(sp, "PNG")
            inputs_v += ["-i", str(sp)]
            out_lbl = f"[vs{c_idx}]"
            v_filters.append(
                f"{last_v}[{next_idx}:v]overlay=0:0:eof_action=repeat:enable='between(t,{max(0.0, t0):.2f},{max(t0+0.1, t1):.2f})':format=auto{out_lbl}"
            )
            last_v = out_lbl
            next_idx += 1

    video_only = work_dir / "video_only.mp4"
    cmd_v = [ffmpeg, "-y"] + inputs_v
    if v_filters:
        cmd_v += ["-filter_complex", ";".join(v_filters), "-map", last_v]
    else:
        cmd_v += ["-map", "0:v:0"]
    cmd_v += [
        "-an",
        "-t", f"{total_dur:.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
        str(video_only),
    ]
    p_v = subprocess.run(cmd_v, capture_output=True, text=True, timeout=240)
    if p_v.returncode != 0 or not video_only.exists() or video_only.stat().st_size < 10_000:
        return False, f"Lỗi chặng dựng hình (Chặng A):\n{_extract_ffmpeg_error(p_v.stderr or p_v.stdout)}"

    # CHẶNG B: Ghép Giọng đọc AI (TTS) + Nhạc nền êm phía sau
    clean_bgm_wav, used_bgm_name = _prepare_clean_bgm_wav(bgm_path, work_dir, total_dur)
    bgm_vol_cfg = max(0.08, min(1.5, float(cfg.get("bgm_vol", 0.26))))
    voice_vol = max(0.5, min(2.0, float(cfg.get("tts_vol", 1.15))))
    fade_out_st = max(0.5, total_dur - 0.8)

    if has_voice and voice_wav_path:
        bgm_under_voice = max(0.0, min(0.50, float(cfg.get("bgm_under_voice_vol", 0.14))))
        if bgm_under_voice > 0.01 and clean_bgm_wav is not None and clean_bgm_wav.exists():
            cmd_a = [
                ffmpeg, "-y",
                "-i", str(video_only),
                "-i", str(voice_wav_path),
                "-i", str(clean_bgm_wav),
                "-filter_complex",
                f"[1:a]apad=whole_dur={total_dur:.2f},atrim=0:{total_dur:.2f},asetpts=PTS-STARTPTS,volume={voice_vol:.2f}[avoice];"
                f"[2:a]atrim=0:{total_dur:.2f},asetpts=PTS-STARTPTS,volume={bgm_under_voice:.2f},afade=t=in:d=0.35,afade=t=out:st={fade_out_st:.2f}:d=0.75[abgm];"
                f"[avoice][abgm]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]",
                "-map", "0:v:0", "-map", "[aout]",
                "-t", f"{total_dur:.2f}",
                "-c:v", "copy",
                "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                "-movflags", "+faststart",
                str(out_path),
            ]
            audio_note = f"Giọng đọc AI + {used_bgm_name}"
        else:
            cmd_a = [
                ffmpeg, "-y",
                "-i", str(video_only),
                "-i", str(voice_wav_path),
                "-filter_complex",
                f"[1:a]apad=whole_dur={total_dur:.2f},atrim=0:{total_dur:.2f},asetpts=PTS-STARTPTS,volume={voice_vol:.2f}[aout]",
                "-map", "0:v:0", "-map", "[aout]",
                "-t", f"{total_dur:.2f}",
                "-c:v", "copy",
                "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                "-movflags", "+faststart",
                str(out_path),
            ]
            audio_note = "Giọng đọc AI (không BGM)"
        p_a = subprocess.run(cmd_a, capture_output=True, text=True, timeout=90)
        if p_a.returncode == 0 and out_path.exists() and out_path.stat().st_size > 15_000:
            return True, audio_note

    if clean_bgm_wav is not None and clean_bgm_wav.exists():
        if "Chỉ nhạc nền" in mix_mode or not _has_audio_stream(merged_raw):
            cmd_a = [
                ffmpeg, "-y",
                "-i", str(video_only),
                "-i", str(clean_bgm_wav),
                "-filter_complex",
                f"[1:a]atrim=0:{total_dur:.2f},asetpts=PTS-STARTPTS,volume={bgm_vol_cfg:.2f},afade=t=in:d=0.35,afade=t=out:st={fade_out_st:.2f}:d=0.75[aout]",
                "-map", "0:v:0", "-map", "[aout]",
                "-t", f"{total_dur:.2f}",
                "-c:v", "copy",
                "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                "-movflags", "+faststart",
                str(out_path),
            ]
        else:
            orig_vol = max(0.0, min(1.5, float(cfg.get("orig_audio_vol", 0.18))))
            cmd_a = [
                ffmpeg, "-y",
                "-i", str(video_only),
                "-i", str(merged_raw),
                "-i", str(clean_bgm_wav),
                "-filter_complex",
                f"[1:a]volume={orig_vol:.2f}[aorig];"
                f"[2:a]atrim=0:{total_dur:.2f},asetpts=PTS-STARTPTS,volume={bgm_vol_cfg:.2f},afade=t=in:d=0.35,afade=t=out:st={fade_out_st:.2f}:d=0.75[abgm];"
                f"[aorig][abgm]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]",
                "-map", "0:v:0", "-map", "[aout]",
                "-t", f"{total_dur:.2f}",
                "-c:v", "copy",
                "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                "-movflags", "+faststart",
                str(out_path),
            ]
        p_a = subprocess.run(cmd_a, capture_output=True, text=True, timeout=90)
        if p_a.returncode == 0 and out_path.exists() and out_path.stat().st_size > 15_000:
            return True, used_bgm_name

    cmd_fb = [
        ffmpeg, "-y",
        "-i", str(video_only),
        "-i", str(merged_raw),
        "-map", "0:v:0", "-map", "1:a:0?",
        "-t", f"{total_dur:.2f}",
        "-c:v", "copy",
        "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "160k",
        "-movflags", "+faststart",
        str(out_path),
    ]
    p_fb = subprocess.run(cmd_fb, capture_output=True, text=True, timeout=90)
    if p_fb.returncode == 0 and out_path.exists() and out_path.stat().st_size > 15_000:
        return True, "(dự phòng tiếng gốc)"
    return False, f"Lỗi chặng ghép âm thanh (Chặng B):\n{_extract_ffmpeg_error(p_fb.stderr or p_fb.stdout)}"


def _upload_mashup_to_gdrive(
    video_path: Path,
    product_name: str,
    script_data: dict[str, Any],
) -> dict[str, Any]:
    """
    Đẩy video lên Google Drive (nhánh 03_Videos_Shopee_Tab8) bằng bản copy riêng
    để tránh rename_video_by_product_name làm mất đường dẫn file gốc, đồng thời trả về link Drive trực tiếp.
    """
    if not video_path.exists() or video_path.stat().st_size < 10_000:
        return {"ok": False, "error": f"File video không tồn tại: {video_path}"}

    safe_stem = re.sub(r"[^a-zA-Z0-9]+", "_", _strip_accents(product_name)).strip("_")[:40] or "video_san_pham"
    ts_tag = time.strftime("%Y%m%d_%H%M%S")
    drive_copy = video_path.parent / f"{safe_stem}_{ts_tag}_gdrive.mp4"
    try:
        shutil.copy2(video_path, drive_copy)
    except Exception:
        drive_copy = video_path

    # Bước 1: Thử đẩy qua hàm bundle chuẩn của hệ thống (nhánh tab8)
    first_err = ""
    try:
        from studio_all_in_one import gdrive_sync as _gds
        if hasattr(_gds, "save_auto_ai_product_bundle_to_gdrive"):
            sig = inspect.signature(_gds.save_auto_ai_product_bundle_to_gdrive)
            kwargs: dict[str, Any] = {"video_path": str(drive_copy), "source_tab": "tab8"}
            if "extra_ctx" in sig.parameters:
                kwargs["extra_ctx"] = {
                    "product_name": product_name,
                    "title": script_data.get("shopee_title", ""),
                    "caption": script_data.get("shopee_caption", ""),
                    "sub_text": script_data.get("sub_text", ""),
                }
            res = _gds.save_auto_ai_product_bundle_to_gdrive(**kwargs)
            if isinstance(res, dict) and res.get("ok"):
                return res
            first_err = str((res or {}).get("error") or "")
    except Exception as _e1:
        first_err = str(_e1)

    # Bước 2: Fallback gọi trực tiếp Google Drive API bằng service/root_id của gdrive_sync (không đổi tên file gốc)
    try:
        from googleapiclient.http import MediaFileUpload
        from studio_all_in_one import gdrive_sync as _gds

        service, raw_root_id = _gds._build_gdrive_oauth_or_sa_service()
        if service is None:
            return {"ok": False, "error": first_err or "Chưa cấu hình kết nối Google Drive trong Admin Cấu Hình / Secrets."}

        root_id = (
            _gds._ensure_valid_root_folder_id(service, raw_root_id)
            if hasattr(_gds, "_ensure_valid_root_folder_id")
            else raw_root_id
        )

        def _get_or_make_dir(parent_id: str, name: str) -> str:
            esc = name.replace("'", "\\'")
            q = f"'{parent_id}' in parents and name = '{esc}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
            found = service.files().list(q=q, fields="files(id)", pageSize=1).execute().get("files", [])
            if found:
                return found[0]["id"]
            created = service.files().create(
                body={"name": name, "mimeType": "application/vnd.google-apps.folder", "parents": [parent_id]},
                fields="id",
            ).execute()
            return created["id"]

        tab_folder_name = "03_Videos_Shopee_Tab8"
        tab_fid = _get_or_make_dir(root_id, tab_folder_name)
        prod_clean = re.sub(r'[\\/:*?"<>|]+', " ", product_name).strip()[:60] or "San_Pham_Shopee"
        prod_folder_name = f"{prod_clean} ({time.strftime('%d-%m-%Y %Hh%M')})"
        prod_fid = _get_or_make_dir(tab_fid, prod_folder_name)

        up_name = f"{safe_stem}_{ts_tag}.mp4"
        media = MediaFileUpload(str(video_path), mimetype="video/mp4", resumable=True)
        uploaded = service.files().create(
            body={"name": up_name, "parents": [prod_fid]},
            media_body=media,
            fields="id, webViewLink",
        ).execute()
        vid_id = uploaded.get("id", "")
        view_url = uploaded.get("webViewLink") or (f"https://drive.google.com/file/d/{vid_id}/view" if vid_id else "")

        # Đẩy kèm file nội dung đăng Shopee (.txt)
        try:
            txt_p = video_path.parent / f"{safe_stem}_noidung.txt"
            txt_p.write_text(
                f"Sản phẩm: {product_name}\n"
                f"Tiêu đề Shopee: {script_data.get('shopee_title', '')}\n\n"
                f"Caption Shopee:\n{script_data.get('shopee_caption', '')}\n\n"
                f"Phụ đề video:\n{script_data.get('sub_text', '')}\n",
                encoding="utf-8",
            )
            service.files().create(
                body={"name": "noi_dung_dang_shopee.txt", "parents": [prod_fid]},
                media_body=MediaFileUpload(str(txt_p), mimetype="text/plain"),
                fields="id",
            ).execute()
        except Exception:
            pass

        return {
            "ok": True,
            "folder_name": f"{tab_folder_name} / {prod_folder_name}",
            "folder_url": f"https://drive.google.com/drive/folders/{prod_fid}",
            "view_url": view_url,
            "name": up_name,
        }
    except Exception as _e2:
        return {"ok": False, "error": f"{first_err} | Fallback Drive API: {_e2}".strip(" |")}
    finally:
        if drive_copy != video_path and drive_copy.exists():
            try:
                drive_copy.unlink(missing_ok=True)
            except Exception:
                pass

# === TAB8_TIKWM_MULTI_SEARCH_START ===
import json as _ms_json
import re as _ms_re
import subprocess as _ms_sub
import sys as _ms_sys
import time as _ms_time
import unicodedata as _ms_ud
import urllib.parse as _ms_up
import requests as _ms_req

def _ms_norm(s: str) -> str:
    s = _ms_ud.normalize('NFD', str(s or ''))
    s = ''.join(ch for ch in s if _ms_ud.category(ch) != 'Mn')
    s = s.replace('\u0111', 'd').replace('\u0110', 'D')
    return _ms_re.sub(r'[^a-z0-9\s]+', ' ', s.lower()).strip()

def _ms_query_tokens(query: str) -> list[str]:
    raw = [t for t in _ms_norm(query).split() if len(t) >= 2]
    stops = {'review', 'chinh', 'hang', 'gia', 're', 'shopee', 'tiktok', 'video', 'cho', 'cua', 'va', 'mua', 'san', 'pham', 'shorts'}
    filtered = [t for t in raw if t not in stops]
    return filtered if filtered else raw

def _ms_match_score(query: str, title: str) -> int:
    toks = _ms_query_tokens(query)
    if not toks:
        return 1
    tn = _ms_norm(title)
    if not tn:
        return 0
    hits = sum(1 for t in toks if t in tn)
    if len(toks) == 1:
        return 2 if hits == 1 else 0
    if hits == len(toks):
        return 3
    if hits >= max(1, (len(toks) + 1) // 2):
        return 1
    return 0

def _ms_extract_vid_id(url: str) -> str:
    m = _ms_re.search(r'/video/(\d{10,22})', str(url or ''))
    if m:
        return m.group(1)
    m2 = _ms_re.search(r'(?:v=|/shorts/|youtu\.be/)([A-Za-z0-9_-]{11})', str(url or ''))
    return m2.group(1) if m2 else ''

def _ms_search_tikwm_api(query: str, count: int = 16) -> list[dict]:
    out = []
    q_clean = str(query or '').strip()
    if not q_clean:
        return out
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
        'Accept': 'application/json, text/plain, */*',
        'Referer': 'https://www.tikwm.com/',
    }
    seen_ids = set()
    try:
        r = _ms_req.post(
            'https://www.tikwm.com/api/feed/search',
            data={'keywords': q_clean, 'count': str(count), 'cursor': '0', 'HD': '1'},
            headers=headers,
            timeout=14,
        )
        if r.status_code == 200:
            vids = (((r.json() or {}).get('data') or {}).get('videos')) or []
            for v in vids:
                vid = str(v.get('video_id') or v.get('aweme_id') or '').strip()
                if not vid or vid in seen_ids:
                    continue
                dur = float(v.get('duration') or 0)
                if dur > 0 and (dur < 4 or dur > 180):
                    continue
                title = str(v.get('title') or '').strip()
                score = _ms_match_score(q_clean, title)
                if score <= 0:
                    continue
                uid = str(((v.get('author') or {}).get('unique_id')) or 'tiktok').strip()
                play_url = str(v.get('hdplay') or v.get('play') or '').strip()
                seen_ids.add(vid)
                out.append({
                    'url': f'https://www.tiktok.com/@{uid}/video/{vid}',
                    'title': title or q_clean,
                    'source': 'tikwm_api',
                    'play': play_url,
                    '_score': score,
                })
    except Exception:
        pass
    out.sort(key=lambda x: x.get('_score', 0), reverse=True)
    return out

def _ms_search_bing_ddg(query: str, max_items: int = 12) -> list[dict]:
    out = []
    seen_ids = set()
    q_enc = _ms_up.quote_plus(f'site:tiktok.com "/video/" {query}')
    urls = [
        ('bing_vn', f'https://www.bing.com/search?q={q_enc}&count=20&mkt=vi-VN&setlang=vi'),
        ('ddg_vn', f'https://html.duckduckgo.com/html/?q={q_enc}&kl=vn-vi'),
    ]
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36',
        'Accept-Language': 'vi-VN,vi;q=0.9,en;q=0.7',
    }
    for src_name, u in urls:
        try:
            r = _ms_req.get(u, headers=headers, timeout=14)
            if r.status_code != 200:
                continue
            html_txt = _ms_up.unquote(r.text or '')
            for m in _ms_re.finditer(r'https://(?:www\.)?tiktok\.com/@[A-Za-z0-9_\.]+/video/\d{10,22}', html_txt):
                vu = m.group(0)
                vid = _ms_extract_vid_id(vu)
                if not vid or vid in seen_ids:
                    continue
                seen_ids.add(vid)
                out.append({'url': vu, 'title': query, 'source': src_name, '_score': 1})
                if len(out) >= max_items:
                    return out
        except Exception:
            continue
    return out

def _ms_search_yt_shorts(query: str, max_items: int = 10) -> list[dict]:
    out = []
    seen = set()
    q_clean = str(query or '').strip()
    if not q_clean:
        return out
    toks = _ms_query_tokens(q_clean)
    q_list = [f'{q_clean} shorts', f'review {q_clean} shorts']
    if len(toks) >= 3:
        q_list.append(f'{" ".join(toks[-2:])} shorts')
    for q_try in q_list:
        try:
            cmd = [
                _ms_sys.executable, '-m', 'yt_dlp',
                '--flat-playlist', '--dump-json', '--no-warnings', '--quiet',
                f'ytsearch10:{q_try}',
            ]
            p_res = _ms_sub.run(cmd, capture_output=True, text=True, timeout=25)
            for line in (p_res.stdout or '').splitlines():
                line = line.strip()
                if not line.startswith('{'):
                    continue
                try:
                    jd = _ms_json.loads(line)
                except Exception:
                    continue
                vid = str(jd.get('id') or '').strip()
                if not vid or vid in seen:
                    continue
                dur = float(jd.get('duration') or 0)
                if dur > 0 and (dur < 5 or dur > 120):
                    continue
                title = str(jd.get('title') or '').strip()
                score = _ms_match_score(q_clean, title)
                if score <= 0:
                    continue
                url = str(jd.get('url') or jd.get('webpage_url') or f'https://www.youtube.com/watch?v={vid}')
                if not url.startswith('http'):
                    url = f'https://www.youtube.com/watch?v={vid}'
                is_short = ('/shorts/' in url) or (0 < dur <= 65)
                seen.add(vid)
                out.append({
                    'url': url,
                    'title': title or q_clean,
                    'source': 'yt_shorts' if is_short else 'youtube',
                    '_score': score + (2 if is_short else 0),
                    'match_pct': min(100, max(70, score * 30)),
                    'match_score': min(100, max(70, score * 30)),
                    'relevance_pct': min(100, max(70, score * 30)),
                })
        except Exception:
            continue
        if len(out) >= max_items:
            break
    out.sort(key=lambda x: x.get('_score', 0), reverse=True)
    return out[:max_items]

_ms_orig_search = _search_tiktok_videos
def _search_tiktok_videos(query: str, max_results: int = 8, auto_expand: bool = True) -> list[dict]:
    target_n = max(int(max_results or 8), 8)
    combined = []
    seen_ids = set()
    def _add_items(lst):
        for it in (lst or []):
            vu = str(it.get('url') or '').strip()
            vid = _ms_extract_vid_id(vu) or vu
            if not vid or vid in seen_ids:
                continue
            seen_ids.add(vid)
            combined.append(it)
    _add_items(_ms_search_tikwm_api(query, count=max(16, target_n * 2)))
    if len(combined) < target_n:
        _add_items(_ms_search_bing_ddg(query, max_items=target_n))
    if len(combined) < target_n:
        try:
            _add_items(_ms_orig_search(query, max_results=target_n, auto_expand=auto_expand))
        except Exception:
            pass
    if len(combined) < target_n:
        _add_items(_ms_search_yt_shorts(query, max_items=max(10, target_n)))
    return combined[:max(target_n, 12)]

_ms_orig_download = _download_video
def _ms_get_yt_cookie_file() -> str:
    try:
        c_local = ROOT_DIR / 'cookies.txt'
        if c_local.exists() and c_local.stat().st_size > 100:
            txt = c_local.read_text(encoding='utf-8', errors='ignore').lower()
            if 'youtube.com' in txt:
                return str(c_local)
    except Exception:
        pass
    try:
        sec_ck = str(st.secrets.get('YOUTUBE_COOKIES', '') or '').strip()
        if sec_ck and 'youtube.com' in sec_ck.lower():
            ck_tmp = Path(tempfile.gettempdir()) / 'yt_sec_cookies.txt'
            ck_tmp.write_text(sec_ck, encoding='utf-8')
            return str(ck_tmp)
    except Exception:
        pass
    return ''

def _ms_download_yt_pytubefix(vu: str, out_path: Path) -> tuple[bool, str]:
    try:
        from pytubefix import YouTube
    except Exception as ex:
        return False, f'pytubefix unavailable: {ex}'
    last_err = ''
    for cl in ('WEB', 'TV', 'ANDROID_VR', 'MWEB'):
        try:
            yt = YouTube(vu, client=cl)
            st_list = (
                yt.streams.filter(progressive=True, file_extension='mp4').order_by('resolution').desc().all()
                or yt.streams.filter(only_video=True, file_extension='mp4').order_by('resolution').desc().all()
                or yt.streams.filter(only_video=True).order_by('resolution').desc().all()
            )
            if not st_list:
                last_err = f'pytubefix({cl}): no streams'
                continue
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.unlink(missing_ok=True)
            st_list[0].download(output_path=str(out_path.parent), filename=out_path.name)
            if out_path.exists() and out_path.stat().st_size > 80_000:
                return True, f'pytubefix:{cl}'
        except Exception as ex:
            last_err = f'pytubefix({cl}): {ex}'
    return False, last_err

def _download_video(item: dict, out_path: Path) -> bool:
    vu = str((item or {}).get('url') or '').strip()
    play_url = str((item or {}).get('play') or '').strip()
    if play_url.startswith('http'):
        try:
            r = _ms_req.get(
                play_url,
                headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36'},
                timeout=35, stream=True,
            )
            if r.status_code == 200:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                with open(out_path, 'wb') as f:
                    for chunk in r.iter_content(chunk_size=131072):
                        if chunk:
                            f.write(chunk)
                if out_path.exists() and out_path.stat().st_size > 80_000:
                    if b'ftyp' in out_path.read_bytes()[:32]:
                        return True
                out_path.unlink(missing_ok=True)
        except Exception:
            out_path.unlink(missing_ok=True)

    if 'youtube.com' in vu or 'youtu.be' in vu:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        ff_exe = _get_ffmpeg_exe()
        ck_file = _ms_get_yt_cookie_file()
        fmt_video = 'bv*[ext=mp4][height<=1280]+ba[ext=m4a]/b[ext=mp4][height<=1280]/bv*[height<=1280]/b/bv*'
        attempts = []
        if ck_file:
            attempts.append(('', fmt_video, True))
            attempts.append(('tv,web', fmt_video, True))
        attempts += [
            ('', fmt_video, False),
            ('tv_simply,web', fmt_video, False),
            ('web_safari', 'bv*+ba/b/bv*', False),
            ('mweb', 'b/bv*', False),
        ]
        last_err = ''
        for cl_name, fmt_str, use_ck in attempts:
            try:
                for old_f in out_path.parent.glob(f'{out_path.stem}.*'):
                    old_f.unlink(missing_ok=True)
                tpl = str(out_path.with_suffix('')) + '.%(ext)s'
                cmd = [
                    _ms_sys.executable, '-m', 'yt_dlp',
                    '--no-playlist', '--no-warnings', '--force-ipv4', '--no-part',
                    '--ffmpeg-location', str(ff_exe),
                    '--merge-output-format', 'mp4',
                    '-o', tpl,
                ]
                if cl_name:
                    cmd += ['--extractor-args', f'youtube:player_client={cl_name}']
                if fmt_str:
                    cmd += ['-f', fmt_str]
                if use_ck and ck_file:
                    cmd += ['--cookies', ck_file]
                cmd.append(vu)
                res = _ms_sub.run(cmd, capture_output=True, text=True, timeout=75)
                cands = [f for f in out_path.parent.glob(f'{out_path.stem}.*') if f.is_file() and f.stat().st_size > 80_000 and not f.name.endswith('.part')]
                if cands:
                    got = cands[0]
                    if got != out_path:
                        got.replace(out_path)
                    return True
                lines_err = [x for x in (res.stderr or res.stdout or '').splitlines() if x.strip()]
                last_err = lines_err[-1] if lines_err else f'yt-dlp({cl_name or "default"}) failed'
            except Exception as ex:
                last_err = str(ex)
        ok_pt, pt_info = _ms_download_yt_pytubefix(vu, out_path)
        if ok_pt:
            return True
        try:
            _LAST_DOWNLOAD_ERRORS.append(f'{vu}: {last_err} | {pt_info}')
        except Exception:
            pass
        return False

    return _ms_orig_download(item, out_path)
# === TAB8_TIKWM_MULTI_SEARCH_END ===


# === TAB8_SHOPEE_DIRECT_START ===
import json as _sh_json
import re as _sh_re
import requests as _sh_req

_SH_HDR_PC = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
    'Accept-Language': 'vi-VN,vi;q=0.9,en;q=0.8',
}
# Khi khong co Playwright/myadlibrary (vd tren Cloud), uu tien RAW 720x1280 (26.96s) -> DEFAULT 540x960 (26.96s)
_SH_CLEAN_ORDER = ['raw', 'default']

def _sh_extract_links(raw_text: str) -> list[str]:
    if not raw_text:
        return []
    urls = _sh_re.findall(r'https?://[^\s"\'<>]+', str(raw_text))
    out, seen = [], set()
    for u in urls:
        u = u.strip().rstrip('.,);]')
        low = u.lower()
        if any(d in low for d in ('shp.ee', 'shopee.', 'susercontent.com')) and u not in seen:
            seen.add(u)
            out.append(u)
    return out

def _sh_clean_caption_text(cap: str) -> str:
    txt = str(cap or '').strip()
    txt = _sh_re.sub(r'#(?:sponsoredcontent|luotvuimualien|shopeecreator|shopeevideo|shopee|viral|xuhuong|fyp)\b', '', txt, flags=_sh_re.I)
    txt = _sh_re.sub(r'\s+', ' ', txt).strip(' |,-')
    return txt

def _sh_collect_clean_urls(obj, found: list[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            if isinstance(v, str) and v.startswith('http') and '.mp4' in v.lower():
                if any(tag in kl for tag in ('nowatermark', 'no_watermark', 'origin', 'raw', 'clean')) and 'watermark' not in kl.replace('nowatermark', '').replace('no_watermark', ''):
                    found.append(v)
            else:
                _sh_collect_clean_urls(v, found)
    elif isinstance(obj, list):
        for it in obj:
            _sh_collect_clean_urls(it, found)

def _sh_build_cdn_candidates(wm_url: str, extra_clean: list[str]) -> tuple[list[tuple[str, bool]], dict[str, str]]:
    cands: list[tuple[str, bool]] = []
    tiers: dict[str, str] = {}

    def _add(u: str, is_wm: bool, tier: str) -> None:
        u = str(u or '').strip()
        if u and u.startswith('http') and all(u != x[0] for x in cands):
            cands.append((u, is_wm))
            tiers[u] = tier

    for u in extra_clean:
        _add(u, False, 'shopee_clean_meta')
    no_q = str(wm_url or '').split('?', 1)[0].strip()
    m_base = _sh_re.sub(r'\.\d{8,}\.\d+\.mp4$', '', no_q)
    if m_base != no_q and m_base.startswith('http'):
        mapping = {
            'raw': (m_base + '.mp4', False, 'shopee_raw_720p'),
            'default': (m_base + '.default.mp4', False, 'shopee_default_540p'),
        }
        for key in _SH_CLEAN_ORDER:
            item_m = mapping.get(key)
            if item_m:
                _add(*item_m)
    elif no_q.lower().endswith('.mp4'):
        _add(no_q, True, 'shopee_direct_mp4')
    if wm_url:
        _add(wm_url, True, 'shopee_wm_480p')
    return cands, tiers

def _sh_fetch_myad_batch(links: list[str]) -> tuple[dict[str, dict], str]:
    target_links = [lk for lk in links if any(d in lk.lower() for d in ('shp.ee', 'shopee.'))]
    if not target_links:
        return {}, ''
    try:
        from playwright.sync_api import sync_playwright
    except Exception as ex:
        return {}, f'playwright_unavailable: {ex}'

    results: dict[str, dict] = {}
    err_note = ''
    try:
        with sync_playwright() as p:
            import shutil as _sh_shutil
            _launch_args = ['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu']
            _exe_cands = [None]
            for _nm in ('chromium', 'chromium-browser', 'google-chrome'):
                _wp = _sh_shutil.which(_nm)
                if _wp and _wp not in _exe_cands:
                    _exe_cands.append(_wp)
            for _fixp in ('/usr/bin/chromium', '/usr/bin/chromium-browser', '/usr/bin/google-chrome'):
                if Path(_fixp).exists() and _fixp not in _exe_cands:
                    _exe_cands.append(_fixp)
            br = None
            _last_lex = None
            for _exep in _exe_cands:
                try:
                    _kw = {'headless': True, 'args': _launch_args}
                    if _exep:
                        _kw['executable_path'] = _exep
                    br = p.chromium.launch(**_kw)
                    break
                except Exception as _ex_l:
                    _last_lex = _ex_l
            if br is None:
                return {}, f'playwright_launch_err: {_last_lex}'
            try:
                pg = br.new_page(user_agent=_SH_HDR_PC['User-Agent'])
                for lk in target_links:
                    try:
                        pg.goto('https://myadlibrary.com/shopee-video-downloader', wait_until='networkidle', timeout=35000)
                        inp = pg.locator("input[placeholder*='Shopee link' i]").first
                        inp.wait_for(state='visible', timeout=15000)
                        inp.fill(lk)
                        with pg.expect_response(
                            lambda r: 'social-download' in r.url and r.request.method == 'POST',
                            timeout=25000,
                        ) as resp_info:
                            pg.locator("button:has-text('Find media')").first.click()
                        jd = resp_info.value.json()
                        if jd.get('code') != 100000:
                            err_note = f"myad_code_{jd.get('code')}: {jd.get('message', '')}"
                            continue
                        data_obj = jd.get('data') or {}
                        raw_items = (data_obj.get('raw') or {}).get('items') or []
                        data_list = data_obj.get('data') or []
                        author = str((data_obj.get('author') or {}).get('name') or '').strip()

                        urls_tiered: list[tuple[str, str]] = []
                        if raw_items:
                            ri0 = raw_items[0] or {}
                            no_wm = str(ri0.get('noWatermarkUrl') or '').strip()
                            if no_wm.startswith('http'):
                                urls_tiered.append((no_wm, 'myadlib_720p'))
                            fmts = [f for f in (ri0.get('formats') or []) if isinstance(f, dict) and str(f.get('url') or '').startswith('http')]
                            fmts.sort(key=lambda x: int(x.get('bitrate') or 0), reverse=True)
                            for fm in fmts:
                                q_lbl = str(fm.get('quality') or 'fmt').lower()
                                urls_tiered.append((str(fm['url']).strip(), f'myadlib_{q_lbl}'))
                        if data_list:
                            mv = str((data_list[0] or {}).get('video') or '').strip()
                            if mv.startswith('http'):
                                urls_tiered.append((mv, 'myadlib_cdn'))
                        if urls_tiered:
                            results[lk] = {'urls_tiered': urls_tiered, 'author': author}
                    except Exception as ex_one:
                        err_note = f'myad_link_err: {ex_one}'
            finally:
                br.close()
    except Exception as ex_br:
        return {}, f'playwright_launch_err: {ex_br}'
    return results, err_note

def _sh_resolve_clean_mp4(url: str) -> dict:
    u = str(url or '').strip()
    if not u:
        return {}
    if '.mp4' in u.lower() and 'susercontent.com' in u.lower():
        is_wm = bool(_sh_re.search(r'\.\d{8,}\.\d+\.mp4', u.split('?', 1)[0]))
        cands, tiers = _sh_build_cdn_candidates(u, []) if is_wm else ([(u, False)], {u: 'shopee_direct_mp4'})
        return {
            'play': cands[0][0],
            'candidates': cands,
            'tiers': tiers,
            'title': 'Shopee Video sạch',
            'author': '',
            'is_watermarked': cands[0][1],
        }
    try:
        r = _sh_req.get(u, headers=_SH_HDR_PC, allow_redirects=True, timeout=20)
        txt = r.text or ''
        wm_url, cap, author = '', '', ''
        extra_clean: list[str] = []
        m_nd = _sh_re.search(r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>', txt, flags=_sh_re.S | _sh_re.I)
        if m_nd:
            try:
                nd = _sh_json.loads(m_nd.group(1))
                _sh_collect_clean_urls(nd, extra_clean)
                pp = ((nd.get('props') or {}).get('pageProps') or {})
                vi = ((pp.get('mediaInfo') or {}).get('video') or {})
                ui = ((pp.get('mediaInfo') or {}).get('userInfo') or {})
                wm_url = str(vi.get('watermarkVideoUrl') or '').strip()
                cap = _sh_clean_caption_text(vi.get('caption') or '')
                author = str(ui.get('videoUserName') or '').strip()
            except Exception:
                pass
        if not wm_url:
            norm_txt = txt.replace('\\u002F', '/').replace('\\/', '/')
            mp4s = _sh_re.findall(r'https?://[^\s"\'<>\\]+\.mp4[^\s"\'<>\\]*', norm_txt)
            mp4s.sort(key=lambda x: (0 if 'susercontent.com' in x.lower() else 1, len(x)))
            wm_url = mp4s[0] if mp4s else ''
        if not cap:
            m_desc = _sh_re.search(r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)', txt, flags=_sh_re.I)
            if m_desc:
                cap = _sh_clean_caption_text(m_desc.group(1).split('|')[0])
        cands, tiers = _sh_build_cdn_candidates(wm_url, extra_clean)
        if cands:
            return {
                'play': cands[0][0],
                'candidates': cands,
                'tiers': tiers,
                'title': cap or 'Shopee Video sạch',
                'author': author,
                'is_watermarked': cands[0][1],
            }
    except Exception:
        pass
    return {}

def _sh_search_direct(raw_links_text: str) -> tuple[list[dict], list[str]]:
    sh_links = _sh_extract_links(raw_links_text)
    if not sh_links:
        return [], []
    myad_map, _myad_err = _sh_fetch_myad_batch(sh_links)
    items, errs = [], []
    for idx, lk in enumerate(sh_links, 1):
        meta = _sh_resolve_clean_mp4(lk) or {}
        cands = list(meta.get('candidates') or [])
        tiers = dict(meta.get('tiers') or {})
        author = str(meta.get('author') or '')

        myad_info = myad_map.get(lk)
        if myad_info:
            if not author and myad_info.get('author'):
                author = str(myad_info['author'])
            prepended: list[tuple[str, bool]] = []
            seen_u = set()
            for mu, mtier in (myad_info.get('urls_tiered') or []):
                if mu and mu not in seen_u:
                    seen_u.add(mu)
                    prepended.append((mu, False))
                    tiers[mu] = mtier
            for cu, cwm in cands:
                if cu not in seen_u:
                    seen_u.add(cu)
                    prepended.append((cu, cwm))
            cands = prepended

        if cands:
            items.append({
                'url': lk,
                'play': cands[0][0],
                'candidates': cands,
                'tiers': tiers,
                'title': meta.get('title') or f'Shopee Video #{idx}',
                'author': author,
                'source': 'myadlib_clean' if myad_info else 'shopee_clean',
                'score': 1.0,
                'match_score': 100,
                'match_pct': 100,
                'relevance_pct': 100,
                '_score': 10,
                'is_watermarked': bool(cands[0][1]),
            })
        else:
            extra_e = f' ({_myad_err})' if _myad_err else ''
            errs.append(f'{lk}: Không bóc được link MP4 sạch từ Shopee Video này{extra_e}')
    return items, errs

_sh_prev_search = _search_tiktok_videos
def _search_tiktok_videos(query: str, max_results: int = 8, auto_expand: bool = True, shopee_links_raw: str = '') -> list[dict]:
    sh_src = str(shopee_links_raw or '').strip()
    if not sh_src:
        try:
            sh_src = str(st.session_state.get('tab8_shopee_links_raw', '') or '').strip()
        except Exception:
            sh_src = ''
    items, errs = _sh_search_direct(sh_src or (query if _sh_extract_links(query) else ''))
    if errs:
        try:
            _LAST_DOWNLOAD_ERRORS.extend(errs)
        except Exception:
            pass
    if items:
        return items
    return _sh_prev_search(query, max_results=max_results, auto_expand=auto_expand)

_sh_prev_download = _download_video
def _download_video(item: dict, out_path: Path) -> bool:
    vu = str((item or {}).get('url') or '').strip()
    play_u = str((item or {}).get('play') or '').strip()
    is_shopee = any(d in (vu + ' ' + play_u).lower() for d in ('shp.ee', 'shopee.', 'susercontent.com', 'creative-storage.com'))
    if is_shopee:
        cands = list((item or {}).get('candidates') or [])
        tiers = dict((item or {}).get('tiers') or {})
        if not cands:
            meta = _sh_resolve_clean_mp4(vu or play_u)
            cands = list(meta.get('candidates') or [])
            tiers.update(meta.get('tiers') or {})
        if not cands and play_u.startswith('http'):
            cands = [(play_u, False)]
        last_err = ''
        for dl_u, is_wm in cands:
            try:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.unlink(missing_ok=True)
                with _sh_req.get(dl_u, headers=_SH_HDR_PC, timeout=60, stream=True) as r:
                    if r.status_code != 200:
                        last_err = f'HTTP {r.status_code} ({dl_u.split("/")[-1]})'
                        continue
                    total = 0
                    max_bytes = 120 * 1024 * 1024
                    with open(out_path, 'wb') as f:
                        for chunk in r.iter_content(chunk_size=262144):
                            if not chunk:
                                continue
                            total += len(chunk)
                            if total > max_bytes:
                                last_err = 'File Shopee vượt giới hạn 120MB'
                                total = -1
                                break
                            f.write(chunk)
                if total > 50_000 and out_path.exists() and b'ftyp' in out_path.read_bytes()[:64]:
                    item['used_url'] = dl_u
                    item['used_tier'] = tiers.get(dl_u, 'shopee_unknown')
                    item['used_watermarked'] = bool(is_wm)
                    return True
                out_path.unlink(missing_ok=True)
                if not last_err:
                    last_err = f'File rỗng/lỗi ({dl_u.split("/")[-1]})'
            except Exception as ex:
                out_path.unlink(missing_ok=True)
                last_err = f'{dl_u.split("/")[-1]}: {ex}'
        try:
            _LAST_DOWNLOAD_ERRORS.append(f'{vu}: {last_err or "Không tải được MP4 Shopee"}')
        except Exception:
            pass
        return False
    return _sh_prev_download(item, out_path)
# === TAB8_SHOPEE_DIRECT_END ===

# === TAB8_AUTO_TRIM_OUTRO_START ===
def _t8_trim_black_outro(vp: Path) -> tuple[Path, float]:
    try:
        import numpy as _np_tr
        from PIL import Image as _Img_tr
        dur = float(_get_duration(vp) or 0.0)
        if dur < 6.0 or not vp.exists():
            return vp, 0.0
        ffmpeg_exe = _get_ffmpeg_exe()
        def _is_black_frame(ts: float) -> bool:
            with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tf:
                img_p = Path(tf.name)
            try:
                subprocess.run(
                    [ffmpeg_exe, '-y', '-ss', f'{ts:.2f}', '-i', str(vp), '-frames:v', '1', '-vf', 'scale=90:160', str(img_p)],
                    capture_output=True, timeout=15,
                )
                if not img_p.exists() or img_p.stat().st_size < 100:
                    return False
                arr = _np_tr.asarray(_Img_tr.open(img_p).convert('L'), dtype=_np_tr.float32)
                dark_ratio = float((arr < 24.0).mean())
                return bool(dark_ratio >= 0.85 and float(arr.mean()) < 28.0)
            except Exception:
                return False
            finally:
                img_p.unlink(missing_ok=True)
        tail_ts = max(0.5, dur - 0.5)
        if not _is_black_frame(tail_ts):
            return vp, 0.0
        min_keep = max(4.0, dur - 5.5)
        cut_at = tail_ts
        ts = tail_ts - 0.4
        while ts >= min_keep:
            if _is_black_frame(ts):
                cut_at = ts
                ts -= 0.4
            else:
                break
        clean_end = max(4.0, cut_at - 0.15)
        trimmed = dur - clean_end
        if trimmed < 0.6:
            return vp, 0.0
        out_p = vp.with_name(vp.stem + '_nocapcut.mp4')
        res = subprocess.run(
            [ffmpeg_exe, '-y', '-i', str(vp), '-t', f'{clean_end:.2f}', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '20', '-c:a', 'aac', '-b:a', '128k', str(out_p)],
            capture_output=True, text=True, timeout=90,
        )
        if res.returncode == 0 and out_p.exists() and out_p.stat().st_size > 50_000:
            return out_p, round(trimmed, 2)
        out_p.unlink(missing_ok=True)
    except Exception:
        pass
    return vp, 0.0
# === TAB8_AUTO_TRIM_OUTRO_END ===


# ========================== GIAO DIỆN STREAMLIT ==========================

st.title("🔥 Auto Product Mashup — Shopee Affiliate Sạch")
st.caption("Chỉ cần nhập tên sản phẩm → Tự tìm đúng video TikTok của sản phẩm (lọc bằng caption thật) → Ghép 9:16 + Sub chuẩn TikTok + Logo góc dưới phải + Watermark chạy + Nhạc nền.")


# === TAB8_SHOPEE_UI_START ===
st.text_area(
    '🛒 Dán link Shopee Video gốc (tự tải sạch không logo — khuyên dùng, mỗi dòng 1 link vn.shp.ee/... hoặc để trống để tự tìm)',
    key='tab8_shopee_links_raw',
    height=95,
    placeholder='https://vn.shp.ee/axoptgts?...\nhttps://vn.shp.ee/... (dán 2-4 link video đẹp của sản phẩm để mix 3 biến thể chuẩn 100%)',
)
# === TAB8_SHOPEE_UI_END ===

all_presets, default_preset_name = _load_all_presets()
preset_names = list(all_presets.keys())
if "p8_active_preset" not in st.session_state or st.session_state["p8_active_preset"] not in preset_names:
    st.session_state["p8_active_preset"] = default_preset_name

col_top1, col_top2 = st.columns([2, 1])
with col_top1:
    product_name = st.text_input(
        "Tên sản phẩm cần làm video",
        placeholder="VD: Sữa hạt lợi sữa Cari Mum, Nồi chiên không dầu Lock&Lock...",
    )
with col_top2:
    selected_preset = st.selectbox(
        "Preset cấu hình dùng chung (Auto Shopee / Remix AI)",
        options=preset_names,
        index=preset_names.index(st.session_state["p8_active_preset"]),
        key="p8_preset_select",
    )
    st.session_state["p8_active_preset"] = selected_preset

cfg = _get_preset_merged_cfg(selected_preset)
bgms = _list_all_bgms()

c_opt1, c_opt2, c_opt3 = st.columns(3)
with c_opt1:
    num_videos = st.slider("Số video TikTok cần tìm & cắt ghép", 2, 6, 4)
with c_opt2:
    target_duration = st.slider("Thời lượng video đầu ra (giây)", 15, 45, 25)
with c_opt3:
    gemini_key_input = st.text_input("Gemini API Key (để trống tự lấy từ cấu hình)", type="password")

num_variants = st.slider(
    'S\u1ed1 bi\u1ebfn th\u1ec3 video c\u1ea7n xu\u1ea5t (kh\u00e1c nhau <50% tr\u00f9ng l\u1eb7p: \u0111\u1ea3o c\u1ea3nh, l\u1eadt ngang, \u0111\u1ed5i hook & nh\u1ea1c)',
    1, 5, 3, key='p8_num_variants'
)

# Panel chỉnh Watermark + Logo + Sub + BGM đồng bộ & có nút Lưu Preset
with st.expander("🎨 Cấu hình Watermark, Logo góc dưới phải, Sub chuẩn TikTok & Âm thanh nền (tự chỉnh & Lưu)", expanded=False):
    col_cfg, col_prev = st.columns([1.8, 1.0])
    with col_cfg:
        st.markdown("**1. Logo thương hiệu (mặc định góc phải dưới cùng)**")
        lg_c1, lg_c2, lg_c3 = st.columns(3)
        pos_options = ["bottom_right", "bottom_left", "top_right", "top_left"]
        pos_labels = {
            "bottom_right": "Góc dưới phải (Chuẩn)",
            "bottom_left": "Góc dưới trái",
            "top_right": "Góc trên phải",
            "top_left": "Góc trên trái", "custom": " Tùy chỉnh X/Y"
        }
        pos = "bottom_right"  # Khoa cung goc phai duoi
        cur_pos = "bottom_right"  # Khoa cung goc phai duoi
        if cur_pos not in pos_options:
            cur_pos = "bottom_right"
        with lg_c1:
            cfg["wm_logo_pos"] = st.selectbox(
                "Vị trí Logo",
                pos_options,
                index=pos_options.index(cur_pos),
                format_func=lambda x: pos_labels[x],
            )
            # Thanh truot X / Y hien luon de keo cho chuan tren khung xem truoc
            _preset_xy = {"top_left": (4, 4), "top_right": (96, 4), "bottom_left": (4, 92), "bottom_right": (82, 84)}
            _def_x, _def_y = _preset_xy.get(str(cfg.get("wm_logo_pos") or "bottom_right"), (int(cfg.get("wm_logo_x", 82)), int(cfg.get("wm_logo_y", 84))))
            cfg["wm_logo_use_xy"] = st.checkbox("Khóa vị trí Logo theo thanh X / Y bên dưới", value=bool(cfg.get("wm_logo_use_xy", cfg["wm_logo_pos"] == "custom")), key="p8_logo_use_xy")
            _lpc1, _lpc2 = st.columns(2)
            cfg["wm_logo_x"] = _lpc1.slider("Logo X (%)", 0, 100, int(cfg.get("wm_logo_x", _def_x)), key="p8_logo_x")
            cfg["wm_logo_y"] = _lpc2.slider("Logo Y (%)", 0, 100, int(cfg.get("wm_logo_y", _def_y)), key="p8_logo_y")
            if cfg["wm_logo_use_xy"]:
                cfg["wm_logo_pos"] = "custom"
        with lg_c2:
            cfg["wm_logo_w"] = st.slider("Cỡ Logo (% chiều rộng)", 8, 30, int(cfg.get("wm_logo_w", 15)), key="p8_wm_logo_w_l3593")
        with lg_c3:
            cfg["wm_logo_opacity"] = st.slider("Độ mờ Logo (%)", 10, 100, int(cfg.get("wm_logo_opacity", 75)))

        up_logo = st.file_uploader("Đổi Logo PNG khác (để trống sẽ tự dùng Logo mặc định của hệ thống)", type=["png", "jpg", "jpeg"])
        up_logo_bytes = up_logo.getvalue() if up_logo is not None else None
        active_logo_bytes, logo_source_label = _resolve_logo_bytes(cfg, up_logo_bytes)
        st.caption(f"Logo đang nạp: **{logo_source_label}**")

        st.markdown("**2. Watermark chữ chạy**")
        wm_c1, wm_c2, wm_c3, wm_c4 = st.columns(4)
        with wm_c1:
            cfg["wm_text"] = st.text_input("Nội dung Watermark", value=str(cfg.get("wm_text", "GiaDinhSuDo")))
        with wm_c2:
            cfg["wm_color"] = st.color_picker("Màu chữ WM", value=str(cfg.get("wm_color", "#ff0000")))
        with wm_c3:
            cfg["wm_font_sz"] = st.number_input("Cỡ chữ WM", 14, 60, int(cfg.get("wm_font_sz", 26)))
        with wm_c4:
            cfg["wm_opacity"] = st.slider("Độ mờ WM (%)", 10, 100, int(cfg.get("wm_opacity", 35)))

        wm_modes = ["Chạy xung quanh viền", "Chạy random mượt", "Cố định"]
        cur_wm_mode = str(cfg.get("wm_mode") or wm_modes[0])
        if cur_wm_mode not in wm_modes:
            cur_wm_mode = wm_modes[0]
        wm_c5, wm_c6 = st.columns(2)
        with wm_c5:
            # === TAB8_UI_CLEANUP_OPTS_START ===
            c_cl1, c_cl2, c_cl3 = st.columns(3)
            cfg['clean_wm_corners'] = c_cl1.checkbox('X\u00f3a / m\u1edd Watermark & ID g\u1ed1c (c\u1eaft vi\u1ec1n 6% + m\u1edd 2 g\u00f3c)', value=bool(cfg.get('clean_wm_corners', True)), key='p8_clean_wm')
            cfg['blur_old_sub'] = c_cl2.checkbox('L\u00e0m m\u1edd ph\u1ee5 \u0111\u1ec1 c\u0169 \u1edf \u0111\u00e1y video (ki\u1ec3u Tab 7)', value=bool(cfg.get('blur_old_sub', True)), key='p8_blur_old_sub')
            cfg['mirror_video'] = c_cl3.checkbox('L\u1eadt ngang khung h\u00ecnh (ch\u1ed1ng tr\u00f9ng l\u1eb7p)', value=bool(cfg.get('mirror_video', False)), key='p8_mirror_vid')
            # === TAB8_UI_CLEANUP_OPTS_END ===
            cfg["wm_mode"] = st.selectbox("Kiểu chạy Watermark", wm_modes, index=wm_modes.index(cur_wm_mode))
        with wm_c6:
            cfg["wm_margin"] = st.number_input("Lề Logo (px)", 8, 80, int(cfg.get("wm_margin", 24)))

        st.markdown("**3. Phụ đề (Sub chuẩn form & vị trí TikTok)**")
        sub_c1, sub_c2, sub_c3, sub_c4 = st.columns(4)
        with sub_c1:
            cfg["burn_sub"] = st.checkbox("Chèn Sub vào video", value=bool(cfg.get("burn_sub", True)))
        with sub_c2:
            cfg["sub_y_pct"] = st.slider("Vị trí dọc Sub (% từ trên)", 55, 92, int(cfg.get("sub_y_pct", 86)))
        with sub_c3:
            cfg["sub_font_size"] = st.slider("Cỡ chữ Sub", 20, 56, int(cfg.get("sub_font_size", 32)))
        with sub_c4:
            cfg["words_per_chunk"] = st.slider("Số từ mỗi cụm", 3, 9, int(cfg.get("words_per_chunk", 5)))

        sub_c5, sub_c6, sub_c7, sub_c8 = st.columns(4)
        with sub_c5:
            cfg["sub_text_color"] = st.color_picker("Màu chữ Sub", value=str(cfg.get("sub_text_color", "#FFF59B")))
        with sub_c6:
            cfg["sub_stroke_color"] = st.color_picker("Màu viền Sub", value=str(cfg.get("sub_stroke_color", "#000000")))
        with sub_c7:
            cfg["sub_bg_on"] = st.checkbox("Bật khung nền Sub", value=bool(cfg.get("sub_bg_on", True)))
        with sub_c8:
            cfg["sub_bg_color"] = st.color_picker("Màu nền Sub", value=str(cfg.get("sub_bg_color", "#0000ff")))

        sub_c9, sub_c10 = st.columns(2)
        with sub_c9:
            cfg["sub_bg_op"] = st.slider("Độ mờ nền Sub (%)", 0, 90, int(cfg.get("sub_bg_op", 12)))
        with sub_c10:
            cfg["sub_stroke_w"] = st.slider("Độ dày viền chữ", 0, 6, int(cfg.get("sub_stroke_w", 2)))

        st.markdown("**4. Âm thanh nền (BGM)**")
        _RANDOM_BGM_LABEL = "🎲 Ngẫu nhiên từ kho nhạc hệ thống"
        bgm_names = [_RANDOM_BGM_LABEL] + [b.name for b in bgms]
        saved_bgm = str(cfg.get("bgm_local_name") or "")
        lock_single = bool(cfg.get("bgm_lock_single", False))
        bgm_idx = bgm_names.index(saved_bgm) if (lock_single and saved_bgm in bgm_names) else 0
        bgm_c1, bgm_c2, bgm_c3 = st.columns(3)
        with bgm_c1:
            picked_bgm_label = st.selectbox("Chế độ chọn nhạc nền", bgm_names, index=bgm_idx)
        with bgm_c2:
            mix_modes = ["Chỉ nhạc nền (Tắt tiếng gốc cho sạch)", "Trộn nhạc nền + tiếng gốc nhỏ"]
            cur_mix = str(cfg.get("bgm_mix_mode") or mix_modes[0])
            cfg["bgm_mix_mode"] = st.selectbox("Chế độ âm thanh", mix_modes, index=mix_modes.index(cur_mix) if cur_mix in mix_modes else 0)
        with bgm_c3:
            cfg["bgm_vol"] = st.slider("Âm lượng nhạc nền", 0.10, 1.20, float(cfg.get("bgm_vol", 0.40)), 0.05)

        if picked_bgm_label != _RANDOM_BGM_LABEL:
            cfg["bgm_local_name"] = picked_bgm_label
            cfg["bgm_lock_single"] = True
        else:
            cfg["bgm_local_name"] = ""
            cfg["bgm_lock_single"] = False

        # Nút lưu cấu hình trực tiếp vào Preset dùng chung
        st.markdown("**5. Tùy chỉnh nâng cao Giọng đọc AI & AI Vision cắt cảnh**")
        adv_c1, adv_c2, adv_c3 = st.columns(3)
        with adv_c1:
            cfg["tts_vol"] = st.slider("Âm lượng giọng đọc AI", 0.60, 1.80, float(cfg.get("tts_vol", 1.15)), 0.05)
        with adv_c2:
            cfg["pitch_hz"] = st.slider("Cao độ giọng (Hz - Edge-TTS)", -10, 10, int(cfg.get("pitch_hz", 0)))
        with adv_c3:
            cfg["ai_highlight_cut"] = st.checkbox("AI Vision chọn cảnh hay", value=bool(cfg.get("ai_highlight_cut", True)))

        # Đồng bộ lựa chọn giọng ngoài màn hình chính vào cfg trước khi bấm Lưu Preset
        if "p8_tts_chk_main" in st.session_state:
            cfg["tts_chk"] = bool(st.session_state["p8_tts_chk_main"])
        if "p8_voice_pick_main" in st.session_state:
            cfg["voice_pick"] = str(st.session_state["p8_voice_pick_main"])
        if "p8_speed_pct_main" in st.session_state:
            cfg["speed_pct"] = int(st.session_state["p8_speed_pct_main"])
        if "p8_bgm_under_voice_main" in st.session_state:
            cfg["bgm_under_voice_vol"] = float(st.session_state["p8_bgm_under_voice_main"])

        save_c1, save_c2 = st.columns([2, 1])
        if st.session_state.get("p8_preset_toast"):
            st.success(st.session_state.pop("p8_preset_toast"))
        with save_c1:
            save_as_name = st.text_input("Tên Preset muốn lưu đè / tạo mới", value=selected_preset)
        with save_c2:
            st.write("")
            st.write("")
            if st.button("💾 Lưu cấu hình này vào Preset", use_container_width=True, key="p8_save_preset_btn_1"):
                target_name = (save_as_name or "").strip() or selected_preset
                to_save = dict(cfg)
                _logo_b = up_logo_bytes or active_logo_bytes
                if _logo_b:
                    to_save["wm_logo_b64"] = base64.b64encode(_logo_b).decode("ascii")
                ok_s, msg_s = _save_preset_cfg(target_name, to_save)
                if ok_s:
                    try:
                        # Dong bo song song 2 file local neu ton tai de moi tab doc cung 1 ban
                        _p_root = ROOT_DIR / "remix_presets.json"
                        _p_sub = ROOT_DIR / "studio_all_in_one" / "presets" / "remix_presets.json"
                        if _p_sub.exists() and _p_root.exists() and _p_sub.read_text(encoding="utf-8", errors="ignore") != _p_root.read_text(encoding="utf-8", errors="ignore"):
                            import json as _j_ps
                            _d_sub = _j_ps.loads(_p_sub.read_text(encoding="utf-8"))
                            _d_root = _j_ps.loads(_p_root.read_text(encoding="utf-8"))
                            if isinstance(_d_sub, dict) and isinstance(_d_root, dict):
                                _d_root.setdefault("presets", {}).update(_d_sub.get("presets") or {})
                                _d_root["default_preset"] = target_name
                                _p_root.write_text(_j_ps.dumps(_d_root, ensure_ascii=False, indent=2), encoding="utf-8")
                    except Exception:
                        pass
                    _sync_msg = f"✅ Đã lưu Preset **{target_name}** ({msg_s})"
                    st.session_state["p8_preset_toast"] = _sync_msg
                    st.session_state["p8_selected_preset"] = target_name
                    st.session_state["p8_pending_preset_select"] = target_name
                    st.success(_sync_msg)
                    st.toast(_sync_msg, icon="✅")
                    st.rerun()
                    st.rerun()
                else:
                    st.error(msg_s)

    with col_prev:
        st.markdown("**Xem trước bố cục 9:16**")
        preview_txt = f"{product_name.strip() or 'Sữa hạt lợi sữa Cari Mum'} dùng cực mê"
        st.image(_render_live_preview(cfg, active_logo_bytes, preview_txt), use_container_width=True)

# Chọn & nghe thử file BGM ngay trên màn hình chính (mặc định ngẫu nhiên, không khóa cứng 1 bài)
chosen_bgm_path: Path | None = None
auto_shuffle_each_run = False
if bgms:
    bgm_by_name = {b.name: b for b in bgms}
    if cfg.get("bgm_local_name") and cfg["bgm_local_name"] in bgm_by_name:
        chosen_bgm_path = bgm_by_name[cfg["bgm_local_name"]]
    else:
        cur_rand = st.session_state.get("p8_rand_bgm_name")
        if not cur_rand or cur_rand not in bgm_by_name:
            st.session_state["p8_rand_bgm_name"] = random.choice(bgms).name
        chosen_bgm_path = bgm_by_name[st.session_state["p8_rand_bgm_name"]]

    with st.container(border=True):
        bc1, bc2, bc3 = st.columns([1.6, 1.8, 1.1])
        with bc1:
            mode_txt = "Cố định theo chọn tay" if cfg.get("bgm_local_name") else "Ngẫu nhiên từ kho nhạc"
            st.markdown(f"**🎵 Nhạc nền ({len(bgms)} bài — {mode_txt})**")
            st.caption(f"Đang chọn: `{chosen_bgm_path.name}` | Âm lượng: `{cfg.get('bgm_vol', 0.40):.2f}`")
            if not cfg.get("bgm_local_name"):
                auto_shuffle_each_run = st.checkbox(
                    "🔀 Tự bốc bài ngẫu nhiên mới mỗi lần bấm Xuất",
                    value=False,
                    key="p8_auto_shuffle_run",
                )
        with bc2:
            try:
                st.audio(chosen_bgm_path.read_bytes(), format=_audio_mime_for_path(chosen_bgm_path))
            except Exception as _e_aud:
                st.warning(f"Không phát thử được bài này ({_e_aud}). Bấm đổi bài khác!")
        with bc3:
            st.write("")
            if st.button("🎲 Đổi bài ngẫu nhiên khác", use_container_width=True, disabled=bool(cfg.get("bgm_local_name")), key="p8_bgm_shuffle_btn_1"):
                pool_other = [b.name for b in bgms if b.name != chosen_bgm_path.name] or [chosen_bgm_path.name]
                st.session_state["p8_rand_bgm_name"] = random.choice(pool_other)
                st.rerun()
else:
    st.warning("⚠️ Chưa tìm thấy file nhạc `.mp3/.wav` nào trong `assets/bgm_drops/`, `studio_all_in_one/bgm/` hoặc `bgm/`.")

# ========================== NÚT CHẠY CHÍNH ==========================

# Khung chọn GIỌNG ĐỌC AI ĐỒNG NHẤT & NGHE THỬ ngay trên màn hình chính
with st.container(border=True):
    st.markdown("**Giọng đọc AI đọc Sub (Khóa đồng nhất 100% một giọng duy nhất — không lẫn 2 giọng)**")
    vc1, vc2, vc3 = st.columns([1.0, 1.7, 1.0])
    with vc1:
        cfg["tts_chk"] = st.checkbox(
            "Bật giọng AI đọc Sub",
            value=bool(cfg.get("tts_chk", True)),
            key="p8_tts_chk_main",
        )
        cfg["bgm_under_voice_vol"] = st.slider(
            "Nhạc nền khi có giọng (0 = tắt nhạc)",
            0.00,
            0.35,
            float(cfg.get("bgm_under_voice_vol", 0.14)),
            0.02,
            key="p8_bgm_under_voice_main",
            disabled=not cfg["tts_chk"],
        )
    with vc2:
        norm_v = _normalize_voice_option(str(cfg.get("voice_pick") or ""))
        v_idx = _VOICE_OPTIONS.index(norm_v) if norm_v in _VOICE_OPTIONS else 0
        cfg["voice_pick"] = st.selectbox(
            "Chọn 1 giọng đọc đồng nhất toàn video",
            _VOICE_OPTIONS,
            index=v_idx,
            key="p8_voice_pick_main",
            disabled=not cfg["tts_chk"],
        )
        cfg["speed_pct"] = st.slider(
            "Tốc độ đọc (%)",
            -10,
            25,
            int(cfg.get("speed_pct", 8)),
            key="p8_speed_pct_main",
            disabled=not cfg["tts_chk"],
        )
    with vc3:
        st.write("")
        if st.button("Nghe thử giọng đọc", use_container_width=True, disabled=not cfg["tts_chk"]):
            with st.spinner("Đang tạo mẫu giọng..."):
                _sample_txt = f"Review {product_name.strip() or 'sản phẩm hot'} thực tế cực kỳ ưng ý, bấm ngay giỏ hàng góc trái nha."
                _pv_bytes, _pv_info = _synthesize_voice_preview(cfg["voice_pick"], int(cfg["speed_pct"]), _sample_txt)
                st.session_state["p8_voice_preview_bytes"] = _pv_bytes
                st.session_state["p8_voice_preview_info"] = _pv_info
        if st.session_state.get("p8_voice_preview_bytes"):
            st.audio(st.session_state["p8_voice_preview_bytes"], format="audio/mpeg")
            st.caption(f"Đang nghe: `{st.session_state.get('p8_voice_preview_info', '')}`")
        elif st.session_state.get("p8_voice_preview_info"):
            st.warning(st.session_state["p8_voice_preview_info"])

auto_expand_kw = st.checkbox(
    "🔄 Tự động xoay vòng & mở rộng từ khóa để tìm bằng ra video sản phẩm (tách tên hãng dính/rời, hashtag, dòng sản phẩm)",
    value=True,
)
if product_name.strip():
    _kp = _build_keyword_plan(product_name.strip())
    st.caption(
        f"Từ khóa sẽ tự tìm: `{'` → `'.join(_kp['primary_queries'])}`"
        + (f" | Mở rộng nếu thiếu: `{'`, `'.join(_kp['expand_queries'])}`" if (auto_expand_kw and _kp['expand_queries']) else "")
    )

require_multi_video = st.checkbox(
    "Bắt buộc có ít nhất 2 video khác nhau mới ghép (tránh xuất chỉ 1 video khi chọn mix nhiều video)",
    value=True,
)

import threading as _t8_threading
import traceback as _t8_tb
import uuid as _t8_uuid
from studio_all_in_one import tab8_bg_state as _t8_bg

def _t8_run_background_job(job_id: str, snap: dict) -> None:
    _t8_bg.mark_active(job_id)
    jdata = _t8_bg.read_job(job_id) or {"job_id": job_id}

    def _upd(pct: int | None = None, stage: str | None = None, log: str | None = None, warn: str | None = None, status: str | None = None, extra: dict | None = None) -> None:
        if pct is not None:
            jdata["progress"] = max(0, min(100, int(pct)))
        if stage is not None:
            jdata["stage"] = stage
        if log:
            logs = list(jdata.get("logs") or [])
            logs.append(f"[{time.strftime('%H:%M:%S')}] {log}")
            jdata["logs"] = logs[-60:]
        if warn:
            ws = list(jdata.get("warnings") or [])
            ws.append(warn)
            jdata["warnings"] = ws[-20:]
        if status is not None:
            jdata["status"] = status
        if extra:
            jdata.update(extra)
        _t8_bg.write_job(job_id, jdata)

    try:
        _upd(status="queued", pct=2, stage="Đang chờ lượt xử lý trên server...", log="Đã đưa job vào hàng đợi chạy ngầm.")
        with _t8_bg.JOB_LOCK:
            product_name = str(snap["product_name"]).strip()
            raw_shopee = str(snap.get("shopee_links_raw") or "").strip()
            num_videos = int(snap["num_videos"])
            target_duration = int(snap["target_duration"])
            num_variants = max(1, int(snap["num_variants"]))
            auto_expand_kw = bool(snap["auto_expand_kw"])
            require_multi_video = bool(snap["require_multi_video"])
            api_key = str(snap.get("api_key") or "").strip()
            cfg_snap = dict(snap.get("cfg") or {})
            bgm_pool_src = [Path(x) for x in (snap.get("bgms") or []) if x]
            chosen_bgm = Path(snap["chosen_bgm_path"]) if snap.get("chosen_bgm_path") else None
            active_logo_bytes = snap.get("active_logo_bytes")

            _LAST_DOWNLOAD_ERRORS.clear()
            _LAST_REJECTED_CANDIDATES.clear()
            _LAST_SEARCH_ERRORS.clear()

            has_shopee_links = bool(_sh_extract_links(raw_shopee))
            if has_shopee_links:
                _upd(status="running", pct=8, stage="Đang bóc link Shopee Video gốc sạch không watermark...", log=f"Bóc link Shopee Video trực tiếp cho: {product_name}")
                items, sh_errs = _sh_search_direct(raw_shopee)
                if sh_errs:
                    _LAST_DOWNLOAD_ERRORS.extend(sh_errs)
            else:
                _upd(status="running", pct=8, stage=f"Đang tìm video sản phẩm cho: {product_name}...", log=f"Tìm tự động trên TikTok/YouTube cho: {product_name}")
                pool_target = max(num_videos * 2, num_videos + 4)
                items = _search_tiktok_videos(product_name, max_results=pool_target, auto_expand=auto_expand_kw, shopee_links_raw="")

            if not items:
                _upd(
                    status="error", pct=100,
                    stage="Không tìm/bóc được video nào khớp sản phẩm.",
                    extra={
                        "error_msg": "Không bóc được link MP4 từ Shopee hoặc không tìm thấy video phù hợp. Kiểm tra lại link Shopee Video hoặc rút gọn tên sản phẩm.",
                        "download_errors": list(_LAST_DOWNLOAD_ERRORS),
                        "search_errors": list(_LAST_SEARCH_ERRORS),
                        "rejected": list(_LAST_REJECTED_CANDIDATES[:15]),
                    },
                )
                return

            jdata["candidates"] = [
                {
                    "title": str(it.get("title") or "(không tiêu đề)"),
                    "url": str(it.get("url") or ""),
                    "source": str(it.get("source") or ""),
                    "pct": int(round(float(it.get("score", 0) or 0) * 100)),
                    "author": str(it.get("author") or ""),
                }
                for it in items[:max(num_videos, 8)]
            ]
            _upd(pct=16, stage=f"Đã có {len(items)} nguồn video — bắt đầu tải...", log=f"Tìm/bóc được {len(items)} video nguồn.")

            work_dir = _t8_bg.job_dir(job_id) / "work"
            work_dir.mkdir(parents=True, exist_ok=True)
            downloaded: list[Path] = []
            used_items: list[dict] = []
            raw_captions: list[str] = []

            target_dl = len(items) if has_shopee_links else num_videos
            for idx, it in enumerate(items, 1):
                if len(downloaded) >= target_dl:
                    break
                dl_pct = 16 + int(24 * (len(downloaded) / max(1, target_dl)))
                _upd(
                    pct=dl_pct,
                    stage=f"Đang tải video ({len(downloaded)+1}/{target_dl} — nguồn #{idx})...",
                    log=f"Tải nguồn #{idx}: {str(it.get('title') or '')[:60]}",
                )
                dest = work_dir / f"src_{len(downloaded)+1:02d}.mp4"
                if _download_video(it, dest):
                    downloaded.append(dest)
                    used_items.append(it)
                    if it.get("title"):
                        raw_captions.append(str(it["title"]))
                    if it.get("used_watermarked"):
                        _upd(warn=f"Nguồn #{idx} ({it.get('url')}) không có bản sạch trên CDN nên phải tạm dùng watermarkVideoUrl — AI Vision sẽ cố che/xóa logo.")
                    else:
                        used_tag = str(it.get("used_url") or "").split("/")[-1]
                        used_tier = str(it.get("used_tier") or "direct")
                        sz_mb = (dest.stat().st_size / (1024 * 1024)) if dest.exists() else 0.0
                        _upd(log=f"Đã tải sạch nguồn #{idx} [{used_tier} | {sz_mb:.2f} MB]: {used_tag}")

            if used_items:
                items = used_items

            if not downloaded:
                _upd(
                    status="error", pct=100,
                    stage="Không tải được video nào.",
                    extra={
                        "error_msg": "Tất cả nguồn đều tải thất bại (xem chi tiết lỗi bên dưới).",
                        "download_errors": list(_LAST_DOWNLOAD_ERRORS),
                        "search_errors": list(_LAST_SEARCH_ERRORS),
                    },
                )
                return

            if num_videos >= 2 and len(downloaded) == 1 and require_multi_video and not has_shopee_links:
                _upd(
                    status="error", pct=100,
                    stage="Mới tải được 1 video — dừng theo tùy chọn bắt buộc >= 2 video.",
                    extra={
                        "error_msg": "Chỉ tải được 1 video khớp từ khóa. Hãy rút gọn tên sản phẩm hoặc bỏ tích 'Bắt buộc có ít nhất 2 video khác nhau'.",
                        "rejected": list(_LAST_REJECTED_CANDIDATES[:15]),
                    },
                )
                return

            downloaded, dropped_static = _t8_filter_static_videos(downloaded)
            if dropped_static:
                _upd(log="Đã loại clip ảnh tĩnh: " + ", ".join(dropped_static))
            # _TAB8_TRIMMED_OUTRO_
            _trimmed_list = []
            for _vp_tr in downloaded:
                _vp_new, _tr_sec = _t8_trim_black_outro(_vp_tr)
                if _tr_sec > 0:
                    _upd(log=f'Đã tự cắt bỏ {_tr_sec:.1f}s outro đen/CapCut cuối clip {_vp_tr.name}')
                _trimmed_list.append(_vp_new)
            downloaded = _trimmed_list
            if not downloaded:
                _upd(status="error", pct=100, stage="Tất cả clip đều là ảnh tĩnh.", extra={"error_msg": "Các nguồn tải về đều bị đứng hình/ảnh tĩnh."})
                return

            _upd(pct=44, stage=f"AI đang chọn cảnh đẹp nhất từ {len(downloaded)} video...", log="Phân tích khung hình bắt highlight 3 giây đầu.")
            base_cut_plan, cut_note = _plan_ai_highlight_cuts(
                video_paths=downloaded,
                product_name=product_name,
                target_duration=float(target_duration),
                api_key=api_key,
                work_dir=work_dir,
                use_ai_vision=bool(cfg_snap.get("ai_highlight_cut", True)),
            )
            _upd(pct=50, log=f"Kế hoạch cắt gốc: {cut_note}")

            ai_wm_boxes_map = {}
            if cfg_snap.get("clean_wm_corners", True) and api_key:
                _upd(pct=54, stage="AI Vision đang quét chữ cũ / tên kênh / hashtag trên từng clip...", log="Chạy AI Vision quét overlay.")
                total_b = 0
                for _vp in downloaded:
                    _bxs = _t8_detect_overlay_boxes_ai(_vp, api_key, 720, 1280)
                    ai_wm_boxes_map[str(_vp)] = _bxs
                    total_b += len(_bxs)
                _upd(pct=60, log=f"AI Vision phát hiện {total_b} vùng overlay trên {len(downloaded)} clip.")

            out_root = ROOT_DIR / "outputs" / "product_mashup"
            out_root.mkdir(parents=True, exist_ok=True)
            safe_prod_slug = re.sub(r"[^a-zA-Z0-9]+", "_", _strip_accents(product_name)).strip("_")[:32] or "san_pham"
            bgm_pool = list(bgm_pool_src)
            random.shuffle(bgm_pool)
            variant_results = []

            for v_idx in range(num_variants):
                v_num = v_idx + 1
                p_base = 60 + int(36 * (v_idx / num_variants))
                _upd(
                    pct=p_base,
                    stage=f"Biến thể {v_num}/{num_variants}: viết kịch bản, lồng giọng AI & dựng video...",
                    log=f"Bắt đầu xuất Biến thể {v_num}/{num_variants}.",
                )
                v_work = work_dir / f"var_{v_num}"
                v_work.mkdir(parents=True, exist_ok=True)
                v_cfg = dict(cfg_snap)
                v_cfg["variant_idx"] = v_idx
                v_cfg["_ai_wm_boxes_map"] = ai_wm_boxes_map
                v_cfg["clean_wm_corners"] = bool(cfg_snap.get("clean_wm_corners", True))
                v_cfg["blur_old_sub"] = bool(cfg_snap.get("blur_old_sub", True))
                v_cfg["mirror_video"] = True if (v_idx % 2 == 1) else bool(cfg_snap.get("mirror_video", False))
                v_cfg["speed_pct"] = [8, 12, 10, 9, 11][v_idx % 5]

                script_data = _t8_build_variant_script(
                    product_name, raw_captions, api_key, "",
                    target_duration=target_duration, speed_pct=int(v_cfg["speed_pct"]), variant_idx=v_idx,
                )
                sub_lines = script_data.get("sub_lines") or [script_data["sub_text"]]
                voice_wav_path = None
                sub_cues = []
                eff_dur = float(target_duration)
                if v_cfg.get("tts_chk", True):
                    voice_wav_path, sub_cues, voice_dur, _tts_lbl = _synthesize_tts_with_sub_cues(sub_lines, v_cfg, v_work)
                    if voice_wav_path and voice_dur > 1.0:
                        eff_dur = max(float(target_duration), voice_dur + 0.45)

                v_cut_plan = _t8_build_variant_cut_plan(downloaded, base_cut_plan, eff_dur, v_idx)
                v_bgm = bgm_pool[v_idx % len(bgm_pool)] if bgm_pool else chosen_bgm
                out_filename = f"{safe_prod_slug}_V{v_num}_{time.strftime('%Y%m%d_%H%M%S')}.mp4"
                out_mp4 = out_root / out_filename

                ok_build, build_info = _build_mashup_video(
                    video_paths=downloaded,
                    out_path=out_mp4,
                    work_dir=v_work,
                    target_duration=int(round(eff_dur)),
                    sub_text=script_data["sub_text"],
                    cfg=v_cfg,
                    logo_bytes=active_logo_bytes,
                    bgm_path=v_bgm,
                    sub_cues=sub_cues,
                    voice_wav_path=voice_wav_path,
                    cut_plan_override=v_cut_plan,
                )
                if not ok_build or not out_mp4.exists():
                    _upd(warn=f"Biến thể {v_num} lỗi FFmpeg: {build_info}")
                    continue

                _upd(pct=min(96, p_base + int(24 / num_variants)), stage=f"Biến thể {v_num}/{num_variants}: đang đẩy lên Google Drive...", log=f"Xuất xong {out_filename}, bắt đầu đẩy Drive.")
                drive_res = _upload_mashup_to_gdrive(out_mp4, f"{product_name} V{v_num}", script_data)
                variant_results.append({
                    "variant_num": v_num,
                    "filename": out_filename,
                    "local_path": str(out_mp4),
                    "product_name": product_name,
                    "script_data": script_data,
                    "items": [
                        {"url": str(it.get("url") or ""), "title": str(it.get("title") or ""), "used_watermarked": bool(it.get("used_watermarked", False))}
                        for it in items
                    ],
                    "used_bgm": str(build_info or ""),
                    "drive_res": drive_res if isinstance(drive_res, dict) else {},
                })
                _upd(extra={"variants": variant_results})

            if not variant_results:
                _upd(status="error", pct=100, stage="Không xuất được biến thể video nào.", extra={"error_msg": "FFmpeg không tạo được biến thể nào (xem cảnh báo bên dưới)."})
                return

            _upd(
                status="done",
                pct=100,
                stage=f"✅ Hoàn thành {len(variant_results)} biến thể Shopee Affiliate sạch!",
                log=f"Đã hoàn tất {len(variant_results)}/{num_variants} biến thể.",
                extra={"variants": variant_results, "download_errors": list(_LAST_DOWNLOAD_ERRORS)},
            )
    except Exception as exc:
        _upd(
            status="error",
            pct=100,
            stage=f"Lỗi: {type(exc).__name__}",
            extra={"error_msg": f"{type(exc).__name__}: {exc}", "traceback": _t8_tb.format_exc()[-1500:]},
        )
    finally:
        _t8_bg.unmark_active(job_id)

def _t8_get_video_bytes(path_str: str, job_id: str) -> bytes | None:
    p = Path(str(path_str or ""))
    if not p.exists() or not p.is_file():
        return None
    cache = st.session_state.setdefault("p8_bytes_cache", {})
    if cache.get("_job_id") != job_id:
        cache = {"_job_id": job_id}
        st.session_state["p8_bytes_cache"] = cache
    st_info = p.stat()
    ck = f"{p}|{st_info.st_size}|{int(st_info.st_mtime)}"
    if ck not in cache:
        cache[ck] = p.read_bytes()
    return cache[ck]

if st.button("🚀 Chạy ngầm: tải Shopee sạch / tìm video, lắp ghép & xuất biến thể", type="primary", use_container_width=True):
    if not product_name.strip():
        st.warning("Hãy nhập tên sản phẩm trước khi chạy.")
        st.stop()
    new_jid = f"t8_{time.strftime('%Y%m%d_%H%M%S')}_{_t8_uuid.uuid4().hex[:6]}"
    init_data = {
        "job_id": new_jid,
        "status": "queued",
        "progress": 1,
        "stage": "Đang khởi tạo tiến trình chạy ngầm trên server...",
        "product_name": product_name.strip(),
        "num_videos": int(num_videos),
        "num_variants": int(num_variants),
        "created_at": time.strftime("%H:%M %d/%m"),
        "logs": [],
        "warnings": [],
        "candidates": [],
        "variants": [],
        "download_errors": [],
        "search_errors": [],
        "rejected": [],
        "error_msg": "",
    }
    _t8_bg.write_job(new_jid, init_data, set_latest=True)
    snap_payload = {
        "product_name": product_name.strip(),
        "shopee_links_raw": str(st.session_state.get("tab8_shopee_links_raw", "") or "").strip(),
        "num_videos": int(num_videos),
        "target_duration": int(target_duration),
        "num_variants": int(num_variants),
        "auto_expand_kw": bool(auto_expand_kw),
        "require_multi_video": bool(require_multi_video),
        "api_key": _get_gemini_key(gemini_key_input),
        "cfg": dict(cfg),
        "bgms": [str(x) for x in (bgms or [])],
        "chosen_bgm_path": str(chosen_bgm_path) if chosen_bgm_path else "",
        "active_logo_bytes": active_logo_bytes,
    }
    _t8_bg.mark_active(new_jid)
    t_bg = _t8_threading.Thread(target=_t8_run_background_job, args=(new_jid, snap_payload), daemon=True)
    t_bg.start()
    st.rerun()

# --- THEO DOI TIEN TRINH CHAY NGAM (THOAT TAB DIEN THOAI QUAY LAI VAN CO KET QUA) ---
_latest_job = _t8_bg.read_latest_job()

if _latest_job and _latest_job.get("status") in ("queued", "running"):
    _active_jid = str(_latest_job["job_id"])

    @st.fragment(run_every=2.0)
    def _t8_live_job_monitor() -> None:
        jb = _t8_bg.read_job(_active_jid)
        if not jb:
            return
        st_val = jb.get("status", "running")
        if st_val in ("done", "error"):
            st.rerun()
        with st.container(border=True):
            hc1, hc2 = st.columns([3.2, 1.0])
            hc1.markdown(
                f"### ⚙️ Đang chạy ngầm: **{jb.get('product_name', '')}** (`{jb.get('created_at', '')}`)\n"
                "Bạn có thể **thoát sang Facebook / tắt màn hình điện thoại** — tiến trình vẫn chạy trên server và sẽ hiện kết quả ngay khi quay lại."
            )
            if hc2.button("🔄 Làm mới", key=f"t8_ref_{_active_jid}", use_container_width=True):
                st.rerun(scope="fragment")
            pct = max(1, min(99, int(jb.get("progress") or 1)))
            st.progress(pct / 100.0, text=f"{pct}% — {jb.get('stage') or 'Đang xử lý...'}")
            cands = jb.get("candidates") or []
            if cands:
                with st.expander(f"Nguồn video đã xác thực ({len(cands)})", expanded=False):
                    for idx_c, c_it in enumerate(cands, 1):
                        st.markdown(f"- **#{idx_c}** [`{c_it.get('pct', 0)}%` | `{c_it.get('source', '')}`]: {c_it.get('title', '')} — [Link]({c_it.get('url', '')})")
            logs = jb.get("logs") or []
            if logs:
                with st.expander("Nhật ký xử lý trực tiếp", expanded=False):
                    st.code("\n".join(logs[-20:]))

    _t8_live_job_monitor()

elif _latest_job and _latest_job.get("status") == "error":
    _err_jid = str(_latest_job["job_id"])
    with st.container(border=True):
        st.error(f"❌ Job **{_latest_job.get('product_name', '')}** (`{_latest_job.get('created_at', '')}`): {_latest_job.get('error_msg') or _latest_job.get('stage')}")
        if _latest_job.get("rejected"):
            with st.expander(f"Các video bị loại ({len(_latest_job['rejected'])})", expanded=False):
                for rj in _latest_job["rejected"]:
                    st.code(rj)
        if _latest_job.get("download_errors"):
            with st.expander("Chi tiết lỗi tải video", expanded=True):
                for e_dl in _latest_job["download_errors"]:
                    st.code(e_dl)
        if _latest_job.get("search_errors"):
            with st.expander("Chi tiết lỗi tìm kiếm", expanded=False):
                for e_s in _latest_job["search_errors"]:
                    st.code(e_s)
        if _latest_job.get("traceback"):
            with st.expander("Traceback kỹ thuật", expanded=False):
                st.code(_latest_job["traceback"])
        if st.button("🗑️ Xóa thông báo lỗi này", key=f"t8_clr_err_{_err_jid}"):
            _t8_bg.clear_latest_job()
            st.rerun()

elif _latest_job and _latest_job.get("status") == "done":
    _done_jid = str(_latest_job["job_id"])
    _vlist = _latest_job.get("variants") or []
    _top_c1, _top_c2 = st.columns([3.4, 1.0])
    _top_c1.success(f"✅ Hoàn thành **{len(_vlist)} biến thể** cho **{_latest_job.get('product_name', '')}** (`{_latest_job.get('created_at', '')}`)")
    if _top_c2.button("🗑️ Xóa kết quả cũ", key=f"t8_clr_ok_{_done_jid}", use_container_width=True):
        _t8_bg.clear_latest_job()
        st.session_state.pop("p8_bytes_cache", None)
        st.rerun()

    for _wn in (_latest_job.get("warnings") or []):
        st.warning(_wn)

    if _vlist:
        _vtabs = st.tabs([f"Biến thể {v['variant_num']}" for v in _vlist]) if len(_vlist) > 1 else [st.container()]
        for _vt, _vr in zip(_vtabs, _vlist):
            with _vt:
                _vdr = _vr.get("drive_res") or {}
                if _vdr.get("ok"):
                    _fn = _vdr.get("folder_name") or "Google Drive"
                    _fu = _vdr.get("folder_url") or ""
                    _vu = _vdr.get("view_url") or _vdr.get("video_url") or ""
                    _lps = []
                    if _fu:
                        _lps.append(f"[📂 Mở thư mục Drive]({_fu})")
                    if _vu:
                        _lps.append(f"[🎬 Xem video trên Drive]({_vu})")
                    st.success(f"☁️ Đã đẩy lên Google Drive (**{_fn}**) — " + (" | ".join(_lps) if _lps else "Thành công!"))
                elif _vdr.get("error"):
                    _eg = str(_vdr.get("error") or "")
                    if "invalid_grant" in _eg.lower():
                        st.warning("Token Google Drive đã hết hạn (invalid_grant). Video vẫn tải trực tiếp bình thường bên dưới.")
                    else:
                        st.warning(f"Chưa đẩy được lên Google Drive: {_eg}")

                st.caption(f"💾 File: `{_vr.get('local_path')}` | 🎵 Nhạc nền: `{_vr.get('used_bgm') or 'Mặc định'}`")
                _vbytes = _t8_get_video_bytes(_vr.get("local_path", ""), _done_jid)
                _vc1, _vc2 = st.columns([1.0, 1.3])
                with _vc1:
                    if _vbytes:
                        st.video(_vbytes)
                        st.download_button(
                            f"⬇️ Tải Biến thể {_vr['variant_num']} (.mp4)",
                            data=_vbytes,
                            file_name=_vr["filename"],
                            mime="video/mp4",
                            key=f"p8_dl_{_done_jid}_{_vr['variant_num']}",
                            use_container_width=True,
                        )
                    else:
                        st.warning("File video không còn trên ổ đĩa tạm của server (hãy mở link Google Drive ở trên để tải).")
                with _vc2:
                    _vsd = _vr.get("script_data") or {}
                    st.text_input("Tiêu đề Shopee", value=str(_vsd.get("shopee_title") or ""), key=f"p8_ti_{_done_jid}_{_vr['variant_num']}")
                    st.text_area("Mô tả / Caption Shopee (sạch)", value=str(_vsd.get("shopee_caption") or ""), height=100, key=f"p8_ca_{_done_jid}_{_vr['variant_num']}")
                    st.text_area("Phụ đề đã chèn", value=str(_vsd.get("sub_text") or ""), height=80, key=f"p8_su_{_done_jid}_{_vr['variant_num']}")

        # CSV tong hop tat ca bien the
        csv_buf = io.StringIO()
        w_csv = csv.writer(csv_buf)
        w_csv.writerow(["variant", "product_name", "shopee_title", "shopee_caption", "sub_text", "source_urls", "gdrive_folder_url"])
        for _vr in _vlist:
            _vsd = _vr.get("script_data") or {}
            w_csv.writerow([
                _vr.get("variant_num"),
                _vr.get("product_name", ""),
                _vsd.get("shopee_title", ""),
                _vsd.get("shopee_caption", ""),
                _vsd.get("sub_text", ""),
                " | ".join(it.get("url", "") for it in (_vr.get("items") or [])),
                (_vr.get("drive_res") or {}).get("folder_url", ""),
            ])
        st.download_button(
            "📄 Tải file CSV nội dung đăng (tất cả biến thể)",
            data=csv_buf.getvalue().encode("utf-8-sig"),
            file_name=f"shopee_mashup_{_done_jid}.csv",
            mime="text/csv",
            key=f"p8_csv_{_done_jid}",
        )
        with lg_c2:
            cfg["wm_logo_w"] = st.slider("Cỡ Logo (% chiều rộng)", 8, 30, int(cfg.get("wm_logo_w", 15)), key="p8_wm_logo_w_l4319")
        with lg_c3:
            cfg["wm_logo_opacity"] = st.slider("Độ mờ Logo (%)", 10, 100, int(cfg.get("wm_logo_opacity", 75)), key="p8_slider_l4326")

        up_logo = st.file_uploader("Đổi Logo PNG khác (để trống sẽ tự dùng Logo mặc định của hệ thống)", type=["png", "jpg", "jpeg"], key="p8_file_uploader_l4328")
        up_logo_bytes = up_logo.getvalue() if up_logo is not None else None
        active_logo_bytes, logo_source_label = _resolve_logo_bytes(cfg, up_logo_bytes)
        st.caption(f"Logo đang nạp: **{logo_source_label}**")

        st.markdown("**2. Watermark chữ chạy**")
        wm_c1, wm_c2, wm_c3, wm_c4 = st.columns(4)
        with wm_c1:
            cfg["wm_text"] = st.text_input("Nội dung Watermark", value=str(cfg.get("wm_text", "GiaDinhSuDo")), key="p8_text_input_l4336")
        with wm_c2:
            cfg["wm_color"] = st.color_picker("Màu chữ WM", value=str(cfg.get("wm_color", "#ff0000")), key="p8_color_picker_l4338")
        with wm_c3:
            cfg["wm_font_sz"] = st.number_input("Cỡ chữ WM", 14, 60, int(cfg.get("wm_font_sz", 26)), key="p8_number_input_l4340")
        with wm_c4:
            cfg["wm_opacity"] = st.slider("Độ mờ WM (%)", 10, 100, int(cfg.get("wm_opacity", 35)), key="p8_slider_l4342")

        wm_modes = ["Chạy xung quanh viền", "Chạy random mượt", "Cố định"]
        cur_wm_mode = str(cfg.get("wm_mode") or wm_modes[0])
        if cur_wm_mode not in wm_modes:
            cur_wm_mode = wm_modes[0]
        wm_c5, wm_c6 = st.columns(2)
        with wm_c5:
            # === TAB8_UI_CLEANUP_OPTS_START ===
            c_cl1, c_cl2, c_cl3 = st.columns(3)
            cfg['clean_wm_corners'] = c_cl1.checkbox('X\u00f3a / m\u1edd Watermark & ID g\u1ed1c (c\u1eaft vi\u1ec1n 6% + m\u1edd 2 g\u00f3c)', value=bool(cfg.get('clean_wm_corners', True)), key='p8_clean_wm_l4351')
            cfg['blur_old_sub'] = c_cl2.checkbox('L\u00e0m m\u1edd ph\u1ee5 \u0111\u1ec1 c\u0169 \u1edf \u0111\u00e1y video (ki\u1ec3u Tab 7)', value=bool(cfg.get('blur_old_sub', True)), key='p8_blur_old_sub_l4352')
            cfg['mirror_video'] = c_cl3.checkbox('L\u1eadt ngang khung h\u00ecnh (ch\u1ed1ng tr\u00f9ng l\u1eb7p)', value=bool(cfg.get('mirror_video', False)), key='p8_mirror_vid_l4353')
            # === TAB8_UI_CLEANUP_OPTS_END ===
            cfg["wm_mode"] = st.selectbox("Kiểu chạy Watermark", wm_modes, index=wm_modes.index(cur_wm_mode), key="p8_selectbox_l4356")
        with wm_c6:
            cfg["wm_margin"] = st.number_input("Lề Logo (px)", 8, 80, int(cfg.get("wm_margin", 24)), key="p8_number_input_l4358")

        st.markdown("**3. Phụ đề (Sub chuẩn form & vị trí TikTok)**")
        sub_c1, sub_c2, sub_c3, sub_c4 = st.columns(4)
        with sub_c1:
            cfg["burn_sub"] = st.checkbox("Chèn Sub vào video", value=bool(cfg.get("burn_sub", True)), key="p8_checkbox_l4363")
        with sub_c2:
            cfg["sub_y_pct"] = st.slider("Vị trí dọc Sub (% từ trên)", 55, 92, int(cfg.get("sub_y_pct", 86)), key="p8_slider_l4365")
        with sub_c3:
            cfg["sub_font_size"] = st.slider("Cỡ chữ Sub", 20, 56, int(cfg.get("sub_font_size", 32)), key="p8_slider_l4367")
        with sub_c4:
            cfg["words_per_chunk"] = st.slider("Số từ mỗi cụm", 3, 9, int(cfg.get("words_per_chunk", 5)), key="p8_slider_l4369")

        sub_c5, sub_c6, sub_c7, sub_c8 = st.columns(4)
        with sub_c5:
            cfg["sub_text_color"] = st.color_picker("Màu chữ Sub", value=str(cfg.get("sub_text_color", "#FFF59B")), key="p8_color_picker_l4373")
        with sub_c6:
            cfg["sub_stroke_color"] = st.color_picker("Màu viền Sub", value=str(cfg.get("sub_stroke_color", "#000000")), key="p8_color_picker_l4375")
        with sub_c7:
            cfg["sub_bg_on"] = st.checkbox("Bật khung nền Sub", value=bool(cfg.get("sub_bg_on", True)), key="p8_checkbox_l4377")
        with sub_c8:
            cfg["sub_bg_color"] = st.color_picker("Màu nền Sub", value=str(cfg.get("sub_bg_color", "#0000ff")), key="p8_color_picker_l4379")

        sub_c9, sub_c10 = st.columns(2)
        with sub_c9:
            cfg["sub_bg_op"] = st.slider("Độ mờ nền Sub (%)", 0, 90, int(cfg.get("sub_bg_op", 12)), key="p8_slider_l4383")
        with sub_c10:
            cfg["sub_stroke_w"] = st.slider("Độ dày viền chữ", 0, 6, int(cfg.get("sub_stroke_w", 2)), key="p8_slider_l4385")

        st.markdown("**4. Âm thanh nền (BGM)**")
        _RANDOM_BGM_LABEL = "🎲 Ngẫu nhiên từ kho nhạc hệ thống"
        bgm_names = [_RANDOM_BGM_LABEL] + [b.name for b in bgms]
        saved_bgm = str(cfg.get("bgm_local_name") or "")
        lock_single = bool(cfg.get("bgm_lock_single", False))
        bgm_idx = bgm_names.index(saved_bgm) if (lock_single and saved_bgm in bgm_names) else 0
        bgm_c1, bgm_c2, bgm_c3 = st.columns(3)
        with bgm_c1:
            picked_bgm_label = st.selectbox("Chế độ chọn nhạc nền", bgm_names, index=bgm_idx, key="p8_selectbox_l4395")
        with bgm_c2:
            mix_modes = ["Chỉ nhạc nền (Tắt tiếng gốc cho sạch)", "Trộn nhạc nền + tiếng gốc nhỏ"]
            cur_mix = str(cfg.get("bgm_mix_mode") or mix_modes[0])
            cfg["bgm_mix_mode"] = st.selectbox("Chế độ âm thanh", mix_modes, index=mix_modes.index(cur_mix) if cur_mix in mix_modes else 0, key="p8_selectbox_l4399")
        with bgm_c3:
            cfg["bgm_vol"] = st.slider("Âm lượng nhạc nền", 0.10, 1.20, float(cfg.get("bgm_vol", 0.40)), 0.05, key="p8_slider_l4401")

        if picked_bgm_label != _RANDOM_BGM_LABEL:
            cfg["bgm_local_name"] = picked_bgm_label
            cfg["bgm_lock_single"] = True
        else:
            cfg["bgm_local_name"] = ""
            cfg["bgm_lock_single"] = False

        # Nút lưu cấu hình trực tiếp vào Preset dùng chung
        st.markdown("**5. Tùy chỉnh nâng cao Giọng đọc AI & AI Vision cắt cảnh**")
        adv_c1, adv_c2, adv_c3 = st.columns(3)
        with adv_c1:
            cfg["tts_vol"] = st.slider("Âm lượng giọng đọc AI", 0.60, 1.80, float(cfg.get("tts_vol", 1.15)), 0.05, key="p8_slider_l4414")
        with adv_c2:
            cfg["pitch_hz"] = st.slider("Cao độ giọng (Hz - Edge-TTS)", -10, 10, int(cfg.get("pitch_hz", 0)), key="p8_slider_l4416")
        with adv_c3:
            cfg["ai_highlight_cut"] = st.checkbox("AI Vision chọn cảnh hay", value=bool(cfg.get("ai_highlight_cut", True)), key="p8_checkbox_l4418")

        # Đồng bộ lựa chọn giọng ngoài màn hình chính vào cfg trước khi bấm Lưu Preset
        if "p8_tts_chk_main" in st.session_state:
            cfg["tts_chk"] = bool(st.session_state["p8_tts_chk_main"])
        if "p8_voice_pick_main" in st.session_state:
            cfg["voice_pick"] = str(st.session_state["p8_voice_pick_main"])
        if "p8_speed_pct_main" in st.session_state:
            cfg["speed_pct"] = int(st.session_state["p8_speed_pct_main"])
        if "p8_bgm_under_voice_main" in st.session_state:
            cfg["bgm_under_voice_vol"] = float(st.session_state["p8_bgm_under_voice_main"])

        save_c1, save_c2 = st.columns([2, 1])
        with save_c1:
            save_as_name = st.text_input("Tên Preset muốn lưu đè / tạo mới", value=selected_preset, key="p8_text_input_l4432")
        with save_c2:
            st.write("")
            st.write("")
            if st.button("💾 Lưu cấu hình này vào Preset", use_container_width=True, key="p8_save_preset_btn_2"):
                target_name = (save_as_name or "").strip() or selected_preset
                to_save = dict(cfg)
                _logo_b = up_logo_bytes or active_logo_bytes
                if _logo_b:
                    to_save["wm_logo_b64"] = base64.b64encode(_logo_b).decode("ascii")
                ok_s, msg_s = _save_preset_cfg(target_name, to_save)
                if ok_s:
                    try:
                        # Dong bo song song 2 file local neu ton tai de moi tab doc cung 1 ban
                        _p_root = ROOT_DIR / "remix_presets.json"
                        _p_sub = ROOT_DIR / "studio_all_in_one" / "presets" / "remix_presets.json"
                        if _p_sub.exists() and _p_root.exists() and _p_sub.read_text(encoding="utf-8", errors="ignore") != _p_root.read_text(encoding="utf-8", errors="ignore"):
                            import json as _j_ps
                            _d_sub = _j_ps.loads(_p_sub.read_text(encoding="utf-8"))
                            _d_root = _j_ps.loads(_p_root.read_text(encoding="utf-8"))
                            if isinstance(_d_sub, dict) and isinstance(_d_root, dict):
                                _d_root.setdefault("presets", {}).update(_d_sub.get("presets") or {})
                                _d_root["default_preset"] = target_name
                                _p_root.write_text(_j_ps.dumps(_d_root, ensure_ascii=False, indent=2), encoding="utf-8")
                    except Exception:
                        pass
                    _sync_msg = f"✅ Đã lưu Preset **{target_name}** ({msg_s})"
                    st.session_state["p8_preset_toast"] = _sync_msg
                    st.session_state["p8_selected_preset"] = target_name
                    st.session_state["p8_pending_preset_select"] = target_name
                    st.success(_sync_msg)
                    st.toast(_sync_msg, icon="✅")
                    st.rerun()
                    st.rerun()
                else:
                    st.error(msg_s)

    with col_prev:
        st.markdown("**Xem trước bố cục 9:16**")
        preview_txt = f"{product_name.strip() or 'Sữa hạt lợi sữa Cari Mum'} dùng cực mê"
        st.image(_render_live_preview(cfg, active_logo_bytes, preview_txt), use_container_width=True)

# Chọn & nghe thử file BGM ngay trên màn hình chính (mặc định ngẫu nhiên, không khóa cứng 1 bài)
chosen_bgm_path: Path | None = None
auto_shuffle_each_run = False
if bgms:
    bgm_by_name = {b.name: b for b in bgms}
    if cfg.get("bgm_local_name") and cfg["bgm_local_name"] in bgm_by_name:
        chosen_bgm_path = bgm_by_name[cfg["bgm_local_name"]]
    else:
        cur_rand = st.session_state.get("p8_rand_bgm_name")
        if not cur_rand or cur_rand not in bgm_by_name:
            st.session_state["p8_rand_bgm_name"] = random.choice(bgms).name
        chosen_bgm_path = bgm_by_name[st.session_state["p8_rand_bgm_name"]]

    with st.container(border=True):
        bc1, bc2, bc3 = st.columns([1.6, 1.8, 1.1])
        with bc1:
            mode_txt = "Cố định theo chọn tay" if cfg.get("bgm_local_name") else "Ngẫu nhiên từ kho nhạc"
            st.markdown(f"**🎵 Nhạc nền ({len(bgms)} bài — {mode_txt})**")
            st.caption(f"Đang chọn: `{chosen_bgm_path.name}` | Âm lượng: `{cfg.get('bgm_vol', 0.40):.2f}`")
            if not cfg.get("bgm_local_name"):
                auto_shuffle_each_run = st.checkbox(
                    "🔀 Tự bốc bài ngẫu nhiên mới mỗi lần bấm Xuất",
                    value=False,
                    key="p8_auto_shuffle_run_l4490",
                )
        with bc2:
            try:
                st.audio(chosen_bgm_path.read_bytes(), format=_audio_mime_for_path(chosen_bgm_path))
            except Exception as _e_aud:
                st.warning(f"Không phát thử được bài này ({_e_aud}). Bấm đổi bài khác!")
        with bc3:
            st.write("")
            if st.button("🎲 Đổi bài ngẫu nhiên khác", use_container_width=True, disabled=bool(cfg.get("bgm_local_name")), key="p8_bgm_shuffle_btn_2"):
                pool_other = [b.name for b in bgms if b.name != chosen_bgm_path.name] or [chosen_bgm_path.name]
                st.session_state["p8_rand_bgm_name"] = random.choice(pool_other)
                st.rerun()
else:
    st.warning("⚠️ Chưa tìm thấy file nhạc `.mp3/.wav` nào trong `assets/bgm_drops/`, `studio_all_in_one/bgm/` hoặc `bgm/`.")

# ========================== NÚT CHẠY CHÍNH ==========================

# Khung chọn GIỌNG ĐỌC AI ĐỒNG NHẤT & NGHE THỬ ngay trên màn hình chính
with st.container(border=True):
    st.markdown("**Giọng đọc AI đọc Sub (Khóa đồng nhất 100% một giọng duy nhất — không lẫn 2 giọng)**")
    vc1, vc2, vc3 = st.columns([1.0, 1.7, 1.0])
    with vc1:
        cfg["tts_chk"] = st.checkbox(
            "Bật giọng AI đọc Sub",
            value=bool(cfg.get("tts_chk", True)),
            key="p8_tts_chk_main_l4522",
        )
        cfg["bgm_under_voice_vol"] = st.slider(
            "Nhạc nền khi có giọng (0 = tắt nhạc)",
            0.00,
            0.35,
            float(cfg.get("bgm_under_voice_vol", 0.14)),
            0.02,
            key="p8_bgm_under_voice_main_l4530",
            disabled=not cfg["tts_chk"],
        )
    with vc2:
        norm_v = _normalize_voice_option(str(cfg.get("voice_pick") or ""))
        v_idx = _VOICE_OPTIONS.index(norm_v) if norm_v in _VOICE_OPTIONS else 0
        cfg["voice_pick"] = st.selectbox(
            "Chọn 1 giọng đọc đồng nhất toàn video",
            _VOICE_OPTIONS,
            index=v_idx,
            key="p8_voice_pick_main_l4540",
            disabled=not cfg["tts_chk"],
        )
        cfg["speed_pct"] = st.slider(
            "Tốc độ đọc (%)",
            -10,
            25,
            int(cfg.get("speed_pct", 8)),
            key="p8_speed_pct_main_l4548",
            disabled=not cfg["tts_chk"],
        )
    with vc3:
        st.write("")
        if st.button("Nghe thử giọng đọc", use_container_width=True, disabled=not cfg["tts_chk"], key="p8_button_l4554"):
            with st.spinner("Đang tạo mẫu giọng..."):
                _sample_txt = f"Review {product_name.strip() or 'sản phẩm hot'} thực tế cực kỳ ưng ý, bấm ngay giỏ hàng góc trái nha."
                _pv_bytes, _pv_info = _synthesize_voice_preview(cfg["voice_pick"], int(cfg["speed_pct"]), _sample_txt)
                st.session_state["p8_voice_preview_bytes"] = _pv_bytes
                st.session_state["p8_voice_preview_info"] = _pv_info
        if st.session_state.get("p8_voice_preview_bytes"):
            st.audio(st.session_state["p8_voice_preview_bytes"], format="audio/mpeg")
            st.caption(f"Đang nghe: `{st.session_state.get('p8_voice_preview_info', '')}`")
        elif st.session_state.get("p8_voice_preview_info"):
            st.warning(st.session_state["p8_voice_preview_info"])

auto_expand_kw = st.checkbox(
    "🔄 Tự động xoay vòng & mở rộng từ khóa để tìm bằng ra video sản phẩm (tách tên hãng dính/rời, hashtag, dòng sản phẩm)",
    value=True,
 key="p8_checkbox_l4566")
if product_name.strip():
    _kp = _build_keyword_plan(product_name.strip())
    st.caption(
        f"Từ khóa sẽ tự tìm: `{'` → `'.join(_kp['primary_queries'])}`"
        + (f" | Mở rộng nếu thiếu: `{'`, `'.join(_kp['expand_queries'])}`" if (auto_expand_kw and _kp['expand_queries']) else "")
    )

require_multi_video = st.checkbox(
    "Bắt buộc có ít nhất 2 video khác nhau mới ghép (tránh xuất chỉ 1 video khi chọn mix nhiều video)",
    value=True,
 key="p8_checkbox_l4577")

import threading as _t8_threading
import traceback as _t8_tb
import uuid as _t8_uuid
from studio_all_in_one import tab8_bg_state as _t8_bg

def _t8_run_background_job(job_id: str, snap: dict) -> None:
    _t8_bg.mark_active(job_id)
    jdata = _t8_bg.read_job(job_id) or {"job_id": job_id}

    def _upd(pct: int | None = None, stage: str | None = None, log: str | None = None, warn: str | None = None, status: str | None = None, extra: dict | None = None) -> None:
        if pct is not None:
            jdata["progress"] = max(0, min(100, int(pct)))
        if stage is not None:
            jdata["stage"] = stage
        if log:
            logs = list(jdata.get("logs") or [])
            logs.append(f"[{time.strftime('%H:%M:%S')}] {log}")
            jdata["logs"] = logs[-60:]
        if warn:
            ws = list(jdata.get("warnings") or [])
            ws.append(warn)
            jdata["warnings"] = ws[-20:]
        if status is not None:
            jdata["status"] = status
        if extra:
            jdata.update(extra)
        _t8_bg.write_job(job_id, jdata)

    try:
        _upd(status="queued", pct=2, stage="Đang chờ lượt xử lý trên server...", log="Đã đưa job vào hàng đợi chạy ngầm.")
        with _t8_bg.JOB_LOCK:
            product_name = str(snap["product_name"]).strip()
            raw_shopee = str(snap.get("shopee_links_raw") or "").strip()
            num_videos = int(snap["num_videos"])
            target_duration = int(snap["target_duration"])
            num_variants = max(1, int(snap["num_variants"]))
            auto_expand_kw = bool(snap["auto_expand_kw"])
            require_multi_video = bool(snap["require_multi_video"])
            api_key = str(snap.get("api_key") or "").strip()
            cfg_snap = dict(snap.get("cfg") or {})
            bgm_pool_src = [Path(x) for x in (snap.get("bgms") or []) if x]
            chosen_bgm = Path(snap["chosen_bgm_path"]) if snap.get("chosen_bgm_path") else None
            active_logo_bytes = snap.get("active_logo_bytes")

            _LAST_DOWNLOAD_ERRORS.clear()
            _LAST_REJECTED_CANDIDATES.clear()
            _LAST_SEARCH_ERRORS.clear()

            has_shopee_links = bool(_sh_extract_links(raw_shopee))
            if has_shopee_links:
                _upd(status="running", pct=8, stage="Đang bóc link Shopee Video gốc sạch không watermark...", log=f"Bóc link Shopee Video trực tiếp cho: {product_name}")
                items, sh_errs = _sh_search_direct(raw_shopee)
                if sh_errs:
                    _LAST_DOWNLOAD_ERRORS.extend(sh_errs)
            else:
                _upd(status="running", pct=8, stage=f"Đang tìm video sản phẩm cho: {product_name}...", log=f"Tìm tự động trên TikTok/YouTube cho: {product_name}")
                pool_target = max(num_videos * 2, num_videos + 4)
                items = _search_tiktok_videos(product_name, max_results=pool_target, auto_expand=auto_expand_kw, shopee_links_raw="")

            if not items:
                _upd(
                    status="error", pct=100,
                    stage="Không tìm/bóc được video nào khớp sản phẩm.",
                    extra={
                        "error_msg": "Không bóc được link MP4 từ Shopee hoặc không tìm thấy video phù hợp. Kiểm tra lại link Shopee Video hoặc rút gọn tên sản phẩm.",
                        "download_errors": list(_LAST_DOWNLOAD_ERRORS),
                        "search_errors": list(_LAST_SEARCH_ERRORS),
                        "rejected": list(_LAST_REJECTED_CANDIDATES[:15]),
                    },
                )
                return

            jdata["candidates"] = [
                {
                    "title": str(it.get("title") or "(không tiêu đề)"),
                    "url": str(it.get("url") or ""),
                    "source": str(it.get("source") or ""),
                    "pct": int(round(float(it.get("score", 0) or 0) * 100)),
                    "author": str(it.get("author") or ""),
                }
                for it in items[:max(num_videos, 8)]
            ]
            _upd(pct=16, stage=f"Đã có {len(items)} nguồn video — bắt đầu tải...", log=f"Tìm/bóc được {len(items)} video nguồn.")

            work_dir = _t8_bg.job_dir(job_id) / "work"
            work_dir.mkdir(parents=True, exist_ok=True)
            downloaded: list[Path] = []
            used_items: list[dict] = []
            raw_captions: list[str] = []

            target_dl = len(items) if has_shopee_links else num_videos
            for idx, it in enumerate(items, 1):
                if len(downloaded) >= target_dl:
                    break
                dl_pct = 16 + int(24 * (len(downloaded) / max(1, target_dl)))
                _upd(
                    pct=dl_pct,
                    stage=f"Đang tải video ({len(downloaded)+1}/{target_dl} — nguồn #{idx})...",
                    log=f"Tải nguồn #{idx}: {str(it.get('title') or '')[:60]}",
                )
                dest = work_dir / f"src_{len(downloaded)+1:02d}.mp4"
                if _download_video(it, dest):
                    downloaded.append(dest)
                    used_items.append(it)
                    if it.get("title"):
                        raw_captions.append(str(it["title"]))
                    if it.get("used_watermarked"):
                        _upd(warn=f"Nguồn #{idx} ({it.get('url')}) không có bản sạch trên CDN nên phải tạm dùng watermarkVideoUrl — AI Vision sẽ cố che/xóa logo.")
                    else:
                        used_tag = str(it.get("used_url") or "").split("/")[-1]
                        used_tier = str(it.get("used_tier") or "direct")
                        sz_mb = (dest.stat().st_size / (1024 * 1024)) if dest.exists() else 0.0
                        _upd(log=f"Đã tải sạch nguồn #{idx} [{used_tier} | {sz_mb:.2f} MB]: {used_tag}")

            if used_items:
                items = used_items

            if not downloaded:
                _upd(
                    status="error", pct=100,
                    stage="Không tải được video nào.",
                    extra={
                        "error_msg": "Tất cả nguồn đều tải thất bại (xem chi tiết lỗi bên dưới).",
                        "download_errors": list(_LAST_DOWNLOAD_ERRORS),
                        "search_errors": list(_LAST_SEARCH_ERRORS),
                    },
                )
                return

            if num_videos >= 2 and len(downloaded) == 1 and require_multi_video and not has_shopee_links:
                _upd(
                    status="error", pct=100,
                    stage="Mới tải được 1 video — dừng theo tùy chọn bắt buộc >= 2 video.",
                    extra={
                        "error_msg": "Chỉ tải được 1 video khớp từ khóa. Hãy rút gọn tên sản phẩm hoặc bỏ tích 'Bắt buộc có ít nhất 2 video khác nhau'.",
                        "rejected": list(_LAST_REJECTED_CANDIDATES[:15]),
                    },
                )
                return

            downloaded, dropped_static = _t8_filter_static_videos(downloaded)
            if dropped_static:
                _upd(log="Đã loại clip ảnh tĩnh: " + ", ".join(dropped_static))
            # _TAB8_TRIMMED_OUTRO_
            _trimmed_list = []
            for _vp_tr in downloaded:
                _vp_new, _tr_sec = _t8_trim_black_outro(_vp_tr)
                if _tr_sec > 0:
                    _upd(log=f'Đã tự cắt bỏ {_tr_sec:.1f}s outro đen/CapCut cuối clip {_vp_tr.name}')
                _trimmed_list.append(_vp_new)
            downloaded = _trimmed_list
            if not downloaded:
                _upd(status="error", pct=100, stage="Tất cả clip đều là ảnh tĩnh.", extra={"error_msg": "Các nguồn tải về đều bị đứng hình/ảnh tĩnh."})
                return

            _upd(pct=44, stage=f"AI đang chọn cảnh đẹp nhất từ {len(downloaded)} video...", log="Phân tích khung hình bắt highlight 3 giây đầu.")
            base_cut_plan, cut_note = _plan_ai_highlight_cuts(
                video_paths=downloaded,
                product_name=product_name,
                target_duration=float(target_duration),
                api_key=api_key,
                work_dir=work_dir,
                use_ai_vision=bool(cfg_snap.get("ai_highlight_cut", True)),
            )
            _upd(pct=50, log=f"Kế hoạch cắt gốc: {cut_note}")

            ai_wm_boxes_map = {}
            if cfg_snap.get("clean_wm_corners", True) and api_key:
                _upd(pct=54, stage="AI Vision đang quét chữ cũ / tên kênh / hashtag trên từng clip...", log="Chạy AI Vision quét overlay.")
                total_b = 0
                for _vp in downloaded:
                    _bxs = _t8_detect_overlay_boxes_ai(_vp, api_key, 720, 1280)
                    ai_wm_boxes_map[str(_vp)] = _bxs
                    total_b += len(_bxs)
                _upd(pct=60, log=f"AI Vision phát hiện {total_b} vùng overlay trên {len(downloaded)} clip.")

            out_root = ROOT_DIR / "outputs" / "product_mashup"
            out_root.mkdir(parents=True, exist_ok=True)
            safe_prod_slug = re.sub(r"[^a-zA-Z0-9]+", "_", _strip_accents(product_name)).strip("_")[:32] or "san_pham"
            bgm_pool = list(bgm_pool_src)
            random.shuffle(bgm_pool)
            variant_results = []

            for v_idx in range(num_variants):
                v_num = v_idx + 1
                p_base = 60 + int(36 * (v_idx / num_variants))
                _upd(
                    pct=p_base,
                    stage=f"Biến thể {v_num}/{num_variants}: viết kịch bản, lồng giọng AI & dựng video...",
                    log=f"Bắt đầu xuất Biến thể {v_num}/{num_variants}.",
                )
                v_work = work_dir / f"var_{v_num}"
                v_work.mkdir(parents=True, exist_ok=True)
                v_cfg = dict(cfg_snap)
                v_cfg["variant_idx"] = v_idx
                v_cfg["_ai_wm_boxes_map"] = ai_wm_boxes_map
                v_cfg["clean_wm_corners"] = bool(cfg_snap.get("clean_wm_corners", True))
                v_cfg["blur_old_sub"] = bool(cfg_snap.get("blur_old_sub", True))
                v_cfg["mirror_video"] = True if (v_idx % 2 == 1) else bool(cfg_snap.get("mirror_video", False))
                v_cfg["speed_pct"] = [8, 12, 10, 9, 11][v_idx % 5]

                script_data = _t8_build_variant_script(
                    product_name, raw_captions, api_key, "",
                    target_duration=target_duration, speed_pct=int(v_cfg["speed_pct"]), variant_idx=v_idx,
                )
                sub_lines = script_data.get("sub_lines") or [script_data["sub_text"]]
                voice_wav_path = None
                sub_cues = []
                eff_dur = float(target_duration)
                if v_cfg.get("tts_chk", True):
                    voice_wav_path, sub_cues, voice_dur, _tts_lbl = _synthesize_tts_with_sub_cues(sub_lines, v_cfg, v_work)
                    if voice_wav_path and voice_dur > 1.0:
                        eff_dur = max(float(target_duration), voice_dur + 0.45)

                v_cut_plan = _t8_build_variant_cut_plan(downloaded, base_cut_plan, eff_dur, v_idx)
                v_bgm = bgm_pool[v_idx % len(bgm_pool)] if bgm_pool else chosen_bgm
                out_filename = f"{safe_prod_slug}_V{v_num}_{time.strftime('%Y%m%d_%H%M%S')}.mp4"
                out_mp4 = out_root / out_filename

                ok_build, build_info = _build_mashup_video(
                    video_paths=downloaded,
                    out_path=out_mp4,
                    work_dir=v_work,
                    target_duration=int(round(eff_dur)),
                    sub_text=script_data["sub_text"],
                    cfg=v_cfg,
                    logo_bytes=active_logo_bytes,
                    bgm_path=v_bgm,
                    sub_cues=sub_cues,
                    voice_wav_path=voice_wav_path,
                    cut_plan_override=v_cut_plan,
                )
                if not ok_build or not out_mp4.exists():
                    _upd(warn=f"Biến thể {v_num} lỗi FFmpeg: {build_info}")
                    continue

                _upd(pct=min(96, p_base + int(24 / num_variants)), stage=f"Biến thể {v_num}/{num_variants}: đang đẩy lên Google Drive...", log=f"Xuất xong {out_filename}, bắt đầu đẩy Drive.")
                drive_res = _upload_mashup_to_gdrive(out_mp4, f"{product_name} V{v_num}", script_data)
                variant_results.append({
                    "variant_num": v_num,
                    "filename": out_filename,
                    "local_path": str(out_mp4),
                    "product_name": product_name,
                    "script_data": script_data,
                    "items": [
                        {"url": str(it.get("url") or ""), "title": str(it.get("title") or ""), "used_watermarked": bool(it.get("used_watermarked", False))}
                        for it in items
                    ],
                    "used_bgm": str(build_info or ""),
                    "drive_res": drive_res if isinstance(drive_res, dict) else {},
                })
                _upd(extra={"variants": variant_results})

            if not variant_results:
                _upd(status="error", pct=100, stage="Không xuất được biến thể video nào.", extra={"error_msg": "FFmpeg không tạo được biến thể nào (xem cảnh báo bên dưới)."})
                return

            _upd(
                status="done",
                pct=100,
                stage=f"✅ Hoàn thành {len(variant_results)} biến thể Shopee Affiliate sạch!",
                log=f"Đã hoàn tất {len(variant_results)}/{num_variants} biến thể.",
                extra={"variants": variant_results, "download_errors": list(_LAST_DOWNLOAD_ERRORS)},
            )
    except Exception as exc:
        _upd(
            status="error",
            pct=100,
            stage=f"Lỗi: {type(exc).__name__}",
            extra={"error_msg": f"{type(exc).__name__}: {exc}", "traceback": _t8_tb.format_exc()[-1500:]},
        )
    finally:
        _t8_bg.unmark_active(job_id)

def _t8_get_video_bytes(path_str: str, job_id: str) -> bytes | None:
    p = Path(str(path_str or ""))
    if not p.exists() or not p.is_file():
        return None
    cache = st.session_state.setdefault("p8_bytes_cache", {})
    if cache.get("_job_id") != job_id:
        cache = {"_job_id": job_id}
        st.session_state["p8_bytes_cache"] = cache
    st_info = p.stat()
    ck = f"{p}|{st_info.st_size}|{int(st_info.st_mtime)}"
    if ck not in cache:
        cache[ck] = p.read_bytes()
    return cache[ck]

if st.button("🚀 Chạy ngầm: tải Shopee sạch / tìm video, lắp ghép & xuất biến thể", type="primary", use_container_width=True, key="p8_button_l4870"):
    if not product_name.strip():
        st.warning("Hãy nhập tên sản phẩm trước khi chạy.")
        st.stop()
    new_jid = f"t8_{time.strftime('%Y%m%d_%H%M%S')}_{_t8_uuid.uuid4().hex[:6]}"
    init_data = {
        "job_id": new_jid,
        "status": "queued",
        "progress": 1,
        "stage": "Đang khởi tạo tiến trình chạy ngầm trên server...",
        "product_name": product_name.strip(),
        "num_videos": int(num_videos),
        "num_variants": int(num_variants),
        "created_at": time.strftime("%H:%M %d/%m"),
        "logs": [],
        "warnings": [],
        "candidates": [],
        "variants": [],
        "download_errors": [],
        "search_errors": [],
        "rejected": [],
        "error_msg": "",
    }
    _t8_bg.write_job(new_jid, init_data, set_latest=True)
    snap_payload = {
        "product_name": product_name.strip(),
        "shopee_links_raw": str(st.session_state.get("tab8_shopee_links_raw", "") or "").strip(),
        "num_videos": int(num_videos),
        "target_duration": int(target_duration),
        "num_variants": int(num_variants),
        "auto_expand_kw": bool(auto_expand_kw),
        "require_multi_video": bool(require_multi_video),
        "api_key": _get_gemini_key(gemini_key_input),
        "cfg": dict(cfg),
        "bgms": [str(x) for x in (bgms or [])],
        "chosen_bgm_path": str(chosen_bgm_path) if chosen_bgm_path else "",
        "active_logo_bytes": active_logo_bytes,
    }
    _t8_bg.mark_active(new_jid)
    t_bg = _t8_threading.Thread(target=_t8_run_background_job, args=(new_jid, snap_payload), daemon=True)
    t_bg.start()
    st.rerun()

# --- THEO DOI TIEN TRINH CHAY NGAM (THOAT TAB DIEN THOAI QUAY LAI VAN CO KET QUA) ---
_latest_job = _t8_bg.read_latest_job()

if _latest_job and _latest_job.get("status") in ("queued", "running"):
    _active_jid = str(_latest_job["job_id"])

    @st.fragment(run_every=2.0)
    def _t8_live_job_monitor() -> None:
        jb = _t8_bg.read_job(_active_jid)
        if not jb:
            return
        st_val = jb.get("status", "running")
        if st_val in ("done", "error"):
            st.rerun()
        with st.container(border=True):
            hc1, hc2 = st.columns([3.2, 1.0])
            hc1.markdown(
                f"### ⚙️ Đang chạy ngầm: **{jb.get('product_name', '')}** (`{jb.get('created_at', '')}`)\n"
                "Bạn có thể **thoát sang Facebook / tắt màn hình điện thoại** — tiến trình vẫn chạy trên server và sẽ hiện kết quả ngay khi quay lại."
            )
            if hc2.button("🔄 Làm mới", key=f"t8_ref_{_active_jid}", use_container_width=True):
                st.rerun(scope="fragment")
            pct = max(1, min(99, int(jb.get("progress") or 1)))
            st.progress(pct / 100.0, text=f"{pct}% — {jb.get('stage') or 'Đang xử lý...'}")
            cands = jb.get("candidates") or []
            if cands:
                with st.expander(f"Nguồn video đã xác thực ({len(cands)})", expanded=False):
                    for idx_c, c_it in enumerate(cands, 1):
                        st.markdown(f"- **#{idx_c}** [`{c_it.get('pct', 0)}%` | `{c_it.get('source', '')}`]: {c_it.get('title', '')} — [Link]({c_it.get('url', '')})")
            logs = jb.get("logs") or []
            if logs:
                with st.expander("Nhật ký xử lý trực tiếp", expanded=False):
                    st.code("\n".join(logs[-20:]))

    _t8_live_job_monitor()

elif _latest_job and _latest_job.get("status") == "error":
    _err_jid = str(_latest_job["job_id"])
    with st.container(border=True):
        st.error(f"❌ Job **{_latest_job.get('product_name', '')}** (`{_latest_job.get('created_at', '')}`): {_latest_job.get('error_msg') or _latest_job.get('stage')}")
        if _latest_job.get("rejected"):
            with st.expander(f"Các video bị loại ({len(_latest_job['rejected'])})", expanded=False):
                for rj in _latest_job["rejected"]:
                    st.code(rj)
        if _latest_job.get("download_errors"):
            with st.expander("Chi tiết lỗi tải video", expanded=True):
                for e_dl in _latest_job["download_errors"]:
                    st.code(e_dl)
        if _latest_job.get("search_errors"):
            with st.expander("Chi tiết lỗi tìm kiếm", expanded=False):
                for e_s in _latest_job["search_errors"]:
                    st.code(e_s)
        if _latest_job.get("traceback"):
            with st.expander("Traceback kỹ thuật", expanded=False):
                st.code(_latest_job["traceback"])
        if st.button("🗑️ Xóa thông báo lỗi này", key=f"t8_clr_err_{_err_jid}"):
            _t8_bg.clear_latest_job()
            st.rerun()

elif _latest_job and _latest_job.get("status") == "done":
    _done_jid = str(_latest_job["job_id"])
    _vlist = _latest_job.get("variants") or []
    _top_c1, _top_c2 = st.columns([3.4, 1.0])
    _top_c1.success(f"✅ Hoàn thành **{len(_vlist)} biến thể** cho **{_latest_job.get('product_name', '')}** (`{_latest_job.get('created_at', '')}`)")
    if _top_c2.button("🗑️ Xóa kết quả cũ", key=f"t8_clr_ok_{_done_jid}", use_container_width=True):
        _t8_bg.clear_latest_job()
        st.session_state.pop("p8_bytes_cache", None)
        st.rerun()

    for _wn in (_latest_job.get("warnings") or []):
        st.warning(_wn)

    if _vlist:
        _vtabs = st.tabs([f"Biến thể {v['variant_num']}" for v in _vlist]) if len(_vlist) > 1 else [st.container()]
        for _vt, _vr in zip(_vtabs, _vlist):
            with _vt:
                _vdr = _vr.get("drive_res") or {}
                if _vdr.get("ok"):
                    _fn = _vdr.get("folder_name") or "Google Drive"
                    _fu = _vdr.get("folder_url") or ""
                    _vu = _vdr.get("view_url") or _vdr.get("video_url") or ""
                    _lps = []
                    if _fu:
                        _lps.append(f"[📂 Mở thư mục Drive]({_fu})")
                    if _vu:
                        _lps.append(f"[🎬 Xem video trên Drive]({_vu})")
                    st.success(f"☁️ Đã đẩy lên Google Drive (**{_fn}**) — " + (" | ".join(_lps) if _lps else "Thành công!"))
                elif _vdr.get("error"):
                    _eg = str(_vdr.get("error") or "")
                    if "invalid_grant" in _eg.lower():
                        st.warning("Token Google Drive đã hết hạn (invalid_grant). Video vẫn tải trực tiếp bình thường bên dưới.")
                    else:
                        st.warning(f"Chưa đẩy được lên Google Drive: {_eg}")

                st.caption(f"💾 File: `{_vr.get('local_path')}` | 🎵 Nhạc nền: `{_vr.get('used_bgm') or 'Mặc định'}`")
                _vbytes = _t8_get_video_bytes(_vr.get("local_path", ""), _done_jid)
                _vc1, _vc2 = st.columns([1.0, 1.3])
                with _vc1:
                    if _vbytes:
                        st.video(_vbytes)
                        st.download_button(
                            f"⬇️ Tải Biến thể {_vr['variant_num']} (.mp4)",
                            data=_vbytes,
                            file_name=_vr["filename"],
                            mime="video/mp4",
                            key=f"p8_dl_{_done_jid}_{_vr['variant_num']}",
                            use_container_width=True,
                        )
                    else:
                        st.warning("File video không còn trên ổ đĩa tạm của server (hãy mở link Google Drive ở trên để tải).")
                with _vc2:
                    _vsd = _vr.get("script_data") or {}
                    st.text_input("Tiêu đề Shopee", value=str(_vsd.get("shopee_title") or ""), key=f"p8_ti_{_done_jid}_{_vr['variant_num']}")
                    st.text_area("Mô tả / Caption Shopee (sạch)", value=str(_vsd.get("shopee_caption") or ""), height=100, key=f"p8_ca_{_done_jid}_{_vr['variant_num']}")
                    st.text_area("Phụ đề đã chèn", value=str(_vsd.get("sub_text") or ""), height=80, key=f"p8_su_{_done_jid}_{_vr['variant_num']}")

        # CSV tong hop tat ca bien the
        csv_buf = io.StringIO()
        w_csv = csv.writer(csv_buf)
        w_csv.writerow(["variant", "product_name", "shopee_title", "shopee_caption", "sub_text", "source_urls", "gdrive_folder_url"])
        for _vr in _vlist:
            _vsd = _vr.get("script_data") or {}
            w_csv.writerow([
                _vr.get("variant_num"),
                _vr.get("product_name", ""),
                _vsd.get("shopee_title", ""),
                _vsd.get("shopee_caption", ""),
                _vsd.get("sub_text", ""),
                " | ".join(it.get("url", "") for it in (_vr.get("items") or [])),
                (_vr.get("drive_res") or {}).get("folder_url", ""),
            ])
        st.download_button(
            "📄 Tải file CSV nội dung đăng (tất cả biến thể)",
            data=csv_buf.getvalue().encode("utf-8-sig"),
            file_name=f"shopee_mashup_{_done_jid}.csv",
            mime="text/csv",
            key=f"p8_csv_{_done_jid}",
        )
