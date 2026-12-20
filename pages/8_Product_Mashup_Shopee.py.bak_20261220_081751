from __future__ import annotations

import base64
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


# ========================== TÌM & LỌC VIDEO TIKTOK CHUẨN SẢN PHẨM ==========================

def _extract_core_tokens(query: str) -> tuple[list[str], str]:
    norm = _strip_accents(query).lower()
    raw_tokens = re.findall(r"[a-z0-9]+", norm)
    core = [t for t in raw_tokens if len(t) >= 2 and t not in _STOPWORDS_VI]
    if not core:
        core = [t for t in raw_tokens if len(t) >= 2]
    # Cụm 2 từ cuối thường là tên thương hiệu/model (ví dụ: "cari mum")
    brand_phrase = " ".join(core[-2:]) if len(core) >= 2 else (core[0] if core else norm.strip())
    return core, brand_phrase


def _score_product_match(query: str, title: str, author: str = "") -> float:
    core_tokens, brand_phrase = _extract_core_tokens(query)
    if not core_tokens:
        return 0.0
    haystack_raw = f"{title} {author}"
    haystack_norm = _strip_accents(haystack_raw).lower()
    haystack_compact = re.sub(r"[^a-z0-9]", "", haystack_norm)
    haystack_words = set(re.findall(r"[a-z0-9]+", haystack_norm))

    matched = 0
    for tok in core_tokens:
        if tok in haystack_words or tok in haystack_compact:
            matched += 1

    brand_compact = re.sub(r"[^a-z0-9]", "", brand_phrase)
    brand_hit = bool(brand_compact and len(brand_compact) >= 4 and (brand_phrase in haystack_norm or brand_compact in haystack_compact))

    ratio = matched / max(1, len(core_tokens))

    # Ngưỡng lọc chặt: loại video hoàn toàn không liên quan sản phẩm
    if len(core_tokens) == 1:
        return 1.0 if matched == 1 else 0.0
    if brand_hit:
        return min(1.0, 0.55 + 0.45 * ratio)
    min_needed = max(2, math.ceil(len(core_tokens) * 0.6))
    if matched >= min_needed:
        return round(ratio, 3)
    return 0.0


def _decode_bing_redirect(href: str) -> str:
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
            return href
    return href


def _normalize_tiktok_video_url(url: str) -> str:
    if not url:
        return ""
    url = _decode_bing_redirect(url)
    try:
        url = urllib.parse.unquote(url)
    except Exception:
        pass
    m = re.search(r"https?://(?:www\.|m\.)?tiktok\.com/@[A-Za-z0-9._-]+/video/\d+", url)
    if not m:
        return ""
    return m.group(0).replace("://m.tiktok.com", "://www.tiktok.com").split("?")[0].rstrip("/")


def _http_get_chrome(url: str, params: dict[str, Any] | None = None, timeout: int = 18) -> tuple[int, str]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8",
    }
    try:
        import primp
        for imp in ("chrome_131", "chrome_128", "chrome_120"):
            try:
                client = primp.Client(impersonate=imp, timeout=timeout)
                r = client.get(url, params=params, headers=headers)
                return int(getattr(r, "status_code", 0)), str(getattr(r, "text", ""))
            except Exception:
                continue
    except Exception:
        pass
    r = requests.get(url, params=params, headers=headers, timeout=timeout)
    return r.status_code, r.text


def _fetch_tiktok_oembed(url: str) -> tuple[str, str]:
    """Lấy tiêu đề & tên kênh THẬT từ TikTok oEmbed API để xác thực đúng sản phẩm."""
    try:
        r = requests.get(
            "https://www.tiktok.com/oembed",
            params={"url": url},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10,
        )
        if r.status_code == 200:
            jd = r.json()
            return str(jd.get("title") or "").strip(), str(jd.get("author_name") or "").strip()
    except Exception:
        pass
    return "", ""


