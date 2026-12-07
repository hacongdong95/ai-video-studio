import json
import subprocess
from pathlib import Path
from typing import Optional

import numpy as np
import requests
from moviepy import AudioFileClip, VideoClip, VideoFileClip, concatenate_videoclips, vfx
from PIL import Image, ImageEnhance, ImageFilter

from core.config import FFMPEG
from studio_all_in_one.mc_avatar_aio import synth_voice_mp3


def build_three_scenes_and_prompts(
    product_name: str,
    action_goal: str = "Cô gái trẻ Việt Nam xinh xắn cầm sản phẩm trên tay, giới thiệu tự nhiên và xoay nhẹ",
    visual_style: str = "Ánh sáng tự nhiên ấm áp, ảnh chân thực, chuyển động mượt, không chữ nổi",
    gemini_api_key: str = "",
) -> list[dict]:
    prod = " ".join((product_name or "sản phẩm").split()).strip()
    goal = " ".join((action_goal or "cầm và giới thiệu sản phẩm tự nhiên").split()).strip()
    style = " ".join((visual_style or "chuyển động mượt, ánh sáng tự nhiên").split()).strip()

    default_scenes = [
        {
            "scene": 1,
            "title": "Cảnh 1 (0–6s): Hook mở đầu thu hút",
            "voice": f"Bạn có tin {prod} lại tiện và xinh xắn đến thế không?",
            "prompt": (
                f"Vertical 9:16 video, {style}. A charming young Vietnamese woman in her early 20s with a bright natural smile "
                f"and neat modern style, holding {prod} near her chest, eye contact with camera, gentle camera push-in, no text."
            ),
        },
        {
            "scene": 2,
            "title": "Cảnh 2 (6–12s): Nhân vật cầm & trải nghiệm sản phẩm",
            "voice": f"Mình cầm trên tay {prod} thấy thiết kế gọn đẹp, thao tác dễ và dùng cực kỳ hợp mỗi ngày.",
            "prompt": (
                f"Vertical 9:16 video, {style}. The young Vietnamese woman holding {prod} naturally with both hands, "
                f"demonstrating {goal}, smooth slow motion, crisp focus on {prod}, natural skin texture, no text."
            ),
        },
        {
            "scene": 3,
            "title": "Cảnh 3 (12–18s): Điểm nhấn & chốt gọn",
            "voice": f"Ai đang tìm {prod} gọn nhẹ, dễ dùng thì xem ngay giỏ hàng để chọn mẫu ưng ý nhé!",
            "prompt": (
                f"Vertical 9:16 video, {style}. Smiling young Vietnamese woman presenting {prod} clearly toward the camera, "
                f"gentle head nod, clean background, smooth subtle zoom, no text."
            ),
        },
    ]

    if not (gemini_api_key or "").strip():
        return default_scenes

    prompt_req = f"""
Tạo kế hoạch 3 phân cảnh cho video dọc 9:16 (tổng 15-20 giây) giới thiệu sản phẩm: "{prod}".
Yêu cầu hành động: "{goal}".
Phong cách: "{style}".
Trả về đúng JSON array gồm 3 object:
[
  {{"scene": 1, "title": "...", "voice": "...", "prompt": "..."}},
  {{"scene": 2, "title": "...", "voice": "...", "prompt": "..."}},
  {{"scene": 3, "title": "...", "voice": "...", "prompt": "..."}}
]
Chỉ trả về JSON hợp lệ, không thêm markdown.
""".strip()

    for m_name in ("gemini-2.5-flash", "gemini-2.0-flash"):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent?key={gemini_api_key.strip()}"
            r = requests.post(
                url,
                json={"contents": [{"role": "user", "parts": [{"text": prompt_req}]}], "generationConfig": {"temperature": 0.7}},
                timeout=35,
            )
            if r.status_code == 200:
                raw = "".join(
                    p.get("text", "")
                    for p in r.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
                ).strip()
                raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                i0, i1 = raw.find("["), raw.rfind("]")
                if i0 != -1 and i1 != -1:
                    arr = json.loads(raw[i0 : i1 + 1])
                    if isinstance(arr, list) and len(arr) >= 3:
                        return arr[:3]
        except Exception:
            continue
    return default_scenes


