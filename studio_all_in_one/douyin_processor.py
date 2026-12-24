import asyncio
import base64
import json
import re
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

from studio_all_in_one.product_namer import get_gemini_api_key


def _probe_video(video_path: str) -> dict:
    info = {"duration": 18.0, "width": 1080, "height": 1920}
    try:
        cmd = [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height:format=duration",
            "-of", "json", str(video_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
        if res.returncode == 0 and res.stdout.strip():
            d = json.loads(res.stdout)
            st_list = d.get("streams") or []
            if st_list:
                info["width"] = int(st_list[0].get("width") or 1080)
                info["height"] = int(st_list[0].get("height") or 1920)
            dur = float((d.get("format") or {}).get("duration") or 0)
            if dur > 0.5:
                info["duration"] = dur
    except Exception:
        pass
    return info


def _sec_to_srt(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms >= 1000:
        s += 1
        ms = 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_douyin_links(raw_text: str) -> list[str]:
    if not raw_text:
        return []
    urls = re.findall(r"https?://[^\s<>\"'\)\]]+", str(raw_text))
    out, seen = [], set()
    for u in urls:
        u = u.rstrip(".,;:!?，。；：！？")
        if any(dom in u.lower() for dom in ("douyin.com", "iesdouyin.com", "tiktok.com")) and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def _fetch_mp4_bytes(file_url: str, dest: Path, referer: str = "https://www.douyin.com/") -> bool:
    req = urllib.request.Request(
        file_url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
            "Referer": referer,
        },
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        blob = resp.read()
    if blob and len(blob) > 50_000 and not blob[:64].lstrip().startswith(b"<"):
        dest.write_bytes(blob)
        return True
    return False


def download_douyin_no_wm(url: str, dest_dir: Path, idx: int = 1) -> dict:
    dest_dir.mkdir(parents=True, exist_ok=True)
    clean_u = str(url or "").strip()
    out_mp4 = dest_dir / f"dy_src_{idx}_{int(time.time())}.mp4"

    # 1. yt-dlp
    try:
        res = subprocess.run(
            ["yt-dlp", "--no-warnings", "--no-playlist", "-f", "mp4/best[ext=mp4]/best", "-o", str(out_mp4), clean_u],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
        )
        if res.returncode == 0 and out_mp4.exists() and out_mp4.stat().st_size > 50_000:
            return {"ok": True, "video_path": str(out_mp4)}
    except Exception:
        pass

    # 2. API giai link no-watermark
    try:
        api_u = f"https://www.tikwm.com/api/?url={urllib.parse.quote(clean_u, safe='')}&hd=1"
        req = urllib.request.Request(api_u, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
        data_obj = payload.get("data") if isinstance(payload, dict) else None
        if isinstance(data_obj, dict):
            for k in ("hdplay", "play", "wmplay"):
                v_u = str(data_obj.get(k) or "").strip()
                if v_u.startswith("//"):
                    v_u = "https:" + v_u
                if v_u.startswith("http") and _fetch_mp4_bytes(v_u, out_mp4):
                    return {"ok": True, "video_path": str(out_mp4)}
    except Exception:
        pass

    # 3. Mobile HTML fallback
    try:
        mob_ua = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 Version/16.6 Mobile/15E148 Safari/604.1"
        req_r = urllib.request.Request(clean_u, headers={"User-Agent": mob_ua})
        with urllib.request.urlopen(req_r, timeout=20) as resp_r:
            fin_u = resp_r.geturl()
            html = resp_r.read().decode("utf-8", errors="ignore")
        m_play = re.search(r'"play_addr"\s*:\s*\{[^}]*"url_list"\s*:\s*\[\s*"([^"]+)"', html)
        if m_play:
            raw_v = m_play.group(1).encode("utf-8").decode("unicode_escape").replace("playwm", "play")
            if raw_v.startswith("//"):
                raw_v = "https:" + raw_v
            if raw_v.startswith("http") and _fetch_mp4_bytes(raw_v, out_mp4, referer=fin_u):
                return {"ok": True, "video_path": str(out_mp4)}
    except Exception:
        pass

    return {"ok": False, "error": f"Khong tai duoc link (link rieng tu hoac bi chan): {clean_u}"}


def analyze_and_translate_douyin(video_path: str, platform_target: str = "Shopee & Reels", note: str = "") -> dict:
    vp = Path(str(video_path))
    if not vp.exists():
        return {"ok": False, "error": "Khong tim thay file video."}

    vinfo = _probe_video(str(vp))
    dur = vinfo["duration"]
    api_key = get_gemini_api_key()
    if not api_key:
        return {"ok": False, "error": "Chua co GEMINI_API_KEY tai Tab 5 (Admin Cau Hinh)."}

    frames_b64, audio_b64 = [], ""
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        for i, r in enumerate((0.08, 0.28, 0.50, 0.72, 0.90)):
            jpg = td_p / f"f_{i}.jpg"
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{max(0.3, dur * r):.2f}", "-i", str(vp), "-frames:v", "1", "-q:v", "5", "-vf", "scale=540:-1", str(jpg)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
            )
            if jpg.exists() and jpg.stat().st_size > 1000:
                frames_b64.append(base64.b64encode(jpg.read_bytes()).decode("ascii"))

        mp3 = td_p / "a.mp3"
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(vp), "-t", f"{min(45.0, dur):.1f}", "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", str(mp3)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
        )
        if mp3.exists() and 1500 < mp3.stat().st_size < 1_500_000:
            audio_b64 = base64.b64encode(mp3.read_bytes()).decode("ascii")

    cta = (
        "Câu cuối kêu gọi bấm giỏ hàng góc trái màn hình để chốt đơn."
        if "shopee" in platform_target.lower()
        else "Câu cuối kêu gọi bấm link sản phẩm dưới bình luận ghim hoặc giỏ hàng."
    )

    prompt = (
        "Bạn là chuyên gia Việt hóa video Douyin (Trung Quốc) sang video review Affiliate chuyển đổi cao tại Việt Nam.\n"
        f"Video dài {dur:.1f} giây. Hãy nghe file âm thanh tiếng Trung VÀ đọc chữ Trung Quốc trong 5 khung hình.\n\n"
        "YÊU CẦU BẮT BUỘC:\n"
        "1. Trích xuất TÊN SẢN PHẨM CỤ THỂ bằng tiếng Việt có dấu (3-7 từ, cấm ghi chung chung).\n"
        "2. Đo tọa độ dọc Y (% chiều cao khung hình, 0-100) của dòng phụ đề chữ Trung Quốc gốc để đặt hộp che đè khít lên chữ cũ (thường 72-86).\n"
        "3. Dịch thoát ý sang kịch bản KOC Việt Nam súc tích, cuốn hút 3 giây đầu (Hook gây tò mò -> chứng minh thực tế -> chốt đơn). Xóa bỏ tên kênh Trung cũ. "
        f"{cta}\n{('Ghi chú thêm: ' + note) if note else ''}\n"
        f"4. Chia thành các đoạn phụ đề ngắn (6-11 từ/đoạn), phủ từ 0.2s đến {max(2.0, dur - 0.3):.1f}s.\n\n"
        'Trả về DUY NHẤT JSON: {"product_name": "...", "old_sub_y_pct": 78, "old_sub_height_pct": 12, "full_vietnamese_script": "...", "segments": [{"start": 0.2, "end": 2.8, "vi_sub": "..."}]}'
    )

    parts = [{"text": prompt}]
    for fb in frames_b64:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": fb}})
    if audio_b64:
        parts.append({"inline_data": {"mime_type": "audio/mp3", "data": audio_b64}})

    payload = {"contents": [{"parts": parts}], "generationConfig": {"temperature": 0.5, "responseMimeType": "application/json"}}
    parsed, last_err = None, ""
    for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=35) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            raw = re.sub(r"^```(?:json)?|```$", "", body["candidates"][0]["content"]["parts"][0]["text"].strip(), flags=re.MULTILINE).strip()
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed.get("segments"):
                break
        except Exception as e:
            last_err = str(e)

    if not isinstance(parsed, dict) or not parsed.get("segments"):
        return {"ok": False, "error": f"AI chua tach duoc sub: {last_err}"}

    srt_lines, vi_lines = [], []
    for idx, seg in enumerate(parsed["segments"], 1):
        st_s = float(seg.get("start", 0.0))
        en_s = max(st_s + 1.8, float(seg.get("end", st_s + 2.2)))
        vt = str(seg.get("vi_sub") or "").strip()
        if vt:
            vi_lines.append(vt)
            srt_lines.append(f"{idx}\n{_sec_to_srt(st_s)} --> {_sec_to_srt(en_s)}\n{vt}\n")

    return {
        "ok": True,
        "product_name": str(parsed.get("product_name") or "").strip(),
        "old_sub_y_pct": max(55, min(90, int(parsed.get("old_sub_y_pct") or 78))),
        "old_sub_height_pct": max(8, min(20, int(parsed.get("old_sub_height_pct") or 12))),
        "full_vietnamese_script": str(parsed.get("full_vietnamese_script") or " ".join(vi_lines)).strip(),
        "srt_text": "\n".join(srt_lines).strip() + "\n",
    }


def _tts_vi(text: str, out_mp3: Path, voice: str = "vi-VN-HoaiMyNeural", rate_pct: int = 15) -> bool:
    try:
        import edge_tts
        async def _go():
            await edge_tts.Communicate(text, voice=voice, rate=f"{rate_pct:+d}%").save(str(out_mp3))
        try:
            asyncio.run(_go())
        except RuntimeError:
            loop = asyncio.new_event_loop()
            loop.run_until_complete(_go())
            loop.close()
        return out_mp3.exists() and out_mp3.stat().st_size > 1000
    except Exception:
        return False


def render_douyin_video(
    input_video: str,
    srt_text: str,
    full_script: str,
    output_video: str,
    cover_y_pct: int = 78,
    cover_h_pct: int = 12,
    box_opacity: float = 0.88,
    voice_name: str = "vi-VN-HoaiMyNeural",
    voice_rate_pct: int = 15,
    mirror_flip: bool = False,
) -> dict:
    in_p, out_p = Path(str(input_video)), Path(str(output_video))
    if not in_p.exists():
        return {"ok": False, "error": "Khong tim thay video dau vao."}

    vinfo = _probe_video(str(in_p))
    w, h = vinfo["width"], vinfo["height"]

    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        srt_p = td_p / "vi.srt"
        srt_p.write_text(srt_text.strip() + "\n", encoding="utf-8")

        box_h = max(int(h * (cover_h_pct / 100.0)), int(h * 0.10))
        box_y = max(0, min(h - box_h, int(h * (cover_y_pct / 100.0) - box_h / 2)))
        box_x, box_w = int(w * 0.04), int(w * 0.92)
        margin_v = max(36, int(h - (box_y + box_h * 0.78)))
        font_size = max(14, int(w * 0.017))
        esc_srt = str(srt_p.resolve()).replace("\\", "/").replace(":", "\\:")

        style = f"FontName=Arial,FontSize={font_size},PrimaryColour=&H0000FFFF,OutlineColour=&H00000000,BackColour=&H80000000,BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV={margin_v}"
        vf = []
        if mirror_flip:
            vf.append("hflip")
        vf.append(f"drawbox=x={box_x}:y={box_y}:w={box_w}:h={box_h}:color=black@{box_opacity:.2f}:t=fill")
        vf.append(f"subtitles='{esc_srt}':force_style='{style}'")

        logo_p = Path(__file__).resolve().parent / "brand_logo_sudo_clean.png"
        use_logo = logo_p.exists()
        tts_p = td_p / "voice.mp3"
        has_tts = bool(full_script.strip()) and _tts_vi(full_script.strip(), tts_p, voice=voice_name, rate_pct=voice_rate_pct)

        cmd = ["ffmpeg", "-y", "-i", str(in_p)]
        if use_logo:
            cmd.extend(["-i", str(logo_p)])
        if has_tts:
            cmd.extend(["-i", str(tts_p)])

        base_vf = ",".join(vf)
        if use_logo:
            lw = max(90, int(w * 0.22))
            cmd.extend(["-filter_complex", f"[0:v]{base_vf}[v1];[1:v]scale={lw}:-1[lg];[v1][lg]overlay=W-w-18:H-h-18[vout]", "-map", "[vout]"])
        else:
            cmd.extend(["-vf", base_vf, "-map", "0:v:0"])

        if has_tts:
            a_idx = 2 if use_logo else 1
            cmd.extend(["-map", f"{a_idx}:a:0", "-c:a", "aac", "-b:a", "128k", "-shortest"])
        else:
            cmd.extend(["-an"])

        cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", str(out_p)])
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
        if res.returncode != 0 or not out_p.exists():
            return {"ok": False, "error": res.stderr[-400:]}
    return {"ok": True, "output_video": str(out_p)}