def _search_tiktok_videos(query: str, max_results: int = 5) -> list[dict[str, Any]]:
    """
    CHỈ tìm video TikTok ĐÚNG SẢN PHẨM:
    1) TikWM Feed Search (có sẵn caption & mp4 không logo)
    2) Bing Search (chỉ bóc kết quả thật trong li.b_algo + giải mã Base64 u=a1...)
    3) DDGS (tab text & videos)
    4) Playwright system Chromium (mở thẳng tiktok.com/search/video)
    Sau đó XÁC THỰC tiêu đề thật bằng TikTok oEmbed và LỌC điểm khớp bắt buộc.
    """
    _LAST_SEARCH_ERRORS.clear()
    _LAST_REJECTED_CANDIDATES.clear()

    q_clean = re.sub(r"\s+", " ", query).strip()
    q_no_acc = _strip_accents(q_clean)
    core_tokens, brand_phrase = _extract_core_tokens(q_clean)

    candidates: dict[str, dict[str, Any]] = {}

    def _add_candidate(url: str, title: str = "", author: str = "", direct_mp4: str = "", duration: int = 0) -> None:
        u = _normalize_tiktok_video_url(url)
        if not u:
            return
        if u not in candidates:
            candidates[u] = {
                "url": u,
                "title": (title or "").strip(),
                "author": (author or "").strip(),
                "direct_mp4": direct_mp4,
                "duration": duration,
            }
        else:
            if title and not candidates[u]["title"]:
                candidates[u]["title"] = title.strip()
            if direct_mp4 and not candidates[u]["direct_mp4"]:
                candidates[u]["direct_mp4"] = direct_mp4

    # NGUỒN 1: TikWM Feed Search (giả lập Chrome TLS qua primp)
    for tq in (q_clean, q_no_acc):
        if len(candidates) >= 18:
            break
        try:
            st_code, body = _http_get_chrome(
                "https://www.tikwm.com/api/feed/search",
                params={"keywords": tq, "count": "20", "cursor": "0"},
                timeout=18,
            )
            if st_code == 200 and body.strip().startswith("{"):
                jd = json.loads(body)
                vids = ((jd or {}).get("data") or {}).get("videos") or []
                for v in vids:
                    vid_id = str(v.get("video_id") or v.get("aweme_id") or "")
                    uid = str(((v.get("author") or {}).get("unique_id")) or "")
                    play_u = str(v.get("play") or "")
                    if play_u.startswith("/"):
                        play_u = "https://www.tikwm.com" + play_u
                    if vid_id and uid:
                        _add_candidate(
                            f"https://www.tiktok.com/@{uid}/video/{vid_id}",
                            title=str(v.get("title") or ""),
                            author=str(((v.get("author") or {}).get("nickname")) or uid),
                            direct_mp4=play_u,
                            duration=int(v.get("duration") or 0),
                        )
            else:
                _LAST_SEARCH_ERRORS.append(f"TikWM search HTTP {st_code} ({tq})")
        except Exception as _etw:
            _LAST_SEARCH_ERRORS.append(f"TikWM search ({tq}): {_etw}")

    # NGUỒN 2: Bing Search — CHỈ bóc link trong li.b_algo & giải mã redirect Base64 u=a1...
    bing_queries = [
        f'site:tiktok.com "{q_clean}"',
        f'site:tiktok.com "{brand_phrase}" {q_no_acc}',
        f"site:tiktok.com {q_clean} review",
    ]
    for bq in bing_queries:
        if len(candidates) >= 24:
            break
        try:
            st_code, body = _http_get_chrome("https://www.bing.com/search", params={"q": bq, "count": "25"}, timeout=18)
            if st_code == 200 and body:
                try:
                    import lxml.html as _lh
                    tree = _lh.fromstring(body)
                    for li in tree.xpath("//li[contains(@class,'b_algo')]"):
                        links = li.xpath(".//h2//a[@href]") or li.xpath(".//a[@href]")
                        snippet = " ".join(li.xpath(".//p//text()")).strip()
                        for a in links:
                            raw_href = str(a.get("href") or "")
                            real_u = _normalize_tiktok_video_url(raw_href)
                            if real_u:
                                anchor_txt = " ".join(a.xpath(".//text()")).strip()
                                _add_candidate(real_u, title=f"{anchor_txt} {snippet}".strip())
                                break
                except Exception as _elx:
                    _LAST_SEARCH_ERRORS.append(f"Bing parse ({bq}): {_elx}")
            else:
                _LAST_SEARCH_ERRORS.append(f"Bing HTTP {st_code} ({bq})")
        except Exception as _eb:
            _LAST_SEARCH_ERRORS.append(f"Bing ({bq}): {_eb}")

    # NGUỒN 3: DDGS (text + videos, chỉ lấy trường kết quả thật)
    if len(candidates) < 12:
        try:
            from duckduckgo_search import DDGS
            with DDGS() as ddgs:
                for dq in (f'site:tiktok.com "{q_clean}"', f"site:tiktok.com {q_no_acc}", f"{q_clean} tiktok"):
                    if len(candidates) >= 24:
                        break
                    try:
                        for item in (ddgs.text(dq, max_results=15) or []):
                            u = _normalize_tiktok_video_url(str(item.get("href") or item.get("url") or ""))
                            if u:
                                _add_candidate(u, title=f"{item.get('title', '')} {item.get('body', '')}")
                    except Exception as _edt:
                        _LAST_SEARCH_ERRORS.append(f"DDGS text ({dq}): {_edt}")
                    try:
                        for item in (ddgs.videos(dq, max_results=15) or []):
                            blob = str(item.get("content") or item.get("embed_url") or item.get("url") or "")
                            u = _normalize_tiktok_video_url(blob)
                            if u:
                                _add_candidate(u, title=str(item.get("title") or ""))
                    except Exception as _edv:
                        _LAST_SEARCH_ERRORS.append(f"DDGS videos ({dq}): {_edv}")
        except Exception as _e_ddgs:
            _LAST_SEARCH_ERRORS.append(f"DDGS init: {_e_ddgs}")

    # NGUỒN 4: Playwright mở thẳng trang search TikTok nếu 3 nguồn trên chưa đủ
    if len(candidates) < max_results:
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
                page.goto(
                    f"https://www.tiktok.com/search/video?q={urllib.parse.quote(q_clean)}",
                    wait_until="domcontentloaded",
                    timeout=30000,
                )
                page.wait_for_timeout(4500)
                for _ in range(2):
                    page.mouse.wheel(0, 1200)
                    page.wait_for_timeout(1200)
                items_pw = page.eval_on_selector_all(
                    'a[href*="/video/"]',
                    "els => els.map(e => ({href: e.href || '', text: (e.innerText || e.getAttribute('title') || e.closest('div')?.innerText || '').trim()}))",
                )
                browser.close()
            for it in items_pw:
                u = _normalize_tiktok_video_url(str(it.get("href") or ""))
                if u:
                    _add_candidate(u, title=str(it.get("text") or "")[:200])
        except Exception as _e_pw:
            _LAST_SEARCH_ERRORS.append(f"Playwright TikTok: {_e_pw}")

    # BƯỚC QUYẾT ĐỊNH: Xác thực tiêu đề THẬT bằng TikTok oEmbed & lọc bắt buộc khớp sản phẩm
    verified: list[dict[str, Any]] = []
    for u, item in list(candidates.items())[:25]:
        oembed_title, oembed_author = _fetch_tiktok_oembed(u)
        real_title = oembed_title or item.get("title") or ""
        real_author = oembed_author or item.get("author") or ""
        score = _score_product_match(q_clean, real_title, real_author)
        if score <= 0.0 and item.get("title") and oembed_title:
            # Kiểm tra thêm snippet tìm kiếm nhưng chỉ khi oEmbed trả rỗng; nếu oEmbed có title mà không khớp -> loại!
            score = 0.0
        if score > 0.0:
            item["title"] = real_title[:160]
            item["author"] = real_author
            item["score"] = score
            verified.append(item)
        else:
            _LAST_REJECTED_CANDIDATES.append(f"[LOẠI - sai sản phẩm] {u} | Caption thật: {real_title[:90]}")

    verified.sort(key=lambda x: (x.get("score", 0.0), 1 if x.get("direct_mp4") else 0), reverse=True)
    return verified[:max_results]


