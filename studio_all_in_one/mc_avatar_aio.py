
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

import asyncio
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Optional

import edge_tts
import requests
from PIL import Image

from core.config import FFMPEG, TMP_DIR

try:
    from core.config import EDGE_VOICE_PRESETS
except Exception:
    EDGE_VOICE_PRESETS = {}

try:
    from core.script_gen import clean_text
except Exception:
    def clean_text(text: str) -> str:
        return " ".join((text or "").split()).strip()

HTTP_HEADERS = {"User-Agent": "StudioAllInOne/1.0"}

VOICE_PRESETS_AIO: dict[str, dict] = {
    "🇻🇳 Hoài My – Nữ miền Nam (Tự nhiên)": {"voice": "vi-VN-HoaiMyNeural", "rate_offset": 0, "pitch": 0},
    "🇻🇳 Hoài My – Review TikTok (Năng lượng)": {"voice": "vi-VN-HoaiMyNeural", "rate_offset": 10, "pitch": 4},
    "🇻🇳 Hoài My – Chốt đơn nhanh (Sôi nổi)": {"voice": "vi-VN-HoaiMyNeural", "rate_offset": 16, "pitch": 6},
    "🇻🇳 Hoài My – Kể chuyện (Nhẹ nhàng)": {"voice": "vi-VN-HoaiMyNeural", "rate_offset": -8, "pitch": -3},
    "🇻🇳 Hoài My – Dễ thương (Tông sáng)": {"voice": "vi-VN-HoaiMyNeural", "rate_offset": 6, "pitch": 10},
    "🇻🇳 Nam Minh – Nam miền Bắc (Chuẩn rõ)": {"voice": "vi-VN-NamMinhNeural", "rate_offset": 0, "pitch": 0},
    "🇻🇳 Nam Minh – Reviewer (Nhanh gọn)": {"voice": "vi-VN-NamMinhNeural", "rate_offset": 10, "pitch": 2},
    "🇻🇳 Nam Minh – Podcast (Trầm ấm)": {"voice": "vi-VN-NamMinhNeural", "rate_offset": -8, "pitch": -8},
    "🇻🇳 Nam Minh – Tin tức / Thuyết minh": {"voice": "vi-VN-NamMinhNeural", "rate_offset": 4, "pitch": -2},
    "🇻🇳 Nam Minh – Kịch tính / Hook mạnh": {"voice": "vi-VN-NamMinhNeural", "rate_offset": 14, "pitch": -5},
    "🇺🇸 Jenny – Nữ tiếng Anh (Tự nhiên)": {"voice": "en-US-JennyNeural", "rate_offset": 0, "pitch": 0},
    "🇺🇸 Aria – Nữ tiếng Anh (Review trẻ)": {"voice": "en-US-AriaNeural", "rate_offset": 5, "pitch": 2},
    "🇺🇸 Guy – Nam tiếng Anh (Rõ ràng)": {"voice": "en-US-GuyNeural", "rate_offset": 0, "pitch": 0},
    "🇰🇷 SunHi – Nữ tiếng Hàn": {"voice": "ko-KR-SunHiNeural", "rate_offset": 0, "pitch": 0},
    "🇯🇵 Nanami – Nữ tiếng Nhật": {"voice": "ja-JP-NanamiNeural", "rate_offset": 0, "pitch": 0},
    "🇨🇳 Xiaoxiao – Nữ tiếng Trung": {"voice": "zh-CN-XiaoxiaoNeural", "rate_offset": 0, "pitch": 0},
}

ALL_IN_ONE_VOICES: dict[str, str] = {k: v["voice"] for k, v in VOICE_PRESETS_AIO.items()}
ALL_IN_ONE_VOICES.update({
    "Hoài My – Nữ miền Nam (Tự nhiên)": "vi-VN-HoaiMyNeural",
    "Nam Minh – Nam miền Bắc (Rõ ràng)": "vi-VN-NamMinhNeural",
    "Jenny – Nữ tiếng Anh (Tự nhiên)": "en-US-JennyNeural",
    "Guy – Nam tiếng Anh (Rõ ràng)": "en-US-GuyNeural",
})


def get_voice_labels() -> list[str]:
    labels = list(VOICE_PRESETS_AIO.keys())
    if isinstance(EDGE_VOICE_PRESETS, dict):
        for k in EDGE_VOICE_PRESETS.keys():
            if k not in labels:
                labels.append(k)
    return labels


def _probe_media_duration(media_path: Path) -> float:
    cmd = [FFMPEG, "-i", str(media_path)]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr or "")
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return 8.0


