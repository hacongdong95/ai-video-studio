
def _apply_gemini_logo_crop(vf_chain: str) -> str:
    import os
    if os.environ.get("AIO_CROP_GEMINI_LOGO", "1") != "1":
        return vf_chain
    crop_filter = "crop=iw*0.92:ih*0.92:iw*0.02:ih*0.02,scale=1080:1920:flags=lanczos"
    if not vf_chain:
        return crop_filter
    if "crop=iw*0.92" in vf_chain:
        return vf_chain
    return f"{crop_filter},{vf_chain}"

import base64

# _VN_TZ_BOOTSTRAP_
import os as _os_tz
import time as _time_tz
from datetime import datetime as _dt_tz, timezone as _tz_tz, timedelta as _td_tz
_os_tz.environ["TZ"] = "Asia/Ho_Chi_Minh"
if hasattr(_time_tz, "tzset"):
    try:
        _time_tz.tzset()
    except Exception:
        pass
VN_TZ = _tz_tz(_td_tz(hours=7))
def now_vn() -> _dt_tz:
    return _dt_tz.now(VN_TZ)
# _END_VN_TZ_BOOTSTRAP_

import json
import math
import random
import re
import subprocess
import tempfile
import wave
from io import BytesIO
from pathlib import Path
from typing import Any, Optional

import numpy as np
import requests
from moviepy import AudioFileClip, CompositeVideoClip, VideoClip, VideoFileClip, vfx
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from core.config import FFMPEG
from studio_all_in_one.mc_avatar_aio import synth_voice_mp3

REWRITE_STYLES = [
    "Trẻ trung, bắt trend TikTok/Reels",
    "Review chân thật, gần gũi đời thường",
    "Ngắn gọn, đánh thẳng Hook & Chốt đơn",
    "Kể chuyện tự nhiên, cuốn hút",
    "Chuyên nghiệp, súc tích rõ ràng",
]

VARIATION_ANGLES = [
    "Mở đầu bằng một câu hỏi gợi tò mò, giọng văn đời thường như nói chuyện với bạn bè",
    "Mở đầu bằng trải nghiệm thực tế ('dùng thử mới thấy...'), nhấn điểm bất ngờ",
    "Mở đầu đánh thẳng vào vấn đề/nỗi đau người xem hay gặp rồi đưa giải pháp",
    "Mở đầu kiểu bật mí mẹo nhỏ ít người để ý, nhịp câu nhanh gọn",
    "Mở đầu so sánh nhẹ giữa cách cũ và cách mới, chốt câu tự nhiên không quá quảng cáo",
    "Mở đầu bằng cảm xúc hào hứng ngắn gọn, tập trung vào 1–2 chi tiết đắt giá nhất",
]

SUB_POS_PRESETS = {
    "Dưới – Chuẩn TikTok/Reels (76%)": 76,
    "Thấp sát đáy (86%)": 86,
    "Giữa khung hình (50%)": 50,
    "Trên cao (18%)": 18,
    "Tùy chỉnh thanh trượt": -1,
}

WM_MODES = [
    "Chạy xung quanh viền",
    "Nảy DVD tự do",
    "Chạy ngang (Marquee)",
    "Quỹ đạo elip",
    "Đảo góc theo phân đoạn",
    "Góc trên trái",
    "Góc trên phải",
    "Góc dưới trái",
    "Góc dưới phải",
    "Chính giữa",
    "Tùy chỉnh (X%, Y%)",
]

SHUFFLE_MODES = [
    "Khóa Đầu & Cuối (Smart)",
    "Giữ nguyên thứ tự",
    "Đảo toàn bộ (Ngẫu nhiên)",
]

COLOR_PRESETS = [
    "Ngẫu nhiên tự nhiên",
    "Ấm nắng sáng",
    "Trong trẻo Hàn Quốc",
    "Tương phản sắc nét",
    "Film nhẹ",
    "Giữ màu gốc",
]

TRANSITION_MODES = [
    "Tự động xen kẽ",
    "Cut cứng (Nhanh)",
    "Flash trắng nhẹ",
    "Mờ dần (Crossfade)",
]

RESOLUTION_PRESETS = {
    "720p HD (720×1280 — Nhanh)": (720, 1280),
    "1080p Full HD (1080×1920 — Nét cao)": (1080, 1920),
}

MOTION_TYPES = ["zoom_in", "zoom_out", "pan_lr", "pan_rl", "tilt_zoom"]


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = (hex_color or "#FFFFFF").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except Exception:
        r, g, b = 255, 255, 255
    return (r, g, b, max(0, min(255, int(alpha))))


def _paste_rgba_clipped(base_rgba: Image.Image, patch_rgba: Image.Image, x: int, y: int) -> None:
    bw, bh = base_rgba.size
    pw, ph = patch_rgba.size
    src_x0, src_y0 = max(0, -x), max(0, -y)
    dst_x0, dst_y0 = max(0, x), max(0, y)
    w = min(pw - src_x0, bw - dst_x0)
    h = min(ph - src_y0, bh - dst_y0)
    if w <= 0 or h <= 0:
        return
    base_rgba.alpha_composite(patch_rgba.crop((src_x0, src_y0, src_x0 + w, src_y0 + h)), dest=(dst_x0, dst_y0))


def _probe_wav_duration(wav_path: Path) -> float:
    try:
        with wave.open(str(wav_path), "rb") as wf:
            rate = wf.getframerate()
            if rate > 0:
                return wf.getnframes() / float(rate)
    except Exception:
        pass
    return 0.0


def _detect_scene_cuts(video_path: Path, total_dur: float, threshold: float = 0.28) -> list[tuple[float, float]]:
    if total_dur < 1.5:
        return [(0.0, total_dur)]
    try:
        res = subprocess.run(
            [
                FFMPEG, "-hide_banner", "-i", str(video_path),
                "-vf", _apply_gemini_logo_crop(f"select='gt(scene,{threshold})',showinfo"),
                "-f", "null", "-",
            ],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25,
        )
        pts = sorted({float(m) for m in re.findall(r"pts_time:(\d+(?:\.\d+)?)", res.stderr or "")})
        cuts = [0.0]
        for t in pts:
            if t - cuts[-1] >= 1.1 and total_dur - t >= 0.8:
                cuts.append(t)
        cuts.append(total_dur)
        if len(cuts) >= 3:
            return [(cuts[i], cuts[i + 1]) for i in range(len(cuts) - 1)]
    except Exception:
        pass
    return []


def extract_combined_audio_mp3(video_paths: list[Path], out_mp3: Path, max_sec: int = 90) -> Optional[Path]:
    valid = [Path(p) for p in video_paths if p and Path(p).exists()]
    if not valid:
        return None
    with tempfile.TemporaryDirectory(prefix="remix_aud_") as td:
        tmp = Path(td)
        parts: list[Path] = []
        for idx, vp in enumerate(valid):
            seg_wav = tmp / f"a_{idx}.wav"
            res = subprocess.run(
                [FFMPEG, "-y", "-v", "error", "-i", str(vp), "-vn", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(seg_wav)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            if res.returncode == 0 and seg_wav.exists() and seg_wav.stat().st_size > 1000:
                parts.append(seg_wav)
        if not parts:
            return None
        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        if len(parts) == 1:
            cmd_out = [FFMPEG, "-y", "-v", "error", "-i", str(parts[0]), "-t", str(max_sec), "-b:a", "48k", str(out_mp3)]
        else:
            list_txt = tmp / "aud_list.txt"
            list_txt.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in parts), encoding="utf-8")
            cmd_out = [FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(list_txt), "-t", str(max_sec), "-b:a", "48k", str(out_mp3)]
        r2 = subprocess.run(cmd_out, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r2.returncode == 0 and out_mp3.exists() and out_mp3.stat().st_size > 500:
            return out_mp3
    return None


def _list_available_gemini_models(api_key: str) -> list[str]:
    preferred = [
        "gemini-3-flash-preview",
        "gemini-3.1-flash-lite-preview",
        "gemini-3.1-pro-preview",
        "gemini-flash-latest",
        "gemini-flash-lite-latest",
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
    ]
    blocked_prefixes = ("gemini-1.0", "gemini-1.5", "gemini-2.0")
    try:
        r = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}", timeout=15)
        if r.status_code != 200:
            return preferred
        avail = []
        for m in r.json().get("models", []):
            methods = m.get("supportedGenerationMethods") or []
            name = str(m.get("name") or "").replace("models/", "").strip()
            if (
                "generateContent" in methods
                and "gemini" in name
                and not name.startswith(blocked_prefixes)
                and not any(x in name for x in ("image", "tts", "embedding", "aqa", "robotics", "computer-use", "deep-research"))
            ):
                avail.append(name)
        if not avail:
            return preferred
        ordered = [m for m in preferred if m in avail]
        for m in avail:
            if "flash" in m and m not in ordered:
                ordered.append(m)
        for m in avail:
            if m not in ordered:
                ordered.append(m)
        return ordered[:8]
    except Exception:
        return preferred


