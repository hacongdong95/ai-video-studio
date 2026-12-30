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
    "speed_pct": 20,
    "pitch_hz": 0,
    "tts_vol": 1.15,
    "bgm_under_voice_vol": 0.14,
    "ai_highlight_cut": True,
    "sub_y_pct": 76,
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


# === T7_UNIFIED_BGM_SYNC_START ===
from studio_all_in_one.unified_bgm_manager import list_all_unified_bgms as _t7_list_all_unified_bgms
def _list_all_bgms(*args, **kwargs):
    return _t7_list_all_unified_bgms()
# === T7_UNIFIED_BGM_SYNC_END ===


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
    "phim", "bluetooth", "wireless", "chuot", "wifi", "khong", "cap", "typec", "usb", "led", "rgb",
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

    brand_spaced = " ".join(brand_tokens).strip()
    brand_fused = "".join(brand_tokens).strip()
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
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=14,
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


# === FRESH_POOL_DEDUP_START ===
import json as _fp_json, time as _fp_time, random as _fp_random

_FP_HISTORY_FILE = Path("outputs/tab8_jobs/_used_video_ids.json")

def _fp_load_used_ids() -> set:
    try:
        if _FP_HISTORY_FILE.exists():
            data = _fp_json.loads(_FP_HISTORY_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return set(str(x) for x in data[-400:])
    except Exception:
        pass
    return set()

def _fp_save_used_ids(ids) -> None:
    try:
        _FP_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        merged = list(_fp_load_used_ids() | set(str(x) for x in (ids or []) if x))[-500:]
        _FP_HISTORY_FILE.write_text(_fp_json.dumps(merged, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass

def _fp_extract_vid(url: str) -> str:
    u = str(url or "")
    m = re.search(r"(?:v=|/shorts/|/video/)([A-Za-z0-9_-]{6,24})", u)
    return m.group(1) if m else u.strip()

def _fp_enforce_fresh_pool(items, target_n: int, allow_expand: bool = True):
    target_n = max(1, int(target_n or 5))
    used_ids = _fp_load_used_ids()
    fresh, seen_batch = [], set()
    fallback_old = []

    for it in (items or []):
        vid = _fp_extract_vid(it.get("url") or it.get("play") or "")
        if not vid or vid in seen_batch:
            continue
        seen_batch.add(vid)
        if vid in used_ids:
            fallback_old.append(it)
        else:
            fresh.append(it)

    _fp_random.shuffle(fresh)
    out = fresh[:target_n]
    if len(out) < target_n and allow_expand:
        for it in fallback_old:
            if len(out) >= target_n:
                break
            out.append(it)
    return out
# === FRESH_POOL_DEDUP_END ===

# === TIKTOK_PRIORITY_POOL_START ===
import base64 as _tp_b64, urllib.parse as _tp_up, requests as _tp_req

def _tp_decode_search_urls(html_text: str) -> str:
    """Giai ma link chuyen huong Base64 cua Bing (u=a1...) va URL-encoded cua DuckDuckGo."""
    if not html_text:
        return ""
    extra = []
    for b64_u in re.findall(r"[?&]u=a1([A-Za-z0-9_-]{12,})", html_text):
        try:
            pad = "=" * ((4 - len(b64_u) % 4) % 4)
            dec = _tp_b64.urlsafe_b64decode(b64_u + pad).decode("utf-8", errors="ignore")
            if dec:
                extra.append(dec)
        except Exception:
            pass
    return _tp_up.unquote(html_text) + "\n" + "\n".join(extra)


def _tp_slugify_vi(text: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", str(text or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("đ", "d").replace("Đ", "D").lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def _tp_collect_tiktok_candidates(query: str, limit: int = 8) -> list:
    out, seen = [], set()
    q_clean = re.sub(r"\s+", " ", str(query or "")).strip()
    if not q_clean:
        return out

    hdrs = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    }

    def _add_vid(vu: str, title_hint: str = "", author_hint: str = "", src_tag: str = "tiktok_web", sc: float = 0.94):
        m = re.search(r"https?://(?:www\.|m\.)?tiktok\.com/@([A-Za-z0-9._-]+)/video/(\d{15,22})", vu)
        if not m:
            return
        vid = m.group(2)
        if vid in seen:
            return
        seen.add(vid)
        clean_u = f"https://www.tiktok.com/@{m.group(1)}/video/{vid}"
        title = title_hint.strip() or q_clean
        author = author_hint.strip() or m.group(1)
        if not title_hint:
            try:
                oe = _tp_req.get("https://www.tiktok.com/oembed", params={"url": clean_u}, headers=hdrs, timeout=4)
                if oe.status_code == 200:
                    jd = oe.json() or {}
                    title = str(jd.get("title") or title).strip()
                    author = str(jd.get("author_name") or author).strip()
            except Exception:
                pass
        out.append({
            "url": clean_u,
            "title": title,
            "author": author,
            "source": src_tag,
            "score": sc,
            "match_tier": "exact",
        })

    seed_pages = []

    # 1) Tim qua thu vien ddgs / duckduckgo_search (on dinh nhat, it bi captcha)
    try:
        try:
            from ddgs import DDGS as _DDGS
        except Exception:
            from duckduckgo_search import DDGS as _DDGS
        with _DDGS() as _ddgs:
            for q_dd in (f'site:tiktok.com/@ {q_clean}', f'site:tiktok.com {q_clean} review'):
                if len(out) >= limit:
                    break
                for row in (_ddgs.text(q_dd, region="vn-vi", max_results=15) or []):
                    href = str(row.get("href") or row.get("link") or "")
                    ttl = str(row.get("title") or "")
                    if "/video/" in href and "tiktok.com" in href:
                        _add_vid(href, title_hint=ttl, src_tag="tiktok_ddgs", sc=0.95)
                        if len(out) >= limit:
                            return out
                    elif "tiktok.com/discover/" in href or "tiktok.com/tag/" in href:
                        su = href.split("?")[0].rstrip("/")
                        if su not in seed_pages:
                            seed_pages.append(su)
    except Exception:
        pass

    # 2) Tim link TikTok qua Bing (giai ma u=a1 Base64)
    if len(out) < limit:
        for q in (f'site:tiktok.com/@ {q_clean}', f'site:tiktok.com {q_clean} review', f'tiktok {q_clean}'):
            if len(out) >= limit:
                break
            try:
                r = _tp_req.get(
                    f"https://www.bing.com/search?q={_tp_up.quote_plus(q)}&count=25&mkt=vi-VN",
                    headers=hdrs,
                    timeout=8,
                )
                if r.status_code == 200 and r.text:
                    blob = _tp_decode_search_urls(r.text)
                    for m in re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/@[A-Za-z0-9._-]+/video/\d{15,22}", blob):
                        _add_vid(m.group(0), src_tag="tiktok_bing", sc=0.95)
                        if len(out) >= limit:
                            return out
                    for sm in re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/(?:discover|tag)/[A-Za-z0-9._%-]+", blob):
                        su = sm.group(0).split("?")[0].rstrip("/")
                        if su not in seed_pages:
                            seed_pages.append(su)
            except Exception:
                pass

    # 3) Bo sung DuckDuckGo HTML
    if len(out) < limit:
        for q in (f'site:tiktok.com {q_clean}', f'site:tiktok.com/@ {q_clean} review'):
            try:
                r = _tp_req.post(
                    "https://html.duckduckgo.com/html/",
                    data={"q": q, "kl": "vn-vi"},
                    headers=hdrs,
                    timeout=8,
                )
                if r.status_code == 200 and r.text:
                    blob = _tp_decode_search_urls(r.text)
                    for m in re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/@[A-Za-z0-9._-]+/video/\d{15,22}", blob):
                        _add_vid(m.group(0), src_tag="tiktok_ddg", sc=0.94)
                        if len(out) >= limit:
                            return out
                    for sm in re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/(?:discover|tag)/[A-Za-z0-9._%-]+", blob):
                        su = sm.group(0).split("?")[0].rstrip("/")
                        if su not in seed_pages:
                            seed_pages.append(su)
            except Exception:
                pass

    # 4) Boc truc tiep trang TikTok /discover/ & /tag/
    if len(out) < limit:
        slug = _tp_slugify_vi(q_clean)
        if slug:
            for gen_u in (f"https://www.tiktok.com/discover/{slug}", f"https://www.tiktok.com/tag/{slug.replace('-', '')}"):
                if gen_u not in seed_pages:
                    seed_pages.append(gen_u)
        for sp_u in seed_pages[:4]:
            if len(out) >= limit:
                break
            try:
                rs = _tp_req.get(sp_u, headers=hdrs, timeout=8)
                if rs.status_code == 200 and rs.text:
                    if "_extract_videos_from_tiktok_html" in globals():
                        for v_it in _extract_videos_from_tiktok_html(rs.text):
                            _add_vid(
                                str(v_it.get("url") or ""),
                                title_hint=str(v_it.get("title") or ""),
                                author_hint=str(v_it.get("author") or ""),
                                src_tag="tiktok_discover",
                                sc=0.93,
                            )
                            if len(out) >= limit:
                                return out
                    else:
                        for m in re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/@[A-Za-z0-9._-]+/video/\d{15,22}", rs.text):
                            _add_vid(m.group(0), src_tag="tiktok_discover", sc=0.93)
                            if len(out) >= limit:
                                return out
            except Exception:
                pass

    return out

# === SHOPEE_ADB_SCRCPY_START ===
def _tp_collect_shopee_adb(query: str, limit: int = 6) -> list[dict]:
    try:
        from studio_all_in_one.shopee_adb_harvester import collect_shopee_video_links_adb, get_connected_device
        if not get_connected_device():
            return []
        return collect_shopee_video_links_adb(query, target_n=int(limit or 6), max_swipes=max(12, int(limit or 6) * 3), launch_scrcpy=True)
    except Exception:
        return []
# === SHOPEE_ADB_SCRCPY_END ===

def _tp_is_vertical_9x16_item(it: dict) -> bool:
    """Chi cho phep nguon video doc 9:16 thuc su (loai thang YouTube /watch?v= va metadata ngang)."""
    u = str(it.get("url") or "").lower()
    src = str(it.get("source") or "").lower()
    try:
        w = int(float(it.get("width") or 0))
        h = int(float(it.get("height") or 0))
    except Exception:
        w, h = 0, 0
    if w > 0 and h > 0 and (h <= w or (h / float(w)) < 1.15):
        return False
    if "youtube.com/watch" in u or "youtu.be/" in u:
        return False
    if any(k in u for k in ("tiktok.com", "/shorts/", "facebook.com/reel", "fb.watch", "instagram.com/reel", "douyin.com", "shopee.vn", "shp.ee", "sv.shopee")):
        return True
    if any(k in src for k in ("tiktok", "shopee", "reel", "douyin")):
        return True
    return False

def _tp_prioritize_and_fill(items, query: str, target_n: int, allow_expand: bool = True):
    target_n = max(1, int(target_n or 4))
    items = list(items or [])
    tt = [x for x in items if "tiktok.com" in str(x.get("url") or "").lower()]
    if len(tt) < target_n:
        extra_tt = _tp_collect_tiktok_candidates(query, limit=target_n * 2)
        seen_u = {str(x.get("url") or "") for x in items}
        for et in extra_tt:
            if et["url"] not in seen_u:
                items.insert(0, et)
                seen_u.add(et["url"])
                tt.append(et)

    # Loc cung chi giu video doc 9:16 chuan dien thoai (bo video YouTube ngang 16:9)
    vert_items = [x for x in items if _tp_is_vertical_9x16_item(x)]
    if vert_items:
        items = vert_items

    # Sap xep uu tien: 0=TikTok, 1=Shopee Video/Reels/Douyin, 2=YouTube Shorts, 3=khac
    def _prio(it):
        u = str(it.get("url") or "").lower()
        src = str(it.get("source") or "").lower()
        if "tiktok.com" in u or "tiktok" in src:
            return (0, -float(it.get("score") or 0.9))
        if any(k in u for k in ("shopee", "shp.ee", "facebook.com/reel", "instagram.com/reel", "douyin")) or any(k in src for k in ("shopee", "reel", "douyin")):
            return (1, -float(it.get("score") or 0.85))
        if "/shorts/" in u or "short" in src:
            return (2, -float(it.get("score") or 0.8))
        return (3, -float(it.get("score") or 0.6))

    items.sort(key=_prio)

    dedup, seen = [], set()
    for it in items:
        u = str(it.get("url") or "").strip()
        m = re.search(r"(?:v=|/shorts/|/video/|/reel/)([A-Za-z0-9_-]{6,24})", u)
        k = m.group(1) if m else u
        if not k or k in seen:
            continue
        seen.add(k)
        dedup.append(it)
    return dedup[:max(target_n + 2, 8)]
# === TIKTOK_PRIORITY_POOL_END ===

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
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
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
            with requests.get(mp4_url, stream=True, headers=headers, timeout=18) as r:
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
                "--ffmpeg-location", _get_ffmpeg_exe(),
                "-f", "bv*[height>=720][ext=mp4]+ba[ext=m4a]/bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b[ext=mp4]/b",
                "--merge-output-format", "mp4",
                "--no-playlist",
                "--no-warnings",
                "-o", str(out_path),
                url,
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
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
                for key in ("hdplay", "play", "wmplay"):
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
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
            )
            val = float(proc.stdout.strip())
            if val > 0:
                return val
        except Exception:
            pass
    try:
        proc = subprocess.run([_get_ffmpeg_exe(), "-i", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 10.0


def _has_audio_stream(path: Path) -> bool:
    try:
        proc = subprocess.run([_get_ffmpeg_exe(), "-i", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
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


def _render_sub_overlay_image(text: str, cfg: dict[str, Any], out_size: tuple[int, int] = (1080, 1920)) -> Image.Image:
    W, H = out_size
    scale = W / 720.0
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if not str(text or "").strip():
        return canvas

    draw = ImageDraw.Draw(canvas)
    txt = str(text).strip()
    if cfg.get("sub_upper"):
        txt = txt.upper()
    font_sz = max(18, int(round(float(cfg.get("sub_font_size", 32)) * scale)))
    stroke_w = max(0, int(round(float(cfg.get("sub_stroke_w", 2)) * scale)))
    font = _load_vietnamese_font(font_sz, bold=bool(cfg.get("sub_bold", True)))

    margin_x = int(round(28 * scale))
    pad_x = int(round(22 * scale))
    pad_y = int(round(14 * scale))
    max_w = min(W - 2 * (margin_x + pad_x), int(W * (max(48.0, min(90.0, float(cfg.get("sub_max_w", 84)))) / 100.0)))
    lines = _wrap_text_lines(draw, txt, font, max_w, stroke_w)
    if not lines:
        return canvas

    line_bboxes = [draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_w) for ln in lines]
    line_ws = [max(1, b[2] - b[0]) for b in line_bboxes]
    line_hs = [max(font_sz, b[3] - b[1]) for b in line_bboxes]
    line_gap = int(round(font_sz * 0.28))
    total_h = sum(line_hs) + line_gap * (len(lines) - 1)
    block_w = min(W - 2 * (margin_x + pad_x), max(line_ws))

    # Giu chuan toa do Y tu tren xuong theo preset (mac dinh 76% chuan TikTok/Shopee, khong cham day)
    y_pct = max(12.0, min(90.0, float(cfg.get("sub_y_pct", 76))))
    box_h = total_h + pad_y * 2
    box_w = min(W - 2 * margin_x, block_w + pad_x * 2)
    bx0 = (W - box_w) // 2
    by0 = int(round(H * (y_pct / 100.0))) - box_h // 2
    by0 = max(int(H * 0.08), min(H - box_h - int(round(24 * scale)), by0))
    top_y = by0 + pad_y

    if cfg.get("sub_bg_on", True):
        bg_op = max(0, min(255, int(round(float(cfg.get("sub_bg_op", 12)) * 2.55))))
        bg_rgba = _hex_to_rgba(str(cfg.get("sub_bg_color", "#0000ff")), bg_op)
        radius = int(round(float(cfg.get("sub_bg_radius", 16)) * scale))
        draw.rounded_rectangle([bx0, by0, bx0 + box_w, by0 + box_h], radius=radius, fill=bg_rgba)

    text_rgba = _hex_to_rgba(str(cfg.get("sub_text_color", "#FFF59B")), 255)
    stroke_rgba = _hex_to_rgba(str(cfg.get("sub_stroke_color", "#000000")), 255)
    cur_y = top_y
    for ln, lw, lh, bb in zip(lines, line_ws, line_hs, line_bboxes):
        x = (W - lw) // 2 - bb[0]
        # Can giua dong chu vao dung tam chieu cao lh (tranh chu tieng Viet co dau bi lech tren/duoi)
        real_h = bb[3] - bb[1]
        y = cur_y + (lh - real_h) // 2 - bb[1]
        if cfg.get("sub_shadow", True):
            sh_off = max(2, int(round(3 * scale)))
            draw.text((x + sh_off, y + sh_off), ln, font=font, fill=(0, 0, 0, 165))
        draw.text((x, y), ln, font=font, fill=text_rgba, stroke_width=stroke_w, stroke_fill=stroke_rgba)
        cur_y += lh + line_gap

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


_LAST_GEMINI_ERR = ""


def _call_gemini_parts(
    parts: list[dict[str, Any]],
    api_key: str,
    timeout: int = 45,
    temperature: float = 0.78,
    use_search: bool = False,
) -> str:
    """Gọi Gemini đa phương thức (xoay vòng model, hỗ trợ Google Search grounding & ghi nhận lỗi thật)."""
    global _LAST_GEMINI_ERR
    _LAST_GEMINI_ERR = ""
    if not api_key:
        _LAST_GEMINI_ERR = "Thiếu GEMINI_API_KEY"
        return ""

    models = ("gemini-2.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-lite-latest", "gemini-2.5-flash", "gemini-3-flash-preview")
    for model in models:
        payload: dict[str, Any] = {
            "contents": [{"parts": parts}],
            "generationConfig": {"temperature": float(temperature)},
        }
        if use_search and "2.5" in model:
            payload["tools"] = [{"google_search": {}}]

        for attempt in range(2):
            try:
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
                    json=payload,
                    timeout=timeout,
                )
                if r.status_code == 200:
                    cands = (r.json() or {}).get("candidates") or []
                    if cands:
                        p_list = ((cands[0].get("content") or {}).get("parts")) or []
                        txt = "".join(str(x.get("text") or "") for x in p_list).strip()
                        if txt:
                            _LAST_GEMINI_ERR = ""
                            return txt
                else:
                    _LAST_GEMINI_ERR = f"{model} HTTP {r.status_code}: {(r.text or '')[:140]}"
                    if use_search and "tools" in payload and r.status_code == 400:
                        payload.pop("tools", None)
                        continue
                    if r.status_code in (503, 429) and attempt == 0:
                        time.sleep(1.5)
                        continue
                    break
            except Exception as ex:
                _LAST_GEMINI_ERR = f"{model} exception: {str(ex)[:120]}"
                if attempt == 0:
                    time.sleep(1.0)
                    continue
                break
    return ""


def _build_product_sales_dossier(
    product_name: str,
    video_paths: list[Path],
    raw_captions: list[str],
    api_key: str,
    work_dir: Path,
) -> str:
    """1) Tách lời thoại hay từ các clip nguồn; 2) Dùng AI tra cứu USP/công dụng nổi trội theo tên sản phẩm."""
    import base64 as _b64
    if not api_key:
        return ""

    clean_prod = _sanitize_for_shopee(product_name)
    sections: list[str] = []

    # Buoc A: Tach am thanh tu toi da 2 clip nguon de lay cau review/trai nghiem that dat gia
    try:
        ffmpeg = _get_ffmpeg_exe()
        audio_parts: list[dict[str, Any]] = []
        for idx, vp in enumerate((video_paths or [])[:2]):
            if not vp or not Path(vp).exists():
                continue
            tmp_mp3 = work_dir / f"src_speech_{idx}.mp3"
            r_ex = subprocess.run(
                [ffmpeg, "-y", "-v", "error", "-i", str(vp), "-vn", "-t", "35", "-ac", "1", "-ar", "16000", "-b:a", "32k", str(tmp_mp3)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
            )
            if r_ex.returncode == 0 and tmp_mp3.exists() and tmp_mp3.stat().st_size > 2000:
                audio_parts.append({
                    "inline_data": {
                        "mime_type": "audio/mpeg",
                        "data": _b64.b64encode(tmp_mp3.read_bytes()).decode("ascii"),
                    }
                })
        if audio_parts:
            p_speech = (
                f"Nghe các đoạn audio review thực tế về sản phẩm '{clean_prod}'. "
                f"Hãy chắt lọc ra 5-8 ý/câu nói ĐẮT GIÁ NHẤT về cảm nhận thật, công dụng cụ thể, điểm khiến người dùng bất ngờ hoặc hài lòng "
                f"(bỏ toàn bộ câu chào sáo rỗng, bỏ tên kênh/nền tảng khác). Trả về dạng gạch đầu dòng ngắn gọn bằng tiếng Việt."
            )
            speech_notes = _call_gemini_parts([{"text": p_speech}] + audio_parts, api_key=api_key, timeout=40, temperature=0.4)
            if speech_notes:
                sections.append("CÂU REVIEW & Ý ĐẮT GIÁ TÁCH TỪ VIDEO GỐC:\n" + speech_notes[:900])
    except Exception:
        pass

    # Buoc B: Dung Gemini (+ Google Search) tra cuu cong dung dac biet, cong nghe, chat lieu & USP cua san pham
    try:
        cap_hint = " | ".join(str(c) for c in (raw_captions or [])[:4] if str(c).strip())
        p_usp = (
            f"Bạn là giám đốc thương hiệu & chuyên gia phân tích sản phẩm thương mại điện tử Việt Nam.\n"
            f"Sản phẩm: {clean_prod}\n"
            + (f"Gợi ý từ mô tả clip: {cap_hint[:400]}\n" if cap_hint else "")
            + "Hãy tìm hiểu chính xác sản phẩm này và liệt kê ngắn gọn bằng tiếng Việt:\n"
            "1. NỖI ĐAU THỰC TẾ của khách hàng trước khi dùng sản phẩm này (2 ý cụ thể).\n"
            "2. 4-5 TÍNH NĂNG NỔI TRỘI / CÔNG NGHỆ / CHẤT LIỆU ĐẶC BIỆT (nêu rõ thông số, cơ chế, điểm ăn tiền hơn hàng thường).\n"
            "3. LỢI ÍCH CẢM XÚC & LÝ DO NGHE LÀ MUỐN MUA NGAY (tạo niềm tin thương hiệu).\n"
            "Viết súc tích, thực tế, không chung chung."
        )
        usp_notes = _call_gemini_parts([{"text": p_usp}], api_key=api_key, timeout=35, temperature=0.35, use_search=True)
        if usp_notes:
            sections.append("HỒ SƠ USP & TÍNH NĂNG ĐẶC BIỆT CỦA SẢN PHẨM:\n" + usp_notes[:1200])
    except Exception:
        pass

    return "\n\n".join(sections).strip()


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


def _dedup_sub_lines(lines: list[str]) -> list[str]:
    """Loại bỏ tuyệt đối các câu trùng hoặc gần giống nhau trong cùng 1 video."""
    out: list[str] = []
    seen_sets: list[set[str]] = []
    for raw in lines:
        s = str(raw or "").strip()
        if not s:
            continue
        words = set(_strip_accents(s).lower().split())
        if not words:
            continue
        is_dup = False
        for prev in seen_sets:
            overlap = len(words & prev) / max(1, min(len(words), len(prev)))
            if overlap >= 0.72:
                is_dup = True
                break
        if not is_dup:
            out.append(s)
            seen_sets.append(words)
    return out


# === RANDOM_SCRIPT_STYLE_START ===
import random as _rss_rand, time as _rss_time

_RSS_HOOK_STYLES = [
    ("Bóc phốt / Phản biện", "Mở đầu bằng câu hỏi/nhận xét hơi hoài nghi kiểu 'Ban đầu tưởng đồ rẻ dùng cho vui, ai ngờ...' rồi chứng minh bằng công dụng thật."),
    ("Tình huống đời thường", "Mở đầu bằng nỗi khổ cụ thể (tóc rụng đầy giường, bụi khe cửa, vụn bánh trên ô tô...) rồi đưa sản phẩm ra giải quyết gọn."),
    ("Chốt thẳng vào điểm ăn tiền", "Vào thẳng 1 tính năng mạnh nhất trong 3 giây đầu, không rào đón chào hỏi, câu ngắn dứt khoát."),
    ("Kể chuyện bạn bè mách", "Giọng gần gũi như đang tám với bạn: 'Hôm bữa qua nhà bà chị thấy cái này hay quá phải múc liền...'."),
    ("So sánh trước - sau", "Tập trung mô tả cảm giác trước khi dùng (phiền, tốn sức) vs sau khi dùng (nhẹ tênh, sạch nhanh)."),
    ("Bắt trend / Hài nhẹ", "Giọng duyên dáng, hơi dí dỏm, dùng từ đời thường tự nhiên như người trẻ review thật, tránh văn mẫu bán hàng."),
    ("Review khó tính", "Đóng vai người mua khó tính, soi thẳng điểm mạnh lẫn 1 lưu ý nhỏ để nghe thật và đáng tin."),
    ("Hỏi đáp nhanh", "Mở đầu bằng 1 câu hỏi khách hay thắc mắc nhất rồi trả lời thẳng từng ý ngắn gọn."),
]

_RSS_TONES = [
    "gần gũi, thân thiện như chia sẻ thật với bạn bè (xưng 'mình - mọi người')",
    "năng động, nhanh gọn, dứt khoát kiểu TikToker review đồ gia dụng",
    "tinh tế, nhẹ nhàng, tập trung vào trải nghiệm tiện lợi thực tế",
    "thẳng thắn, nói ngắn gọn đúng trọng tâm, không thổi phồng quá đà",
    "hài hước nhẹ, câu chữ sinh động như đang quay clip đời thường",
]

_RSS_CTAS = [
    "Gắn sẵn ở góc trái màn hình, ai đang cần thì ghé xem giá hời nhé.",
    "Đang có ưu đãi khá ổn ở giỏ hàng, mọi người bấm tham khảo thử.",
    "Link chính hãng mình để ngay bên dưới, chốt sớm kẻo hết mã.",
    "Ai cũng gặp cảnh này thì rước một em về đỡ mệt hẳn nha.",
    "Giá mềm hơn nhiều so với đi mua ngoài, check giỏ hàng ngay kẻo lỡ.",
]

def _rss_build_random_instruction(product_name: str, variant_idx: int = 0) -> str:
    rng = _rss_rand.Random(f"{product_name}|{variant_idx}|{int(_rss_time.time() * 1000)}")
    hook_name, hook_desc = rng.choice(_RSS_HOOK_STYLES)
    tone = rng.choice(_RSS_TONES)
    cta = rng.choice(_RSS_CTAS)
    return (
        f"\n[PHONG CÁCH NGẪU NHIÊN LẦN NÀY — BẮT BUỘC TUÂN THEO]:\n"
        f"- Kiểu mở bài (Hook): {hook_name} — {hook_desc}\n"
        f"- Giọng điệu: {tone}.\n"
        f"- Cấm dùng các câu mở đầu nhàm chán như 'Hôm nay mình sẽ giới thiệu', 'Xin chào mọi người', 'Siêu phẩm cực hot'.\n"
        f"- Câu văn ngắn, tự nhiên như người Việt nói chuyện, mỗi câu 1 ý rõ ràng để đọc voiceover mượt.\n"
        f"- Gợi ý kết bài (có thể biến tấu tự nhiên): {cta}\n"
    )
# === RANDOM_SCRIPT_STYLE_END ===

def _generate_shopee_script(
    product_name: str,
    raw_captions: list[str],
    api_key: str,
    slogan: str = "",
    target_duration: int = 25,
    speed_pct: int = 8,
    variant_idx: int = 0,
    avoid_hooks: list[str] | None = None,
    run_seed: str = "",
    sales_dossier: str = "",
) -> dict[str, Any]:
    """Tạo kịch bản Shopee Video bán hàng chuyên nghiệp, giàu USP sản phẩm, khác biệt 100% giữa các biến thể."""
    import uuid as _uuid
    clean_prod = _sanitize_for_shopee(product_name)
    clean_slogan = _sanitize_for_shopee(slogan) if slogan else ""
    words_per_sec = 2.55 * max(0.78, min(1.38, 1.0 + float(speed_pct) / 100.0))
    target_words = max(32, min(155, int(round(target_duration * words_per_sec))))
    num_lines = max(4, min(12, int(round(target_duration / 3.4))))
    words_per_line = max(7, min(14, int(round(target_words / max(1, num_lines)))))

    seed_tag = run_seed or _uuid.uuid4().hex[:8]
    frameworks = [
        (
            "PAS — Đánh trúng nỗi đau & Giải pháp tức thì",
            "Câu 1 gọi thẳng tình huống ức chế/bất tiện ai cũng từng gặp; các câu giữa chứng minh tính năng đặc biệt của sản phẩm xử lý dứt điểm ra sao; câu cuối chốt đơn mạnh mẽ.",
            "Giọng đồng cảm, sắc sảo, dứt khoát như người từng trải mách nước.",
        ),
        (
            "USP Expert — Bóc tách công nghệ & chất liệu ăn tiền",
            "Câu 1 đặt vấn đề vì sao mẫu này vượt trội hẳn hàng đại trà; các câu giữa đi thẳng vào chất liệu, cơ chế hoạt động, độ bền và trải nghiệm cao cấp tạo niềm tin thương hiệu.",
            "Giọng chuyên gia rành đồ, tự tin, thuyết phục bằng lý lẽ và chi tiết thật.",
        ),
        (
            "Real Review — Trải nghiệm thực chiến nghe là muốn mua",
            "Khai thác các câu nhận xét thật từ video gốc, kể cảm giác bất ngờ ngay lần đầu dùng và sự khác biệt rõ rệt sau khi sử dụng hằng ngày.",
            "Giọng đời thường cuốn hút, chân thật, tạo cảm giác FOMO muốn sở hữu ngay.",
        ),
        (
            "3 Lý do chốt đơn trong 25 giây",
            "Mở đầu nhanh gọn vào thẳng 3 điểm đắt giá nhất khiến sản phẩm này cực kỳ đáng tiền, mỗi ý sắc gọn không lan man.",
            "Nhịp nhanh, năng lượng cao, nhấn mạnh giá trị nhận được.",
        ),
        (
            "So sánh giá trị & Đầu tư thông minh",
            "Chỉ ra sai lầm khi mua hàng rẻ nhanh hỏng, chứng minh chọn đúng mẫu này dùng bền đẹp, tiết kiệm lâu dài mà giá đang cực hời.",
            "Giọng thẳng thắn, thực tế, chạm tâm lý người mua thông thái.",
        ),
        (
            "Góc nhìn người kỹ tính",
            "Mở đầu bằng sự hoài nghi ban đầu rồi kiểm chứng từng điểm nổi bật khiến ngay cả người khó tính nhất cũng phải gật gù.",
            "Giọng khách quan, đáng tin cậy, chốt đơn tự nhiên.",
        ),
    ]
    fw_name, fw_struct, fw_tone = frameworks[int(variant_idx) % len(frameworks)]

    fb_bank = [
        [
            f"Nếu bạn đang đau đầu tìm {clean_prod} dùng bền mà hiệu quả thì xem hết clip này.",
            f"Điểm ăn tiền của {clean_prod} nằm ở thiết kế tối ưu và chất liệu hoàn thiện chắc chắn.",
            "Dùng thực tế thấy thao tác cực nhanh, xử lý gọn vấn đề chỉ trong vài giây.",
            "Cảm giác sử dụng mượt mà, khác hẳn những mẫu giá rẻ nhanh xuống cấp ngoài thị trường.",
            "Đầu tư một lần nhưng dùng ổn định lâu dài cho cả gia đình mỗi ngày.",
            "Đang có mã trợ giá tốt, bấm đặt hàng ngay ở giỏ hàng góc trái màn hình nhé.",
        ],
        [
            f"Lý do vì sao {clean_prod} luôn cháy hàng mỗi đợt sale chính là đây.",
            f"So với mẫu cũ, {clean_prod} nâng cấp rõ rệt về độ bền lẫn hiệu năng sử dụng.",
            "Từng chi tiết được làm chỉn chu, cầm lên là thấy ngay sự chắc tay và cao cấp.",
            "Tiết kiệm hẳn thời gian và công sức mỗi ngày, ai dùng rồi cũng phải khen.",
            "Hàng chuẩn thương hiệu giúp bạn yên tâm hoàn toàn trong suốt quá trình sử dụng.",
            "Săn ngay ưu đãi hôm nay bằng cách bấm đặt hàng ở giỏ hàng góc trái màn hình nha.",
        ],
        [
            f"Ban đầu mình cũng đắn đo nhưng dùng thử {clean_prod} xong mới thấy quá đáng tiền.",
            f"Điểm bất ngờ nhất là {clean_prod} hoạt động cực êm và giải quyết đúng nhu cầu thực tế.",
            "Gọn gàng, dễ vệ sinh, dùng xong cất đâu cũng đẹp không gian nhà.",
            "Từ ngày sắm em này về sinh hoạt hằng ngày nhẹ nhàng và tiện hơn hẳn.",
            "Mức giá đang rất mềm so với chất lượng mang lại, cực kỳ dễ chốt đơn.",
            "Cả nhà nhấn đặt hàng chính hãng ngay tại giỏ hàng góc trái màn hình liền nhé.",
        ],
    ]
    fb_lines = _ensure_left_cart_cta(_dedup_sub_lines(fb_bank[int(variant_idx) % len(fb_bank)]), clean_slogan)

    fallback = {
        "shopee_title": f"{clean_prod} - {fw_name.split('—')[0].strip()}"[:75],
        "shopee_caption": f"Khám phá điểm nổi bật của {clean_prod} qua trải nghiệm thực tế. Đặt hàng ngay ở giỏ hàng góc trái màn hình để nhận giá ưu đãi!",
        "sub_lines": fb_lines,
        "sub_text": " ".join(fb_lines),
        "used_fallback": True,
        "fallback_reason": "",
    }

    if not api_key:
        fallback["fallback_reason"] = "Thiếu GEMINI_API_KEY"
        return fallback

    avoid_txt = ""
    if avoid_hooks:
        clean_av = [str(x).strip()[:220] for x in avoid_hooks if str(x).strip()][:5]
        if clean_av:
            avoid_txt = (
                "CÁC BIẾN THỂ TRƯỚC ĐÃ VIẾT (BẮT BUỘC VIẾT KHÁC HOÀN TOÀN — CẤM TRÙNG HOOK, CẤM TRÙNG CẤU TRÚC, CẤM TRÙNG Ý):\n"
                + "\n".join(f"  - Biến thể cũ {i+1}: {t}" for i, t in enumerate(clean_av))
                + "\n"
            )

    dossier_txt = ""
    if sales_dossier:
        dossier_txt = f"\n=== DỮ LIỆU THẬT TỪ VIDEO GỐC & NGHIÊN CỨU SẢN PHẨM ===\n{sales_dossier}\n=== HẾT DỮ LIỆU ===\n"
    elif raw_captions:
        dossier_txt = f"\nThông tin tham khảo từ clip gốc: {' | '.join(raw_captions[:5])}\n"

    prompt = (
        f"Bạn là Giám đốc Sáng tạo & Copywriter chuyên viết kịch bản video bán hàng chuyển đổi cực cao trên Shopee Video (Phiên: {seed_tag}-V{int(variant_idx)+1}).\n"
        f"Sản phẩm cần bán: {clean_prod}\n"
        f"Thời lượng video: {target_duration} giây.\n"
        f"KHUNG KỊCH BẢN BẮT BUỘC CHO BIẾN THỂ NÀY: {fw_name}\n"
        f"- Cách triển khai: {fw_struct}\n"
        f"- Giọng điệu thương hiệu: {fw_tone}\n"
        f"{dossier_txt}\n"
        f"{avoid_txt}\n"
        f"QUY TẮC VÀNG ĐỂ NGƯỜI XEM NGHE LÀ MUỐN MUA NGAY:\n"
        f"1. NÊU RÕ CÔNG DỤNG ĐẶC BIỆT & TÍNH NĂNG NỔI TRỘI: Mỗi câu phải mang thông tin giá trị thật (chất liệu, công nghệ, hiệu quả thực tế, trải nghiệm sướng tay/tiện lợi) lấy từ dữ liệu video gốc & hồ sơ sản phẩm trên.\n"
        f"2. CẤM TUYỆT ĐỐI CÂU SÁO RỖNG & LẶP CÂU: Không viết những câu vô thưởng vô phạt kiểu 'đóng gói gọn gàng', 'nhiều người tin dùng', 'xứng đáng đồng tiền', 'mở ra dùng ngay'. TUYỆT ĐỐI KHÔNG lặp lại câu hoặc lặp lại cùng 1 ý để kéo dài thời lượng.\n"
        f"3. VIẾT ĐÚNG {num_lines} CÂU THOẠI TỰ NHIÊN (mảng sub_lines), tổng khoảng {target_words} từ (mỗi câu {max(6, words_per_line-2)} đến {words_per_line+3} từ) để giọng AI đọc trọn vẹn khớp {target_duration} giây.\n"
        f"4. Câu 1 phải là Hook cực cuốn giữ chân người xem trong 3 giây đầu; các câu giữa triển khai mạch lạc từng điểm ăn tiền khiến khách tin vào thương hiệu và muốn mua ngay.\n"
        f"5. CÂU CUỐI CÙNG BẮT BUỘC kêu gọi bấm ĐẶT HÀNG ngay ở GIỎ HÀNG GÓC TRÁI màn hình (phải có rõ cụm 'đặt hàng' và 'góc trái')"
        + (f" (lồng tự nhiên: {clean_slogan})" if clean_slogan else "")
        + ".\n"
        f"6. KHÔNG nhắc tên nền tảng khác (TikTok, Douyin, Facebook, Zalo, Lazada, Tiki), không emoji, không hashtag, không @.\n"
        f"Chỉ trả về DUY NHẤT 1 JSON hợp lệ:\n"
        f'{{"shopee_title": "tiêu đề bán hàng sắc nét dưới 75 ký tự", "shopee_caption": "mô tả ngắn 2 câu nêu USP chính + nhắc đặt hàng ở giỏ hàng góc trái", "sub_lines": ["câu 1", "câu 2", ...]}}'
    )

    prompt = str(prompt) + _rss_build_random_instruction(locals().get("product_name", ""), locals().get("variant_idx", 0))
    raw_txt = _call_gemini_parts([{"text": prompt}], api_key=api_key, timeout=42, temperature=0.95)
    if raw_txt:
        m = re.search(r"\{.*\}", raw_txt, re.S)
        if m:
            try:
                jd = json.loads(m.group(0))
                raw_lines = jd.get("sub_lines") or []
                clean_lines = _dedup_sub_lines([_sanitize_for_shopee(str(ln)) for ln in raw_lines if _sanitize_for_shopee(str(ln))])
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
                        "used_fallback": False,
                        "fallback_reason": "",
                    }
            except Exception as ex_p:
                fallback["fallback_reason"] = f"Parse JSON lỗi: {str(ex_p)[:100]}"
    if not fallback["fallback_reason"]:
        fallback["fallback_reason"] = _LAST_GEMINI_ERR or "Gemini không trả về JSON hợp lệ"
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
            # Tu dong nghe thu bang Google gTTS (nu VN) neu Edge-TTS tam ngat ket noi
            try:
                from gtts import gTTS
                gTTS(text=text, lang="vi", slow=False).save(str(mp3_p))
                if mp3_p.exists() and mp3_p.stat().st_size > 1_000:
                    return mp3_p.read_bytes(), "Google gTTS (Nữ VN — Edge-TTS tạm ngắt)"
            except Exception:
                pass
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
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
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
            af_parts = ["aresample=44100"]
            if engine == "gtts":
                tempo = max(1.22, min(1.45, 1.0 + float(speed_pct) / 100.0))
                af_parts.append(f"atempo={tempo:.2f}")

            p_conv = subprocess.run(
                [
                    ffmpeg, "-y",
                    "-i", str(mp3_p),
                    "-af", ",".join(af_parts),
                    "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2",
                    str(wav_p),
                ],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            if p_conv.returncode != 0 or not wav_p.exists() or wav_p.stat().st_size < 4_000:
                subprocess.run(
                    [ffmpeg, "-y", "-i", str(mp3_p), "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2", str(wav_p)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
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
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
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
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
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


# === FRAME_BANNER_GUARD_START ===
def _is_banner_or_no_product_frame(img_path: Path) -> bool:
    """Tra ve True neu khung hinh la banner chu to / nen tron / thieu chi tiet vat the."""
    try:
        from PIL import Image, ImageFilter
        im = Image.open(img_path).convert("RGB").resize((240, 426))
        gray = im.convert("L")
        px = list(gray.getdata())
        n = max(1, len(px))
        mean_l = sum(px) / n
        if mean_l < 18.0 or mean_l > 244.0:
            return True

        # Ty le pixel gan mau nen sang/dong nhat (banner chu / slide)
        bright_flat = sum(1 for v in px if v > 220) / n
        if bright_flat > 0.72:
            return True

        # Do bien canh (edge density): anh banner chu lon thuong co edge tap trung thap hoac rat de phat hien qua do tuong phan
        edges = gray.filter(ImageFilter.FIND_EDGES)
        epx = list(edges.getdata())
        edge_ratio = sum(1 for e in epx if e > 45) / n
        if edge_ratio < 0.035:
            return True

        # Kiem tra vung mau ruc ro (do/cam/vang) chiem qua lon kieu poster/banner quang cao
        r_ch, g_ch, b_ch = im.split()
        r_px, g_px, b_px = list(r_ch.getdata()), list(g_ch.getdata()), list(b_ch.getdata())
        hot_red = sum(1 for r, g, b in zip(r_px, g_px, b_px) if r > 175 and g < 75 and b < 75) / n
        if hot_red > 0.14 and bright_flat > 0.45:
            return True
        return False
    except Exception:
        return False
# === FRAME_BANNER_GUARD_END ===

# === STRICT_PII_AND_ACTION_DEMO_START ===
# === OFFLINE_BOTTOM_PII_GUARD_START ===
def _has_bottom_phone_or_cta_banner(img_path: Path) -> bool:
    """Phat hien banner chu do/so dien thoai to hoac phu de vang day dac o phan day (72%-100% chieu cao) khong can Gemini."""
    try:
        from PIL import Image
        im = Image.open(img_path).convert("RGB").resize((240, 426))
        w, h = im.size
        # Cat vung day 24% (noi dat SDT do 0899... va logo/CTA)
        bot = im.crop((0, int(h * 0.76), w, h))
        b_px = list(bot.getdata())
        bn = max(1, len(b_px))
        # Pixel do dam (kieu chu SDT 089937220... vien trang)
        red_hot = sum(1 for r, g, b in b_px if r > 145 and g < 60 and b < 60) / bn
        # Pixel vang ruc (phu de vang co dinh kieu 'pan nha rat la ben...')
        sub_box = im.crop((0, int(h * 0.50), w, int(h * 0.78)))
        s_px = list(sub_box.getdata())
        sn = max(1, len(s_px))
        yel_hot = sum(1 for r, g, b in s_px if r > 195 and g > 180 and b < 90) / sn

        if red_hot >= 0.055:
            return True
        if yel_hot >= 0.065 and red_hot >= 0.02:
            return True
        return False
    except Exception:
        return False
# === OFFLINE_BOTTOM_PII_GUARD_END ===

def _t8_filter_and_pick_action_scenes_ai(
    video_paths: list[Path],
    product_name: str,
    target_duration: float,
    api_key: str,
    work_dir: Path,
) -> tuple[list[tuple[Path, float, float, str]], str]:
    """
    Dùng Gemini 2.5 Flash Vision quét khung hình của TẤT CẢ video nguồn:
    - LOẠI CỨNG mọi cảnh có: số điện thoại (09x, 03x, 08x, +84...), Zalo, Hotline, tên shop, địa chỉ, link web, logo to.
    - CHỈ GIỮ & ƯU TIÊN CAO cảnh THỰC HIỆN CÔNG DỤNG THẬT (action demo: đang hút bụi trên sàn/sofa/giường, đang xay/ép, đang test thực tế).
    - Hạ điểm / loại cảnh chỉ cầm sản phẩm trên tay, xoay vỏ hộp, ngồi nói chuyện không test.
    - Ép đan xen đều qua TẤT CẢ video sạch (đủ 4-6 nguồn, không lặp lại 2-3 video).
    """
    import base64, json, re, subprocess, requests
    from PIL import Image, ImageDraw

    n_vid = len(video_paths)
    if n_vid == 0:
        return [], "Không có video nguồn"

    ffmpeg = _get_ffmpeg_exe()
    durations = [max(3.0, float(_get_duration(vp) or 10.0)) for vp in video_paths]
    tgt = max(12.0, float(target_duration or 25.0))
    tmp_dir = (work_dir or video_paths[0].parent) / "_pii_action_v3"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    # Trích 8 khung hình / video (bỏ intro 10% đầu và outro 10% cuối)
    all_sheets = []
    valid_slots = {i: [] for i in range(n_vid)}
    for vi, (vp, dur) in enumerate(zip(video_paths, durations)):
        lo = min(dur * 0.10, 3.0) if dur > 8.0 else 0.4
        hi = max(lo + 1.5, dur * 0.88)
        n_samp = 8 if dur >= 10.0 else 6
        ts_list = [round(lo + (hi - lo) * (k / max(1, n_samp - 1)), 2) for k in range(n_samp)]
        tiles = []
        for k, ts in enumerate(ts_list, 1):
            img_p = tmp_dir / f"v{vi+1}_{k:02d}.jpg"
            try:
                subprocess.run(
                    [ffmpeg, "-y", "-ss", f"{ts:.2f}", "-i", str(vp),
                     "-frames:v", "1", "-vf", "scale=360:-2:flags=lanczos", "-q:v", "4", str(img_p)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
                )
                if img_p.exists() and img_p.stat().st_size > 1800:
                    if ("_has_bottom_phone_or_cta_banner" in globals() and _has_bottom_phone_or_cta_banner(img_p)):
                        rejected_pii_local = locals().get("rejected_pii_local", 0) + 1
                        continue
                    if "_is_banner_or_no_product_frame" in globals() and _is_banner_or_no_product_frame(img_p):
                        continue
                    im = Image.open(img_p).convert("RGB")
                    valid_slots[vi].append(ts)
                    tiles.append((k, ts, im))
            except Exception:
                continue
        if tiles:
            cols = 4
            rows = (len(tiles) + cols - 1) // cols
            tw, th = 260, 260
            grid = Image.new("RGB", (cols * tw, rows * th), (18, 18, 18))
            dr = ImageDraw.Draw(grid)
            meta_k = []
            for idx_t, (k_num, ts_val, im_t) in enumerate(tiles):
                r_i, c_i = divmod(idx_t, cols)
                im_fit = im_t.copy()
                im_fit.thumbnail((tw, th))
                ox = c_i * tw + (tw - im_fit.width) // 2
                oy = r_i * th + (th - im_fit.height) // 2
                grid.paste(im_fit, (ox, oy))
                dr.rectangle([c_i * tw, r_i * th, c_i * tw + 148, r_i * th + 24], fill=(0, 0, 0))
                dr.text((c_i * tw + 5, r_i * th + 5), f"V{vi+1}-{k_num} ({ts_val:.1f}s)", fill=(255, 240, 100))
                meta_k.append((k_num, ts_val))
            sp = tmp_dir / f"sheet_v{vi+1}.jpg"
            grid.save(sp, "JPEG", quality=84)
            all_sheets.append((vi, base64.b64encode(sp.read_bytes()).decode("ascii"), meta_k))

    per_vid_good = {i: [] for i in range(n_vid)}
    rejected_pii = 0
    ai_note = ""

    if api_key and all_sheets:
        # Gửi từng video (hoặc theo nhóm 2 video) để Gemini đọc RÕ số điện thoại / chữ nhỏ
        for vi, b64_img, meta_k in all_sheets:
            _vid_pii_hits = 0
            ts_str = ", ".join(f"V{vi+1}-{k}={ts:.1f}s" for k, ts in meta_k)
            prompt = (
                f"Bạn là chuyên gia kiểm duyệt video Shopee Affiliate cho sản phẩm: '{product_name}'.\n"
                f"Ảnh gửi lên là bảng các khung hình của Video {vi+1} ({ts_str}).\n\n"
                "ĐÁNH GIÁ TỪNG KHUNG HÌNH VÀ TRẢ VỀ JSON ARRAY DUY NHẤT:\n"
                "1. has_pii (true/false): Đánh true NGAY LẬP TỨC nếu thấy BẤT KỲ thông tin cá nhân/quảng cáo nào: "
                "số điện thoại (09, 08, 03, 07, 05, +84...), Zalo, hotline, tên shop, địa chỉ, website/link (.vn/.com), logo cửa hàng to.\n"
                "2. is_action_demo (true/false): Đánh true CHỈ KHI sản phẩm ĐANG HOẠT ĐỘNG / ĐƯỢC TEST THỰC TẾ "
                "(ví dụ: máy hút bụi đang hút bụi/tóc trên sàn/ghế/giường/khe hở, máy xay đang xay thật, đang sử dụng rõ công dụng). "
                "Đánh false nếu CHỈ cầm trên tay, chỉ để trên bàn, chỉ quay vỏ hộp, hoặc chỉ có người đứng nói.\n"
                "3. score (1-10): Điểm thu hút người mua (cảnh test thực tế rõ nét = 8-10; cầm trên tay = 3-5; vỏ hộp/banner = 1-2).\n"
                'Format JSON duy nhất: [{"slot": "V1-1", "start": 3.5, "has_pii": false, "is_action_demo": true, "score": 9, "reason": "Đang test hút bụi trên sofa"}]'
            )
            payload = {
                "contents": [{"parts": [{"text": prompt}, {"inlineData": {"mimeType": "image/jpeg", "data": b64_img}}]}],
                "generationConfig": {"temperature": 0.1, "maxOutputTokens": 1200},
            }
            try:
                r = None
                for _mdl in ("gemini-2.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-lite-latest", "gemini-2.5-flash", "gemini-3-flash-preview"):
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{_mdl}:generateContent?key={api_key}"
                    _rt = requests.post(url, json=payload, timeout=18)
                    r = _rt
                    if _rt.status_code == 200:
                        ai_note = f"OK:{_mdl}"
                        break
                    if _rt.status_code in (429, 503):
                        ai_note = f"{_mdl} HTTP {_rt.status_code}"
                        import time as _t; _t.sleep(1.5)
                    elif _rt.status_code != 404:
                        ai_note = f"{_mdl} HTTP {_rt.status_code}"
                if r.status_code == 200:
                    cands = (r.json() or {}).get("candidates") or []
                    if cands:
                        raw_txt = "".join(str(x.get("text") or "") for x in ((cands[0].get("content") or {}).get("parts") or []))
                        m_arr = re.search(r"\[.*\]", raw_txt, re.S)
                        if m_arr:
                            arr = json.loads(m_arr.group(0))
                            for it in (arr if isinstance(arr, list) else []):
                                if not isinstance(it, dict):
                                    continue
                                if bool(it.get("has_pii", False)):
                                    rejected_pii += 1
                                    _vid_pii_hits += 1
                                    continue
                                sc = int(it.get("score", 0) or 0)
                                is_act = bool(it.get("is_action_demo", False))
                                # Ưu tiên tuyệt đối cảnh test thực tế; loại bỏ cảnh điểm thấp
                                if sc < 6 and not is_act:
                                    continue
                                dv = durations[vi]
                                st = max(0.3, min(float(it.get("start", 1.0) or 1.0), max(0.3, dv - 2.2)))
                                ln = 2.8 if is_act else 2.2
                                if st + ln > dv - 0.15:
                                    st = max(0.2, dv - ln - 0.15)
                                rsn = str(it.get("reason") or ("Test công dụng thực tế" if is_act else "Cảnh sản phẩm sạch")).strip()[:60]
                                if all(abs(st - prev[0]) >= 1.8 for prev in per_vid_good[vi]):
                                    # Cộng điểm ưu tiên cho cảnh hành động thực tế
                                    rank_sc = sc + (10 if is_act else 0)
                                    per_vid_good[vi].append((st, ln, rank_sc, rsn))
                else:
                    ai_note = f"Gemini HTTP {r.status_code}"
            except Exception as ex:
                ai_note = str(ex)[:60]

    # Loai bo han video nguon co >= 2 khung dinh SDT/ten shop/logo
    # (chi giu neu co it nhat 1 video sach khac)
    usable_vids = []
    for vi in range(n_vid):
        if per_vid_good[vi]:
            per_vid_good[vi].sort(key=lambda x: x[2], reverse=True)
            usable_vids.append(vi)

    # Nếu không có cảnh nào pass AI (ví dụ mất mạng/API key), mới fallback an toàn từ valid_slots
    if not usable_vids:
        _clean_vids = [vi for vi in range(n_vid) if len(valid_slots.get(vi, [])) >= 3]
        _fb_pool = _clean_vids if _clean_vids else list(range(n_vid))
        for vi in _fb_pool:
            for ts_fb in valid_slots.get(vi, [])[:4]:
                ln_fb = min(2.6, max(1.8, durations[vi] - ts_fb - 0.2))
                per_vid_good[vi].append((ts_fb, ln_fb, 5, f"Cảnh sạch V{vi+1}"))
            if per_vid_good[vi]:
                usable_vids.append(vi)

    # Ép đan xen ROUND-ROBIN qua TẤT CẢ các video sạch (không dồn về 2-3 video)
    final_cuts = []
    acc = 0.0
    r_idx = 0
    while acc < tgt and len(final_cuts) < 16 and r_idx < 6:
        added = False
        for vi in usable_vids:
            slots_v = per_vid_good[vi]
            if not slots_v:
                continue
            st, ln, rsc, rsn = slots_v[r_idx % len(slots_v)]
            if r_idx >= len(slots_v):
                st = min(max(0.3, st + 1.2), max(0.3, durations[vi] - ln - 0.2))
            if acc + ln > tgt + 1.2 and acc >= tgt * 0.85:
                ln = max(1.6, tgt - acc)
            final_cuts.append((video_paths[vi], round(st, 2), round(ln, 2), rsn))
            acc += ln
            added = True
            if acc >= tgt:
                break
        if not added:
            break
        r_idx += 1

    used_count = len({c[0] for c in final_cuts})
    note = f"AI Vision V3: chọn {len(final_cuts)} cảnh test thực tế sạch từ {used_count}/{n_vid} video (đã loại {rejected_pii} cảnh dính SĐT/tên shop/logo){(' | ' + ai_note) if ai_note else ''}"
    return final_cuts, note
# === STRICT_PII_AND_ACTION_DEMO_END ===

def _plan_ai_highlight_cuts(
    video_paths: list[Path],
    product_name: str,
    target_duration: float,
    api_key: str,
    work_dir: Path,
    use_ai_vision: bool = True,
) -> tuple[list[tuple[Path, float, float, str]], str]:
    """Dùng Gemini Vision bắt cảnh giới thiệu sản phẩm/cận cảnh hay nhất và cắt nhanh đan xen qua tất cả video."""
    if use_ai_vision and api_key and video_paths:
        return _t8_filter_and_pick_action_scenes_ai(video_paths, product_name, float(target_duration), api_key, work_dir or video_paths[0].parent)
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
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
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
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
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
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25,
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


# === TAB8_PRO_EDITOR_10PLUS_SCENES_START ===
_t8_orig_plan_ai_highlight_cuts = _plan_ai_highlight_cuts
_t8_orig_build_variant_cut_plan = _t8_build_variant_cut_plan


def _t8_is_user_unbox_video(vp: Path) -> bool:
    name = str(Path(vp).name or "").lower()
    return name.startswith("user_unbox_") or name.startswith("unbox_user_")


def _t8_score_frame_pil(img_path: Path) -> float:
    from PIL import Image, ImageFilter, ImageStat
    try:
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            gray = rgb.convert("L")
            mean_l = float(ImageStat.Stat(gray).mean[0])
            std_l = float(ImageStat.Stat(gray).stddev[0])
            if mean_l < 22.0 or mean_l > 242.0 or std_l < 14.0:
                return 0.05
            edges = gray.filter(ImageFilter.FIND_EDGES)
            sharp = float(ImageStat.Stat(edges).mean[0])
            hsv = rgb.convert("HSV")
            sat = float(ImageStat.Stat(hsv.split()[1]).mean[0])
            luma_bonus = 1.0 - min(1.0, abs(mean_l - 128.0) / 128.0)
            return round(sharp * 1.45 + sat * 0.42 + std_l * 0.35 + luma_bonus * 18.0, 2)
    except Exception:
        return 0.5


def _t8_interleave_no_adjacent_same_video(cuts: list[dict]) -> list[dict]:
    if len(cuts) <= 2:
        return cuts
    act_order = {"hook": 0, "detail": 1, "demo": 2, "result": 3}
    pool = sorted(
        list(cuts),
        key=lambda c: (act_order.get(str(c.get("act", "demo")), 2), -float(c.get("score", 0.0))),
    )
    ordered: list[dict] = []
    last_vid = None
    while pool:
        pick_idx = -1
        for i, cand in enumerate(pool):
            if cand["vid_idx"] != last_vid:
                pick_idx = i
                break
        if pick_idx < 0:
            pick_idx = 0
        chosen = pool.pop(pick_idx)
        ordered.append(chosen)
        last_vid = chosen["vid_idx"]
    return ordered


def _t8_fit_cut_durations(
    cuts: list[dict],
    dur_map: dict[int, float],
    target_duration: float,
) -> list[tuple[Path, float, float, str]]:
    if not cuts:
        return []
    n = len(cuts)
    desired_total = max(float(target_duration or 25.0) + 0.5, n * 1.35)
    weights = []
    for idx, c in enumerate(cuts):
        act = str(c.get("act") or "demo")
        if idx == 0 or act == "hook":
            weights.append(0.86)
        elif idx == n - 1 or act == "result":
            weights.append(1.12)
        elif act == "detail":
            weights.append(0.96)
        else:
            weights.append(1.04)
    w_sum = sum(weights) or 1.0

    out: list[tuple[Path, float, float, str]] = []
    for c, w in zip(cuts, weights):
        vp: Path = c["vp"]
        v_dur = max(2.0, float(dur_map.get(c["vid_idx"], 10.0)))
        seg_len = max(1.35, min(3.2, desired_total * (w / w_sum)))
        max_avail = max(1.1, v_dur - 0.35)
        seg_len = min(seg_len, max_avail)
        center_t = float(c.get("ts", v_dur * 0.35))
        st_t = center_t - seg_len * 0.35
        st_t = max(0.20, min(max(0.20, v_dur - seg_len - 0.18), st_t))
        rsn = str(c.get("reason") or f"{c.get('act', 'demo')} (V{c['vid_idx'] + 1})")
        out.append((vp, round(st_t, 2), round(seg_len, 2), rsn))
    return out


def _t8_pro_editor_plan_scenes(
    video_paths: list[Path],
    product_name: str = "",
    target_duration: float = 28.0,
    api_key: str = "",
) -> tuple[list[tuple[Path, float, float, str]], str]:
    """
    AI Editor chuyen nghiep 9:16:
    - Cam TUYET DOI (dirty_videos): SDT (09xx/08xx/03xx...), Zalo, Hotline, QR, split-screen, sai san pham.
    - KHONG loai nham clip TikTok binh thuong chi co dong chu caption nho.
    - Neu co video Unbox tu quay: CHI cat 2..4 canh tu Unbox, BAT BUOC >= 70% (8..10+ canh) tu cac video ngoai!
    - Luon giu du it nhat 3..5 video ngoai tham gia (tru khi 100% bi dinh SDT that su).
    """
    import base64 as _b64_ed
    from PIL import Image, ImageDraw

    valid_vps = [Path(vp) for vp in (video_paths or []) if Path(vp).exists()]
    if not valid_vps:
        return [], "Không có video nguồn hợp lệ."

    dur_map: dict[int, float] = {}
    usable_videos: list[tuple[int, Path, float]] = []
    unbox_v_indices: set[int] = set()
    ext_v_indices: set[int] = set()
    for idx, vp in enumerate(valid_vps):
        d = float(_get_duration(vp) or 0.0)
        is_u = _t8_is_user_unbox_video(vp)
        if is_u:
            unbox_v_indices.add(idx)
        else:
            ext_v_indices.add(idx)
        if d >= 1.6:
            dur_map[idx] = d
            usable_videos.append((idx, vp, d))
    if not usable_videos:
        for idx, vp in enumerate(valid_vps):
            dur_map[idx] = 8.0
            usable_videos.append((idx, vp, 8.0))

    n_vids = len(usable_videos)
    eff_target_dur = max(18.0, float(target_duration or 26.0))
    target_scenes = max(12, min(15, max(n_vids * 2, int(round(eff_target_dur / 2.2)))))
    slots_per_vid = max(4, min(6, int(round(max(16, target_scenes + 6) / max(1, n_vids))) + 2))

    ffmpeg_exe = _get_ffmpeg_exe()
    tmp_dir = Path(tempfile.mkdtemp(prefix="t8_proed_"))
    candidates_by_id: dict[str, dict] = {}
    candidates_by_vid: dict[int, list[dict]] = {idx: [] for (idx, _, _) in usable_videos}

    try:
        for v_idx, vp, v_dur in usable_videos:
            t_min = min(0.45, v_dur * 0.08)
            t_max = max(t_min + 0.5, v_dur - max(0.85, v_dur * 0.08))
            n_slots = slots_per_vid if v_dur >= 7.0 else max(3, min(slots_per_vid, int(v_dur // 1.4)))
            for s_i in range(n_slots):
                frac = 0.5 if n_slots == 1 else (s_i / float(n_slots - 1))
                ts = round(t_min + (t_max - t_min) * frac, 2)
                cid = f"V{v_idx + 1}_{s_i + 1}"
                jpg_p = tmp_dir / f"{cid}.jpg"
                subprocess.run(
                    [
                        ffmpeg_exe, "-y",
                        "-ss", f"{ts:.2f}",
                        "-i", str(vp),
                        "-frames:v", "1",
                        "-vf", "scale=270:480:force_original_aspect_ratio=increase,crop=270:480",
                        "-q:v", "4",
                        str(jpg_p),
                    ],
                    capture_output=True,
                    timeout=18,
                )
                v_score = _t8_score_frame_pil(jpg_p) if (jpg_p.exists() and jpg_p.stat().st_size > 1200) else 0.35
                def_act = "hook" if frac < 0.22 else ("detail" if frac < 0.45 else ("demo" if frac < 0.78 else "result"))
                is_ubx = (v_idx in unbox_v_indices)
                cand = {
                    "id": cid,
                    "vid_idx": v_idx,
                    "vp": vp,
                    "ts": ts,
                    "img": jpg_p if jpg_p.exists() else None,
                    "score": v_score,
                    "act": "detail" if (is_ubx and def_act == "demo") else def_act,
                    "is_unbox": is_ubx,
                    "reason": f"{'Unbox thật' if is_ubx else 'Cảnh'} #{s_i + 1} (V{v_idx + 1} @{ts:.1f}s)",
                }
                candidates_by_id[cid] = cand
                candidates_by_vid[v_idx].append(cand)

        ai_selected: list[dict] = []
        hard_dirty_v_indices: set[int] = set()
        banned_ids: set[str] = set()
        valid_imgs = [c for c in candidates_by_id.values() if c.get("img") is not None]

        if api_key and valid_imgs:
            try:
                tile_w, tile_h = 240, 426
                cols = min(6, max(4, n_vids))
                sheet_cands = []
                max_per_v_sheet = max(3, min(4, 24 // max(1, n_vids)))
                for v_idx, _, _ in usable_videos:
                    vc = sorted(candidates_by_vid[v_idx], key=lambda x: -x["score"])[:max_per_v_sheet]
                    vc.sort(key=lambda x: x["ts"])
                    sheet_cands.extend(vc)
                sheet_cands = sheet_cands[:24]

                rows_n = (len(sheet_cands) + cols - 1) // cols
                sheet = Image.new("RGB", (cols * tile_w, rows_n * tile_h), (18, 18, 18))
                draw = ImageDraw.Draw(sheet)
                for idx_s, c in enumerate(sheet_cands):
                    r_i, c_i = divmod(idx_s, cols)
                    x0, y0 = c_i * tile_w, r_i * tile_h
                    try:
                        with Image.open(c["img"]) as tim:
                            sheet.paste(tim.resize((tile_w, tile_h), Image.Resampling.LANCZOS), (x0, y0))
                    except Exception:
                        pass
                    tag_txt = f"{c['id']}{'*' if c.get('is_unbox') else ''}"
                    draw.rectangle([x0 + 4, y0 + 4, x0 + 96, y0 + 32], fill=(0, 0, 0))
                    draw.text((x0 + 10, y0 + 10), tag_txt, fill=(120, 255, 160) if c.get("is_unbox") else (255, 245, 110))

                sheet_path = tmp_dir / "contact_sheet.jpg"
                sheet.save(sheet_path, "JPEG", quality=88)
                sheet_b64 = _b64_ed.b64encode(sheet_path.read_bytes()).decode("ascii")

                all_v_labels = ", ".join(f"V{idx + 1}" for (idx, _, _) in usable_videos)
                ext_lbls = ", ".join(f"V{idx + 1}" for (idx, _, _) in usable_videos if idx not in unbox_v_indices)
                unbox_note = ""
                if unbox_v_indices:
                    ubx_lbls = ", ".join(f"V{i + 1}" for i in sorted(unbox_v_indices))
                    unbox_note = (
                        f"USER UNBOXING VIDEO(S): {ubx_lbls} (marked with *). "
                        f"Pick ONLY 2 to 4 best scenes from {ubx_lbls} — the REMAINING {target_scenes - 3}+ scenes MUST come from external videos ({ext_lbls})!\n"
                    )

                ed_prompt = (
                    f"You are a senior Shopee Video & TikTok 9:16 commercial editor creating a multi-angle mashup for: '{product_name}'.\n"
                    f"Storyboard tiles from {n_vids} videos ({all_v_labels}).\n"
                    f"{unbox_note}"
                    f"TASK 1 — STRICT PHONE/CONTACT & SPLIT-SCREEN AUDIT (DO NOT OVER-REJECT NORMAL TIKTOK VIDEOS):\n"
                    f"- Put in 'phone_or_split_videos' (e.g. ['V3']) ONLY external videos that clearly display:\n"
                    f"  * A VISIBLE PHONE NUMBER / HOTLINE (8-11 digits like 0983.840.956, 09xx, 08xx, 03xx), Zalo contact, QR code, or website URL.\n"
                    f"  * Split-screen / dual-frame collage layout.\n"
                    f"  * WRONG product, wrong brand, wrong model, or wrong form-factor compared to '{product_name}' "
                    f"(e.g. a bulky mechanical keyboard with tall keycaps/knob/LED screen when searching for a slim tablet/Surface Pro keyboard). Put that entire video ID in 'phone_or_split_videos'!\n"
                    f"- IMPORTANT: Normal TikTok videos with small creator text/subtitles or normal product labels are ACCEPTABLE — do NOT put them in 'phone_or_split_videos'! Just prefer cleaner tiles.\n"
                    f"- Put in 'rejected_ids' specific individual tiles that have a phone number, giant white text box blocking >35% of screen, split-screen, or dark/blurry frame.\n"
                    f"TASK 2 — SELECT EXACTLY {target_scenes} BEST SCENES:\n"
                    f"1) NEVER pick from 'phone_or_split_videos' or 'rejected_ids'.\n"
                    f"2) MUST mix scenes from ALL clean external videos ({ext_lbls}) so the mashup has rich angles.\n"
                    f"3) NEVER put two consecutive cuts from the same video prefix (alternate V1, V2, V3...).\n"
                    f"4) Follow 4-act commercial flow: 'hook' (2 cuts) -> 'detail' (3 cuts) -> 'demo' (5+ cuts) -> 'result' (2 cuts).\n"
                    f"Return ONLY valid JSON: "
                    f"{{\"phone_or_split_videos\": [], \"rejected_ids\": [], "
                    f"\"cuts\": [{{\"id\": \"V2_1\", \"act\": \"hook\", \"reason\": \"short Vietnamese reason\"}}, ...]}}"
                )
                raw = _call_gemini_parts(
                    _t8_apply_product_first_parts([
                        {"text": ed_prompt},
                        {"inlineData": {"mimeType": "image/jpeg", "data": sheet_b64}},
                    ]),
                    api_key=api_key,
                    timeout=48,
                )
                if raw:
                    m_js = re.search(r"\{.*\}", raw, re.S)
                    if m_js:
                        jd = json.loads(m_js.group(0))
                        for dv in (jd.get("phone_or_split_videos") or jd.get("dirty_videos") or []):
                            m_dv = re.search(r"V(\d+)", str(dv).upper())
                            if m_dv:
                                dv_idx = int(m_dv.group(1)) - 1
                                if dv_idx not in unbox_v_indices:
                                    hard_dirty_v_indices.add(dv_idx)
                        for rid in (jd.get("rejected_ids") or []):
                            rid_u = str(rid).strip().upper().rstrip("*")
                            if rid_u in candidates_by_id:
                                c_rej = candidates_by_id[rid_u]
                                if not c_rej.get("is_unbox"):
                                    banned_ids.add(rid_u)

                        # Chi loai ca video neu >= 75% so khung bi reject (tranh loai nham clip chi dinh 1-2 khung)
                        for v_idx, _, _ in usable_videos:
                            if v_idx in unbox_v_indices or v_idx in hard_dirty_v_indices:
                                continue
                            v_sheet_ids = [c["id"] for c in sheet_cands if c["vid_idx"] == v_idx]
                            if len(v_sheet_ids) >= 3:
                                rej_cnt = sum(1 for cid in v_sheet_ids if cid in banned_ids)
                                if rej_cnt / float(len(v_sheet_ids)) >= 0.75:
                                    hard_dirty_v_indices.add(v_idx)

                        used_ids = set()
                        for row in (jd.get("cuts") or []):
                            cid = str(row.get("id") or "").strip().upper().rstrip("*")
                            if cid in candidates_by_id and cid not in used_ids and cid not in banned_ids:
                                base_c = dict(candidates_by_id[cid])
                                if base_c["vid_idx"] in hard_dirty_v_indices:
                                    continue
                                act_v = str(row.get("act") or base_c["act"]).strip().lower()
                                if act_v not in ("hook", "detail", "demo", "result"):
                                    act_v = base_c["act"]
                                base_c["act"] = act_v
                                rsn_v = str(row.get("reason") or "").strip()
                                if rsn_v:
                                    base_c["reason"] = f"[{act_v.upper()}] {rsn_v[:60]}"
                                ai_selected.append(base_c)
                                used_ids.add(cid)
            except Exception:
                ai_selected = []

        # 3) BAO DAM LUON CO VIDEO NGOAI THAM GIA (KHONG BAO GIO CHI LAY MOI VIDEO UNBOX!)
        ext_usable = [row for row in usable_videos if row[0] not in unbox_v_indices]
        clean_ext = [row for row in ext_usable if row[0] not in hard_dirty_v_indices]
        if ext_usable and not clean_ext:
            # Neu AI Vision loai sach 100% video ngoai -> giu lai toi da 3 video ngoai it o bi reject nhat de van mashup
            def _rej_ratio(row_v):
                v_i = row_v[0]
                cs = candidates_by_vid.get(v_i, [])
                if not cs:
                    return 1.0
                return sum(1 for c in cs if c["id"] in banned_ids) / float(len(cs))
            rescued = sorted(ext_usable, key=_rej_ratio)[:min(3, len(ext_usable))]
            for r_row in rescued:
                hard_dirty_v_indices.discard(r_row[0])
            clean_ext = rescued

        unbox_usable = [row for row in usable_videos if row[0] in unbox_v_indices]
        clean_usable_videos = list(clean_ext) + list(unbox_usable)
        if not clean_usable_videos:
            clean_usable_videos = list(usable_videos)

        # Gioi han cung so canh Unbox: toi da 3-4 canh khi co video ngoai, con lai >= 70% tu video ngoai!
        max_unbox_total = 3 if clean_ext else target_scenes

        chosen: list[dict] = []
        unbox_kept = 0
        for c in ai_selected:
            if c["vid_idx"] in hard_dirty_v_indices or c["id"] in banned_ids:
                continue
            if c["vid_idx"] in unbox_v_indices:
                if unbox_kept >= max_unbox_total:
                    continue
                unbox_kept += 1
            chosen.append(c)

        used_ids = {c["id"] for c in chosen}
        used_ts_by_vid: dict[int, list[float]] = {idx: [] for (idx, _, _) in clean_usable_videos}
        for c in chosen:
            if c["vid_idx"] in used_ts_by_vid:
                used_ts_by_vid[c["vid_idx"]].append(c["ts"])

        banned_ts_by_vid: dict[int, list[float]] = {idx: [] for (idx, _, _) in usable_videos}
        for _bid in banned_ids:
            _bc_obj = candidates_by_id.get(_bid)
            if _bc_obj is not None:
                banned_ts_by_vid.setdefault(_bc_obj["vid_idx"], []).append(float(_bc_obj["ts"]))

        def _pick_best_unused(v_idx: int, min_gap: float = 1.6, allow_soft_banned: bool = False) -> dict | None:
            pool_v = sorted(candidates_by_vid.get(v_idx, []), key=lambda x: -x["score"])
            for cand in pool_v:
                if cand["id"] in used_ids:
                    continue
                if not allow_soft_banned:
                    if cand["id"] in banned_ids:
                        continue
                    if any(abs(cand["ts"] - bt) < 2.2 for bt in banned_ts_by_vid.get(v_idx, [])):
                        continue
                if all(abs(cand["ts"] - ut) >= min_gap for ut in used_ts_by_vid.get(v_idx, [])):
                    return cand
            return None

        # 3a) Lay 2..3 canh tu video Unbox (neu co)
        if unbox_usable:
            u_target = min(max_unbox_total, 3)
            u_cur = sum(1 for c in chosen if c["vid_idx"] in unbox_v_indices)
            u_rr = 0
            while u_cur < u_target and u_rr < 20:
                u_idx = unbox_usable[u_rr % len(unbox_usable)][0]
                u_rr += 1
                bc = _pick_best_unused(u_idx, min_gap=1.6) or _pick_best_unused(u_idx, min_gap=0.8)
                if bc is None:
                    break
                chosen.append(dict(bc))
                used_ids.add(bc["id"])
                used_ts_by_vid[u_idx].append(bc["ts"])
                u_cur += 1

        # 3b) Bat buoc moi video NGOAI sach deu gop it nhat 2 canh
        if clean_ext:
            ext_need_each = max(2, (target_scenes - min(max_unbox_total, len(unbox_usable) * 3)) // max(1, len(clean_ext)))
            for _round in range(ext_need_each):
                for v_idx, _, _ in clean_ext:
                    cnt_v = sum(1 for c in chosen if c["vid_idx"] == v_idx)
                    if cnt_v < ext_need_each:
                        best_c = (
                            _pick_best_unused(v_idx, min_gap=1.6, allow_soft_banned=False)
                            or _pick_best_unused(v_idx, min_gap=0.9, allow_soft_banned=False)
                            or _pick_best_unused(v_idx, min_gap=1.2, allow_soft_banned=True)
                        )
                        if best_c is not None:
                            chosen.append(dict(best_c))
                            used_ids.add(best_c["id"])
                            used_ts_by_vid[v_idx].append(best_c["ts"])

        # 3c) Bu them tu cac video NGOAI sach cho du target_scenes (>= 12 canh)
        fill_pool = clean_ext if clean_ext else clean_usable_videos
        rr_i = 0
        guard = 0
        while len(chosen) < target_scenes and guard < 60:
            guard += 1
            v_idx, vp, v_dur = fill_pool[rr_i % len(fill_pool)]
            rr_i += 1
            best_c = (
                _pick_best_unused(v_idx, min_gap=1.5, allow_soft_banned=False)
                or _pick_best_unused(v_idx, min_gap=0.8, allow_soft_banned=False)
                or _pick_best_unused(v_idx, min_gap=1.0, allow_soft_banned=True)
            )
            if best_c is not None:
                chosen.append(dict(best_c))
                used_ids.add(best_c["id"])
                used_ts_by_vid[v_idx].append(best_c["ts"])
            else:
                step_ts = round(max(0.3, min(v_dur - 1.2, 0.35 + ((len(used_ts_by_vid[v_idx]) * 1.9) % max(1.0, v_dur - 1.5)))), 2)
                act_fb = "demo" if len(chosen) < target_scenes - 2 else "result"
                syn_c = {
                    "id": f"V{v_idx + 1}_S{guard}",
                    "vid_idx": v_idx,
                    "vp": vp,
                    "ts": step_ts,
                    "score": 1.0,
                    "act": act_fb,
                    "reason": f"[{act_fb.upper()}] Góc máy V{v_idx + 1} (@{step_ts:.1f}s)",
                }
                chosen.append(syn_c)
                used_ts_by_vid[v_idx].append(step_ts)

        if len(chosen) > target_scenes:
            kept: list[dict] = []
            # Giu truoc 1 canh cho moi video (uu tien du tat ca video ngoai + unbox)
            for v_idx, _, _ in clean_usable_videos:
                for c in chosen:
                    if c["vid_idx"] == v_idx and c not in kept:
                        kept.append(c)
                        break
            for c in chosen:
                if len(kept) >= target_scenes:
                    break
                if c["vid_idx"] in unbox_v_indices and sum(1 for x in kept if x["vid_idx"] in unbox_v_indices) >= max_unbox_total:
                    continue
                if c not in kept:
                    kept.append(c)
            chosen = kept

        ordered = _t8_interleave_no_adjacent_same_video(chosen)
        final_plan = _t8_fit_cut_durations(ordered, dur_map, eff_target_dur)
        used_ext_cnt = len({c["vid_idx"] for c in ordered if c["vid_idx"] not in unbox_v_indices})
        ubx_cut_cnt = sum(1 for c in ordered if c["vid_idx"] in unbox_v_indices)
        ext_cut_cnt = len(ordered) - ubx_cut_cnt
        mode_lbl = "AI Vision Editor" if ai_selected else "Auto Smart Editor"
        dirty_msg = f" | 🚫 Loại {len(hard_dirty_v_indices)} clip SĐT/split" if hard_dirty_v_indices else ""
        ubx_msg = f" | 📦 Unbox: {ubx_cut_cnt} cảnh + Nguồn ngoài: {ext_cut_cnt} cảnh ({used_ext_cnt}/{len(clean_ext)} video)" if unbox_v_indices else f" | {used_ext_cnt}/{len(clean_ext)} video nguồn"
        note = f"🎬 {mode_lbl}: dựng {len(final_plan)} cảnh đan xen{ubx_msg}{dirty_msg}"
        return final_plan, note
    finally:
        try:
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)
        except Exception:
            pass


def _plan_ai_highlight_cuts(*args, **kwargs):
    import inspect
    try:
        bound = inspect.signature(_t8_orig_plan_ai_highlight_cuts).bind_partial(*args, **kwargs)
        ba = bound.arguments
    except Exception:
        ba = dict(kwargs)
    v_paths = ba.get("video_paths") or (args[0] if len(args) > 0 else [])
    prod = str(ba.get("product_name") or (args[1] if len(args) > 1 else ""))
    t_dur = float(ba.get("target_duration") or ba.get("duration") or (args[2] if len(args) > 2 and isinstance(args[2], (int, float)) else 28.0))
    api_k = str(ba.get("api_key") or ba.get("gemini_api_key") or "").strip()
    if not api_k and "_get_gemini_key" in globals():
        try:
            api_k = str(_get_gemini_key("") or "").strip()
        except Exception:
            pass
    try:
        plan, note = _t8_pro_editor_plan_scenes(
            video_paths=list(v_paths or []),
            product_name=prod,
            target_duration=t_dur,
            api_key=api_k,
        )
        if plan and len(plan) >= 10:
            return plan, note
    except Exception:
        pass
    return _t8_orig_plan_ai_highlight_cuts(*args, **kwargs)


def _t8_build_variant_cut_plan(video_paths: list[Path], base_plan: list, target_duration: float, variant_idx: int) -> list:
    valid_vps = [Path(vp) for vp in (video_paths or []) if Path(vp).exists()]
    if not valid_vps:
        return list(base_plan or [])
    dur_map = {i: max(2.0, float(_get_duration(vp) or 10.0)) for i, vp in enumerate(valid_vps)}
    vp_to_idx = {str(vp.resolve()): i for i, vp in enumerate(valid_vps)}

    plan_in = list(base_plan or [])
    if len(plan_in) < 10:
        plan_in, _ = _t8_pro_editor_plan_scenes(valid_vps, "", target_duration=target_duration, api_key="")

    cuts_dicts: list[dict] = []
    n_p = len(plan_in)
    for idx_c, item in enumerate(plan_in):
        vp_c = Path(item[0])
        st_c = float(item[1])
        ln_c = float(item[2])
        rsn_c = str(item[3]) if len(item) > 3 else ""
        v_i = vp_to_idx.get(str(vp_c.resolve()), idx_c % len(valid_vps))
        act_c = "hook" if idx_c < 2 else ("result" if idx_c >= n_p - 2 else ("detail" if idx_c < 5 else "demo"))
        cuts_dicts.append({
            "vid_idx": v_i,
            "vp": valid_vps[v_i],
            "ts": st_c + ln_c * 0.35,
            "score": 10.0 - idx_c * 0.1,
            "act": act_c,
            "reason": rsn_c,
        })

    if variant_idx > 0 and len(cuts_dicts) >= 6:
        shift = 0.45 if (variant_idx % 2 == 1) else -0.35
        for c in cuts_dicts:
            v_d = dur_map.get(c["vid_idx"], 10.0)
            c["ts"] = max(0.35, min(v_d - 1.2, c["ts"] + shift))
        rot = (variant_idx * 2) % max(1, len(cuts_dicts) - 2)
        head_mid = cuts_dicts[:-2]
        tail_res = cuts_dicts[-2:]
        head_mid = head_mid[rot:] + head_mid[:rot]
        cuts_dicts = _t8_interleave_no_adjacent_same_video(head_mid + tail_res)

    return _t8_fit_cut_durations(cuts_dicts, dur_map, float(target_duration or 26.0))
# === TAB8_PRO_EDITOR_10PLUS_SCENES_END ===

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
    try:
        _m_dir = Path(__file__).resolve().parent.parent / 'outputs' / 'product_mashup'
        _m_dir.mkdir(parents=True, exist_ok=True)
        (_m_dir / '_last_tab7_meta.json').write_text(
            json.dumps({'product_name': str(prod or product_name), 'shopee_title': sd.get('shopee_title', ''), 'shopee_caption': sd.get('shopee_caption', ''), 'sub_lines': sd.get('sub_lines', []), 'sub_text': sd.get('sub_text', '')}, ensure_ascii=False, indent=2),
            encoding='utf-8',
        )
    except Exception:
        pass
    return sd
# === TAB8_PRO_3VARIANTS_ENGINE_END ===

# === TAB8_AI_VISION_WM_CLEANER_START ===
import base64 as _b64_wm


# === T7_SHOPEE_CLEAN_CLIP_GATE_START ===
_T8_PRODUCT_FIRST_VISION_DIRECTIVE = (
    "\n\n[QUY TẮC BẮT BUỘC — ƯU TIÊN SẢN PHẨM, TRÁNH MẶT NGƯỜI & TRÁNH BẢN QUYỀN]:\n"
    "1. ƯU TIÊN SỐ 1: Chọn các giây quay CẬN CẢNH SẢN PHẨM và KHOẢNH KHẮC SỬ DỤNG / TEST CÔNG DỤNG THỰC TẾ "
    "(chỉ thấy bàn tay cầm, mở hộp, bấm nút, đổ, xay, gõ, bóc, dùng thử, quay chi tiết kết cấu, so sánh kết quả trước-sau).\n"
    "2. HẠN CHẾ TỐI ĐA NGƯỜI & NÉ HOÀN TOÀN MẶT NGƯỜI: KHÔNG chọn các đoạn người ngồi/đứng nhìn thẳng camera nói chuyện (talking-head), "
    "selfie cận mặt, người giới thiệu cầm mic che sản phẩm — càng KHÔNG thấy mặt người càng tốt để tránh bản quyền hình ảnh cá nhân.\n"
    "3. CẢNH MỞ ĐẦU (HOOK 3 GIÂY ĐẦU): BẮT BUỘC là cảnh sản phẩm rõ nét hoặc bàn tay đang test công dụng đắt giá nhất, TUYỆT ĐỐI không mở đầu bằng mặt người nói.\n"
    "4. NẾU CLIP CÓ NGƯỜI: Chỉ lấy đúng khoảng giây máy quay chuyển xuống bàn tay thao tác / cận sản phẩm (không lộ rõ mặt). "
    "Tránh hoàn toàn các khung hình dính chữ TikTok, @ID kênh, tên shop, số điện thoại/Zalo/QR.\n"
    "5. GIỮ ĐÚNG ĐỊNH DẠNG JSON/KẾT QUẢ NHƯ YÊU CẦU BAN ĐẦU (chỉ thay đổi lựa chọn đoạn giây/cảnh theo đúng ưu tiên trên)."
)


def _t8_apply_product_first_parts(parts):
    """Bo sung quy tac uu tien san pham / test cong dung / ne mat nguoi vao prompt Gemini Vision (parts)."""
    try:
        if isinstance(parts, list):
            out = []
            injected = False
            for it in parts:
                if not injected and isinstance(it, dict) and isinstance(it.get("text"), str):
                    txt = it["text"]
                    if "[QUY TẮC BẮT BUỘC — ƯU TIÊN SẢN PHẨM" not in txt:
                        it = dict(it)
                        it["text"] = txt + _T8_PRODUCT_FIRST_VISION_DIRECTIVE
                    injected = True
                elif not injected and isinstance(it, str):
                    if "[QUY TẮC BẮT BUỘC — ƯU TIÊN SẢN PHẨM" not in it:
                        it = it + _T8_PRODUCT_FIRST_VISION_DIRECTIVE
                    injected = True
                out.append(it)
            return out
    except Exception:
        pass
    return parts


def _t8_apply_product_first_payload(payload):
    """Bo sung quy tac uu tien san pham / ne mat nguoi vao JSON payload cua Gemini REST API."""
    try:
        if isinstance(payload, dict) and isinstance(payload.get("contents"), list):
            p2 = dict(payload)
            new_contents = []
            injected = False
            for c in p2["contents"]:
                if not injected and isinstance(c, dict) and isinstance(c.get("parts"), list):
                    c2 = dict(c)
                    c2["parts"] = c["parts"]
                    new_contents.append(c2)
                    injected = True
                else:
                    new_contents.append(c)
            p2["contents"] = new_contents
            return p2
    except Exception:
        pass
    return payload


def _t8_audit_one_clip_shopee_clean(vp: Path, api_key: str, work_dir: Path) -> dict:
    """Kiem duyet 5 khung hinh/clip: chan TikTok/Shop/SDT + uu tien canh san pham/test cong dung + got/loai doan lo mat noi chuyen."""
    res = {"path": vp, "drop": False, "reason": "clean", "trim": None, "product_score": 50}
    if not api_key or not vp.exists():
        return res
    import base64 as _b64_sc
    import shutil as _sh_sc
    ffmpeg_exe = _get_ffmpeg_exe()
    dur = max(2.0, float(_get_duration(vp) or 8.0))
    pcts = [0.08, 0.28, 0.50, 0.72, 0.90]
    parts = [{
        "text": (
            "Bạn là kiểm duyệt viên & đạo diễn cắt dựng video Shopee Video chuyên nghiệp (ưu tiên quay sản phẩm, hạn chế tối đa người/mặt người để tránh bản quyền). "
            "Xem 5 khung hình theo thứ tự thời gian (chỉ số 0=8%, 1=28%, 2=50%, 3=72%, 4=90% thời lượng) của 1 video nguồn và đánh giá:\n"
            "A. YẾU TỐ CẤM TRÊN SHOPEE (dirty_frames):\n"
            "- Logo/watermark/outro TikTok, Douyin, CapCut, @ID kênh\n"
            "- Số điện thoại (SĐT), Zalo, Facebook, website, địa chỉ, mã QR\n"
            "- Tên shop / thương hiệu cá nhân / biển hiệu cửa hàng / banner quảng cáo lớn\n"
            "B. ĐÁNH GIÁ HÌNH ẢNH SẢN PHẨM vs MẶT NGƯỜI:\n"
            "- `face_only_frames`: các chỉ số khung hình (0..4) mà NGƯỜI NÓI CHUYỆN / LỘ RÕ MẶT chiếm chủ yếu (talking-head, selfie nói chuyện) mà KHÔNG quay cận sản phẩm hay test công dụng.\n"
            "- `product_demo_frames`: các chỉ số khung hình (0..4) quay CẬN CẢNH SẢN PHẨM hoặc BÀN TAY ĐANG TEST CÔNG DỤNG / SỬ DỤNG THỰC TẾ (không thấy mặt hoặc mặt rất nhỏ/mờ).\n"
            "- `product_score`: chấm điểm 0-100 mức độ phù hợp để cắt ghép bán hàng (90-100: toàn cảnh cận sản phẩm/tay test cực đẹp, không mặt; 60-85: có nhiều đoạn quay sản phẩm tốt; 20-50: nhiều cảnh người; 0-19: toàn người ngồi nói chuyện hoặc dính SĐT/logo nặng).\n"
            "- `level`: `heavy` nếu dính SĐT/Zalo/QR/tên shop/logo TikTok đậm đặc >=3 khung HOẶC toàn bộ là mặt người nói chuyện (product_demo_frames rỗng & face_only_frames >= 4); `partial` nếu chỉ dính logo hoặc mặt người ở khung đầu/cuối; `clean` nếu sạch.\n"
            "Trả về DUY NHẤT JSON:\n"
            '{"level":"clean|partial|heavy","dirty_frames":[],"face_only_frames":[],"product_demo_frames":[1,2,3],"has_contact_or_shop":false,"product_score":80,"reason":"ngắn gọn tiếng Việt"}'
        )
    }]
    tmp_d = Path(tempfile.mkdtemp(prefix="t8_sclean_"))
    try:
        vf_n = "scale=360:640:force_original_aspect_ratio=decrease"
        for i, pc in enumerate(pcts):
            ts = round(dur * pc, 2)
            img_p = tmp_d / f"s{i}.jpg"
            subprocess.run(
                [ffmpeg_exe, "-y", "-ss", str(ts), "-i", str(vp), "-frames:v", "1", "-vf", vf_n, "-q:v", "5", str(img_p)],
                capture_output=True, timeout=15,
            )
            if img_p.exists() and img_p.stat().st_size > 800:
                parts.append({"inlineData": {"mimeType": "image/jpeg", "data": _b64_sc.b64encode(img_p.read_bytes()).decode("ascii")}})
        if len(parts) <= 1:
            return res
        raw = _call_gemini_parts(parts, api_key=api_key, timeout=28)
        if not raw:
            return res
        m = re.search(r"\{[\s\S]*\}", raw)
        if not m:
            return res
        jd = json.loads(m.group(0))
        lvl = str(jd.get("level") or "clean").strip().lower()
        dframes = sorted({int(x) for x in (jd.get("dirty_frames") or []) if str(x).isdigit() and 0 <= int(x) <= 4})
        fframes = sorted({int(x) for x in (jd.get("face_only_frames") or []) if str(x).isdigit() and 0 <= int(x) <= 4})
        pframes = sorted({int(x) for x in (jd.get("product_demo_frames") or []) if str(x).isdigit() and 0 <= int(x) <= 4})
        has_cs = bool(jd.get("has_contact_or_shop", False))
        p_score = int(float(jd.get("product_score") or 50))
        rsn = str(jd.get("reason") or lvl).strip()[:95]
        res["reason"] = rsn
        res["product_score"] = max(0, min(100, p_score))

        is_talking_head_only = (len(fframes) >= 4 and len(pframes) == 0) or (len(fframes) >= 3 and len(pframes) == 0 and p_score < 30)
        if lvl == "heavy" or (has_cs and len(dframes) >= 3) or is_talking_head_only:
            res["drop"] = True
            if is_talking_head_only and "mặt" not in rsn.lower():
                res["reason"] = f"toàn cảnh mặt người nói chuyện ({rsn})"
            return res

        bad_edges = set(dframes) | set(fframes)
        t_start = 0.0
        t_end = dur
        if 0 in bad_edges and 1 not in bad_edges:
            t_start = min(dur * 0.22, 3.2)
        elif 0 in bad_edges and 1 in bad_edges and (2 in pframes or 3 in pframes):
            t_start = min(dur * 0.40, dur - 3.5)
        if 4 in bad_edges and 3 not in bad_edges:
            t_end = max(t_start + 3.0, dur - min(dur * 0.20, 3.2))
        elif 4 in bad_edges and 3 in bad_edges and (1 in pframes or 2 in pframes):
            t_end = max(t_start + 3.0, dur * 0.62)

        if (t_start > 0.25 or t_end < dur - 0.35) and (t_end - t_start) >= 3.0:
            trimmed = work_dir / f"clean_{vp.name}"
            pr = subprocess.run(
                [ffmpeg_exe, "-y", "-ss", f"{t_start:.2f}", "-i", str(vp), "-t", f"{t_end - t_start:.2f}", "-c", "copy", str(trimmed)],
                capture_output=True, timeout=25,
            )
            if pr.returncode == 0 and trimmed.exists() and trimmed.stat().st_size > 20000:
                res["path"] = trimmed
                res["trim"] = f"{t_start:.1f}s-{t_end:.1f}s"
                res["product_score"] = min(100, res["product_score"] + 10)
    except Exception:
        pass
    finally:
        try:
            _sh_sc.rmtree(tmp_d, ignore_errors=True)
        except Exception:
            pass
    return res


def _t8_filter_clean_clips_for_shopee(downloaded: list[Path], api_key: str, work_dir: Path, log_fn=None) -> list[Path]:
    """Quet song song: bo clip dinh TikTok/Shop/SDT & clip toan mat nguoi; got doan intro/outro lo mat; xep clip quay can SP/test cong dung len dau."""
    if not api_key or len(downloaded) <= 1:
        return downloaded
    import concurrent.futures as _cf_sc
    audits = []
    with _cf_sc.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(_t8_audit_one_clip_shopee_clean, vp, api_key, work_dir) for vp in downloaded]
        for fut, vp in zip(futs, downloaded):
            try:
                audits.append(fut.result())
            except Exception:
                audits.append({"path": vp, "drop": False, "reason": "skip", "trim": None, "product_score": 50})

    clean_audits = [au for au in audits if not au.get("drop")]
    dropped_audits = [au for au in audits if au.get("drop")]

    clean_audits.sort(key=lambda x: int(x.get("product_score", 50)), reverse=True)
    dropped_audits.sort(key=lambda x: int(x.get("product_score", 0)), reverse=True)

    clean_list: list[Path] = []
    for au in clean_audits:
        if au.get("trim") and callable(log_fn):
            log_fn(f"✂️ Gọt đoạn lộ mặt/logo trên {au['path'].name} (giữ {au['trim']} | điểm SP {au['product_score']}/100 — {au['reason']})")
        clean_list.append(au["path"])

    min_keep = min(4, len(downloaded))
    if len(clean_list) < min_keep:
        for au in dropped_audits:
            if len(clean_list) >= min_keep:
                break
            clean_list.append(au["path"])
    else:
        for au in dropped_audits:
            if callable(log_fn):
                log_fn(f"🚫 Loại clip ({au['product_score']}/100): {au['path'].name} — {au['reason']}")

    return clean_list
# === T7_SHOPEE_CLEAN_CLIP_GATE_END ===


def _t8_detect_overlay_boxes_ai(vp: Path, api_key: str, out_w: int = 1080, out_h: int = 1920) -> list[tuple[int, int, int, int]]:
    if not api_key or not vp.exists():
        return []
    ffmpeg_exe = _get_ffmpeg_exe()
    dur = max(2.0, float(_get_duration(vp) or 8.0))
    sample_ts = [round(dur * p, 2) for p in (0.08, 0.28, 0.50, 0.72, 0.90)]
    parts = [{
        'text': (
            'You are a STRICT Shopee e-commerce compliance detector. '
            'Inspect ALL 9:16 frames and detect EVERY forbidden digital overlay or personal/platform mark: '
            '1) Platform logos/watermarks/IDs: TikTok, Douyin, CapCut, ShopeeVideo, Facebook Reels, YouTube, bouncing @handles/IDs; '
            '2) Personal/shop branding: shop names, seller names, store banners, channel names, personal avatars/logos, QR codes; '
            '3) Contact info: phone numbers (SDT, hotline, 09x/03x/08x/07x/05x), Zalo, Facebook, Instagram, website/bio links, addresses; '
            '4) Text overlays: burned-in subtitles, captions, hashtags (#...), price tags, CTA arrows/stickers, white/colored text boxes. '
            'DO NOT box text physically printed on the real product packaging itself. '
            'Return ONLY valid JSON: {"boxes": [[ymin, xmin, ymax, xmax], ...]} using 0-1000 normalized coordinates. '
            'Expand each box slightly (+15 units margin) so the entire logo/text/contact is 100% covered. Return {"boxes": []} ONLY if completely clean.'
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

def _t8_build_delogo_chain(
    boxes: list[tuple[int, int, int, int]],
    out_w: int = 720,
    out_h: int = 1280,
    mode: str = "edge_soft",
) -> str:
    if mode == "off" or not boxes:
        return ""
    parts = []
    frame_area = float(max(1, out_w * out_h))
    idx_b = 0
    for x, y, w, h in boxes:
        cx = max(2, min(out_w - 12, int(x))) & ~1
        cy = max(2, min(out_h - 12, int(y))) & ~1
        cw = max(8, min(out_w - cx - 2, int(w))) & ~1
        ch = max(8, min(out_h - cy - 2, int(h))) & ~1

        # Chan khung qua to gay nhoe xau (chi cho phep logo/chu nho o goc/ria)
        w_ratio = cw / float(out_w)
        h_ratio = ch / float(out_h)
        area_ratio = (cw * ch) / frame_area
        if w_ratio > 0.30 or h_ratio > 0.09 or area_ratio > 0.025:
            continue

        # Khong che vung giua khung hinh (noi hien thi san pham chinh)
        mid_y = (cy + ch * 0.5) / float(out_h)
        mid_x = (cx + cw * 0.5) / float(out_w)
        in_center_band = (0.20 < mid_y < 0.78)
        near_side_edge = (mid_x < 0.22 or mid_x > 0.78)
        if in_center_band and (not near_side_edge or w_ratio > 0.18 or h_ratio > 0.06):
            continue

        # Lam mo kinh min (gblur) thay vi delogo keo soc bet mau
        parts.append(
            f"split[b{idx_b}][f{idx_b}];"
            f"[f{idx_b}]crop={cw}:{ch}:{cx}:{cy},gblur=sigma=8:steps=2[g{idx_b}];"
            f"[b{idx_b}][g{idx_b}]overlay={cx}:{cy}"
        )
        idx_b += 1
        if idx_b >= 3:
            break
    return ",".join(parts)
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
    out_w, out_h = 1080, 1920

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
        _dl_mode = "edge_soft" if "làm mờ" in str(cfg.get("ai_wm_clean_mode") or "").lower() else "off"
        _dl_chain = _t8_build_delogo_chain(_vp_boxes, out_w, out_h, mode=_dl_mode)
        vf = (
            f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase:flags=lanczos,"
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
                        "-c:v", "libx264", "-threads", "1", "-x264-params", "rc-lookahead=5:threads=1", "-preset", "fast", "-crf", "15",
                        "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                        str(seg_out),
                    ]
                return base + [
                    "-f", "lavfi", "-t", f"{actual_len:.2f}", "-i", "anullsrc=r=44100:cl=stereo",
                    "-map", "0:v:0", "-map", "1:a:0",
                    "-vf", vf,
                    "-c:v", "libx264", "-threads", "1", "-x264-params", "rc-lookahead=5:threads=1", "-preset", "fast", "-crf", "15",
                    "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                    "-shortest",
                    str(seg_out),
                ]
            return base + [
                "-map", "0:v:0", "-an",
                "-vf", vf,
                "-c:v", "libx264", "-threads", "1", "-x264-params", "rc-lookahead=5:threads=1", "-preset", "veryfast", "-crf", "15",
                str(seg_out),
            ]

        ok_seg = False
        last_err = ""
        for seek_m, keep_a in (("fast", vp_has_audio), ("accurate", False), ("zero", False)):
            if seg_out.exists():
                seg_out.unlink(missing_ok=True)
            p = subprocess.run(_build_seg_cmd(seek_m, keep_a), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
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
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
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
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
        )
        video_dur = _get_duration(merged_raw)

    total_dur = min(video_dur, max(float(target_duration), voice_dur + 0.45)) if has_voice else video_dur

    # CHẶNG A: Dựng hình (Logo + Watermark + Sub khớp mốc giây TTS)
    inputs_v: list[str] = ["-i", str(merged_raw)]
    v_filters: list[str] = []
    v_filters.append(f"[0:v]scale={out_w}:{out_h}:force_original_aspect_ratio=increase:flags=lanczos,crop={out_w}:{out_h},setsar=1[vbase_norm]")
    last_v = "[vbase_norm]"
    next_idx = 1


    # === TAB8_CLEAN_WM_AND_OLD_SUB_START ===
    if cfg.get('mirror_video', False):
        v_filters.append(f'{last_v}null[vmir]')
        last_v = '[vmir]'
    if cfg.get('clean_wm_corners', False):
        cw = max(16, (int(out_w * 0.96) // 2) * 2)
        ch = max(16, (int(out_h * 0.96) // 2) * 2)
        v_filters.append(f'{last_v}crop={cw}:{ch}:(iw-{cw})/2:(ih-{ch})/2,scale={out_w}:{out_h}:flags=lanczos,setsar=1[vzc]')
        last_v = '[vzc]'
    # === TAB8_CLEAN_WM_AND_OLD_SUB_END ===
    # === TAB8_COMMERCIAL_GRADE_START ===
    _g_idx = int(cfg.get('variant_idx', 0) or 0) % 3
    if _g_idx == 0:
        _eq = 'eq=contrast=1.06:saturation=1.14:brightness=0.02,unsharp=5:5:0.75:5:5:0.0'
    elif _g_idx == 1:
        _eq = 'eq=contrast=1.08:saturation=1.18:brightness=0.015:gamma=1.03,unsharp=5:5:0.70:5:5:0.0'
    else:
        _eq = 'eq=contrast=1.05:saturation=1.12:brightness=0.03,unsharp=3:3:0.6:3:3:0.0'
    v_filters.append(f'{last_v}{_eq}[vgrd]')
    last_v = '[vgrd]'
    # === TAB8_COMMERCIAL_GRADE_END ===

    # === P8_NON_COLLIDING_LOGO_WM_START ===
    # Che do "Rong ran di theo" dap va toan man hinh kieu DVD:
    # Watermark di truoc, Logo bam duoi di DUNG 1 QUY DAO phia sau (cach nhau ~nua man hinh: 1 tren - 1 duoi), tu kiem tra 0% cham nhau
    lg_img = _prepare_logo_image(logo_bytes, cfg, (out_w, out_h))
    wm_img = _render_wm_text_image(cfg, (out_w, out_h))

    if lg_img is not None or wm_img is not None:
        _sc = out_w / 720.0
        lg_w, lg_h = lg_img.size if lg_img is not None else (0, 0)
        wm_w, wm_h = wm_img.size if wm_img is not None else (0, 0)

        max_hw = max(lg_w, wm_w) // 2
        max_hh = max(lg_h, wm_h) // 2
        mx_edge = max(8, int(round(12 * _sc)))
        my_top = max(12, int(round(28 * _sc)))
        my_bot = max(20, int(round(115 * _sc)))

        x_min_c = mx_edge + max_hw
        x_max_c = max(x_min_c + 8, out_w - mx_edge - max_hw)
        y_min_c = my_top + max_hh
        y_max_c = max(y_min_c + 8, out_h - my_bot - max_hh)

        rx = max(4, x_max_c - x_min_c)
        ry = max(4, y_max_c - y_min_c)

        wm_mode = str(cfg.get("wm_mode") or "Va cạnh màn hình (DVD mượt)")
        if "viền" in wm_mode.lower():
            vx = round(random.uniform(130.0, 158.0) * _sc, 1)
            vy = round(random.uniform(150.0, 182.0) * _sc, 1)
        else:
            vx = round(random.uniform(100.0, 126.0) * _sc, 1)
            vy = round(random.uniform(122.0, 150.0) * _sc, 1)

        base_dt = max(2.4, min(4.2, (ry * 0.52) / max(40.0, vy)))

        def _tri(base_v: float, span: float, s0: float, vel: float, tt: float) -> float:
            m_val = (s0 + tt * vel) % (2.0 * span)
            return base_v + span - abs(m_val - span)

        best_cfg = (round(rx * 0.25, 1), round(ry * 0.20, 1), round(base_dt, 2))
        need_dx = (lg_w + wm_w) * 0.5 + 24.0 * _sc
        need_dy = (lg_h + wm_h) * 0.5 + 24.0 * _sc
        sim_dur = max(45.0, float(total_dur) + 2.0)

        for _try in range(60):
            cand_sx = round(random.uniform(0.0, 2.0 * rx), 1)
            cand_sy = round(random.uniform(0.0, 2.0 * ry), 1)
            cand_dt = round(max(2.0, base_dt + random.uniform(-0.4, 0.4)), 2)
            if lg_img is None or wm_img is None:
                best_cfg = (cand_sx, cand_sy, cand_dt)
                break
            ok_no_hit = True
            t_chk = 0.0
            while t_chk <= sim_dur:
                x1 = _tri(x_min_c, rx, cand_sx, vx, t_chk + cand_dt)
                y1 = _tri(y_min_c, ry, cand_sy, vy, t_chk + cand_dt)
                x2 = _tri(x_min_c, rx, cand_sx, vx, t_chk)
                y2 = _tri(y_min_c, ry, cand_sy, vy, t_chk)
                if abs(x1 - x2) < need_dx and abs(y1 - y2) < need_dy:
                    ok_no_hit = False
                    break
                t_chk += 0.08
            if ok_no_hit:
                best_cfg = (cand_sx, cand_sy, cand_dt)
                break

        sx, sy, dt_lag = best_cfg
        sx_wm = round((sx + dt_lag * vx) % (2.0 * rx), 2)
        sy_wm = round((sy + dt_lag * vy) % (2.0 * ry), 2)

        if lg_img is not None:
            lg_path = work_dir / "overlay_logo.png"
            lg_img.save(lg_path, "PNG")
            inputs_v += ["-loop", "1", "-i", str(lg_path)]
            lg_x0 = x_min_c - (lg_w // 2)
            lg_y0 = y_min_c - (lg_h // 2)
            if "Cố định" in wm_mode:
                _lg_xe, _lg_ye = f"W-w-{mx_edge}", f"H-h-{my_bot}"
            else:
                _lg_xe = f"{lg_x0}+{rx}-abs(mod({sx}+t*{vx},{2*rx})-{rx})"
                _lg_ye = f"{lg_y0}+{ry}-abs(mod({sy}+t*{vy},{2*ry})-{ry})"
            v_filters.append(f"{last_v}[{next_idx}:v]overlay=x='{_lg_xe}':y='{_lg_ye}':eof_action=repeat:format=auto[vlg]")
            last_v = "[vlg]"
            next_idx += 1

        if wm_img is not None:
            wm_path = work_dir / "overlay_wm.png"
            wm_img.save(wm_path, "PNG")
            inputs_v += ["-loop", "1", "-i", str(wm_path)]
            wm_x0 = x_min_c - (wm_w // 2)
            wm_y0 = y_min_c - (wm_h // 2)
            if "Cố định" in wm_mode:
                x_e, y_e = "(W-w)/2", f"{my_top}"
            else:
                x_e = f"{wm_x0}+{rx}-abs(mod({sx_wm}+t*{vx},{2*rx})-{rx})"
                y_e = f"{wm_y0}+{ry}-abs(mod({sy_wm}+t*{vy},{2*ry})-{ry})"
            v_filters.append(f"{last_v}[{next_idx}:v]overlay=x='{x_e}':y='{y_e}':eof_action=repeat:format=auto[vwm]")
            last_v = "[vwm]"
            next_idx += 1
    # === P8_NON_COLLIDING_LOGO_WM_END ===

    if cfg.get("burn_sub", True):
        effective_cues: list[tuple[float, float, str]] = []
        if sub_cues:
            _max_cue_t1 = max((float(t1) for (_, t1, ch) in sub_cues if str(ch).strip()), default=0.0)
            if _max_cue_t1 > total_dur:
                _scale_cue = max(0.75, (total_dur - 0.15) / max(0.1, _max_cue_t1))
                effective_cues = [(t0 * _scale_cue, min(total_dur, t1 * _scale_cue), ch) for (t0, t1, ch) in sub_cues if str(ch).strip()]
            else:
                effective_cues = [(t0, min(total_dur, t1), ch) for (t0, t1, ch) in sub_cues if str(ch).strip()]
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

        if effective_cues:
            # Gop toan bo anh Sub PNG vao 1 luong concat duy nhat (-threads 1) -> tranh tran RAM thread_get_buffer() o 1080x1920
            blank_sp = work_dir / "sub_blank.png"
            Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0)).save(blank_sp, "PNG", compress_level=1)
            clean_cues = sorted(
                [(max(0.0, float(t0)), max(0.08, float(t1)), str(ch)) for (t0, t1, ch) in effective_cues if str(ch).strip()],
                key=lambda x: x[0],
            )
            concat_lines: list[str] = []
            cur_t = 0.0
            last_png_name = blank_sp.name
            for c_idx, (t0, t1, ch) in enumerate(clean_cues):
                t0_c = max(cur_t, t0)
                if t0_c - cur_t > 0.025:
                    concat_lines.append(f"file '{blank_sp.name}'")
                    concat_lines.append(f"duration {t0_c - cur_t:.3f}")
                    last_png_name = blank_sp.name
                    cur_t = t0_c
                t1_c = max(cur_t + 0.08, t1)
                if c_idx + 1 < len(clean_cues):
                    nxt_t0 = max(cur_t + 0.08, clean_cues[c_idx + 1][0])
                    if t1_c > nxt_t0:
                        t1_c = nxt_t0
                sub_im = _render_sub_overlay_image(ch, cfg, (out_w, out_h))
                sp = work_dir / f"sub_{c_idx:03d}.png"
                sub_im.save(sp, "PNG", compress_level=1)
                concat_lines.append(f"file '{sp.name}'")
                concat_lines.append(f"duration {max(0.08, t1_c - cur_t):.3f}")
                last_png_name = sp.name
                cur_t = t1_c
            tail_gap = max(0.50, float(total_dur) - cur_t + 0.80)
            concat_lines.append(f"file '{blank_sp.name}'")
            concat_lines.append(f"duration {tail_gap:.3f}")
            concat_lines.append(f"file '{blank_sp.name}'")
            sub_concat_txt = work_dir / "sub_timeline.txt"
            sub_concat_txt.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
            inputs_v += ["-threads", "1", "-f", "concat", "-safe", "0", "-i", str(sub_concat_txt)]
            v_filters.append(f"[{next_idx}:v]setpts=PTS-STARTPTS[vsub_seq]")
            v_filters.append(f"{last_v}[vsub_seq]overlay=0:0:eof_action=pass:format=auto[vsub_all]")
            last_v = "[vsub_all]"
            next_idx += 1

    video_only = work_dir / "video_only.mp4"
    cmd_v = [ffmpeg, "-y"] + inputs_v
    if v_filters:
        cmd_v += ["-filter_complex_threads", "1", "-filter_complex", ";".join(v_filters), "-map", last_v]
    else:
        cmd_v += ["-map", "0:v:0"]
    cmd_v += [
        "-an",
        "-t", f"{total_dur:.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-threads", "1", "-x264-params", "rc-lookahead=5:threads=1", "-maxrate", "8M", "-bufsize", "10M", "-profile:v", "high", "-level", "4.2", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(video_only),
    ]
    p_v = subprocess.run(cmd_v, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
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
        p_a = subprocess.run(cmd_a, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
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
        p_a = subprocess.run(cmd_a, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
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
    p_fb = subprocess.run(cmd_fb, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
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
            p_res = _ms_sub.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25)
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
                res = _ms_sub.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=75)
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


# === TAB8_STRICT_TIKTOK_MODEL_GATE_START ===
_t8_prev_search_final = _search_tiktok_videos

_T8_GENERIC_VI_WORDS = {
    "ve", "sinh", "may", "giat", "xay", "thit", "da", "nang", "hut", "bui", "cam", "tay",
    "long", "tho", "cao", "cap", "sieu", "mem", "bon", "cau", "sua", "hat", "den",
    "led", "trang", "tri", "nha", "cua", "review", "chinh", "hang", "gia", "re", "tot",
    "bo", "vien", "bot", "nuoc", "lau", "san", "gioang", "cho", "be", "nguoi", "lon",
    "loai", "moi", "nhat", "ban", "han", "quoc", "noi", "dia", "trung", "coi", "thuy",
    "tinh", "inox", "mini", "thong", "minh", "khong", "day", "sac", "dien", "tu", "dong",
    "giuong", "nem", "phao", "hoa", "tang", "canh", "dao", "xoay", "do", "mat", "troi",
    "chum", "rem", "luong", "trong", "mua", "kem", "qua", "dung", "tich", "cong", "suat",
    "che", "cach", "huong", "dan", "su", "sach", "thom", "diet", "khuan", "moc", "can",
    "cuc", "nhanh", "gon", "tien", "loi", "gia", "dinh", "bep", "phong", "ngu", "khach",
    "combo", "set", "chai", "goi", "hop", "tui", "binh", "ly", "coc", "noi", "chao",
    "quang", "cao", "shopee", "tiktok", "video", "short", "shorts", "clip", "unbox",
}

_T8_VI_DIACRITIC_RE = re.compile(
    r"[ăâđêôơưĂÂĐÊÔƠƯàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ"
    r"ÀÁẢÃẠẰẮẲẴẶẦẤẨẪẬÈÉẺẼẸỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌỒỐỔỖỘỜỚỞỠỢÙÚỦŨỤỪỨỬỮỰỲÝỶỸỴ]"
)

_T8_FOREIGN_PHRASE_RE = re.compile(
    r"\b(?:washing\s+machine|detergent\s+powder|meat\s+grinder|how\s+to\s+clean|cleaner\s+review|"
    r"mega\s+pack|kilos?\s+of|freshness|vacuum\s+cleaner|unboxing\s+review|link\s+in\s+bio|"
    r"mesin\s+cuci|pembersih|pencuci|sabun\s+cuci|serbuk\s+pencuci|cara\s+bersih|"
    r"sabon\s+panlaba|pang\s+linis|murang|sulit\s+na|budol)\b",
    re.I,
)

_T8_VI_UNSIGNED_HINTS = {
    "ve", "sinh", "may", "giat", "tay", "long", "xay", "thit", "hut", "bui", "sach", "thom",
    "sieu", "cuc", "nhanh", "chinh", "hang", "giadung", "nhabep", "giadinh", "xuhuong",
    "shopee", "vietnam", "chotdon", "sanpham", "huong", "dan", "cach", "khong", "can", "ngam",
    "coi", "thuy", "tinh", "cong", "suat", "che", "do", "den", "trang", "tri", "sua", "hat",
    "chan", "mem", "mua", "tang", "gia", "re", "tot", "dung", "thuc", "te", "nha", "nhe",
    "reviewvietnam", "giadungthongminh", "vesinhmaygiat", "taylongmaygiat", "mayxaythit",
}

def _t8_ascii_vi(text: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", str(text or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D").lower()

def _t8_is_vietnamese_text(text: str, author: str = "") -> bool:
    """Chi chap nhan video tieng Viet (loai sach video tieng Anh, Philippines, Malaysia, Indo, Trung, Thai...)."""
    s = str(text or "").strip()
    if not s:
        return False
    # 1) Co >= 2 ky tu co dau tieng Viet -> chac chan tieng Viet
    vi_chars = len(_T8_VI_DIACRITIC_RE.findall(s))
    if vi_chars >= 2:
        # Loai truong hop spam chu Trung/Thai/Nga/A Rap qua nhieu
        if len(re.findall(r"[\u0E00-\u0E7F\u0600-\u06FF\u0400-\u04FF\u4E00-\u9FFF\uAC00-\uD7AF]", s)) >= 6:
            return False
        return True
    # 2) Khong co dau tieng Viet -> loai ngay neu dinh cum tieng Anh / Malay / Indo / Tagalog hoac chu ngoai
    if _T8_FOREIGN_PHRASE_RE.search(s):
        return False
    if len(re.findall(r"[\u0E00-\u0E7F\u0600-\u06FF\u0400-\u04FF\u4E00-\u9FFF\uAC00-\uD7AF]", s)) >= 3:
        return False
    # 3) Cho phep tieng Viet khong dau neu co >= 2 tu khoa/hashtag tieng Viet ro rang
    toks = re.findall(r"[a-z0-9]+", _t8_ascii_vi(f"{s} {author}"))
    vi_hits = sum(1 for tk in set(toks) if tk in _T8_VI_UNSIGNED_HINTS)
    return vi_hits >= 2

def _t8_norm_model_blob(text: str) -> str:
    s = str(text or "").upper()
    return re.sub(r"[^A-Z0-9]+", "", s)

def _t8_extract_model_codes(text: str) -> list[str]:
    """Tach ma model san pham (VD: SHD5403, SHD-5403, UE226), KHONG bat nham don vi (300W, 1.8L, 9KG...)."""
    s = str(text or "").upper()
    raw_tokens = re.findall(r"(?<![A-ZÀ-Ỹ0-9])([A-Z]{1,6}[-]?\d{2,6}[A-Z0-9]{0,3})(?![A-Z0-9])", s)
    ignore_re = re.compile(r"^(?:TOP\d+|T\d{1,2}|TH\d{1,2}|Q\d{1,2}|P\d{1,2}|SO\d{1,2}|NO\d{1,2}|V\d{1,2}|NAM\d{4}|MAU\d{2,4}|K\d{2,3}|D\d{2,3})$")
    out, seen = [], set()
    for tok in raw_tokens:
        norm = re.sub(r"[^A-Z0-9]+", "", tok)
        if len(norm) < 4 or ignore_re.match(norm):
            continue
        if not re.match(r"^[A-Z]{1,6}\d{2,6}[A-Z0-9]{0,3}$", norm):
            continue
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out

def _t8_extract_brand_tokens(query: str, req_models: list[str]) -> list[str]:
    """Tach tu khoa thuong hieu/ten rieng (VD: fasclean, sunhouse, yuki, midea, carimum)."""
    m_set = {m.lower() for m in (req_models or [])}
    toks = re.findall(r"[a-z0-9]+", _t8_ascii_vi(query))
    brands: list[str] = []
    for tk in toks:
        if len(tk) < 3:
            continue
        if tk in m_set or tk in _T8_GENERIC_VI_WORDS:
            continue
        if re.match(r"^\d+(?:w|v|l|ml|kg|g|gr|cm|mm|m|mah|rpm|hz|k|d)?$", tk):
            continue
        if tk not in brands:
            brands.append(tk)
    return brands

def _t8_extract_category_tokens(query: str, req_models: list[str], req_brands: list[str]) -> list[str]:
    """Tach tu khoa loai san pham (VD: ['ve', 'sinh', 'may', 'giat']) de chong lan sang san pham khac cung hang."""
    skip = {m.lower() for m in (req_models or [])} | {b.lower() for b in (req_brands or [])} | {
        "review", "chinh", "hang", "gia", "re", "tot", "shopee", "tiktok", "video", "short", "shorts", "mua", "loai", "moi", "cao", "cap", "sieu"
    }
    toks = re.findall(r"[a-z0-9]+", _t8_ascii_vi(query))
    out = []
    for tk in toks:
        if len(tk) < 2 or tk in skip:
            continue
        if re.match(r"^\d+", tk):
            continue
        if tk not in out:
            out.append(tk)
    return out

def _t8_has_exact_model(text: str, model_code: str) -> bool:
    m = re.match(r"^([A-Z]+)(\d+)([A-Z0-9]*)$", str(model_code or "").upper())
    if not m:
        return model_code.upper() in _t8_norm_model_blob(text)
    p1, p2, p3 = m.group(1), m.group(2), m.group(3)
    pat = rf"(?<![A-Z0-9]){re.escape(p1)}[\s\-_/]*{re.escape(p2)}{re.escape(p3)}(?![0-9])"
    return bool(re.search(pat, str(text or "").upper()))

def _t8_has_phone_or_contact(text: str) -> bool:
    """Phat hien SDT Viet Nam (09xx/08xx/03xx/07xx/05xx), Hotline, Zalo trong tieu de/caption de loai som."""
    s = str(text or "")
    if re.search(r"(?<!\d)(?:\+?84|0)(?:3|5|7|8|9)\d(?:[\s.\-_]?\d){7}(?!\d)", s):
        return True
    if re.search(r"(?:zalo|hotline|lh|liên hệ|lien he|sđt|sdt)\s*[:.\-]?\s*\d{6,}", s, re.I):
        return True
    return False

def _t8_model_match_rank(
    title: str,
    req_models: list[str],
    req_brands: list[str] | None = None,
    query: str = "",
    author: str = "",
) -> int:
    """
      0 = Chuan 100% tieng Viet + dung model/thuong hieu + dung loai san pham
      1 = Tieng Viet + dung thuong hieu/model (kem so sanh)
     -1 = Video nuoc ngoai / sai model / sai thuong hieu / sai loai san pham -> LOAI
    """
    txt = str(title or "").strip()
    if not txt:
        return -1
    if not _t8_is_vietnamese_text(txt, author=author):
        return -1

    txt_asc = _t8_ascii_vi(txt)
    txt_compact = re.sub(r"[^a-z0-9]+", "", txt_asc)

    if req_models:
        if not all(_t8_has_exact_model(txt, rm) for rm in req_models):
            return -1
        cand_models = _t8_extract_model_codes(txt)
        other_models = [cm for cm in cand_models if cm not in req_models]
        return 0 if not other_models else 1

    brands = list(req_brands or [])
    cat_toks = _t8_extract_category_tokens(query, req_models, brands)

    if brands:
        joined_b = "".join(brands)
        brand_ok = (joined_b in txt_compact) or all((b in txt_asc or b in txt_compact) for b in brands)
        if not brand_ok:
            if not (len(brands) >= 2 and any(len(b) >= 4 and (b in txt_asc or b in txt_compact) for b in brands)):
                return -1
        # Kiem tra them loai san pham (tranh lay nham bot giat Fasclean thay vi ve sinh may giat Fasclean)
        if cat_toks:
            syn_extra = set(cat_toks)
            if "giat" in syn_extra:
                syn_extra.update({"tay", "long"})
            if "xay" in syn_extra:
                syn_extra.update({"thit", "coi"})
            if "hut" in syn_extra:
                syn_extra.update({"bui"})
            cat_hits = sum(1 for ct in syn_extra if ct in txt_asc)
            if cat_hits == 0:
                return -1
        return 0 if brand_ok else 1

    if cat_toks:
        hit = sum(1 for t in cat_toks if t in txt_asc)
        return 0 if (hit / float(len(cat_toks))) >= 0.55 else -1
    return 0

def _t8_probe_video_wh(vp: Path) -> tuple[int, int]:
    """Do kich thuoc thuc te (width, height) cua file video (co tinh xoay 90/-90 do cua dien thoai)."""
    if not vp or not Path(vp).exists():
        return 0, 0
    ffmpeg_exe = _get_ffmpeg_exe()
    ffprobe_exe = str(Path(ffmpeg_exe).with_name("ffprobe.exe" if ffmpeg_exe.lower().endswith(".exe") else "ffprobe"))
    if Path(ffprobe_exe).exists():
        try:
            pr = subprocess.run(
                [
                    ffprobe_exe, "-v", "error",
                    "-select_streams", "v:0",
                    "-show_entries", "stream=width,height:stream_tags=rotate:stream_side_data=rotation",
                    "-of", "json",
                    str(vp),
                ],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
            )
            if pr.returncode == 0 and (pr.stdout or "").strip().startswith("{"):
                jd = json.loads(pr.stdout)
                st0 = (jd.get("streams") or [{}])[0]
                w = int(st0.get("width") or 0)
                h = int(st0.get("height") or 0)
                rot = 0
                tags = st0.get("tags") or {}
                if tags.get("rotate") is not None:
                    try:
                        rot = int(float(tags["rotate"]))
                    except Exception:
                        pass
                for sd in (st0.get("side_data_list") or []):
                    if isinstance(sd, dict) and sd.get("rotation") is not None:
                        try:
                            rot = int(float(sd["rotation"]))
                        except Exception:
                            pass
                if abs(rot) % 180 == 90:
                    w, h = h, w
                if w > 0 and h > 0:
                    return w, h
        except Exception:
            pass
    try:
        pr2 = subprocess.run(
            [ffmpeg_exe, "-i", str(vp)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=12,
        )
        err_txt = pr2.stderr or ""
        m_dim = re.search(r"Video:.*?(\d{3,4})x(\d{3,4})", err_txt)
        if m_dim:
            w, h = int(m_dim.group(1)), int(m_dim.group(2))
            if re.search(r"rotation of\s*-?(?:90|270)|rotate\s*:\s*-?(?:90|270)", err_txt, re.I):
                w, h = h, w
            return w, h
    except Exception:
        pass
    return 0, 0

def _t8_is_vertical_9x16_file(vp: Path) -> tuple[bool, int, int]:
    """Kiem tra file video tai ve co dung khung doc dien thoai (9:16 / portrait: height > width) khong."""
    w, h = _t8_probe_video_wh(vp)
    if w <= 0 or h <= 0:
        return True, w, h
    return (h > w and (h / float(w)) >= 1.25), w, h

def _t8_collect_tiktok_smart(query: str, req_models: list[str], req_brands: list[str], limit: int = 12) -> list[dict]:
    """Quet 5 kenh TikTok CHI VIET NAM (DDGS vn-vi + Yahoo VN + Bing VN + Bing Videos VN + Discover/Tag)."""
    import base64 as _b64, urllib.parse as _up, requests as _req
    out, seen = [], set()
    q_clean = re.sub(r"\s+", " ", str(query or "")).strip()
    if not q_clean:
        return out

    hdrs = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept-Language": "vi-VN,vi;q=0.9",
    }

    m_str = " ".join(req_models).strip()
    b_str = " ".join(req_brands).strip()
    cat_vi_words = [w for w in re.split(r"\s+", q_clean) if _t8_ascii_vi(w) not in req_brands and _t8_norm_model_blob(w) not in req_models]
    cat_vi = " ".join(cat_vi_words[:4]).strip()

    # LUON giu ngu canh tieng Viet trong truy van de KHONG keo video nuoc ngoai
    search_queries: list[str] = []
    if req_models:
        search_queries.extend([
            f"site:tiktok.com {m_str} {cat_vi}".strip(),
            f"site:tiktok.com {b_str} {m_str}".strip(),
            f"site:tiktok.com {m_str}",
            f"site:tiktok.com/@ {b_str} {m_str}".strip(),
        ])
    elif req_brands:
        search_queries.extend([
            f"site:tiktok.com {q_clean}",
            f"site:tiktok.com {b_str} {cat_vi}".strip(),
            f"site:tiktok.com {b_str} tẩy lồng máy giặt" if "giat" in _t8_ascii_vi(q_clean) else f"site:tiktok.com {b_str} {cat_vi} review".strip(),
            f"site:tiktok.com {b_str} shopee",
            f"tiktok {q_clean}",
        ])
    else:
        search_queries.extend([
            f"site:tiktok.com {q_clean}",
            f"tiktok {q_clean} review",
            f"site:tiktok.com/@ {q_clean}",
        ])
    search_queries = list(dict.fromkeys([q for q in search_queries if q.strip()]))

    def _decode_b64_blob(html_t: str) -> str:
        extra = []
        for b64_u in re.findall(r"[?&]u=a1([A-Za-z0-9_-]{12,})", html_t or ""):
            try:
                pad = "=" * ((4 - len(b64_u) % 4) % 4)
                extra.append(_b64.urlsafe_b64decode(b64_u + pad).decode("utf-8", errors="ignore"))
            except Exception:
                pass
        return _up.unquote(html_t or "") + "\n" + "\n".join(extra)

    def _try_add(vu: str, title_hint: str = "", body_hint: str = "", src_tag: str = "tiktok", from_targeted_q: bool = False):
        m = re.search(r"https?://(?:www\.|m\.)?tiktok\.com/@([A-Za-z0-9._-]+)/video/(\d{15,22})", str(vu or ""))
        if not m:
            return
        vid = m.group(2)
        if vid in seen:
            return
        seen.add(vid)
        clean_u = f"https://www.tiktok.com/@{m.group(1)}/video/{vid}"
        author = m.group(1)
        merged_txt = f"{title_hint} {body_hint}".strip()
        title_show = (title_hint or body_hint or "").strip()

        need_oembed = (not title_show) or (_t8_model_match_rank(merged_txt, req_models, req_brands, q_clean, author=author) < 0)
        if need_oembed:
            try:
                oe = _req.get("https://www.tiktok.com/oembed", params={"url": clean_u}, headers=hdrs, timeout=5)
                if oe.status_code == 200:
                    jd = oe.json() or {}
                    oe_t = str(jd.get("title") or "").strip()
                    if oe_t:
                        title_show = oe_t
                        merged_txt = f"{oe_t} {merged_txt}".strip()
                    if jd.get("author_name"):
                        author = str(jd.get("author_name")).strip()
            except Exception:
                pass

        if not merged_txt and from_targeted_q and "_fetch_tiktok_meta_ytdlp" in globals():
            try:
                yt_t, yt_a = _fetch_tiktok_meta_ytdlp(clean_u)
                if yt_t:
                    title_show = yt_t
                    merged_txt = yt_t
                if yt_a:
                    author = yt_a
            except Exception:
                pass

        if _t8_has_phone_or_contact(merged_txt):
            return
        rk = _t8_model_match_rank(merged_txt, req_models, req_brands, q_clean, author=author)
        if rk < 0:
            return

        sc = 1.0 if rk == 0 else 0.92
        out.append({
            "url": clean_u,
            "title": (title_show or q_clean)[:160],
            "author": author,
            "source": src_tag,
            "score": sc,
            "pct": int(round(sc * 100)),
            "match_tier": "exact",
            "_model_rank": rk,
        })

    seed_pages: list[str] = []

    # Kenh 1: DDGS — CHI DUNG region="vn-vi" (khong fallback wt-wt de tranh video nuoc ngoai)
    try:
        try:
            from ddgs import DDGS as _DDGS
        except Exception:
            from duckduckgo_search import DDGS as _DDGS
        for idx_q, q_dd in enumerate(search_queries[:5]):
            if len(out) >= limit:
                break
            rows = []
            try:
                with _DDGS() as _ddgs:
                    rows = list(_ddgs.text(q_dd, region="vn-vi", max_results=20) or [])
            except Exception:
                time.sleep(0.45)
                rows = []
            for row in rows:
                href = str(row.get("href") or row.get("link") or "")
                if "tiktok.com" in href and "/video/" in href:
                    _try_add(
                        href,
                        title_hint=str(row.get("title") or ""),
                        body_hint=str(row.get("body") or row.get("snippet") or ""),
                        src_tag="tiktok",
                        from_targeted_q=True,
                    )
                    if len(out) >= limit:
                        break
                elif "tiktok.com/discover/" in href or "tiktok.com/tag/" in href:
                    su = href.split("?")[0].rstrip("/")
                    if su not in seed_pages:
                        seed_pages.append(su)
            if idx_q < 4 and len(out) < limit:
                time.sleep(0.3)
    except Exception:
        pass

    # Kenh 2: Yahoo Search Viet Nam (vl=lang_vi)
    if len(out) < limit:
        for q_y in search_queries[:4]:
            if len(out) >= limit:
                break
            try:
                ry = _req.get(
                    f"https://vn.search.yahoo.com/search?p={_up.quote_plus(q_y)}&vl=lang_vi&n=25",
                    headers=hdrs,
                    timeout=9,
                )
                if ry.status_code == 200 and ry.text:
                    dec_y = _up.unquote(ry.text)
                    for m in re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/@[A-Za-z0-9._-]+/video/\d{15,22}", dec_y):
                        _try_add(m.group(0), src_tag="tiktok", from_targeted_q=True)
                        if len(out) >= limit:
                            break
                    for sm in re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/(?:discover|tag)/[A-Za-z0-9._%-]+", dec_y):
                        su = sm.group(0).split("?")[0].rstrip("/")
                        if su not in seed_pages:
                            seed_pages.append(su)
            except Exception:
                pass

    # Kenh 3: Bing Web Viet Nam (giai ma Base64 u=a1...)
    if len(out) < limit:
        for q_b in search_queries[:4]:
            if len(out) >= limit:
                break
            try:
                rb = _req.get(
                    f"https://www.bing.com/search?q={_up.quote_plus(q_b)}&count=25&mkt=vi-VN&setlang=vi&cc=VN",
                    headers=hdrs,
                    timeout=8,
                )
                if rb.status_code == 200 and rb.text:
                    blob = _decode_b64_blob(rb.text)
                    for m in re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/@[A-Za-z0-9._-]+/video/\d{15,22}", blob):
                        _try_add(m.group(0), src_tag="tiktok", from_targeted_q=True)
                        if len(out) >= limit:
                            break
                    for sm in re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/(?:discover|tag)/[A-Za-z0-9._%-]+", blob):
                        su = sm.group(0).split("?")[0].rstrip("/")
                        if su not in seed_pages:
                            seed_pages.append(su)
            except Exception:
                pass

    # Kenh 4: Bing Videos Viet Nam
    if len(out) < limit:
        bv_qs = [f"tiktok {q_clean}", f"site:tiktok.com {q_clean}"]
        for q_bv in list(dict.fromkeys(bv_qs)):
            if len(out) >= limit:
                break
            try:
                rbv = _req.get(
                    f"https://www.bing.com/videos/search?q={_up.quote_plus(q_bv)}&mkt=vi-VN&setlang=vi&cc=VN",
                    headers=hdrs,
                    timeout=8,
                )
                if rbv.status_code == 200 and rbv.text:
                    blob_v = _decode_b64_blob(rbv.text)
                    for m in re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/@[A-Za-z0-9._-]+/video/\d{15,22}", blob_v):
                        _try_add(m.group(0), src_tag="tiktok", from_targeted_q=True)
                        if len(out) >= limit:
                            break
            except Exception:
                pass

    # Kenh 5: Boc trang TikTok /discover/ & /tag/ (giu nguyen loc tieng Viet trong _try_add)
    if len(out) < limit:
        slug_q = re.sub(r"[^a-z0-9]+", "-", _t8_ascii_vi(q_clean)).strip("-")
        if slug_q:
            du = f"https://www.tiktok.com/discover/{slug_q}"
            if du not in seed_pages:
                seed_pages.append(du)
        for tk_seed in (req_models + req_brands):
            t_low = tk_seed.lower()
            for gen_u in (f"https://www.tiktok.com/tag/{t_low}", f"https://www.tiktok.com/discover/{t_low}"):
                if gen_u not in seed_pages:
                    seed_pages.append(gen_u)
        for sp_u in seed_pages[:5]:
            if len(out) >= limit:
                break
            try:
                rs = _req.get(sp_u, headers=hdrs, timeout=8)
                if rs.status_code == 200 and rs.text:
                    if "_extract_videos_from_tiktok_html" in globals():
                        for v_it in _extract_videos_from_tiktok_html(rs.text):
                            _try_add(str(v_it.get("url") or ""), title_hint=str(v_it.get("title") or ""), src_tag="tiktok", from_targeted_q=True)
                            if len(out) >= limit:
                                break
                    else:
                        for m in re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/@[A-Za-z0-9._-]+/video/\d{15,22}", rs.text):
                            _try_add(m.group(0), src_tag="tiktok", from_targeted_q=True)
                            if len(out) >= limit:
                                break
            except Exception:
                pass

    pure = [x for x in out if x.get("_model_rank", 0) == 0]
    if (req_models or req_brands) and len(pure) >= 3:
        out = pure
    out.sort(key=lambda x: (x.get("_model_rank", 1), -float(x.get("score") or 0.9)))
    return out


def _t8_collect_youtube_shorts_strict(query: str, req_models: list[str], req_brands: list[str], limit: int = 12) -> list[dict]:
    """Chi lay YouTube Shorts doc 9:16 TIENG VIET dung model & thuong hieu (bo #shorts cung de khong sot clip VN)."""
    vert_out, seen_ids = [], set()
    q_clean = re.sub(r"\s+", " ", str(query or "")).strip()
    m_str = " ".join(req_models).strip()
    b_str = " ".join(req_brands).strip()
    cat_vi_words = [w for w in re.split(r"\s+", q_clean) if _t8_ascii_vi(w) not in req_brands and _t8_norm_model_blob(w) not in req_models]
    cat_vi = " ".join(cat_vi_words[:4]).strip()

    yt_queries: list[str] = []
    if req_models:
        yt_queries.extend([f"{q_clean} shorts", f"{b_str} {m_str} shorts".strip(), f"{q_clean}"])
    elif req_brands:
        yt_queries.extend([
            f"{q_clean} shorts",
            f"{q_clean}",
            f"{b_str} {cat_vi} shorts".strip(),
            f"tẩy lồng máy giặt {b_str}" if "giat" in _t8_ascii_vi(q_clean) else f"{b_str} {cat_vi} review".strip(),
        ])
    else:
        yt_queries.extend([f"{q_clean} shorts", f"{q_clean}"])
    yt_queries = list(dict.fromkeys([q for q in yt_queries if q.strip()]))

    for yq in yt_queries:
        if len(vert_out) >= limit:
            break
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "yt_dlp", "--flat-playlist", "--dump-single-json", "--no-warnings", f"ytsearch22:{yq}"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=35,
            )
            if proc.returncode != 0 or not (proc.stdout or "").strip():
                continue
            jd = json.loads(proc.stdout)
            for ent in (jd.get("entries") or []):
                if not isinstance(ent, dict):
                    continue
                vid_id = str(ent.get("id") or "").strip()
                if not vid_id or vid_id in seen_ids:
                    continue
                title = str(ent.get("title") or "").strip()
                desc = str(ent.get("description") or "").strip()
                uploader = str(ent.get("uploader") or ent.get("channel") or "").strip()
                dur = float(ent.get("duration") or 0.0)
                raw_u = str(ent.get("url") or ent.get("webpage_url") or "").strip()
                # Nhan Shorts (/shorts/ hoac thoi luong <= 85s; sau khi tai van co ffprobe loc cung 9:16)
                is_short = ("/shorts/" in raw_u.lower()) or (6.0 <= dur <= 85.0)
                if not is_short:
                    continue
                if _t8_has_phone_or_contact(f"{title} {desc}"):
                    continue
                rk = _t8_model_match_rank(f"{title} {desc}", req_models, req_brands, q_clean, author=uploader)
                if rk < 0:
                    continue
                seen_ids.add(vid_id)
                final_u = f"https://www.youtube.com/shorts/{vid_id}"
                sc = 1.0 if rk == 0 else 0.92
                vert_out.append({
                    "url": final_u,
                    "title": title[:160],
                    "author": uploader,
                    "source": "yt_shorts",
                    "score": sc,
                    "pct": int(round(sc * 100)),
                    "match_tier": "exact",
                    "_model_rank": rk,
                })
        except Exception:
            continue

    vert_out.sort(key=lambda x: (x.get("_model_rank", 1), -float(x.get("score") or 0.9)))
    return vert_out



def _t8_diversify_by_author(items: list[dict], max_per_author_first_pass: int = 1) -> list[dict]:
    """Xoay vong danh sach de moi kenh (author) chi xuat hien toi da 1 lan o top dau, tranh 1 kenh chiem het 5/5 clip."""
    if len(items) <= 2:
        return list(items)
    buckets: dict[str, list[dict]] = {}
    order_keys: list[str] = []
    for idx_i, it in enumerate(items):
        au = str(it.get("author") or "").strip().lower().lstrip("@")
        if not au:
            m_au = re.search(r"tiktok\.com/@([A-Za-z0-9._-]+)", str(it.get("url") or ""))
            au = m_au.group(1).lower() if m_au else f"anon_{idx_i}"
        if au not in buckets:
            buckets[au] = []
            order_keys.append(au)
        buckets[au].append(it)
    out: list[dict] = []
    # Vong 1..N: lay luot tung kenh khac nhau truoc
    round_i = 0
    while True:
        added_any = False
        for k in order_keys:
            b = buckets[k]
            if round_i < len(b):
                out.append(b[round_i])
                added_any = True
        if not added_any:
            break
        round_i += 1
    return out


def _search_tiktok_videos(query: str, max_results: int = 10, auto_expand: bool = True, shopee_links_raw: str = "") -> list[dict]:
    """
    LUAT CUNG (100% VIET NAM + UU TIEN TIKTOK #1 + GAN CUNG 9:16 + DUNG THUONG HIEU & MODEL):
    1) CHI LAY VIDEO TIENG VIET (loai sach video tieng Anh, Philippines, Malay, Indo, Trung).
    2) Khoa dung THUONG HIEU + LOAI SAN PHAM + MA MODEL.
    3) Quet 5 kenh TIKTOK VN truoc: du >= 5 clip TikTok VN -> CHI DUNG 100% TIKTOK (0% YouTube).
    4) Neu TikTok VN < 5 clip -> bu them nguon DOC 9:16 TIENG VIET (Shopee Video / Reels / YouTube Shorts).
    """
    target_n = max(8, int(max_results or 10))
    min_tiktok_only = 5
    req_models = _t8_extract_model_codes(query)
    req_brands = _t8_extract_brand_tokens(query, req_models)
    has_manual_sh = bool(str(shopee_links_raw or "").strip())

    tt_items = _t8_collect_tiktok_smart(query, req_models=req_models, req_brands=req_brands, limit=max(target_n, 14))
    if len(tt_items) >= min_tiktok_only and not has_manual_sh:
        return _t8_diversify_by_author(tt_items)[:target_n]

    merged = list(tt_items)
    seen_ids = set()
    for it in merged:
        u = str(it.get("url") or "")
        m = re.search(r"(?:v=|/shorts/|/video/|/reel/)([A-Za-z0-9_-]{6,24})", u)
        seen_ids.add(m.group(1) if m else u)

    extra_vert: list[dict] = []

    def _add_vert_only(it_list: list[dict]):
        for it in it_list:
            u = str(it.get("url") or "").strip()
            if not u:
                continue
            ul = u.lower()
            srcl = str(it.get("source") or "").lower()
            is_916 = any(t in ul for t in ("tiktok.com", "/shorts/", "shopee", "shp.ee", "reel", "douyin")) or any(t in srcl for t in ("tiktok", "short", "shopee", "reel", "douyin"))
            if not is_916:
                continue
            m = re.search(r"(?:v=|/shorts/|/video/|/reel/)([A-Za-z0-9_-]{6,24})", u)
            k = m.group(1) if m else u
            if k in seen_ids:
                continue
            title = str(it.get("title") or "")
            author = str(it.get("author") or "")
            if _t8_has_phone_or_contact(title):
                continue
            rk = _t8_model_match_rank(title, req_models, req_brands, query, author=author)
            if rk < 0:
                continue
            seen_ids.add(k)
            it_cp = dict(it)
            it_cp["_model_rank"] = rk
            if "pct" not in it_cp:
                it_cp["pct"] = int(round(float(it_cp.get("score") or 0.95) * 100))
            extra_vert.append(it_cp)

    yt_shorts = _t8_collect_youtube_shorts_strict(query, req_models=req_models, req_brands=req_brands, limit=max(target_n, 12))
    _add_vert_only(yt_shorts)

    if has_manual_sh or (len(merged) + len(extra_vert) < target_n):
        try:
            fb_raw = list(_t8_prev_search_final(query, max_results=target_n, auto_expand=auto_expand, shopee_links_raw=shopee_links_raw) or [])
        except TypeError:
            fb_raw = list(_t8_prev_search_final(query, max_results=target_n, auto_expand=auto_expand) or [])
        _add_vert_only(fb_raw)

    final_pool = list(merged) + extra_vert
    pure_pool = [x for x in final_pool if x.get("_model_rank", 0) == 0]
    if (req_models or req_brands) and len(pure_pool) >= min_tiktok_only:
        final_pool = pure_pool

    def _sort_key(it):
        u = str(it.get("url") or "").lower()
        srcl = str(it.get("source") or "").lower()
        if "tiktok.com" in u or "tiktok" in srcl:
            plat = 0
        elif any(t in u for t in ("shopee", "shp.ee", "reel", "douyin")) or any(t in srcl for t in ("shopee", "reel", "douyin")):
            plat = 1
        else:
            plat = 2
        return (plat, int(it.get("_model_rank", 1)), -float(it.get("score") or 0.8))

    final_pool.sort(key=_sort_key)
    return _t8_diversify_by_author(final_pool)[:target_n]
# === TAB8_STRICT_TIKTOK_MODEL_GATE_END ===

# === V2_SMART_PRODUCT_SEARCH_START ===
import concurrent.futures as _v2_cf
import json as _v2_json
import os as _v2_os
import re as _v2_re
import subprocess as _v2_sub
import sys as _v2_sys
import time as _v2_time
import unicodedata as _v2_ud
import urllib.parse as _v2_up
import requests as _v2_req

_V2_STOPWORDS = {
    "cho", "cua", "va", "voi", "cac", "nhung", "mot", "cai", "chiec", "bo",
    "loai", "dong", "phien", "ban", "moi", "nhat", "chinh", "hang", "gia",
    "re", "tot", "sieu", "cao", "cap", "da", "nang", "thong", "minh",
    "review", "unbox", "dap", "hop", "mo", "test", "thu", "dung", "xem",
    "mua", "shopee", "tiktok", "shorts", "video", "clip", "hot", "trend",
    "2024", "2025", "2026", "2027", "lam", "bang", "tu", "den", "tai", "nha",
}

_V2_CATEGORY_WORDS = {
    "may", "noi", "bep", "chao", "binh", "am", "quat", "den", "tu", "ke",
    "ghe", "ban", "giuong", "dem", "goi", "chan", "man", "rem", "tham",
    "sua", "hat", "xay", "nau", "ep", "cham", "chien", "khong", "dau",
    "hap", "nuong", "say", "loc", "khi", "nuoc", "hut", "bui", "lau", "san",
    "giat", "ui", "la", "hoi", "dun", "ham", "tiet", "trung", "pha", "bot",
    "cam", "tay", "mini", "dien", "inox", "thuy", "tinh", "chong", "on",
    "tam", "rang", "chai", "cao", "rau", "cat", "toc", "uon", "duoi",
    "massage", "mat", "xa", "can", "suc", "khoe", "nhiet", "huyet", "ap",
    "kem", "nang", "rua", "trang", "duong", "serum", "toner", "son", "phan",
    "na", "body", "hoa", "xit", "khoang", "mun", "nam", "tham", "da",
    "ao", "quan", "vay", "dam", "giay", "dep", "tui", "xach", "balo", "vi",
    "mu", "non", "kinh", "ho", "nhan", "vong", "day", "chuyen",
    "tra", "ca", "phe", "banh", "keo", "ngu", "coc", "an", "loi",
    "vien", "uong", "thuc", "pham", "chuc", "vitamin", "collagen",
    "bim", "ta", "khan", "uot", "do", "choi", "sach", "vo", "but",
    "nghe", "loa", "sac", "du", "phong", "cap", "op", "lung", "chuot",
    "phim", "be", "me", "bau", "sau", "sinh", "tre", "em",
    "nguoi", "lon", "nu", "unisex", "van", "xe", "oto",
}

_V2_BROAD_CAT_WORDS = {"may", "noi", "binh", "hop", "chai", "lo", "bo", "do", "dung", "dien", "mini", "tay", "cam"}

_V2_NEGATIVE_PATTERNS = [
    r"\bloi\s*e\d+\b",
    r"\bloi\s*[a-z]?\d{1,3}\b",
    r"\bma\s*loi\b",
    r"\bsua\s*(?:chua|may|loi|noi|quat)\b",
    r"\bcach\s*(?:sua|xu\s*ly\s*loi|khac\s*phuc)\b",
    r"\bkhac\s*phuc\s*loi\b",
    r"\bnguyen\s*nhan\s*(?:va\s*cach\s*xu\s*ly|gay\s*loi|bi\s*loi|khong)\b",
    r"\bboc\s*phot\b",
    r"\blua\s*dao\b",
    r"\bkhong\s*nen\s*mua\b",
    r"\bdung\s*mua\b",
    r"\bthat\s*vong\b",
    r"\bbi\s*(?:hong|chay|chap|ro\s*ri|khe|loi)\b",
    r"\bthay\s*(?:luoi|gioang|mach|bo\s*mach|motor|dong\s*co)\b",
    r"\bbao\s*hanh\b",
    r"\btranh\s*xa\b",
]

_V2_CONFLICT_GROUPS = [
    ({"sua", "hat"}, [r"\bham\s*sua\b", r"\btiet\s*trung\b", r"\bpha\s*sua\s*(?:cho\s*be|bot|cong\s*thuc)\b", r"\bdun\s*nuoc\s*pha\s*sua\b", r"\bhut\s*sua\b"]),
    ({"ham", "sua"}, [r"\bsua\s*hat\b", r"\bxay\s*sua\s*hat\b"]),
    ({"hut", "sua"}, [r"\bsua\s*hat\b", r"\bham\s*sua\b"]),
    ({"hut", "bui"}, [r"\bsua\s*hat\b", r"\bep\s*cham\b", r"\bnoi\s*chien\b"]),
    ({"ep", "cham"}, [r"\bsua\s*hat\b", r"\bnoi\s*chien\b", r"\bhut\s*bui\b"]),
    ({"noi", "chien"}, [r"\bsua\s*hat\b", r"\bep\s*cham\b", r"\bhut\s*bui\b"]),
]

def _v2_norm(s: str) -> str:
    s = _v2_ud.normalize("NFD", str(s or ""))
    s = "".join(ch for ch in s if _v2_ud.category(ch) != "Mn")
    s = s.replace("\u0111", "d").replace("\u0110", "D")
    return _v2_re.sub(r"[^a-z0-9\s]+", " ", s.lower()).strip()

def _v2_utf8_env() -> dict:
    env = dict(_v2_os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env

def _v2_parse_query(query: str) -> dict:
    q_clean = _v2_re.sub(r"\s+", " ", str(query or "")).strip()
    q_norm = _v2_norm(q_clean)
    raw_toks = [t for t in _v2_re.findall(r"[a-z0-9]+", q_norm) if len(t) >= 2]
    core = []
    for t in raw_toks:
        if t not in _V2_STOPWORDS and t not in core:
            core.append(t)
    if not core:
        core = list(dict.fromkeys(raw_toks))

    brand_tokens = [t for t in core if t not in _V2_CATEGORY_WORDS]
    cat_tokens = [t for t in core if t in _V2_CATEGORY_WORDS]
    specific_cat = [t for t in cat_tokens if t not in _V2_BROAD_CAT_WORDS]
    if not specific_cat:
        specific_cat = list(cat_tokens)

    brand_spaced = " ".join(brand_tokens).strip()
    brand_fused = "".join(brand_tokens).strip()
    cat_phrase = " ".join(cat_tokens[:4]).strip()
    spec_phrase = " ".join(specific_cat[:3]).strip()

    return {
        "q_clean": q_clean,
        "q_norm": q_norm,
        "core": core,
        "brand_tokens": brand_tokens,
        "brand_spaced": brand_spaced,
        "brand_fused": brand_fused,
        "cat_tokens": cat_tokens,
        "specific_cat": specific_cat,
        "cat_phrase": cat_phrase,
        "spec_phrase": spec_phrase,
    }

def _v2_score_candidate(plan: dict, title: str, author: str = "", allow_expand: bool = False) -> tuple:
    raw_t = str(title or "").strip()
    if not raw_t:
        return 0.0, "", "Caption/tiêu đề trống"

    t_norm = _v2_norm(raw_t)
    hay_norm = _v2_norm(f"{raw_t} {author}")
    hay_compact = _v2_re.sub(r"[^a-z0-9]", "", hay_norm)
    hay_words = set(_v2_re.findall(r"[a-z0-9]+", hay_norm))
    if not hay_compact:
        return 0.0, "", "Tiêu đề rỗng sau chuẩn hóa"

    for pat in _V2_NEGATIVE_PATTERNS:
        if _v2_re.search(pat, t_norm):
            return 0.0, "", "Loại video sửa lỗi/bóc phốt/tiêu cực"

    is_compilation = bool(_v2_re.search(r"\btop\s*\d+\b|\bso\s*sanh\s*\d+\b|\bso\s*sanh\s*cac\b", t_norm))

    brand_tokens = plan["brand_tokens"]
    brand_spaced = plan["brand_spaced"]
    brand_fused = plan["brand_fused"]
    cat_tokens = plan["cat_tokens"]
    spec_cat = plan["specific_cat"]
    core = plan["core"]

    spec_set = set(spec_cat)
    for req_set, bad_pats in _V2_CONFLICT_GROUPS:
        if req_set.issubset(spec_set):
            has_req = all((w in hay_words or (len(w) >= 3 and w in hay_compact)) for w in req_set)
            if not has_req and any(_v2_re.search(bp, t_norm) for bp in bad_pats):
                return 0.0, "", "Sai dòng sản phẩm cùng hãng"

    def _hit(tok: str) -> bool:
        return (tok in hay_words) or (len(tok) >= 4 and tok in hay_compact)

    brand_hit = False
    if brand_tokens:
        exact_fused = bool(brand_fused and len(brand_fused) >= 4 and brand_fused in hay_compact)
        exact_spaced = bool(brand_spaced and len(brand_spaced) >= 4 and brand_spaced in hay_norm)
        b_cnt = sum(1 for t in brand_tokens if _hit(t))
        non_digit_b = [t for t in brand_tokens if not any(c.isdigit() for c in t)]
        nd_ok = bool(non_digit_b and len(non_digit_b) < len(brand_tokens) and all(_hit(t) for t in non_digit_b))
        brand_hit = exact_fused or exact_spaced or (b_cnt == len(brand_tokens)) or (len(brand_tokens) >= 3 and b_cnt >= len(brand_tokens) - 1) or nd_ok

    spec_hits = sum(1 for t in spec_cat if (t in hay_words or (len(t) >= 3 and t in hay_compact)))
    cat_hits = sum(1 for t in cat_tokens if (t in hay_words or (len(t) >= 3 and t in hay_compact)))
    if not spec_cat:
        cat_ok = True
    elif len(spec_cat) == 1:
        cat_ok = spec_hits >= 1
    elif len(spec_cat) == 2:
        cat_ok = spec_hits >= 2
    else:
        cat_ok = spec_hits >= max(2, (len(spec_cat) * 2 + 2) // 3)

    core_hits = sum(1 for t in core if (t in hay_words or (len(t) >= 3 and t in hay_compact)))
    ratio_core = core_hits / max(1, len(core))

    if brand_tokens:
        if brand_hit and cat_ok:
            if is_compilation:
                return round(0.76 + 0.10 * ratio_core, 3), "exact", ""
            return round(min(1.0, 0.84 + 0.16 * ratio_core), 3), "exact", ""
        if brand_hit and not cat_ok:
            return 0.0, "", f"Khớp hãng '{brand_spaced}' nhưng lệch dòng SP ({spec_hits}/{len(spec_cat)} từ khóa loại SP)"
        if allow_expand and cat_ok and not is_compilation and len(spec_cat) >= 2:
            return round(0.55 + 0.12 * (cat_hits / max(1, len(cat_tokens))), 3), "expand", ""
        return 0.0, "", f"Không có tên hãng '{brand_spaced}'"

    if cat_ok and not is_compilation:
        return round(min(1.0, 0.78 + 0.22 * ratio_core), 3), "exact", ""
    return 0.0, "", "Không khớp đủ từ khóa sản phẩm"

def _v2_search_tikwm_fast(plan: dict, count: int = 18) -> list:
    out = []
    seen = set()
    hdrs = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.tikwm.com/",
    }
    q_try_list = [plan["q_clean"]]
    if plan["spec_phrase"] and plan["brand_fused"]:
        q2 = f"{plan['spec_phrase']} {plan['brand_fused']}"
        if q2.lower() != plan["q_clean"].lower():
            q_try_list.append(q2)

    for qv in q_try_list[:2]:
        try:
            r = _v2_req.post(
                "https://www.tikwm.com/api/feed/search",
                data={"keywords": qv, "count": str(count), "cursor": "0", "HD": "1"},
                headers=hdrs,
                timeout=6,
            )
            if r.status_code != 200 or "<html" in (r.text[:200] or "").lower():
                break
            vids = (((r.json() or {}).get("data") or {}).get("videos")) or []
            for v in vids:
                vid = str(v.get("video_id") or v.get("aweme_id") or "").strip()
                if not vid or vid in seen:
                    continue
                dur = float(v.get("duration") or 0)
                if dur > 0 and (dur < 5 or dur > 180):
                    continue
                title = str(v.get("title") or "").strip()
                uid = str(((v.get("author") or {}).get("unique_id")) or "tiktok").strip()
                nick = str(((v.get("author") or {}).get("nickname")) or uid).strip()
                play_url = str(v.get("hdplay") or v.get("play") or "").strip()
                seen.add(vid)
                out.append({
                    "url": f"https://www.tiktok.com/@{uid}/video/{vid}",
                    "title": title,
                    "author": nick,
                    "source": "tikwm_api",
                    "play": play_url,
                    "direct_mp4": play_url,
                    "duration": int(dur),
                })
        except Exception:
            break
    return out

def _v2_fetch_tiktok_oembed_fast(url: str) -> tuple:
    try:
        r = _v2_req.get(
            "https://www.tiktok.com/oembed",
            params={"url": url},
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0"},
            timeout=5,
        )
        if r.status_code == 200:
            jd = r.json() or {}
            return str(jd.get("title") or "").strip(), str(jd.get("author_name") or "").strip()
    except Exception:
        pass
    return "", ""

def _v2_search_tiktok_web_verified(plan: dict, max_urls: int = 12) -> list:
    q_list = []
    if plan["cat_phrase"] and plan["brand_spaced"]:
        q_list.append(f'site:tiktok.com "/video/" {plan["cat_phrase"]} {plan["brand_spaced"]}')
    q_list.append(f'site:tiktok.com "/video/" {plan["q_clean"]}')
    if plan["spec_phrase"] and plan["brand_fused"]:
        q_list.append(f'site:tiktok.com "/video/" {plan["spec_phrase"]} {plan["brand_fused"]}')

    hdrs = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.7",
    }
    raw_urls = []
    seen_ids = set()
    seed_pages = []
    for q_str in list(dict.fromkeys(q_list))[:2]:
        q_enc = _v2_up.quote_plus(q_str)
        for engine_u in (
            f"https://www.bing.com/search?q={q_enc}&count=20&mkt=vi-VN&setlang=vi",
            f"https://html.duckduckgo.com/html/?q={q_enc}&kl=vn-vi",
        ):
            try:
                r = _v2_req.get(engine_u, headers=hdrs, timeout=7)
                if r.status_code != 200:
                    continue
                html_txt = _v2_up.unquote(r.text or "")
                for m in _v2_re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/@[A-Za-z0-9._-]+/video/(\d{15,22})", html_txt):
                    vid = m.group(1)
                    if vid in seen_ids:
                        continue
                    seen_ids.add(vid)
                    vu = m.group(0).replace("://m.tiktok.com", "://www.tiktok.com").replace("http://", "https://")
                    raw_urls.append(vu)
                    if len(raw_urls) >= max_urls:
                        break
                for m2 in _v2_re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/(?:discover|tag)/[A-Za-z0-9._%-]+", html_txt):
                    sp = m2.group(0).replace("://m.tiktok.com", "://www.tiktok.com").split("?")[0].rstrip("/")
                    if sp not in seed_pages and len(seed_pages) < 3:
                        seed_pages.append(sp)
            except Exception:
                continue
            if len(raw_urls) >= max_urls:
                break
        if len(raw_urls) >= max_urls:
            break

    out = []
    for sp_url in seed_pages[:2]:
        try:
            r = _v2_req.get(sp_url, headers=hdrs, timeout=6)
            if r.status_code == 200 and "_extract_videos_from_tiktok_html" in globals():
                for ev in _extract_videos_from_tiktok_html(r.text):
                    m_id = _v2_re.search(r"/video/(\d{15,22})", ev.get("url", ""))
                    vid = m_id.group(1) if m_id else ""
                    if vid and vid not in seen_ids:
                        seen_ids.add(vid)
                        out.append({
                            "url": ev["url"],
                            "title": ev.get("title", ""),
                            "author": ev.get("author", ""),
                            "source": "tiktok_discover",
                        })
        except Exception:
            continue

    if raw_urls:
        with _v2_cf.ThreadPoolExecutor(max_workers=5) as ex:
            futs = {ex.submit(_v2_fetch_tiktok_oembed_fast, u): u for u in raw_urls[:10]}
            for fut in _v2_cf.as_completed(futs):
                u = futs[fut]
                try:
                    t_real, a_real = fut.result()
                except Exception:
                    t_real, a_real = "", ""
                if t_real:
                    out.append({
                        "url": u,
                        "title": t_real,
                        "author": a_real,
                        "source": "tiktok_oembed",
                    })
    return out

def _v2_search_youtube_utf8(plan: dict, max_items: int = 20) -> list:
    q_clean = plan["q_clean"]
    q_list = [f"{q_clean} shorts", q_clean]
    if plan["spec_phrase"] and plan["brand_spaced"]:
        q_alt = f"{plan['spec_phrase']} {plan['brand_spaced']} shorts"
        if q_alt.lower() not in [x.lower() for x in q_list]:
            q_list.append(q_alt)
    if plan["brand_fused"] and plan["brand_fused"] != plan["brand_spaced"] and plan["spec_phrase"]:
        q_list.append(f"{plan['spec_phrase']} {plan['brand_fused']} shorts")

    out = []
    seen = set()
    env_utf8 = _v2_utf8_env()

    def _run_one_yt(q_try: str) -> list:
        rows = []
        try:
            cmd = [
                _v2_sys.executable, "-m", "yt_dlp",
                "--flat-playlist", "--dump-single-json", "--no-warnings", "--quiet",
                f"ytsearch15:{q_try}",
            ]
            p_res = _v2_sub.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env_utf8,
                timeout=18,
            )
            if p_res.returncode == 0 and (p_res.stdout or "").strip():
                jd = _v2_json.loads(p_res.stdout)
                for e in (jd.get("entries") or []):
                    if not isinstance(e, dict):
                        continue
                    vid = str(e.get("id") or "").strip()
                    if not vid:
                        continue
                    dur = float(e.get("duration") or 0)
                    if dur > 0 and (dur < 5 or dur > 240):
                        continue
                    title = str(e.get("title") or "").strip()
                    author = str(e.get("uploader") or e.get("channel") or "").strip()
                    url = str(e.get("url") or e.get("webpage_url") or f"https://www.youtube.com/watch?v={vid}")
                    if not url.startswith("http"):
                        url = f"https://www.youtube.com/watch?v={vid}"
                    is_short = ("/shorts/" in url) or (0 < dur <= 70)
                    rows.append({
                        "vid": vid,
                        "url": url,
                        "title": title,
                        "author": author,
                        "duration": int(dur),
                        "is_short": is_short,
                        "source": "yt_shorts" if is_short else "youtube",
                    })
        except Exception:
            pass
        return rows

    with _v2_cf.ThreadPoolExecutor(max_workers=3) as ex:
        futs = [ex.submit(_run_one_yt, qt) for qt in list(dict.fromkeys(q_list))[:3]]
        for fut in _v2_cf.as_completed(futs):
            try:
                for row in fut.result():
                    vid = row["vid"]
                    if vid in seen:
                        continue
                    seen.add(vid)
                    out.append(row)
                    if len(out) >= max_items * 2:
                        break
            except Exception:
                continue
    return out

def _v2_search_product_videos(query: str, max_results: int = 8, auto_expand: bool = True) -> list:
    try:
        _LAST_SEARCH_ERRORS.clear()
        _LAST_REJECTED_CANDIDATES.clear()
    except Exception:
        pass

    plan = _v2_parse_query(query)
    target_n = max(int(max_results or 6), 4)

    raw_pool = []
    with _v2_cf.ThreadPoolExecutor(max_workers=3) as ex:
        f_tikwm = ex.submit(_v2_search_tikwm_fast, plan, max(16, target_n * 2))
        f_ttweb = ex.submit(_v2_search_tiktok_web_verified, plan, max(10, target_n + 4))
        f_yt    = ex.submit(_v2_search_youtube_utf8, plan, max(16, target_n * 2))
        for fut in (f_tikwm, f_ttweb, f_yt):
            try:
                raw_pool.extend(fut.result() or [])
            except Exception as ex_e:
                try:
                    _LAST_SEARCH_ERRORS.append(str(ex_e))
                except Exception:
                    pass

    exact_list = []
    expand_list = []
    seen_urls = set()

    for it in raw_pool:
        vu = str(it.get("url") or "").strip()
        if not vu or vu in seen_urls:
            continue
        seen_urls.add(vu)
        title = str(it.get("title") or "").strip()
        author = str(it.get("author") or "").strip()
        sc, tier, reason = _v2_score_candidate(plan, title, author, allow_expand=bool(auto_expand))
        if sc <= 0.0:
            try:
                if len(_LAST_REJECTED_CANDIDATES) < 25:
                    _LAST_REJECTED_CANDIDATES.append(
                        f"[LOẠI - {it.get('source', '')}] {reason} | {title[:85]} ({vu})"
                    )
            except Exception:
                pass
            continue

        dur = int(it.get("duration") or 0)
        is_tt = "tiktok.com" in vu.lower()
        is_short = is_tt or bool(it.get("is_short")) or (0 < dur <= 70)
        enriched = dict(it)
        enriched["title"] = (f"[Mở rộng] {title}" if tier == "expand" else title)[:160]
        enriched["score"] = sc
        enriched["match_tier"] = tier
        enriched["match_pct"] = int(round(sc * 100))
        enriched["match_score"] = int(round(sc * 100))
        enriched["relevance_pct"] = int(round(sc * 100))
        enriched["_score"] = round(sc * 10 + (1.5 if is_tt else 0.0) + (0.8 if is_short else 0.0), 3)

        if tier == "exact":
            exact_list.append(enriched)
        elif tier == "expand":
            expand_list.append(enriched)

    exact_list.sort(key=lambda x: (x.get("_score", 0), 1 if x.get("play") or x.get("direct_mp4") else 0), reverse=True)
    expand_list.sort(key=lambda x: x.get("_score", 0), reverse=True)

    # Khong bao gio tron video hang doi thu neu da co video khop chinh xac ten hang + loai SP!
    if exact_list:
        return exact_list[:max(target_n, 8)]
    if auto_expand and expand_list:
        return expand_list[:max(target_n, 6)]
    return []

_sh_prev_search = _v2_search_product_videos

# === SV3_STRICT_KEYWORD_VERTICAL_GATE_START ===
import concurrent.futures as _sv3_cf
import json as _sv3_json
import math as _sv3_math
import os as _sv3_os
import re as _sv3_re
import subprocess as _sv3_sub
import sys as _sv3_sys
import threading as _sv3_th
import time as _sv3_time
import unicodedata as _sv3_ud
import urllib.parse as _sv3_up
import requests as _sv3_req

_SV3_LOCK = _sv3_th.RLock()
_SV3_PLAN_CACHE: dict[str, dict] = {}
_SV3_GEMINI_DEAD_UNTIL: float = 0.0

_SV3_VN_DIAC_RE = _sv3_re.compile(
    r"[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]"
)

_SV3_STOPWORDS = {
    "cho", "danh", "cua", "va", "voi", "cac", "nhung", "mot", "cai", "chiec",
    "bo", "loai", "dong", "phien", "ban", "moi", "nhat", "chinh", "hang",
    "gia", "re", "tot", "sieu", "cao", "cap", "da", "nang", "thong", "minh",
    "review", "unbox", "dap", "hop", "mo", "test", "thu", "dung", "xem",
    "mua", "shopee", "tiktok", "shorts", "short", "video", "clip", "hot",
    "trend", "tu", "den", "tai", "nha", "cuc", "rat", "nhieu", "combo",
    "set", "chuan", "hay", "dep", "ngon", "qua", "nhe", "em", "nay", "la",
    "duoc", "nhanh", "gon", "tien", "loi", "ben", "chac", "khoe", "xin",
    "tuong", "thich", "lap", "gan", "san", "pham", "link", "sale", "deal",
    "kem", "tang", "bao", "hanh", "khong", "co", "du", "nhu", "the", "nao",
    "2024", "2025", "2026", "2027",
}

_SV3_GENERIC_WORDS = _SV3_STOPWORDS | {
    "ban", "phim", "bluetooth", "khong", "day", "wireless", "wifi", "nfc",
    "chuot", "tai", "nghe", "loa", "sac", "cu", "cap", "usb", "typec", "hdmi",
    "pin", "op", "lung", "bao", "da", "dan", "man", "hinh", "kinh", "cuong", "luc",
    "gia", "do", "but", "cam", "ung", "tui", "chong", "soc", "balo", "vi",
    "noi", "chien", "dau", "bep", "chao", "binh", "am", "quat", "den", "led", "rgb",
    "tu", "ke", "ghe", "giuong", "dem", "nem", "goi", "chan", "rem", "tham",
    "sua", "hat", "xay", "nau", "ep", "cham", "hap", "nuong", "say", "loc", "khi",
    "nuoc", "hut", "bui", "lau", "san", "giat", "may", "ve", "sinh", "tay", "long",
    "ui", "dun", "ham", "tiet", "trung", "pha", "bot", "vien", "loi", "coc",
    "mini", "dien", "inox", "thuy", "tinh", "nhua", "silicon", "vai", "cotton",
    "lua", "jean", "kaki", "len", "ni", "ngan", "dai", "mong", "diu",
    "sach", "thom", "diet", "khuan", "khu", "mui", "duong", "mun", "nam",
    "tham", "kho", "nhon", "nhay", "nhiet", "kem", "nang", "rua", "mat", "trang",
    "serum", "toner", "son", "phan", "body", "xit", "khoang", "toc", "xa", "tam",
    "ao", "quan", "vay", "dam", "giay", "dep", "xach", "mu", "non", "dong", "ho",
    "tra", "ca", "phe", "banh", "keo", "ngu", "an", "uong", "vitamin", "collagen",
    "bim", "ta", "khan", "uot", "choi", "sach", "vo", "xe", "oto", "hoi",
    "ket", "noi", "nen", "tich", "hop", "xoay", "gap", "trau", "mat", "on",
    "chong", "tham", "bui", "xuoc", "giot", "vang", "nhom", "thep", "kim", "go",
    "mau", "xanh", "hong", "bac", "xam", "tim", "size", "roi", "lien",
    "chuyen", "doi", "manh", "yeu", "hoc", "thiet", "chat", "lieu", "cong", "suat",
    "che", "sang", "phan", "giai", "khung", "vien", "khoa", "nam", "van",
    "ngoai", "troi", "du", "lich", "phong", "khach", "dinh", "be", "tre", "me",
    "bau", "sau", "nguoi", "lon", "nu", "unisex", "form", "rong", "nho",
    "han", "quoc", "nhat", "my", "duc", "uc", "phap", "thai", "lan", "dia", "nhap", "khau",
    "phu", "kien", "kieu", "dang", "trong", "suot", "nap", "than", "toc", "kiem",
    "mem", "muot", "min", "cang", "bong", "khang", "tao", "bot", "tinh", "nhe",
    "tang", "bien", "khoac", "gio", "dieu", "khien", "xa", "thit", "ca", "rau", "cu",
    "backlight", "backlit", "rechargeable", "detachable", "magnetic", "slim",
    "portable", "foldable", "ergonomic", "ultra", "thin", "silent", "quiet",
    "multi", "device", "touchpad", "trackpad", "laptop", "tablet", "computer", "pc",
    "type", "typec", "usb", "usbc", "pd", "gan", "qc", "adapter", "charger", "power",
    "cable", "wire", "wired", "wireless", "fast", "quick", "super", "smart", "universal",
    "original", "official", "genuine", "portable", "compact", "slim", "speed", "dual",
    "single", "triple", "port", "ports", "watt", "volt", "amp", "mah", "pin", "sac",
    "cap", "day", "dong", "cac", "dung", "thang", "nam", "ngay", "bao", "hanh", "doi",
    "tra", "moi", "zin", "hang", "chinh", "gia", "re", "tot", "dep", "ben", "xin",
    "vip", "hot", "new", "combo", "set", "full", "box", "kit", "pack", "size", "color",
    "black", "white", "silver", "grey", "gray", "blue", "red", "pink", "green", "gold",
    "gaming", "office", "silent", "quiet", "rgb", "led", "lcd", "hd", "fhd", "4k", "5g",
    "4g", "wifi", "bt", "nfc", "uv", "hepa", "inox", "titan", "titanium", "silicon",
    "silicone", "nano", "ion", "ceramic", "waterproof", "chong", "nuoc", "on", "rung",
    "sen", "ong", "sam", "yen", "sao", "gung", "toi", "chanh", "tao", "chia",
    "hanh", "nhan", "gao", "cafe", "tra", "thao", "moc", "duong", "thanh", "tui", "loc",
}

_SV3_DEMOGRAPHIC_TAIL = {
    "be", "tre", "em", "me", "bau", "sau", "sinh", "nguoi", "lon", "nam", "nu",
    "gai", "trai", "unisex", "van", "phong", "hoc", "gia", "dinh", "nha", "bep",
    "khach", "ngu", "da", "dau", "kho", "mun", "nhay", "cam", "moi", "loai", "tat", "ca",
    "o", "to", "oto", "xe", "hoi", "may", "tinh", "dien", "thoai", "du", "lich",
}

_SV3_VARIANT_MODIFIERS = {
    "pro", "max", "ultra", "plus", "air", "lite", "mini", "go", "fe", "se", "gt", "ti", "oled", "neo",
}

_SV3_PARENT_BRAND_OF = {
    "microsoft": {"surface"},
    "apple": {"iphone", "ipad", "macbook", "airpods", "imac"},
    "xiaomi": {"redmi", "poco"},
    "google": {"pixel"},
    "samsung": {"galaxy"},
    "galaxy": {"s22", "s23", "s24", "s25", "s26", "zfold", "zflip", "a54", "a55", "a56"},
}

_SV3_CONCEPT_GROUPS: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [
    ("washer_cleaner", ("tay long", "ve sinh long", "ve sinh may giat", "vien tay long", "bot tay long"),
     ("tay long", "ve sinh long", "ve sinh may giat", "long giat", "long may giat", "may giat")),
    ("keyboard", ("ban phim", "banphim", "keyboard", "type cover", "typecover"),
     ("ban phim", "banphim", "phim co", "phimco", "keyboard", "type cover", "typecover", "key board", "keycap", "keycaps", "sound test", "soundtest", "switch", "mach xuoi")),
    ("air_fryer", ("noi chien", "noichien", "air fryer", "airfryer"),
     ("noi chien", "noichien", "air fryer", "airfryer")),
    ("nut_milk", ("sua hat", "suahat", "may lam sua hat"),
     ("sua hat", "suahat")),
    ("sunscreen", ("kem chong nang", "chong nang", "sunscreen", "sunblock", "spf"),
     ("chong nang", "sunscreen", "sunblock", "spf")),
    ("cleanser", ("sua rua mat", "gel rua mat", "cleanser"),
     ("rua mat", "cleanser")),
    ("makeup_remover", ("nuoc tay trang", "dau tay trang", "tay trang", "micellar"),
     ("tay trang", "micellar")),
    ("serum", ("serum", "tinh chat"), ("serum", "tinh chat")),
    ("toner", ("toner", "nuoc hoa hong", "nuoc can bang"), ("toner", "hoa hong", "can bang")),
    ("moisturizer", ("kem duong", "gel duong", "duong am"), ("kem duong", "gel duong", "duong am")),
    ("lipstick", ("son moi", "son kem", "son thoi", "son bong", "son tint", "son"), ("son", "lipstick", "lip tint")),
    ("shampoo", ("dau goi", "goi xa", "shampoo"), ("dau goi", "goi xa", "shampoo")),
    ("body_wash", ("sua tam", "gel tam", "body wash"), ("sua tam", "gel tam", "body wash")),
    ("deodorant", ("lan khu mui", "lan nach", "xit khu mui"), ("khu mui", "lan nach")),
    ("mouse", ("chuot khong day", "chuot bluetooth", "chuot may tinh", "chuot gaming", "chuot"),
     ("chuot", "mouse")),
    ("earbuds", ("tai nghe", "tainghe", "earbuds", "headphone", "airpods"),
     ("tai nghe", "tainghe", "earbud", "headphone", "airpods", "tws")),
    ("speaker", ("loa bluetooth", "loa khong day", "loa mini", "loa"), ("loa", "speaker")),
    ("powerbank", ("sac du phong", "pin du phong", "powerbank"), ("du phong", "powerbank", "power bank")),
    ("charger", ("sac laptop", "sac macbook", "sac type c", "sac dien thoai", "cu sac", "bo sac", "cuc sac", "sac nhanh", "day sac", "cap sac", "adapter"),
     ("cu sac", "cuc sac", "bo sac", "sac nhanh", "sac gan", "sac type c", "sac typec", "sac usb c", "sac usbc",
      "day sac", "cap sac", "adapter", "charger", "sac 45w", "sac 65w", "sac 100w", "sac 140w", "sac zin",
      "sac chinh hang", "45w", "65w", "90w", "100w", "140w", "gan", "type c", "typec", "usb c", "usbc")),
    ("phone_case", ("op lung", "oplung", "bao da"), ("op lung", "oplung", "bao da", "case")),
    ("stylus", ("but cam ung", "stylus", "slim pen", "apple pencil"),
     ("but cam ung", "stylus", "slim pen", "apple pencil", "pencil")),
    ("vacuum", ("hut bui", "robot hut bui", "may hut bui"), ("hut bui", "vacuum")),
    ("air_purifier", ("loc khong khi", "may loc khi"), ("loc khong khi", "loc khi", "purifier")),
    ("blender", ("may xay", "may ep"), ("may xay", "may ep")),
    ("rice_cooker", ("noi com dien", "noi com"), ("noi com", "rice cooker")),
    ("kettle", ("am sieu toc", "am dun"), ("am sieu toc", "am dun")),
    ("thermos", ("binh giu nhiet", "ly giu nhiet", "coc giu nhiet"), ("giu nhiet", "thermos")),
    ("iron", ("ban ui", "ban la"), ("ban ui", "ban la")),
    ("washer", ("may giat",), ("may giat",)),
    ("fan", ("quat dien", "quat tich dien", "quat mini", "quat dung", "quat cam tay", "quat"), ("quat", "fan")),
    ("rc_car", ("xe dieu khien", "oto dieu khien", "sieu xe dieu khien", "xe rc", "rc car"), ("dieu khien", "xe rc", "rc car")),
    ("jacket", ("ao khoac", "ao gio", "jacket"), ("ao khoac", "ao gio", "jacket")),
    ("tea", ("tra dinh lang", "tra tam sen", "tra thao moc", "tra tui loc", "tra ngu ngon", "tra hoa", "tra"),
     ("tra", "dinh lang", "tam sen", "tim sen", "thao moc", "tui loc")),
    ("supplement", ("vien uong", "tinh chat", "thuc pham chuc nang", "omega", "dha"),
     ("vien uong", "tinh chat", "omega", "dha", "collagen", "vitamin")),
]

_SV3_ACCESSORY_CONCEPTS = {"keyboard", "phone_case", "stylus", "charger", "powerbank", "mouse"}

_SV3_MECH_KB_ACCENT_RE = _sv3_re.compile(r"\b(?:bàn\s+)?phím\s+cơ\b|\btrục\s+cơ\b|\bcơ\s+học\b", _sv3_re.I)
_SV3_MECH_KB_ASCII_RE = _sv3_re.compile(
    r"\b(?:mechanical|gasket|hotswap|hot\s*swap|keycaps?|cherry\s*mx|"
    r"blue\s*switch|red\s*switch|brown\s*switch|linear\s*switch|tactile\s*switch|silent\s*switch|"
    r"switch\s*co|aula|akko|keychron|leobog|xinmeng|monsgeek|dareu|"
    r"rk61|rk68|rk84|rk98|f75|f87|f99|f108|ek87|ek75|m75|hi75|"
    r"fl\s*esports|vgn|attack\s*shark|ajazz|rainy75|wobkey)\b",
    _sv3_re.I,
)
_SV3_REPAIR_BROKEN_RE = _sv3_re.compile(
    r"\b(?:bat\s+benh|bi\s+hong|hu\s+hong|liet\s+phim|khong\s+nhan\s+ban\s+phim|"
    r"sua\s+(?:ban\s+phim|phim|chua|loi|may)|thay\s+ban\s+phim|khac\s+phuc\s+loi|"
    r"loi\s+khong\s+go\s+duoc|khong\s+nong|thay\s+lay|sua\s+noi\s+com|boc\s+phot|lua\s+dao|dung\s+mua|that\s+vong|"
    r"teardown|disassembly|repair|not\s+working|stopped\s+working|broken\s+keyboard|fix\s+keyboard|how\s+to\s+fix)\b",
    _sv3_re.I,
)
_SV3_DEVICE_SPEC_AD_RE = _sv3_re.compile(
    r"\b(?:processor|intel\s+core|core\s+i[3579]|snapdragon|turbo\s+speed|copilot\+?\s*pc|"
    r"ram\s*\d+\s*gb|ssd\s*\d+\s*(?:gb|tb)|\d+th\s+gen(?:eration)?|\d+\s*\$|\$\s*\d{3,})\b",
    _sv3_re.I,
)
_SV3_UNIT_MODEL_RE = _sv3_re.compile(r"^\d+(?:ml|kg|g|gr|mg|cm|mm|m|mah|hz|khz|gb|tb|inch|in|lit|l|w|v|a|pcs|pc|spf)$")
_SV3_YEAR_RE = _sv3_re.compile(r"^20[2-3]\d$")
_SV3_FOREIGN_SCRIPT_RE = _sv3_re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af\u0e00-\u0e7f\u0400-\u04ff]")
_SV3_FOREIGN_SEA_RE = _sv3_re.compile(
    r"\b(?:murah|bisa|ongkir|keranjang\s+kuning|harga|berbaloi|grabe|mura\s+lang|budol|shopee\s+ph|lazada\s+ph|gratis\s+ongkir)\b",
    _sv3_re.I,
)
_SV3_VI_HINT_RE = _sv3_re.compile(
    r"[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]|"
    r"\b(?:cho|cua|va|voi|ban\s*phim|khong\s*day|noi\s*chien|sua\s*hat|may\s*giat|ve\s*sinh|tay\s*long|dung|mua|gia|review|sieu|mong|gon|chinh\s*hang|nhan|dat\s*hang)\b",
    _sv3_re.I,
)



_SV3_KNOWN_CAMEL = {
    "iphone", "ipad", "imac", "ipod", "macbook", "airpods", "airtag", "youtube",
    "tiktok", "oneplus", "thinkpad", "ideapad", "zenbook", "vivobook", "powerbank",
    "playstation", "gopro", "typec", "locknlock", "bioamicus", "sunhouse", "delonghi",
    "miband", "smartwatch", "typecover", "airfryer", "earbuds", "bluetooth", "wifi",
    "touchpad", "trackpad", "hotswap", "keycap", "keycaps",
}


def _sv3_split_camel(text: str) -> str:
    s = _sv3_nfc(text)
    def _fix_tok(m):
        tok = m.group(0)
        if tok.lower() in _SV3_KNOWN_CAMEL:
            return tok
        return _sv3_re.sub(
            r"([a-zàáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ])"
            r"([A-ZÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ])",
            r"\1 \2",
            tok,
        )
    return _sv3_re.sub(r"[^\s,;:/()|\"']+", _fix_tok, s)


def _sv3_nfc(text: str) -> str:
    return _sv3_ud.normalize("NFC", str(text or ""))


def _sv3_ascii(text: str) -> str:
    s = _sv3_nfc(text).replace("đ", "d").replace("Đ", "D")
    s = _sv3_ud.normalize("NFD", s)
    s = "".join(ch for ch in s if _sv3_ud.category(ch) != "Mn")
    return _sv3_re.sub(r"\s+", " ", s).strip().lower()


def _sv3_has_vn_diacritic(orig_word: str) -> bool:
    return bool(_SV3_VN_DIAC_RE.search(_sv3_nfc(orig_word).lower()))


def _sv3_tok_in_text(tok: str, hay_words: set[str], hay_compact: str, hay_norm: str, allow_compact: bool = True) -> bool:
    tl = tok.lower()
    if tl in hay_words:
        return True
    if _sv3_re.search(rf"\b{_sv3_re.escape(tl)}\b", hay_norm):
        return True
    if allow_compact and len(tl) >= 4 and tl in hay_compact:
        return True
    return False


def _sv3_get_gemini_key() -> str:
    try:
        _fn = globals().get("_ac_get_secret")
        if callable(_fn):
            k = str(_fn("GEMINI_API_KEY") or "").strip()
            if k:
                return k
    except Exception:
        pass
    try:
        return str(_sv3_os.environ.get("GEMINI_API_KEY") or _sv3_os.environ.get("GOOGLE_API_KEY") or "").strip()
    except Exception:
        return ""


def _sv3_gemini_parse_query(query: str) -> dict | None:
    global _SV3_GEMINI_DEAD_UNTIL
    if _sv3_time.time() < _SV3_GEMINI_DEAD_UNTIL:
        return None
    api_key = _sv3_get_gemini_key()
    if not api_key:
        return None
    prompt = (
        f'Phân tích tên sản phẩm Shopee sau: "{query}"\n'
        "Trích xuất JSON lọc video TikTok/YouTube Shorts CHÍNH XÁC sản phẩm:\n"
        "- `must_have_entities`: CHỈ tên hãng/dòng máy bắt buộc (chữ thường không dấu, vd [\"surface\"], [\"denkmit\"], [\"la\",\"roche\",\"posay\"]). KHÔNG đưa tính năng tiếng Việt.\n"
        "- `must_have_variants`: hậu tố dòng máy nếu có (pro, max, ultra, air, plus, mini, go).\n"
        "- `must_have_models`: mã model nếu user thực sự gõ (ejf351, f108, k380, 9, 15).\n"
        "- `optional_keywords`: tính năng/hãng mẹ để cộng điểm ưu tiên.\n"
        "- `product_synonyms`: các từ đồng nghĩa loại sản phẩm không dấu.\n"
        "- `search_queries_tiktok`: 4 cụm tìm ngắn gọn (3-5 từ).\n"
        "- `search_queries_yt`: 4 cụm tìm YouTube Shorts ngắn gọn (3-6 từ).\n"
        "Trả về duy nhất 1 JSON hợp lệ."
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 420, "responseMimeType": "application/json"},
    }
    for model in ("gemini-2.5-flash-lite", "gemini-2.5-flash"):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            r = _sv3_req.post(url, json=payload, timeout=6)
            if r.status_code == 429:
                _SV3_GEMINI_DEAD_UNTIL = _sv3_time.time() + 120.0
                return None
            if r.status_code != 200:
                continue
            jd = r.json() or {}
            parts = (((jd.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
            txt = "".join(str(pt.get("text") or "") for pt in parts).strip()
            m_j = _sv3_re.search(r"\{[\s\S]*\}", txt)
            if not m_j:
                continue
            return _sv3_json.loads(m_j.group(0))
        except Exception:
            continue
    return None



_SV3_HYPHEN_MODEL_RE = _sv3_re.compile(r"\b([a-z]{1,4})-([a-z0-9]*\d[a-z0-9]*)\b")
_SV3_MODEL_SUFFIX_RE = _sv3_re.compile(r"(?:vn|wt|bk|blk|wh|ivy|th|eu|us|jp|kr|gl|gr|sl|sv|bl|rd)$")


def _sv3_is_model_like_tok(t: str) -> bool:
    tl = str(t or "").strip().lower()
    if not tl or _SV3_YEAR_RE.match(tl) or _SV3_UNIT_MODEL_RE.match(tl):
        return False
    return any(c.isalpha() for c in tl) and any(c.isdigit() for c in tl)


def _sv3_extract_hyphen_models(q_norm: str) -> tuple[set[str], list[str]]:
    prefixes: set[str] = set()
    models: list[str] = []
    for m in _SV3_HYPHEN_MODEL_RE.finditer(q_norm or ""):
        pfx, rest = m.group(1), m.group(2)
        fused = pfx + rest
        prefixes.add(pfx)
        if fused not in models:
            models.append(fused)
    return prefixes, models


_SV3_ACCESSORY_CONCEPTS = {"phone_case", "charger", "powerbank", "stylus", "washer_cleaner"}
_SV3_CONFLICT_ACCESSORY_RE = _sv3_re.compile(
    r"\b(?:op\s+lung|bao\s+da|lot\s+chuot|mouse\s*pad|pad\s+chuot|tui\s+dung|tui\s+chong\s+soc|"
    r"cu\s+sac|cuc\s+sac|day\s+sac|cap\s+sac|clickpad|smartwatch|monitor|man\s+hinh)\b",
    _sv3_re.I,
)


def _sv3_exact_model_allows_no_concept(plan: dict, hay_words: set, hay_compact: str, hay_norm: str) -> bool:
    c_name = str(plan.get("concept_name") or "").strip()
    if not c_name or c_name in _SV3_ACCESSORY_CONCEPTS:
        return False
    req_brands = plan.get("req_brands") or []
    req_models = plan.get("req_models") or []
    req_variants = plan.get("req_variants") or []
    if not req_brands or not req_models:
        return False
    if not any(len(m) >= 3 and any(c.isalpha() for c in m) and any(c.isdigit() for c in m) for m in req_models):
        return False
    q_norm = _sv3_ascii(plan.get("q_clean") or "")
    m_cho = _sv3_re.search(r"\b(?:dung\s+cho|danh\s+cho|tuong\s+thich(?:\s+voi)?|cho)\b", q_norm)
    if m_cho:
        head_before_cho = set(_sv3_re.findall(r"[a-z0-9]+", q_norm[:m_cho.start()]))
        if not any(b in head_before_cho for b in req_brands):
            return False
    if _SV3_CONFLICT_ACCESSORY_RE.search(hay_norm):
        return False
    if c_name == "mouse" and _sv3_re.search(r"\b(?:laptop|notebook|ban\s+phim|keyboard)\b", hay_norm):
        return False
    for b in req_brands:
        if not _sv3_tok_in_text(b, hay_words, hay_compact, hay_norm, allow_compact=True):
            return False
    for md in req_models:
        md_vars = _sv3_model_variants(md)
        if not any(_sv3_model_match_strict(mv, hay_norm, hay_compact) for mv in md_vars):
            return False
    for v in req_variants:
        if not _sv3_variant_match_with_models(v, req_models, hay_norm):
            return False
    return True


def _sv3_variant_match_with_models(v: str, req_models: list[str], hay_norm: str) -> bool:
    vl = str(v or "").strip().lower()
    if not vl:
        return True
    if _sv3_re.search(rf"\b{_sv3_re.escape(vl)}\b", hay_norm):
        return True
    _mod_opt = r"(?:pro|max|ultra|plus|air|lite|mini|se|fe)?"
    for md in (req_models or []):
        ml = str(md or "").strip().lower()
        if ml and _sv3_re.search(
            rf"{_sv3_re.escape(ml)}[\s\-_]*{_mod_opt}[\s\-_]*{_sv3_re.escape(vl)}(?:$|[^a-z]|pro|max|ultra|plus|air|lite|mini|se|fe)",
            hay_norm,
        ):
            return True
    return False


def _sv3_model_match_strict(mv: str, hay_norm: str, hay_compact: str) -> bool:
    ml = str(mv or "").strip().lower()
    if not ml:
        return False
    pre_norm = r"(?:^|[^0-9])" if ml[0].isdigit() else r"(?:^|[^a-z0-9])"
    suf_norm = r"(?![0-9]|-\d)(?:[^0-9]|$)" if ml[-1].isdigit() else r"(?:[^a-z0-9]|$)"
    if _sv3_re.search(pre_norm + _sv3_re.escape(ml) + suf_norm, hay_norm):
        return True
    if len(ml) >= 3 and any(c.isalpha() for c in ml) and any(c.isdigit() for c in ml):
        c_pre = r"(?:^|[^0-9])"
        c_suf = r"(?:[^0-9]|$)" if ml[-1].isdigit() else ""
        if _sv3_re.search(c_pre + _sv3_re.escape(ml) + c_suf, hay_compact):
            if ml[-1].isdigit() and _sv3_re.search(_sv3_re.escape(ml) + r"-\d", hay_norm):
                if not _sv3_re.search(r"(?:^|[^0-9])" + _sv3_re.escape(ml) + r"(?![0-9]|-\d)", hay_norm):
                    return False
            return True
    return False

def _sv3_model_variants(md: str) -> list[str]:
    out = [md]
    core = _SV3_MODEL_SUFFIX_RE.sub("", md)
    if core != md and len(core) >= 4 and any(c.isdigit() for c in core):
        out.append(core)
    for item in list(out):
        m_strip = _sv3_re.match(r"^[a-z]{1,3}(\d+[a-z0-9]+)$", item)
        if m_strip and len(m_strip.group(1)) >= 4 and any(c.isalpha() for c in m_strip.group(1)):
            if m_strip.group(1) not in out:
                out.append(m_strip.group(1))
    return out


def _sv3_extract_model_codes(tokens: list[str], target_tokens: list[str]) -> list[str]:
    models: list[str] = []
    for i, t in enumerate(tokens):
        if _SV3_YEAR_RE.match(t) or _SV3_UNIT_MODEL_RE.match(t):
            continue
        has_alpha = any(ch.isalpha() for ch in t)
        has_digit = any(ch.isdigit() for ch in t)
        if has_alpha and has_digit and len(t) >= 3:
            if t not in models:
                models.append(t)
        elif t.isdigit() and 1 <= len(t) <= 3 and (t in target_tokens or (i > 0 and tokens[i - 1] not in _SV3_GENERIC_WORDS)):
            if t not in models:
                models.append(t)
    return models


def _sv3_build_plan(query: str, use_gemini: bool = True) -> dict:
    q_clean = _sv3_re.sub(r"\s+", " ", _sv3_split_camel(query)).strip()
    cache_k = f"v49|{int(bool(use_gemini))}|{q_clean.lower()}"
    with _SV3_LOCK:
        if cache_k in _SV3_PLAN_CACHE:
            return dict(_SV3_PLAN_CACHE[cache_k])

    q_low_acc = q_clean.lower()
    q_norm = _sv3_ascii(q_clean)
    all_tokens = _sv3_re.findall(r"[a-z0-9]+", q_norm)

    orig_words = _sv3_re.findall(r"[^\s,;:/()|\"']+", q_clean)
    orig_has_diac: dict[str, bool] = {}
    for ow in orig_words:
        ak_sub = _sv3_re.findall(r"[a-z0-9]+", _sv3_ascii(ow))
        if len(ak_sub) == 1:
            t_k = ak_sub[0]
            if _sv3_has_vn_diacritic(ow):
                orig_has_diac[t_k] = True
            else:
                orig_has_diac.setdefault(t_k, False)

    split_m = _sv3_re.search(
        r"\b(?:danh\s+cho|dung\s+cho|lap\s+cho|gan\s+cho|op\s+cho|phu\s+kien\s+cho|tuong\s+thich|cho)\b",
        q_norm,
    )
    head_norm = q_norm[: split_m.start()].strip() if split_m else q_norm
    tail_norm = q_norm[split_m.end() :].strip() if split_m else ""
    tail_raw_tokens = [t for t in _sv3_re.findall(r"[a-z0-9]+", tail_norm) if t not in _SV3_STOPWORDS]
    tail_entities = [t for t in tail_raw_tokens if t not in _SV3_DEMOGRAPHIC_TAIL]
    if not any((t not in _SV3_GENERIC_WORDS and not orig_has_diac.get(t, False) and t not in _SV3_VARIANT_MODIFIERS) for t in tail_entities):
        tail_entities = []

    _head_for_concept = _SV3_HYPHEN_MODEL_RE.sub(r"\1\2", head_norm)
    _q_for_concept = _SV3_HYPHEN_MODEL_RE.sub(r"\1\2", q_norm)
    concept_name = ""
    concept_syns: list[str] = []
    for c_name, triggers, syns in _SV3_CONCEPT_GROUPS:
        if any(_sv3_re.search(rf"\b{_sv3_re.escape(tr)}\b", _head_for_concept) for tr in triggers):
            concept_name = c_name
            concept_syns = list(syns)
            break
    if not concept_name:
        for c_name, triggers, syns in _SV3_CONCEPT_GROUPS:
            if any(_sv3_re.search(rf"\b{_sv3_re.escape(tr)}\b", _q_for_concept) for tr in triggers):
                concept_name = c_name
                concept_syns = list(syns)
                break

    hyphen_prefixes, hyphen_models = _sv3_extract_hyphen_models(q_norm)
    model_tokens = _sv3_extract_model_codes(all_tokens, tail_entities)
    for _hm in hyphen_models:
        if _hm not in model_tokens:
            model_tokens.append(_hm)
    if hyphen_models:
        model_tokens = [m for m in model_tokens if not any(hm != m and hm.endswith(m) for hm in hyphen_models)]

    head_tokens = [t for t in _sv3_re.findall(r"[a-z0-9]+", head_norm) if t not in _SV3_STOPWORDS]
    head_brands = [
        t for t in head_tokens
        if t not in _SV3_GENERIC_WORDS
        and not orig_has_diac.get(t, False)
        and t not in _SV3_VARIANT_MODIFIERS
        and t not in model_tokens
        and t not in hyphen_prefixes
        and not _sv3_is_model_like_tok(t)
        and not _SV3_UNIT_MODEL_RE.match(t)
        and not t.isdigit()
        and len(t) >= 2
    ]
    tail_brands = [
        t for t in tail_entities
        if t not in _SV3_VARIANT_MODIFIERS
        and t not in model_tokens
        and t not in hyphen_prefixes
        and not _sv3_is_model_like_tok(t)
        and not _SV3_UNIT_MODEL_RE.match(t)
        and not t.isdigit()
        and not orig_has_diac.get(t, False)
        and (t not in _SV3_GENERIC_WORDS or t in _SV3_PARENT_BRAND_OF)
    ]

    brand_all = list(dict.fromkeys(tail_brands + head_brands))
    optional_brands: list[str] = []
    req_brands: list[str] = []
    brand_set = set(brand_all) | set(model_tokens)
    for b in brand_all:
        children = _SV3_PARENT_BRAND_OF.get(b)
        if children and (children & brand_set):
            optional_brands.append(b)
        else:
            req_brands.append(b)
    if not req_brands and optional_brands:
        req_brands = list(optional_brands)
        optional_brands = []

    req_variants: list[str] = []
    if tail_entities:
        for t in tail_entities:
            if t in _SV3_VARIANT_MODIFIERS and t not in req_variants:
                req_variants.append(t)
    for i, t in enumerate(all_tokens):
        if t in _SV3_VARIANT_MODIFIERS and t not in req_variants:
            prev_t = all_tokens[i - 1] if i > 0 else ""
            if prev_t and (prev_t in brand_set or prev_t in model_tokens or prev_t in req_variants):
                req_variants.append(t)

    ai_tt_qs: list[str] = []
    ai_yt_qs: list[str] = []
    optional_kw: list[str] = []
    parser_mode = "rule_v42"

    if use_gemini:
        ai_obj = _sv3_gemini_parse_query(q_clean)
        if isinstance(ai_obj, dict):
            parser_mode = "gemini_v42"
            ai_ents = []
            for x in (ai_obj.get("must_have_entities") or []):
                ax = _sv3_ascii(str(x))
                for tok in _sv3_re.findall(r"[a-z0-9]+", ax):
                    if tok in all_tokens and tok not in _SV3_GENERIC_WORDS and tok not in _SV3_VARIANT_MODIFIERS and tok not in hyphen_prefixes and not _sv3_is_model_like_tok(tok) and not _SV3_UNIT_MODEL_RE.match(tok) and not tok.isdigit() and not orig_has_diac.get(tok, False) and len(tok) >= 2:
                        if tok not in ai_ents:
                            ai_ents.append(tok)
            if ai_ents:
                ai_set = set(ai_ents)
                req_brands = [b for b in ai_ents if not (_SV3_PARENT_BRAND_OF.get(b, set()) & ai_set)]
                optional_brands = [b for b in ai_ents if b not in req_brands]
                if not req_brands:
                    req_brands = list(ai_ents)
                    optional_brands = []
            ai_vars = []
            for x in (ai_obj.get("must_have_variants") or []):
                tok = _sv3_ascii(str(x))
                if tok in _SV3_VARIANT_MODIFIERS and tok in all_tokens and tok not in ai_vars:
                    ai_vars.append(tok)
            if ai_vars or (ai_ents and not tail_entities):
                req_variants = ai_vars
            ai_mods = []
            for x in (ai_obj.get("must_have_models") or []):
                tok = _sv3_re.sub(r"[^a-z0-9]", "", _sv3_ascii(str(x)))
                if tok and tok in all_tokens and not _SV3_YEAR_RE.match(tok) and not _SV3_UNIT_MODEL_RE.match(tok):
                    if tok not in ai_mods:
                        ai_mods.append(tok)
            if ai_mods:
                model_tokens = list(dict.fromkeys(ai_mods))
            for x in (ai_obj.get("product_synonyms") or []):
                sx = _sv3_ascii(str(x)).strip()
                if len(sx) >= 4 and sx not in concept_syns:
                    concept_syns.append(sx)
            for x in (ai_obj.get("optional_keywords") or []):
                ox = _sv3_ascii(str(x)).strip()
                if len(ox) >= 2 and ox not in optional_kw:
                    optional_kw.append(ox)
            ai_tt_qs = [_sv3_re.sub(r"\s+", " ", str(q)).strip() for q in (ai_obj.get("search_queries_tiktok") or []) if len(str(q).strip()) >= 4]
            ai_yt_qs = [_sv3_re.sub(r"\s+", " ", str(q)).strip() for q in (ai_obj.get("search_queries_yt") or []) if len(str(q).strip()) >= 4]

    fused_keys: list[str] = []
    if req_brands and req_variants:
        fused_keys.append("".join(req_brands + req_variants))
        fused_keys.append(req_brands[-1] + req_variants[0])
    if len(req_brands) >= 2:
        fused_keys.append("".join(req_brands))
    if model_tokens and req_variants:
        fused_keys.append(model_tokens[-1] + req_variants[0])
    fused_keys = list(dict.fromkeys([fk for fk in fused_keys if len(fk) >= 5]))

    core_tokens = list(dict.fromkeys([t for t in all_tokens if t not in _SV3_STOPWORDS and len(t) >= 2]))

    block_mech_kb = False
    if concept_name == "keyboard":
        user_wants_mech = bool(_SV3_MECH_KB_ACCENT_RE.search(q_low_acc) or _SV3_MECH_KB_ASCII_RE.search(q_norm))
        if not user_wants_mech:
            block_mech_kb = True

    if tail_entities:
        ent_short_words = [t for t in tail_entities if t not in optional_brands and not orig_has_diac.get(t, False)]
        short_entity_str = " ".join(ent_short_words or req_brands + req_variants).strip()
        full_entity_str = " ".join(optional_brands[:1] + (ent_short_words or req_brands + req_variants)).strip()
    else:
        short_entity_str = " ".join(req_brands + model_tokens + req_variants).strip()
        full_entity_str = " ".join(optional_brands[:1] + req_brands + model_tokens + req_variants).strip()

    label_map = {
        "washer_cleaner": "tẩy lồng máy giặt",
        "keyboard": "bàn phím",
        "air_fryer": "nồi chiên không dầu",
        "nut_milk": "sữa hạt",
        "sunscreen": "kem chống nắng",
        "cleanser": "sữa rửa mặt",
        "makeup_remover": "nước tẩy trang",
        "serum": "serum",
        "toner": "toner",
        "moisturizer": "kem dưỡng ẩm",
        "lipstick": "son môi",
        "shampoo": "dầu gội",
        "body_wash": "sữa tắm",
        "deodorant": "lăn khử mùi",
        "mouse": "chuột không dây",
        "earbuds": "tai nghe",
        "speaker": "loa bluetooth",
        "powerbank": "sạc dự phòng",
        "charger": "củ sạc nhanh",
        "phone_case": "ốp lưng",
        "stylus": "bút cảm ứng",
        "vacuum": "máy hút bụi",
        "air_purifier": "máy lọc không khí",
        "blender": "máy xay",
        "rice_cooker": "nồi cơm điện",
        "kettle": "ấm siêu tốc",
        "thermos": "bình giữ nhiệt",
        "iron": "bàn ủi",
        "washer": "máy giặt",
        "fan": "quạt mini",
        "rc_car": "xe điều khiển",
        "jacket": "áo khoác",
        "tea": "trà",
        "supplement": "viên uống",
    }
    if concept_name in label_map:
        prod_label = label_map[concept_name]
    elif concept_syns:
        prod_label = concept_syns[0]
    else:
        prod_label = " ".join([
            ow for ow in orig_words[:5]
            if _sv3_ascii(ow) not in req_brands and _sv3_ascii(ow) not in optional_brands and _sv3_ascii(ow) not in model_tokens and _sv3_ascii(ow) not in _SV3_VARIANT_MODIFIERS
        ][:3]).strip() or " ".join([t for t in head_tokens if t not in req_brands and t not in model_tokens][:3])

    tt_candidates: list[str] = []
    if len(q_clean.split()) <= 5:
        tt_candidates.append(q_clean)
        _q_no_sfx = _sv3_re.sub(r"(?i)(vn|wt|bk|blk|wh|ivy)$", "", q_clean).strip()
        if _q_no_sfx and _q_no_sfx != q_clean and len(_q_no_sfx) >= 6:
            tt_candidates.append(_q_no_sfx)
    if short_entity_str:
        tt_candidates.append(f"{prod_label} {short_entity_str}".strip())
        if concept_name == "keyboard" and "surface" in req_brands:
            tt_candidates.append(f"type cover {short_entity_str}".strip())
        if "bluetooth" in all_tokens and concept_name == "keyboard":
            tt_candidates.append(f"{prod_label} bluetooth {short_entity_str}".strip())
        tt_candidates.append(f"review {prod_label} {short_entity_str}".strip())
        if model_tokens and full_entity_str:
            tt_candidates.append(f"{full_entity_str} review".strip())
            tt_candidates.append(f"{short_entity_str} review".strip())
        if full_entity_str and full_entity_str != short_entity_str:
            tt_candidates.append(f"{prod_label} {full_entity_str}".strip())
    tt_candidates.extend(ai_tt_qs)
    tt_candidates.append(q_clean)

    tt_queries: list[str] = []
    for qc in tt_candidates:
        qc = _sv3_re.sub(r"\s+", " ", qc).strip()
        if qc and len(qc) >= 4 and qc.lower() not in [x.lower() for x in tt_queries]:
            tt_queries.append(qc)

    yt_candidates: list[str] = []
    if len(q_clean.split()) <= 5:
        yt_candidates.append(f"{q_clean} shorts")
        yt_candidates.append(f"review {q_clean}")
    if short_entity_str:
        yt_candidates.append(f"{prod_label} {short_entity_str} shorts".strip())
        if concept_name == "keyboard":
            yt_candidates.append(f"{short_entity_str} keyboard shorts".strip())
            if "surface" in req_brands:
                yt_candidates.append(f"type cover {short_entity_str} shorts".strip())
        yt_candidates.append(f"{prod_label} {full_entity_str} shorts".strip())
        yt_candidates.append(f"{short_entity_str} {prod_label}".strip())
    yt_candidates.extend(ai_yt_qs)
    yt_candidates.append(f"{q_clean} shorts")

    yt_queries: list[str] = []
    for yc in yt_candidates:
        yc = _sv3_re.sub(r"\s+", " ", yc).strip()
        if yc and len(yc) >= 5 and yc.lower() not in [x.lower() for x in yt_queries]:
            yt_queries.append(yc)

    discover_slugs: list[str] = []
    for s_src in (f"{_sv3_ascii(prod_label)} {short_entity_str}".strip(), q_norm):
        sl = _sv3_re.sub(r"[^a-z0-9]+", "-", s_src).strip("-")
        if sl and len(sl) >= 6 and sl not in discover_slugs:
            discover_slugs.append(sl)

    # === V46_COMPAT_BRAND_PRUNER ===
    def _v46_add_opt(tok: str):
        if isinstance(optional_brands, set):
            optional_brands.add(tok)
        elif isinstance(optional_brands, list) and tok not in optional_brands:
            optional_brands.append(tok)

    def _v46_is_non_model_number(tok: str) -> bool:
        if not str(tok).isdigit():
            return False
        _ms = list(_sv3_re.finditer(rf"\b{_sv3_re.escape(tok)}\b", q_norm))
        if not _ms:
            return False
        _u_after = (
            r"(?:thang|nam|ngay|gio|phut|giay|doi|trong|vien|goi|cai|chiec|mieng|tam|bo|hop|tui|chai|lo|"
            r"cuon|thanh|bong|tang|lop|chuc|muc|cap|do|lit|l|ml|kg|g|gr|mg|cm|mm|m|inch|w|v|a|hz|mah|gb|tb|"
            r"k|tuoi|nguoi|mon|vi|mau|cong|dau|chieu|canh|luoi|toc|che)"
        )
        _u_before = r"(?:bao\s+hanh|bh|doi|trong|combo|set|hop|tui|goi|tang|giam|mua|chi|duoi|tren|co|gom|den|tu|loai)"
        for _m in _ms:
            _bef = q_norm[:_m.start()].rstrip()
            _aft = q_norm[_m.end():].lstrip()
            if not (_sv3_re.match(rf"^{_u_after}\b", _aft) or _sv3_re.search(rf"\b{_u_before}$", _bef)):
                return False
        return True

    model_tokens = [m for m in model_tokens if not _v46_is_non_model_number(m)]

    _v46_orig_brands = list(req_brands)
    req_brands = [
        b for b in req_brands
        if b not in _SV3_GENERIC_WORDS
        and not _SV3_UNIT_MODEL_RE.match(b)
        and not b.isdigit()
        and len(b) >= 2
    ]
    _v46_compat_m = _sv3_re.search(
        r"\b(?:dung\s+cho|danh\s+cho|tuong\s+thich(?:\s+voi)?|phu\s+hop(?:\s+voi)?|cho\s+cac\s+dong|cho\s+may|cho)\b",
        q_norm,
    )
    if _v46_compat_m and req_brands:
        _v46_head_words = set(_sv3_re.findall(r"[a-z0-9]+", q_norm[:_v46_compat_m.start()]))
        _v46_head_brands = [b for b in req_brands if b in _v46_head_words]
        _v46_tail_only = [b for b in req_brands if b not in _v46_head_words]
        if _v46_head_brands:
            req_brands = _v46_head_brands[:2]
            for _tb in _v46_tail_only:
                _v46_add_opt(_tb)
        elif len(req_brands) >= 3:
            for _tb in req_brands:
                _v46_add_opt(_tb)
            req_brands = []
    elif len(req_brands) > 2:
        for _tb in req_brands[2:]:
            _v46_add_opt(_tb)
        req_brands = req_brands[:2]

    if concept_name == "charger" and "laptop" in q_norm:
        prod_label = "cục sạc laptop"

    if (req_brands != _v46_orig_brands or _v46_compat_m or concept_name == "charger") and not model_tokens:
        _v46_bstr = " ".join(req_brands).strip()
        _v46_spec = "type C" if any(k in q_norm for k in ("type c", "type-c", "usb c", "usb-c")) else ""
        _v46_watt_m = _sv3_re.findall(r"\b\d{2,3}w\b", q_norm)
        _v46_watt = _v46_watt_m[-1].upper() if _v46_watt_m else ""
        _v46_core = _sv3_re.sub(r"\s+", " ", f"{prod_label} {_v46_bstr} {_v46_spec} {_v46_watt}".strip())
        _v46_short = _sv3_re.sub(r"\s+", " ", f"{prod_label} {_v46_bstr}".strip())
        _v46_en_cat = "laptop charger" if (concept_name == "charger" and "laptop" in q_norm) else ("charger" if concept_name == "charger" else "")
        _v46_tt = []
        if concept_name == "charger":
            _v46_cands_tt = (
                f"củ sạc {_v46_bstr} {_v46_spec} {_v46_watt}".strip(),
                f"cục sạc laptop {_v46_bstr} {_v46_spec} {_v46_watt}".strip() if "laptop" in q_norm else f"cục sạc {_v46_bstr} {_v46_spec} {_v46_watt}".strip(),
                f"bộ sạc {_v46_bstr} {_v46_watt} {_v46_spec}".strip(),
                f"sạc nhanh {_v46_bstr} {_v46_watt} {_v46_spec}".strip(),
                f"{_v46_bstr} {_v46_watt} {_v46_spec} {_v46_en_cat}".strip(),
            )
            _v46_cands_yt = (
                f"củ sạc {_v46_bstr} {_v46_watt} {_v46_spec} shorts".strip(),
                f"cục sạc laptop {_v46_bstr} {_v46_watt} shorts".strip() if "laptop" in q_norm else f"cục sạc {_v46_bstr} {_v46_watt} shorts".strip(),
                f"{_v46_bstr} {_v46_watt} {_v46_spec} {_v46_en_cat} shorts".strip(),
                f"review củ sạc {_v46_bstr} {_v46_watt}".strip(),
            )
        else:
            _v46_cands_tt = (
                _v46_core,
                _v46_short,
                f"review {_v46_short}".strip(),
                f"{_v46_short} {_v46_spec}".strip() if _v46_spec else "",
            )
            _v46_cands_yt = (
                f"{_v46_core} shorts".strip(),
                f"{_v46_short} shorts".strip(),
                f"review {_v46_short}".strip(),
            )
        for _qc in _v46_cands_tt:
            _qc = _sv3_re.sub(r"\s+", " ", _qc).strip()
            if _qc and len(_qc) >= 4 and _qc.lower() not in [x.lower() for x in _v46_tt]:
                _v46_tt.append(_qc)
        _v46_yt = []
        for _yc in _v46_cands_yt:
            _yc = _sv3_re.sub(r"\s+", " ", _yc).strip()
            if _yc and len(_yc) >= 5 and _yc.lower() not in [x.lower() for x in _v46_yt]:
                _v46_yt.append(_yc)
        if _v46_tt:
            tt_queries = _v46_tt[:5]
            discover_slugs = [
                _sv3_re.sub(r"[^a-z0-9]+", "-", _sv3_ascii(x)).strip("-")
                for x in _v46_tt[:2]
                if len(_sv3_re.sub(r"[^a-z0-9]+", "-", _sv3_ascii(x)).strip("-")) >= 6
            ]
        if _v46_yt:
            yt_queries = _v46_yt[:4]

    # KHOA CUNG MODEL TRONG MOI TRUY VAN: neu san pham co ma model (vd RC-5DR1UVN), KHONG BAO GIO tim tach rieng ten hang!
    if model_tokens:
        orig_model_strs: list[str] = []
        for ow in orig_words:
            ow_clean = ow.strip("()[]{}.,;:")
            ow_comp = _sv3_re.sub(r"[^a-z0-9]", "", _sv3_ascii(ow_clean))
            if any(ow_comp == md or (len(md) >= 5 and md in ow_comp) for md in model_tokens):
                ow_disp = _sv3_re.sub(r"\([^)]*\)$", "", ow_clean).strip()
                if ow_disp and ow_disp.lower() not in [x.lower() for x in orig_model_strs]:
                    orig_model_strs.append(ow_disp)
        if not orig_model_strs:
            orig_model_strs = list(model_tokens)

        brand_disp = " ".join(req_brands).strip()
        locked_tt: list[str] = []
        locked_yt: list[str] = []
        _en_cat_hint = {
            "mouse": "mouse", "keyboard": "keyboard", "earbuds": "earbuds",
            "speaker": "speaker", "rice_cooker": "rice cooker", "air_fryer": "air fryer",
            "vacuum": "vacuum", "blender": "blender", "charger": "charger",
            "powerbank": "powerbank", "fan": "fan", "stylus": "stylus",
        }.get(concept_name, "")
        _short_lbl = prod_label.split()[0] if (prod_label and concept_name in ("mouse", "speaker", "fan", "tea")) else prod_label
        for om in orig_model_strs[:2]:
            om_no_sfx = _SV3_MODEL_SUFFIX_RE.sub("", om.lower())
            om_short = om[:len(om_no_sfx)] if (om_no_sfx != om.lower() and len(om_no_sfx) >= 5 and any(c.isdigit() for c in om_no_sfx)) else ""
            _om_pos = q_norm.find(_sv3_ascii(om))
            _pre_vars = [v for v in (req_variants or []) if 0 <= q_norm.find(v) < _om_pos]
            _post_vars = [v for v in (req_variants or []) if v not in _pre_vars]
            _pre_v_s = " ".join(_pre_vars).strip()
            _post_v_s = " ".join(_post_vars).strip()
            pair_full = _sv3_re.sub(r"\s+", " ", f"{brand_disp} {_pre_v_s} {om} {_post_v_s}".strip())
            pair_short = _sv3_re.sub(r"\s+", " ", f"{brand_disp} {_pre_v_s} {om_short} {_post_v_s}".strip()) if om_short else ""
            _is_long_specific_model = (len(_sv3_re.sub(r"[^a-z0-9]", "", om)) >= 5) or (
                bool(req_variants) and bool(brand_disp) and concept_name not in _SV3_ACCESSORY_CONCEPTS
                and not _sv3_re.search(r"\b(?:dung\s+cho|danh\s+cho|cho)\b", q_norm)
            )
            for cand in (
                f"{prod_label} {pair_full}".strip() if prod_label else "",
                f"{_short_lbl} {pair_full}".strip() if (_short_lbl and _short_lbl != prod_label) else "",
                f"review {_short_lbl} {pair_full}".strip() if _short_lbl else f"review {pair_full}".strip(),
                f"{prod_label} {pair_short}".strip() if pair_short else "",
                pair_full if (_is_long_specific_model or not prod_label) else f"{pair_full} {_en_cat_hint}".strip(),
                f"review {pair_full}".strip() if _is_long_specific_model else "",
                f"{pair_full} {_en_cat_hint}".strip() if (_is_long_specific_model and _en_cat_hint) else "",
                pair_short if (pair_short and _is_long_specific_model) else "",
            ):
                cand = _sv3_re.sub(r"\s+", " ", cand).strip()
                if cand and len(cand) >= 4 and cand.lower() not in [x.lower() for x in locked_tt]:
                    locked_tt.append(cand)
            for ycand in (
                f"{prod_label} {pair_full} shorts".strip() if prod_label else f"{pair_full} shorts".strip(),
                f"{_short_lbl} {pair_full} shorts".strip() if (_short_lbl and _short_lbl != prod_label) else "",
                f"review {_short_lbl} {pair_full}".strip() if _short_lbl else f"review {pair_full}".strip(),
                f"{pair_full} {_en_cat_hint} shorts".strip() if _en_cat_hint else "",
                f"{pair_full} shorts".strip() if (_is_long_specific_model or not prod_label) else "",
                f"{pair_short} shorts".strip() if (pair_short and _is_long_specific_model) else "",
            ):
                ycand = _sv3_re.sub(r"\s+", " ", ycand).strip()
                if ycand and len(ycand) >= 5 and ycand.lower() not in [x.lower() for x in locked_yt]:
                    locked_yt.append(ycand)

        def _q_has_all_models(q_str: str) -> bool:
            qn = _sv3_ascii(q_str)
            qc = _sv3_re.sub(r"[^a-z0-9]", "", qn)
            return all(any(_sv3_model_match_strict(mv, qn, qc) for mv in _sv3_model_variants(md)) for md in model_tokens) and all(_sv3_variant_match_with_models(vv, model_tokens, qn) for vv in (req_variants or []))

        for q_old in tt_queries:
            if _q_has_all_models(q_old) and q_old.lower() not in [x.lower() for x in locked_tt]:
                locked_tt.append(q_old)
        for y_old in yt_queries:
            if _q_has_all_models(y_old) and y_old.lower() not in [x.lower() for x in locked_yt]:
                locked_yt.append(y_old)

        tt_queries = locked_tt[:5]
        yt_queries = locked_yt[:4]
        discover_slugs = [
            _sv3_re.sub(r"[^a-z0-9]+", "-", _sv3_ascii(x)).strip("-")
            for x in locked_tt[:2]
            if len(_sv3_re.sub(r"[^a-z0-9]+", "-", _sv3_ascii(x)).strip("-")) >= 6
        ]

    plan = {
        "q_clean": q_clean,
        "q_norm": q_norm,
        "core_tokens": core_tokens,
        "concept_name": concept_name,
        "concept_syns": tuple(concept_syns),
        "req_brands": req_brands,
        "optional_brands": optional_brands,
        "optional_kw": optional_kw,
        "req_models": model_tokens,
        "req_variants": req_variants,
        "fused_keys": fused_keys,
        "block_mech_kb": block_mech_kb,
        "tt_queries": tt_queries[:5],
        "yt_queries": yt_queries[:4],
        "discover_slugs": discover_slugs[:2],
        "prod_label": prod_label,
        "short_entity": short_entity_str,
        "parser_mode": parser_mode,
    }
    with _SV3_LOCK:
        _SV3_PLAN_CACHE[cache_k] = dict(plan)
    return plan



_SV3_TUTORIAL_FIX_RE = _sv3_re.compile(
    r"(?:fix\s+loi|sua\s+loi|loi\s+sac|sac\s+(?:pin\s+)?khong\s+vao|khong\s+vao\s+dien|khong\s+nhan\s+sac|"
    r"gioi\s+han\s+sac|conservation\s+mode|lenovo\s+vantage|thuthuattinhoc|thu\s+thuat\s+tin\s+hoc|"
    r"windowstips|windows\s+tips|cach\s+sac\s+pin|cam\s+sac\s+(?:laptop\s+)?ca\s+ngay|"
    r"khong\s+so\s+chai\s+pin|chong\s+chai\s+pin|tinh\s+nang\s+an|giam\s+hieu\s+nang)",
    _sv3_re.I,
)


def _sv3_verify_text(plan: dict, real_title: str, extra_desc: str = "") -> tuple[bool, float, str]:
    raw = _sv3_nfc(f"{real_title or ''} {extra_desc or ''}").strip()
    if not raw or len(raw) < 4:
        return False, 0.0, "khong_co_caption"

    raw_low = raw.lower()
    hay_norm = _sv3_ascii(raw)
    hay_compact = _sv3_re.sub(r"[^a-z0-9]", "", hay_norm)
    hay_words = set(_sv3_re.findall(r"[a-z0-9]+", hay_norm))
    if not hay_compact:
        return False, 0.0, "caption_rong"

    if "_t8_has_phone_or_contact" in globals() and _t8_has_phone_or_contact(raw):
        return False, 0.0, "chua_sdt_contact"
    if _SV3_FOREIGN_SCRIPT_RE.search(raw) or _SV3_FOREIGN_SEA_RE.search(hay_norm):
        return False, 0.0, "ngon_ngu_ngoai"
    if _SV3_REPAIR_BROKEN_RE.search(hay_norm):
        return False, 0.0, "noi_dung_sua_chua_hong"
    # === V47_BLOCK_SOFTWARE_TIPS_AND_FIXES ===
    if _SV3_TUTORIAL_FIX_RE.search(hay_norm):
        return False, 0.0, "meo_phan_mem_hoac_fix_loi"
    # Da dung _SV3_REPAIR_BROKEN_RE chuan xac, bo _V2_NEGATIVE_PATTERNS tranh loai oan

    if plan.get("concept_name") in _SV3_ACCESSORY_CONCEPTS:
        if _SV3_DEVICE_SPEC_AD_RE.search(hay_norm):
            return False, 0.0, "ban_nguyen_may_khong_phai_phu_kien"

    if plan.get("block_mech_kb"):
        if _SV3_MECH_KB_ACCENT_RE.search(raw_low) or _SV3_MECH_KB_ASCII_RE.search(hay_norm):
            return False, 0.0, "xung_dot_ban_phim_co"

    syns = plan.get("concept_syns") or ()
    if syns:
        body_no_hash = _sv3_re.sub(r"#\S+", " ", raw).strip()
        body_norm = _sv3_ascii(body_no_hash)
        body_compact = _sv3_re.sub(r"[^a-z0-9]", "", body_norm)
        use_body = (plan.get("concept_name") in _SV3_ACCESSORY_CONCEPTS and len(body_compact) >= 8)
        chk_norm = body_norm if use_body else hay_norm
        chk_comp = body_compact if use_body else hay_compact
        hit_concept = any(
            (_sv3_re.search(rf"\b{_sv3_re.escape(sn)}\b", chk_norm) or _sv3_re.sub(r"\s+", "", sn) in chk_comp)
            for sn in syns
        )
        if not hit_concept:
            # === V49_EXACT_BRAND_MODEL_BYPASS_CONCEPT ===
            if not _sv3_exact_model_allows_no_concept(plan, hay_words, hay_compact, hay_norm):
                return False, 0.0, f"sai_loai_sp({plan['concept_name'] or 'product'})"

    req_brands = plan.get("req_brands") or []
    req_models = plan.get("req_models") or []
    req_variants = plan.get("req_variants") or []
    fused_keys = plan.get("fused_keys") or []
    fused_hit = any(fk in hay_compact for fk in fused_keys)

    if req_brands:
        brand_fused = "".join(req_brands)
        all_b_ok = all(_sv3_tok_in_text(b, hay_words, hay_compact, hay_norm, allow_compact=True) for b in req_brands)
        if not all_b_ok and not (len(brand_fused) >= 5 and brand_fused in hay_compact) and not fused_hit:
            missing_b = [b for b in req_brands if not _sv3_tok_in_text(b, hay_words, hay_compact, hay_norm)]
            return False, 0.0, f"thieu_thuong_hieu({','.join(missing_b)})"

    if req_models:
        for md in req_models:
            if md.isdigit():
                digit_ok = (md in hay_words) or bool(_sv3_re.search(rf"(?:^|[^0-9]){_sv3_re.escape(md)}(?:[^0-9]|$)", hay_norm))
                if not digit_ok:
                    return False, 0.0, f"sai_doi_may({md})"
            else:
                md_vars = _sv3_model_variants(md)
                if not any(_sv3_model_match_strict(mv, hay_norm, hay_compact) for mv in md_vars):
                    return False, 0.0, f"sai_model({md})"

    for _v48 in (plan.get("req_variants") or []):
        if not _sv3_variant_match_with_models(_v48, plan.get("req_models") or [], hay_norm):
            return False, 0.0, f"thieu_phien_ban({_v48})"

    if not req_brands and not req_models and not req_variants and not syns:
        core_all = [t for t in (plan.get("core_tokens") or []) if len(t) >= 2]
        if core_all:
            hit_c = sum(1 for t in core_all if _sv3_tok_in_text(t, hay_words, hay_compact, hay_norm, allow_compact=(len(t) >= 4)))
            need_c = len(core_all) if len(core_all) <= 2 else max(2, _sv3_math.ceil(len(core_all) * 0.6))
            if hit_c < need_c:
                miss_c = [t for t in core_all if not _sv3_tok_in_text(t, hay_words, hay_compact, hay_norm, allow_compact=(len(t) >= 4))]
                return False, 0.0, f"thieu_tu_khoa({','.join(miss_c[:3])})"

    score = 0.78
    if _SV3_VI_HINT_RE.search(raw):
        score += 0.14
    for ob in (plan.get("optional_brands") or []):
        if _sv3_tok_in_text(ob, hay_words, hay_compact, hay_norm):
            score += 0.03
    for okw in (plan.get("optional_kw") or []):
        if okw in hay_norm:
            score += 0.015
    if "bluetooth" in plan.get("core_tokens", []) and "bluetooth" in hay_norm:
        score += 0.03
    if any(k in hay_norm for k in ("den nen", "backlight", "backlit", "led")):
        if any(k in plan.get("q_norm", "") for k in ("den nen", "backlight", "led")):
            score += 0.03
    if fused_hit:
        score += 0.02
    return True, round(min(1.0, score), 3), "exact_strict"


def _sv3_check_dims_vertical(w, h) -> tuple[bool, bool]:
    try:
        wi = int(float(w or 0))
        hi = int(float(h or 0))
    except Exception:
        return False, False
    if wi <= 0 or hi <= 0:
        return False, False
    return True, (hi > wi and (hi / float(wi)) >= 1.15)


def _sv3_log_reject(tag: str, url: str, reason: str, title: str = "") -> None:
    try:
        with _SV3_LOCK:
            if "_LAST_REJECTED_CANDIDATES" in globals() and len(_LAST_REJECTED_CANDIDATES) < 40:
                t_s = (title or "(trống)")[:75]
                msg = f"[LOẠI - {tag} | {reason}] {url} | {t_s}"
                if msg not in _LAST_REJECTED_CANDIDATES:
                    _LAST_REJECTED_CANDIDATES.append(msg)
    except Exception:
        pass


def _sv3_log_diag(msg: str) -> None:
    try:
        with _SV3_LOCK:
            if "_LAST_SEARCH_ERRORS" in globals() and len(_LAST_SEARCH_ERRORS) < 25:
                _LAST_SEARCH_ERRORS.append(msg)
    except Exception:
        pass


def _sv3_http_call(method: str, url: str, params=None, data=None, headers=None, timeout: int = 12) -> tuple[int, str]:
    fn_req = globals().get("_http_req_chrome")
    fn_get = globals().get("_http_get_chrome")
    try:
        if method.upper() == "POST" and callable(fn_req):
            return fn_req("POST", url, params=params, data=data, extra_headers=headers, timeout=timeout)
        if method.upper() == "GET" and callable(fn_get):
            return fn_get(url, params=params, timeout=timeout)
    except Exception:
        pass
    try:
        from curl_cffi import requests as _cffi_req
        r = _cffi_req.request(method.upper(), url, params=params, data=data, headers=headers, impersonate="chrome120", timeout=timeout)
        return int(r.status_code), str(r.text or "")
    except Exception:
        pass
    try:
        r = _sv3_req.request(method.upper(), url, params=params, data=data, headers=headers, timeout=timeout)
        return int(r.status_code), str(r.text or "")
    except Exception as _e:
        return 0, str(_e)


def _sv3_fetch_tiktok_meta_ytdlp_full(url: str) -> tuple[str, str, int, int]:
    try:
        env_u = dict(_sv3_os.environ)
        env_u["PYTHONIOENCODING"] = "utf-8"
        pr = _sv3_sub.run(
            [_sv3_sys.executable, "-m", "yt_dlp", "--dump-json", "--skip-download", "--no-warnings", "--quiet", url],
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=env_u, timeout=12,
        )
        if pr.returncode == 0 and (pr.stdout or "").strip():
            first_ln = next((ln.strip() for ln in pr.stdout.splitlines() if ln.strip().startswith("{")), "")
            if first_ln:
                jd = _sv3_json.loads(first_ln)
                t = str(jd.get("description") or jd.get("title") or "").strip()
                a = str(jd.get("uploader") or jd.get("creator") or jd.get("channel") or "").strip()
                w = int(float(jd.get("width") or 0))
                h = int(float(jd.get("height") or 0))
                return t, a, w, h
    except Exception:
        pass
    return "", "", 0, 0


def _sv3_fetch_tiktok_oembed_full(url: str, skip_oembed: bool = False) -> tuple[str, str, int, int, str]:
    """Thu oEmbed (4s) -> neu khong ra title (ke ca 400/403/404/429) LUON fallback sang yt-dlp --dump-json."""
    if not skip_oembed:
        try:
            r = _sv3_req.get(
                "https://www.tiktok.com/oembed",
                params={"url": url},
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0 Safari/537.36"},
                timeout=4,
            )
            if r.status_code == 200 and (r.text or "").strip().startswith("{"):
                jd = r.json() or {}
                t = str(jd.get("title") or "").strip()
                a = str(jd.get("author_name") or "").strip()
                tw = int(float(jd.get("thumbnail_width") or 0))
                th = int(float(jd.get("thumbnail_height") or 0))
                if t:
                    return t, a, tw, th, "ok"
        except Exception:
            pass
        t, a, w, h = _sv3_fetch_tiktok_meta_ytdlp_full(url)
        return t, a, w, h, "fallback"
    t, a, w, h = _sv3_fetch_tiktok_meta_ytdlp_full(url)
    return t, a, w, h, "skip"


def _sv3_is_vertical_yt_candidate(vid_id: str, raw_url: str = "", dur: float = 0.0) -> tuple[bool, int, int, str]:
    if dur > 0 and (dur < 5.0 or dur > 185.0):
        return False, 0, 0, f"thoi_luong_{int(dur)}s"
    if "/shorts/" in str(raw_url or "").lower():
        return True, 0, 0, "ok_url_shorts"

    short_url = f"https://www.youtube.com/shorts/{vid_id}"
    hdrs = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0 Safari/537.36"}
    try:
        r = _sv3_req.head(short_url, headers=hdrs, allow_redirects=False, timeout=4)
        if r.status_code in (405, 403):
            r = _sv3_req.get(short_url, headers=hdrs, allow_redirects=False, stream=True, timeout=4)
            try:
                r.close()
            except Exception:
                pass
        if r.status_code in (301, 302, 303, 307, 308):
            loc = str((r.headers or {}).get("Location") or (r.headers or {}).get("location") or "").lower()
            if "/watch" in loc or not loc:
                return False, 0, 0, "yt_ngang_redirect_watch"
        if r.status_code == 200:
            return True, 0, 0, "ok_shorts_http200"
    except Exception:
        pass

    try:
        cmd = [_sv3_sys.executable, "-m", "yt_dlp", "--dump-json", "--skip-download", "--no-warnings", "--quiet"]
        root_p = globals().get("ROOT_DIR")
        if root_p:
            ck = Path(root_p) / "cookies.txt"
            if ck.exists():
                cmd += ["--cookies", str(ck)]
        cmd.append(raw_url or short_url)
        env_u = dict(_sv3_os.environ)
        env_u["PYTHONIOENCODING"] = "utf-8"
        pr = _sv3_sub.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env_u, timeout=12)
        if pr.returncode == 0 and (pr.stdout or "").strip():
            first_ln = next((ln.strip() for ln in pr.stdout.splitlines() if ln.strip().startswith("{")), "")
            if first_ln:
                jd = _sv3_json.loads(first_ln)
                known, is_v = _sv3_check_dims_vertical(jd.get("width") or 0, jd.get("height") or 0)
                if known:
                    return (True, int(jd["width"]), int(jd["height"]), "ok_vertical_meta") if is_v else (False, int(jd["width"]), int(jd["height"]), f"yt_ngang_{jd['width']}x{jd['height']}")
    except Exception:
        pass
    return False, 0, 0, "khong_xac_nhan_duoc_doc"


def _sv3_search_youtube_shorts_vertical(plan: dict, limit: int = 8) -> list[dict]:
    env_u = dict(_sv3_os.environ)
    env_u["PYTHONIOENCODING"] = "utf-8"
    raw_cands: dict[str, dict] = {}

    yt_targets = []
    for yq in (plan.get("yt_queries") or [])[:3]:
        yt_targets.append(f"https://www.youtube.com/results?search_query={_sv3_up.quote_plus(yq)}&sp=EgQQARgB")
        yt_targets.append(f"ytsearch20:{yq}")

    for y_target in yt_targets[:5]:
        if len(raw_cands) >= 35:
            break
        try:
            pr = _sv3_sub.run(
                [_sv3_sys.executable, "-m", "yt_dlp", "--flat-playlist", "--playlist-end", "25", "--dump-single-json", "--no-warnings", "--quiet", y_target],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env_u, timeout=22,
            )
            if pr.returncode != 0 or not (pr.stdout or "").strip():
                continue
            jd = _sv3_json.loads(pr.stdout)
            for ent in (jd.get("entries") or []):
                if not isinstance(ent, dict):
                    continue
                vid_id = str(ent.get("id") or "").strip()
                if not vid_id or vid_id in raw_cands:
                    continue
                title = str(ent.get("title") or "").strip()
                desc = str(ent.get("description") or "").strip()
                dur = float(ent.get("duration") or 0.0)
                raw_u = str(ent.get("url") or ent.get("webpage_url") or f"https://www.youtube.com/watch?v={vid_id}")
                if dur > 0 and (dur < 5.0 or dur > 185.0):
                    continue
                ok_t, sc_t, rsn_t = _sv3_verify_text(plan, title, desc)
                if not ok_t:
                    _sv3_log_reject("YT", raw_u, rsn_t, title)
                    continue
                raw_cands[vid_id] = {
                    "vid_id": vid_id,
                    "raw_url": raw_u,
                    "title": title[:160],
                    "author": str(ent.get("uploader") or ent.get("channel") or "").strip(),
                    "duration": dur,
                    "score": sc_t,
                }
        except Exception:
            continue

    if not raw_cands:
        return []

    verified_vert: list[dict] = []
    ordered_cands = sorted(
        raw_cands.values(),
        key=lambda x: (1 if "/shorts/" in x["raw_url"].lower() else 0, x["score"]),
        reverse=True,
    )[:24]

    with _sv3_cf.ThreadPoolExecutor(max_workers=8) as ex:
        fut_map = {ex.submit(_sv3_is_vertical_yt_candidate, c["vid_id"], c["raw_url"], c["duration"]): c for c in ordered_cands}
        for fut in _sv3_cf.as_completed(fut_map):
            c = fut_map[fut]
            try:
                is_v, w, h, vr_rsn = fut.result()
            except Exception:
                is_v, w, h, vr_rsn = False, 0, 0, "probe_err"
            if not is_v:
                _sv3_log_reject("YT-NGANG", c["raw_url"], vr_rsn, c["title"])
                continue
            verified_vert.append({
                "url": f"https://www.youtube.com/shorts/{c['vid_id']}",
                "title": c["title"],
                "author": c["author"],
                "source": "yt_shorts",
                "score": c["score"],
                "pct": int(round(c["score"] * 100)),
                "match_tier": "exact",
                "_model_rank": 0,
                "width": w,
                "height": h,
            })

    verified_vert.sort(key=lambda x: float(x.get("score") or 0.0), reverse=True)
    return verified_vert[:limit]


def _sv3_search_tiktok_strict(plan: dict, limit: int = 12) -> list[dict]:
    import base64 as _sv3_b64
    hdrs = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.7",
    }

    verified: dict[str, dict] = {}
    pending_web: dict[str, str] = {}
    seen_ids: set[str] = set()
    seed_pages: list[str] = []
    oembed_fail_streak = 0
    oembed_dead = False

    def _dec_blob(html_t: str) -> str:
        extra = []
        for b in _sv3_re.findall(r"[?&]u=a1([A-Za-z0-9_-]{12,})", html_t or ""):
            try:
                pad = "=" * ((4 - len(b) % 4) % 4)
                extra.append(_sv3_b64.urlsafe_b64decode(b + pad).decode("utf-8", errors="ignore"))
            except Exception:
                pass
        return _sv3_up.unquote(html_t or "") + "\n" + "\n".join(extra)

    def _record_verified(vid_id: str, url: str, real_title: str, author: str, src: str, w: int = 0, h: int = 0, direct_mp4: str = "", dur: int = 0) -> None:
        if not vid_id:
            return
        with _SV3_LOCK:
            if vid_id in verified:
                return
        known, is_v = _sv3_check_dims_vertical(w, h)
        if known and not is_v:
            _sv3_log_reject(f"{src}-NGANG", url, f"tt_ngang_{w}x{h}", real_title)
            return
        ok_t, sc_t, rsn_t = _sv3_verify_text(plan, real_title)
        if not ok_t:
            _sv3_log_reject(src, url, rsn_t, real_title)
            return
        with _SV3_LOCK:
            verified[vid_id] = {
                "url": url,
                "title": real_title[:160],
                "author": author,
                "source": src,
                "score": sc_t,
                "pct": int(round(sc_t * 100)),
                "match_tier": "exact",
                "_model_rank": 0,
                "direct_mp4": direct_mp4,
                "duration": dur,
                "width": w,
                "height": h,
            }

    def _queue_web_url(raw_u: str) -> None:
        m = _sv3_re.search(r"https?://(?:www\.|m\.)?tiktok\.com/@([A-Za-z0-9._-]+)/video/(\d{15,22})", str(raw_u or ""))
        if not m:
            return
        vid_id = m.group(2)
        with _SV3_LOCK:
            if vid_id in seen_ids:
                return
            seen_ids.add(vid_id)
            pending_web[vid_id] = f"https://www.tiktok.com/@{m.group(1)}/video/{vid_id}"

    # 1. TikWM Feed Search (circuit-breaker nhanh khi gap 403)
    for idx_q, kw in enumerate((plan.get("tt_queries") or [])[:4]):
        if len(verified) >= limit:
            break
        if idx_q > 0:
            _sv3_time.sleep(1.0)
        st_c, body_t = _sv3_http_call(
            "POST",
            "https://www.tikwm.com/api/feed/search",
            data={"keywords": kw, "count": "25", "cursor": "0", "region": "VN"},
            headers={**hdrs, "Referer": "https://www.tikwm.com/", "Origin": "https://www.tikwm.com", "X-Requested-With": "XMLHttpRequest"},
            timeout=10,
        )
        if st_c == 200 and body_t.strip().startswith("{"):
            try:
                jd = _sv3_json.loads(body_t) or {}
                for v in ((jd.get("data") or {}).get("videos") or []):
                    vid_id = str(v.get("video_id") or v.get("aweme_id") or "").strip()
                    uid = str((v.get("author") or {}).get("unique_id") or "").strip()
                    cap = str(v.get("title") or "").strip()
                    nick = str((v.get("author") or {}).get("nickname") or uid).strip()
                    play_u = str(v.get("play") or "")
                    if play_u.startswith("/"):
                        play_u = "https://www.tikwm.com" + play_u
                    vw = int(float(v.get("width") or (v.get("video") or {}).get("width") or 0))
                    vh = int(float(v.get("height") or (v.get("video") or {}).get("height") or 0))
                    dur = int(float(v.get("duration") or 0))
                    if vid_id and uid:
                        seen_ids.add(vid_id)
                        _record_verified(vid_id, f"https://www.tiktok.com/@{uid}/video/{vid_id}", cap, nick, "tikwm", w=vw, h=vh, direct_mp4=play_u, dur=dur)
            except Exception:
                pass
        else:
            break

    # 2. DDGS + Yahoo + Bing Web + Bing Videos + DuckDuckGo HTML
    if len(verified) < limit:
        try:
            try:
                from ddgs import DDGS as _DDGS_SV3
            except Exception:
                from duckduckgo_search import DDGS as _DDGS_SV3
            with _DDGS_SV3() as _dd:
                for kw in (plan.get("tt_queries") or [])[:3]:
                    try:
                        for row in (_dd.text(f"site:tiktok.com {kw}", region="vn-vi", max_results=20) or []):
                            href = str(row.get("href") or row.get("link") or "")
                            if "/video/" in href and "tiktok.com" in href:
                                _queue_web_url(href)
                            elif "tiktok.com/discover/" in href:
                                su = href.split("?")[0].rstrip("/")
                                if su not in seed_pages and len(seed_pages) < 3:
                                    seed_pages.append(su)
                    except Exception:
                        continue
        except Exception:
            pass

    if len(verified) + len(pending_web) < limit * 3:
        extra_tt_qs = list(plan.get("tt_queries") or [])[:3]
        if plan.get("concept_name") == "keyboard" and plan.get("short_entity"):
            en_q = f"{plan['short_entity']} keyboard"
            if en_q.lower() not in [x.lower() for x in extra_tt_qs]:
                extra_tt_qs.append(en_q)
        eng_urls = []
        for kw in extra_tt_qs[:4]:
            eng_urls.extend([
                f"https://vn.search.yahoo.com/search?p={_sv3_up.quote_plus('site:tiktok.com ' + kw)}&n=25",
                f"https://www.bing.com/search?q={_sv3_up.quote_plus('site:tiktok.com/@ ' + kw)}&count=25",
                f"https://www.bing.com/videos/search?q={_sv3_up.quote_plus('tiktok ' + kw)}",
                f"https://html.duckduckgo.com/html/?q={_sv3_up.quote_plus('site:tiktok.com ' + kw)}",
            ])

        def _fetch_eng(u_eng: str) -> str:
            st_w, txt_w = _sv3_http_call("GET", u_eng, headers=hdrs, timeout=8)
            return _dec_blob(txt_w) if (st_w == 200 and txt_w) else ""

        with _sv3_cf.ThreadPoolExecutor(max_workers=3) as ex_e:
            for blob in ex_e.map(_fetch_eng, eng_urls):
                if not blob:
                    continue
                for m in _sv3_re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/@[A-Za-z0-9._-]+/video/\d{15,22}", blob):
                    _queue_web_url(m.group(0))
                for sm in _sv3_re.finditer(r"https?://(?:www\.|m\.)?tiktok\.com/discover/[A-Za-z0-9._%-]+", blob):
                    su = sm.group(0).split("?")[0].rstrip("/")
                    if su not in seed_pages and len(seed_pages) < 3:
                        seed_pages.append(su)

    # 3. Xac thuc CAPTION THAT + KICH THUOC DOC (luon fallback yt-dlp khi oEmbed loi 400/403/404)
    if pending_web and len(verified) < limit:
        to_check = list(pending_web.items())[:40]
        first_batch, rest_batch = to_check[:2], to_check[2:]
        for vid_id, u in first_batch:
            t_r, a_r, tw, th, oe_st = _sv3_fetch_tiktok_oembed_full(u, skip_oembed=oembed_dead)
            if oe_st == "fallback":
                oembed_fail_streak += 1
                if oembed_fail_streak >= 2:
                    oembed_dead = True
            if t_r:
                _record_verified(vid_id, u, t_r, a_r, "tiktok_meta", w=tw, h=th)
            else:
                _sv3_log_reject("TT-META", u, "khong_doc_duoc_caption_that", "")

        if rest_batch and len(verified) < limit:
            with _sv3_cf.ThreadPoolExecutor(max_workers=6) as ex:
                fut_map = {ex.submit(_sv3_fetch_tiktok_oembed_full, u, oembed_dead): (vid_id, u) for vid_id, u in rest_batch}
                for fut in _sv3_cf.as_completed(fut_map):
                    vid_id, u = fut_map[fut]
                    try:
                        t_r, a_r, tw, th, _ = fut.result()
                    except Exception:
                        t_r, a_r, tw, th = "", "", 0, 0
                    if t_r:
                        _record_verified(vid_id, u, t_r, a_r, "tiktok_meta", w=tw, h=th)

    # 3b. Boc nhanh trang Discover day du neu chua du video
    if len(verified) < limit:
        for sl in (plan.get("discover_slugs") or [])[:2]:
            du = f"https://www.tiktok.com/discover/{sl}"
            if du not in seed_pages:
                seed_pages.append(du)
        for sp_u in seed_pages[:3]:
            if len(verified) >= limit:
                break
            st_d, txt_d = _sv3_http_call("GET", sp_u, headers=hdrs, timeout=7)
            if st_d == 200 and txt_d and "_extract_videos_from_tiktok_html" in globals():
                for ev in _extract_videos_from_tiktok_html(txt_d):
                    m_ev = _sv3_re.search(r"/video/(\d{15,22})", str(ev.get("url") or ""))
                    if m_ev:
                        ev_id = m_ev.group(1)
                        ev_t = str(ev.get("title") or "").strip()
                        if ev_t:
                            seen_ids.add(ev_id)
                            _record_verified(ev_id, ev["url"], ev_t, str(ev.get("author") or ""), "tiktok_discover")

    # 4. Playwright mo /discover/ + /search/video (bat JSON /api/search/ + caption DOM) neu van < 4 video
    if len(verified) < max(6, limit):
        try:
            from playwright.sync_api import sync_playwright
            pw_urls = [f"https://www.tiktok.com/discover/{sl}" for sl in (plan.get("discover_slugs") or [])[:2]]
            pw_urls += [f"https://www.tiktok.com/search/video?q={_sv3_up.quote_plus(kw)}" for kw in (plan.get("tt_queries") or [])[:2]]
            pw_api_items: list[dict] = []
            pw_dom_cards: list[dict] = []

            def _walk_tt_api_v4(obj):
                if isinstance(obj, dict):
                    vid_id = str(obj.get("id") or obj.get("aweme_id") or "").strip()
                    desc = obj.get("desc")
                    auth = obj.get("author")
                    if vid_id.isdigit() and len(vid_id) >= 15 and isinstance(desc, str) and desc.strip():
                        uid, nick = "", ""
                        if isinstance(auth, dict):
                            uid = str(auth.get("uniqueId") or auth.get("unique_id") or "").strip()
                            nick = str(auth.get("nickname") or uid).strip()
                        elif isinstance(auth, str):
                            uid = nick = auth.strip()
                        vobj = obj.get("video") if isinstance(obj.get("video"), dict) else {}
                        if uid:
                            pw_api_items.append({
                                "id": vid_id,
                                "url": f"https://www.tiktok.com/@{uid}/video/{vid_id}",
                                "title": desc.strip(),
                                "author": nick,
                                "w": int(float(vobj.get("width") or 0)),
                                "h": int(float(vobj.get("height") or 0)),
                                "dur": int(float(vobj.get("duration") or 0)),
                            })
                    for v in obj.values():
                        if isinstance(v, (dict, list)):
                            _walk_tt_api_v4(v)
                elif isinstance(obj, list):
                    for el in obj:
                        if isinstance(el, (dict, list)):
                            _walk_tt_api_v4(el)

            with sync_playwright() as _pw:
                _br = _pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"])
                _ctx = _br.new_context(user_agent=hdrs["User-Agent"], locale="vi-VN")
                _pg = _ctx.new_page()

                def _on_resp_v4(resp):
                    try:
                        ru = resp.url or ""
                        if "tiktok.com/api/" in ru and any(k in ru for k in ("search", "discover", "challenge", "item_list")):
                            if resp.status == 200:
                                txt_r = resp.text()
                                if txt_r and txt_r.strip().startswith("{"):
                                    _walk_tt_api_v4(_sv3_json.loads(txt_r))
                    except Exception:
                        pass

                _pg.on("response", _on_resp_v4)

                for _tu in pw_urls[:3]:
                    if len(pw_api_items) >= 20:
                        break
                    try:
                        _pg.goto(_tu, wait_until="domcontentloaded", timeout=15000)
                        _pg.wait_for_timeout(2600)
                        _pg.mouse.wheel(0, 1200)
                        _pg.wait_for_timeout(1000)
                        html_pw = _pg.content() or ""
                        if "_extract_videos_from_tiktok_html" in globals():
                            for ev in _extract_videos_from_tiktok_html(html_pw):
                                m_ev = _sv3_re.search(r"/video/(\d{15,22})", str(ev.get("url") or ""))
                                if m_ev and str(ev.get("title") or "").strip():
                                    pw_api_items.append({
                                        "id": m_ev.group(1), "url": ev["url"],
                                        "title": str(ev.get("title") or "").strip(),
                                        "author": str(ev.get("author") or "").strip(),
                                        "w": 0, "h": 0, "dur": 0,
                                    })
                        cards_js = _pg.eval_on_selector_all(
                            "a[href*='/video/']",
                            """els => els.map(a => {
                                const img = a.querySelector('img');
                                const card = a.closest('[data-e2e="search_video-item"], [data-e2e="search_top-item"], [class*="DivItemContainer"], [class*="VideoFeed"]') || a.parentElement?.parentElement;
                                const capEl = card ? card.querySelector('[data-e2e="search-card-video-caption"], [data-e2e="search-card-desc"], [class*="Caption"], [class*="Desc"]') : null;
                                const altTxt = img ? (img.getAttribute('alt') || '') : '';
                                const capTxt = capEl ? (capEl.innerText || '') : '';
                                const aTxt = a.getAttribute('title') || a.getAttribute('aria-label') || a.innerText || '';
                                return {href: a.href || '', cap: capTxt.trim(), alt: altTxt.trim(), txt: aTxt.trim(), w: img ? (img.naturalWidth || 0) : 0, h: img ? (img.naturalHeight || 0) : 0};
                            })""",
                        ) or []
                        pw_dom_cards.extend(cards_js)
                    except Exception:
                        continue
                _br.close()

            for it_a in pw_api_items:
                vid_id = it_a["id"]
                seen_ids.add(vid_id)
                _record_verified(vid_id, it_a["url"], it_a["title"], it_a["author"], "tiktok_pw_api", w=it_a["w"], h=it_a["h"], dur=it_a["dur"])

            pw_need_meta: list[tuple[str, str]] = []
            for card in pw_dom_cards:
                m_c = _sv3_re.search(r"https?://(?:www\.|m\.)?tiktok\.com/@([A-Za-z0-9._-]+)/video/(\d{15,22})", str(card.get("href") or ""))
                if not m_c:
                    continue
                vid_id = m_c.group(2)
                if vid_id in verified or vid_id in seen_ids:
                    continue
                seen_ids.add(vid_id)
                clean_u = f"https://www.tiktok.com/@{m_c.group(1)}/video/{vid_id}"
                best_t = ""
                for ct_raw in (card.get("cap") or "", card.get("alt") or "", card.get("txt") or ""):
                    ct = _sv3_re.sub(r"\s+", " ", str(ct_raw)).strip()
                    if len(ct) >= 8 and not _sv3_re.fullmatch(r"[\d.,KMBkmb\s:/-]+", ct):
                        best_t = ct
                        break
                if best_t:
                    _record_verified(vid_id, clean_u, best_t, m_c.group(1), "tiktok_pw_dom", w=int(card.get("w") or 0), h=int(card.get("h") or 0))
                else:
                    pw_need_meta.append((vid_id, clean_u))

            if pw_need_meta and len(verified) < limit:
                with _sv3_cf.ThreadPoolExecutor(max_workers=5) as ex:
                    fut_map = {ex.submit(_sv3_fetch_tiktok_oembed_full, u, oembed_dead): (vid_id, u) for vid_id, u in pw_need_meta[:20]}
                    for fut in _sv3_cf.as_completed(fut_map):
                        vid_id, u = fut_map[fut]
                        try:
                            t_r, a_r, tw, th, _ = fut.result()
                        except Exception:
                            t_r, a_r, tw, th = "", "", 0, 0
                        if t_r:
                            _record_verified(vid_id, u, t_r, a_r, "tiktok_pw_meta", w=tw, h=th)
        except Exception as _epw:
            _sv3_log_diag(f"Playwright err: {str(_epw)[:80]}")

    out = list(verified.values())
    out.sort(key=lambda x: (float(x.get("score") or 0.0), 1 if x.get("direct_mp4") else 0), reverse=True)
    return out[:limit]


def _sv3_search_product_videos(query: str, max_results: int = 10, auto_expand: bool = False, shopee_links_raw: str = "") -> list[dict]:
    try:
        with _SV3_LOCK:
            if "_LAST_SEARCH_ERRORS" in globals():
                _LAST_SEARCH_ERRORS.clear()
            if "_LAST_REJECTED_CANDIDATES" in globals():
                _LAST_REJECTED_CANDIDATES.clear()
    except Exception:
        pass

    sh_src = str(shopee_links_raw or "").strip()
    if not sh_src:
        try:
            sh_src = str(st.session_state.get("tab8_shopee_links_raw", "") or "").strip()
        except Exception:
            sh_src = ""
    if sh_src and "_sh_search_direct" in globals():
        items_sh, errs_sh = _sh_search_direct(sh_src)
        if errs_sh and "_LAST_DOWNLOAD_ERRORS" in globals():
            try:
                _LAST_DOWNLOAD_ERRORS.extend(errs_sh)
            except Exception:
                pass
        if items_sh:
            return items_sh

    target_n = max(6, int(max_results or 8))
    plan = _sv3_build_plan(query, use_gemini=True)

    tt_hits: list[dict] = []
    yt_hits: list[dict] = []
    with _sv3_cf.ThreadPoolExecutor(max_workers=2) as ex:
        f_tt = ex.submit(_sv3_search_tiktok_strict, plan, max(target_n, 12))
        f_yt = ex.submit(_sv3_search_youtube_shorts_vertical, plan, max(8, target_n))
        try:
            tt_hits = f_tt.result() or []
        except Exception:
            tt_hits = []
        try:
            yt_hits = f_yt.result() or []
        except Exception:
            yt_hits = []

    merged = list(tt_hits) + list(yt_hits)
    merged.sort(key=lambda x: (-float(x.get("score") or 0.0), 0 if "tiktok" in str(x.get("url") or "").lower() else 1))

    dedup: list[dict] = []
    seen = set()
    for it in merged:
        u = str(it.get("url") or "")
        m = _sv3_re.search(r"(?:v=|/shorts/|/video/|/reel/)([A-Za-z0-9_-]{6,24})", u)
        k = m.group(1) if m else u
        if k and k not in seen:
            seen.add(k)
            dedup.append(it)

    if "_t8_diversify_by_author" in globals() and len(dedup) > 2:
        dedup = _t8_diversify_by_author(dedup)

    return dedup[:target_n]


def _t8_collect_tiktok_smart(query: str, req_models: list[str] = None, req_brands: list[str] = None, limit: int = 12) -> list[dict]:
    return _sv3_search_tiktok_strict(_sv3_build_plan(query), limit=limit)


def _t8_collect_youtube_shorts_strict(query: str, req_models: list[str] = None, req_brands: list[str] = None, limit: int = 12) -> list[dict]:
    return _sv3_search_youtube_shorts_vertical(_sv3_build_plan(query), limit=limit)


def _v2_search_youtube_utf8(plan_or_query, max_items: int = 20) -> list:
    q = plan_or_query.get("q_clean", "") if isinstance(plan_or_query, dict) else str(plan_or_query or "")
    return _sv3_search_youtube_shorts_vertical(_sv3_build_plan(q), limit=max_items)


def _v2_search_product_videos(query: str, max_results: int = 8, auto_expand: bool = False) -> list:
    return _sv3_search_product_videos(query, max_results=max_results, auto_expand=False)


def _search_tiktok_videos(query: str, max_results: int = 10, auto_expand: bool = False, shopee_links_raw: str = "") -> list[dict]:
    return _sv3_search_product_videos(query, max_results=max_results, auto_expand=False, shopee_links_raw=shopee_links_raw)


_sh_prev_search = _sv3_search_product_videos
# === SV3_STRICT_KEYWORD_VERTICAL_GATE_END ===

# === V2_SMART_PRODUCT_SEARCH_END ===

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
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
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
# === T7_NO_RELOAD_FORM_START ===
with st.form("t7_product_mashup_form", clear_on_submit=False, border=False, enter_to_submit=False):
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

    # === P8_QUICK_BGM_SELECTOR_START ===
    _p8_bgm_map = {b.name: b for b in bgms}
    _p8_rand_lbl = "🎲 Ngẫu nhiên từ kho nhạc hệ thống"
    _p8_bgm_opts = [_p8_rand_lbl] + list(_p8_bgm_map.keys())
    _p8_saved_bgm = str(cfg.get("bgm_local_name") or "")
    _p8_lock_bgm = bool(cfg.get("bgm_lock_single", False))
    if st.session_state.get("_p8_pending_bgm_pick") in _p8_bgm_opts:
        st.session_state["p8_quick_bgm_pick"] = st.session_state.pop("_p8_pending_bgm_pick")
    if "p8_quick_bgm_pick" not in st.session_state or st.session_state["p8_quick_bgm_pick"] not in _p8_bgm_opts:
        st.session_state["p8_quick_bgm_pick"] = _p8_saved_bgm if (_p8_lock_bgm and _p8_saved_bgm in _p8_bgm_opts) else _p8_bgm_opts[0]

    _qb1, _qb2 = st.columns([3.0, 1.0])
    with _qb1:
        _q_picked = st.selectbox(
            "🎵 Chọn bài nhạc nền (dùng đúng bài này khi xuất)",
            options=_p8_bgm_opts,
            key="p8_quick_bgm_pick",
        )
    with _qb2:
        st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        if st.form_submit_button("🎲 Đổi bài ngẫu nhiên", key="p8_quick_bgm_reroll", use_container_width=True) and _p8_bgm_map:
            _choices = [k for k in _p8_bgm_map.keys() if k != _q_picked] or list(_p8_bgm_map.keys())
            _new_pick_bgm = random.choice(_choices)
            st.session_state["_p8_pending_bgm_pick"] = _new_pick_bgm
            st.session_state["_p8_pending_uncheck_shuffle"] = True
            st.session_state["p8_rand_bgm_name"] = _new_pick_bgm
            st.rerun()
            st.rerun()

    if _q_picked != _p8_rand_lbl and _q_picked in _p8_bgm_map:
        cfg["bgm_local_name"] = _q_picked
        cfg["bgm_lock_single"] = True
        st.audio(str(_p8_bgm_map[_q_picked]))
    else:
        cfg["bgm_local_name"] = ""
        cfg["bgm_lock_single"] = False
    # === P8_QUICK_BGM_SELECTOR_END ===

    # === P8_WM_CLEAN_MODE_START ===
    _wm_clean_opts = [
        "Tắt hẳn che mờ (Giữ video nét 100% — Khuyên dùng)",
        "Chỉ làm mờ mịn logo nhỏ ở góc/rìa (Không che giữa sản phẩm)",
    ]
    cfg["ai_wm_clean_mode"] = st.selectbox(
        "🧹 Xử lý logo/chữ gốc trên clip nguồn",
        options=_wm_clean_opts,
        index=0,
        key="p8_ai_wm_clean_mode_v2",
    )
    # === P8_WM_CLEAN_MODE_END ===


    c_opt1, c_opt2, c_opt3 = st.columns(3)
    with c_opt1:
        num_videos = st.slider("Số video ngoài (TikTok/YouTube) cần tìm & cắt ghép", 3, 10, 5)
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

            if st.session_state.get("p8_quick_bgm_pick") in _p8_bgm_map:
                cfg["bgm_local_name"] = st.session_state["p8_quick_bgm_pick"]
                cfg["bgm_lock_single"] = True
            elif picked_bgm_label != _RANDOM_BGM_LABEL:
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
                if st.form_submit_button("💾 Lưu cấu hình này vào Preset", use_container_width=True, key="p8_save_preset_btn_1"):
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
                if st.session_state.pop("_p8_pending_uncheck_shuffle", False):
                    st.session_state["p8_auto_shuffle_run"] = False
                if True:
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
                if st.form_submit_button("🎲 Đổi bài ngẫu nhiên khác", use_container_width=True, disabled=False, key="p8_bgm_shuffle_btn_1"):
                    pool_other = [b.name for b in bgms if b.name != chosen_bgm_path.name] or [chosen_bgm_path.name]
                    _new_rand_bgm = random.choice(pool_other)
                    st.session_state["p8_rand_bgm_name"] = _new_rand_bgm
                    st.session_state["_p8_pending_bgm_pick"] = _new_rand_bgm
                    st.session_state["_p8_pending_uncheck_shuffle"] = True
                    st.rerun()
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
            if st.form_submit_button("Nghe thử giọng đọc", use_container_width=True, disabled=not cfg["tts_chk"]):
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
        "🔒 Khóa chặt đúng tên sản phẩm, model & video dọc 9:16 (đã tắt tự động mở rộng để tránh lấy nhầm SP)",
        value=False,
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
                    pool_target = max(num_videos * 2 + 2, 12)
                    st.session_state.pop("p8_bytes_cache", None)
                    st.session_state.pop("p8_bytes_cache", None)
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
                    for it in items[:max(num_videos, 12)]
                ]
                _upd(pct=16, stage=f"Đã có {len(items)} nguồn video — bắt đầu tải...", log=f"Tìm/bóc được {len(items)} video nguồn.")

                work_dir = _t8_bg.job_dir(job_id) / "work"
                work_dir.mkdir(parents=True, exist_ok=True)
                downloaded: list[Path] = []
                used_items: list[dict] = []
                raw_captions: list[str] = []

                target_dl = len(items) if has_shopee_links else min(len(items), max(int(num_videos or 9), 10))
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
                        # === P8_STRICT_9X16_DOWNLOAD_CHECK_START ===
                        _ok_916, _vw, _vh = _t8_is_vertical_9x16_file(dest)
                        if not _ok_916:
                            try:
                                dest.unlink(missing_ok=True)
                            except Exception:
                                pass
                            _upd(log=f"⏭️ Bỏ nguồn #{idx} vì video ngang ({_vw}x{_vh}) — chỉ nhận khung dọc 9:16.")
                            continue
                        # === P8_STRICT_9X16_DOWNLOAD_CHECK_END ===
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
                # === P8_INJECT_UNBOX_WORKER_START ===
                _ubx_paths_raw = [str(x) for x in (snap.get("user_unbox_paths") or []) if str(x).strip()]
                _ubx_ready: list[Path] = []
                for _u_i, _u_str in enumerate(_ubx_paths_raw, 1):
                    try:
                        _u_src = Path(_u_str)
                        if not _u_src.exists() or _u_src.stat().st_size < 10_000:
                            continue
                        _u_ext = _u_src.suffix.lower() if _u_src.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm") else ".mp4"
                        _u_dst = work_dir / f"user_unbox_{_u_i:02d}{_u_ext}"
                        import shutil as _sh_ubx
                        _sh_ubx.copy2(_u_src, _u_dst)
                        try:
                            _u_src.unlink(missing_ok=True)
                        except Exception:
                            pass
                        if _get_duration(_u_dst) >= 1.5:
                            _ubx_ready.append(_u_dst)
                    except Exception:
                        pass
                if _ubx_ready:
                    _ext_cnt = len(downloaded)
                    downloaded = _ubx_ready + downloaded
                    _upd(log=f"📦 Đã nạp {len(_ubx_ready)} video tự quay Unbox trộn cùng {_ext_cnt} video nguồn ngoài (tổng {len(downloaded)} video).")
                # === P8_INJECT_UNBOX_WORKER_END ===
                if not downloaded:
                    _upd(status="error", pct=100, stage="Tất cả clip đều là ảnh tĩnh.", extra={"error_msg": "Các nguồn tải về đều bị đứng hình/ảnh tĩnh."})
                    return

                # _T7_RUN_SHOPEE_CLEAN_GATE_
                if api_key and len(downloaded) >= 2:
                    _upd(pct=42, stage=f"AI Vision đang kiểm duyệt loại cảnh dính TikTok/Shop/SĐT trên {len(downloaded)} clip...", log=f"🛡️ Quét lọc sạch Shopee (chặn TikTok/Shop/SĐT/cá nhân) trên {len(downloaded)} clip nguồn...")
                    downloaded = _t8_filter_clean_clips_for_shopee(downloaded, api_key, work_dir, log_fn=lambda _m: _upd(log=_m))
                    _upd(log=f"✅ Còn {len(downloaded)} clip sạch đạt chuẩn Shopee để AI cắt ghép đan xen.")
                _upd(pct=44, stage=f"AI đang chọn cảnh đẹp nhất từ {len(downloaded)} video...", log="Phân tích khung hình bắt highlight 3 giây đầu.")
                base_cut_plan, cut_note = _plan_ai_highlight_cuts(
                    video_paths=downloaded,
                    product_name=product_name,
                    target_duration=float(target_duration),
                    api_key=api_key,
                    work_dir=work_dir,
                    use_ai_vision=bool(cfg_snap.get("ai_highlight_cut", True)),
                )
                if cut_note:
                    _upd(log=cut_note)
                _upd(pct=50, log=f"Kế hoạch cắt gốc: {cut_note}")

                ai_wm_boxes_map = {}
                if cfg_snap.get("clean_wm_corners", True) and api_key:
                    _upd(pct=54, stage=f"AI Vision đang quét xóa logo TikTok / tên shop / SĐT / chữ cũ trên {len(downloaded)} clip...", log=f"Chạy AI Vision quét overlay sạch Shopee trên {len(downloaded)} clip...")
                    import concurrent.futures as _cf_ov
                    total_b = 0
                    with _cf_ov.ThreadPoolExecutor(max_workers=4) as _ex_ov:
                        _fmap_ov = {_ex_ov.submit(_t8_detect_overlay_boxes_ai, _vp, api_key): _vp for _vp in downloaded}
                        for _fov in _cf_ov.as_completed(_fmap_ov):
                            _vp_o = _fmap_ov[_fov]
                            try:
                                _bxs = _fov.result() or []
                            except Exception:
                                _bxs = []
                            ai_wm_boxes_map[str(_vp_o)] = _bxs
                            total_b += len(_bxs)
                    _upd(pct=60, log=f"AI Vision phát hiện và xử lý {total_b} vùng overlay (TikTok/Shop/SĐT/chữ cũ) trên {len(downloaded)} clip.")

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
                    v_cfg["mirror_video"] = False  # tat lat ngang de khong dao chu/logo
                    v_cfg["speed_pct"] = [8, 12, 10, 9, 11][v_idx % 5]

                    if "_used_hooks_batch" not in locals():
                        _used_hooks_batch = []
                        _batch_run_seed = f"{int(time.time())}_{random.randint(1000, 9999)}"
                        _upd(log="🔍 Đang tách lời thoại hay từ video nguồn & tra cứu công dụng nổi trội của sản phẩm...")
                        _batch_sales_dossier = _build_product_sales_dossier(
                            product_name, downloaded, raw_captions, api_key, work_dir
                        )
                    script_data = _generate_shopee_script(
                        product_name, raw_captions, api_key, "",
                        target_duration=target_duration, speed_pct=int(v_cfg["speed_pct"]),
                        variant_idx=v_idx, avoid_hooks=_used_hooks_batch, run_seed=_batch_run_seed,
                        sales_dossier=_batch_sales_dossier,
                    )
                    if script_data.get("used_fallback") and script_data.get("fallback_reason"):
                        _upd(warn=f"Biến thể {v_num}: Gemini chưa phản hồi ({script_data['fallback_reason']}), đang dùng kịch bản dự phòng.")
                    if script_data.get("sub_lines"):
                        _used_hooks_batch.append(" / ".join(str(x) for x in script_data["sub_lines"][:3]))
                    sub_lines = script_data.get("sub_lines") or [script_data["sub_text"]]
                    voice_wav_path = None
                    sub_cues = []
                    eff_dur = float(target_duration)
                    if v_cfg.get("tts_chk", True):
                        voice_wav_path, sub_cues, voice_dur, _tts_lbl = _synthesize_tts_with_sub_cues(sub_lines, v_cfg, v_work)
                        if voice_wav_path and voice_dur > 1.0:
                            eff_dur = max(float(target_duration), voice_dur + 0.45)

                    v_cut_plan = _t8_build_variant_cut_plan(downloaded, base_cut_plan, eff_dur, v_idx)
                    if (not bool(snap.get("auto_shuffle_each_run"))) and (num_variants == 1 or v_idx == 0) and chosen_bgm:
                        v_bgm = chosen_bgm
                    else:
                        _other_bgms = [b for b in bgm_pool if not chosen_bgm or b.name != chosen_bgm.name] or bgm_pool
                        v_bgm = _other_bgms[(v_idx - 1) % len(_other_bgms)] if _other_bgms else chosen_bgm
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

                    # === _T7_FORCE_META_SYNC_V62_ ===
                    try:
                        import json as _m62_json
                        _loc62 = locals()
                        def _find_sd62(obj, depth=0):
                            if depth > 2: return None
                            if isinstance(obj, dict):
                                if obj.get('shopee_title') or obj.get('shopee_caption') or obj.get('sub_text'):
                                    return obj
                                for _vv in obj.values():
                                    _r = _find_sd62(_vv, depth + 1)
                                    if _r: return _r
                            return None
                        _sd62 = None
                        for _kn62 in ('sd', 'script_data', 'vsd', '_vsd', 'meta', 'script_dict'):
                            if _kn62 in _loc62:
                                _sd62 = _find_sd62(_loc62[_kn62])
                                if _sd62: break
                        if not _sd62:
                            for _kv62 in list(_loc62.values()):
                                _sd62 = _find_sd62(_kv62)
                                if _sd62: break
                        _sd62 = _sd62 or {}
                        _pn62 = str(_loc62.get('prod_name') or _loc62.get('product_name') or (_loc62.get('snap') or {}).get('product_name') or _sd62.get('product_name') or '').strip()
                        _meta62 = {
                            'product_name': _pn62,
                            'shopee_title': str(_sd62.get('shopee_title') or '').strip(),
                            'shopee_caption': str(_sd62.get('shopee_caption') or '').strip(),
                            'sub_lines': list(_sd62.get('sub_lines') or []),
                            'sub_text': str(_sd62.get('sub_text') or '').strip(),
                        }
                        if not _meta62['sub_text'] and _meta62['sub_lines']:
                            _meta62['sub_text'] = ' '.join(str(x).strip() for x in _meta62['sub_lines'] if str(x).strip())
                        try:
                            from studio_all_in_one import gdrive_sync as _gds62
                            _gds62._MC6_LIVE_META = dict(_meta62)
                        except Exception:
                            pass
                        _mdir62 = Path(__file__).resolve().parent.parent / 'outputs' / 'product_mashup'
                        _mdir62.mkdir(parents=True, exist_ok=True)
                        _mjs62 = _m62_json.dumps(_meta62, ensure_ascii=False, indent=2)
                        (_mdir62 / '_last_tab7_meta.json').write_text(_mjs62, encoding='utf-8')
                        for _val62 in list(_loc62.values()):
                            if isinstance(_val62, (str, Path)) and str(_val62).lower().endswith('.mp4'):
                                try:
                                    Path(str(_val62)).with_suffix('.meta.json').write_text(_mjs62, encoding='utf-8')
                                except Exception:
                                    pass
                    except Exception:
                        pass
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

    # === P8_USER_UNBOX_UPLOAD_START ===
    user_unbox_files = st.file_uploader(
        "📦 Video tự quay Unbox / trên tay sản phẩm (Tùy chọn — có hoặc không đều chạy)",
        type=["mp4", "mov", "mkv", "webm"],
        accept_multiple_files=True,
        key="p8_user_unbox_files",
        help="Ném 1 hoặc nhiều video bạn tự quay unbox vào đây. AI sẽ tự cắt 2–4 cảnh thật sắc nét nhất trộn vào, và VẪN tìm tải đủ số video ngoài (mặc định ≥ 5 video TikTok/YouTube) để xào nấu chung.",
    )
    if user_unbox_files:
        st.caption(f"✅ Đã chọn {len(user_unbox_files)} video tự quay Unbox — sẽ cắt 2–4 cảnh thật trộn đều cùng {int(num_videos)} video ngoài.")
    # === P8_USER_UNBOX_UPLOAD_END ===
    _t7_form_submitted = st.form_submit_button("🚀 Chạy ngầm: tải Shopee sạch / tìm video, lắp ghép & xuất biến thể", type="primary", use_container_width=True)
# === T7_NO_RELOAD_FORM_END ===
if _t7_form_submitted:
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
    # === P8_SAVE_UNBOX_SNAP_START ===
    _saved_unbox_paths: list[str] = []
    if user_unbox_files:
        _ubx_stage_dir = Path(tempfile.gettempdir()) / "t8_unbox_uploads"
        _ubx_stage_dir.mkdir(parents=True, exist_ok=True)
        _ubx_ts = time.strftime("%Y%m%d_%H%M%S")
        for _ui_i, _uf in enumerate(user_unbox_files, 1):
            try:
                _u_ext = Path(str(getattr(_uf, "name", "") or "unbox.mp4")).suffix.lower()
                if _u_ext not in (".mp4", ".mov", ".mkv", ".webm"):
                    _u_ext = ".mp4"
                _u_dst = _ubx_stage_dir / f"user_unbox_{_ubx_ts}_{_ui_i:02d}{_u_ext}"
                _u_dst.write_bytes(_uf.getvalue())
                if _u_dst.exists() and _u_dst.stat().st_size > 10_000:
                    _saved_unbox_paths.append(str(_u_dst))
            except Exception:
                pass
    # === P8_SAVE_UNBOX_SNAP_END ===
    snap_payload = {
        "product_name": product_name.strip(),
        "shopee_links_raw": str(st.session_state.get("tab8_shopee_links_raw", "") or "").strip(),
        "user_unbox_paths": _saved_unbox_paths,
        "num_videos": int(num_videos),
        "target_duration": int(target_duration),
        "num_variants": int(num_variants),
        "auto_expand_kw": bool(auto_expand_kw),
        "require_multi_video": bool(require_multi_video),
        "api_key": _get_gemini_key(gemini_key_input),
        "cfg": dict(cfg),
        "bgms": [str(x) for x in (bgms or [])],
        "chosen_bgm_path": str(chosen_bgm_path) if chosen_bgm_path else "",
        "auto_shuffle_each_run": bool(auto_shuffle_each_run),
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

# === TIKTOK_PLAYWRIGHT_HARVEST_START ===
def _tp_collect_tiktok_playwright(query: str, limit: int = 10) -> list[dict]:
    """Mo truc tiep TikTok search/discover bang Playwright Chromium de lay link /video/ID that (khong can Android)."""
    import urllib.parse as _up, unicodedata as _ud
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return []

    def _slug(s: str) -> str:
        s = _ud.normalize("NFD", s).encode("ascii", "ignore").decode("ascii").lower()
        return re.sub(r"[^a-z0-9]+", "-", s).strip("-")

    q_list = _tp_build_expanded_queries(query) if "_tp_build_expanded_queries" in globals() else [query]
    urls_to_try = []
    for q_cur in q_list[:3]:
        urls_to_try.append(f"https://www.tiktok.com/search/video?q={_up.quote_plus(q_cur)}")
        sl = _slug(q_cur)
        if sl:
            urls_to_try.append(f"https://www.tiktok.com/discover/{sl}")

    out, seen = [], set()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            ctx = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                locale="vi-VN",
            )
            page = ctx.new_page()
            for target_u in urls_to_try:
                if len(out) >= limit:
                    break
                try:
                    page.goto(target_u, wait_until="domcontentloaded", timeout=15000)
                    page.wait_for_timeout(2500)
                    page.mouse.wheel(0, 1200)
                    page.wait_for_timeout(1200)
                    hrefs = page.eval_on_selector_all(
                        "a[href*='/video/']",
                        "els => els.map(e => ({href: e.href, txt: (e.innerText || e.getAttribute('aria-label') || '').slice(0, 120)}))"
                    )
                    for item in (hrefs or []):
                        h = str(item.get("href") or "")
                        m = re.search(r"https?://(?:www\.|m\.)?tiktok\.com/@[A-Za-z0-9._-]+/video/(\d{15,22})", h)
                        if not m:
                            continue
                        vid = m.group(1)
                        if vid in seen:
                            continue
                        seen.add(vid)
                        vu = m.group(0).replace("://m.tiktok.com", "://www.tiktok.com")
                        ttl = str(item.get("txt") or query).strip() or query
                        out.append({"url": vu, "title": ttl, "author": "", "source": "tiktok_pw", "score": 0.99, "match_tier": "exact"})
                        if len(out) >= limit:
                            break
                except Exception:
                    continue
            browser.close()
    except Exception:
        pass
    return out
# === TIKTOK_PLAYWRIGHT_HARVEST_END ===