def _download_video(item: dict[str, Any], out_path: Path) -> bool:
    url = str(item.get("url") or "")
    direct_mp4 = str(item.get("direct_mp4") or "")

    def _save_direct_mp4(mp4_url: str) -> bool:
        if not mp4_url:
            return False
        try:
            with requests.get(mp4_url, stream=True, headers={"User-Agent": "Mozilla/5.0"}, timeout=45) as r:
                if r.status_code == 200:
                    with open(out_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1024 * 256):
                            if chunk:
                                f.write(chunk)
                    return out_path.exists() and out_path.stat().st_size > 50_000
        except Exception as _ed:
            _LAST_DOWNLOAD_ERRORS.append(f"Direct MP4 ({mp4_url[:50]}): {_ed}")
        return False

    # 1. Ưu tiên link MP4 không logo có sẵn từ TikWM Search
    if direct_mp4 and _save_direct_mp4(direct_mp4):
        return True

    # 2. Tải qua yt-dlp
    err_yt = ""
    if url:
        cookies_file = ROOT_DIR / "cookies.txt"
        c_args = ["--cookies", str(cookies_file)] if (cookies_file.exists() and cookies_file.stat().st_size > 100) else []
        try:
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
            if out_path.exists() and out_path.stat().st_size > 50_000:
                return True
            err_yt = (proc.stderr or proc.stdout or "Không rõ lỗi").strip()[:250]
        except Exception as _e_dl:
            err_yt = str(_e_dl)

    # 3. Dự phòng TikWM API lấy MP4 không logo
    if url:
        try:
            st_code, body = _http_get_chrome("https://www.tikwm.com/api/", params={"url": url}, timeout=20)
            if st_code == 200 and body.strip().startswith("{"):
                jd = json.loads(body)
                play_u = ((jd or {}).get("data") or {}).get("play") or ((jd or {}).get("data") or {}).get("wmplay")
                if play_u:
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
        pos = str(cfg.get("wm_logo_pos") or "bottom_right")
        if pos == "bottom_right":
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

