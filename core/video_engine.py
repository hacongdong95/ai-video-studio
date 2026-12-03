import random
import re
from pathlib import Path
from typing import Optional

import numpy as np
from moviepy import AudioFileClip, VideoClip, VideoFileClip, concatenate_videoclips, vfx
from PIL import Image, ImageDraw, ImageFilter


def natural_key(path: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", path.name)]


def list_media(directory: Path, exts: tuple[str, ...]) -> list[Path]:
    if not directory.exists():
        return []
    return sorted([p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in exts], key=natural_key)


MOTIONS = [
    ((1.00, 0.50, 0.50), (1.18, 0.50, 0.50)),
    ((1.18, 0.50, 0.50), (1.00, 0.50, 0.50)),
    ((1.15, 0.38, 0.50), (1.15, 0.62, 0.50)),
    ((1.15, 0.62, 0.50), (1.15, 0.38, 0.50)),
    ((1.00, 0.50, 0.50), (1.18, 0.40, 0.42)),
    ((1.00, 0.50, 0.50), (1.18, 0.60, 0.58)),
    ((1.15, 0.50, 0.62), (1.15, 0.50, 0.38)),
    ((1.15, 0.50, 0.38), (1.15, 0.50, 0.62)),
]


def _ease(t: float) -> float:
    return t * t * (3.0 - 2.0 * t)


def _make_base_image(path: Path, out_size: tuple[int, int], reframe_mode: str = "blur") -> Image.Image:
    img = Image.open(path).convert("RGB")
    base_size = (int(out_size[0] * 1.35), int(out_size[1] * 1.35))
    bw, bh = base_size
    scale_cover = max(bw / img.width, bh / img.height)

    if reframe_mode == "crop":
        resized = img.resize((int(img.width * scale_cover) + 1, int(img.height * scale_cover) + 1), Image.Resampling.LANCZOS)
        left, top = (resized.width - bw) // 2, (resized.height - bh) // 2
        return resized.crop((left, top, left + bw, top + bh))

    bg = img.resize((int(img.width * scale_cover) + 1, int(img.height * scale_cover) + 1), Image.Resampling.BILINEAR)
    left, top = (bg.width - bw) // 2, (bg.height - bh) // 2
    bg = bg.crop((left, top, left + bw, top + bh)).filter(ImageFilter.GaussianBlur(22))
    bg = Image.eval(bg, lambda v: int(v * 0.55))

    fg = img.copy()
    fg.thumbnail(base_size, Image.Resampling.LANCZOS)
    bg.paste(fg, ((bw - fg.width) // 2, (bh - fg.height) // 2))
    return bg


def _motion_clip(base: Image.Image, duration: float, motion, out_size: tuple[int, int]) -> VideoClip:
    (z0, x0, y0), (z1, x1, y1) = motion
    bw, bh = base.size

    def frame(t: float) -> np.ndarray:
        k = _ease(min(max(t / max(duration, 1e-4), 0.0), 1.0))
        z = z0 + (z1 - z0) * k
        cx = (x0 + (x1 - x0) * k) * bw
        cy = (y0 + (y1 - y0) * k) * bh
        w, h = bw / z, bh / z
        left = min(max(cx - w / 2.0, 0.0), bw - w)
        top = min(max(cy - h / 2.0, 0.0), bh - h)
        return np.asarray(base.resize(out_size, Image.Resampling.BILINEAR, box=(left, top, left + w, top + h)), dtype=np.uint8)

    return VideoClip(frame_function=frame, duration=duration)


def build_slideshow_track(
    images: list[Path], target_duration: float, out_size: tuple[int, int],
    fade: float = 0.4, reframe_mode: str = "blur", shuffle_order: bool = False,
) -> VideoClip:
    imgs = list(images)
    if shuffle_order:
        random.shuffle(imgs)
    n = len(imgs)
    eff_fade = fade if n > 1 else 0.0
    per_image = (target_duration + eff_fade * (n - 1)) / n
    if eff_fade >= per_image * 0.45:
        eff_fade = per_image * 0.35
        per_image = (target_duration + eff_fade * (n - 1)) / n
    offset = random.randint(0, len(MOTIONS) - 1) if shuffle_order else 0
    clips = []
    for i, p in enumerate(imgs):
        c = _motion_clip(_make_base_image(p, out_size, reframe_mode), per_image, MOTIONS[(i + offset) % len(MOTIONS)], out_size)
        if i > 0 and eff_fade > 0:
            c = c.with_effects([vfx.CrossFadeIn(eff_fade)])
        clips.append(c)
    return concatenate_videoclips(clips, method="compose", padding=-eff_fade if eff_fade else 0)


def _process_video_frame(
    frame: np.ndarray, out_size: tuple[int, int], reframe_mode: str,
    flip_h: bool, zoom: float, alpha_contrast: float, beta_bright: float, flash_strength: float = 0.0,
) -> np.ndarray:
    if frame.ndim == 3 and frame.shape[2] == 4:
        frame = frame[:, :, :3]
    if flip_h:
        frame = frame[:, ::-1, :]
    if alpha_contrast != 1.0 or beta_bright != 0.0:
        frame = np.clip(frame.astype(np.float32) * alpha_contrast + beta_bright, 0, 255).astype(np.uint8)
    img = Image.fromarray(frame)
    ow, oh = out_size
    iw, ih = img.size

    if reframe_mode == "blur":
        scale_bg = max(ow / iw, oh / ih) * zoom
        bg = img.resize((int(iw * scale_bg) + 1, int(ih * scale_bg) + 1), Image.Resampling.BILINEAR)
        l_bg, t_bg = (bg.width - ow) // 2, (bg.height - oh) // 2
        bg = bg.crop((l_bg, t_bg, l_bg + ow, t_bg + oh)).filter(ImageFilter.GaussianBlur(18))
        bg = Image.eval(bg, lambda v: int(v * 0.55))
        fg_scale = min(ow / iw, oh / ih) * zoom
        fg = img.resize((int(iw * fg_scale), int(ih * fg_scale)), Image.Resampling.BILINEAR)
        if fg.width > ow or fg.height > oh:
            lf, tf = max(0, (fg.width - ow) // 2), max(0, (fg.height - oh) // 2)
            fg = fg.crop((lf, tf, min(fg.width, lf + ow), min(fg.height, tf + oh)))
        bg.paste(fg, ((ow - fg.width) // 2, (oh - fg.height) // 2))
        out = np.asarray(bg, dtype=np.uint8)
    else:
        scale = max(ow / iw, oh / ih) * zoom
        resized = img.resize((int(iw * scale) + 1, int(ih * scale) + 1), Image.Resampling.BILINEAR)
        left, top = (resized.width - ow) // 2, (resized.height - oh) // 2
        out = np.asarray(resized.crop((left, top, left + ow, top + oh)), dtype=np.uint8)

    if flash_strength > 0.01:
        out = np.clip(out.astype(np.float32) * (1.0 - flash_strength) + 255.0 * flash_strength, 0, 255).astype(np.uint8)
    return out


def build_avatar_fullscreen_track(
    avatar_mp4: Path, target_duration: float, out_size: tuple[int, int], reframe_mode: str = "crop",
) -> tuple[VideoClip, list[VideoFileClip]]:
    src = VideoFileClip(str(avatar_mp4))
    max_t = max(0.05, src.duration - 0.06)

    def _fn(t: float) -> np.ndarray:
        t_src = min(t, max_t) if t <= max_t else (t % max_t)
        return _process_video_frame(src.get_frame(t_src), out_size, reframe_mode, False, 1.0, 1.0, 0.0)

    return VideoClip(frame_function=_fn, duration=target_duration), [src]


def build_avatar_pip_track(
    base_track: VideoClip, avatar_mp4: Path, target_duration: float, out_size: tuple[int, int],
    pip_position: str = "Góc dưới phải", pip_width_ratio: float = 0.34,
) -> tuple[VideoClip, list[VideoFileClip]]:
    av = VideoFileClip(str(avatar_mp4))
    av_max = max(0.05, av.duration - 0.06)
    vw, vh = out_size
    pw = int(vw * pip_width_ratio)
    ph = int(pw * 1.32)
    radius = max(14, pw // 10)
    border = 4

    mask = Image.new("L", (pw, ph), 0)
    ImageDraw.Draw(mask).rounded_rectangle([(0, 0), (pw - 1, ph - 1)], radius=radius, fill=255)
    frame_bg = Image.new("RGBA", (pw + border * 2, ph + border * 2), (0, 0, 0, 0))
    ImageDraw.Draw(frame_bg).rounded_rectangle(
        [(0, 0), (pw + border * 2 - 1, ph + border * 2 - 1)], radius=radius + border, fill=(255, 255, 255, 235),
    )

    margin_x = int(vw * 0.035)
    if pip_position == "Góc trên trái":
        px, py = margin_x, int(vh * 0.14)
    elif pip_position == "Góc trên phải":
        px, py = vw - frame_bg.width - margin_x, int(vh * 0.14)
    elif pip_position == "Góc dưới trái":
        px, py = margin_x, int(vh * 0.54)
    else:
        px, py = vw - frame_bg.width - margin_x, int(vh * 0.52)

    base_max = max(0.05, base_track.duration - 0.04)

    def _fn(t: float) -> np.ndarray:
        bg_arr = base_track.get_frame(min(t, base_max))
        if t > av.duration + 0.05:
            return bg_arr
        canvas = Image.fromarray(bg_arr)
        av_img = Image.fromarray(_process_video_frame(av.get_frame(min(t, av_max)), (pw, ph), "crop", False, 1.0, 1.0, 0.0))
        box = frame_bg.copy()
        box.paste(av_img, (border, border), mask)
        canvas.paste(box, (px, py), box)
        return np.asarray(canvas, dtype=np.uint8)

    return VideoClip(frame_function=_fn, duration=target_duration), [av]


def build_remix_track(
    video_files: list[Path], target_duration: float, out_size: tuple[int, int],
    clip_min: float = 1.5, clip_max: float = 2.8, fade: float = 0.2,
    reframe_mode: str = "crop", anti_dup: Optional[dict] = None,
    hook_video: Optional[Path] = None, hook_clip_dur: float = 3.5,
    transition_style: str = "Zoom Punch (Giật nhẹ TikTok)",
) -> tuple[VideoClip, list[VideoFileClip]]:
    cfg = anti_dup or {}
    allow_flip = bool(cfg.get("flip", False))
    allow_zoom = bool(cfg.get("zoom", True))
    allow_speed = bool(cfg.get("speed", True))
    allow_color = bool(cfg.get("color", True))

    sources: list[VideoFileClip] = []
    hook_source: Optional[VideoFileClip] = None
    if hook_video is not None and hook_video.exists():
        try:
            hc = VideoFileClip(str(hook_video))
            if hc.duration and hc.duration >= 0.6:
                hook_source = hc
            else:
                hc.close()
        except Exception:
            hook_source = None

    for vf in video_files:
        try:
            c = VideoFileClip(str(vf))
            if c.duration and c.duration >= 0.6:
                sources.append(c)
            else:
                c.close()
        except Exception:
            continue

    if not sources and hook_source is None:
        raise RuntimeError("Không đọc được video nguồn hợp lệ nào.")
    if not sources and hook_source is not None:
        sources = [hook_source]

    var_flip = allow_flip and random.choice([True, False])
    var_alpha = round(random.uniform(0.96, 1.06), 3) if allow_color else 1.0
    var_beta = round(random.uniform(-6.0, 6.0), 1) if allow_color else 0.0

    use_crossfade = ("CrossFade" in transition_style or "Mờ dần" in transition_style) and fade > 0
    use_zoom_punch = "Zoom Punch" in transition_style
    use_flash = "Flash" in transition_style

    segments_plan = []
    acc_dur = 0.0
    if hook_source is not None:
        h_dur = min(hook_clip_dur, target_duration, max(0.5, hook_source.duration - 0.06))
        segments_plan.append((hook_source, 0.0, h_dur, 1.0, 1.0))
        acc_dur += h_dur

    last_src_idx = -1
    while acc_dur < target_duration:
        idxs = list(range(len(sources)))
        if len(sources) > 1 and last_src_idx in idxs:
            idxs.remove(last_src_idx)
        src_idx = random.choice(idxs)
        last_src_idx = src_idx
        src_clip = sources[src_idx]

        spd = round(random.uniform(1.02, 1.08), 3) if allow_speed else 1.0
        max_usable_out = max(0.5, (src_clip.duration - 0.12) / spd)
        seg_dur = min(random.uniform(clip_min, clip_max), max_usable_out)
        remaining = target_duration - acc_dur
        if remaining < seg_dur + 0.45:
            extra = (fade if (use_crossfade and segments_plan) else 0.0)
            seg_dur = min(max(0.4, remaining + extra), max_usable_out)

        max_start = max(0.0, src_clip.duration - seg_dur * spd - 0.08)
        start_t = random.uniform(0.0, max_start) if max_start > 0 else 0.0
        seg_zoom = round(random.uniform(1.03, 1.09), 3) if allow_zoom else 1.0
        segments_plan.append((src_clip, start_t, seg_dur, spd, seg_zoom))
        eff_added = seg_dur - (min(fade, seg_dur * 0.3) if (use_crossfade and len(segments_plan) > 1) else 0.0)
        acc_dur += max(0.25, eff_added)

    eff_fade = min(fade, min(s[2] for s in segments_plan) * 0.35) if (use_crossfade and len(segments_plan) > 1) else 0.0
    clips = []
    for i, (src_clip, start_t, seg_dur, spd, seg_zoom) in enumerate(segments_plan):
        max_valid_t = max(0.0, src_clip.duration - 0.06)

        def make_frame_fn(sc=src_clip, st=start_t, sp=spd, zm=seg_zoom, mvt=max_valid_t, idx=i):
            def _fn(t: float) -> np.ndarray:
                t_src = min(max(st + t * sp, 0.0), mvt)
                raw = sc.get_frame(t_src)
                dyn_zoom = zm * (1.0 + 0.13 * (1.0 - _ease(t / 0.18))) if (idx > 0 and use_zoom_punch and t < 0.18) else zm
                flash = 0.72 * (1.0 - t / 0.14) if (idx > 0 and use_flash and t < 0.14) else 0.0
                return _process_video_frame(raw, out_size, reframe_mode, var_flip, dyn_zoom, var_alpha, var_beta, flash)
            return _fn

        vc = VideoClip(frame_function=make_frame_fn(), duration=seg_dur)
        if i > 0 and eff_fade > 0:
            vc = vc.with_effects([vfx.CrossFadeIn(eff_fade)])
        clips.append(vc)

    track = concatenate_videoclips(clips, method="compose", padding=-eff_fade if eff_fade else 0)
    if track.duration > target_duration:
        track = track.subclipped(0, target_duration)
    all_sources = list(sources)
    if hook_source is not None and hook_source not in all_sources:
        all_sources.append(hook_source)
    return track, all_sources


def render_final_video(
    base_track: VideoClip, audio_path: Path, compositor, out_path: Path,
    fps: int = 30, sources_to_close: Optional[list] = None,
) -> None:
    audio = AudioFileClip(str(audio_path))
    final = None
    try:
        dur = min(base_track.duration, audio.duration)
        audio_trimmed = audio.subclipped(0, dur)
        if compositor is not None:
            def _composed_frame(t: float) -> np.ndarray:
                return compositor.apply(base_track.get_frame(min(t, max(0.0, dur - 0.01))), t)
            final = VideoClip(frame_function=_composed_frame, duration=dur)
        else:
            final = base_track.subclipped(0, dur)
        final = final.with_audio(audio_trimmed)
        final.write_videofile(
            str(out_path), fps=fps, codec="libx264", audio_codec="aac", audio_bitrate="192k",
            preset="veryfast", threads=4, logger=None,
            ffmpeg_params=["-pix_fmt", "yuv420p", "-movflags", "+faststart", "-map_metadata", "-1"],
        )
    finally:
        if final is not None:
            final.close()
        audio.close()
        if sources_to_close:
            for sc in sources_to_close:
                try:
                    sc.close()
                except Exception:
                    pass