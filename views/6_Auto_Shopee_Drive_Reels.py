import base64
import html as _html
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
import streamlit as st
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
PRESETS_DIR = ROOT / "presets"
PRESETS_DIR.mkdir(parents=True, exist_ok=True)

CFG_PATH = PRESETS_DIR / "shopee_drive_cfg.json"
HISTORY_PATH = PRESETS_DIR / "shopee_drive_history.json"
LIVE_AFF_PATH = PRESETS_DIR / "shopee_aff_links_live.txt"
PENDING_DAT = PRESETS_DIR / "pending_fb_comments.dat"
SECRETS_FILES = [
    PRESETS_DIR / "BACKUP_CONFIG_DO_NOT_DELETE.dat",
    PRESETS_DIR / "runtime_secrets.dat",
]

GRAPH_BASE = "https://graph.facebook.com/v21.0"
VN_TZ = timezone(timedelta(hours=7))
DEFAULT_PAGE_ID = "102659762922107"
DEFAULT_PAGE_NAME = "Gia Đình Su Đô"


# ==================== VAULT & GITHUB SYNC ====================
def _load_vault() -> dict:
    vault = {}
    for fp in SECRETS_FILES:
        if not fp.exists():
            continue
        try:
            raw = fp.read_text(encoding="utf-8", errors="ignore").strip()
            if raw.startswith("GITCFG:"):
                obj = json.loads(base64.b64decode(raw[7:][::-1]).decode("utf-8"))
                if isinstance(obj, dict):
                    vault.update(obj)
        except Exception:
            pass
    for k in (
        "FB_PAGE_ID",
        "FB_PAGE_ACCESS_TOKEN",
        "GITHUB_PRESET_TOKEN",
        "GITHUB_PRESET_REPO",
        "GITHUB_PRESET_BRANCH",
        "GOOGLE_DRIVE_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
    ):
        if os.environ.get(k):
            vault[k] = os.environ[k].strip()
    return vault


def _sanitize_token(raw: str) -> str:
    s = str(raw or "").strip()
    m = re.search(r"(EA[A-Za-z0-9]{20,})", s)
    return m.group(1) if m else s


def _load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save_json(path: Path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _encode_pending_dat(data: dict) -> str:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return "CMTQ1:" + base64.b64encode(raw).decode("ascii")[::-1]


def _decode_pending_dat(text: str) -> dict:
    try:
        s = str(text or "").strip()
        if s.startswith("CMTQ1:"):
            obj = json.loads(base64.b64decode(s[6:][::-1]).decode("utf-8"))
            if isinstance(obj, dict):
                return obj
    except Exception:
        pass
    return {}


def _github_read_file(rel_path: str, vault: dict) -> tuple[bool, str]:
    tok = str(vault.get("GITHUB_PRESET_TOKEN") or "").strip()
    repo = str(vault.get("GITHUB_PRESET_REPO") or "").strip()
    branch = str(vault.get("GITHUB_PRESET_BRANCH") or "main").strip() or "main"
    if not tok or not repo:
        return False, ""
    api_url = f"https://api.github.com/repos/{repo}/contents/{rel_path}"
    headers = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"}
    try:
        r = requests.get(api_url, headers=headers, params={"ref": branch}, timeout=15)
        if r.status_code == 200:
            jd = r.json() or {}
            b64 = str(jd.get("content") or "").replace("\n", "")
            if b64:
                return True, base64.b64decode(b64).decode("utf-8", errors="replace")
    except Exception:
        pass
    return False, ""


_GH_SHA_CACHE: dict[str, str] = {}

def _github_upsert_file(rel_path: str, content_str: str, commit_msg: str, vault: dict) -> tuple[bool, str]:
    tok = str(vault.get("GITHUB_PRESET_TOKEN") or "").strip()
    repo = str(vault.get("GITHUB_PRESET_REPO") or "").strip()
    branch = str(vault.get("GITHUB_PRESET_BRANCH") or "main").strip() or "main"
    if not tok or not repo:
        return False, "Ch?a c?u h?nh GITHUB_PRESET_TOKEN / GITHUB_PRESET_REPO trong Admin C?u H?nh."

    api_url = f"https://api.github.com/repos/{repo}/contents/{rel_path}"
    headers = {
        "Authorization": f"Bearer {tok}",
        "Accept": "application/vnd.github+json",
        "Cache-Control": "no-cache",
    }
    cache_key = f"{repo}:{branch}:{rel_path}"
    encoded_b64 = base64.b64encode(content_str.encode("utf-8")).decode("ascii")

    last_err = ""
    for attempt in range(4):
        sha = _GH_SHA_CACHE.get(cache_key) if attempt == 0 else None
        if not sha:
            try:
                r_get = requests.get(
                    api_url,
                    headers=headers,
                    params={"ref": branch, "_t": f"{time.time():.6f}"},
                    timeout=15,
                )
                if r_get.status_code == 200:
                    sha = (r_get.json() or {}).get("sha")
            except Exception:
                pass

        payload = {
            "message": commit_msg,
            "content": encoded_b64,
            "branch": branch,
        }
        if sha:
            payload["sha"] = sha

        try:
            r_put = requests.put(api_url, headers=headers, json=payload, timeout=20)
            if r_put.status_code in (200, 201):
                new_sha = ((r_put.json() or {}).get("content") or {}).get("sha")
                if new_sha:
                    _GH_SHA_CACHE[cache_key] = new_sha
                return True, "?? ??ng b? l?n GitHub."
            last_err = f"GitHub API {r_put.status_code}: {r_put.text[:160]}"
            if r_put.status_code == 409:
                _GH_SHA_CACHE.pop(cache_key, None)
                time.sleep(0.8 * (attempt + 1))
                continue
            return False, last_err
        except Exception as e:
            last_err = f"L?i m?ng GitHub: {e}"
            time.sleep(0.8)

    return False, last_err



def _load_merged_history(vault: dict) -> dict:
    local_h = _load_json(HISTORY_PATH, {})
    ok_gh, raw_gh = _github_read_file("presets/shopee_drive_history.json", vault)
    remote_h = {}
    if ok_gh and raw_gh.strip():
        try:
            obj = json.loads(raw_gh)
            if isinstance(obj, dict):
                remote_h = obj
        except Exception:
            pass
    merged = {}
    merged.update(remote_h)
    merged.update(local_h)
    if merged and merged != local_h:
        _save_json(HISTORY_PATH, merged)
    return merged


def _save_and_sync_history(history_map: dict, vault: dict) -> tuple[bool, str]:
    _save_json(HISTORY_PATH, history_map)
    raw = json.dumps(history_map, ensure_ascii=False, indent=2)
    return _github_upsert_file(
        "presets/shopee_drive_history.json",
        raw,
        "Update Shopee Drive Reels schedule history [skip ci]",
        vault,
    )


def _enqueue_247_comment(video_id: str, page_id: str, token: str, title: str, comment_text: str, vault: dict) -> tuple[bool, str]:
    queue = {}
    ok_gh_q, raw_gh_q = _github_read_file("presets/pending_fb_comments.dat", vault)
    if ok_gh_q and raw_gh_q.strip():
        queue.update(_decode_pending_dat(raw_gh_q))
    if PENDING_DAT.exists():
        queue.update(_decode_pending_dat(PENDING_DAT.read_text(encoding="utf-8", errors="ignore")))
    queue[str(video_id)] = {
        "page_id": str(page_id).strip(),
        "access_token": _sanitize_token(token),
        "title": str(title)[:120],
        "comment_with_link": str(comment_text).strip(),
        "comment_image_b64": "",
        "created_ts": time.time(),
    }
    encoded = _encode_pending_dat(queue)
    PENDING_DAT.write_text(encoded, encoding="utf-8")
    return _github_upsert_file(
        "presets/pending_fb_comments.dat",
        encoded,
        f"Queue auto-comment for scheduled Shopee Reel {video_id} [skip ci]",
        vault,
    )


# ==================== CURSOR CHECK (STT CUOI + GIO HEN GAN NHAT) ====================
def _parse_vn_dt(s: str):
    try:
        dt = datetime.strptime(str(s).strip(), "%d/%m/%Y %H:%M")
        return dt.replace(tzinfo=VN_TZ)
    except Exception:
        return None


def _fetch_latest_fb_scheduled_dt(page_id: str, token: str) -> tuple[datetime | None, int]:
    tok = _sanitize_token(token)
    if not page_id or not tok:
        return None, 0
    latest_ts = 0
    sched_count = 0
    now_ts = int(time.time())

    # 1. Kiem tra video_reels dang SCHEDULED
    try:
        r = requests.get(
            f"{GRAPH_BASE}/{page_id}/video_reels",
            params={"fields": "id,status,scheduled_publish_time", "limit": 50, "access_token": tok},
            timeout=15,
        )
        if r.status_code == 200:
            for it in (r.json() or {}).get("data") or []:
                ts = int(it.get("scheduled_publish_time") or 0)
                if not ts:
                    pub_ph = ((it.get("status") or {}).get("publishing_phase") or {})
                    ts = int(pub_ph.get("publish_time") or 0)
                if ts > now_ts:
                    sched_count += 1
                    if ts > latest_ts:
                        latest_ts = ts
    except Exception:
        pass

    # 2. Bo sung kiem tra scheduled_posts phong truong hop FB tra ve o endpoint nay
    try:
        r2 = requests.get(
            f"{GRAPH_BASE}/{page_id}/scheduled_posts",
            params={"fields": "id,scheduled_publish_time", "limit": 50, "access_token": tok},
            timeout=15,
        )
        if r2.status_code == 200:
            for it in (r2.json() or {}).get("data") or []:
                ts = int(it.get("scheduled_publish_time") or 0)
                if ts > now_ts:
                    sched_count += 1
                    if ts > latest_ts:
                        latest_ts = ts
    except Exception:
        pass

    if latest_ts > now_ts:
        return datetime.fromtimestamp(latest_ts, tz=VN_TZ), sched_count
    return None, sched_count


def _compute_resume_cursor(history_map: dict, fb_latest_dt: datetime | None, min_h: float, max_h: float, skip_night: bool) -> dict:
    nums = [int(k) for k in history_map.keys() if str(k).isdigit()]
    max_stt = max(nums) if nums else 0

    hist_latest_dt = None
    for v in history_map.values():
        if not isinstance(v, dict):
            continue
        dt = None
        if v.get("scheduled_unix"):
            try:
                dt = datetime.fromtimestamp(int(v["scheduled_unix"]), tz=VN_TZ)
            except Exception:
                dt = None
        if dt is None and v.get("scheduled_vn"):
            dt = _parse_vn_dt(v["scheduled_vn"])
        if dt is not None and (hist_latest_dt is None or dt > hist_latest_dt):
            hist_latest_dt = dt

    latest_dt = hist_latest_dt
    source_lbl = "Lịch sử GitHub" if hist_latest_dt else "Chưa có lịch"
    if fb_latest_dt is not None and (latest_dt is None or fb_latest_dt > latest_dt):
        latest_dt = fb_latest_dt
        source_lbl = "Facebook Fanpage trực tiếp"

    now_vn = datetime.now(VN_TZ)
    min_allowed = (now_vn + timedelta(minutes=25)).replace(second=0, microsecond=0)

    if latest_dt is not None and latest_dt > now_vn:
        min_m = max(15, int(round(min_h * 60)))
        max_m = max(min_m, int(round(max_h * 60)))
        next_dt = latest_dt + timedelta(minutes=random.randint(min_m, max_m))
    else:
        next_dt = min_allowed

    if next_dt < min_allowed:
        next_dt = min_allowed

    if skip_night:
        if next_dt.hour >= 22 and (next_dt.hour > 22 or next_dt.minute >= 50):
            next_dt = (next_dt + timedelta(days=1)).replace(hour=7, minute=random.randint(5, 30), second=0, microsecond=0)
        elif next_dt.hour < 7:
            next_dt = next_dt.replace(hour=7, minute=random.randint(5, 30), second=0, microsecond=0)

    return {
        "max_stt": max_stt,
        "next_stt": max_stt + 1,
        "latest_dt": latest_dt,
        "latest_source": source_lbl,
        "next_dt": next_dt,
        "total_scheduled": len(nums),
    }



# ==================== GEMINI AI COMMENT GENERATOR & BACKFILL ====================
_FALLBACK_CMT_INTROS = [
    "🛒 Link sản phẩm chính hãng mình để gọn ở đây cho cả nhà tham khảo nhé:",
    "👇 Ai đang tìm món này thì xem trực tiếp tại link ưu đãi bên dưới nha:",
    "✨ Deal hời mình tìm được cho mọi người, bấm vào link xem giá hôm nay nhé:",
    "🎁 Mình gắn sẵn đường dẫn mua hàng chuẩn shop uy tín ở đây cho dễ tìm ạ:",
    "📌 Chỗ mua mình để ngay dưới bình luận này để cả nhà đỡ phải tìm lâu nha:",
    "💡 Món này dùng tiện lắm luôn, mọi người bấm xem chi tiết và mã giảm ở đây:",
    "🔥 Đang có ưu đãi khá tốt, cả nhà vào link kiểm tra còn mã giảm không nhé:",
    "🏡 Nhà mình ưng món này quá nên để sẵn link mua cho ai cần tham khảo nè:",
    "👉 Bấm ngay đường dẫn bên dưới để xem đủ phân loại và đánh giá thực tế nha:",
    "🛍️ Mọi người hỏi chỗ mua nhiều quá, mình ghim sẵn link Shopee ở đây nhé:",
    "⭐ Hàng chuẩn dùng ổn áp lắm, ai cần chốt đơn nhanh thì vào đây xem ạ:",
    "💬 Để sẵn link sản phẩm ngay dưới đây cho các bác tiện ghé xem giá tốt nhé:",
]

_GEMINI_STYLES = [
    "giọng chia sẻ thân thiện như người trong nhà",
    "ngắn gọn, súc tích, tập trung vào deal hời",
    "nhấn mạnh sự tiện lợi cho gia đình hằng ngày",
    "giọng vui vẻ, gần gũi, tạo cảm giác tò mò nhẹ",
    "phong cách review chân thật, mộc mạc, không quảng cáo lố",
    "lời nhắn hữu ích giúp người xem đỡ mất công tìm link",
    "nhắc nhẹ săn mã giảm giá/ưu đãi hôm nay",
    "giọng tâm sự nhẹ nhàng của chủ kênh Gia Đình Su Đô",
    "nhấn mạnh sản phẩm dễ dùng, đáng tiền",
    "kêu gọi xem chi tiết phân loại và đánh giá thực tế",
]


def _resolve_gemini_api_key(vault: dict) -> str:
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_KEY"):
        v = str(vault.get(k) or os.environ.get(k) or "").strip()
        if v:
            return v
    try:
        from studio_all_in_one.admin_config import get_secret as _adm_get_secret
        for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            v = str(_adm_get_secret(k) or "").strip()
            if v:
                return v
    except Exception:
        pass
    try:
        for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            if k in st.secrets and str(st.secrets[k]).strip():
                return str(st.secrets[k]).strip()
    except Exception:
        pass
    for fp in (ROOT / ".streamlit" / "secrets.toml", Path(".streamlit/secrets.toml"), ROOT / ".env", Path(".env")):
        if fp.exists():
            try:
                raw = fp.read_text(encoding="utf-8", errors="ignore")
                m = re.search(r'(?:GEMINI_API_KEY|GOOGLE_API_KEY)\s*=\s*["\']?([A-Za-z0-9_\-]{20,})["\']?', raw)
                if m:
                    return m.group(1).strip()
            except Exception:
                pass
    return ""


def _list_gemini_models(api_key: str) -> tuple[list[str], str]:
    cache_key = f"sd_gem_models_v2_{api_key[:10]}"
    if st.session_state.get(cache_key):
        return st.session_state[cache_key], ""

    discovered = []
    disc_err = ""
    try:
        r = requests.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            params={"key": api_key},
            timeout=15,
        )
        if r.status_code == 200:
            for m in (r.json() or {}).get("models") or []:
                if "generateContent" not in (m.get("supportedGenerationMethods") or []):
                    continue
                short_name = str(m.get("name") or "").split("/")[-1].strip()
                low = short_name.lower()
                if any(x in low for x in ("embedding", "aqa", "imagen", "veo", "tts", "gemma", "audio", "robotics", "computer", "image")):
                    continue
                if "flash" in low or "pro" in low:
                    discovered.append(short_name)
        else:
            disc_err = f"ListModels HTTP {r.status_code}: {r.text[:100]}"
    except Exception as e:
        disc_err = f"ListModels err: {e}"

    # Ưu tiên model nhẹ/nhanh và có mặt trong danh sách thực tế trước
    def _rank(name: str) -> tuple[int, str]:
        low = name.lower()
        if "2.5-flash-lite" in low:
            return (0, name)
        if "2.5-flash" in low and "preview" not in low:
            return (1, name)
        if "2.0-flash-lite" in low:
            return (2, name)
        if "2.0-flash" in low:
            return (3, name)
        if "flash" in low:
            return (4, name)
        return (5, name)

    discovered = sorted(set(discovered), key=_rank)
    fallback_models = ["gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-2.0-flash"]
    ordered = []
    for c in discovered + fallback_models:
        if c and c not in ordered:
            ordered.append(c)
    res = ordered[:6]
    if discovered:
        st.session_state[cache_key] = res
    return res, disc_err