def transcribe_and_rewrite_subs(
    audio_mp3: Optional[Path],
    gemini_api_key: str,
    rewrite_style: str = "Trẻ trung, bắt trend TikTok/Reels",
    num_segments: int = 4,
    extra_note: str = "",
    similarity_pct: int = 60,
    previous_subs: Optional[list[list[str]]] = None,
    channel_slogan: str = "Theo dõi Gia Đình Su Đô để có thêm nhiều deal hời",
) -> dict:
    """Nghe am thanh goc, loai bo ten ca nhan/to chuc/gia cu the, viet lai theo van phong kenh & bien tau slogan cuoi video."""
    n = max(2, min(10, int(num_segments)))
    sim = max(30, min(90, int(similarity_pct)))
    diff = 100 - sim
    slogan_clean = " ".join((channel_slogan or "").split()).strip()
    cta_fallback = slogan_clean or "Bấm theo dõi kênh để không bỏ lỡ nhiều deal hời nhé!"
    fallback = {
        "original_transcript": "(Chưa tách được lời thoại gốc hoặc chưa nhập Gemini API Key.)",
        "caption": f"Deal ngon giá mềm cho cả nhà tham khảo nè! {cta_fallback} ✨ #reels #tiktok #dealhoi #review",
        "subs": [
            f"Phân đoạn {i + 1}: Nhập hoặc chỉnh sửa lời thoại mới tại đây."
            if i < n - 1
            else cta_fallback
            for i in range(n)
        ],
        "source": "Fallback",
    }

    key = (gemini_api_key or "").strip()
    if not key:
        fallback["source"] = "Fallback (Chưa nhập Gemini API Key)"
        return fallback

    parts: list[dict] = []
    if audio_mp3 is not None and audio_mp3.exists() and audio_mp3.stat().st_size <= 14 * 1024 * 1024:
        b64_aud = base64.b64encode(audio_mp3.read_bytes()).decode("ascii")
        parts.append({"inline_data": {"mime_type": "audio/mpeg", "data": b64_aud}})
        source_desc = "Dựa trên âm thanh video gốc đính kèm, hãy chép lại lời thoại gốc (original_transcript), sau đó viết lại bản mới hoàn toàn độc lập."
    else:
        source_desc = "Video gốc không có lời thoại rõ ràng. Hãy tạo kịch bản mới dựa trên ghi chú người dùng."

    angle = random.choice(VARIATION_ANGLES)
    seed_tag = random.randint(1000, 9999)

    avoid_block = ""
    if previous_subs:
        recent = [s for s in previous_subs[-3:] if s]
        if recent:
            lines = [
                f"  - Bản cũ #{idx_r}: " + " | ".join(str(x).strip() for x in sub_set if str(x).strip())
                for idx_r, sub_set in enumerate(recent, 1)
                if any(str(x).strip() for x in sub_set)
            ]
            if lines:
                avoid_block = (
                    "\nQUAN TRỌNG — Các bản sub đã tạo ở những lần bấm trước (BẮT BUỘC viết khác đi, "
                    "không dùng lại cùng câu mở đầu, không lặp nguyên văn):\n" + "\n".join(lines)
                )

    if slogan_clean:
        cta_rule = (
            f'- CÂU CUỐI CÙNG (phân đoạn {n}): Bắt buộc chèn lời kêu gọi theo dõi dựa trên slogan gốc "{slogan_clean}", '
            f'nhưng hãy BIẾN TẤU câu chữ tự nhiên, mới mẻ cho hợp ngữ cảnh video này (không lặp y hệt 1 khuôn ở mọi video, '
            f'giữ đúng tên thương hiệu/kênh trong slogan gốc).'
        )
    else:
        cta_rule = f'- CÂU CUỐI CÙNG (phân đoạn {n}): Chốt gọn tự nhiên, kêu gọi tương tác nhẹ nhàng.'

    prompt = f"""
Bạn là biên tập viên kịch bản video ngắn (TikTok/Reels) viết lời thoại độc quyền cho kênh. Mã biến thể: #{seed_tag}.
{source_desc}
Phong cách viết lại: "{rewrite_style}".
Hướng biến tấu cho lần này: {angle}.
Mức độ bám ý gốc: khoảng {sim}% (giữ công dụng/trải nghiệm cốt lõi của sản phẩm; BIẾN ĐỔI khoảng {diff}% cách hành văn, từ ngữ, cấu trúc câu để thành văn phong riêng của mình, tránh trùng lặp bản quyền).

QUY TẮC BẮT BUỘC KHI VIẾT LẠI SUB & CAPTION:
1. BỎ SẠCH YẾU TỐ CÁ NHÂN & TỔ CHỨC CŨ: Tuyệt đối xóa bỏ mọi tên người review cũ, tên shop/cửa hàng cũ, tên kênh cũ, địa chỉ, số điện thoại, tài khoản mạng xã hội hoặc câu cửa miệng mang dấu ấn cá nhân của nguồn gốc. Không nhắc tới bất kỳ cá nhân hay tổ chức bên thứ ba nào.
2. KHÔNG NÓI GIÁ CỤ THỂ: Nếu bản gốc có nhắc mức giá bằng con số (VD: 99k, 250 nghìn, 1 triệu...), BẮT BUỘC lược bỏ con số và đổi sang cách nói chung chung hấp dẫn (VD: "giá cực mềm", "đang có deal trợ giá siêu hời", "mức giá dễ tiếp cận", "tiết kiệm hơn hẳn").
3. VĂN PHONG TỰ NHIÊN CỦA KÊNH: Viết lại theo giọng chia sẻ chân thật, xưng hô gần gũi ("mình - mọi người" hoặc "cả nhà"), không sao chép nguyên văn câu cũ.
4. BỐ CỤC ĐÚNG {n} PHÂN ĐOẠN NGẮN GỌN (khớp nhịp đọc TTS nhanh):
   - Phân đoạn 1: Câu Hook mở đầu cuốn hút, đánh đúng nhu cầu người xem.
   - Các phân đoạn giữa: Điểm nổi bật, trải nghiệm thực tế và lợi ích sản phẩm.
   {cta_rule}
Ghi chú thêm của người dùng: "{extra_note or 'Tự nhiên, cuốn hút, dễ nghe khi đọc TTS'}".{avoid_block}

Trả về duy nhất JSON hợp lệ theo cấu trúc:
{{
  "original_transcript": "Nội dung lời thoại gốc nghe được từ video",
  "caption": "1 caption tiếng Việt mới mẻ (không chứa giá cụ thể hay tên cá nhân/shop cũ, có lồng ghép nhẹ lời kêu gọi theo dõi kênh nếu có slogan) kèm 4-6 hashtag",
  "subs": ["Câu sub mới 1", "Câu sub mới 2", "... đúng {n} phần tử"]
}}
Không dùng markdown codeblock, chỉ trả về JSON thuần túy.
""".strip()
    parts.append({"text": prompt})

    temp = round(min(1.15, max(0.55, 1.45 - sim / 120.0)), 2)
    errors: list[str] = []
    for model_name in _list_available_gemini_models(key):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={key}"
            r = requests.post(
                url,
                json={
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"temperature": temp, "topP": 0.95, "responseMimeType": "application/json"},
                },
                timeout=90,
            )
            if r.status_code == 200:
                cands = r.json().get("candidates") or []
                if not cands:
                    errors.append(f"{model_name}: không có candidates")
                    continue
                raw = "".join(p.get("text", "") for p in (cands[0].get("content") or {}).get("parts", [])).strip()
                raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                i0, i1 = raw.find("{"), raw.rfind("}")
                if i0 != -1 and i1 != -1:
                    data = json.loads(raw[i0 : i1 + 1])
                    subs = [str(x).strip() for x in (data.get("subs") or []) if str(x).strip()]
                    if subs:
                        while len(subs) < n:
                            subs.append(subs[-1])
                        return {
                            "original_transcript": str(data.get("original_transcript") or "").strip(),
                            "caption": str(data.get("caption") or fallback["caption"]).strip(),
                            "subs": subs[:n],
                            "source": f"{model_name} (giống ~{sim}% | #{seed_tag})",
                        }
                errors.append(f"{model_name}: JSON không hợp lệ")
            else:
                try:
                    msg = (r.json().get("error") or {}).get("message", "")[:100]
                except Exception:
                    msg = r.text[:100]
                errors.append(f"{model_name}: HTTP {r.status_code} ({msg})")
        except Exception as e:
            errors.append(f"{model_name}: {str(e)[:90]}")

    fallback["source"] = "Fallback | " + " ; ".join(errors[:3]) if errors else "Fallback"
    return fallback


def _load_font(size: int, style: str = "bold") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    sz = max(12, int(size))
    bold_paths = [
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/tahomabd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    reg_paths = [
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/tahoma.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    ]
    for fp in (bold_paths + reg_paths if style == "bold" else reg_paths + bold_paths):
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=sz)
            except Exception:
                pass
    return ImageFont.load_default()


def _measure_text_w(draw: ImageDraw.ImageDraw, text: str, font, stroke_w: int = 0) -> int:
    bb = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    return bb[2] - bb[0]


def _wrap_2lines_balanced(draw: ImageDraw.ImageDraw, text: str, font, max_w: int, stroke_w: int = 0) -> list[str]:
    """Chia cum chu thanh TOI DA 2 dong can doi (VD: 5 tu tren - 4/5 tu duoi). Tra ve >2 dong neu vuot qua suc chua 2 dong."""
    words = (text or "").strip().split()
    if not words:
        return []
    full = " ".join(words)
    if _measure_text_w(draw, full, font, stroke_w) <= max_w or len(words) == 1:
        return [full]

    best_split = -1
    best_score = float("inf")
    for i in range(1, len(words)):
        l1 = " ".join(words[:i])
        l2 = " ".join(words[i:])
        w1 = _measure_text_w(draw, l1, font, stroke_w)
        w2 = _measure_text_w(draw, l2, font, stroke_w)
        if w1 <= max_w and w2 <= max_w:
            # Uu tien do rong 2 dong sat nhau va so tu can bang (5-4 hoac 5-5), tranh le 1-2 tu
            word_diff = abs(len(words[:i]) - len(words[i:]))
            orphan_pen = 60 if (len(words[:i]) <= 2 or len(words[i:]) <= 2) and len(words) >= 6 else 0
            score = abs(w1 - w2) + word_diff * 20 + orphan_pen
            if score < best_score:
                best_score = score
                best_split = i

    if best_split != -1:
        return [" ".join(words[:best_split]), " ".join(words[best_split:])]

    # Vuot qua suc chua 2 dong -> tra ve danh sach >2 dong de bo tach cum cat sang nhip tiep theo
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        trial = f"{cur} {w}"
        if _measure_text_w(draw, trial, font, stroke_w) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _split_sub_chunks_for_cfg(
    text: str,
    sub_cfg: dict[str, Any],
    out_size: tuple[int, int] = (720, 1280),
    force_2lines: bool = True,
) -> list[str]:
    """Tach cau dai thanh nhieu nhip sub, CAM KET moi nhip hien thi TOI DA 2 DONG can doi."""
    raw = (text or "").strip()
    if not raw:
        return []
    if sub_cfg.get("uppercase", False):
        raw = raw.upper()
    words = raw.split()
    if not words:
        return []

    ow, _ = out_size
    res_scale = ow / 720.0
    font_size = max(14, int(round(int(sub_cfg.get("font_size", 36)) * res_scale)))
    font_style = "bold" if sub_cfg.get("bold", True) else "regular"
    font = _load_font(font_size, style=font_style)
    raw_stroke = int(sub_cfg.get("stroke_width", 2))
    stroke_w = max(0, int(round(raw_stroke * res_scale))) if raw_stroke > 0 else 0
    max_w = int(ow * max(45, min(95, int(sub_cfg.get("max_width_pct", 86)))) / 100.0)

    draw = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))

    def _fits_2lines(w_slice: list[str]) -> bool:
        if len(w_slice) <= 1:
            return True
        return len(_wrap_2lines_balanced(draw, " ".join(w_slice), font, max_w, stroke_w)) <= 2

    if not force_2lines:
        return [" ".join(words)]

    k = max(3, min(10, int(sub_cfg.get("words_per_chunk", 5))))
    # Tim gioi han tu toi da ma van nam gon trong 2 dong (khong bao gio vuot 2 * k tu)
    cap = min(len(words), k * 2)
    while cap > 2 and not _fits_2lines(words[:cap]):
        cap -= 1
    if _fits_2lines(words) and len(words) <= k * 2:
        return [" ".join(words)]

    # Chia thanh N cum deu nhau sao cho tung cum deu vua khit <= 2 dong
    est_chunks = max(2, math.ceil(len(words) / max(3, cap)))
    for n_c in range(est_chunks, len(words) + 1):
        base_sz = len(words) // n_c
        rem = len(words) % n_c
        cand_chunks: list[list[str]] = []
        idx = 0
        ok = True
        for c_i in range(n_c):
            sz = base_sz + (1 if c_i < rem else 0)
            cut = idx + sz
            # Uu tien ngat tai dau ngat nhip (, . ! ?) neu khong lam tran 2 dong
            for off in (0, -1, 1):
                c_try = idx + sz + off
                if idx + 2 <= c_try < len(words) and words[c_try - 1].endswith((",", ".", "!", "?", ";", ":", "…")):
                    if _fits_2lines(words[idx:c_try]) and (c_i < n_c - 1 or _fits_2lines(words[c_try:])):
                        cut = c_try
                        break
            part = words[idx:cut]
            if not part or not _fits_2lines(part):
                ok = False
                break
            cand_chunks.append(part)
            idx = cut
        if ok and idx == len(words):
            return [" ".join(p) for p in cand_chunks]

    # Fallback tham lam: gom toi da tu vua 2 dong cho moi nhip
    out: list[str] = []
    i = 0
    while i < len(words):
        j = min(len(words), i + k * 2)
        while j > i + 1 and not _fits_2lines(words[i:j]):
            j -= 1
        out.append(" ".join(words[i:j]))
        i = j
    return out


def _split_sub_chunks(text: str, words_per_chunk: int = 5) -> list[str]:
    return _split_sub_chunks_for_cfg(text, {"words_per_chunk": words_per_chunk}, out_size=(720, 1280), force_2lines=True)


def _wrap_lines(draw: ImageDraw.ImageDraw, text: str, font, max_w: int, stroke_w: int = 0) -> list[str]:
    lines = _wrap_2lines_balanced(draw, text, font, max_w, stroke_w)
    if len(lines) <= 2:
        return lines
    # Chot chan cung: toi da 2 dong
    l1 = lines[0]
    l2 = " ".join(lines[1:])
    while len(l2.split()) > 1 and _measure_text_w(draw, l2, font, stroke_w) > max_w:
        l2 = " ".join(l2.split()[:-1])
    return [l1, l2]


def _build_weighted_chunk_schedule(chunks: list[str], speech_dur: float) -> list[tuple[float, float, str]]:
    """Phan bo thoi luong tung cum sub theo trong so ky tu + khoang nghi dau cau thay vi chia deu."""
    if not chunks:
        return []
    total_d = max(0.2, float(speech_dur))
    if len(chunks) == 1:
        return [(0.0, total_d, chunks[0])]

    weights: list[float] = []
    for idx, ch in enumerate(chunks):
        letters = sum(1 for c in ch if c.isalnum())
        w = max(2.0, float(letters))
        if idx < len(chunks) - 1:
            if ch.endswith((".", "!", "?", "…")):
                w += 4.5
            elif ch.endswith((",", ";", ":")):
                w += 2.8
        weights.append(w)

    w_sum = sum(weights)
    schedule: list[tuple[float, float, str]] = []
    cur_t = 0.0
    for idx, (ch, w) in enumerate(zip(chunks, weights)):
        dur_c = (total_d - cur_t) if idx == len(chunks) - 1 else (total_d * (w / w_sum))
        schedule.append((cur_t, cur_t + max(0.08, dur_c), ch))
        cur_t += dur_c
    return schedule