def _style_frame(
    frame: np.ndarray,
    out_size: tuple[int, int],
    t_local: float,
    seg_dur: float,
    reframe_mode: str = "crop",
    auto_grade: bool = True,
) -> np.ndarray:
    if frame.ndim == 3 and frame.shape[2] == 4:
        frame = frame[:, :, :3]
    img = Image.fromarray(frame).convert("RGB")
    if auto_grade:
        img = ImageEnhance.Contrast(img).enhance(1.06)
        img = ImageEnhance.Color(img).enhance(1.08)

    ow, oh = out_size
    iw, ih = img.size
    prog = min(max(t_local / max(seg_dur, 0.1), 0.0), 1.0)
    zoom = 1.0 + 0.05 * prog

    if reframe_mode == "blur":
        bg_scale = max(ow / iw, oh / ih)
        bg = img.resize((max(1, int(iw * bg_scale)), max(1, int(ih * bg_scale))), Image.Resampling.BILINEAR)
        bl, bt = max(0, (bg.width - ow) // 2), max(0, (bg.height - oh) // 2)
        bg = bg.crop((bl, bt, bl + ow, bt + oh)).filter(ImageFilter.GaussianBlur(16))
        bg = Image.eval(bg, lambda v: int(v * 0.55))

        fg_scale = min(ow / iw, oh / ih) * zoom
        fw, fh = max(1, int(iw * fg_scale)), max(1, int(ih * fg_scale))
        fg = img.resize((fw, fh), Image.Resampling.LANCZOS)
        if fg.width > ow or fg.height > oh:
            fl, ft = max(0, (fg.width - ow) // 2), max(0, (fg.height - oh) // 2)
            fg = fg.crop((fl, ft, min(fg.width, fl + ow), min(fg.height, ft + oh)))
        bg.paste(fg, ((ow - fg.width) // 2, (oh - fg.height) // 2))
        return np.asarray(bg, dtype=np.uint8)

    scale = max(ow / iw, oh / ih) * zoom
    rw, rh = max(1, int(iw * scale)), max(1, int(ih * scale))
    resized = img.resize((rw, rh), Image.Resampling.BILINEAR)
    left, top = max(0, (rw - ow) // 2), max(0, (rh - oh) // 2)
    if resized.width >= ow and resized.height >= oh:
        cropped = resized.crop((left, top, left + ow, top + oh))
    else:
        cropped = Image.new("RGB", (ow, oh), (0, 0, 0))
        cropped.paste(resized, ((ow - resized.width) // 2, (oh - resized.height) // 2))
    return np.asarray(cropped, dtype=np.uint8)


def stitch_auto_15_20s(
    clip_paths: list[Path],
    out_mp4: Path,
    target_sec: float = 18.0,
    out_size: tuple[int, int] = (720, 1280),
    fade_sec: float = 0.35,
    reframe_mode: str = "crop",
    auto_grade: bool = True,
    voice_text: str = "",
    voice_label: str = "Hoài My – Nữ miền Nam (Tự nhiên)",
) -> Path:
    valid = [Path(p) for p in clip_paths if p and Path(p).exists()]
    if len(valid) < 2:
        raise ValueError("Cần tải lên ít nhất 2–3 video phân cảnh để tự động dựng thành 1 clip 15–20s.")

    clamped_sec = max(15.0, min(20.0, float(target_sec)))
    loaded: list[VideoFileClip] = []
    audio_clip: Optional[AudioFileClip] = None
    final_clip = None
    tmp_wav = out_mp4.parent / f"{out_mp4.stem}_voice.wav"
    tmp_mp3 = out_mp4.parent / f"{out_mp4.stem}_voice.mp3"

    try:
        for p in valid:
            loaded.append(VideoFileClip(str(p)))

        n = len(loaded)
        eff_fade = max(0.0, min(float(fade_sec), (clamped_sec / n) * 0.25)) if n > 1 else 0.0
        per_seg = (clamped_sec + eff_fade * (n - 1)) / n

        segments: list[VideoClip] = []
        for idx, src in enumerate(loaded):
            s_dur = float(src.duration or per_seg)
            max_t = max(0.05, s_dur - 0.05)

            def _make_getter(s=src, dur_s=per_seg, mt=max_t):
                def _get(t: float) -> np.ndarray:
                    raw = s.get_frame(min(t, mt))
                    return _style_frame(raw, out_size=out_size, t_local=t, seg_dur=dur_s, reframe_mode=reframe_mode, auto_grade=auto_grade)
                return _get

            vc = VideoClip(frame_function=_make_getter(), duration=per_seg)
            if idx > 0 and eff_fade > 0:
                vc = vc.with_effects([vfx.CrossFadeIn(eff_fade)])
            segments.append(vc)

        merged = concatenate_videoclips(segments, method="compose", padding=-eff_fade if eff_fade > 0 else 0.0)
        if merged.duration > clamped_sec:
            merged = merged.subclipped(0, clamped_sec)

        if (voice_text or "").strip():
            mp3_bytes = synth_voice_mp3(voice_text.strip(), voice_label=voice_label, out_mp3=tmp_mp3)
            tmp_mp3.write_bytes(mp3_bytes)
            subprocess.run(
                [FFMPEG, "-y", "-v", "error", "-i", str(tmp_mp3), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(tmp_wav)],
                check=True,
            )
            audio_clip = AudioFileClip(str(tmp_wav))
            a_dur = float(audio_clip.duration or merged.duration)
            if a_dur > 0:
                if abs(a_dur - merged.duration) > 0.25 and a_dur <= 24.0:
                    merged = merged.with_effects([vfx.MultiplySpeed(merged.duration / a_dur)])
                final_dur = min(max(15.0, min(20.0, a_dur)), merged.duration, a_dur)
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
        tmp_wav.unlink(missing_ok=True)
        tmp_mp3.unlink(missing_ok=True)