def _extract_visible_gemini_text(jd: dict) -> str:
    cands = jd.get("candidates") or []
    if not cands:
        return ""
    parts = ((cands[0].get("content") or {}).get("parts") or [])
    visible = []
    for pt in parts:
        if pt.get("thought") is True:
            continue
        t = str(pt.get("text") or "").strip()
        if t:
            visible.append(t)
    return " ".join(visible).strip()


def _generate_unique_ai_comment(
    caption: str,
    aff_link: str,
    fallback_tpl: str,
    api_key: str,
    recent_comments: list[str],
) -> tuple[str, str]:
    clean_link = str(aff_link or "").strip()
    clean_cap = re.sub(r"#\S+", "", str(caption or "")).strip()[:220]
    used_intros = {c.splitlines()[0].strip() for c in recent_comments if c.strip()}
    last_err = "Thiếu GEMINI_API_KEY"

    if api_key:
        style = random.choice(_GEMINI_STYLES)
        avoid_txt = "\n".join(f"- {c.splitlines()[0][:100]}" for c in recent_comments[-6:] if c.strip())
        prompt = (
            "Viết 1 lời bình luận ngắn bằng tiếng Việt (1 đến 2 câu, tối đa 32 từ) để chủ Fanpage 'Gia Đình Su Đô' "
            "tự bình luận dưới video Facebook Reels giới thiệu sản phẩm Shopee, dẫn người xem bấm vào link mua hàng bên dưới.\n"
            f"- Thông tin video/sản phẩm: {clean_cap or 'Sản phẩm gia dụng tiện ích Shopee'}\n"
            f"- Văn phong lần này: {style}\n"
            "- Yêu cầu bắt buộc: tự nhiên như người thật, chỉ dùng 1-2 emoji phù hợp, KHÔNG viết URL hay chữ '{link}', "
            "KHÔNG dùng dấu ngoặc kép bao quanh, KHÔNG dùng markdown, chỉ trả về đúng nội dung lời bình luận.\n"
        )
        if avoid_txt:
            prompt += f"- Tuyệt đối đổi mới câu mở đầu, từ ngữ và emoji, KHÔNG lặp lại các câu đã dùng gần đây:\n{avoid_txt}\n"

        models, disc_err = _list_gemini_models(api_key)
        last_err = disc_err or "Không gọi được model"

        for model in models:
            for attempt in range(2):
                try:
                    gen_cfg = {"temperature": 1.0, "maxOutputTokens": 1024}
                    r = requests.post(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                        params={"key": api_key},
                        json={
                            "contents": [{"parts": [{"text": prompt}]}],
                            "generationConfig": gen_cfg,
                        },
                        timeout=25,
                    )
                    if r.status_code == 429:
                        last_err = f"{model}: HTTP 429 (quá tốc độ/hết hạn mức)"
                        if attempt == 0:
                            time.sleep(2.5)
                            continue
                        break
                    if r.status_code != 200:
                        try:
                            emsg = ((r.json() or {}).get("error") or {}).get("message") or r.text[:90]
                        except Exception:
                            emsg = r.text[:90]
                        last_err = f"{model}: HTTP {r.status_code} ({str(emsg)[:85]})"
                        break

                    jd = r.json() or {}
                    ai_txt = _extract_visible_gemini_text(jd)
                    ai_txt = re.sub(r"https?://\S+", "", ai_txt)
                    ai_txt = ai_txt.replace("{link}", "").strip().strip('"').strip("'").replace("**", "").strip()
                    ai_txt = re.sub(r"\s+", " ", ai_txt).strip()
                    if len(ai_txt) >= 12:
                        final_cmt = f"{ai_txt}\n{clean_link}" if clean_link else ai_txt
                        return final_cmt, f"Gemini ({model})"
                    fin_r = ((jd.get("candidates") or [{}])[0]).get("finishReason") or "EMPTY"
                    last_err = f"{model}: trả về quá ngắn ({fin_r})"
                    break
                except Exception as e:
                    last_err = f"{model}: {str(e)[:75]}"
                    break

    candidates = [x for x in _FALLBACK_CMT_INTROS if x not in used_intros] or list(_FALLBACK_CMT_INTROS)
    chosen = random.choice(candidates)
    final_cmt = f"{chosen}\n{clean_link}" if clean_link else chosen
    return final_cmt, f"Mẫu xoay vòng — {last_err}"


