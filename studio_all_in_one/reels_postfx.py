import json
import math
import shutil
import subprocess
from pathlib import Path


def _get_ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _probe_duration(ff_exe: str, video_path: Path) -> float:
    try:
        import imageio_ffmpeg
        ffprobe = ff_exe.replace("ffmpeg", "ffprobe")
        if Path(ffprobe).exists():
            r = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15
            )
            val = float(r.stdout.strip())
            if val > 0.2:
                return val
    except Exception:
        pass
    return 15.0


def _fmt_srt_time(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - math.floor(sec)) * 1000))
    if ms >= 1000:
        s += 1
        ms = 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt_from_script(script_text: str, total_dur: float, srt_out: Path) -> bool:
    clean = " ".join(str(script_text or "").replace("\n", " ").split()).strip()
    if not clean:
        return False
    # Tach theo dau cau hoac cum 8-11 tu de hien thi gon tren man hinh doc 9:16
    raw_parts = [p.strip() for p in re.split(r"(?<=[.!?;:])\s+|\n+", clean) if p.strip()] if "re" in globals() else []
    if not raw_parts:
        words = clean.split()
        raw_parts = [" ".join(words[i:i+9]) for i in range(0, len(words), 9)]
    chunks = []
    for part in raw_parts:
        w = part.split()
        if len(w) <= 10:
            chunks.append(part)
        else:
            for i in range(0, len(w), 9):
                chunks.append(" ".join(w[i:i+9]))
    if not chunks:
        return False

    total_chars = sum(max(1, len(c)) for c in chunks)
    cur_t = 0.15
    usable_dur = max(1.0, total_dur - 0.3)
    lines = []
    for idx, ch in enumerate(chunks, start=1):
        seg_dur = usable_dur * (max(1, len(ch)) / total_chars)
        end_t = min(total_dur, cur_t + max(0.8, seg_dur))
        lines.append(f"{idx}\n{_fmt_srt_time(cur_t)} --> {_fmt_srt_time(end_t)}\n{ch}\n")
        cur_t = end_t
    srt_out.write_text("\n".join(lines), encoding="utf-8")
    return True


import re