def _generate_shopee_script(product_name: str, raw_captions: list[str], api_key: str, slogan: str = "") -> dict[str, Any]:
    clean_prod = _sanitize_for_shopee(product_name)
    default_sub = f"{clean_prod} dùng cực mê, săn ngay giá hời hôm nay"
    if slogan:
        default_sub = f"{clean_prod} chuẩn xịn — {_sanitize_for_shopee(slogan)}"
    fallback = {
        "shopee_title": f"Review {clean_prod} chân thực - Đáng mua nhất hôm nay",
        "shopee_caption": f"Trải nghiệm thực tế {clean_prod}. Mua ngay trong giỏ hàng góc trái màn hình nhé!",
        "sub_text": default_sub,
    }
    if not api_key:
        return fallback

    prompt = (
        f"Bạn là chuyên gia Shopee Video Affiliate. Sản phẩm: {clean_prod}.\n"
        f"Tham khảo mô tả thực tế: {' | '.join(raw_captions[:4])}\n"
        "Trả về JSON duy nhất gồm 3 trường (tiếng Việt tự nhiên, TUYỆT ĐỐI KHÔNG nhắc TikTok/Douyin/Facebook/Zalo/Lazada/Tiki, không hashtag, không @):\n"
        '- "shopee_title": tiêu đề ngắn dưới 75 ký tự\n'
        '- "shopee_caption": mô tả ngắn 2 câu kêu gọi bấm giỏ hàng màu cam góc trái\n'
        '- "sub_text": lời thoại phụ đề review ngắn gọn 25-35 từ chia nhịp dễ đọc cho video 20-25 giây'
    )
    try:
        r = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}",
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=25,
        )
        if r.status_code == 200:
            txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            m = re.search(r"\{.*\}", txt, re.S)
            if m:
                jd = json.loads(m.group(0))
                return {
                    "shopee_title": _sanitize_for_shopee(str(jd.get("shopee_title") or fallback["shopee_title"])),
                    "shopee_caption": _sanitize_for_shopee(str(jd.get("shopee_caption") or fallback["shopee_caption"])),
                    "sub_text": _sanitize_for_shopee(str(jd.get("sub_text") or fallback["sub_text"])),
                }
    except Exception:
        pass
    return fallback


# ========================== DỰNG VIDEO MASHUP + SUB + LOGO + WM + BGM ==========================