def _enqueue_247_comments_batch(items: list[dict], vault: dict) -> tuple[bool, str]:
    if not items:
        return True, "Không có mục cần đưa vào hàng đợi."
    queue = {}
    ok_gh_q, raw_gh_q = _github_read_file("presets/pending_fb_comments.dat", vault)
    if ok_gh_q and raw_gh_q.strip():
        queue.update(_decode_pending_dat(raw_gh_q))
    if PENDING_DAT.exists():
        queue.update(_decode_pending_dat(PENDING_DAT.read_text(encoding="utf-8", errors="ignore")))

    for it in items:
        vid = str(it["video_id"]).strip()
        queue[vid] = {
            "page_id": str(it["page_id"]).strip(),
            "access_token": _sanitize_token(it["access_token"]),
            "title": str(it.get("title") or vid)[:120],
            "comment_with_link": str(it["comment_with_link"]).strip(),
            "comment_image_b64": "",
            "created_ts": time.time(),
        }

    encoded = _encode_pending_dat(queue)
    PENDING_DAT.write_text(encoded, encoding="utf-8")
    return _github_upsert_file(
        "presets/pending_fb_comments.dat",
        encoded,
        f"Batch queue {len(items)} AI Shopee comments [skip ci]",
        vault,
    )


def _fetch_reel_info_and_live(video_id: str, token: str) -> tuple[bool, str, str]:
    post_id = ""
    desc = ""
    try:
        r = requests.get(
            f"{GRAPH_BASE}/{video_id}",
            params={"fields": "status,published,post_id,description", "access_token": token},
            timeout=15,
        )
        if r.status_code == 200:
            jd = r.json() or {}
            post_id = str(jd.get("post_id") or "").strip()
            desc = str(jd.get("description") or "").strip()
            if jd.get("published") is True:
                return True, post_id, desc
            pub_st = str(((jd.get("status") or {}).get("publishing_phase") or {}).get("publish_status") or "").strip().lower()
            if pub_st == "published":
                return True, post_id, desc
    except Exception:
        pass
    return False, post_id, desc


def _post_comment_now(video_id: str, live_post_id: str, token: str, cmt_text: str) -> tuple[bool, str]:
    last_err = ""
    for tid in [x for x in (video_id, live_post_id) if x]:
        try:
            r = requests.post(
                f"{GRAPH_BASE}/{tid}/comments",
                data={"message": cmt_text, "access_token": token},
                timeout=20,
            )
            if r.status_code == 200 and (r.json() or {}).get("id"):
                return True, f"Đã bắn bình luận ngay (cmt_id={r.json()['id']})"
            last_err = f"FB {r.status_code}: {r.text[:140]}"
        except Exception as e:
            last_err = str(e)
    return False, last_err



def _strip_accents_tag(raw: str) -> str:
    import unicodedata
    s = str(raw or "").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-zA-Z0-9]+", "", s).lower()
    return s[:32]


