import base64
import json
import random
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np
import requests
from moviepy import AudioFileClip, VideoClip, VideoFileClip, concatenate_videoclips, vfx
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


def extract_combined_audio_mp3(video_paths: list[Path], out_mp3: Path, max_sec: int = 90) -> Optional[Path]:
    """Tach va ghep am thanh tu 1 hoac nhieu video goc thanh 1 file MP3 nhe de gui Gemini."""
    valid = [Path(p) for p in video_paths if p and Path(p).exists()]
    if not valid:
        return None

    with tempfile.TemporaryDirectory(prefix="remix_aud_") as td:
        tmp = Path(td)
        parts: list[Path] = []
        for idx, vp in enumerate(valid):
            seg_wav = tmp / f"a_{idx}.wav"
            cmd = [
                FFMPEG, "-y", "-v", "error",
                "-i", str(vp),
                "-vn", "-ar", "16000", "-ac", "1",
                "-c:a", "pcm_s16le", str(seg_wav),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 0 and seg_wav.exists() and seg_wav.stat().st_size > 1000:
                parts.append(seg_wav)

        if not parts:
            return None

        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        if len(parts) == 1:
            cmd_out = [
                FFMPEG, "-y", "-v", "error",
                "-i", str(parts[0]),
                "-t", str(max_sec),
                "-b:a", "48k", str(out_mp3),
            ]
        else:
            list_txt = tmp / "aud_list.txt"
            list_txt.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in parts), encoding="utf-8")
            cmd_out = [
                FFMPEG, "-y", "-v", "error",
                "-f", "concat", "-safe", "0",
                "-i", str(list_txt),
                "-t", str(max_sec),
                "-b:a", "48k", str(out_mp3),
            ]
        r2 = subprocess.run(cmd_out, capture_output=True, text=True)
        if r2.returncode == 0 and out_mp3.exists() and out_mp3.stat().st_size > 500:
            return out_mp3
    return None


def _list_available_gemini_models(api_key: str) -> list[str]:
    """Lay danh sach model generateContent thuc te kha dung voi API key."""
    preferred = [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.5-pro",
        "gemini-3-flash-preview",
        "gemini-2.0-flash",
    ]
    try:
        r = requests.get(
            f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}",
            timeout=15,
        )
        if r.status_code != 200:
            return preferred
        avail = []
        for m in r.json().get("models", []):
            methods = m.get("supportedGenerationMethods") or []
            name = str(m.get("name") or "").replace("models/", "").strip()
            if "generateContent" in methods and "gemini" in name and "image" not in name and "tts" not in name:
                avail.append(name)
        if not avail:
            return preferred
        ordered = [m for m in preferred if m in avail]
        for m in avail:
            if "flash" in m and m not in ordered:
                ordered.append(m)
        return ordered[:5] if ordered else avail[:5]
    except Exception:
        return preferred