def _build_mashup_video(
    video_paths: list[Path],
    out_path: Path,
    work_dir: Path,
    target_duration: int,
    sub_text: str,
    cfg: dict[str, Any],
    logo_bytes: bytes | None,
    bgm_path: Path | None,
) -> tuple[bool, str]:
    ffmpeg = _get_ffmpeg_exe()
    out_w, out_h = 720, 1280
    n = len(video_paths)
    seg_dur = max(3.0, min(8.0, target_duration / max(1, n)))

    # 1. Cắt và chuẩn hóa từng clip 9:16 + luôn đảm bảo có luồng audio 44100Hz stereo để concat không rớt tiếng
    seg_files: list[Path] = []
    for idx, vp in enumerate(video_paths):
        dur = _get_duration(vp)
        start = min(max(0.0, dur * 0.18), max(0.0, dur - seg_dur))
        actual_len = min(seg_dur, max(2.0, dur - start))
        seg_out = work_dir / f"seg_{idx:02d}.mp4"
        vf = (
            f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h},setsar=1,fps=30,format=yuv420p"
        )
        if _has_audio_stream(vp):
            cmd = [
                ffmpeg, "-y", "-ss", f"{start:.2f}", "-t", f"{actual_len:.2f}",
                "-i", str(vp),
                "-vf", vf,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "128k",
                str(seg_out),
            ]
        else:
            cmd = [
                ffmpeg, "-y", "-ss", f"{start:.2f}", "-t", f"{actual_len:.2f}",
                "-i", str(vp),
                "-f", "lavfi", "-t", f"{actual_len:.2f}", "-i", "anullsrc=r=44100:cl=stereo",
                "-map", "0:v:0", "-map", "1:a:0",
                "-vf", vf,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "128k",
                "-shortest",
                str(seg_out),
            ]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if p.returncode == 0 and seg_out.exists() and seg_out.stat().st_size > 20_000:
            seg_files.append(seg_out)

    if not seg_files:
        return False, "Không chuẩn hóa được đoạn video nguồn nào."

    # 2. Nối các đoạn video bằng concat demuxer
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
        return False, f"Lỗi nối clip: {(p_cat.stderr or '')[-300:]}"

    total_dur = _get_duration(merged_raw)

    # 3. Chuẩn bị các lớp phủ PNG (Logo góc dưới phải + Watermark chữ chạy + từng cụm Sub chuẩn vị trí TikTok)
    inputs: list[str] = ["-i", str(merged_raw)]
    v_filters: list[str] = []
    last_v = "[0:v]"
    next_idx = 1

    # 3a. Logo góc phải dưới cùng (hoặc vị trí chọn)
    lg_img = _prepare_logo_image(logo_bytes, cfg, (out_w, out_h))
    if lg_img is not None:
        lg_path = work_dir / "overlay_logo.png"
        lg_img.save(lg_path, "PNG")
        inputs += ["-i", str(lg_path)]
        m = int(cfg.get("wm_margin", 24))
        pos = str(cfg.get("wm_logo_pos") or "bottom_right")
        if pos == "bottom_right":
            pos_expr = f"W-w-{m}:H-h-{m}"
        elif pos == "bottom_left":
            pos_expr = f"{m}:H-h-{m}"
        elif pos == "top_left":
            pos_expr = f"{m}:{m}"
        else:
            pos_expr = f"W-w-{m}:{m}"
        v_filters.append(f"{last_v}[{next_idx}:v]overlay={pos_expr}:format=auto[vlg]")
        last_v = "[vlg]"
        next_idx += 1

    # 3b. Watermark chữ chạy random / quanh viền (render PNG trong suốt -> không lỗi font Linux)
    wm_img = _render_wm_text_image(cfg, (out_w, out_h))
    if wm_img is not None:
        wm_path = work_dir / "overlay_wm.png"
        wm_img.save(wm_path, "PNG")
        inputs += ["-i", str(wm_path)]
        wm_mode = str(cfg.get("wm_mode") or "Chạy random")
        if "Cố định" in wm_mode:
            x_e = "(W-w)/2"
            y_e = "H*0.14"
        elif "viền" in wm_mode.lower():
            x_e = "30+(W-w-60)*(0.5+0.48*sin(t*0.85))"
            y_e = "60+(H-h-240)*(0.5+0.48*cos(t*0.65))"
        else:
            p1, p2 = round(random.uniform(0.5, 1.8), 2), round(random.uniform(0.5, 1.8), 2)
            x_e = f"(W-w)/2+(W-w-80)*0.42*sin(t*0.75+{p1})"
            y_e = f"(H-h)/2+(H-h-260)*0.36*cos(t*0.58+{p2})"
        v_filters.append(f"{last_v}[{next_idx}:v]overlay=x='{x_e}':y='{y_e}':format=auto[vwm]")
        last_v = "[vwm]"
        next_idx += 1

    # 3c. Phụ đề chia cụm 5 từ/cụm theo đúng nhịp thời gian & vị trí sub_y_pct (86% chuẩn TikTok)
    if cfg.get("burn_sub", True) and sub_text.strip():
        chunks = _split_sub_chunks(sub_text, int(cfg.get("words_per_chunk", 5)))
        if chunks:
            slot = total_dur / len(chunks)
            for c_idx, ch in enumerate(chunks):
                sub_im = _render_sub_overlay_image(ch, cfg, (out_w, out_h))
                sp = work_dir / f"sub_{c_idx:02d}.png"
                sub_im.save(sp, "PNG")
                inputs += ["-i", str(sp)]
                t0 = max(0.0, c_idx * slot)
                t1 = min(total_dur, (c_idx + 1) * slot)
                out_lbl = f"[vs{c_idx}]"
                v_filters.append(
                    f"{last_v}[{next_idx}:v]overlay=0:0:enable='between(t,{t0:.2f},{t1:.2f})':format=auto{out_lbl}"
                )
                last_v = out_lbl
                next_idx += 1

    # 4. Xử lý âm thanh nền (BGM) đảm bảo 100% có tiếng (loop vô hạn + normalize=0)
    a_filters: list[str] = []
    audio_map = "0:a"
    if bgm_path and bgm_path.exists():
        inputs += ["-stream_loop", "-1", "-i", str(bgm_path)]
        bgm_idx = next_idx
        bgm_vol = max(0.05, min(2.0, float(cfg.get("bgm_vol", 0.40))))
        fade_out_st = max(0.5, total_dur - 0.8)
        mix_mode = str(cfg.get("bgm_mix_mode") or "Chỉ nhạc nền (Tắt tiếng gốc cho sạch)")
        if "Chỉ nhạc nền" in mix_mode:
            a_filters.append(
                f"[{bgm_idx}:a]atrim=0:{total_dur:.2f},asetpts=PTS-STARTPTS,"
                f"volume={bgm_vol:.2f},afade=t=in:d=0.35,afade=t=out:st={fade_out_st:.2f}:d=0.75[aout]"
            )
        else:
            orig_vol = max(0.0, min(1.5, float(cfg.get("orig_audio_vol", 0.18))))
            a_filters.append(f"[0:a]volume={orig_vol:.2f}[aorig]")
            a_filters.append(
                f"[{bgm_idx}:a]atrim=0:{total_dur:.2f},asetpts=PTS-STARTPTS,"
                f"volume={bgm_vol:.2f},afade=t=in:d=0.35,afade=t=out:st={fade_out_st:.2f}:d=0.75[abgm]"
            )
            a_filters.append("[aorig][abgm]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]")
        audio_map = "[aout]"

    all_filters = v_filters + a_filters
    cmd_final = [ffmpeg, "-y"] + inputs
    if all_filters:
        cmd_final += ["-filter_complex", ";".join(all_filters)]
    cmd_final += [
        "-map", last_v,
        "-map", audio_map,
        "-t", f"{total_dur:.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
        "-movflags", "+faststart",
        str(out_path),
    ]
    p_fin = subprocess.run(cmd_final, capture_output=True, text=True, timeout=240)
    if p_fin.returncode == 0 and out_path.exists() and out_path.stat().st_size > 50_000:
        return True, ""
    return False, (p_fin.stderr or p_fin.stdout or "FFmpeg lỗi không rõ")[-500:]


