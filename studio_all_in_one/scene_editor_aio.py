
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

import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np
import requests
from moviepy import AudioFileClip, VideoClip, VideoFileClip, concatenate_videoclips, vfx
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from core.config import FFMPEG
from studio_all_in_one.mc_avatar_aio import ALL_IN_ONE_VOICES, synth_voice_mp3


def _probe_duration(media_path: Path) -> float:
    res = subprocess.run([FFMPEG, "-i", str(media_path)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr or "")
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return 18.0


def generate_scenes_sub_and_caption(
    product_name: str,
    target_seconds: int = 18,
    style_note: str = "Ánh sáng tự nhiên, khung dọc 9:16, chuyển động mượt, không chữ nổi",
    gemini_api_key: str = "",
) -> dict:
    prod = " ".join((product_name or "sản phẩm").split()).strip()
    dur = max(8, int(target_seconds))
    s_len = max(3, round(dur / 3, 1))

    fallback = {
        "caption": f"Review nhanh {prod} xinh xắn cực tiện dùng mỗi ngày! ✨ #review #reels #tiktok #xuhuong",
        "scenes": [
            {
                "scene": 1,
                "title": f"Cảnh 1 (~{s_len}s): Hook mở đầu",
                "sub": f"Nhìn {prod} này mê chưa nè, vừa đẹp vừa tiện!",
                "prompt": (
                    f"Vertical 9:16 video, {style_note}. A charming young Vietnamese woman in her early 20s with a bright "
                    f"natural smile holding {prod} near her chest, eye contact with camera, smooth slow push-in, no text."
                ),
            },
            {
                "scene": 2,
                "title": f"Cảnh 2 (~{s_len}s): Trải nghiệm cầm trên tay",
                "sub": f"Cầm {prod} trên tay thấy gọn nhẹ, dễ dùng lắm luôn.",
                "prompt": (
                    f"Vertical 9:16 video, {style_note}. The young Vietnamese woman holding {prod} naturally with both hands, "
                    f"showing details and smooth movement, sharp focus on {prod}, natural look, no text."
                ),
            },
            {
                "scene": 3,
                "title": f"Cảnh 3 (~{s_len}s): Điểm nhấn & chốt",
                "sub": f"Ai đang tìm {prod} ưng ý thì chốt ngay nhé!",
                "prompt": (
                    f"Vertical 9:16 video, {style_note}. Smiling young Vietnamese woman presenting {prod} warmly toward camera, "
                    f"gentle head nod, clean background, smooth subtle zoom, no text."
                ),
            },
        ],
    }

    key = (gemini_api_key or "").strip()
    if not key:
        return fallback

    req_prompt = f"""
Bạn là trợ lý làm video ngắn (Reels/TikTok) cho sản phẩm: "{prod}".
Tổng thời lượng video mong muốn: {dur} giây (chia đều 3 phân cảnh, mỗi cảnh khoảng {s_len}s).
Phong cách hình ảnh: "{style_note}".

Hãy tạo:
1. "caption": 1 caption tiếng Việt hấp dẫn, tự nhiên kèm 4-6 hashtag liên quan để đăng video ngay (người dùng không cần tự viết).
2. "scenes": danh sách đúng 3 phân cảnh, mỗi cảnh gồm:
   - "scene": 1, 2, 3
   - "title": tiêu đề cảnh
   - "sub": câu lời thoại ngắn gọn, tự nhiên để làm phụ đề (sub) và đọc TTS cho đúng ~{s_len}s mỗi cảnh
   - "prompt": prompt tiếng Anh chi tiết để tạo video nhân vật cầm sản phẩm trên Flow (không chữ nổi)

Chỉ trả về JSON thuần túy hợp lệ theo cấu trúc:
{{"caption": "...", "scenes": [{{"scene": 1, "title": "...", "sub": "...", "prompt": "..."}}]}}
""".strip()

    for model_name in ("gemini-2.5-flash", "gemini-2.0-flash"):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={key}"
            r = requests.post(
                url,
                json={"contents": [{"role": "user", "parts": [{"text": req_prompt}]}], "generationConfig": {"temperature": 0.7}},
                timeout=40,
            )
            if r.status_code == 200:
                raw = "".join(
                    p.get("text", "")
                    for p in r.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
                ).strip()
                raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                i0, i1 = raw.find("{"), raw.rfind("}")
                if i0 != -1 and i1 != -1:
                    data = json.loads(raw[i0 : i1 + 1])
                    sc_list = data.get("scenes")
                    if isinstance(sc_list, list) and len(sc_list) >= 3:
                        cap = str(data.get("caption") or fallback["caption"]).strip()
                        return {"caption": cap, "scenes": sc_list[:3]}
        except Exception:
            continue
    return fallback


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    ]
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _wrap_sub_lines(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        trial = f"{cur} {w}"
        bbox = draw.textbbox((0, 0), trial, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _draw_sub_on_frame(frame: np.ndarray, sub_text: str, font, out_size: tuple[int, int]) -> np.ndarray:
    txt = (sub_text or "").strip()
    if not txt:
        return frame
    ow, oh = out_size
    img = Image.fromarray(frame).convert("RGBA")
    overlay = Image.new("RGBA", (ow, oh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    lines = _wrap_sub_lines(draw, txt, font, int(ow * 0.86))
    if not lines:
        return frame

    line_h = int(getattr(font, "size", 32) * 1.28)
    box_h = line_h * len(lines) + 22
    box_w = min(ow - 48, max(int(draw.textbbox((0, 0), ln, font=font)[2] - draw.textbbox((0, 0), ln, font=font)[0]) + 36 for ln in lines))
    bx0 = (ow - box_w) // 2
    by0 = int(oh * 0.78) - box_h // 2
    draw.rounded_rectangle([(bx0, by0), (bx0 + box_w, by0 + box_h)], radius=16, fill=(15, 15, 18, 195))

    y_cur = by0 + 11
    for ln in lines:
        bb = draw.textbbox((0, 0), ln, font=font)
        lw = bb[2] - bb[0]
        lx = (ow - lw) // 2
        draw.text((lx + 2, y_cur + 2), ln, font=font, fill=(0, 0, 0, 220))
        draw.text((lx, y_cur), ln, font=font, fill=(255, 245, 160, 255))
        y_cur += line_h

    return Image.alpha_composite(img, overlay).convert("RGB").__array__()


def _fit_frame(frame: np.ndarray, out_size: tuple[int, int], reframe_mode: str = "crop", zoom: float = 1.0, grade: bool = True) -> np.ndarray:
    if frame.ndim == 3 and frame.shape[2] == 4:
        frame = frame[:, :, :3]
    img = Image.fromarray(frame).convert("RGB")
    if grade:
        img = ImageEnhance.Contrast(img).enhance(1.06)
        img = ImageEnhance.Color(img).enhance(1.08)
    ow, oh = out_size
    iw, ih = img.size

    if reframe_mode == "blur":
        bg_s = max(ow / iw, oh / ih)
        bg = img.resize((max(1, int(iw * bg_s)), max(1, int(ih * bg_s))), Image.Resampling.BILINEAR)
        bl, bt = max(0, (bg.width - ow) // 2), max(0, (bg.height - oh) // 2)
        bg = bg.crop((bl, bt, bl + ow, bt + oh)).filter(ImageFilter.GaussianBlur(16))
        bg = Image.eval(bg, lambda v: int(v * 0.55))

        fg_s = min(ow / iw, oh / ih) * zoom
        fw, fh = max(1, int(iw * fg_s)), max(1, int(ih * fg_s))
        fg = img.resize((fw, fh), Image.Resampling.LANCZOS)
        if fg.width > ow or fg.height > oh:
            fl, ft = max(0, (fg.width - ow) // 2), max(0, (fg.height - oh) // 2)
            fg = fg.crop((fl, ft, min(fg.width, fl + ow), min(fg.height, ft + oh)))
        bg.paste(fg, ((ow - fg.width) // 2, (oh - fg.height) // 2))
        return np.asarray(bg, dtype=np.uint8)

    sc = max(ow / iw, oh / ih) * zoom
    rw, rh = max(1, int(iw * sc)), max(1, int(ih * sc))
    rz = img.resize((rw, rh), Image.Resampling.BILINEAR)
    l, t = max(0, (rw - ow) // 2), max(0, (rh - oh) // 2)
    if rz.width >= ow and rz.height >= oh:
        out = rz.crop((l, t, l + ow, t + oh))
    else:
        out = Image.new("RGB", (ow, oh), (0, 0, 0))
        out.paste(rz, ((ow - rz.width) // 2, (oh - rz.height) // 2))
    return np.asarray(out, dtype=np.uint8)


def stitch_three_videos_with_sub_and_tts(
    clip_paths: list[Path],
    scene_subs: list[str],
    out_mp4: Path,
    custom_duration_sec: float = 18.0,
    out_size: tuple[int, int] = (720, 1280),
    fade_sec: float = 0.35,
    reframe_mode: str = "crop",
    auto_grade: bool = True,
    burn_sub: bool = True,
    enable_tts: bool = True,
    voice_label: str = "Hoài My – Nữ miền Nam (Tự nhiên)",
) -> Path:
    valid = [Path(p) for p in clip_paths if p and Path(p).exists()]
    if len(valid) < 2:
        raise ValueError("Vui lòng tải lên ít nhất 2–3 video phân cảnh từ Flow.")

    target_dur = max(4.0, float(custom_duration_sec))
    font = _load_font(34)
    loaded: list[VideoFileClip] = []
    audio_clip: Optional[AudioFileClip] = None
    final_clip = None

    with tempfile.TemporaryDirectory(prefix="stitch_sub_tts_") as td:
        tmp = Path(td)
        try:
            for p in valid:
                loaded.append(VideoFileClip(str(p)))

            n = len(loaded)
            eff_fade = max(0.0, min(float(fade_sec), (target_dur / n) * 0.25)) if n > 1 else 0.0
            per_seg = (target_dur + eff_fade * (n - 1)) / n

            subs_clean = [(scene_subs[i] if i < len(scene_subs) else "").strip() for i in range(n)]

            # Tạo từng đoạn audio TTS khớp sub từng cảnh nếu bật
            seg_wavs: list[Path] = []
            if enable_tts and any(subs_clean):
                for i, s_txt in enumerate(subs_clean):
                    w_path = tmp / f"seg_{i}.wav"
                    if s_txt:
                        mp3_b = synth_voice_mp3(s_txt, voice_label=voice_label, out_mp3=tmp / f"seg_{i}.mp3")
                        m_p = tmp / f"seg_{i}.mp3"
                        m_p.write_bytes(mp3_b)
                        subprocess.run(
                            [FFMPEG, "-y", "-v", "error", "-i", str(m_p), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(w_path)],
                            check=True,
                        )
                    else:
                        subprocess.run(
                            [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r=24000:cl=mono", "-t", f"{per_seg:.2f}", "-c:a", "pcm_s16le", str(w_path)],
                            check=True,
                        )
                    seg_wavs.append(w_path)

            segments: list[VideoClip] = []
            for idx, src in enumerate(loaded):
                s_dur = float(src.duration or per_seg)
                max_t = max(0.05, s_dur - 0.05)
                sub_str = subs_clean[idx]

                def _getter(s=src, dur_s=per_seg, mt=max_t, sb=sub_str):
                    def _fn(t: float) -> np.ndarray:
                        z = 1.0 + 0.05 * min(max(t / max(dur_s, 0.1), 0.0), 1.0)
                        arr = _fit_frame(s.get_frame(min(t, mt)), out_size=out_size, reframe_mode=reframe_mode, zoom=z, grade=auto_grade)
                        if burn_sub and sb:
                            arr = _draw_sub_on_frame(arr, sb, font=font, out_size=out_size)
                        return arr
                    return _fn

                vc = VideoClip(frame_function=_getter(), duration=per_seg)
                if idx > 0 and eff_fade > 0:
                    vc = vc.with_effects([vfx.CrossFadeIn(eff_fade)])
                segments.append(vc)

            merged = concatenate_videoclips(segments, method="compose", padding=-eff_fade if eff_fade > 0 else 0.0)
            if merged.duration > target_dur:
                merged = merged.subclipped(0, target_dur)

            if seg_wavs:
                list_txt = tmp / "wavs.txt"
                list_txt.write_text("\n".join(f"file '{w.resolve().as_posix()}'" for w in seg_wavs), encoding="utf-8")
                joined_wav = tmp / "joined_voice.wav"
                subprocess.run(
                    [FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(list_txt), "-c:a", "pcm_s16le", str(joined_wav)],
                    check=True,
                )
                audio_clip = AudioFileClip(str(joined_wav))
                a_dur = float(audio_clip.duration or merged.duration)
                if a_dur > 0:
                    if abs(a_dur - merged.duration) > 0.25 and a_dur <= target_dur * 1.35:
                        merged = merged.with_effects([vfx.MultiplySpeed(merged.duration / a_dur)])
                    final_dur = min(merged.duration, a_dur)
                    final_clip = merged.subclipped(0, final_dur).with_audio(audio_clip.subclipped(0, final_dur))
                else:
                    final_clip = merged
            else:
                final_clip = merged

            out_mp4.parent.mkdir(parents=True, exist_ok=True)
            final_clip.write_videofile(
                str(out_mp4),
                fps=30,
                codec="libx264",
                audio_codec="aac" if final_clip.audio is not None else None,
                audio_bitrate="192k" if final_clip.audio is not None else None,
                preset="veryfast",
                threads=4,
                logger=None,
                ffmpeg_params=["-pix_fmt", "yuv420p", "-movflags", "+faststart"],
            )
            return out_mp4
        finally:
            if final_clip is not None:
                try:
                    final_clip.close()
                except Exception:
                    pass
            if audio_clip is not None:
                try:
                    audio_clip.close()
                except Exception:
                    pass
            for s in loaded:
                try:
                    s.close()
                except Exception:
                    pass