def _build_product_hashtags_gemini(product_title: str, api_key: str) -> str:
    """Tao hashtag: luon co #giadinhsudo + 2-3 hashtag ten san pham khong dau bang Gemini."""
    clean_title = re.sub(r"#\S+", "", str(product_title or "")).strip()[:160]
    tags = ["#giadinhsudo"]

    if api_key and clean_title:
        prompt = (
            "Tu ten san pham sau, hay tao dung 2 den 3 hashtag tieng Viet KHONG DAU, viet lien, khong cach, "
            "mo ta dung ten san pham (khong dung #ShopeeVideo, #ShopeeCreator, #shopee, #xuhuong, #fyp). "
            "Chi tra ve cac hashtag cach nhau bang dau cach.\n"
            f"Ten san pham: {clean_title}"
        )
        try:
            models_list = _list_gemini_models(api_key)
            if isinstance(models_list, tuple):
                models_list = models_list[0]
            for model in (models_list or ["gemini-2.5-flash-lite", "gemini-2.5-flash"]):
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    params={"key": api_key},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 256},
                    },
                    timeout=18,
                )
                if r.status_code != 200:
                    continue
                jd = r.json() or {}
                parts = (((jd.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
                raw_out = " ".join(str(pt.get("text") or "") for pt in parts if pt.get("thought") is not True).strip()
                found = re.findall(r"#([A-Za-z0-9_]+)", raw_out)
                for f in found:
                    low = f.lower()
                    if low in ("giadinhsudo", "shopeevideo", "shopeecreator", "shopee", "xuhuong", "fyp"):
                        continue
                    ht = f"#{low[:32]}"
                    if ht not in tags:
                        tags.append(ht)
                if len(tags) >= 2:
                    return " ".join(tags[:4])
        except Exception:
            pass

    words = [w for w in re.split(r"\s+", clean_title) if len(w) > 1][:5]
    joined = _strip_accents_tag("".join(words))
    if joined and joined not in ("giadinhsudo", "shopeevideo", "shopeecreator"):
        tags.append(f"#{joined}")
    return " ".join(tags[:4])


# ==================== GOOGLE DRIVE PARSERS ====================
def _extract_drive_id(url_or_id: str) -> str:
    s = str(url_or_id or "").strip()
    if not s:
        return ""
    patterns = [
        r"/document/d/([A-Za-z0-9_-]{15,})",
        r"/folders/([A-Za-z0-9_-]{15,})",
        r"/file/d/([A-Za-z0-9_-]{15,})",
        r"[?&]id=([A-Za-z0-9_-]{15,})",
    ]
    for pat in patterns:
        m = re.search(pat, s)
        if m:
            return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{15,}", s):
        return s
    return ""


def _fetch_google_doc_text(doc_url: str) -> tuple[bool, str]:
    doc_id = _extract_drive_id(doc_url)
    if not doc_id:
        return False, "Link Google Docs không hợp lệ."
    url = f"https://docs.google.com/document/d/{doc_id}/export?format=txt"
    try:
        r = requests.get(url, timeout=25, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200:
            return False, f"Không đọc được Google Docs (HTTP {r.status_code}). Hãy đảm bảo đã mở chia sẻ 'Bất kỳ ai có đường liên kết đều có thể xem'."
        return True, r.content.decode("utf-8-sig", errors="replace")
    except Exception as e:
        return False, f"Lỗi tải Google Docs: {e}"


def _clean_caption_hashtags(text: str) -> str:
    s = str(text or "").strip()
    s = re.sub(r"([^\s#])(#)", r"\1\n\2", s, count=1)
    s = re.sub(r"([^\s#])(#)", r"\1 \2", s)
    return s.strip()


def _parse_numbered_lines(raw_text: str, is_link: bool = False) -> dict[int, str]:
    result: dict[int, str] = {}
    for line in raw_text.splitlines():
        ln = line.strip()
        if not ln:
            continue
        m = re.match(r"^(\d+)\s*[\.\)\-:]\s*(.+)$", ln)
        if not m:
            continue
        idx = int(m.group(1))
        val = m.group(2).strip()
        if is_link:
            m_url = re.search(r"(https?://\S+)", val)
            if m_url:
                val = m_url.group(1).strip().rstrip(".,;)")
        else:
            val = _clean_caption_hashtags(val)
        if val:
            result[idx] = val
    return result


def _list_drive_folder_videos(folder_url: str, api_key: str = "") -> tuple[bool, dict[int, dict], str]:
    folder_id = _extract_drive_id(folder_url)
    if not folder_id:
        return False, {}, "Link thư mục Google Drive không hợp lệ."

    videos: dict[int, dict] = {}
    key = str(api_key or "").strip()

    if key:
        page_token = None
        api_ok = False
        api_err = ""
        try:
            while True:
                params = {
                    "q": f"'{folder_id}' in parents and trashed = false",
                    "fields": "nextPageToken,files(id,name,mimeType,size)",
                    "pageSize": 1000,
                    "key": key,
                }
                if page_token:
                    params["pageToken"] = page_token
                r = requests.get("https://www.googleapis.com/drive/v3/files", params=params, timeout=25)
                if r.status_code != 200:
                    api_err = f"Drive API lỗi {r.status_code}: {r.text[:120]}"
                    break
                api_ok = True
                jd = r.json() or {}
                for f in jd.get("files") or []:
                    name = str(f.get("name") or "").strip()
                    m_num = re.match(r"^(\d+)\b", name)
                    if m_num and name.lower().endswith((".mp4", ".mov", ".m4v", ".mkv")):
                        idx = int(m_num.group(1))
                        videos[idx] = {
                            "source": "drive",
                            "file_id": f["id"],
                            "name": name,
                            "size_mb": round(int(f.get("size") or 0) / (1024 * 1024), 2),
                        }
                page_token = jd.get("nextPageToken")
                if not page_token:
                    break
            if api_ok and videos:
                return True, videos, f"Đã quét trọn bộ {len(videos)} video qua Google Drive API v3."
            if api_err:
                st.warning(api_err)
        except Exception as e:
            st.warning(f"Lỗi gọi Drive API: {e}")

    try:
        r = requests.get(
            f"https://drive.google.com/embeddedfolderview?id={folder_id}#list",
            timeout=25,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        if r.status_code != 200:
            return False, {}, f"Không truy cập được thư mục Drive (HTTP {r.status_code})."
        entries = re.findall(
            r'id="entry-([A-Za-z0-9_-]{15,})".*?class="flip-entry-title">([^<]+)<',
            r.text,
            flags=re.DOTALL,
        )
        for fid, raw_name in entries:
            name = _html.unescape(raw_name).strip()
            m_num = re.match(r"^(\d+)\b", name)
            if m_num and name.lower().endswith((".mp4", ".mov", ".m4v", ".mkv")):
                idx = int(m_num.group(1))
                videos[idx] = {"source": "drive", "file_id": fid, "name": name, "size_mb": 0.0}
        note = (
            f"Đã đọc {len(videos)} video ở chế độ công khai (điền Google Drive API Key ở trên để đọc đủ 300+ file)."
            if videos
            else "Không tìm thấy file video dạng 1.mp4, 2.mp4... trong chế độ xem công khai."
        )
        return bool(videos), videos, note
    except Exception as e:
        return False, {}, f"Lỗi quét thư mục Drive: {e}"


def _download_drive_video(file_id: str, dest_path: Path) -> tuple[bool, str]:
    sess = requests.Session()
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        r = sess.get(
            "https://drive.usercontent.google.com/download",
            params={"id": file_id, "export": "download", "confirm": "t"},
            headers=headers,
            stream=True,
            timeout=60,
        )
        if r.status_code != 200 or "text/html" in (r.headers.get("Content-Type") or "").lower():
            r = sess.get(
                "https://drive.google.com/uc",
                params={"export": "download", "id": file_id, "confirm": "t"},
                headers=headers,
                stream=True,
                timeout=60,
            )
        if r.status_code != 200:
            return False, f"Tải video từ Drive lỗi HTTP {r.status_code}"
        if "text/html" in (r.headers.get("Content-Type") or "").lower():
            return False, "Google Drive trả về trang HTML thay vì MP4 (kiểm tra quyền chia sẻ công khai)."
        with open(dest_path, "wb") as fh:
            for chunk in r.iter_content(chunk_size=1024 * 256):
                if chunk:
                    fh.write(chunk)
        if dest_path.stat().st_size < 10_000:
            return False, "File tải về quá nhỏ (<10KB), không phải video hợp lệ."
        return True, "OK"
    except Exception as e:
        return False, f"Lỗi tải file Drive: {e}"


# ==================== FFMPEG RANDOM JUMPING WATERMARK ====================
def _get_ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _probe_video_size(ffmpeg_exe: str, video_path: Path) -> tuple[int, int]:
    try:
        proc = subprocess.run([ffmpeg_exe, "-i", str(video_path)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
        m = re.search(r"Video:.*?,\s*(\d{3,4})x(\d{3,4})\b", proc.stderr or "")
        if m:
            return int(m.group(1)), int(m.group(2))
    except Exception:
        pass
    return 1080, 1920


def _make_watermark_png(text: str, video_w: int, opacity_pct: int, scale_pct: float, out_png: Path):
    font_size = max(20, int(video_w * (scale_pct / 100.0)))
    font = None
    for fpath in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
    ):
        if Path(fpath).exists():
            try:
                font = ImageFont.truetype(fpath, font_size)
                break
            except Exception:
                pass
    if font is None:
        try:
            font = ImageFont.load_default(size=font_size)
        except Exception:
            font = ImageFont.load_default()

    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    bbox = ImageDraw.Draw(dummy).textbbox((0, 0), text, font=font, stroke_width=2)
    tw, th = max(40, bbox[2] - bbox[0]), max(20, bbox[3] - bbox[1])
    pad = 14
    img = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    alpha = max(35, min(255, int(255 * (opacity_pct / 100.0))))
    shadow_alpha = max(25, int(alpha * 0.7))

    d.text((pad + 2 - bbox[0], pad + 2 - bbox[1]), text, font=font, fill=(0, 0, 0, shadow_alpha))
    d.text(
        (pad - bbox[0], pad - bbox[1]),
        text,
        font=font,
        fill=(255, 255, 255, alpha),
        stroke_width=2,
        stroke_fill=(0, 0, 0, shadow_alpha),
    )
    img.save(out_png, "PNG")


def _extract_ffmpeg_error(stderr: str) -> str:
    lines = []
    for ln in (stderr or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.startswith(("[libx264", "[aac", "frame=", "size=", "Press [q]", "Metadata:", "encoder", "Duration:", "Stream #", "Input #", "Output #", "Stream mapping:")):
            continue
        lines.append(s)
    tail = " | ".join(lines[-5:]) if lines else (stderr or "")[-350:]
    return tail[-400:]


def _apply_random_watermark(
    input_mp4: Path,
    output_mp4: Path,
    wm_text: str,
    jump_sec: float,
    opacity_pct: int,
    scale_pct: float,
    motion_mode: str,
) -> tuple[bool, str]:
    ffmpeg_exe = _get_ffmpeg_exe()
    vw, _ = _probe_video_size(ffmpeg_exe, input_mp4)
    wm_png = output_mp4.with_suffix(".wm.png")
    try:
        _make_watermark_png(wm_text, vw, opacity_pct, scale_pct, wm_png)
        s1, s2, s3, s4 = [round(random.uniform(1.0, 99.0), 3) for _ in range(4)]
        step = max(0.8, float(jump_sec))

        if motion_mode == "glide":
            fx = f"W*0.06+(W*0.88-w)*(0.5+0.48*sin(t*{round(random.uniform(0.45, 0.85), 3)}+{s1}))"
            fy = f"H*0.12+(H*0.72-h)*(0.5+0.48*cos(t*{round(random.uniform(0.35, 0.72), 3)}+{s2}))"
        else:
            fx = f"W*0.06+(W*0.88-w)*(0.5+0.5*sin(floor(t/{step}+{s1})*12.9898+{s2}))"
            fy = f"H*0.12+(H*0.72-h)*(0.5+0.5*cos(floor(t/{step}+{s3})*78.233+{s4}))"

        f_complex = (
            f"[0:v]scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1[base];"
            f"[base][1:v]overlay=x='{fx}':y='{fy}':format=auto,format=yuv420p[vout]"
        )

        # Thử 3 cấu hình audio từ chuẩn -> copy -> tắt audio lỗi nếu file Shopee hỏng track âm thanh
        audio_variants = [
            ["-map", "0:a?", "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "128k"],
            ["-map", "0:a?", "-c:a", "copy"],
            ["-an"],
        ]
        last_err = ""
        for a_args in audio_variants:
            output_mp4.unlink(missing_ok=True)
            cmd = [
                ffmpeg_exe, "-y",
                "-fflags", "+genpts+discardcorrupt",
                "-err_detect", "ignore_err",
                "-i", str(input_mp4),
                "-i", str(wm_png),
                "-filter_complex", f_complex,
                "-map", "[vout]",
                *a_args,
                "-c:v", "libx264",
                "-preset", "ultrafast",
                "-crf", "24",
                "-threads", "2",
                "-pix_fmt", "yuv420p",
                "-max_muxing_queue_size", "4096",
                "-map_metadata", "-1",
                str(output_mp4),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
            if proc.returncode == 0 and output_mp4.exists() and output_mp4.stat().st_size >= 10_000:
                return True, "OK"
            last_err = _extract_ffmpeg_error(proc.stderr)

        return False, f"FFmpeg lỗi đóng watermark: {last_err}"
    except Exception as e:
        return False, f"Lỗi đóng watermark: {e}"
    finally:
        wm_png.unlink(missing_ok=True)


# ==================== FACEBOOK REELS UPLOAD ====================
def _resolve_page_token(page_id: str, token: str) -> tuple[bool, str, str]:
    pid = str(page_id or "").strip()
    tok = _sanitize_token(token)
    if not pid or not tok:
        return False, "", "Thiếu Page ID hoặc Page Access Token."
    try:
        r_me = requests.get(f"{GRAPH_BASE}/me", params={"fields": "id,name", "access_token": tok}, timeout=15)
        if r_me.status_code != 200:
            return False, tok, f"Token không hợp lệ hoặc đã hết hạn ({r_me.status_code}): {r_me.text[:180]}"
        me = r_me.json() or {}
        me_id = str(me.get("id") or "").strip()
        me_name = str(me.get("name") or "Không rõ").strip()

        if me_id == pid:
            return True, tok, f"✅ Đúng Page Access Token của **{me_name}** (ID: `{me_id}`)."

        # Nếu là User Token quản lý Page đích -> tự động trích xuất Page Access Token của đúng Page đích
        r_acc = requests.get(
            f"{GRAPH_BASE}/me/accounts",
            params={"fields": "id,name,access_token", "limit": 100, "access_token": tok},
            timeout=15,
        )
        if r_acc.status_code == 200:
            for pg in (r_acc.json() or {}).get("data") or []:
                if str(pg.get("id") or "").strip() == pid and pg.get("access_token"):
                    pg_tok = _sanitize_token(pg["access_token"])
                    pg_name = pg.get("name") or pid
                    return True, pg_tok, f"✅ Đã tự đổi từ User Token ({me_name}) sang đúng Page Token của **{pg_name}** (ID: `{pid}`)!"

        return (
            False,
            tok,
            f"❌ SAI TOKEN! Token hiện tại thuộc về '{me_name}' (ID: {me_id}), KHÔNG PHẢI Page Access Token của Page {pid}. "
            f"Hãy vào Graph API Explorer chọn đúng Page {pid} và cấp đủ quyền pages_manage_posts + publish_video.",
        )
    except Exception as e:
        return False, tok, f"Lỗi kiểm tra Token Facebook: {e}"


def _verify_fb_page(page_id: str, token: str) -> tuple[bool, str]:
    ok, _, msg = _resolve_page_token(page_id, token)
    return ok, msg


def _upload_scheduled_reel(mp4_path: Path, page_id: str, token: str, description: str, sched_unix: int, video_state: str = "SCHEDULED") -> tuple[bool, str, str]:
    ok_t, tok, msg_t = _resolve_page_token(page_id, token)
    if not ok_t:
        return False, "", msg_t
    r_start = requests.post(
        f"{GRAPH_BASE}/{page_id}/video_reels",
        data={"upload_phase": "start", "access_token": tok},
        timeout=30,
    )
    if r_start.status_code != 200:
        hint = " (Token đang thiếu quyền pages_manage_posts hoặc publish_video cho Page này — hãy tích đủ quyền rồi tạo lại Token)" if "200" in r_start.text else ""
        return False, "", f"Start lỗi ({r_start.status_code}): {r_start.text[:220]}{hint}"
    jd_start = r_start.json() or {}
    video_id = str(jd_start.get("video_id") or "").strip()
    upload_url = str(jd_start.get("upload_url") or f"https://rupload.facebook.com/video-upload/v21.0/{video_id}").strip()
    if not video_id:
        return False, "", f"Không nhận được video_id: {jd_start}"

    mp4_path = Path(mp4_path)
    if not mp4_path.exists() or mp4_path.stat().st_size == 0:
        return False, "", f"Kh?ng t?m th?y ho?c file r?ng: {mp4_path.name}"
    file_size = mp4_path.stat().st_size
    with open(mp4_path, "rb") as fh:
        r_up = requests.post(
            upload_url,
            headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(file_size)},
            data=fh,
            timeout=300,
        )
    if r_up.status_code != 200:
        return False, video_id, f"Upload MP4 lỗi ({r_up.status_code}): {r_up.text[:220]}"

    fin_payload = {
        "upload_phase": "finish",
        "video_id": video_id,
        "video_state": video_state,
        "description": description,
        "access_token": tok,
    }
    if video_state == "SCHEDULED":
        fin_payload["scheduled_publish_time"] = int(sched_unix)
    r_fin = requests.post(f"{GRAPH_BASE}/{page_id}/video_reels", data=fin_payload, timeout=45)
    if r_fin.status_code != 200:
        return False, video_id, f"Finish/Schedule lỗi ({r_fin.status_code}): {r_fin.text[:220]}"
    return True, video_id, "Đã lên lịch Reels thành công!"


def _generate_schedule_times(count: int, start_dt: datetime, min_hours: float, max_hours: float, skip_night: bool) -> list[datetime]:
    times: list[datetime] = []
    cur = start_dt
    min_m = max(15, int(round(min_hours * 60)))
    max_m = max(min_m, int(round(max_hours * 60)))
    for i in range(count):
        if i > 0:
            cur = cur + timedelta(minutes=random.randint(min_m, max_m))
        if skip_night:
            if cur.hour >= 22 and (cur.hour > 22 or cur.minute >= 50):
                cur = (cur + timedelta(days=1)).replace(hour=7, minute=random.randint(5, 30), second=0, microsecond=0)
            elif cur.hour < 7:
                cur = cur.replace(hour=7, minute=random.randint(5, 30), second=0, microsecond=0)
        times.append(cur)
    return times


# ==================== STREAMLIT UI ====================
pass  # set_page_config da dat tai app_studio.py
st.title("🛒 Auto Shopee Drive → Facebook Reels (Watermark Random + Nối Lịch Thông Minh)")
st.caption(
    "Tự kiểm tra video STT cuối cùng & mốc giờ hẹn gần nhất trên Fanpage + GitHub, "
    "đóng watermark nhảy random chống reup và nối tiếp lịch đăng cách nhau 2–3 tiếng."
)

vault = _load_vault()
saved_cfg = _load_json(CFG_PATH, {})

if "sd_history_map" not in st.session_state:
    st.session_state["sd_history_map"] = _load_merged_history(vault)
history_map: dict = st.session_state["sd_history_map"]

# Nạp trước mốc cursor nối lịch (trước khi vẽ widget ngày/giờ để tự điền mặc định chuẩn)
cur_pid = st.session_state.get("sd_page_id") or saved_cfg.get("page_id") or DEFAULT_PAGE_ID
cur_tok = st.session_state.get("sd_page_token") or saved_cfg.get("page_token") or vault.get("FB_PAGE_ACCESS_TOKEN", "")

if "sd_cursor_info" not in st.session_state:
    fb_dt, fb_cnt = _fetch_latest_fb_scheduled_dt(cur_pid, cur_tok)
    st.session_state["sd_fb_sched_count"] = fb_cnt
    st.session_state["sd_cursor_info"] = _compute_resume_cursor(history_map, fb_dt, 2.0, 2.5, True)

cursor_info = st.session_state["sd_cursor_info"]

# Áp dụng giá trị tự nối tiếp vào session_state nếu mới làm mới
if st.session_state.pop("sd_apply_cursor_to_widgets", False) or "sd_start_date" not in st.session_state:
    st.session_state["sd_start_date"] = cursor_info["next_dt"].date()
    st.session_state["sd_start_time"] = cursor_info["next_dt"].strftime("%H:%M")
    st.session_state["sd_stt_from"] = max(1, int(cursor_info["next_stt"]))

# BANNER TRẠNG THÁI MỐC LỊCH HIỆN TẠI
b1, b2, b3, b4 = st.columns([1.2, 1.5, 1.5, 1.1])
b1.metric("📌 Đã lên lịch đến video", f"STT #{cursor_info['max_stt']}" if cursor_info["max_stt"] else "Chưa đăng", f"Tổng {cursor_info['total_scheduled']} bài")
b2.metric(
    "⏰ Mốc giờ hẹn muộn nhất",
    cursor_info["latest_dt"].strftime("%H:%M — %d/%m/%Y") if cursor_info["latest_dt"] else "Chưa có lịch",
    cursor_info["latest_source"],
)
b3.metric(
    "➡️ Đợt mới tự nối tiếp từ",
    f"STT #{cursor_info['next_stt']} ({cursor_info['next_dt'].strftime('%H:%M %d/%m')})",
    "Mặc định random 2.0–2.5h/video (né đêm 22:50–07:00)",
)
if b4.button("🔄 Check lại mốc lịch FB & GitHub", use_container_width=True, key="sd_refresh_cursor"):
    history_map = _load_merged_history(vault)
    st.session_state["sd_history_map"] = history_map
    fb_dt, fb_cnt = _fetch_latest_fb_scheduled_dt(cur_pid, cur_tok)
    st.session_state["sd_fb_sched_count"] = fb_cnt
    min_h_now = float(st.session_state.get("sd_min_h", 2.0))
    max_h_now = float(st.session_state.get("sd_max_h", 2.5))
    skip_n_now = bool(st.session_state.get("sd_skip_night", True))
    st.session_state["sd_cursor_info"] = _compute_resume_cursor(history_map, fb_dt, min_h_now, max_h_now, skip_n_now)
    st.session_state["sd_apply_cursor_to_widgets"] = True
    st.rerun()


if st.session_state.pop("sd_reset_done_flag", False):
    st.success("✅ Đã xóa sạch lịch sử cũ & hàng đợi bình luận cũ trên GitHub! Tool đã sẵn sàng quét và lên lịch lại từ **STT #1**.")

with st.expander("🗑️ Reset lịch sử về STT #1 (dùng sau khi bạn đã xóa các video hẹn lịch trên Fanpage)", expanded=False):
    st.caption(
        "Xóa lịch sử đã lưu trong `presets/shopee_drive_history.json` và dọn các bình luận đang chờ của Page này trong hàng đợi 24/7 "
        "để tool quét và lên lịch lại từ **STT #1**."
    )
    confirm_rst = st.checkbox(
        "Tôi đã xóa các video hẹn lịch cũ trên Fanpage Facebook và muốn đặt lại toàn bộ về STT #1",
        value=False,
        key="sd_confirm_reset_hist",
    )
    if st.button("🗑️ RESET LỊCH SỬ & HÀNG ĐỢI VỀ STT #1", disabled=(not confirm_rst), key="sd_btn_reset_hist"):
        _save_and_sync_history({}, vault)
        st.session_state["sd_history_map"] = {}

        q_cur = {}
        ok_q, raw_q = _github_read_file("presets/pending_fb_comments.dat", vault)
        if ok_q and raw_q.strip():
            q_cur.update(_decode_pending_dat(raw_q))
        if PENDING_DAT.exists():
            q_cur.update(_decode_pending_dat(PENDING_DAT.read_text(encoding="utf-8", errors="ignore")))
        q_clean = {k: v for k, v in q_cur.items() if str((v or {}).get("page_id") or "").strip() != str(cur_pid).strip()}
        enc_q = _encode_pending_dat(q_clean)
        PENDING_DAT.write_text(enc_q, encoding="utf-8")
        _github_upsert_file(
            "presets/pending_fb_comments.dat",
            enc_q,
            f"Clear pending Shopee comments for page {cur_pid} after schedule reset [skip ci]",
            vault,
        )

        fb_dt_new, fb_cnt_new = _fetch_latest_fb_scheduled_dt(cur_pid, cur_tok)
        st.session_state["sd_fb_sched_count"] = fb_cnt_new
        st.session_state["sd_cursor_info"] = _compute_resume_cursor({}, fb_dt_new, 2.0, 2.5, True)
        st.session_state["sd_apply_cursor_to_widgets"] = True
        st.session_state["sd_sched_key"] = ""
        st.session_state["sd_reset_done_flag"] = True
        st.rerun()

# 1. CẤU HÌNH FANPAGE & 3 NGUỒN GOOGLE DRIVE
with st.expander("⚙️ 1. Cấu hình Fanpage đích & 3 link Google Drive", expanded=True):
    c_fb1, c_fb2, c_fb3 = st.columns([1.2, 2.2, 1.0])
    target_page_id = c_fb1.text_input(
        "Facebook Page ID đích",
        value=saved_cfg.get("page_id") or DEFAULT_PAGE_ID,
        key="sd_page_id",
        help="Mặc định: Gia Đình Su Đô (102659762922107)",
    )
    default_tok = saved_cfg.get("page_token") or vault.get("FB_PAGE_ACCESS_TOKEN", "")
    target_page_token = c_fb2.text_input(
        "Page Access Token (của Page 102659762922107)",
        value=default_tok,
        type="password",
        key="sd_page_token",
    )
    if c_fb3.button("🔌 Test kết nối Page", use_container_width=True, key="sd_btn_test_fb"):
        ok_fb, msg_fb = _verify_fb_page(target_page_id.strip(), target_page_token.strip())
        if ok_fb:
            st.success(msg_fb)
        else:
            st.error(msg_fb)

    st.divider()
    doc_title_url = st.text_input(
        "📄 Link Google Docs — Tiêu đề & Hashtag (1. 2. 3...)",
        value=saved_cfg.get("doc_title_url", ""),
        placeholder="Dán link Google Docs chứa tiêu đề video...",
        key="sd_doc_title_url",
    )
    doc_aff_url = st.text_input(
        "🔗 Link Google Docs — Link Affiliate Shopee (1. 2. 3...)",
        value=saved_cfg.get("doc_aff_url", ""),
        placeholder="Dán link Google Docs chứa link Shopee affiliate...",
        key="sd_doc_aff_url",
    )

    v_src_col1, v_src_col2 = st.columns([2.2, 1.3])
    folder_video_url = v_src_col1.text_input(
        "📁 Link thư mục Google Drive chứa video (1.mp4, 2.mp4...)",
        value=saved_cfg.get("folder_video_url", ""),
        placeholder="Dán link thư mục Google Drive chứa kho video...",
        key="sd_folder_video_url",
    )
    gdrive_api_key = v_src_col2.text_input(
        "🔑 Google Drive API Key (để đọc đủ 300+ video)",
        value=saved_cfg.get("gdrive_api_key") or vault.get("GOOGLE_DRIVE_API_KEY", ""),
        type="password",
        key="sd_gdrive_api_key",
        help="Tạo miễn phí tại Google Cloud Console -> APIs & Services -> Google Drive API -> Credentials -> API key.",
    )

    btn_save_cfg, btn_load_drive = st.columns(2)
    if btn_save_cfg.button("💾 Lưu cấu hình 3 link Drive & Page", use_container_width=True, key="sd_save_cfg"):
        _save_json(
            CFG_PATH,
            {
                "page_id": target_page_id.strip(),
                "page_token": target_page_token.strip(),
                "doc_title_url": doc_title_url.strip(),
                "doc_aff_url": doc_aff_url.strip(),
                "folder_video_url": folder_video_url.strip(),
                "gdrive_api_key": gdrive_api_key.strip(),
            },
        )
        st.success("Đã lưu cấu hình thành công!")

    if btn_load_drive.button("🔄 Quét & Khớp dữ liệu mới nhất (Docs + Drive + Live Sync)", type="primary", use_container_width=True, key="sd_scan_drive"):
        with st.spinner("Đang đọc Google Docs, link AFF đồng bộ live và thư mục video..."):
            ok_t, raw_t = _fetch_google_doc_text(doc_title_url)
            ok_a, raw_a = _fetch_google_doc_text(doc_aff_url)
            titles_map = _parse_numbered_lines(raw_t, is_link=False) if ok_t else {}
            aff_map = _parse_numbered_lines(raw_a, is_link=True) if ok_a else {}

            # Tự gộp thêm link AFF đồng bộ live từ máy PC lên GitHub (nếu có nhiều link hơn/mới hơn)
            ok_live_gh, raw_live_gh = _github_read_file("presets/shopee_aff_links_live.txt", vault)
            if ok_live_gh and raw_live_gh.strip():
                live_map = _parse_numbered_lines(raw_live_gh, is_link=True)
                aff_map.update(live_map)
            elif LIVE_AFF_PATH.exists():
                live_map = _parse_numbered_lines(LIVE_AFF_PATH.read_text(encoding="utf-8", errors="ignore"), is_link=True)
                aff_map.update(live_map)

            if not ok_t:
                st.error(f"Lỗi đọc Doc Tiêu đề: {raw_t}")
            if not ok_a and not aff_map:
                st.error(f"Lỗi đọc Doc Link AFF: {raw_a}")

            ok_v, vid_map, msg_v = _list_drive_folder_videos(folder_video_url, gdrive_api_key)
            st.session_state["sd_titles_map"] = titles_map
            st.session_state["sd_aff_map"] = aff_map
            st.session_state["sd_drive_videos"] = vid_map
            st.info(
                f"📊 Kết quả quét: **{len(titles_map)}** tiêu đề | **{len(aff_map)}** link Shopee AFF | **{len(vid_map)}** video từ Drive. ({msg_v})"
            )

with st.expander("📂 Tuỳ chọn bổ sung: Nạp video từ máy tính / Upload trực tiếp (1.mp4, 2.mp4...)", expanded=False):
    local_dir_str = st.text_input("Đường dẫn thư mục video trên máy (chạy local)", value="", placeholder=r"VD: D:\shopee_videos", key="sd_local_dir")
    uploaded_mp4s = st.file_uploader("Hoặc kéo thả trực tiếp file MP4 (1.mp4, 2.mp4...)", type=["mp4", "mov", "m4v"], accept_multiple_files=True, key="sd_upload_mp4s")

titles_map: dict[int, str] = st.session_state.get("sd_titles_map", {})
aff_map: dict[int, str] = st.session_state.get("sd_aff_map", {})
video_map: dict[int, dict] = dict(st.session_state.get("sd_drive_videos", {}))

if local_dir_str.strip() and Path(local_dir_str.strip()).is_dir():
    for fp in Path(local_dir_str.strip()).iterdir():
        if fp.is_file() and fp.suffix.lower() in (".mp4", ".mov", ".m4v", ".mkv"):
            m_num = re.match(r"^(\d+)\b", fp.name)
            if m_num:
                video_map[int(m_num.group(1))] = {"source": "local", "path": str(fp), "name": fp.name, "size_mb": round(fp.stat().st_size / (1024 * 1024), 2)}

if uploaded_mp4s:
    for uf in uploaded_mp4s:
        m_num = re.match(r"^(\d+)\b", uf.name)
        if m_num:
            video_map[int(m_num.group(1))] = {"source": "upload", "file_obj": uf, "name": uf.name, "size_mb": round(uf.size / (1024 * 1024), 2)}

# 2. CẤU HÌNH WATERMARK & LỊCH ĐĂNG
st.subheader("🎨 2. Watermark nhảy random & Lịch đăng random 2.0–2.5 giờ/video (né đêm)")
col_wm, col_sc = st.columns(2)

with col_wm:
    wm_text = st.text_input("Nội dung Watermark", value="GiaDinhSuDo", key="sd_wm_text")
    wm_mode = st.selectbox(
        "Kiểu chuyển động Watermark",
        options=["jump", "glide"],
        format_func=lambda x: "🔀 Nhảy random từng vị trí quanh màn hình (khuyên dùng)" if x == "jump" else "🌊 Lướt mềm liên tục quanh màn hình",
        key="sd_wm_mode",
    )
    w1, w2, w3 = st.columns(3)
    wm_jump_sec = w1.number_input("Nhảy mỗi (giây)", min_value=1.0, max_value=10.0, value=2.5, step=0.5, key="sd_wm_jump")
    wm_opacity = w2.slider("Độ rõ (%)", min_value=25, max_value=95, value=60, key="sd_wm_op")
    wm_scale = w3.slider("Cỡ chữ (%)", min_value=3.0, max_value=9.0, value=5.2, step=0.2, key="sd_wm_scale")

with col_sc:
    d1, d2 = st.columns(2)
    start_date = d1.date_input("📅 Ngày bắt đầu đợt này (Giờ VN)", key="sd_start_date")
    start_time_str = d2.text_input("⏰ Giờ bắt đầu đợt này (HH:MM)", key="sd_start_time")

    h1, h2 = st.columns(2)
    min_gap_h = h1.number_input("Giãn cách tối thiểu (giờ)", min_value=0.5, max_value=12.0, value=2.0, step=0.1, key="sd_min_h")
    max_gap_h = h2.number_input("Giãn cách tối đa (giờ)", min_value=0.5, max_value=24.0, value=2.5, step=0.1, key="sd_max_h")
    skip_night = st.checkbox("🌙 Tự động né giờ đêm (chỉ đăng 07:00 – 22:50, luôn trước 23h)", value=True, key="sd_skip_night")

p_col1, p_col2 = st.columns([1.4, 1.6])
publish_mode = p_col1.selectbox(
    "📤 Chế độ đẩy lên Fanpage",
    options=["DRAFT", "SCHEDULED"],
    format_func=lambda x: "📝 Lưu Bản nháp (DRAFT) — Để gắn giỏ hàng Shopee góc trái trên FB" if x == "DRAFT" else "⏰ Hẹn lịch tự động 2–3h (SCHEDULED)",
    key="sd_publish_mode",
    help="Meta API không hỗ trợ tự gắn thẻ sản phẩm Shopee góc trái. Chọn DRAFT để đẩy sẵn video có watermark + tiêu đề vào Bản nháp rồi gắn thẻ sản phẩm trên FB/Meta Business Suite trong 5 giây.",
)
enable_auto_cmt = p_col2.checkbox(
    "💬 Tự động bình luận kèm Link Shopee AFF",
    value=True,
    key="sd_enable_auto_cmt",
)
use_gemini_cmt = p_col2.checkbox(
    "🤖 Dùng Gemini AI tự đổi nội dung bình luận khác nhau mỗi video (tránh spam trùng lặp)",
    value=True,
    key="sd_use_gemini_cmt",
    disabled=(not enable_auto_cmt),
)
gemini_api_key_ready = _resolve_gemini_api_key(vault)
if enable_auto_cmt and use_gemini_cmt:
    g_c1, g_c2 = st.columns([2.4, 1.0])
    if gemini_api_key_ready:
        g_c1.caption(f"✅ Đã nạp **Gemini API Key** (`{gemini_api_key_ready[:6]}...{gemini_api_key_ready[-4:]}`).")
    else:
        gemini_api_key_ready = g_c1.text_input(
            "🔑 Nhập Gemini API Key (hoặc lưu ở Admin Cấu Hình)",
            value="",
            type="password",
            key="sd_gemini_key_override",
        ).strip()
    if g_c2.button("🧪 Test gọi Gemini AI", use_container_width=True, key="sd_btn_test_gemini"):
        sample_cmt, sample_src = _generate_unique_ai_comment(
            "Máy hút bụi giường nệm mini lực hút mạnh",
            "https://s.shopee.vn/test",
            "",
            gemini_api_key_ready,
            [],
        )
        if sample_src.startswith("Gemini"):
            st.success(f"✅ Gọi thành công **{sample_src}**: {sample_cmt.splitlines()[0]}")
        else:
            st.error(f"❌ Chưa gọi được Gemini: {sample_src}")
cmt_template = st.text_area(
    "💬 Mẫu bình luận dự phòng (dùng khi tắt Gemini AI — {link} là vị trí chèn link)",
    value="🛒 Link mua sản phẩm chính hãng ưu đãi tại đây nha cả nhà:\n{link}",
    height=68,
    key="sd_cmt_tpl",
    disabled=(not enable_auto_cmt),
)

# 3. CHỌN DANH SÁCH SẢN PHẨM & XEM TRƯỚC LỊCH ĐĂNG
st.subheader("📋 3. Bảng đối chiếu sản phẩm & Xem trước lịch đăng nối tiếp")

all_nums = sorted(set(titles_map.keys()) | set(aff_map.keys()) | set(video_map.keys()))
if not all_nums:
    st.warning("👆 Bấm **🔄 Quét & Khớp dữ liệu mới nhất** ở mục 1 để tải danh sách sản phẩm.")
else:
    f1, f2, f3, f4 = st.columns([1, 1, 1.5, 1.5])
    stt_from = f1.number_input("Từ STT (tự gợi ý STT kế tiếp)", min_value=1, max_value=9999, key="sd_stt_from")
    stt_to = f2.number_input("Đến STT", min_value=1, max_value=9999, value=max(all_nums), key="sd_stt_to")
    only_ready = f3.checkbox("✅ Chỉ chọn mục có ĐỦ Video + Title + Link AFF", value=True, key="sd_only_ready")
    skip_posted = f4.checkbox("🚫 Bỏ qua STT đã lên lịch trước đó", value=True, key="sd_skip_posted")

    selected_items = []
    preview_rows = []
    for idx in all_nums:
        if idx < stt_from or idx > stt_to:
            continue
        has_v, has_t, has_a = idx in video_map, idx in titles_map, idx in aff_map
        is_posted = str(idx) in history_map

        if only_ready and not (has_v and has_t and has_a):
            continue
        if skip_posted and is_posted:
            continue

        status_lbl = "✅ Sẵn sàng" if (has_v and has_t and has_a) else "⚠️ Thiếu dữ liệu"
        if is_posted:
            status_lbl = f"📌 Đã hẹn ({history_map[str(idx)].get('scheduled_vn', '')})"

        selected_items.append(idx)
        preview_rows.append(
            {
                "STT": idx,
                "Video": video_map[idx]["name"] if has_v else "❌ Chưa có",
                "Tiêu đề": (titles_map[idx][:65] + "...") if has_t and len(titles_map[idx]) > 65 else titles_map.get(idx, "❌ Thiếu"),
                "Link Shopee AFF": aff_map.get(idx, "❌ Chưa có"),
                "Trạng thái": status_lbl,
            }
        )

    try:
        hh, mm = [int(x) for x in start_time_str.strip().replace("h", ":").split(":")[:2]]
        start_dt_vn = datetime(start_date.year, start_date.month, start_date.day, hh, mm, tzinfo=VN_TZ)
    except Exception:
        start_dt_vn = cursor_info["next_dt"]
        st.warning("Định dạng giờ bắt đầu chưa chuẩn (HH:MM), đang dùng giờ tự nối tiếp.")

    sched_seed_key = f"{selected_items}_{start_dt_vn.isoformat()}_{min_gap_h}_{max_gap_h}_{skip_night}"
    if st.session_state.get("sd_sched_key") != sched_seed_key:
        st.session_state["sd_sched_key"] = sched_seed_key
        st.session_state["sd_sched_times"] = _generate_schedule_times(len(selected_items), start_dt_vn, min_gap_h, max_gap_h, skip_night)
    sched_times: list[datetime] = st.session_state.get("sd_sched_times", [])

    for row, dt_vn in zip(preview_rows, sched_times):
        row["Giờ lên sóng (VN)"] = dt_vn.strftime("%d/%m/%Y %H:%M")

    st.dataframe(preview_rows, use_container_width=True, hide_index=True)

    runnable_indices = [i for i, idx in enumerate(selected_items) if idx in video_map and idx in titles_map]
    st.caption(f"Đang chọn **{len(runnable_indices)}** video hợp lệ để đóng watermark `{wm_text}` & hẹn lịch nối tiếp lên Page **{DEFAULT_PAGE_NAME} ({target_page_id})**.")

    if st.button("🚀 BẮT ĐẦU ĐÓNG WATERMARK & LÊN LỊCH HÀNG LOẠT", type="primary", use_container_width=True, disabled=(len(runnable_indices) == 0), key="sd_btn_run"):
        ok_fb, msg_fb = _verify_fb_page(target_page_id.strip(), target_page_token.strip())
        if not ok_fb:
            st.error(f"Dừng lại — Token/Page ID chưa kết nối được với Facebook: {msg_fb}")
            st.stop()

        prog = st.progress(0.0)
        log_box = st.empty()
        logs = []
        done_count = 0
        recent_ai_cmts: list[str] = []
        _, resolved_tok_run, _ = _resolve_page_token(target_page_id.strip(), target_page_token.strip())
        active_gem_key = gemini_api_key_ready or _resolve_gemini_api_key(vault)

        with tempfile.TemporaryDirectory(prefix="shopee_reels_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            total = len(runnable_indices)

            for step_i, list_pos in enumerate(runnable_indices, 1):
                idx = selected_items[list_pos]
                dt_vn = sched_times[list_pos]
                now_check = datetime.now(VN_TZ)
                if (dt_vn - now_check).total_seconds() < 15 * 60:
                    dt_vn = now_check + timedelta(minutes=20)
                if (dt_vn - now_check).days > 28:
                    logs.append(f"⚠️ STT {idx}: Quá giới hạn hẹn lịch 29 ngày của Meta ({dt_vn.strftime('%d/%m %H:%M')}) — bỏ qua.")
                    log_box.markdown("\n\n".join(logs))
                    continue

                vinfo = video_map[idx]
                caption = titles_map[idx]
                aff_link = aff_map.get(idx, "").strip()

                logs.append(f"⏳ **[{step_i}/{total}] STT {idx}** (`{vinfo['name']}`) → dự kiến đăng **{dt_vn.strftime('%d/%m/%Y %H:%M')}**...")
                log_box.markdown("\n\n".join(logs))

                raw_mp4 = tmp_path / f"raw_{idx}.mp4"
                if vinfo["source"] == "drive":
                    ok_dl, msg_dl = _download_drive_video(vinfo["file_id"], raw_mp4)
                    if not ok_dl:
                        logs[-1] = f"❌ **STT {idx}**: Lỗi tải video từ Drive — {msg_dl}"
                        log_box.markdown("\n\n".join(logs))
                        prog.progress(step_i / total)
                        continue
                elif vinfo["source"] == "local":
                    shutil.copy2(vinfo["path"], raw_mp4)
                else:
                    raw_mp4.write_bytes(vinfo["file_obj"].getvalue())

                wm_mp4 = tmp_path / f"wm_{idx}.mp4"
                ok_wm, msg_wm = _apply_random_watermark(
                    raw_mp4, wm_mp4, wm_text.strip() or "GiaDinhSuDo", wm_jump_sec, wm_opacity, wm_scale, wm_mode
                )
                if not ok_wm:
                    logs[-1] = f"❌ **STT {idx}**: {msg_wm}"
                    log_box.markdown("\n\n".join(logs))
                    prog.progress(step_i / total)
                    continue

                clean_cap_no_sp = re.sub(r'#(shopeevideo|shopeecreator)\b', '', str(caption or ''), flags=re.IGNORECASE).strip()
                auto_tags_gm = _build_product_hashtags_gemini(clean_cap_no_sp, active_gem_key)
                caption = f"{clean_cap_no_sp}\n\n{auto_tags_gm}".strip()
                ok_up, vid_id, msg_up = _upload_scheduled_reel(
                    wm_mp4, target_page_id.strip(), target_page_token.strip(), caption, int(dt_vn.timestamp()), video_state=publish_mode
                )
                if not ok_up:
                    logs[-1] = f"❌ **STT {idx}**: {msg_up}"
                    log_box.markdown("\n\n".join(logs))
                    prog.progress(step_i / total)
                    continue

                cmt_status = "Đã tắt"
                cmt_body_saved = ""
                cmt_is_queued = False
                if enable_auto_cmt and aff_link:
                    if use_gemini_cmt:
                        cmt_body, ai_src = _generate_unique_ai_comment(caption, aff_link, cmt_template, active_gem_key, recent_ai_cmts)
                        recent_ai_cmts.append(cmt_body)
                    else:
                        cmt_body = cmt_template.replace("{link}", aff_link).strip()
                        ai_src = "Mẫu cố định"
                    ok_gh, msg_gh = _enqueue_247_comment(
                        vid_id, target_page_id.strip(), resolved_tok_run, f"STT {idx} - {caption[:50]}", cmt_body, vault
                    )
                    cmt_body_saved = cmt_body
                    cmt_is_queued = True
                    cmt_status = f"✅ Hàng đợi 24/7 [{ai_src}]" if ok_gh else f"⚠️ Lưu local ({msg_gh})"

                rec_item = {
                    "video_id": vid_id,
                    "mode": publish_mode,
                    "scheduled_vn": dt_vn.strftime("%d/%m/%Y %H:%M") if publish_mode == "SCHEDULED" else "Bản nháp (DRAFT)",
                    "page_id": target_page_id.strip(),
                    "aff_link": aff_link,
                    "comment_queued": cmt_is_queued,
                    "comment_text": cmt_body_saved,
                }
                if publish_mode == "SCHEDULED":
                    rec_item["scheduled_unix"] = int(dt_vn.timestamp())
                history_map[str(idx)] = rec_item
                _save_and_sync_history(history_map, vault)
                st.session_state["sd_history_map"] = history_map
                done_count += 1

                logs[-1] = (
                    f"✅ **STT {idx}** đã lên lịch lúc **{dt_vn.strftime('%d/%m/%Y %H:%M')}** "
                    f"(Reel ID: `{vid_id}`) | Bình luận AFF: {cmt_status}"
                )
                log_box.markdown("\n\n".join(logs))
                prog.progress(step_i / total)
                raw_mp4.unlink(missing_ok=True)
                wm_mp4.unlink(missing_ok=True)

        # Tự tính lại mốc tiếp theo ngay sau khi chạy xong đợt
        st.session_state["sd_cursor_info"] = _compute_resume_cursor(history_map, None, min_gap_h, max_gap_h, skip_night)
        st.session_state["sd_apply_cursor_to_widgets"] = True
        st.success(f"🎉 Hoàn tất! Đã đẩy thành công **{done_count}/{len(runnable_indices)}** video ({publish_mode}) và đã lưu mốc STT lên GitHub.")
        copy_lines = []
        for list_pos in runnable_indices:
            idx = selected_items[list_pos]
            if str(idx) in history_map:
                dt_lbl = sched_times[list_pos].strftime("%d/%m %H:%M")
                copy_lines.append(f"STT {idx} (Gợi ý giờ: {dt_lbl}) | {aff_map.get(idx, '')}")
        if copy_lines:
            st.info("📋 Bảng Link Shopee AFF & khung giờ gợi ý 2–3h để bạn copy dán gắn giỏ hàng góc trái trên Facebook / Meta Business Suite:")
            st.code("\n".join(copy_lines), language="text")


# 4. BỔ SUNG BÌNH LUẬN GEMINI AI CHO VIDEO ĐÃ LÊN LỊCH / ĐÃ ĐĂNG (QUÊN TÍCH BÌNH LUẬN)
st.divider()
with st.expander("🧩 4. Bổ sung bình luận Gemini AI cho các video ĐÃ LÊN LỊCH / ĐÃ ĐĂNG (quên tích bình luận)", expanded=True):
    st.caption(
        "Dùng khi bạn đã lên lịch xong nhưng quên tích mục bình luận. "
        "Tool sẽ dùng Gemini AI viết câu bình luận khác nhau cho từng video: video nào đã lên sóng sẽ bắn bình luận ngay, "
        "video nào còn đang hẹn lịch sẽ tự xếp vào hàng đợi GitHub Actions 24/7."
    )
    hist_nums = sorted(int(k) for k in history_map.keys() if str(k).isdigit() and isinstance(history_map[k], dict) and history_map[k].get("video_id"))
    if not hist_nums:
        st.info("Chưa có lịch sử video đã lên lịch trong presets/shopee_drive_history.json. Hãy bấm **🔄 Check lại mốc lịch FB & GitHub** ở đầu trang nếu bạn mới chạy trên máy khác.")
    else:
        bf1, bf2, bf3 = st.columns([1, 1, 2])
        bf_from = bf1.number_input("Bổ sung từ STT", min_value=1, max_value=9999, value=min(hist_nums), key="sd_bf_from")
        bf_to = bf2.number_input("Đến STT", min_value=1, max_value=9999, value=min(max(hist_nums), min(hist_nums) + 14), key="sd_bf_to")
        bf_only_missing = bf3.checkbox("🚫 Chỉ chọn video chưa có bình luận (bỏ tích để viết lại bằng Gemini AI cho các bài đã dùng mẫu xoay vòng)", value=True, key="sd_bf_only_missing")

        bf_targets = []
        bf_rows = []
        for idx in hist_nums:
            if idx < bf_from or idx > bf_to:
                continue
            rec = history_map[str(idx)]
            already_cmt = bool(rec.get("comment_queued"))
            if bf_only_missing and already_cmt:
                continue
            link_val = str(rec.get("aff_link") or aff_map.get(idx) or "").strip()
            bf_targets.append((idx, rec, link_val))
            bf_rows.append(
                {
                    "STT": idx,
                    "Reel ID": str(rec.get("video_id")),
                    "Lịch / Trạng thái": str(rec.get("scheduled_vn") or rec.get("mode") or ""),
                    "Link Shopee AFF": link_val if link_val else "❌ Thiếu (hãy bấm Quét dữ liệu ở mục 1)",
                    "Bình luận": "✅ Đã thêm" if already_cmt else "⏳ Chưa có",
                }
            )

        if bf_rows:
            st.dataframe(bf_rows, use_container_width=True, hide_index=True)
        else:
            st.success("Tất cả các video trong khoảng STT này đều đã được bổ sung bình luận.")

        valid_bf = [(idx, rec, lnk) for idx, rec, lnk in bf_targets if lnk]
        if st.button(
            f"🤖 TẠO BÌNH LUẬN GEMINI KHÁC NHAU & THÊM CHO {len(valid_bf)} VIDEO ĐÃ CHỌN",
            type="primary",
            use_container_width=True,
            disabled=(len(valid_bf) == 0),
            key="sd_backfill_btn",
        ):
            ok_tok, resolved_bf_tok, msg_tok = _resolve_page_token(target_page_id.strip(), target_page_token.strip())
            if not ok_tok:
                st.error(f"Dừng lại — Token/Page ID chưa hợp lệ: {msg_tok}")
                st.stop()

            bf_gem_key = _resolve_gemini_api_key(vault) or str(st.session_state.get("sd_gemini_key_override") or "").strip()
            bf_prog = st.progress(0.0)
            bf_log_box = st.empty()
            bf_logs = []
            bf_recent: list[str] = []
            batch_to_queue: list[dict] = []
            posted_now_cnt = 0

            for pos_i, (idx, rec, lnk) in enumerate(valid_bf, 1):
                vid_id = str(rec["video_id"]).strip()
                pid_item = str(rec.get("page_id") or target_page_id).strip()
                is_live, live_post_id, fb_desc = _fetch_reel_info_and_live(vid_id, resolved_bf_tok)
                cap_use = titles_map.get(idx) or fb_desc or f"Sản phẩm Shopee STT {idx}"

                cmt_body, ai_src = _generate_unique_ai_comment(cap_use, lnk, cmt_template, bf_gem_key, bf_recent)
                bf_recent.append(cmt_body)
                first_line = cmt_body.splitlines()[0]

                if is_live:
                    ok_now, msg_now = _post_comment_now(vid_id, live_post_id, resolved_bf_tok, cmt_body)
                    if ok_now:
                        posted_now_cnt += 1
                        bf_logs.append(f"✅ **STT {idx}** (Đã lên sóng → {msg_now}) | [{ai_src}]: *{first_line}*")
                    else:
                        batch_to_queue.append(
                            {
                                "video_id": vid_id,
                                "page_id": pid_item,
                                "access_token": resolved_bf_tok,
                                "title": f"STT {idx} - {cap_use[:45]}",
                                "comment_with_link": cmt_body,
                            }
                        )
                        bf_logs.append(f"⏳ **STT {idx}** (Chuyển hàng đợi 24/7) | [{ai_src}]: *{first_line}*")
                else:
                    batch_to_queue.append(
                        {
                            "video_id": vid_id,
                            "page_id": pid_item,
                            "access_token": resolved_bf_tok,
                            "title": f"STT {idx} - {cap_use[:45]}",
                            "comment_with_link": cmt_body,
                        }
                    )
                    bf_logs.append(f"⏰ **STT {idx}** (Hẹn lịch → đã xếp hàng đợi 24/7) | [{ai_src}]: *{first_line}*")

                rec["aff_link"] = lnk
                rec["comment_queued"] = True
                rec["comment_text"] = cmt_body
                history_map[str(idx)] = rec

                bf_log_box.markdown("\n\n".join(bf_logs))
                bf_prog.progress(pos_i / len(valid_bf))
                if bf_gem_key and pos_i < len(valid_bf):
                    time.sleep(1.2)

            gh_msg = "Không cần xếp thêm hàng đợi."
            if batch_to_queue:
                ok_bq, gh_msg = _enqueue_247_comments_batch(batch_to_queue, vault)
                if not ok_bq:
                    st.warning(f"Lưu ý đồng bộ GitHub hàng đợi: {gh_msg}")

            _save_and_sync_history(history_map, vault)
            st.session_state["sd_history_map"] = history_map
            st.success(
                f"🎉 Hoàn tất bổ sung cho **{len(valid_bf)}** video: bắn ngay **{posted_now_cnt}** video đã lên sóng "
                f"& xếp hàng đợi 24/7 **{len(batch_to_queue)}** video đang hẹn lịch ({gh_msg})."
            )