# ========================== GIAO DIỆN STREAMLIT ==========================

st.title("🔥 Auto Product Mashup — Shopee Affiliate Sạch")
st.caption("Chỉ cần nhập tên sản phẩm → Tự tìm đúng video TikTok của sản phẩm (lọc bằng caption thật) → Ghép 9:16 + Sub chuẩn TikTok + Logo góc dưới phải + Watermark chạy + Nhạc nền.")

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
            "top_left": "Góc trên trái",
        }
        cur_pos = str(cfg.get("wm_logo_pos") or "bottom_right")
        if cur_pos not in pos_options:
            cur_pos = "bottom_right"
        with lg_c1:
            cfg["wm_logo_pos"] = st.selectbox(
                "Vị trí Logo",
                pos_options,
                index=pos_options.index(cur_pos),
                format_func=lambda x: pos_labels[x],
            )
        with lg_c2:
            cfg["wm_logo_w"] = st.slider("Cỡ Logo (% chiều rộng)", 8, 30, int(cfg.get("wm_logo_w", 15)))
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
        bgm_names = ["🎲 Ngẫu nhiên từ kho nhạc hệ thống"] + [b.name for b in bgms]
        saved_bgm = str(cfg.get("bgm_local_name") or "")
        bgm_idx = bgm_names.index(saved_bgm) if saved_bgm in bgm_names else 0
        bgm_c1, bgm_c2, bgm_c3 = st.columns(3)
        with bgm_c1:
            picked_bgm_label = st.selectbox("Chọn nhạc nền", bgm_names, index=bgm_idx)
        with bgm_c2:
            mix_modes = ["Chỉ nhạc nền (Tắt tiếng gốc cho sạch)", "Trộn nhạc nền + tiếng gốc nhỏ"]
            cur_mix = str(cfg.get("bgm_mix_mode") or mix_modes[0])
            cfg["bgm_mix_mode"] = st.selectbox("Chế độ âm thanh", mix_modes, index=mix_modes.index(cur_mix) if cur_mix in mix_modes else 0)
        with bgm_c3:
            cfg["bgm_vol"] = st.slider("Âm lượng nhạc nền", 0.10, 1.20, float(cfg.get("bgm_vol", 0.40)), 0.05)

        if picked_bgm_label != "🎲 Ngẫu nhiên từ kho nhạc hệ thống":
            cfg["bgm_local_name"] = picked_bgm_label
        else:
            cfg["bgm_local_name"] = ""

        # Nút lưu cấu hình trực tiếp vào Preset dùng chung
        save_c1, save_c2 = st.columns([2, 1])
        with save_c1:
            save_as_name = st.text_input("Tên Preset muốn lưu đè / tạo mới", value=selected_preset)
        with save_c2:
            st.write("")
            st.write("")
            if st.button("💾 Lưu cấu hình này vào Preset", use_container_width=True):
                to_save = dict(cfg)
                if up_logo_bytes:
                    to_save["wm_logo_b64"] = base64.b64encode(up_logo_bytes).decode("ascii")
                ok_s, msg_s = _save_preset_cfg(save_as_name.strip() or selected_preset, to_save)
                if ok_s:
                    st.success(msg_s)
                else:
                    st.error(msg_s)

    with col_prev:
        st.markdown("**Xem trước bố cục 9:16**")
        preview_txt = f"{product_name.strip() or 'Sữa hạt lợi sữa Cari Mum'} dùng cực mê"
        st.image(_render_live_preview(cfg, active_logo_bytes, preview_txt), use_container_width=True)