def _draw_sub_styled(base_rgba: Image.Image, text: str, sub_cfg: dict[str, Any], t_local: float = 1.0) -> None:
    txt = (text or "").strip()
    if not txt:
        return
    if sub_cfg.get("uppercase", False):
        txt = txt.upper()

    ow, oh = base_rgba.size
    res_scale = ow / 720.0
    font_size = int(round(int(sub_cfg.get("font_size", 36)) * res_scale))
    font_style = "bold" if sub_cfg.get("bold", True) else "regular"
    anim = str(sub_cfg.get("animation", "Tĩnh"))

    alpha_mul, scale_mul = 1.0, 1.0
    if "Fade" in anim and t_local < 0.22:
        alpha_mul = max(0.10, t_local / 0.22)
    elif "Pop" in anim and t_local < 0.16:
        scale_mul = 0.88 + 0.12 * math.sin((t_local / 0.16) * math.pi * 0.5)

    eff_size = max(14, int(font_size * scale_mul))
    font = _load_font(eff_size, style=font_style)
    raw_stroke = int(sub_cfg.get("stroke_width", 2))
    stroke_w = max(0, int(round(raw_stroke * res_scale))) if raw_stroke > 0 else 0
    max_w = int(ow * max(45, min(95, int(sub_cfg.get("max_width_pct", 86)))) / 100.0)

    ov = Image.new("RGBA", (ow, oh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ov)
    lines = _wrap_lines(draw, txt, font, max_w, stroke_w=stroke_w)
    if not lines:
        return

    lh = max(eff_size + int(4 * res_scale), int(eff_size * float(sub_cfg.get("line_spacing", 1.28))))
    widths = [
        draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_w)[2]
        - draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_w)[0]
        for ln in lines
    ]
    pad_x, pad_y = int(round(22 * res_scale)), int(round(14 * res_scale))
    margin_side = int(round(24 * res_scale))
    box_w = min(ow - margin_side, max(widths) + pad_x * 2)
    box_h = lh * len(lines) + pad_y * 2

    align = str(sub_cfg.get("align", "Giữa"))
    edge_pad = int(round(28 * res_scale))
    bx0 = edge_pad if align == "Trái" else (max(edge_pad, ow - edge_pad - box_w) if align == "Phải" else (ow - box_w) // 2)
    y_pct = max(6, min(94, int(sub_cfg.get("y_pct", 76))))
    by0 = max(int(12 * res_scale), min(oh - box_h - int(12 * res_scale), int(oh * y_pct / 100.0) - box_h // 2))

    if sub_cfg.get("bg_enabled", True):
        bg_alpha = int(255 * (max(0, min(100, int(sub_cfg.get("bg_opacity", 72)))) / 100.0) * alpha_mul)
        draw.rounded_rectangle(
            [(bx0, by0), (bx0 + box_w, by0 + box_h)],
            radius=max(0, int(round(min(40, int(sub_cfg.get("bg_radius", 16))) * res_scale))),
            fill=_hex_to_rgba(str(sub_cfg.get("bg_color", "#0E0E12")), bg_alpha),
        )

    text_alpha = int(255 * alpha_mul)
    txt_rgba = _hex_to_rgba(str(sub_cfg.get("text_color", "#FFF59B")), text_alpha)
    stroke_rgba = _hex_to_rgba(str(sub_cfg.get("stroke_color", "#000000")), text_alpha)
    shadow_on = bool(sub_cfg.get("shadow", True))
    shadow_rgba = (0, 0, 0, int(200 * alpha_mul))
    sh_off = max(2, int(round(3 * res_scale)))

    y_cur = by0 + pad_y
    for ln, lw in zip(lines, widths):
        lx = bx0 + pad_x if align == "Trái" else (bx0 + box_w - pad_x - lw if align == "Phải" else bx0 + (box_w - lw) // 2)
        if shadow_on:
            draw.text((lx + sh_off, y_cur + sh_off), ln, font=font, fill=shadow_rgba)
        draw.text((lx, y_cur), ln, font=font, fill=txt_rgba, stroke_width=stroke_w, stroke_fill=stroke_rgba if stroke_w > 0 else None)
        y_cur += lh

    base_rgba.alpha_composite(ov)


def _draw_hook_banner(base_rgba: Image.Image, title: str) -> None:
    txt = (title or "").strip()
    if not txt:
        return
    ow, oh = base_rgba.size
    res_scale = ow / 720.0
    font = _load_font(int(round(30 * res_scale)), style="bold")
    ov = Image.new("RGBA", (ow, oh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ov)
    lines = _wrap_lines(draw, txt.upper(), font, int(ow * 0.84), stroke_w=1)[:2]
    if not lines:
        return
    lh = int(round(38 * res_scale))
    pad_v = int(round(11 * res_scale))
    pad_h = int(round(22 * res_scale))
    bh = lh * len(lines) + pad_v * 2
    bw = min(ow - pad_h * 2, max(draw.textbbox((0, 0), ln, font=font)[2] - draw.textbbox((0, 0), ln, font=font)[0] for ln in lines) + pad_h * 2)
    bx0, by0 = (ow - bw) // 2, int(oh * 0.055)
    draw.rounded_rectangle([(bx0, by0), (bx0 + bw, by0 + bh)], radius=int(round(18 * res_scale)), fill=(255, 224, 92, 238))
    y = by0 + pad_v
    for ln in lines:
        bb = draw.textbbox((0, 0), ln, font=font)
        draw.text(((ow - (bb[2] - bb[0])) // 2, y), ln, font=font, fill=(18, 18, 22, 255))
        y += lh
    base_rgba.alpha_composite(ov)


def _blur_old_sub_band(img_rgb: Image.Image, y_start_pct: int = 72, y_end_pct: int = 88) -> Image.Image:
    ow, oh = img_rgb.size
    res_scale = ow / 720.0
    y0 = max(0, min(oh - 8, int(oh * min(y_start_pct, y_end_pct) / 100.0)))
    y1 = max(y0 + 8, min(oh, int(oh * max(y_start_pct, y_end_pct) / 100.0)))
    band = img_rgb.crop((0, y0, ow, y1)).filter(ImageFilter.GaussianBlur(int(round(18 * res_scale))))
    band = Image.eval(band, lambda v: int(v * 0.72))
    out = img_rgb.copy()
    out.paste(band, (0, y0))
    return out


def _apply_color_grade(img: Image.Image, preset: str, factors: tuple[float, float, float]) -> Image.Image:
    if preset == "Giữ màu gốc":
        return img
    c_f, s_f, b_f = factors
    img = ImageEnhance.Contrast(img).enhance(c_f)
    img = ImageEnhance.Color(img).enhance(s_f)
    img = ImageEnhance.Brightness(img).enhance(b_f)
    return img


def _pick_grade_factors(preset: str, rng: random.Random) -> tuple[float, float, float]:
    table = {
        "Ấm nắng sáng": (1.05, 1.12, 1.04),
        "Trong trẻo Hàn Quốc": (1.02, 0.96, 1.06),
        "Tương phản sắc nét": (1.12, 1.08, 1.00),
        "Film nhẹ": (1.06, 0.90, 0.98),
    }
    if preset == "Ngẫu nhiên tự nhiên":
        base = rng.choice(list(table.values()))
    else:
        base = table.get(preset, (1.0, 1.0, 1.0))
    return tuple(round(v * rng.uniform(0.97, 1.03), 3) for v in base)  # type: ignore[return-value]


def _prepare_watermark_patch(wm_cfg: dict[str, Any], out_size: tuple[int, int]) -> Optional[Image.Image]:
    wm_type = str(wm_cfg.get("type", "Tắt"))
    if wm_type == "Tắt":
        return None
    alpha_scale = max(5, min(100, int(wm_cfg.get("opacity", 55)))) / 100.0
    angle = float(wm_cfg.get("angle", 0))
    ow, _ = out_size
    res_scale = ow / 720.0
    patch: Optional[Image.Image] = None

    if wm_type == "Ảnh Logo":
        logo_bytes = wm_cfg.get("logo_bytes")
        if not logo_bytes:
            return None
        try:
            logo = Image.open(BytesIO(logo_bytes)).convert("RGBA")
        except Exception:
            return None
        tw = max(24, int(ow * max(8, min(60, int(wm_cfg.get("logo_width_pct", 22)))) / 100.0))
        th = max(16, int(logo.height * (tw / max(1, logo.width))))
        patch = logo.resize((tw, th), Image.Resampling.LANCZOS)
        r, g, b, a = patch.split()
        patch = Image.merge("RGBA", (r, g, b, a.point(lambda v: int(v * alpha_scale))))
    else:
        wm_text = str(wm_cfg.get("text", "")).strip()
        if not wm_text:
            return None
        base_fs = max(14, min(72, int(wm_cfg.get("font_size", 26))))
        font = _load_font(int(round(base_fs * res_scale)), style="bold")
        raw_sw = max(0, min(4, int(wm_cfg.get("stroke_width", 1))))
        stroke_w = int(round(raw_sw * res_scale)) if raw_sw > 0 else 0
        dd = ImageDraw.Draw(Image.new("RGBA", (10, 10), (0, 0, 0, 0)))
        bb = dd.textbbox((0, 0), wm_text, font=font, stroke_width=stroke_w)
        px = int(round(8 * res_scale))
        py = int(round(7 * res_scale))
        patch = Image.new("RGBA", (max(1, (bb[2] - bb[0]) + px * 2), max(1, (bb[3] - bb[1]) + py * 2)), (0, 0, 0, 0))
        dp = ImageDraw.Draw(patch)
        a_val = int(255 * alpha_scale)
        dp.text(
            (px - bb[0], py - bb[1]),
            wm_text, font=font,
            fill=_hex_to_rgba(str(wm_cfg.get("color", "#FFFFFF")), a_val),
            stroke_width=stroke_w,
            stroke_fill=_hex_to_rgba("#000000", int(a_val * 0.85)) if stroke_w > 0 else None,
        )

    if patch is not None and abs(angle) > 0.1:
        patch = patch.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
    return patch


def _compute_wm_xy(mode: str, t_global: float, seg_idx: int, out_size: tuple[int, int], patch_size: tuple[int, int], wm_cfg: dict[str, Any]) -> tuple[int, int]:
    ow, oh = out_size
    pw, ph = patch_size
    res_scale = ow / 720.0
    m = max(8, int(round(max(8, min(120, int(wm_cfg.get("margin", 24)))) * res_scale)))
    max_x, max_y = max(m, ow - pw - m), max(m, oh - ph - m)
    span_x, span_y = max(1, max_x - m), max(1, max_y - m)
    speed = max(0.2, min(4.0, float(wm_cfg.get("speed", 1.0))))

    if mode == "Góc trên trái":
        return m, m
    if mode == "Góc trên phải":
        return max_x, m
    if mode == "Góc dưới trái":
        return m, max_y
    if mode == "Góc dưới phải":
        return max_x, max_y
    if mode == "Chính giữa":
        return (ow - pw) // 2, (oh - ph) // 2
    if mode == "Tùy chỉnh (X%, Y%)":
        xp = max(0, min(100, int(wm_cfg.get("x_pct", 50))))
        yp = max(0, min(100, int(wm_cfg.get("y_pct", 12))))
        return int(m + span_x * xp / 100.0), int(m + span_y * yp / 100.0)
    if mode == "Đảo góc theo phân đoạn":
        return [(m, m), (max_x, m), (max_x, max_y), (m, max_y)][seg_idx % 4]
    if mode == "Chạy ngang (Marquee)":
        yp = max(0, min(100, int(wm_cfg.get("y_pct", 12))))
        return int(ow - ((t_global * 140.0 * res_scale * speed) % max(1, ow + pw))), int(m + span_y * yp / 100.0)
    if mode == "Quỹ đạo elip":
        om = 0.65 * speed
        return int((ow - pw) / 2 + (span_x * 0.44) * math.cos(t_global * om)), int((oh - ph) / 2 + (span_y * 0.40) * math.sin(t_global * om))
    if mode == "Nảy DVD tự do":
        px = (t_global * 155.0 * res_scale * speed) % (2 * span_x)
        py = (t_global * 118.0 * res_scale * speed) % (2 * span_y)
        return int(m + (px if px <= span_x else 2 * span_x - px)), int(m + (py if py <= span_y else 2 * span_y - py))

    perim = 2 * (span_x + span_y)
    dist = (t_global * 240.0 * res_scale * speed) % max(1, perim)
    if dist < span_x:
        return int(m + dist), m
    dist -= span_x
    if dist < span_y:
        return max_x, int(m + dist)
    dist -= span_y
    if dist < span_x:
        return int(max_x - dist), max_y
    return m, int(max_y - (dist - span_x))


def _rounded_mask(size: tuple[int, int], radius: int = 28) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([(0, 0), (size[0], size[1])], radius=radius, fill=255)
    return mask


def _transform_frame_natural(
    frame: np.ndarray,
    out_size: tuple[int, int],
    prog: float,
    reframe_mode: str = "crop",
    motion_type: str = "zoom_in",
    mirror: bool = False,
    color_preset: str = "Ngẫu nhiên tự nhiên",
    grade_factors: tuple[float, float, float] = (1.0, 1.0, 1.0),
    cover_old_sub: bool = False,
    old_sub_band: tuple[int, int] = (72, 88),
    hook_title: str = "",
    sharpen: bool = True,
    crop_gemini_logo: bool = False,
) -> Image.Image:
    if frame.ndim == 3 and frame.shape[2] == 4:
        frame = frame[:, :, :3]
    img = Image.fromarray(frame).convert("RGB")
    if crop_gemini_logo:
        _w0, _h0 = img.size
        img = img.crop((0, 0, int(_w0 * 0.90), int(_h0 * 0.90)))
    if mirror:
        img = ImageOps.mirror(img)
    img = _apply_color_grade(img, color_preset, grade_factors)

    p = min(max(prog, 0.0), 1.0)
    pan_x, pan_y, zoom = 0.0, 0.0, 1.0
    if motion_type == "zoom_in":
        zoom = 1.03 + 0.08 * p
    elif motion_type == "zoom_out":
        zoom = 1.11 - 0.08 * p
    elif motion_type == "pan_lr":
        zoom = 1.10
        pan_x = -0.5 + p
    elif motion_type == "pan_rl":
        zoom = 1.10
        pan_x = 0.5 - p
    elif motion_type == "tilt_zoom":
        zoom = 1.08 + 0.04 * p
        img = img.rotate(-1.0 + 2.0 * p, resample=Image.Resampling.BILINEAR)

    ow, oh = out_size
    iw, ih = img.size
    res_scale = ow / 720.0
    fg_resample = Image.Resampling.BICUBIC if (sharpen or ow >= 1080) else Image.Resampling.BILINEAR

    if reframe_mode == "card":
        bg_s = max(ow / iw, oh / ih) * 1.08
        bg = img.resize((max(1, int(iw * bg_s)), max(1, int(ih * bg_s))), Image.Resampling.BILINEAR)
        bl, bt = max(0, (bg.width - ow) // 2), max(0, (bg.height - oh) // 2)
        bg = Image.eval(bg.crop((bl, bt, bl + ow, bt + oh)).filter(ImageFilter.GaussianBlur(int(round(22 * res_scale)))), lambda v: int(v * 0.48))

        cw, ch = int(ow * 0.86), int(oh * 0.66)
        cs = max(cw / iw, ch / ih) * zoom
        fg = img.resize((max(1, int(iw * cs)), max(1, int(ih * cs))), fg_resample)
        ex, ey = max(0, fg.width - cw), max(0, fg.height - ch)
        fl = int(ex * (0.5 + 0.45 * pan_x))
        ft = int(ey * (0.5 + 0.45 * pan_y))
        card = fg.crop((fl, ft, fl + cw, ft + ch))
        if sharpen:
            card = card.filter(ImageFilter.UnsharpMask(radius=1.1, percent=115, threshold=3))
        if cover_old_sub:
            card = _blur_old_sub_band(card, old_sub_band[0], old_sub_band[1])
        rad = int(round(30 * res_scale))
        mask = _rounded_mask((cw, ch), radius=rad)
        bg_rgba = bg.convert("RGBA")
        cx, cy = (ow - cw) // 2, int(oh * 0.17)
        bd = max(2, int(round(4 * res_scale)))
        ImageDraw.Draw(bg_rgba).rounded_rectangle(
            [(cx - bd, cy - bd), (cx + cw + bd, cy + ch + bd)],
            radius=rad + bd,
            outline=(255, 255, 255, 115),
            width=max(2, int(round(3 * res_scale))),
        )
        bg_rgba.paste(card.convert("RGBA"), (cx, cy), mask)
        if hook_title:
            _draw_hook_banner(bg_rgba, hook_title)
        return bg_rgba

    if reframe_mode == "blur":
        bg_s = max(ow / iw, oh / ih)
        bg = img.resize((max(1, int(iw * bg_s)), max(1, int(ih * bg_s))), Image.Resampling.BILINEAR)
        bl, bt = max(0, (bg.width - ow) // 2), max(0, (bg.height - oh) // 2)
        bg = Image.eval(bg.crop((bl, bt, bl + ow, bt + oh)).filter(ImageFilter.GaussianBlur(int(round(16 * res_scale)))), lambda v: int(v * 0.55))
        fg_s = min(ow / iw, oh / ih) * zoom
        fg = img.resize((max(1, int(iw * fg_s)), max(1, int(ih * fg_s))), Image.Resampling.LANCZOS)
        if fg.width > ow or fg.height > oh:
            fl, ft = max(0, (fg.width - ow) // 2), max(0, (fg.height - oh) // 2)
            fg = fg.crop((fl, ft, min(fg.width, fl + ow), min(fg.height, ft + oh)))
        if sharpen:
            fg = fg.filter(ImageFilter.UnsharpMask(radius=1.1, percent=115, threshold=3))
        bg.paste(fg, ((ow - fg.width) // 2, (oh - fg.height) // 2))
        if cover_old_sub:
            bg = _blur_old_sub_band(bg, old_sub_band[0], old_sub_band[1])
        out_rgba = bg.convert("RGBA")
        if hook_title:
            _draw_hook_banner(out_rgba, hook_title)
        return out_rgba

    sc = max(ow / iw, oh / ih) * zoom
    rz = img.resize((max(1, int(iw * sc)), max(1, int(ih * sc))), fg_resample)
    if rz.width >= ow and rz.height >= oh:
        ex, ey = rz.width - ow, rz.height - oh
        l = max(0, min(ex, int(ex * (0.5 + 0.45 * pan_x))))
        t = max(0, min(ey, int(ey * (0.5 + 0.45 * pan_y))))
        out_rgb = rz.crop((l, t, l + ow, t + oh))
    else:
        out_rgb = Image.new("RGB", (ow, oh), (0, 0, 0))
        out_rgb.paste(rz, ((ow - rz.width) // 2, (oh - rz.height) // 2))
    if sharpen:
        out_rgb = out_rgb.filter(ImageFilter.UnsharpMask(radius=1.1, percent=115, threshold=3))
    if cover_old_sub:
        out_rgb = _blur_old_sub_band(out_rgb, old_sub_band[0], old_sub_band[1])
    out_rgba = out_rgb.convert("RGBA")
    if hook_title:
        _draw_hook_banner(out_rgba, hook_title)
    return out_rgba


# === DUAL_WATERMARK_ENGINE_START ===
DUAL_WM_LABEL = "Cả 2 (Logo góc dưới phải + Chữ chạy)"

def _load_default_sudo_logo_bytes() -> bytes:
    try:
        for cand in (
            Path(__file__).resolve().parent / "brand_logo_sudo_clean.png",
            Path(__file__).resolve().parent / "brand_logo_sudo.png",
        ):
            if cand.exists() and cand.stat().st_size > 100:
                return cand.read_bytes()
    except Exception:
        pass
    return b""

def _build_corner_logo_patch(wm_cfg: dict, out_size: tuple[int, int]) -> tuple[Optional[Image.Image], tuple[int, int]]:
    """Tao logo nho gon dat dung goc duoi phai (vi tri logo Gemini) voi do mo tuy chinh (mac dinh 35%)."""
    logo_bytes = wm_cfg.get("logo_bytes") or _load_default_sudo_logo_bytes()
    if not logo_bytes:
        return None, (0, 0)
    try:
        logo = Image.open(BytesIO(logo_bytes)).convert("RGBA")
        bbox = logo.getbbox()
        if bbox:
            logo = logo.crop(bbox)
    except Exception:
        return None, (0, 0)

    ow, oh = out_size
    w_pct = max(5, min(35, int(wm_cfg.get("logo_width_pct", 10))))
    tw = max(20, int(round(ow * (w_pct / 100.0))))
    th = max(20, int(round(logo.height * (tw / max(1, logo.width)))))
    patch = logo.resize((tw, th), Image.Resampling.LANCZOS)

    logo_op = max(5, min(100, int(wm_cfg.get("logo_opacity", 35)))) / 100.0
    r, g, b, a = patch.split()
    patch = Image.merge("RGBA", (r, g, b, a.point(lambda v: int(v * logo_op))))

    # Vi tri goc duoi ben phai khop vi tri watermark Gemini/Veo
    mx = max(10, int(round(ow * 0.025)))
    my = max(12, int(round(oh * 0.020)))
    lx = max(0, ow - tw - mx)
    ly = max(0, oh - th - my)
    return patch, (lx, ly)

def _prepare_dual_watermark_layers(
    wm_cfg: dict, out_size: tuple[int, int]
) -> tuple[Optional[Image.Image], tuple[int, int], Optional[Image.Image]]:
    """Tra ve (fixed_corner_logo, (lx, ly), moving_text_or_logo_patch) — chong lech font/encoding."""
    w_type_raw = str(wm_cfg.get("type", "")).strip()
    w_low = w_type_raw.lower()
    if not w_type_raw or w_low in ("tắt", "tat", "off", "none"):
        return None, (0, 0), None

    # Nhan dien che do "Ca 2" bat ke dau tieng Viet
    is_dual = ("cả 2" in w_low) or ("ca 2" in w_low) or ("+" in w_low)
    is_logo_only = ("logo" in w_low) and not is_dual

    if is_dual:
        fixed_logo, fixed_xy = _build_corner_logo_patch(wm_cfg, out_size)
        txt_val = str(wm_cfg.get("text") or "GiaDinhSuDo").strip() or "GiaDinhSuDo"
        txt_cfg = dict(wm_cfg)
        txt_cfg["type"] = "Chữ (Text)"
        txt_cfg["text"] = txt_val
        moving_txt = _prepare_watermark_patch(txt_cfg, out_size)
        return fixed_logo, fixed_xy, moving_txt

    if is_logo_only:
        mode_low = str(wm_cfg.get("mode", "")).strip().lower()
        # Neu de goc duoi phai hoac mac dinh -> ghim co dinh goc duoi phai
        if "dưới phải" in mode_low or "duoi phai" in mode_low or not mode_low:
            cfg_single = dict(wm_cfg)
            cfg_single.setdefault("logo_opacity", wm_cfg.get("opacity", 35))
            fixed_logo, fixed_xy = _build_corner_logo_patch(cfg_single, out_size)
            return fixed_logo, fixed_xy, None
        cfg_mv = dict(wm_cfg)
        cfg_mv["type"] = "Ảnh Logo"
        if not cfg_mv.get("logo_bytes"):
            cfg_mv["logo_bytes"] = _load_default_sudo_logo_bytes()
        return None, (0, 0), _prepare_watermark_patch(cfg_mv, out_size)

    cfg_txt = dict(wm_cfg)
    cfg_txt["type"] = "Chữ (Text)"
    return None, (0, 0), _prepare_watermark_patch(cfg_txt, out_size)
# === DUAL_WATERMARK_ENGINE_END ===


def render_style_preview_png(
    sample_sub: str,
    sub_cfg: dict[str, Any],
    wm_cfg: dict[str, Any],
    burn_sub: bool = True,
    t_preview: float = 2.0,
    reframe_mode: str = "crop",
    hook_title: str = "",
    cover_old_sub: bool = False,
    old_sub_band: tuple[int, int] = (72, 88),
    out_size: tuple[int, int] = (720, 1280),
) -> bytes:
    ow, oh = out_size
    base = Image.new("RGBA", (ow, oh), (28, 34, 46, 255))
    d = ImageDraw.Draw(base)
    for y in range(0, oh, 4):
        d.rectangle([(0, y), (ow, y + 4)], fill=(int(28 + 38 * y / oh), int(34 + 32 * y / oh), int(52 + 44 * y / oh), 255))
    if reframe_mode == "card":
        cw, ch = int(ow * 0.86), int(oh * 0.66)
        cx, cy = (ow - cw) // 2, int(oh * 0.17)
        d.rounded_rectangle([(cx, cy), (cx + cw, cy + ch)], radius=30, fill=(58, 70, 92, 255), outline=(255, 255, 255, 130), width=3)
    if cover_old_sub:
        y0, y1 = int(oh * min(old_sub_band) / 100.0), int(oh * max(old_sub_band) / 100.0)
        d.rectangle([(0, y0), (ow, y1)], fill=(0, 0, 0, 95))
    if hook_title:
        _draw_hook_banner(base, hook_title)

    d.rectangle([(ow - 105, int(oh * 0.45)), (ow - 12, int(oh * 0.85))], outline=(255, 255, 255, 70), width=2)
    d.rectangle([(12, int(oh * 0.88)), (ow - 12, oh - 12)], outline=(255, 255, 255, 70), width=2)

    if burn_sub and (sample_sub or "").strip():
        disp = _split_sub_chunks_for_cfg(sample_sub, sub_cfg, out_size=out_size, force_2lines=True)[0]
        _draw_sub_styled(base, disp, sub_cfg, t_local=1.0)
    _fix_lg, (_flx, _fly), wm_patch = _prepare_dual_watermark_layers(wm_cfg, out_size)
    if _fix_lg is not None:
        _paste_logo_layer_smart(base, _fix_lg, (_flx, _fly), str(wm_cfg.get("mode", "Chạy xung quanh viền")), t_preview, 0, out_size, wm_cfg)
    if wm_patch is not None:
        wx, wy = _compute_wm_xy(str(wm_cfg.get("mode", "Chạy xung quanh viền")), t_preview, 0, out_size, wm_patch.size, wm_cfg)
        _paste_rgba_clipped(base, wm_patch, wx, wy)

    buf = BytesIO()
    base.convert("RGB").resize((360, 640), Image.Resampling.LANCZOS).save(buf, format="PNG")
    return buf.getvalue()


def _build_smart_segments(
    loaded: list[tuple[Path, VideoFileClip]],
    n_seg: int,
    use_scene_detect: bool,
    shuffle_mode: str,
    rng: random.Random,
) -> list[tuple[VideoFileClip, float, float]]:
    raw_pool: list[tuple[VideoFileClip, float, float]] = []
    for vp, src in loaded:
        d = float(src.duration or 0.0)
        detected = _detect_scene_cuts(vp, d, threshold=0.28) if use_scene_detect else []
        if len(detected) >= 2:
            for st, en in detected:
                raw_pool.append((src, st, en))
        else:
            per_vid = n_seg if len(loaded) == 1 else max(1, int(np.ceil(n_seg / len(loaded))))
            step = d / per_vid
            for i in range(per_vid):
                raw_pool.append((src, i * step, min(d, (i + 1) * step)))

    if not raw_pool:
        raise RuntimeError("Không trích xuất được phân đoạn hợp lệ.")

    trimmed: list[tuple[VideoFileClip, float, float]] = []
    for src, st, en in raw_pool:
        span = en - st
        if span >= 2.2:
            cut_in = span * rng.uniform(0.04, 0.10)
            cut_out = span * rng.uniform(0.03, 0.09)
            trimmed.append((src, st + cut_in, max(st + cut_in + 0.8, en - cut_out)))
        else:
            trimmed.append((src, st, en))

    if shuffle_mode == "Đảo toàn bộ (Ngẫu nhiên)" and len(trimmed) > 1:
        rng.shuffle(trimmed)
    elif shuffle_mode == "Khóa Đầu & Cuối (Smart)" and len(trimmed) >= 4:
        head = trimmed[0]
        tail = trimmed[-1]
        middle = trimmed[1:-1]
        rng.shuffle(middle)
        trimmed = [head] + middle + [tail]

    if len(trimmed) == n_seg:
        return trimmed
    if len(trimmed) > n_seg:
        if shuffle_mode == "Khóa Đầu & Cuối (Smart)" and n_seg >= 2:
            mid = trimmed[1:-1]
            need = n_seg - 2
            idxs = np.linspace(0, len(mid) - 1, need, dtype=int).tolist() if need > 0 else []
            return [trimmed[0]] + [mid[i] for i in idxs] + [trimmed[-1]]
        idxs = np.linspace(0, len(trimmed) - 1, n_seg, dtype=int).tolist()
        return [trimmed[i] for i in idxs]

    out = list(trimmed)
    while len(out) < n_seg:
        out.insert(max(1, len(out) - 1), trimmed[len(out) % len(trimmed)])
    return out[:n_seg]



def _apply_sudo_brand_logo(clip):
    try:
        from pathlib import Path as _P
        import numpy as _np
        from PIL import Image as _PILImage
        from moviepy.editor import CompositeVideoClip as _CompClip, ImageClip as _ImgClip

        _pos_choice = "Góc dưới bên phải (Mặc định)"
        _scale_pct = 13
        try:
            import streamlit as _st_lg
            _pos_choice = str(
                _st_lg.session_state.get("rmx_sudo_logo_pos")
                or _st_lg.session_state.get("fb7_sudo_logo_pos")
                or _pos_choice
            )
            _scale_pct = int(
                _st_lg.session_state.get("rmx_sudo_logo_scale")
                or _st_lg.session_state.get("fb7_sudo_logo_scale")
                or _scale_pct
            )
        except Exception:
            pass

        if "Tắt logo" in _pos_choice:
            return clip

        _logo_p = _P(__file__).resolve().parent / "brand_logo_sudo_clean.png"
        if not _logo_p.exists():
            return clip

        vw, vh = int(clip.w), int(clip.h)
        target_w = max(54, int(vw * (_scale_pct / 100.0)))
        im = _PILImage.open(_logo_p).convert("RGBA").resize((target_w, target_w), _PILImage.LANCZOS)

        margin_x = max(18, int(vw * 0.032))
        margin_y = max(24, int(vh * 0.032))
        if "Góc dưới bên trái" in _pos_choice:
            pos_xy = (margin_x, vh - target_w - margin_y)
        elif "Góc trên bên phải" in _pos_choice:
            pos_xy = (vw - target_w - margin_x, margin_y)
        elif "Góc trên bên trái" in _pos_choice:
            pos_xy = (margin_x, margin_y)
        else:
            pos_xy = (vw - target_w - margin_x, vh - target_w - margin_y)

        logo_clip = _ImgClip(_np.array(im)).set_duration(clip.duration).set_position(pos_xy)
        return _CompClip([clip, logo_clip], size=(vw, vh)).set_duration(clip.duration)
    except Exception:
        return clip


def remix_videos_auto(
    video_paths: list[Path],
    new_subs: list[str],
    out_mp4: Path,
    target_duration_sec: float = 18.0,
    num_segments: int = 4,
    shuffle_segments: bool = True,
    shuffle_mode: Optional[str] = None,
    use_scene_detect: bool = True,
    mirror_flip: bool = False,
    auto_grade: bool = True,
    color_preset: str = "Ngẫu nhiên tự nhiên",
    zoom_effect: bool = True,
    reframe_mode: str = "crop",
    transition_mode: str = "Tự động xen kẽ",
    fade_sec: float = 0.25,
    cover_old_sub: bool = False,
    old_sub_band: tuple[int, int] = (72, 88),
    hook_title: str = "",
    burn_sub: bool = True,
    enable_tts: bool = True,
    voice_label: str = "🇻🇳 Hoài My – Nữ miền Nam (Tự nhiên)",
    speed_pct: int = 0,
    pitch_hz: int = 0,
    sub_cfg: Optional[dict[str, Any]] = None,
    wm_cfg: Optional[dict[str, Any]] = None,
    bgm_path: Optional[Path] = None,
    bgm_volume: float = 0.14,
    out_size: tuple[int, int] = (720, 1280),
    sharpen: bool = True,
    crop_gemini_logo: bool = False,
) -> Path:
    """Remix dong bo chinh xac sub theo trong so am thanh TTS + xuat 720p/1080p sac net."""
    valid = [Path(p) for p in video_paths if p and Path(p).exists()]
    if not valid:
        raise ValueError("Vui lòng tải lên ít nhất 1 video gốc.")

    rng = random.Random()
    s_cfg = sub_cfg or {}
    w_cfg = wm_cfg or {"type": "Tắt"}
    _wm_fixed_logo, (_wm_flx, _wm_fly), wm_patch = _prepare_dual_watermark_layers(w_cfg, out_size)
    wm_mode = str(w_cfg.get("mode", "Chạy xung quanh viền"))
    chunk_sub = bool(s_cfg.get("chunk_sub", True))
    words_per_chunk = int(s_cfg.get("words_per_chunk", 5))

    eff_shuffle = shuffle_mode or ("Khóa Đầu & Cuối (Smart)" if shuffle_segments else "Giữ nguyên thứ tự")
    eff_color = color_preset if auto_grade else "Giữ màu gốc"
    grade_factors = _pick_grade_factors(eff_color, rng)

    n_seg = max(2, min(10, int(num_segments)))
    target_dur = max(6.0, float(target_duration_sec))
    subs_clean = [(new_subs[i] if i < len(new_subs) else "").strip() for i in range(n_seg)]

    loaded: list[tuple[Path, VideoFileClip]] = []
    audio_clip: Optional[AudioFileClip] = None
    final_clip = None

    with tempfile.TemporaryDirectory(prefix="remix_run_") as td:
        tmp = Path(td)
        try:
            for p in valid:
                vc = VideoFileClip(str(p))
                if (vc.duration or 0.0) >= 0.5:
                    loaded.append((p, vc))
                else:
                    vc.close()
            if not loaded:
                raise RuntimeError("Không đọc được video hợp lệ.")

            chosen = _build_smart_segments(loaded, n_seg, use_scene_detect, eff_shuffle, rng)

            # 1. Tao TTS truoc: tach rieng thoi luong loi noi that (speech_durs) va khoang nghi (seg_durs)
            seg_wavs: list[Path] = []
            seg_durs: list[float] = []
            speech_durs: list[float] = []
            has_tts = enable_tts and any(subs_clean)
            pause_pad = 0.12

            if has_tts:
                fallback_d = max(1.6, target_dur / n_seg)
                for i, s_txt in enumerate(subs_clean):
                    w_p = tmp / f"tts_{i}.wav"
                    if s_txt:
                        m_p = tmp / f"tts_{i}.mp3"
                        m_p.write_bytes(synth_voice_mp3(s_txt, voice_label=voice_label, speed_pct=speed_pct, pitch_hz=pitch_hz, out_mp3=m_p))
                        raw_p = tmp / f"tts_raw_{i}.wav"
                        subprocess.run(
                            [FFMPEG, "-y", "-v", "error", "-i", str(m_p), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(raw_p)],
                            check=True,
                        )
                        sp_d = _probe_wav_duration(raw_p)
                        if sp_d < 0.35:
                            sp_d = fallback_d
                        subprocess.run(
                            [FFMPEG, "-y", "-v", "error", "-i", str(raw_p), "-af", f"apad=pad_dur={pause_pad:.2f}", "-c:a", "pcm_s16le", str(w_p)],
                            check=True,
                        )
                        tot_d = _probe_wav_duration(w_p)
                        if tot_d < sp_d:
                            tot_d = sp_d + pause_pad
                        speech_durs.append(sp_d)
                        seg_durs.append(tot_d)
                    else:
                        subprocess.run(
                            [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", f"{fallback_d:.2f}", "-c:a", "pcm_s16le", str(w_p)],
                            check=True,
                        )
                        speech_durs.append(0.0)
                        seg_durs.append(fallback_d)
                    seg_wavs.append(w_p)
            else:
                weights = [0.78 if i == 0 else (0.85 if i == n_seg - 1 else 1.12) for i in range(n_seg)]
                w_sum = sum(weights)
                seg_durs = [max(1.2, target_dur * (w / w_sum)) for w in weights]
                speech_durs = list(seg_durs)

            total_vid_dur = sum(seg_durs)

            # 2. Chon chuyen canh & camera motion
            motions = []
            for i in range(n_seg):
                if not zoom_effect:
                    motions.append("static")
                else:
                    cand = [m for m in MOTION_TYPES if not motions or m != motions[-1]]
                    motions.append(rng.choice(cand))

            # 3. Dung tung canh & lich hien sub khop 100% nhip am thanh
            layers: list[VideoClip] = []
            cur_start = 0.0
            sub_lead_sec = 0.06  # Hien sub som 60ms so voi tieng doc de mat bat nhip tu nhien

            for idx, (src, st, en) in enumerate(chosen):
                d_i = seg_durs[idx]
                sp_d = speech_durs[idx]
                span = max(0.15, en - st)
                max_t = max(0.05, float(src.duration) - 0.05)
                sb = subs_clean[idx]
                chunks = _split_sub_chunks_for_cfg(sb, s_cfg, out_size=out_size, force_2lines=True) if sb else []
                chunk_sched = _build_weighted_chunk_schedule(chunks, sp_d) if chunks else []
                mot = motions[idx]

                tr_kind = "hard"
                if idx > 0:
                    if transition_mode == "Mờ dần (Crossfade)":
                        tr_kind = "fade"
                    elif transition_mode == "Flash trắng nhẹ":
                        tr_kind = "flash"
                    elif transition_mode == "Tự động xen kẽ":
                        tr_kind = rng.choice(["hard", "hard", "fade", "flash"])

                ov_fade = min(float(fade_sec), d_i * 0.22, seg_durs[idx - 1] * 0.22) if (tr_kind == "fade" and fade_sec > 0.02) else 0.0
                clip_start = max(0.0, cur_start - ov_fade)
                clip_dur = d_i + ov_fade
                do_flash = tr_kind == "flash"

                def _make_fn(
                    s=src, t0=st, sp=span, cd=clip_dur, ov=ov_fade,
                    mt=max_t, sched=chunk_sched, m_type=mot, gs=clip_start, s_idx=idx, flash_on=do_flash,
                ):
                    def _fn(t: float) -> np.ndarray:
                        prog = min(max(t / max(cd, 0.1), 0.0), 1.0)
                        rel = prog * cd
                        if rel <= sp:
                            src_t = t0 + rel
                        else:
                            cycle = sp * 2.0
                            pos = rel % max(0.1, cycle)
                            src_t = t0 + (pos if pos <= sp else cycle - pos)
                        src_t = min(max(0.0, src_t), mt)

                        rgba = _transform_frame_natural(
                            s.get_frame(src_t),
                            out_size=out_size,
                            prog=prog,
                            reframe_mode=reframe_mode,
                            motion_type=m_type,
                            mirror=mirror_flip,
                            color_preset=eff_color,
                            grade_factors=grade_factors,
                            cover_old_sub=cover_old_sub,
                            old_sub_band=old_sub_band,
                            hook_title=hook_title,
                            sharpen=sharpen,
                            crop_gemini_logo=crop_gemini_logo,
                        )
                        if flash_on and t < 0.13:
                            a_fl = int(145 * (1.0 - t / 0.13))
                            fl = Image.new("RGBA", out_size, (255, 255, 255, a_fl))
                            rgba.alpha_composite(fl)

                        # Dong bo sub chinh xac theo lich trong so am thanh (tat sub ngay khi het loi thoai)
                        t_speech = (t - ov) + sub_lead_sec
                        if burn_sub and sched and t_speech >= 0.0:
                            active_txt = ""
                            t_in_c = 0.0
                            for c_st, c_en, c_txt in sched:
                                if c_st <= t_speech < c_en:
                                    active_txt = c_txt
                                    t_in_c = max(0.0, t_speech - c_st)
                                    break
                            if active_txt:
                                _draw_sub_styled(rgba, active_txt, s_cfg, t_local=t_in_c)

                        if _wm_fixed_logo is not None:
                            _paste_logo_layer_smart(rgba, _wm_fixed_logo, (_wm_flx, _wm_fly), wm_mode, gs + t, s_idx, out_size, w_cfg)
                        if wm_patch is not None:
                            wx, wy = _compute_wm_xy(wm_mode, gs + t, s_idx, out_size, wm_patch.size, w_cfg)
                            _paste_rgba_clipped(rgba, wm_patch, wx, wy)
                        return np.asarray(rgba.convert("RGB"), dtype=np.uint8)
                    return _fn

                vc = VideoClip(frame_function=_make_fn(), duration=clip_dur).with_start(clip_start)
                if ov_fade > 0.02:
                    vc = vc.with_effects([vfx.CrossFadeIn(ov_fade)])
                layers.append(vc)
                cur_start += d_i

            merged = CompositeVideoClip(layers, size=out_size).with_duration(total_vid_dur)

            # 4. Tron am thanh TTS + BGM
            final_audio_wav: Optional[Path] = None
            if seg_wavs:
                list_txt = tmp / "concat_tts.txt"
                list_txt.write_text("\n".join(f"file '{w.resolve().as_posix()}'" for w in seg_wavs), encoding="utf-8")
                joined_wav = tmp / "joined.wav"
                subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(list_txt), "-c:a", "pcm_s16le", str(joined_wav)], check=True)
                bgm_p = Path(bgm_path) if bgm_path is not None else None
                if bgm_p is not None and bgm_p.exists() and float(bgm_volume or 0.0) > 0.005:
                    mixed_wav = tmp / "mixed.wav"
                    flt_norm0 = (
                        f"[0:a]aresample=24000,aformat=channel_layouts=mono[v0];"
                        f"[1:a]aresample=24000,aformat=channel_layouts=mono,volume={float(bgm_volume):.3f}[b0];"
                        f"[v0][b0]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[out]"
                    )
                    r_mix = subprocess.run(
                        [FFMPEG, "-y", "-v", "error", "-i", str(joined_wav), "-stream_loop", "-1", "-i", str(bgm_p), "-filter_complex", flt_norm0, "-map", "[out]", "-c:a", "pcm_s16le", str(mixed_wav)],
                        capture_output=True,
                    )
                    if r_mix.returncode != 0 or not mixed_wav.exists() or mixed_wav.stat().st_size < 1000:
                        flt_compat = (
                            f"[0:a]aresample=24000,aformat=channel_layouts=mono[v0];"
                            f"[1:a]aresample=24000,aformat=channel_layouts=mono,volume={float(bgm_volume) * 1.8:.3f}[b0];"
                            f"[v0][b0]amix=inputs=2:duration=first:dropout_transition=2[out]"
                        )
                        subprocess.run(
                            [FFMPEG, "-y", "-v", "error", "-i", str(joined_wav), "-stream_loop", "-1", "-i", str(bgm_p), "-filter_complex", flt_compat, "-map", "[out]", "-c:a", "pcm_s16le", str(mixed_wav)],
                            check=True,
                        )
                    final_audio_wav = mixed_wav
                else:
                    final_audio_wav = joined_wav
            elif bgm_path is not None and bgm_path.exists() and bgm_volume > 0.005:
                bgm_only = tmp / "bgm_only.wav"
                subprocess.run(
                    [FFMPEG, "-y", "-v", "error", "-stream_loop", "-1", "-i", str(bgm_path), "-t", f"{total_vid_dur:.2f}", "-af", f"volume={float(bgm_volume):.3f}", "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(bgm_only)],
                    check=True,
                )
                final_audio_wav = bgm_only

            if final_audio_wav is not None and final_audio_wav.exists():
                audio_clip = AudioFileClip(str(final_audio_wav))
                f_dur = min(total_vid_dur, float(audio_clip.duration or total_vid_dur))
                final_clip = merged.subclipped(0, f_dur).with_audio(audio_clip.subclipped(0, f_dur))
            else:
                # Giu am thanh goc tu video dau tien neu tat TTS va khong chon nhac nen
                orig_aud_wav = tmp / "orig_keep.wav"
                r_keep = subprocess.run(
                    [FFMPEG, "-y", "-v", "error", "-i", str(valid[0]), "-vn", "-t", f"{total_vid_dur:.2f}", "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(orig_aud_wav)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                )
                if r_keep.returncode == 0 and orig_aud_wav.exists() and orig_aud_wav.stat().st_size > 1000:
                    audio_clip = AudioFileClip(str(orig_aud_wav))
                    f_dur = min(total_vid_dur, float(audio_clip.duration or total_vid_dur))
                    final_clip = merged.subclipped(0, f_dur).with_audio(audio_clip.subclipped(0, f_dur))
                else:
                    final_clip = merged

            is_1080p = out_size[0] >= 1080
            crf_val = "20" if is_1080p else "22"
            enc_preset = "faster" if is_1080p else "veryfast"

            out_mp4.parent.mkdir(parents=True, exist_ok=True)
            if _wm_fixed_logo is None and "logo" not in str(w_cfg.get("type", "")).lower() and "cả 2" not in str(w_cfg.get("type", "")).lower():
                final_clip = _apply_sudo_brand_logo(final_clip)
            final_clip.write_videofile(
                str(out_mp4),
                fps=30,
                codec="libx264",
                audio_codec="aac" if final_clip.audio is not None else None,
                audio_bitrate="192k" if final_clip.audio is not None else None,
                preset=enc_preset,
                threads=4,
                logger=None,
                ffmpeg_params=["-crf", crf_val, "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-map_metadata", "-1"],
            )
            return out_mp4
        finally:
            for obj in (final_clip, audio_clip, *(vc for _, vc in loaded)):
                if obj is not None:
                    try:
                        obj.close()
                    except Exception:
                        pass


def _call_gemini_multimodal_rest(
    api_key: str,
    prompt: str,
    media_items: list[tuple[bytes, str]] | None = None,
) -> str:
    """Goi Gemini REST API voi cac model 2.5 / 3.5 dang hoat dong, tat thinking de phan hoi nhanh 2-4s."""
    import base64
    import urllib.error
    import urllib.request

    key = (api_key or "").strip()
    if not key:
        raise ValueError("Thiếu GEMINI_API_KEY.")

    parts_rest: list[dict[str, Any]] = []
    for raw_bytes, mime in (media_items or [])[:3]:
        if raw_bytes:
            parts_rest.append({
                "inline_data": {
                    "mime_type": mime or "image/jpeg",
                    "data": base64.b64encode(raw_bytes).decode("ascii"),
                }
            })
    parts_rest.append({"text": prompt})

    models_to_try = [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-3.5-flash-lite",
        "gemini-3-flash-preview",
    ]
    last_err = ""
    for m_name in models_to_try:
        gen_cfg: dict[str, Any] = {
            "temperature": 0.65,
            "responseMimeType": "application/json",
        }
        if "2.5" in m_name:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}

        payload = json.dumps({
            "contents": [{"parts": parts_rest}],
            "generationConfig": gen_cfg,
        }).encode("utf-8")

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent?key={key}"
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = json.loads(r.read().decode("utf-8"))
            cands = body.get("candidates") or []
            p_out = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
            txt = "".join(str(x.get("text") or "") for x in p_out).strip()
            if txt:
                return txt
        except urllib.error.HTTPError as he:
            try:
                err_body = he.read().decode("utf-8", errors="ignore")
            except Exception:
                err_body = str(he)
            last_err = f"HTTP {he.code} [{m_name}]: {err_body[:260]}"
            if "API_KEY_INVALID" in err_body or he.code == 403:
                break
            continue
        except Exception as ex:
            last_err = f"[{m_name}]: {ex}"
            continue

    return json.dumps({
        "hook_title": "",
        "segments": [],
        "caption": "",
        "_error": last_err or "Không gọi được Gemini API, vui lòng kiểm tra lại GEMINI_API_KEY.",
    })



def generate_sub_from_product_or_images(
    gemini_api_key: str,
    product_brief: str = "",
    image_bytes_list: list[tuple[bytes, str]] | None = None,
    style: str = "Review chân thật, cuốn hút",
    num_segments: int = 4,
    channel_slogan: str = "",
) -> dict[str, Any]:
    """Tao kich ban sub + caption + hook title tu ten san pham, y chinh hoac anh san pham (cho video khong tieng)."""
    key = (gemini_api_key or "").strip()
    if not key:
        raise RuntimeError("Thiếu GEMINI_API_KEY để tạo sub từ sản phẩm/ảnh.")

    brief = (product_brief or "").strip()
    imgs = image_bytes_list or []
    if not brief and not imgs:
        raise RuntimeError("Vui lòng nhập tên/mô tả sản phẩm hoặc tải lên ít nhất 1 ảnh sản phẩm.")

    n_seg = max(1, int(num_segments or 4))
    slogan_clean = (channel_slogan or "").strip()
    slogan_note = (
        f"""BẮT BUỘC VỀ SLOGAN & FORM KÊNH:
- Kênh này có câu Slogan / CTA thương hiệu cố định: "{slogan_clean}"
- KHÔNG ĐƯỢC QUÊN SLOGAN NÀY. Ở câu cuối cùng (câu số {n_seg} trong mảng segments) và phần cuối caption, BẮT BUỘC phải lồng ghép tự nhiên, giữ đúng tinh thần & thông điệp của câu Slogan "{slogan_clean}" (chỉ biến tấu nhẹ cho mượt với nội dung sản phẩm, tuyệt đối không bỏ sót hay đổi sang kênh khác)."""
        if slogan_clean
        else ""
    )
    brief_block = f"Thông tin sản phẩm / ý chính & ghi chú phong cách kênh:\n{brief}" if brief else "Hãy quan sát kỹ hình ảnh sản phẩm đính kèm để viết lời review cuốn hút."

    prompt = f"""Bạn là biên kịch chuyên trách cho kênh video ngắn này. Hãy giữ đúng văn phong, nhịp điệu và form quen thuộc của kênh, tuyệt đối không làm biến đổi bản sắc kênh.
Nhiệm vụ: Viết kịch bản lồng tiếng & phụ đề gồm đúng {n_seg} câu ngắn gọn (mỗi câu khoảng 10-18 từ, đọc tự nhiên như người thật chia sẻ) cho video quay sản phẩm.
Phong cách thể hiện: {style}
{brief_block}
{slogan_note}

Yêu cầu cấu trúc đúng {n_seg} câu:
- Câu 1: Hook gây tò mò hoặc đánh trúng nỗi đau/nhu cầu người xem ngay 3 giây đầu.
- Các câu giữa (từ câu 2 đến câu {max(2, n_seg - 1)}): Nêu rõ điểm ăn tiền, công dụng thực tế hoặc trải nghiệm nổi bật của sản phẩm.
- Câu cuối cùng (Câu {n_seg}): Kêu gọi hành động tự nhiên VÀ BẮT BUỘC kết thúc bằng câu Slogan / CTA của kênh nếu đã được cung cấp ở trên.

Đồng thời viết 1 caption đăng Facebook Reels hấp dẫn (kèm 4-5 hashtag liên quan và câu Slogan kênh ở cuối) và 1 tiêu đề hook ngắn (4-7 từ).

Trả về DUY NHẤT JSON hợp lệ theo mẫu sau (không markdown):
{{
  "hook_title": "Tiêu đề ngắn gọn",
  "segments": ["Câu 1...", "Câu 2..."],
  "caption": "Nội dung caption kèm hashtag..."
}}"""

    raw = _call_gemini_multimodal_rest(key, prompt, media_items=imgs)
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        data = json.loads(raw)
    except Exception:
        m = re.search(r"\{.*\}", raw, flags=re.DOTALL)
        data = json.loads(m.group(0)) if m else {"segments": [], "caption": raw, "hook_title": ""}

    segs = [str(x).strip() for x in (data.get("segments") or [])]
    if len(segs) < n_seg:
        segs.extend([""] * (n_seg - len(segs)))
    return {
        "hook_title": str(data.get("hook_title") or "").strip(),
        "segments": segs[:n_seg],
        "caption": str(data.get("caption") or "").strip(),
        "_error": str(data.get("_error") or "").strip(),
    }

def ai_sort_video_clips_order(video_paths: list[Path], gemini_api_key: str, product_hint: str = "") -> list[Path]:
    """AI Vision phan tich 2 khung hinh (25% & 65%) cua tung clip de xep dung mach: Hook -> Mo san pham -> Test -> Ket qua."""
    if len(video_paths) <= 1 or not (gemini_api_key or "").strip():
        return video_paths
    try:
        import subprocess
        media_thumbs: list[tuple[bytes, str]] = []
        valid_indices: list[int] = []
        for idx_v, vp in enumerate(video_paths[:8]):
            dur_sec = 2.0
            try:
                pr = subprocess.run(
                    ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(vp)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8
                )
                if pr.stdout.strip():
                    dur_sec = max(0.8, float(pr.stdout.strip()))
            except Exception:
                pass

            got_any = False
            for ratio_t, tag_t in [(0.25, "a"), (0.65, "b")]:
                ts = round(dur_sec * ratio_t, 2)
                thumb_p = vp.parent / f"_ai_sort_{idx_v}_{tag_t}.jpg"
                cmd = [
                    "ffmpeg", "-y", "-ss", str(ts), "-i", str(vp),
                    "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "5", str(thumb_p)
                ]
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
                if thumb_p.exists() and thumb_p.stat().st_size > 200:
                    media_thumbs.append((thumb_p.read_bytes(), "image/jpeg"))
                    got_any = True
            if got_any:
                valid_indices.append(idx_v)

        if len(valid_indices) <= 1:
            return video_paths

        hint_txt = f"Thông tin sản phẩm / nội dung sub: {product_hint}." if product_hint.strip() else ""
        prompt_sort = f"""Tôi tải lên {len(valid_indices)} clip video ngắn (đánh số từ 0 đến {len(valid_indices)-1}). Mỗi clip có 1-2 ảnh chụp nhanh theo đúng thứ tự từ clip 0 đến clip {len(valid_indices)-1}.
{hint_txt}
Hãy quan sát hành động trong từng clip và sắp xếp lại thứ tự phát hợp lý nhất theo mạch review sản phẩm thực tế:
1. Clip đầu tiên (Vị trí 1): Cảnh ấn tượng / vấn đề cần giải quyết hoặc giới thiệu tổng quan sản phẩm (Hook thu hút ngay 3 giây đầu).
2. Các clip tiếp theo (Giai đoạn mở & chuẩn bị): Cảnh mở hộp, bóc tem, lấy sản phẩm ra hoặc cầm trên tay giới thiệu chi tiết.
3. Các clip giữa (Giai đoạn test sản phẩm): Cảnh trực tiếp sử dụng, thao tác, thử nghiệm công dụng thực tế của sản phẩm.
4. Clip cuối cùng (Kết quả & chốt đơn): Cảnh thành quả sau khi dùng (sạch đẹp, hiệu quả rõ rệt) hoặc tổng kết sản phẩm.

Trả về DUY NHẤT JSON hợp lệ dạng: {{"order": [1, 0, 2]}} (chứa đầy đủ các chỉ số từ 0 đến {len(valid_indices)-1}, không lặp)."""

        raw_ord = _call_gemini_multimodal_rest(gemini_api_key, prompt_sort, media_items=media_thumbs)
        raw_ord = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_ord, flags=re.IGNORECASE | re.DOTALL).strip()
        parsed = json.loads(raw_ord)
        ord_list = [int(x) for x in (parsed.get("order") or []) if isinstance(x, (int, str)) and str(x).isdigit()]
        seen = set()
        clean_ord: list[int] = []
        for o_i in ord_list:
            if 0 <= o_i < len(valid_indices) and o_i not in seen:
                seen.add(o_i)
                clean_ord.append(valid_indices[o_i])
        for rem_i in range(len(video_paths)):
            if rem_i not in clean_ord:
                clean_ord.append(rem_i)
        return [video_paths[i] for i in clean_ord]
    except Exception:
        return video_paths


# _SUDO_FFMPEG_OVERLAY_
def _prepare_trimmed_sudo_logo(logo_p, crop_zoom: int = 100):
    from PIL import Image as _PILImg, ImageDraw as _PILDraw
    im = _PILImg.open(logo_p).convert("RGBA")
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    pw, ph = im.size
    side = max(pw, ph)
    sq = _PILImg.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(im, ((side - pw) // 2, (side - ph) // 2))
    im = sq
    if int(crop_zoom) > 100:
        cw = max(32, int(side * (100.0 / float(crop_zoom))))
        x0 = (side - cw) // 2
        im = im.crop((x0, x0, x0 + cw, x0 + cw)).resize((side, side), _PILImg.LANCZOS)
        mk = _PILImg.new("L", (side, side), 0)
        _PILDraw.Draw(mk).ellipse((1, 1, side - 2, side - 2), fill=255)
        im.putalpha(mk)
    return im


def calc_sudo_logo_box(frame_w: int, frame_h: int, scale_pct: float, pos_choice: str, x_pct: float = 88, y_pct: float = 86):
    frac = max(0.03, min(0.22, float(scale_pct) / 100.0))
    lw = max(16, int(round(frame_w * frac)))
    lh = lw
    margin_x = int(round(frame_w * 0.035))
    margin_y = int(round(frame_h * 0.040))
    if "Kéo tay" in pos_choice:
        fx = max(0.0, min(1.0, float(x_pct) / 100.0))
        fy = max(0.0, min(1.0, float(y_pct) / 100.0))
        lx = int(round((frame_w - lw) * fx))
        ly = int(round((frame_h - lh) * fy))
    elif "Góc dưới bên trái" in pos_choice:
        lx = margin_x
        ly = frame_h - lh - margin_y
    elif "Góc trên bên phải" in pos_choice:
        lx = frame_w - lw - margin_x
        ly = margin_y
    elif "Góc trên bên trái" in pos_choice:
        lx = margin_x
        ly = margin_y
    else:
        lx = frame_w - lw - margin_x
        ly = frame_h - lh - margin_y
    return max(0, lx), max(0, ly), lw, lh


def apply_sudo_logo_ffmpeg(video_path: str, pos_choice: str = None, scale_pct: int = None) -> str:
    try:
        import json as _js, subprocess as _sp, shutil as _sh
        from pathlib import Path as _P
        vp = _P(str(video_path))
        if not vp.exists() or vp.stat().st_size < 10_000:
            return video_path
        _done_marker = vp.with_name(vp.name + ".sudo_logo.done")
        if _done_marker.exists() and _done_marker.stat().st_mtime >= vp.stat().st_mtime:
            return video_path

        cfg_p = _P(__file__).resolve().parent / "sudo_logo_config.json"
        saved_cfg = _js.loads(cfg_p.read_text(encoding="utf-8")) if cfg_p.exists() else {}
        x_pct = int(saved_cfg.get("x_pct", 88))
        y_pct = int(saved_cfg.get("y_pct", 86))
        crop_zoom = int(saved_cfg.get("crop_zoom", 100))
        opacity_pct = int(saved_cfg.get("opacity", 92))
        pos_choice = pos_choice or str(saved_cfg.get("pos", "Góc dưới bên phải (Mặc định)"))
        scale_pct = scale_pct if scale_pct is not None else int(saved_cfg.get("scale", 7))

        try:
            import streamlit as _st_lg
            st_pos = _st_lg.session_state.get("rmx_sudo_logo_pos") or _st_lg.session_state.get("fb7_sudo_logo_pos")
            if st_pos:
                pos_choice = str(st_pos)
            st_sc = _st_lg.session_state.get("rmx_sudo_logo_scale") if _st_lg.session_state.get("rmx_sudo_logo_scale") is not None else _st_lg.session_state.get("fb7_sudo_logo_scale")
            if st_sc is not None:
                scale_pct = int(st_sc)
            st_x = _st_lg.session_state.get("rmx_sudo_logo_x_pct") if _st_lg.session_state.get("rmx_sudo_logo_x_pct") is not None else _st_lg.session_state.get("fb7_sudo_logo_x_pct")
            if st_x is not None:
                x_pct = int(st_x)
            st_y = _st_lg.session_state.get("rmx_sudo_logo_y_pct") if _st_lg.session_state.get("rmx_sudo_logo_y_pct") is not None else _st_lg.session_state.get("fb7_sudo_logo_y_pct")
            if st_y is not None:
                y_pct = int(st_y)
            st_cz = _st_lg.session_state.get("rmx_sudo_logo_crop_zoom") or _st_lg.session_state.get("fb7_sudo_logo_crop_zoom")
            if st_cz is not None:
                crop_zoom = int(st_cz)
            st_op = _st_lg.session_state.get("rmx_sudo_logo_opacity") if _st_lg.session_state.get("rmx_sudo_logo_opacity") is not None else _st_lg.session_state.get("fb7_sudo_logo_opacity")
            if st_op is not None:
                opacity_pct = int(st_op)
        except Exception:
            pass

        if "Tắt logo" in pos_choice:
            return video_path

        logo_p = _P(__file__).resolve().parent / "brand_logo_sudo_clean.png"
        if not logo_p.exists():
            return video_path

        # Chuan bi logo da cat sat vien trong suot de ti le % chuan 1:1 voi anh preview
        tmp_prepared_logo = vp.with_name(vp.stem + "_tmp_logo_ready.png")
        try:
            im_ready = _prepare_trimmed_sudo_logo(logo_p, crop_zoom=crop_zoom)
            im_ready.save(tmp_prepared_logo, "PNG")
            active_logo_p = tmp_prepared_logo
        except Exception:
            active_logo_p = logo_p

        try:
            import imageio_ffmpeg
            ff_exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ff_exe = "ffmpeg"

        # Do kich thuoc that cua video (mac dinh 1080x1920) de tinh pixel co dinh tuyet doi
        vw, vh = 1080, 1920
        try:
            ffprobe_exe = ff_exe.replace("ffmpeg", "ffprobe")
            if _P(ffprobe_exe).exists():
                pr = _sp.run(
                    [ffprobe_exe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(vp)],
                    capture_output=True, text=True, timeout=10
                )
                if "x" in pr.stdout:
                    w_s, h_s = pr.stdout.strip().splitlines()[0].split("x")
                    if int(w_s) > 100 and int(h_s) > 100:
                        vw, vh = int(w_s), int(h_s)
        except Exception:
            pass

        lx, ly, lw, lh = calc_sudo_logo_box(vw, vh, scale_pct, pos_choice, x_pct=x_pct, y_pct=y_pct)
        alpha_val = max(0.15, min(1.0, float(opacity_pct) / 100.0))

        tmp_out = vp.with_name(vp.stem + "_sudo_branded.mp4")
        # Dung -loop 1 + scale pixel co dinh + eof_action=repeat de logo dung yen 1 cho xuyen suot 100% video
        filter_str = (
            f"[0:v]setsar=1[base];"
            f"[1:v]format=rgba,scale={lw}:{lh}:flags=lanczos,colorchannelmixer=aa={alpha_val:.2f}[lg];"
            f"[base][lg]overlay=x={lx}:y={ly}:eof_action=repeat:shortest=1:format=auto[vout]"
        )
        cmd = [
            ff_exe, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(vp),
            "-loop", "1", "-i", str(active_logo_p),
            "-filter_complex", filter_str,
            "-map", "[vout]",
            "-map", "0:a?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-c:a", "copy",
            "-shortest",
            "-movflags", "+faststart",
            str(tmp_out),
        ]
        res = _sp.run(cmd, capture_output=True, text=True, timeout=180)
        if res.returncode == 0 and tmp_out.exists() and tmp_out.stat().st_size > 20_000:
            _sh.move(str(tmp_out), str(vp))
            _done_marker.write_text("ok", encoding="utf-8")
            try:
                from studio_all_in_one.gdrive_sync import upload_video_to_gdrive
                upload_video_to_gdrive(str(vp))
            except Exception:
                pass
        elif tmp_out.exists():
            tmp_out.unlink(missing_ok=True)
        if tmp_prepared_logo.exists():
            tmp_prepared_logo.unlink(missing_ok=True)
    except Exception:
        pass
    return video_path
# _END_SUDO_FFMPEG_OVERLAY_

# === USER_LOGO_POS_OVERRIDE_START ===
def _build_corner_logo_patch(
    wm_cfg: dict, out_size: tuple[int, int]
) -> tuple[Optional[Image.Image], tuple[int, int]]:
    """Tao patch logo va tinh toa do (lx, ly) DUNG THEO VI TRI nguoi dung chon (khong ep sat mep phai)."""
    ow, oh = out_size
    res_scale = ow / 720.0
    logo_bytes = wm_cfg.get("logo_bytes")
    if not logo_bytes and "_load_default_sudo_logo_bytes" in globals():
        logo_bytes = _load_default_sudo_logo_bytes()
    if not logo_bytes:
        return None, (0, 0)
    try:
        logo = Image.open(BytesIO(logo_bytes)).convert("RGBA")
        bbox = logo.getbbox()
        if bbox:
            logo = logo.crop(bbox)
    except Exception:
        return None, (0, 0)

    pct_w = max(5, min(60, int(wm_cfg.get("logo_width_pct", 14))))
    tw = max(24, int(round(ow * pct_w / 100.0)))
    th = max(16, int(round(logo.height * (tw / max(1, logo.width)))))
    patch = logo.resize((tw, th), Image.Resampling.LANCZOS)

    w_low = str(wm_cfg.get("type", "")).strip().lower()
    is_dual = ("cả 2" in w_low) or ("ca 2" in w_low) or ("+" in w_low)
    op_val = int(wm_cfg.get("logo_opacity", wm_cfg.get("opacity", 35))) if is_dual else int(wm_cfg.get("opacity", 55))
    alpha_scale = max(5, min(100, op_val)) / 100.0
    r, g, b, a = patch.split()
    patch = Image.merge("RGBA", (r, g, b, a.point(lambda v: int(v * alpha_scale))))

    angle = float(wm_cfg.get("angle", 0) or 0)
    if abs(angle) > 0.1 and not is_dual:
        patch = patch.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
        tw, th = patch.size

    margin_px = max(10, int(round(float(wm_cfg.get("margin", 24)) * res_scale)))
    mode_low = str(wm_cfg.get("mode", "")).strip().lower()

    if any(k in mode_low for k in ("tùy chỉnh", "tuy chinh", "x%", "kéo tay", "keo tay", "custom")):
        fx = max(0.0, min(100.0, float(wm_cfg.get("x_pct", 50)))) / 100.0
        fy = max(0.0, min(100.0, float(wm_cfg.get("y_pct", 12)))) / 100.0
        lx = int(round((ow - tw) * fx))
        ly = int(round((oh - th) * fy))
    elif ("trên trái" in mode_low) or ("tren trai" in mode_low):
        lx, ly = margin_px, margin_px
    elif ("trên phải" in mode_low) or ("tren phai" in mode_low):
        lx, ly = ow - tw - margin_px, margin_px
    elif ("dưới trái" in mode_low) or ("duoi trai" in mode_low):
        lx, ly = margin_px, oh - th - margin_px
    elif ("giữa" in mode_low) or ("giua" in mode_low) or ("center" in mode_low):
        lx, ly = (ow - tw) // 2, (oh - th) // 2
    else:
        # Mac dinh goc duoi phai nhung giu le an toan (khong bi dinh sat mep)
        safe_m = max(margin_px, int(round(ow * 0.035)))
        lx, ly = ow - tw - safe_m, oh - th - safe_m

    lx = max(0, min(max(0, ow - tw), lx))
    ly = max(0, min(max(0, oh - th), ly))
    return patch, (lx, ly)


def _prepare_dual_watermark_layers(
    wm_cfg: dict, out_size: tuple[int, int]
) -> tuple[Optional[Image.Image], tuple[int, int], Optional[Image.Image]]:
    """Tra ve (fixed_logo, (lx, ly), moving_patch) ton trong dung loai + vi tri/chuyen dong nguoi dung chon."""
    w_type_raw = str(wm_cfg.get("type", "")).strip()
    w_low = w_type_raw.lower()
    if not w_type_raw or w_low in ("tắt", "tat", "off", "none"):
        return None, (0, 0), None

    is_dual = ("cả 2" in w_low) or ("ca 2" in w_low) or ("+" in w_low)
    is_logo_only = ("logo" in w_low) and not is_dual

    if is_dual:
        fixed_logo, fixed_xy = _build_corner_logo_patch(wm_cfg, out_size)
        txt_val = str(wm_cfg.get("text") or "GiaDinhSuDo").strip() or "GiaDinhSuDo"
        txt_cfg = dict(wm_cfg)
        txt_cfg["type"] = "Chữ (Text)"
        txt_cfg["text"] = txt_val
        moving_txt = _prepare_watermark_patch(txt_cfg, out_size)
        return fixed_logo, fixed_xy, moving_txt

    if is_logo_only:
        mode_low = str(wm_cfg.get("mode", "")).strip().lower()
        static_keys = (
            "tùy chỉnh", "tuy chinh", "x%", "kéo tay", "keo tay", "custom",
            "trên trái", "tren trai", "trên phải", "tren phai",
            "dưới trái", "duoi trai", "dưới phải", "duoi phai",
            "giữa", "giua", "cố định", "co dinh",
        )
        if not mode_low or any(k in mode_low for k in static_keys):
            fixed_logo, fixed_xy = _build_corner_logo_patch(wm_cfg, out_size)
            return fixed_logo, fixed_xy, None
        cfg_mv = dict(wm_cfg)
        cfg_mv["type"] = "Ảnh Logo"
        if not cfg_mv.get("logo_bytes") and "_load_default_sudo_logo_bytes" in globals():
            cfg_mv["logo_bytes"] = _load_default_sudo_logo_bytes()
        return None, (0, 0), _prepare_watermark_patch(cfg_mv, out_size)

    cfg_txt = dict(wm_cfg)
    cfg_txt["type"] = "Chữ (Text)"
    return None, (0, 0), _prepare_watermark_patch(cfg_txt, out_size)
# === USER_LOGO_POS_OVERRIDE_END ===

# === MOVING_LOGO_ENGINE_V2_START ===
_STATIC_WM_MODE_KEYS = (
    "tùy chỉnh", "tuy chinh", "x%", "kéo tay", "keo tay", "custom",
    "trên trái", "tren trai", "trên phải", "tren phai",
    "dưới trái", "duoi trai", "dưới phải", "duoi phai",
    "giữa", "giua", "cố định", "co dinh",
)


def _is_static_wm_mode(mode_str: str) -> bool:
    m_low = str(mode_str or "").strip().lower()
    if not m_low:
        return False
    return any(k in m_low for k in _STATIC_WM_MODE_KEYS)


def _prepare_clean_moving_logo_patch(wm_cfg: dict, out_size: tuple[int, int]) -> Optional[Image.Image]:
    """Tao patch Anh Logo da cat vien trong suot thua, dung chuan co % & do mo cho che do chay quanh man hinh."""
    logo_bytes = wm_cfg.get("logo_bytes")
    if not logo_bytes and "_load_default_sudo_logo_bytes" in globals():
        logo_bytes = _load_default_sudo_logo_bytes()
    if not logo_bytes:
        return None
    try:
        logo = Image.open(BytesIO(logo_bytes)).convert("RGBA")
        bbox = logo.getbbox()
        if bbox:
            logo = logo.crop(bbox)
    except Exception:
        return None

    ow, _ = out_size
    pct_w = max(5, min(60, int(wm_cfg.get("logo_width_pct", 12))))
    tw = max(24, int(round(ow * pct_w / 100.0)))
    th = max(16, int(round(logo.height * (tw / max(1, logo.width)))))
    patch = logo.resize((tw, th), Image.Resampling.LANCZOS)

    op_val = int(wm_cfg.get("logo_opacity", wm_cfg.get("opacity", 45)))
    alpha_scale = max(5, min(100, op_val)) / 100.0
    r, g, b, a = patch.split()
    patch = Image.merge("RGBA", (r, g, b, a.point(lambda v: int(v * alpha_scale))))

    angle = float(wm_cfg.get("angle", 0) or 0)
    if abs(angle) > 0.1:
        patch = patch.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
    return patch


def _paste_logo_layer_smart(
    canvas: Image.Image,
    logo_patch: Image.Image,
    fixed_xy: tuple[int, int],
    wm_mode: str,
    t_val: float,
    seg_idx: int,
    out_size: tuple[int, int],
    w_cfg: dict,
) -> None:
    """Neu chon che do chuyen dong (Chay quanh vien / Nay DVD...) -> Logo chay quanh man hinh lech pha voi Text."""
    eff_mode = str(wm_mode or "Chạy xung quanh viền").strip() or "Chạy xung quanh viền"
    if _is_static_wm_mode(eff_mode):
        _paste_rgba_clipped(canvas, logo_patch, fixed_xy[0], fixed_xy[1])
        return
    lx, ly = _compute_wm_xy(eff_mode, float(t_val) + 6.5, int(seg_idx) + 1, out_size, logo_patch.size, w_cfg)
    _paste_rgba_clipped(canvas, logo_patch, lx, ly)


def _prepare_dual_watermark_layers(
    wm_cfg: dict, out_size: tuple[int, int]
) -> tuple[Optional[Image.Image], tuple[int, int], Optional[Image.Image]]:
    """Logo mac dinh chay quanh man hinh nhu text GiaDinhSuDo; van ton trong vi tri co dinh neu nguoi dung chon."""
    w_type_raw = str(wm_cfg.get("type", "")).strip()
    w_low = w_type_raw.lower()
    if not w_type_raw or w_low in ("tắt", "tat", "off", "none"):
        return None, (0, 0), None

    is_dual = ("cả 2" in w_low) or ("ca 2" in w_low) or ("+" in w_low)
    is_logo_only = ("logo" in w_low) and not is_dual
    eff_mode = str(wm_cfg.get("mode", "Chạy xung quanh viền")).strip() or "Chạy xung quanh viền"

    if is_dual:
        if _is_static_wm_mode(eff_mode):
            logo_layer, logo_xy = _build_corner_logo_patch(wm_cfg, out_size)
        else:
            logo_layer = _prepare_clean_moving_logo_patch(wm_cfg, out_size)
            logo_xy = (0, 0)
        txt_val = str(wm_cfg.get("text") or "GiaDinhSuDo").strip() or "GiaDinhSuDo"
        txt_cfg = dict(wm_cfg)
        txt_cfg["type"] = "Chữ (Text)"
        txt_cfg["text"] = txt_val
        moving_txt = _prepare_watermark_patch(txt_cfg, out_size)
        return logo_layer, logo_xy, moving_txt

    if is_logo_only:
        if _is_static_wm_mode(eff_mode):
            fixed_logo, fixed_xy = _build_corner_logo_patch(wm_cfg, out_size)
            return fixed_logo, fixed_xy, None
        moving_logo = _prepare_clean_moving_logo_patch(wm_cfg, out_size)
        return None, (0, 0), moving_logo

    cfg_txt = dict(wm_cfg)
    cfg_txt["type"] = "Chữ (Text)"
    return None, (0, 0), _prepare_watermark_patch(cfg_txt, out_size)
# === MOVING_LOGO_ENGINE_V2_END ===