def transcribe_and_rewrite_subs(
    audio_mp3: Optional[Path],
    gemini_api_key: str,
    rewrite_style: str = "Trẻ trung, bắt trend TikTok/Reels",
    num_segments: int = 4,
    extra_note: str = "",
) -> dict:
    """Nghe am thanh video goc bang Gemini, lay noi dung cu va viet lai bo sub + caption hoan toan moi."""
    n = max(2, min(10, int(num_segments)))
    fallback = {
        "original_transcript": "(Chưa tách được lời thoại gốc hoặc chưa nhập Gemini API Key.)",
        "caption": "Video phiên bản mới cực cuốn, xem hết để không bỏ lỡ nhé! ✨ #reels #tiktok #xuhuong",
        "subs": [f"Phân đoạn {i + 1}: Nhập hoặc chỉnh sửa lời thoại mới tại đây." for i in range(n)],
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
        source_desc = "Dựa trên âm thanh video gốc đính kèm, hãy chép lại nội dung gốc (original_transcript), sau đó viết lại hoàn toàn mới."
    else:
        source_desc = "Video gốc không có lời thoại rõ ràng. Hãy tạo kịch bản mới dựa trên ghi chú người dùng."

    prompt = f"""
Bạn là biên tập viên video ngắn (TikTok/Reels).
{source_desc}
Phong cách viết lại: "{rewrite_style}".
Ghi chú thêm của người dùng: "{extra_note or 'Giữ đúng ý chính nhưng đổi cách diễn đạt tự nhiên, mới mẻ, không trùng câu chữ cũ'}".
Số phân đoạn phụ đề (sub) cần chia: đúng {n} câu ngắn gọn, khớp nhịp đọc nhanh.

Trả về duy nhất JSON hợp lệ theo cấu trúc:
{{
  "original_transcript": "Nội dung lời thoại gốc nghe được từ video",
  "caption": "1 caption tiếng Việt mới mẻ kèm 4-6 hashtag để đăng ngay",
  "subs": ["Câu sub mới 1", "Câu sub mới 2", "... đúng {n} phần tử"]
}}
Không dùng markdown codeblock, chỉ trả về JSON thuần túy.
""".strip()
    parts.append({"text": prompt})

    models_to_try = _list_available_gemini_models(key)
    errors: list[str] = []
    for model_name in models_to_try:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={key}"
            r = requests.post(
                url,
                json={
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"temperature": 0.75, "responseMimeType": "application/json"},
                },
                timeout=90,
            )
            if r.status_code == 200:
                cands = r.json().get("candidates") or []
                if not cands:
                    errors.append(f"{model_name}: không có candidates")
                    continue
                raw = "".join(
                    p.get("text", "")
                    for p in (cands[0].get("content") or {}).get("parts", [])
                ).strip()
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
                            "source": model_name,
                        }
                errors.append(f"{model_name}: JSON không hợp lệ")
            else:
                msg = ""
                try:
                    msg = (r.json().get("error") or {}).get("message", "")[:100]
                except Exception:
                    msg = r.text[:100]
                errors.append(f"{model_name}: HTTP {r.status_code} ({msg})")
        except Exception as e:
            errors.append(f"{model_name}: {str(e)[:90]}")

    fallback["source"] = "Fallback | " + " ; ".join(errors[:3]) if errors else "Fallback"
    return fallback


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in (
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    ):
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _wrap_lines(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        trial = f"{cur} {w}"
        bb = draw.textbbox((0, 0), trial, font=font)
        if (bb[2] - bb[0]) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _draw_sub(frame: np.ndarray, text: str, font, out_size: tuple[int, int]) -> np.ndarray:
    txt = (text or "").strip()
    if not txt:
        return frame
    ow, oh = out_size
    img = Image.fromarray(frame).convert("RGBA")
    ov = Image.new("RGBA", (ow, oh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ov)
    lines = _wrap_lines(draw, txt, font, int(ow * 0.86))
    if not lines:
        return frame

    lh = int(getattr(font, "size", 32) * 1.28)
    bh = lh * len(lines) + 22
    bw = min(ow - 48, max(int(draw.textbbox((0, 0), ln, font=font)[2] - draw.textbbox((0, 0), ln, font=font)[0]) + 36 for ln in lines))
    bx0 = (ow - bw) // 2
    by0 = int(oh * 0.78) - bh // 2
    draw.rounded_rectangle([(bx0, by0), (bx0 + bw, by0 + bh)], radius=16, fill=(14, 14, 18, 200))

    y = by0 + 11
    for ln in lines:
        bb = draw.textbbox((0, 0), ln, font=font)
        lx = (ow - (bb[2] - bb[0])) // 2
        draw.text((lx + 2, y + 2), ln, font=font, fill=(0, 0, 0, 225))
        draw.text((lx, y), ln, font=font, fill=(255, 245, 155, 255))
        y += lh

    return np.asarray(Image.alpha_composite(img, ov).convert("RGB"), dtype=np.uint8)


def _transform_frame(
    frame: np.ndarray,
    out_size: tuple[int, int],
    reframe_mode: str = "crop",
    zoom: float = 1.05,
    mirror: bool = False,
    auto_grade: bool = True,
) -> np.ndarray:
    if frame.ndim == 3 and frame.shape[2] == 4:
        frame = frame[:, :, :3]
    img = Image.fromarray(frame).convert("RGB")
    if mirror:
        img = ImageOps.mirror(img)
    if auto_grade:
        img = ImageEnhance.Contrast(img).enhance(1.07)
        img = ImageEnhance.Color(img).enhance(1.10)
        img = ImageEnhance.Brightness(img).enhance(1.02)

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


def remix_videos_auto(
    video_paths: list[Path],
    new_subs: list[str],
    out_mp4: Path,
    target_duration_sec: float = 18.0,
    num_segments: int = 4,
    shuffle_segments: bool = True,
    mirror_flip: bool = True,
    auto_grade: bool = True,
    reframe_mode: str = "crop",
    fade_sec: float = 0.30,
    burn_sub: bool = True,
    enable_tts: bool = True,
    voice_label: str = "Hoài My – Nữ miền Nam (Tự nhiên)",
    speed_pct: int = 0,
    out_size: tuple[int, int] = (720, 1280),
) -> Path:
    """Cat 1 hoac nhieu video goc thanh cac phan doan, dao/bien doi hinh anh, chen sub & giong doc moi."""
    valid = [Path(p) for p in video_paths if p and Path(p).exists()]
    if not valid:
        raise ValueError("Vui lòng tải lên ít nhất 1 video gốc.")

    n_seg = max(2, min(10, int(num_segments)))
    target_dur = max(6.0, float(target_duration_sec))
    font = _load_font(34)

    loaded: list[VideoFileClip] = []
    audio_clip: Optional[AudioFileClip] = None
    final_clip = None

    with tempfile.TemporaryDirectory(prefix="remix_run_") as td:
        tmp = Path(td)
        try:
            for p in valid:
                vc = VideoFileClip(str(p))
                if (vc.duration or 0.0) >= 0.5:
                    loaded.append(vc)
                else:
                    vc.close()

            if not loaded:
                raise RuntimeError("Không đọc được video hợp lệ.")

            # Chia pool cac doan (src_clip, start_t, end_t) tu tat ca video dau vao
            pool: list[tuple[VideoFileClip, float, float]] = []
            if len(loaded) == 1:
                src = loaded[0]
                d = float(src.duration)
                step = d / n_seg
                for i in range(n_seg):
                    pool.append((src, i * step, min(d, (i + 1) * step)))
            else:
                per_vid = max(1, int(np.ceil(n_seg / len(loaded))))
                for src in loaded:
                    d = float(src.duration)
                    step = d / per_vid
                    for i in range(per_vid):
                        pool.append((src, i * step, min(d, (i + 1) * step)))

            if shuffle_segments and len(pool) > 1:
                rng = random.Random()
                rng.shuffle(pool)

            chosen = [pool[i % len(pool)] for i in range(n_seg)]
            subs_clean = [(new_subs[i] if i < len(new_subs) else "").strip() for i in range(n_seg)]

            eff_fade = max(0.0, min(float(fade_sec), (target_dur / n_seg) * 0.25)) if n_seg > 1 else 0.0
            per_seg_dur = (target_dur + eff_fade * (n_seg - 1)) / n_seg

            # Tao giong doc TTS cho tung doan sub neu bat
            seg_wavs: list[Path] = []
            seg_durs: list[float] = [per_seg_dur] * n_seg

            if enable_tts and any(subs_clean):
                for i, s_txt in enumerate(subs_clean):
                    w_p = tmp / f"tts_{i}.wav"
                    if s_txt:
                        m_p = tmp / f"tts_{i}.mp3"
                        m_bytes = synth_voice_mp3(s_txt, voice_label=voice_label, speed_pct=speed_pct, out_mp3=m_p)
                        m_p.write_bytes(m_bytes)
                        subprocess.run(
                            [FFMPEG, "-y", "-v", "error", "-i", str(m_p), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(w_p)],
                            check=True,
                        )
                    else:
                        subprocess.run(
                            [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", f"{per_seg_dur:.2f}", "-c:a", "pcm_s16le", str(w_p)],
                            check=True,
                        )
                    seg_wavs.append(w_p)

            built: list[VideoClip] = []
            for idx, (src, st, en) in enumerate(chosen):
                seg_d = seg_durs[idx]
                span = max(0.1, en - st)
                max_t = max(0.05, float(src.duration) - 0.05)
                sb = subs_clean[idx]
                do_mirror = mirror_flip and (idx % 2 == 0 or len(loaded) == 1)

                def _make_fn(s=src, t0=st, sp=span, sd=seg_d, mt=max_t, sub_t=sb, mir=do_mirror):
                    def _fn(t: float) -> np.ndarray:
                        prog = min(max(t / max(sd, 0.1), 0.0), 1.0)
                        src_t = min(t0 + prog * sp, mt)
                        zm = 1.04 + 0.06 * prog
                        arr = _transform_frame(
                            s.get_frame(src_t),
                            out_size=out_size,
                            reframe_mode=reframe_mode,
                            zoom=zm,
                            mirror=mir,
                            auto_grade=auto_grade,
                        )
                        if burn_sub and sub_t:
                            arr = _draw_sub(arr, sub_t, font=font, out_size=out_size)
                        return arr
                    return _fn

                vc = VideoClip(frame_function=_make_fn(), duration=seg_d)
                if idx > 0 and eff_fade > 0:
                    vc = vc.with_effects([vfx.CrossFadeIn(eff_fade)])
                built.append(vc)

            merged = concatenate_videoclips(built, method="compose", padding=-eff_fade if eff_fade > 0 else 0.0)
            if merged.duration > target_dur:
                merged = merged.subclipped(0, target_dur)

            if seg_wavs:
                list_txt = tmp / "concat_tts.txt"
                list_txt.write_text("\n".join(f"file '{w.resolve().as_posix()}'" for w in seg_wavs), encoding="utf-8")
                joined_wav = tmp / "joined.wav"
                subprocess.run(
                    [FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(list_txt), "-c:a", "pcm_s16le", str(joined_wav)],
                    check=True,
                )
                audio_clip = AudioFileClip(str(joined_wav))
                a_dur = float(audio_clip.duration or merged.duration)
                if a_dur > 0:
                    if abs(a_dur - merged.duration) > 0.25 and a_dur <= target_dur * 1.4:
                        merged = merged.with_effects([vfx.MultiplySpeed(merged.duration / a_dur)])
                    f_dur = min(merged.duration, a_dur)
                    final_clip = merged.subclipped(0, f_dur).with_audio(audio_clip.subclipped(0, f_dur))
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