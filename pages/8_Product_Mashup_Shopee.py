from __future__ import annotations

import csv
import io
import json
import random
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import requests
import streamlit as st

st.set_page_config(page_title="Auto Product Mashup (Shopee Aff)", page_icon="🔥", layout="wide")

BGM_DIR = Path("assets/bgm_drops")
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
    import os
    return os.environ.get("GEMINI_API_KEY", "").strip()


def _list_bgms() -> list[Path]:
    if not BGM_DIR.exists():
        return []
    return sorted([p for p in BGM_DIR.glob("*.mp3") if p.stat().st_size > 10_000])


def _search_tiktok_videos(query: str, max_results: int = 5) -> list[dict[str, str]]:
    """Tìm video TikTok theo từ khóa qua tikwm API (fallback yt-dlp)."""
    found: list[dict[str, str]] = []
    # 1. Thử tikwm search API (nhanh, không watermark)
    try:
        r = requests.get(
            "https://www.tikwm.com/api/feed/search",
            params={"keywords": query, "count": max_results + 5, "cursor": 0},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=20,
        )
        if r.status_code == 200:
            data = (r.json() or {}).get("data") or {}
            videos = data.get("videos") or []
            for v in videos:
                play_url = v.get("play") or v.get("wmplay")
                if not play_url:
                    continue
                if play_url.startswith("/"):
                    play_url = "https://www.tikwm.com" + play_url
                found.append({
                    "title": str(v.get("title") or ""),
                    "url": play_url,
                    "author": str((v.get("author") or {}).get("nickname") or ""),
                    "duration": str(v.get("duration") or 0),
                })
                if len(found) >= max_results:
                    break
    except Exception:
        pass

    if found:
        return found

    # 2. Fallback yt-dlp nếu tikwm bị chặn
    try:
        cmd = [
            "yt-dlp",
            f"tiktoksearch{max_results}:{query}",
            "--dump-json",
            "--no-warnings",
            "--skip-download",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                jd = json.loads(line)
                u = jd.get("webpage_url") or jd.get("url")
                if u:
                    found.append({
                        "title": str(jd.get("title") or ""),
                        "url": str(u),
                        "author": str(jd.get("uploader") or ""),
                        "duration": str(jd.get("duration") or 0),
                    })
            except Exception:
                continue
    except Exception:
        pass
    return found[:max_results]


def _download_video(item: dict[str, str], out_path: Path) -> bool:
    url = item.get("url", "")
    if not url:
        return False
    # Tải trực tiếp nếu là link .mp4 từ tikwm
    if "tikwm.com" in url or url.endswith(".mp4"):
        try:
            with requests.get(url, stream=True, headers={"User-Agent": "Mozilla/5.0"}, timeout=35) as r:
                if r.status_code == 200:
                    with open(out_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1024 * 256):
                            if chunk:
                                f.write(chunk)
                    if out_path.exists() and out_path.stat().st_size > 50_000:
                        return True
        except Exception:
            pass
    # Fallback yt-dlp
    try:
        cmd = ["yt-dlp", "-f", "mp4/best", "-o", str(out_path), "--no-warnings", url]
        subprocess.run(cmd, capture_output=True, timeout=60)
        return out_path.exists() and out_path.stat().st_size > 50_000
    except Exception:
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
    """Dùng Gemini viết sub mới hoàn toàn, tiêu đề + #giadinhsudo và hashtag chung sạch."""
    fallback_title = _sanitize_for_shopee(f"Review nhanh {product_name} đáng mua nhất hiện nay") + " #giadinhsudo"
    fallback_sub = _sanitize_for_shopee(f"Ai đang tìm {product_name} thì tham khảo ngay mẫu này, dùng rất tiện lợi và bền đẹp.")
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
        "2. Viết lại 1 câu sub/thuyết minh ngắn (sub_text, 12-22 từ) hấp dẫn, tự nhiên để chèn trực tiếp lên video.\n"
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
    logo_path: Path | None,
) -> bool:
    """Cắt, chuẩn hóa 1080x1920, ghép nối nhiều clip, chèn nhạc nền, sub và watermark/logo."""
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

    # Chèn logo ảnh PNG nếu có
    if logo_path and logo_path.exists():
        inputs += ["-i", str(logo_path)]
        v_filters.append(f"[{in_idx}:v]scale=180:-1[lg];{last_v}[lg]overlay=W-w-36:36[vlg]")
        last_v = "[vlg]"
        in_idx += 1

    # Chèn watermark chữ & sub nếu hệ thống có font hỗ trợ drawtext
    safe_wm = watermark_text.replace("'", "").replace(":", " ")
    safe_sub = sub_text.replace("'", "").replace(":", " ")[:90]
    draw_parts = []
    if safe_wm:
        draw_parts.append(
            f"drawtext=text='{safe_wm}':fontcolor=white@0.85:fontsize=34:x=36:y=42:box=1:boxcolor=black@0.35:boxborderw=8"
        )
    if safe_sub:
        draw_parts.append(
            f"drawtext=text='{safe_sub}':fontcolor=yellow:fontsize=40:x=(w-text_w)/2:y=h-220:box=1:boxcolor=black@0.55:boxborderw=12"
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
st.title("🔥 Auto Product Mashup → Video Shopee Affiliate")
st.caption("Chỉ cần nhập tên sản phẩm → tự tìm 4–5 video TikTok → tải & lắp ghép thành 1 video mới → tự viết Sub sạch Shopee, đóng Watermark/Logo & xuất MP4.")

c1, c2 = st.columns([2, 1])
with c1:
    product_query = st.text_input("Tên sản phẩm cần làm video", placeholder="VD: Nồi chiên không dầu Sunhouse SHD4026")
    gemini_key_in = st.text_input("Gemini API Key (để trống sẽ tự lấy từ secrets/env)", type="password")
with c2:
    num_videos = st.slider("Số video TikTok tải về để ghép", min_value=2, max_value=6, value=4)
    sec_per_clip = st.slider("Số giây lấy từ mỗi video", min_value=2.0, max_value=8.0, value=4.5, step=0.5)

c3, c4 = st.columns(2)
with c3:
    wm_text = st.text_input("Watermark chữ (góc trái trên)", value="@giadinhsudo")
with c4:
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
        items = _search_tiktok_videos(product_query.strip(), max_results=num_videos)
        if not items:
            status.update(label="Không tìm thấy video phù hợp trên TikTok.", state="error")
            st.error("Thử rút gọn tên sản phẩm (bỏ mã phụ) hoặc chạy lại sau vài giây.")
            st.stop()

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
            status.update(label="Không tải được video nào (có thể bị chặn mạng/API).", state="error")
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
            logo_path=logo_p,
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