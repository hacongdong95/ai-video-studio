import asyncio
import base64
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path


def _get_gemini_key() -> str:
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


def _probe_video_info(video_path: str) -> dict:
    info = {"duration": 18.0, "width": 1080, "height": 1920}
    try:
        cmd = [
            "ffprobe", "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height:format=duration",
            "-of", "json", str(video_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            streams = data.get("streams") or []
            if streams:
                info["width"] = int(streams[0].get("width") or 1080)
                info["height"] = int(streams[0].get("height") or 1920)
            dur = float((data.get("format") or {}).get("duration") or 0)
            if dur > 0.5:
                info["duration"] = dur
    except Exception:
        pass
    return info


def _sec_to_srt_ts(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms >= 1000:
        s += 1
        ms = 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_douyin_links_from_text(raw_text: str) -> list[str]:
    if not raw_text:
        return []
    urls = re.findall(r"https?://[^\s<>\"'\)\]]+", str(raw_text))
    cleaned = []
    seen = set()
    for u in urls:
        u = u.rstrip(".,;:!?，。；：！？")
        if any(dom in u.lower() for dom in ("douyin.com", "iesdouyin.com", "tiktok.com")):
            if u not in seen:
                seen.add(u)
                cleaned.append(u)
    return cleaned


def _download_binary_url(file_url: str, dest_path: Path, referer: str = "https://www.douyin.com/") -> bool:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Referer": referer,
    }
    req = urllib.request.Request(file_url, headers=headers)
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = resp.read()
    if data and len(data) > 50_000 and not data[:64].lstrip().startswith(b"<"):
        dest_path.write_bytes(data)
        return True
    return False


def download_douyin_video_from_link(url: str, dest_dir: Path, idx: int = 1) -> dict:
    dest_dir.mkdir(parents=True, exist_ok=True)
    clean_u = str(url or "").strip()
    if not clean_u:
        return {"ok": False, "error": "Link trong."}

    ts_tag = int(time.time())
    out_mp4 = dest_dir / f"dy_src_{idx}_{ts_tag}.mp4"

    # Tang 1: yt-dlp
    try:
        cmd = [
            "yt-dlp",
            "--no-warnings",
            "--no-playlist",
            "-f", "mp4/best[ext=mp4]/best",
            "-o", str(out_mp4),
            clean_u,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
        if res.returncode == 0 and out_mp4.exists() and out_mp4.stat().st_size > 50_000:
            return {"ok": True, "video_path": str(out_mp4), "method": "yt-dlp"}
    except Exception:
        pass

    # Tang 2: API giai link khong logo
    api_endpoints = [
        f"https://www.tikwm.com/api/?url={urllib.parse.quote(clean_u, safe='')}&hd=1",
    ]
    for api_u in api_endpoints:
        try:
            req = urllib.request.Request(
                api_u,
                headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
            data_obj = payload.get("data") if isinstance(payload, dict) else None
            if isinstance(data_obj, dict):
                for key_cand in ("hdplay", "play", "wmplay"):
                    v_link = str(data_obj.get(key_cand) or "").strip()
                    if v_link.startswith("//"):
                        v_link = "https:" + v_link
                    if v_link.startswith("http"):
                        if _download_binary_url(v_link, out_mp4):
                            return {
                                "ok": True,
                                "video_path": str(out_mp4),
                                "title_hint": str(data_obj.get("title") or "").strip(),
                                "method": f"api:{key_cand}",
                            }
        except Exception:
            continue

    # Tang 3: Phan giai HTML di dong
    try:
        mob_ua = (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1"
        )
        req_r = urllib.request.Request(clean_u, headers={"User-Agent": mob_ua})
        with urllib.request.urlopen(req_r, timeout=20) as resp_r:
            final_url = resp_r.geturl()
            html_body = resp_r.read().decode("utf-8", errors="ignore")

        m_play = re.search(r'"play_addr"\s*:\s*\{[^}]*"url_list"\s*:\s*\[\s*"([^"]+)"', html_body)
        if m_play:
            raw_v = m_play.group(1).encode("utf-8").decode("unicode_escape").replace("playwm", "play")
            if raw_v.startswith("//"):
                raw_v = "https:" + raw_v
            if raw_v.startswith("http") and _download_binary_url(raw_v, out_mp4, referer=final_url):
                return {"ok": True, "video_path": str(out_mp4), "method": "mobile_html"}
    except Exception:
        pass

    return {
        "ok": False,
        "error": f"Khong tai duoc link nay (Douyin chan IP hoac link khoa rieng tu): {clean_u}",
    }


def extract_and_translate_douyin_video(
    video_path: str,
    platform_target: str = "Shopee & Reels",
    custom_note: str = "",
) -> dict:
    vp = Path(str(video_path))
    if not vp.exists():
        return {"ok": False, "error": f"Khong tim thay video: {video_path}"}

    vinfo = _probe_video_info(str(vp))
    dur = vinfo["duration"]
    api_key = _get_gemini_key()
    if not api_key:
        return {"ok": False, "error": "Chua cau hinh GEMINI_API_KEY tai Tab 5 (Admin Cau Hinh)."}

    frames_b64 = []
    audio_b64 = ""
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        sample_times = [max(0.3, dur * r) for r in (0.08, 0.28, 0.50, 0.72, 0.90)]
        for idx, ts in enumerate(sample_times):
            jpg_p = td_p / f"dy_f_{idx}.jpg"
            cmd_v = [
                "ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(vp),
                "-frames:v", "1", "-q:v", "5", "-vf", "scale=540:-1", str(jpg_p),
            ]
            subprocess.run(cmd_v, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            if jpg_p.exists() and jpg_p.stat().st_size > 1000:
                frames_b64.append(base64.b64encode(jpg_p.read_bytes()).decode("ascii"))

        mp3_p = td_p / "dy_audio.mp3"
        cmd_a = [
            "ffmpeg", "-y", "-i", str(vp), "-t", f"{min(45.0, dur):.1f}",
            "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", str(mp3_p),
        ]
        subprocess.run(cmd_a, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        if mp3_p.exists() and 1500 < mp3_p.stat().st_size < 1_500_000:
            audio_b64 = base64.b64encode(mp3_p.read_bytes()).decode("ascii")

    cta_rule = (
        "Câu cuối kêu gọi bấm vào giỏ hàng góc trái màn hình để nhận ưu đãi."
        if "shopee" in platform_target.lower()
        else "Câu cuối kêu gọi xem link sản phẩm dưới bình luận ghim hoặc giỏ hàng."
    )

    prompt = (
        "Bạn là chuyên gia bản địa hóa video Douyin (Trung Quốc) sang video review bán hàng Affiliate tại Việt Nam.\n"
        f"Video dài chính xác {dur:.1f} giây. Hãy nghe file âm thanh tiếng Trung đính kèm VÀ đọc chữ Trung Quốc xuất hiện trong 5 khung hình.\n\n"
        "NHIỆM VỤ BẮT BUỘC:\n"
        "1. Lọc ra TÊN SẢN PHẨM CỤ THỂ bằng tiếng Việt có dấu (3-7 từ, tuyệt đối cấm ghi chung chung kiểu 'Sản phẩm hot trend').\n"
        "2. Xác định chính xác tọa độ dọc Y (tính theo % chiều cao khung hình, từ 0 đến 100) của dòng phụ đề chữ Trung Quốc gốc trong ảnh để đặt hộp che đè khít lên chữ cũ (thường khoảng 72 đến 86).\n"
        "3. Dịch thoát ý nội dung tiếng Trung sang kịch bản review tiếng Việt tự nhiên như KOC Việt Nam thật, súc tích, giữ chân 3 giây đầu (Hook gây tò mò -> chứng minh thực tế -> chốt đơn). Loại bỏ hoàn toàn tên kênh Douyin cũ. "
        f"{cta_rule}\n"
        f"{('Ghi chú bổ sung: ' + custom_note) if custom_note else ''}\n"
        f"4. Chia kịch bản tiếng Việt thành các đoạn phụ đề ngắn (6-11 từ/đoạn để hiển thị gọn 1-2 dòng trên màn hình 9:16), phủ kín từ 0.2s đến {max(2.0, dur - 0.3):.1f}s.\n\n"
        "Trả về DUY NHẤT 1 JSON object hợp lệ:\n"
        "{\n"
        '  "product_name": "Tên sản phẩm cụ thể",\n'
        '  "old_sub_y_pct": 78,\n'
        '  "old_sub_height_pct": 12,\n'
        '  "full_vietnamese_script": "Toàn bộ lời thoại tiếng Việt liền mạch để đọc TTS",\n'
        '  "segments": [\n'
        '    {"start": 0.2, "end": 2.8, "zh_orig": "Câu gốc", "vi_sub": "Câu phụ đề tiếng Việt"}\n'
        "  ]\n"
        "}"
    )

    parts = [{"text": prompt}]
    for fb in frames_b64:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": fb}})
    if audio_b64:
        parts.append({"inline_data": {"mime_type": "audio/mp3", "data": audio_b64}})

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {"temperature": 0.55, "responseMimeType": "application/json"},
    }

    parsed = None
    last_err = ""
    for model_name in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash"):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=35) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            raw_txt = body["candidates"][0]["content"]["parts"][0]["text"].strip()
            raw_txt = re.sub(r"^```(?:json)?|```$", "", raw_txt, flags=re.MULTILINE).strip()
            parsed = json.loads(raw_txt)
            if isinstance(parsed, dict) and parsed.get("segments"):
                break
        except Exception as exc:
            last_err = str(exc)
            continue

    if not isinstance(parsed, dict) or not parsed.get("segments"):
        return {"ok": False, "error": f"Gemini chua tach duoc sub Douyin: {last_err or 'Khong co du lieu'}"}

    segs = parsed.get("segments") or []
    srt_lines = []
    clean_vi_lines = []
    for idx, seg in enumerate(segs, 1):
        st_s = float(seg.get("start", 0.0))
        en_s = float(seg.get("end", st_s + 2.2))
        if en_s <= st_s:
            en_s = st_s + 2.0
        vi_txt = str(seg.get("vi_sub") or "").strip()
        if not vi_txt:
            continue
        clean_vi_lines.append(vi_txt)
        srt_lines.append(f"{idx}\n{_sec_to_srt_ts(st_s)} --> {_sec_to_srt_ts(en_s)}\n{vi_txt}\n")

    srt_text = "\n".join(srt_lines).strip() + "\n"
    srt_out = vp.with_suffix(".douyin_vi.srt")
    srt_out.write_text(srt_text, encoding="utf-8")

    return {
        "ok": True,
        "product_name": str(parsed.get("product_name") or "").strip(),
        "old_sub_y_pct": max(55, min(90, int(parsed.get("old_sub_y_pct") or 78))),
        "old_sub_height_pct": max(8, min(20, int(parsed.get("old_sub_height_pct") or 12))),
        "full_vietnamese_script": str(parsed.get("full_vietnamese_script") or " ".join(clean_vi_lines)).strip(),
        "srt_text": srt_text,
        "srt_path": str(srt_out),
        "segments": segs,
    }


def _synth_vietnamese_tts(text: str, out_mp3: Path, voice: str = "vi-VN-HoaiMyNeural", rate_pct: int = 15) -> bool:
    try:
        import edge_tts
        rate_str = f"{rate_pct:+d}%"
        async def _run_tts():
            comm = edge_tts.Communicate(text, voice=voice, rate=rate_str)
            await comm.save(str(out_mp3))
        try:
            asyncio.run(_run_tts())
        except RuntimeError:
            loop = asyncio.new_event_loop()
            loop.run_until_complete(_run_tts())
            loop.close()
        return out_mp3.exists() and out_mp3.stat().st_size > 1000
    except Exception:
        return False


def render_douyin_localized_video(
    input_video: str,
    srt_text: str,
    full_script: str,
    output_video: str,
    cover_y_pct: int = 78,
    cover_h_pct: int = 12,
    box_opacity: float = 0.85,
    voice_name: str = "vi-VN-HoaiMyNeural",
    voice_rate_pct: int = 15,
    add_tts_voice: bool = True,
    add_brand_logo: bool = True,
    mirror_flip: bool = False,
) -> dict:
    in_p = Path(str(input_video))
    out_p = Path(str(output_video))
    if not in_p.exists():
        return {"ok": False, "error": "Khong tim thay file video Douyin dau vao."}

    vinfo = _probe_video_info(str(in_p))
    w, h = vinfo["width"], vinfo["height"]

    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        srt_p = td_p / "vi_sub.srt"
        srt_p.write_text(srt_text.strip() + "\n", encoding="utf-8")

        box_h = max(int(h * (cover_h_pct / 100.0)), int(h * 0.10))
        box_y = max(0, min(h - box_h, int(h * (cover_y_pct / 100.0) - box_h / 2)))
        box_x = int(w * 0.04)
        box_w = int(w * 0.92)

        margin_v = max(36, int(h - (box_y + box_h * 0.78)))
        font_size = max(14, int(w * 0.017))
        esc_srt = str(srt_p.resolve()).replace("\\", "/").replace(":", "\\:")

        force_style = (
            f"FontName=Arial,FontSize={font_size},PrimaryColour=&H0000FFFF,"
            f"OutlineColour=&H00000000,BackColour=&H80000000,BorderStyle=1,Outline=2,Shadow=1,"
            f"Alignment=2,MarginV={margin_v}"
        )

        vf_parts = []
        if mirror_flip:
            vf_parts.append("hflip")
        vf_parts.append(f"drawbox=x={box_x}:y={box_y}:w={box_w}:h={box_h}:color=black@{box_opacity:.2f}:t=fill")
        vf_parts.append(f"subtitles='{esc_srt}':force_style='{force_style}'")

        logo_p = Path(__file__).resolve().parent / "brand_logo_sudo_clean.png"
        use_logo = add_brand_logo and logo_p.exists()

        tts_p = td_p / "vi_voice.mp3"
        has_tts = False
        if add_tts_voice and full_script.strip():
            has_tts = _synth_vietnamese_tts(full_script.strip(), tts_p, voice=voice_name, rate_pct=voice_rate_pct)

        cmd = ["ffmpeg", "-y", "-i", str(in_p)]
        if use_logo:
            cmd.extend(["-i", str(logo_p)])
        if has_tts:
            cmd.extend(["-i", str(tts_p)])

        base_vf = ",".join(vf_parts)
        if use_logo:
            logo_w = max(90, int(w * 0.22))
            fc = (
                f"[0:v]{base_vf}[v_sub];"
                f"[1:v]scale={logo_w}:-1[lg];"
                f"[v_sub][lg]overlay=W-w-20:H-h-20[v_out]"
            )
            cmd.extend(["-filter_complex", fc, "-map", "[v_out]"])
        else:
            cmd.extend(["-vf", base_vf, "-map", "0:v:0"])

        if has_tts:
            a_idx = 2 if use_logo else 1
            cmd.extend(["-map", f"{a_idx}:a:0", "-c:a", "aac", "-b:a", "128k", "-shortest"])
        else:
            cmd.extend(["-an"])

        cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", str(out_p)])
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        if res.returncode != 0 or not out_p.exists():
            return {"ok": False, "error": res.stderr[-500:]}

    return {"ok": True, "output_video": str(out_p)}
