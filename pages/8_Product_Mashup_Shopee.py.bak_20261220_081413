from __future__ import annotations

import csv
import io
import json
import os
import sys
import random
import re
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path
from typing import Any

import requests
import streamlit as st

st.set_page_config(page_title="Auto Product Mashup (Shopee Aff)", page_icon="🔥", layout="wide")

BGM_DIR = Path("assets/bgm_drops")
PRESET_FILE = Path("remix_presets.json")
DEFAULT_GDRIVE_FOLDER_ID = "1Tu7BK4j73RS2eKnG9cHVgrKTvibTS-md"

_BAN_SHOPEE_WORDS = [
    r"\btik\s*tok\b", r"\btiktokshop\b", r"\btiktok\s*shop\b", r"\btt\b",
    r"\bdouyin\b", r"\bfyp\b", r"\bfor\s*you\s*page\b", r"\bfor\s*you\b",
    r"\bxuhuong\b", r"\bxu\s*huong\b", r"\bxu\s*hướng\b", r"\bviral\b",
    r"\bgiỏ\s*hàng\s*vàng\b", r"\bgio\s*hang\s*vang\b", r"\bgóc\s*trái\s*màn\s*hình\b",
    r"\bgoc\s*trai\s*man\s*hinh\b", r"\bnhấn\s*vào\s*giỏ\b", r"\blink\s*bio\b",
    r"\bfacebook\b", r"\bfb\b", r"\bzalo\b", r"\binstagram\b", r"\byoutube\b",
    r"\b0\d{8,10}\b", r"@[a-zA-Z0-9._-]+", r"https?://\S+",
]