def apply_reels_sub_watermark_logo(
    video_path: str,
    script_text: str = "",
    watermark_text: str = "@SudoStore",
    enable_sub: bool = True,
    enable_watermark: bool = True,
    enable_logo: bool = False,
) -> str:
    vp = Path(str(video_path))
    if not vp.exists() or vp.stat().st_size < 10_000:
        return video_path

    ff_exe = _get_ffmpeg()
    dur = _probe_duration(ff_exe, vp)

    # Doc cau hinh Logo Sudo da luu
    cfg_p = Path("studio_all_in_one/sudo_logo_config.json")
    saved_cfg = json.loads(cfg_p.read_text(encoding="utf-8")) if cfg_p.exists() else {}
    pos_choice = str(saved_cfg.get("pos", "Góc dưới bên phải (Mặc định)"))
    scale_pct = int(saved_cfg.get("scale", 7))
    opacity_pct = int(saved_cfg.get("opacity", 92))
    x_pct = int(saved_cfg.get("x_pct", 88))
    y_pct = int(saved_cfg.get("y_pct", 86))

    try:
        import streamlit as st
        if st.session_state.get("fb7_sudo_logo_pos"):
            pos_choice = str(st.session_state["fb7_sudo_logo_pos"])
        if st.session_state.get("fb7_sudo_logo_scale") is not None:
            scale_pct = int(st.session_state["fb7_sudo_logo_scale"])
        if st.session_state.get("fb7_sudo_logo_opacity") is not None:
            opacity_pct = int(st.session_state["fb7_sudo_logo_opacity"])
        if st.session_state.get("fb7_sudo_logo_x_pct") is not None:
            x_pct = int(st.session_state["fb7_sudo_logo_x_pct"])
        if st.session_state.get("fb7_sudo_logo_y_pct") is not None:
            y_pct = int(st.session_state["fb7_sudo_logo_y_pct"])
    except Exception:
        pass

    if "Tắt logo" in pos_choice:
        enable_logo = False

    logo_p = Path("studio_all_in_one/brand_logo_sudo_clean.png")
    has_logo = False  # Logo xu ly duy nhat qua apply_sudo_logo_ffmpeg

    srt_p = vp.with_suffix(".srt")
    has_sub = enable_sub and build_srt_from_script(script_text, dur, srt_p)

    wm_clean = str(watermark_text or "").strip().replace(":", " ").replace("'", "")
    has_wm = enable_watermark and bool(wm_clean)

    if not (has_logo or has_sub or has_wm):
        return video_path

    # Xay dung chuoi filter_complex FFmpeg
    v_chain = "[0:v]"
    filters = []
    step = 0

    if has_sub:
        srt_esc = str(srt_p.resolve()).replace("\\", "/").replace(":", "\\:")
        style = "FontName=Arial,FontSize=15,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H80000000,BorderStyle=3,Outline=1,Shadow=0,Alignment=2,MarginV=58"
        filters.append(f"{v_chain}subtitles='{srt_esc}':force_style='{style}'[v{step}]")
        v_chain = f"[v{step}]"
        step += 1

    if has_wm:
        # Watermark mo chay nhe theo thoi gian de chong reup ma van tham my
        filters.append(
            f"{v_chain}drawtext=text='{wm_clean}':fontcolor=white@0.48:fontsize=22:x=w*0.04:y=h*0.04:shadowcolor=black@0.5:shadowx=1:shadowy=1[v{step}]"
        )
        v_chain = f"[v{step}]"
        step += 1

    cmd = [ff_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(vp)]
    if has_logo:
        cmd.extend(["-i", str(logo_p)])
        frac = max(0.06, min(0.30, float(scale_pct) / 100.0))
        alpha_val = max(0.20, min(1.0, float(opacity_pct) / 100.0))
        if "Kéo tay" in pos_choice:
            fx = max(0.0, min(1.0, float(x_pct) / 100.0))
            fy = max(0.0, min(1.0, float(y_pct) / 100.0))
            xy_expr = f"x=(main_w-overlay_w)*{fx:.3f}:y=(main_h-overlay_h)*{fy:.3f}"
        elif "Góc dưới bên trái" in pos_choice:
            xy_expr = "x=main_w*0.035:y=main_h-overlay_h-main_h*0.045"
        elif "Góc trên bên phải" in pos_choice:
            xy_expr = "x=main_w-overlay_w-main_w*0.035:y=main_h*0.04"
        elif "Góc trên bên trái" in pos_choice:
            xy_expr = "x=main_w*0.035:y=main_h*0.04"
        else:
            xy_expr = "x=main_w-overlay_w-main_w*0.035:y=main_h-overlay_h-main_h*0.045"

        filters.append(f"[1:v]format=rgba,colorchannelmixer=aa={alpha_val:.2f}[lg_a]")
        filters.append(f"[lg_a]{v_chain}scale2ref=w=main_w*{frac:.3f}:h=ow/mdar[lg][base]")
        filters.append(f"[base][lg]overlay={xy_expr}:format=auto[vout]")
    else:
        filters.append(f"{v_chain}copy[vout]")

    tmp_out = vp.with_name(vp.stem + "_postfx.mp4")
    cmd.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[vout]",
        "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-c:a", "copy",
        "-movflags", "+faststart",
        str(tmp_out),
    ])
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
    if res.returncode == 0 and tmp_out.exists() and tmp_out.stat().st_size > 15_000:
        shutil.move(str(tmp_out), str(vp))
    elif tmp_out.exists():
        tmp_out.unlink(missing_ok=True)
    if srt_p.exists():
        srt_p.unlink(missing_ok=True)
    return str(vp)