async def _edge_to_mp3_async(text: str, voice_id: str, rate_str: str, pitch_str: str, out_mp3: Path) -> None:
    comm = edge_tts.Communicate(text=text, voice=voice_id, rate=rate_str, pitch=pitch_str)
    await comm.save(str(out_mp3))


def synth_voice_mp3(
    text: str,
    voice_label: str = "🇻🇳 Hoài My – Nữ miền Nam (Tự nhiên)",
    speed_pct: int = 0,
    pitch_hz: int = 0,
    out_mp3: Optional[Path] = None,
) -> bytes:
    cleaned = clean_text(text)
    if not cleaned:
        raise ValueError("Vui lòng nhập lời thoại trước khi tạo giọng đọc.")

    if voice_label in VOICE_PRESETS_AIO:
        preset = VOICE_PRESETS_AIO[voice_label]
        voice_id = preset["voice"]
        eff_rate = int(speed_pct) + int(preset.get("rate_offset", 0))
        eff_pitch = int(pitch_hz) + int(preset.get("pitch", 0))
    elif isinstance(EDGE_VOICE_PRESETS, dict) and voice_label in EDGE_VOICE_PRESETS:
        preset = EDGE_VOICE_PRESETS[voice_label]
        voice_id = preset["voice"]
        eff_rate = int(speed_pct) + int(preset.get("rate_offset", 0))
        eff_pitch = int(pitch_hz) + int(preset.get("pitch", 0))
    else:
        voice_id = ALL_IN_ONE_VOICES.get(voice_label, "vi-VN-HoaiMyNeural")
        eff_rate = int(speed_pct)
        eff_pitch = int(pitch_hz)

    eff_rate = max(-50, min(80, eff_rate))
    eff_pitch = max(-30, min(30, eff_pitch))
    rate_str = f"{eff_rate:+d}%"
    pitch_str = f"{eff_pitch:+d}Hz"
    target = out_mp3 or (TMP_DIR / "aio_mc_voice.mp3")
    target.parent.mkdir(parents=True, exist_ok=True)

    last_err = ""
    for attempt in range(4):
        target.unlink(missing_ok=True)
        try:
            asyncio.run(_edge_to_mp3_async(cleaned, voice_id, rate_str, pitch_str, target))
            if target.exists() and target.stat().st_size > 0:
                return target.read_bytes()
        except Exception as e:
            last_err = str(e)[:220]
            cmd = [
                sys.executable, "-m", "edge_tts",
                "--voice", voice_id,
                f"--rate={rate_str}",
                f"--pitch={pitch_str}",
                "--text=" + cleaned,
                "--write-media", str(target),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
            if res.returncode == 0 and target.exists() and target.stat().st_size > 0:
                return target.read_bytes()
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Không tạo được giọng edge-tts: {last_err}")


def _prep_portrait_jpg(src_path: Path, out_jpg: Path, max_side: int = 768) -> None:
    ext = src_path.suffix.lower()
    if ext in (".mp4", ".mov", ".mkv", ".avi"):
        cmd = [FFMPEG, "-y", "-v", "error", "-i", str(src_path), "-vframes", "1", "-q:v", "2", str(out_jpg)]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if res.returncode != 0 or not out_jpg.exists():
            raise RuntimeError("Không trích được ảnh đầu tiên từ video người mẫu.")
        img = Image.open(out_jpg).convert("RGB")
    else:
        img = Image.open(src_path)
        if getattr(img, "is_animated", False):
            img.seek(0)
        img = img.convert("RGB")
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    img.save(out_jpg, format="JPEG", quality=92)


def _slice_audio_mp3(audio_path: Path, out_mp3: Path, max_duration: Optional[float] = 8.0) -> float:
    full_dur = _probe_media_duration(audio_path)
    cmd = [FFMPEG, "-y", "-v", "error", "-i", str(audio_path)]
    if max_duration is not None and max_duration > 0:
        cmd += ["-t", f"{max_duration:.2f}"]
    cmd += ["-ar", "44100", "-ac", "1", "-b:a", "128k", str(out_mp3)]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0 or not out_mp3.exists():
        raise RuntimeError(f"FFmpeg xử lý âm thanh lỗi: {res.stderr[-250:]}")
    return min(full_dur, float(max_duration)) if (max_duration is not None and max_duration > 0) else full_dur


def check_colab_gpu(colab_url: str) -> tuple[bool, str]:
    base = (colab_url or "").strip().rstrip("/")
    if not base.startswith("http"):
        return False, "Link Colab phải bắt đầu bằng https://"
    try:
        r = requests.get(f"{base}/health", headers=HTTP_HEADERS, timeout=12)
        if r.status_code == 200:
            return True, f"Kết nối thành công: {r.json().get('engine', 'Colab GPU Ready')}"
        return False, f"Server phản hồi HTTP {r.status_code}"
    except Exception as e:
        return False, f"Không kết nối được tới Colab ({e})"


def run_colab_avatar_job(
    image_path: Path,
    audio_path: Path,
    out_mp4: Path,
    colab_url: str,
    pose_style: str = "gesture_1",
    steps: int = 12,
    max_duration: float = 8.0,
    status_cb: Optional[Callable[[str], None]] = None,
) -> Path:
    base = (colab_url or "").strip().rstrip("/")
    if not base.startswith("http"):
        raise RuntimeError("Chưa nhập link đường hầm Colab GPU hợp lệ.")

    supports_async = False
    try:
        hr = requests.get(f"{base}/health", headers=HTTP_HEADERS, timeout=12)
        if hr.status_code == 200:
            supports_async = bool(hr.json().get("async_jobs", False))
    except Exception:
        pass

    with tempfile.TemporaryDirectory(prefix="aio_av_") as td:
        work = Path(td)
        jpg_p = work / "portrait.jpg"
        mp3_p = work / "voice.mp3"
        _prep_portrait_jpg(image_path, jpg_p, max_side=768)
        eff_dur = _slice_audio_mp3(audio_path, mp3_p, max_duration=max_duration)
        form_data = {"pose_style": pose_style, "steps": str(steps), "width": "512", "height": "512"}

        if not supports_async:
            if status_cb:
                status_cb(f"Đang gửi ảnh & {eff_dur:.1f}s giọng nói sang Colab GPU...")
            with open(jpg_p, "rb") as fi, open(mp3_p, "rb") as fa:
                resp = requests.post(
                    f"{base}/generate",
                    headers=HTTP_HEADERS,
                    files={"image": ("portrait.jpg", fi, "image/jpeg"), "audio": ("voice.mp3", fa, "audio/mpeg")},
                    data=form_data,
                    timeout=600,
                )
            if resp.status_code != 200 or len(resp.content) < 5000:
                raise RuntimeError(f"Colab GPU báo lỗi (HTTP {resp.status_code}): {resp.text[:300]}")
            out_mp4.write_bytes(resp.content)
            return out_mp4

        if status_cb:
            status_cb(f"Đang đưa {eff_dur:.1f}s giọng đọc vào hàng đợi GPU Colab...")

        with open(jpg_p, "rb") as fi, open(mp3_p, "rb") as fa:
            sub = requests.post(
                f"{base}/jobs",
                headers=HTTP_HEADERS,
                files={"image": ("portrait.jpg", fi, "image/jpeg"), "audio": ("voice.mp3", fa, "audio/mpeg")},
                data=form_data,
                timeout=60,
            )
        if sub.status_code not in (200, 201, 202):
            raise RuntimeError(f"Không gửi được job sang Colab (HTTP {sub.status_code}): {sub.text[:250]}")

        job_id = sub.json().get("job_id")
        if not job_id:
            raise RuntimeError("Colab không trả về job_id.")

        start_t = time.time()
        net_err = 0
        while time.time() - start_t < 600:
            time.sleep(3.5)
            try:
                sr = requests.get(f"{base}/jobs/{job_id}", headers=HTTP_HEADERS, timeout=20)
                if sr.status_code in (502, 503, 504):
                    net_err += 1
                    if net_err >= 6:
                        raise RuntimeError(f"Đường hầm Colab bị gián đoạn (HTTP {sr.status_code}).")
                    continue
                if sr.status_code != 200:
                    raise RuntimeError(f"Lỗi kiểm tra job Colab (HTTP {sr.status_code}): {sr.text[:250]}")
                net_err = 0
                st_data = sr.json()
                state = st_data.get("status", "")
                elapsed = st_data.get("elapsed", int(time.time() - start_t))
                stage = st_data.get("stage", "Đang dựng MC Ảo trên GPU...")
                if status_cb:
                    status_cb(f"{stage} ({elapsed}s)")
                if state == "done":
                    break
                if state == "error":
                    raise RuntimeError(st_data.get("detail") or "Colab báo lỗi khi dựng video.")
            except RuntimeError:
                raise
            except Exception as e:
                net_err += 1
                if net_err >= 6:
                    raise RuntimeError(f"Mất kết nối tới Colab ({e})")
        else:
            raise RuntimeError("Hết thời gian chờ GPU Colab (10 phút).")

        dl = requests.get(f"{base}/jobs/{job_id}/result", headers=HTTP_HEADERS, timeout=120)
        if dl.status_code != 200 or len(dl.content) < 5000:
            raise RuntimeError(f"Không tải được video từ Colab (HTTP {dl.status_code}).")
        out_mp4.write_bytes(dl.content)
        return out_mp4