def _load_shared_watermark_preset() -> dict[str, Any]:
    """Đọc cấu hình watermark/logo mặc định từ remix_presets.json (dùng chung với các tab trước)."""
    defaults: dict[str, Any] = {
        "watermark_text": "GiaDinhSuDo",
        "watermark_opacity": 0.45,
        "watermark_fontsize": 34,
        "watermark_random_move": True,
        "logo_opacity": 0.85,
        "logo_width": 160,
        "sub_fontsize": 38,
        "font_path": "",
    }
    if PRESET_FILE.exists():
        try:
            raw = json.loads(PRESET_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                # Hỗ trợ cả dạng dict phẳng lẫn dict lồng theo tên preset
                src = raw.get("default") if isinstance(raw.get("default"), dict) else raw
                for k_map, d_key in [
                    (("watermark_text", "wm_text", "watermark"), "watermark_text"),
                    (("watermark_opacity", "wm_opacity", "opacity"), "watermark_opacity"),
                    (("watermark_fontsize", "wm_fontsize", "wm_size"), "watermark_fontsize"),
                    (("logo_opacity",), "logo_opacity"),
                    (("logo_width", "logo_size"), "logo_width"),
                    (("sub_fontsize", "subtitle_fontsize"), "sub_fontsize"),
                    (("font_path", "font"), "font_path"),
                ]:
                    for k in k_map:
                        if k in src and src[k] not in (None, ""):
                            defaults[d_key] = src[k]
                            break
        except Exception as _e:
            _LAST_SEARCH_ERRORS.append(f"tikwm ({q}): {_e}")
    # Ép mặc định tên thương hiệu theo quy mẫu tool
    if not str(defaults.get("watermark_text", "")).strip():
        defaults["watermark_text"] = "GiaDinhSuDo"
    return defaults


def _find_vietnamese_font(preferred: str = "") -> str:
    """Tìm font hỗ trợ tiếng Việt có sẵn trên máy Windows/Linux để FFmpeg drawtext không lỗi dấu."""
    candidates = []
    if preferred:
        candidates.append(Path(preferred))
    candidates += [
        Path("assets/fonts/Roboto-Bold.ttf"),
        Path("assets/fonts/Montserrat-Bold.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/segoeuib.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ]
    for p in candidates:
        if p.exists():
            return p.resolve().as_posix().replace(":", r"\:")
    return ""


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").replace("đ", "d").replace("Đ", "D")


def _sanitize_for_shopee(text: str) -> str:
    s = str(text or "")
    for pat in _BAN_SHOPEE_WORDS:
        s = re.sub(pat, " ", s, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", s).strip(" -|•.,;:")


def _get_gemini_key(user_key: str) -> str:
    if user_key and user_key.strip():
        return user_key.strip()
    try:
        for k in ("GEMINI_API_KEY", "gemini_api_key"):
            if k in st.secrets and str(st.secrets[k]).strip():
                return str(st.secrets[k]).strip()
    except Exception:
        pass
    return os.environ.get("GEMINI_API_KEY", "").strip()


def _list_bgms() -> list[Path]:
    if not BGM_DIR.exists():
        return []
    return sorted([p for p in BGM_DIR.glob("*.mp3") if p.stat().st_size > 10_000])


_LAST_SEARCH_ERRORS: list[str] = []
_LAST_DOWNLOAD_ERRORS: list[str] = []


def _extract_tiktok_urls(text: str) -> list[str]:
    import urllib.parse
    if not text:
        return []
    candidates = [text]
    try:
        candidates.append(urllib.parse.unquote(text))
    except Exception:
        pass
    out: list[str] = []
    seen: set[str] = set()
    for blob in candidates:
        for m in re.findall(r"https?://(?:www\.|m\.)?tiktok\.com/@[A-Za-z0-9._-]+/video/\d+", blob):
            u = m.replace("://m.tiktok.com", "://www.tiktok.com").split("?")[0].rstrip("/")
            if u not in seen:
                seen.add(u)
                out.append(u)
    return out


def _http_get_chrome(url: str, params: dict[str, Any] | None = None, timeout: int = 20) -> tuple[int, str]:
    """Gửi GET giả lập trình duyệt Chrome (ưu tiên primp để vượt chống bot, fallback requests)."""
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


def _search_tiktok_videos(query: str, max_results: int = 5) -> list[dict[str, str]]:
    """CHỈ tìm video TikTok (3 lớp: Bing TLS-Chrome -> DDGS Videos+Text -> Playwright system Chromium)."""
    _LAST_SEARCH_ERRORS.clear()
    import urllib.parse
    q_clean = re.sub(r"\s+", " ", query).strip()
    q_no_acc = _strip_accents(q_clean)
    seen_urls: set[str] = set()
    found: list[dict[str, str]] = []

    def _add_item(url: str, title: str = "") -> None:
        if url and url not in seen_urls and len(found) < max_results:
            seen_urls.add(url)
            found.append({
                "title": (title or q_clean)[:120],
                "url": url,
                "author": "",
                "duration": "0",
            })

    # LỚP 1: Bing Search & Bing Videos (ổn định trên IP Cloud, không bị TikTok CAPTCHA)
    bing_queries = [
        f'site:tiktok.com/video "{q_clean}"',
        f"site:tiktok.com {q_clean}",
        f"site:tiktok.com {q_no_acc} review",
    ]
    for bq in bing_queries:
        if len(found) >= max_results:
            break
        for endpoint in ("https://www.bing.com/search", "https://www.bing.com/videos/search"):
            if len(found) >= max_results:
                break
            try:
                st_code, body = _http_get_chrome(endpoint, params={"q": bq, "count": "20"}, timeout=18)
                if st_code == 200:
                    for u in _extract_tiktok_urls(body):
                        _add_item(u, f"{q_clean} (TikTok)")
                else:
                    _LAST_SEARCH_ERRORS.append(f"Bing {st_code} ({bq})")
            except Exception as _eb:
                _LAST_SEARCH_ERRORS.append(f"Bing ({bq}): {_eb}")

    if len(found) >= max_results:
        return found[:max_results]

    # LỚP 2: DDGS (cả tab Videos lẫn Text, lọc đúng link tiktok.com/@.../video/...)
    try:
        from duckduckgo_search import DDGS
        with DDGS() as ddgs:
            for dq in (f"{q_clean} tiktok", f"site:tiktok.com {q_clean}", f"site:tiktok.com {q_no_acc}"):
                if len(found) >= max_results:
                    break
                try:
                    for item in (ddgs.videos(dq, max_results=15) or []):
                        blob = " ".join(str(item.get(k) or "") for k in ("content", "embed_url", "url", "href"))
                        for u in _extract_tiktok_urls(blob):
                            _add_item(u, str(item.get("title") or q_clean))
                except Exception as _edv:
                    _LAST_SEARCH_ERRORS.append(f"DDGS videos ({dq}): {_edv}")
                try:
                    for item in (ddgs.text(dq, max_results=15) or []):
                        blob = " ".join(str(item.get(k) or "") for k in ("href", "url", "body"))
                        for u in _extract_tiktok_urls(blob):
                            _add_item(u, str(item.get("title") or q_clean))
                except Exception as _edt:
                    _LAST_SEARCH_ERRORS.append(f"DDGS text ({dq}): {_edt}")
    except Exception as _e_ddgs:
        _LAST_SEARCH_ERRORS.append(f"DDGS init: {_e_ddgs}")

    if len(found) >= max_results:
        return found[:max_results]

    # LỚP 3: Playwright ưu tiên dùng Chromium hệ thống (/usr/bin/chromium từ packages.txt)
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
            search_url = f"https://www.tiktok.com/search/video?q={urllib.parse.quote(q_clean)}"
            page.goto(search_url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(4500)
            for _ in range(2):
                page.mouse.wheel(0, 1200)
                page.wait_for_timeout(1200)
            html_content = page.content()
            browser.close()
        for u in _extract_tiktok_urls(html_content):
            _add_item(u, f"{q_clean} (TikTok)")
    except Exception as _e_pw:
        _LAST_SEARCH_ERRORS.append(f"Playwright TikTok: {_e_pw}")

    return found[:max_results]


def _download_video(item: dict[str, str], out_path: Path) -> bool:
    url = item.get("url", "")
    if not url:
        return False

    def _save_direct_mp4(mp4_url: str) -> bool:
        try:
            with requests.get(mp4_url, stream=True, headers={"User-Agent": "Mozilla/5.0"}, timeout=40) as r:
                if r.status_code == 200:
                    with open(out_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1024 * 256):
                            if chunk:
                                f.write(chunk)
                    return out_path.exists() and out_path.stat().st_size > 50_000
        except Exception as _ed:
            _LAST_DOWNLOAD_ERRORS.append(f"Direct ({mp4_url[:50]}): {_ed}")
        return False

    if "tikwm.com" in url or url.endswith(".mp4"):
        if _save_direct_mp4(url):
            return True

    # 1. Tải TikTok qua yt-dlp
    cookies_file = Path("cookies.txt")
    c_args = ["--cookies", str(cookies_file)] if (cookies_file.exists() and cookies_file.stat().st_size > 100) else []
    try:
        cmd = [
            sys.executable, "-m", "yt_dlp",
            *c_args,
            "--force-ipv4",
            "-f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
            "--merge-output-format", "mp4",
            "--no-playlist",
            "--no-warnings",
            "-o", str(out_path),
            url,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        if out_path.exists() and out_path.stat().st_size > 50_000:
            return True
        err_yt = (proc.stderr or proc.stdout or "Không rõ lỗi").strip()[:260]
    except Exception as _e_dl:
        err_yt = str(_e_dl)

    # 2. Dự phòng lấy link MP4 không watermark qua TikWM API (dùng primp giả lập Chrome)
    try:
        st_code, body = _http_get_chrome("https://www.tikwm.com/api/", params={"url": url}, timeout=20)
        if st_code == 200:
            jd = json.loads(body)
            play_u = ((jd or {}).get("data") or {}).get("play") or ((jd or {}).get("data") or {}).get("wmplay")
            if play_u:
                if play_u.startswith("/"):
                    play_u = "https://www.tikwm.com" + play_u
                if _save_direct_mp4(play_u):
                    return True
    except Exception as _e_tw:
        err_yt = f"{err_yt} | tikwm fallback: {_e_tw}"

    _LAST_DOWNLOAD_ERRORS.append(f"yt-dlp ({url[:60]}): {err_yt}")
    return False

def _get_duration(path: Path) -> float:
    try:
        p = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=15,
        )
        return max(0.0, float(p.stdout.strip() or 0.0))
    except Exception:
        return 0.0


def _generate_shopee_script(product_name: str, raw_captions: list[str], api_key: str) -> dict[str, Any]:
    fallback_title = _sanitize_for_shopee(f"Review nhanh {product_name} đáng mua nhất hiện nay") + " #giadinhsudo"
    fallback_sub = _sanitize_for_shopee(f"Ai đang tìm {product_name} thì tham khảo ngay mẫu này, dùng rất tiện lợi.")
    fallback_tags = "#giadung #review #tienich #sanphamhot #giadinhsudo"
    if not api_key:
        return {"title": fallback_title, "sub_text": fallback_sub, "hashtags": fallback_tags}

    joined = "\n".join([f"- {_sanitize_for_shopee(c)}" for c in raw_captions if c])[:1200]
    prompt = (
        "Bạn là chuyên gia làm video ngắn Shopee Video Affiliate.\n"
        f"Tên sản phẩm: {product_name}\n"
        f"Thông tin tham khảo từ các video gốc:\n{joined}\n\n"
        "YÊU CẦU BẮT BUỘC:\n"
        "1. TUYỆT ĐỐI KHÔNG chứa từ nào liên quan TikTok, Douyin, FYP, xuhuong, giỏ hàng vàng, góc trái màn hình, @username, SĐT, Zalo, Facebook.\n"
        "2. Viết lại 1 câu sub/thuyết minh ngắn (sub_text, 12-20 từ) hấp dẫn, tự nhiên để chèn trực tiếp lên video.\n"
        "3. Viết 1 tiêu đề đăng Shopee (title, 10-18 từ, không chứa hashtag).\n"
        "4. Chọn 4-6 hashtag CHUNG CHUNG về sản phẩm/công dụng/đời sống (hashtags).\n"
        'Chỉ trả về DUY NHẤT JSON: {"title": "...", "sub_text": "...", "hashtags": ["tag1", "tag2"]}'
    )
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent?key={api_key}"
        r = requests.post(
            url,
            json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.4}},
            timeout=25,
        )
        if r.status_code == 200:
            txt = (
                (r.json() or {}).get("candidates", [{}])[0]
                .get("content", {}).get("parts", [{}])[0]
                .get("text", "")
            )
            m = re.search(r"\{.*?\}", txt, re.S)
            if m:
                jd = json.loads(m.group(0))
                t_out = _sanitize_for_shopee(str(jd.get("title") or "")) or fallback_title
                if "#giadinhsudo" not in t_out.lower():
                    t_out = f"{t_out} #giadinhsudo"
                s_out = _sanitize_for_shopee(str(jd.get("sub_text") or "")) or fallback_sub
                tags_raw = jd.get("hashtags") or []
                clean_tags = []
                for h in tags_raw:
                    hc = re.sub(r"[^a-zA-Z0-9À-ỹ_]", "", str(h).replace("#", "")).strip()
                    if hc and hc.lower() != "giadinhsudo" and not any(b in hc.lower() for b in ("tiktok", "fyp", "xuhuong", "douyin")):
                        clean_tags.append(f"#{hc}")
                tags_str = " ".join(clean_tags[:6] + ["#giadinhsudo"]) if clean_tags else fallback_tags
                return {"title": t_out, "sub_text": s_out, "hashtags": tags_str}
    except Exception:
        pass
    return {"title": fallback_title, "sub_text": fallback_sub, "hashtags": fallback_tags}


def _build_mashup_video(
    clips: list[Path],
    out_mp4: Path,
    work_dir: Path,
    sec_per_clip: float,
    bgm_path: Path | None,
    sub_text: str,
    watermark_text: str,
    wm_opacity: float,
    wm_fontsize: int,
    wm_random_move: bool,
    logo_path: Path | None,
    logo_opacity: float,
    logo_width: int,
    sub_fontsize: int,
    font_path: str,
) -> bool:
    seg_paths: list[Path] = []
    for idx, cp in enumerate(clips):
        dur = _get_duration(cp)
        if dur < 1.5:
            continue
        take = min(sec_per_clip, dur - 0.5)
        start = random.uniform(0.0, max(0.0, dur - take - 0.5))
        seg_out = work_dir / f"seg_{idx:02d}.mp4"
        flip = "hflip," if idx % 2 == 1 else ""
        vf = f"{flip}scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p"
        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{start:.2f}",
            "-t", f"{take:.2f}",
            "-i", str(cp),
            "-vf", vf,
            "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
            str(seg_out),
        ]
        subprocess.run(cmd, capture_output=True, timeout=90)
        if seg_out.exists() and seg_out.stat().st_size > 20_000:
            seg_paths.append(seg_out)

    if not seg_paths:
        return False

    concat_txt = work_dir / "concat.txt"
    concat_txt.write_text("\n".join([f"file '{p.resolve().as_posix()}'" for p in seg_paths]), encoding="utf-8")
    merged_raw = work_dir / "merged_raw.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(merged_raw)],
        capture_output=True, timeout=60,
    )
    if not merged_raw.exists() or merged_raw.stat().st_size < 30_000:
        return False

    total_dur = _get_duration(merged_raw)
    inputs = ["-i", str(merged_raw)]
    v_filters: list[str] = []
    last_v = "[0:v]"
    in_idx = 1

    # Chèn logo ảnh PNG kèm độ mờ đồng bộ với các tab khác
    if logo_path and logo_path.exists():
        inputs += ["-i", str(logo_path)]
        v_filters.append(
            f"[{in_idx}:v]format=rgba,colorchannelmixer=aa={logo_opacity:.2f},scale={logo_width}:-1[lg];"
            f"{last_v}[lg]overlay=W-w-36:36[vlg]"
        )
        last_v = "[vlg]"
        in_idx += 1

    font_opt = f"fontfile='{font_path}':" if font_path else ""
    safe_wm = watermark_text.replace("'", "").replace(":", " ").strip()
    safe_sub = sub_text.replace("'", "").replace(":", " ").strip()[:90]
    draw_parts = []
    if safe_wm:
        if wm_random_move:
            # Chạy random mượt các vùng an toàn trên màn hình (mỗi ~2.5 giây nhảy vị trí 1 lần)
            x_expr = "if(lt(mod(t\\,10)\\,2.5)\\,60\\,if(lt(mod(t\\,10)\\,5)\\,w-tw-60\\,if(lt(mod(t\\,10)\\,7.5)\\,(w-tw)/2\\,80)))"
            y_expr = "if(lt(mod(t\\,10)\\,2.5)\\,140\\,if(lt(mod(t\\,10)\\,5)\\,h/2-th\\,if(lt(mod(t\\,10)\\,7.5)\\,280\\,h-420)))"
        else:
            x_expr = "36"
            y_expr = "42"
        draw_parts.append(
            f"drawtext={font_opt}text='{safe_wm}':fontcolor=white@{wm_opacity:.2f}:fontsize={wm_fontsize}:x={x_expr}:y={y_expr}:shadowcolor=black@0.45:shadowx=2:shadowy=2"
        )
    if safe_sub:
        draw_parts.append(
            f"drawtext={font_opt}text='{safe_sub}':fontcolor=yellow:fontsize={sub_fontsize}:x=(w-text_w)/2:y=h-220:box=1:boxcolor=black@0.55:boxborderw=12"
        )
    if draw_parts:
        v_filters.append(f"{last_v}{','.join(draw_parts)}[vout]")
        last_v = "[vout]"

    audio_map = []
    if bgm_path and bgm_path.exists():
        inputs += ["-stream_loop", "-1", "-i", str(bgm_path)]
        audio_map = ["-map", f"{in_idx}:a:0", "-shortest", "-c:a", "aac", "-b:a", "128k"]

    cmd_final = ["ffmpeg", "-y"] + inputs
    if v_filters:
        cmd_final += ["-filter_complex", ";".join(v_filters), "-map", last_v]
    else:
        cmd_final += ["-map", "0:v:0"]
    cmd_final += audio_map + [
        "-t", f"{max(1.0, total_dur):.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-movflags", "+faststart",
        str(out_mp4),
    ]
    subprocess.run(cmd_final, capture_output=True, timeout=120)
    return out_mp4.exists() and out_mp4.stat().st_size > 50_000


def _upload_to_gdrive(file_path: Path, mime_type: str = "video/mp4") -> str | None:
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError:
        return None
    sa_info = None
    try:
        if "gdrive_service_account_json" in st.secrets:
            raw_sa = st.secrets["gdrive_service_account_json"]
            sa_info = json.loads(raw_sa) if isinstance(raw_sa, str) else dict(raw_sa)
        elif Path("config/gdrive_service_account.json").exists():
            sa_info = json.loads(Path("config/gdrive_service_account.json").read_text(encoding="utf-8"))
    except Exception:
        sa_info = None
    if not sa_info:
        return None
    folder_id = st.secrets.get("gdrive_folder_id", DEFAULT_GDRIVE_FOLDER_ID)
    creds = service_account.Credentials.from_service_account_info(sa_info, scopes=["https://www.googleapis.com/auth/drive.file"])
    svc = build("drive", "v3", credentials=creds, cache_discovery=False)
    media = MediaFileUpload(str(file_path), mimetype=mime_type, resumable=True)
    created = svc.files().create(body={"name": file_path.name, "parents": [folder_id]}, media_body=media, fields="id,webViewLink").execute()
    return created.get("webViewLink") or created.get("id")


# ================= GIAO DIỆN CHÍNH =================
shared_wm = _load_shared_watermark_preset()
resolved_font = _find_vietnamese_font(str(shared_wm.get("font_path") or ""))

st.title("🔥 Auto Product Mashup → Video Shopee Affiliate")
st.caption("Chỉ cần nhập tên sản phẩm → tự tìm 4–5 video TikTok → tải & lắp ghép thành 1 video mới → tự viết Sub sạch Shopee, đóng Watermark GiaDinhSuDo chạy random & Logo.")

c1, c2 = st.columns([2, 1])
with c1:
    product_query = st.text_input("Tên sản phẩm cần làm video", placeholder="VD: Sữa hạt lợi sữa Cari Mum")
    manual_links_raw = st.text_area(
        "Link TikTok dự phòng (tùy chọn — dán mỗi dòng 1 link nếu muốn tự chọn video)",
        height=90,
        placeholder="https://www.tiktok.com/@.../video/...\nhttps://vt.tiktok.com/...",
    )
    gemini_key_in = st.text_input("Gemini API Key (để trống sẽ tự lấy từ secrets/env)", type="password")
with c2:
    num_videos = st.slider("Số video TikTok tải về để ghép", min_value=2, max_value=6, value=4)
    sec_per_clip = st.slider("Số giây lấy từ mỗi video", min_value=2.0, max_value=8.0, value=4.5, step=0.5)

with st.expander("🎨 Cấu hình Watermark & Logo (đồng bộ quy mẫu chung)", expanded=True):
    w1, w2, w3 = st.columns([2, 1, 1])
    with w1:
        wm_text = st.text_input("Watermark chữ", value=str(shared_wm["watermark_text"]))
        wm_random_move = st.checkbox("Chạy random trên màn hình", value=bool(shared_wm["watermark_random_move"]))
    with w2:
        wm_opacity = st.slider("Độ mờ Watermark", 0.1, 1.0, float(shared_wm["watermark_opacity"]), 0.05)
        wm_fontsize = st.number_input("Cỡ chữ Watermark", 18, 72, int(shared_wm["watermark_fontsize"]))
    with w3:
        logo_opacity = st.slider("Độ mờ Logo", 0.1, 1.0, float(shared_wm["logo_opacity"]), 0.05)
        logo_width = st.number_input("Chiều rộng Logo (px)", 80, 360, int(shared_wm["logo_width"]))
    logo_upload = st.file_uploader("Logo PNG đè góc phải (tùy chọn)", type=["png", "jpg", "jpeg"])

bgm_list = _list_bgms()
st.caption(f"Kho nhạc nền cao trào (`assets/bgm_drops/`): **{len(bgm_list)}** bài.")

if st.button("🚀 Tìm video, lắp ghép & xuất video Shopee sạch", type="primary", use_container_width=True):
    if not product_query.strip():
        st.warning("Vui lòng nhập tên sản phẩm trước.")
        st.stop()

    api_key = _get_gemini_key(gemini_key_in)
    with tempfile.TemporaryDirectory() as td:
        work_dir = Path(td)
        status = st.status("Đang tìm & xử lý video sản phẩm...", expanded=True)

        status.write(f"🔍 Đang tìm {num_videos} video TikTok cho: **{product_query}**...")
        _manual_urls = [ln.strip() for ln in (manual_links_raw or "").splitlines() if ln.strip().startswith("http")]
        if _manual_urls:
            items = [{"title": f"{product_query.strip()} (#{i+1})", "url": u, "author": "", "duration": "0"} for i, u in enumerate(_manual_urls[:num_videos])]
            status.write(f"📌 Dùng {len(items)} link TikTok bạn đã dán trực tiếp.")
        else:
            items = _search_tiktok_videos(product_query.strip(), max_results=num_videos)
        if not items:
            status.update(label="Không tìm thấy video phù hợp trên TikTok.", state="error")
            st.error("Thử rút gọn tên sản phẩm (bỏ từ phụ) hoặc dán trực tiếp 3–5 link TikTok vào ô dự phòng bên trên.")
            if _LAST_SEARCH_ERRORS:
                with st.expander("Chi tiết lỗi kỹ thuật (để kiểm tra)"):
                    for _err in _LAST_SEARCH_ERRORS:
                        st.code(_err)
            st.stop()

        _LAST_DOWNLOAD_ERRORS.clear()
        downloaded: list[Path] = []
        raw_caps: list[str] = []
        for idx, it in enumerate(items, start=1):
            status.write(f"⬇️ Đang tải video {idx}/{len(items)}: {it['title'][:60]}...")
            out_p = work_dir / f"src_{idx:02d}.mp4"
            if _download_video(it, out_p):
                downloaded.append(out_p)
                raw_caps.append(it.get("title", ""))
            time.sleep(0.4)

        if not downloaded:
            status.update(label="Không tải được video nào (xem chi tiết lỗi bên dưới).", state="error")
            if _LAST_DOWNLOAD_ERRORS:
                with st.expander("Chi tiết lỗi tải video", expanded=True):
                    for _err in _LAST_DOWNLOAD_ERRORS:
                        st.code(_err)
            st.stop()

        status.write("🧠 Đang tạo sub sạch Shopee, tiêu đề (#giadinhsudo) & hashtag chung...")
        meta = _generate_shopee_script(product_query.strip(), raw_caps, api_key)

        logo_p = None
        if logo_upload is not None:
            logo_p = work_dir / "logo.png"
            logo_p.write_bytes(logo_upload.getvalue())

        chosen_bgm = random.choice(bgm_list) if bgm_list else None
        out_mp4 = work_dir / f"shopee_mashup_{int(time.time())}.mp4"
        status.write(f"🎬 Đang xào nấu & lắp ghép {len(downloaded)} video thành 1 video mới (9:16)...")
        ok = _build_mashup_video(
            clips=downloaded,
            out_mp4=out_mp4,
            work_dir=work_dir,
            sec_per_clip=sec_per_clip,
            bgm_path=chosen_bgm,
            sub_text=meta["sub_text"],
            watermark_text=wm_text,
            wm_opacity=float(wm_opacity),
            wm_fontsize=int(wm_fontsize),
            wm_random_move=bool(wm_random_move),
            logo_path=logo_p,
            logo_opacity=float(logo_opacity),
            logo_width=int(logo_width),
            sub_fontsize=int(shared_wm["sub_fontsize"]),
            font_path=resolved_font,
        )

        if not ok:
            status.update(label="Lỗi khi ghép video bằng FFmpeg.", state="error")
            st.stop()

        mp4_bytes = out_mp4.read_bytes()
        drive_link = None
        try:
            drive_link = _upload_to_gdrive(out_mp4, mime_type="video/mp4")
        except Exception:
            drive_link = None

        status.update(label=f"✅ Hoàn tất! Đã ghép từ {len(downloaded)} video TikTok.", state="complete")

        st.video(mp4_bytes)
        st.download_button(
            f"📥 Tải video MP4 ({len(mp4_bytes)/1024/1024:.1f} MB)",
            data=mp4_bytes,
            file_name=out_mp4.name,
            mime="video/mp4",
            use_container_width=True,
        )
        if drive_link:
            st.success(f"☁️ Đã tự động đẩy lên Google Drive: {drive_link}")

        st.subheader("🛒 Nội dung SẠCH đăng Shopee Affiliate")
        row = {
            "Tên sản phẩm": product_query.strip(),
            "Tiêu đề đăng Shopee": meta["title"],
            "Hashtag chung sạch": meta["hashtags"],
            "Sub đã chèn": meta["sub_text"],
            "Nhạc nền": chosen_bgm.name if chosen_bgm else "Không nhạc",
        }
        st.dataframe([row], use_container_width=True, hide_index=True)

        csv_buf = io.StringIO()
        w = csv.DictWriter(csv_buf, fieldnames=list(row.keys()))
        w.writeheader()
        w.writerow(row)
        st.download_button(
            "📄 Tải metadata Shopee (.csv)",
            data=csv_buf.getvalue().encode("utf-8-sig"),
            file_name="shopee_mashup_meta.csv",
            mime="text/csv",
            use_container_width=True,
        )