# Chọn file BGM thực tế cho lần chạy
chosen_bgm_path: Path | None = None
if bgms:
    if cfg.get("bgm_local_name"):
        for b in bgms:
            if b.name == cfg["bgm_local_name"]:
                chosen_bgm_path = b
                break
    if chosen_bgm_path is None:
        chosen_bgm_path = random.choice(bgms)
    st.caption(f"🎵 Kho nhạc nền hệ thống: **{len(bgms)} bài** | Sẽ dùng: `{chosen_bgm_path.name}` (âm lượng `{cfg.get('bgm_vol', 0.40):.2f}`).")
else:
    st.warning("⚠️ Chưa tìm thấy file nhạc `.mp3/.wav` nào trong `assets/bgm_drops/`, `studio_all_in_one/bgm/` hoặc `bgm/`.")

# ========================== NÚT CHẠY CHÍNH ==========================

if st.button("🚀 Tìm đúng video sản phẩm trên TikTok, lắp ghép & xuất video sạch", type="primary", use_container_width=True):
    if not product_name.strip():
        st.warning("Hãy nhập tên sản phẩm trước khi chạy.")
        st.stop()

    with st.status("Đang tìm đúng video sản phẩm & dựng mashup...", expanded=True) as status:
        st.write(f"🔍 Đang tìm và xác thực caption thật trên TikTok cho: **{product_name.strip()}**...")
        items = _search_tiktok_videos(product_name.strip(), max_results=num_videos)

        if not items:
            status.update(label="Không tìm thấy video TikTok nào khớp đúng sản phẩm này.", state="error")
            st.error("Thử rút gọn tên sản phẩm về đúng **tên chính + thương hiệu** (VD: `Sữa hạt Cari Mum` hoặc `Cari Mum`).")
            if _LAST_REJECTED_CANDIDATES:
                with st.expander(f"Các video tìm thấy nhưng bị LOẠI vì sai sản phẩm ({len(_LAST_REJECTED_CANDIDATES)})", expanded=True):
                    for rj in _LAST_REJECTED_CANDIDATES[:12]:
                        st.code(rj)
            if _LAST_SEARCH_ERRORS:
                with st.expander("Chi tiết lỗi kỹ thuật nguồn tìm kiếm", expanded=False):
                    for err in _LAST_SEARCH_ERRORS:
                        st.code(err)
            st.stop()

        st.success(f"Đã tìm & xác thực đúng **{len(items)} video TikTok** của sản phẩm:")
        for idx, it in enumerate(items, 1):
            st.markdown(f"- **Video {idx}** (khớp `{int(it.get('score', 0)*100)}%`): {it.get('title') or '(không tiêu đề)'} — [Link]({it.get('url')})")

        work_dir = Path(tempfile.mkdtemp(prefix="shopee_mashup_"))
        _LAST_DOWNLOAD_ERRORS.clear()
        downloaded: list[Path] = []
        raw_captions: list[str] = []

        for idx, it in enumerate(items, 1):
            st.write(f"⬇️ Đang tải video {idx}/{len(items)}: {str(it.get('title') or '')[:65]}...")
            dest = work_dir / f"src_{idx:02d}.mp4"
            if _download_video(it, dest):
                downloaded.append(dest)
                if it.get("title"):
                    raw_captions.append(str(it["title"]))

        if not downloaded:
            status.update(label="Không tải được video nào (xem chi tiết lỗi bên dưới).", state="error")
            if _LAST_DOWNLOAD_ERRORS:
                with st.expander("Chi tiết lỗi tải video", expanded=True):
                    for e in _LAST_DOWNLOAD_ERRORS:
                        st.code(e)
            st.stop()

        st.write("✍️ Đang tạo tiêu đề, mô tả & phụ đề Shopee sạch...")
        api_key = _get_gemini_key(gemini_key_input)
        script_data = _generate_shopee_script(
            product_name.strip(),
            raw_captions,
            api_key,
            slogan=str(cfg.get("channel_slogan") or ""),
        )

        st.write(f"🎬 Đang ghép {len(downloaded)} clip 9:16 + Sub chuẩn TikTok ({cfg.get('sub_y_pct')}%) + Logo góc dưới phải + Watermark + Nhạc nền...")
        out_mp4 = work_dir / f"shopee_mashup_{int(time.time())}.mp4"
        ok_build, err_build = _build_mashup_video(
            video_paths=downloaded,
            out_path=out_mp4,
            work_dir=work_dir,
            target_duration=target_duration,
            sub_text=script_data["sub_text"],
            cfg=cfg,
            logo_bytes=active_logo_bytes,
            bgm_path=chosen_bgm_path,
        )

        if not ok_build:
            status.update(label="Lỗi khi ghép video bằng FFmpeg.", state="error")
            st.code(err_build)
            st.stop()

        status.update(label="✅ Hoàn thành video Shopee Affiliate sạch!", state="complete")

    res_c1, res_c2 = st.columns([1, 1.3])
    with res_c1:
        st.video(str(out_mp4))
        st.download_button(
            "⬇️ Tải video MP4 về máy",
            data=out_mp4.read_bytes(),
            file_name=f"shopee_mashup_{re.sub(r'[^a-zA-Z0-9]+', '_', _strip_accents(product_name))[:32]}.mp4",
            mime="video/mp4",
            use_container_width=True,
        )
    with res_c2:
        st.subheader("Thông tin đăng Shopee Video (đã làm sạch)")
        st.text_input("Tiêu đề Shopee", value=script_data["shopee_title"])
        st.text_area("Mô tả / Caption Shopee", value=script_data["shopee_caption"], height=100)
        st.text_area("Phụ đề đã chèn vào video", value=script_data["sub_text"], height=80)
        csv_buf = io.StringIO()
        w_csv = csv.writer(csv_buf)
        w_csv.writerow(["product_name", "shopee_title", "shopee_caption", "sub_text", "source_urls"])
        w_csv.writerow([
            product_name.strip(),
            script_data["shopee_title"],
            script_data["shopee_caption"],
            script_data["sub_text"],
            " | ".join(it["url"] for it in items),
        ])
        st.download_button(
            "📄 Tải file CSV nội dung đăng",
            data=csv_buf.getvalue().encode("utf-8-sig"),
            file_name="shopee_mashup_metadata.csv",
            mime="text/csv",
        )