import base64
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Callable, Optional

import requests
from PIL import Image

from .config import FFMPEG


def _prepare_portrait_jpg(src_path: Path, out_jpg: Path, max_side: int = 1080) -> None:
    ext = src_path.suffix.lower()
    if ext in (".mp4", ".mov", ".mkv", ".avi"):
        cmd = [FFMPEG, "-y", "-v", "error", "-i", str(src_path), "-vframes", "1", "-q:v", "2", str(out_jpg)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not out_jpg.exists():
            raise RuntimeError("Không trích được khung ảnh đầu tiên từ video người mẫu.")
        img = Image.open(out_jpg).convert("RGB")
    else:
        img = Image.open(src_path)
        if getattr(img, "is_animated", False):
            img.seek(0)
        img = img.convert("RGB")
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    img.save(out_jpg, format="JPEG", quality=92)


def _prepare_motion_mp4(src_path: Path, out_mp4: Path, target_dur: float) -> None:
    ext = src_path.suffix.lower()
    loop_args = ["-ignore_loop", "0"] if ext == ".gif" else ["-stream_loop", "-1"]
    cmd = [
        FFMPEG, "-y", "-v", "error",
        *loop_args, "-i", str(src_path),
        "-t", f"{target_dur:.2f}",
        "-vf", "scale='min(720,iw)':-2:flags=lanczos,fps=25,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-an",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"FFmpeg chuẩn hóa ảnh động/clip lỗi: {res.stderr[-300:]}")


def _slice_audio_to_mp3(voice_wav: Path, out_mp3: Path, max_duration: Optional[float] = None) -> float:
    cmd = [FFMPEG, "-y", "-v", "error", "-i", str(voice_wav)]
    if max_duration is not None and max_duration > 0:
        cmd += ["-t", f"{max_duration:.2f}"]
    cmd += ["-ar", "44100", "-ac", "1", "-b:a", "128k", str(out_mp3)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out_mp3.exists():
        raise RuntimeError(f"FFmpeg cắt audio cho MC Ảo lỗi: {res.stderr[-260:]}")
    with wave.open(str(voice_wav), "rb") as wf:
        full_dur = wf.getnframes() / float(wf.getframerate())
    return min(full_dur, max_duration) if max_duration else full_dur


# =====================================================================
# PHƯƠNG ÁN 1: GOOGLE COLAB GPU MIỄN PHÍ 100% (EchoMimic V2)
# =====================================================================
def check_colab_server(colab_url: str) -> tuple[bool, str]:
    base = (colab_url or "").strip().rstrip("/")
    if not base.startswith("http"):
        return False, "Đường link Colab phải bắt đầu bằng https://"
    try:
        r = requests.get(f"{base}/health", timeout=10)
        if r.status_code == 200:
            data = r.json()
            return True, f"Kết nối thành công: {data.get('engine', 'Colab GPU Ready')}"
        return False, f"Server phản hồi HTTP {r.status_code}"
    except Exception as e:
        return False, f"Không kết nối được tới Colab ({e})"


def generate_avatar_via_colab(
    media_path: Path,
    voice_wav: Path,
    out_mp4: Path,
    colab_url: str,
    pose_style: str = "gesture_1",
    steps: int = 6,
    max_duration: Optional[float] = 8.0,
    status_cb: Optional[Callable[[str], None]] = None,
) -> Path:
    base = (colab_url or "").strip().rstrip("/")
    if not base.startswith("http"):
        raise RuntimeError("Chưa nhập đường link Google Colab GPU (dạng https://xxxx.trycloudflare.com).")

    with tempfile.TemporaryDirectory(prefix="colab_av_") as tmp_str:
        work = Path(tmp_str)
        img_jpg = work / "portrait.jpg"
        aud_mp3 = work / "voice_clip.mp3"
        _prepare_portrait_jpg(media_path, img_jpg, max_side=768)
        eff_dur = _slice_audio_to_mp3(voice_wav, aud_mp3, max_duration=max_duration)

        if status_cb:
            status_cb(f"Đang gửi ảnh & {eff_dur:.1f}s giọng nói sang Google Colab T4 GPU (mất khoảng 1–3 phút)...")

        with open(img_jpg, "rb") as f_img, open(aud_mp3, "rb") as f_aud:
            resp = requests.post(
                f"{base}/generate",
                files={
                    "image": ("portrait.jpg", f_img, "image/jpeg"),
                    "audio": ("voice.mp3", f_aud, "audio/mpeg"),
                },
                data={
                    "pose_style": pose_style,
                    "steps": str(steps),
                    "width": "512",
                    "height": "512",
                },
                timeout=600,
            )

        if resp.status_code != 200 or len(resp.content) < 5000:
            raise RuntimeError(f"Colab GPU báo lỗi (HTTP {resp.status_code}): {resp.text[:350]}")

        out_mp4.write_bytes(resp.content)
        return out_mp4


# =====================================================================
# PHƯƠNG ÁN 2: FAL.AI CLOUD GPU (TÙY CHỌN TRẢ PHÍ 24/7)
# =====================================================================
def _upload_to_fal_or_data_uri(file_path: Path, mime_type: str, api_key: str) -> str:
    data = file_path.read_bytes()
    headers = {"Authorization": f"Key {api_key.strip()}", "Content-Type": "application/json"}
    try:
        init_resp = requests.post(
            "https://rest.alpha.fal.ai/storage/upload/initiate?storage_type=fal-cdn-v3",
            json={"content_type": mime_type, "file_name": file_path.name},
            headers=headers,
            timeout=20,
        )
        if init_resp.status_code == 200:
            info = init_resp.json()
            if info.get("upload_url") and info.get("file_url"):
                put_r = requests.put(info["upload_url"], data=data, headers={"Content-Type": mime_type}, timeout=60)
                if put_r.status_code in (200, 201):
                    return info["file_url"]
    except Exception:
        pass
    return f"data:{mime_type};base64,{base64.b64encode(data).decode('ascii')}"


def _extract_video_url(data: dict) -> Optional[str]:
    if not isinstance(data, dict):
        return None
    if isinstance(data.get("video"), dict) and data["video"].get("url"):
        return data["video"]["url"]
    if isinstance(data.get("video_url"), str):
        return data["video_url"]
    for v in data.values():
        if isinstance(v, dict):
            found = _extract_video_url(v)
            if found:
                return found
    return None


def generate_talking_avatar_video(
    media_path: Path,
    voice_wav: Path,
    out_mp4: Path,
    api_key: str,
    endpoint: str,
    input_mode: str = "image",
    action_prompt: str = "",
    max_duration: Optional[float] = None,
    status_cb: Optional[Callable[[str], None]] = None,
) -> Path:
    if not api_key or not api_key.strip():
        raise RuntimeError("Chưa cấu hình FAL_KEY.")

    key = api_key.strip()
    ep = endpoint.strip().strip("/")

    with tempfile.TemporaryDirectory(prefix="avatar_") as tmp_str:
        work = Path(tmp_str)
        aud_mp3 = work / "voice_clip.mp3"
        eff_dur = _slice_audio_to_mp3(voice_wav, aud_mp3, max_duration=max_duration)

        if status_cb:
            status_cb("Đang tải nguyên liệu lên fal.ai Cloud GPU...")
        aud_url = _upload_to_fal_or_data_uri(aud_mp3, "audio/mpeg", key)

        if input_mode == "video":
            vid_in = work / "motion_in.mp4"
            _prepare_motion_mp4(media_path, vid_in, target_dur=eff_dur + 0.3)
            payload = {"video_url": _upload_to_fal_or_data_uri(vid_in, "video/mp4", key), "audio_url": aud_url}
        else:
            img_in = work / "portrait.jpg"
            _prepare_portrait_jpg(media_path, img_in)
            payload = {"image_url": _upload_to_fal_or_data_uri(img_in, "image/jpeg", key), "audio_url": aud_url}
            if action_prompt and action_prompt.strip():
                payload["prompt"] = action_prompt.strip()

        headers = {"Authorization": f"Key {key}", "Content-Type": "application/json"}
        sub_r = requests.post(f"https://queue.fal.run/{ep}", json=payload, headers=headers, timeout=45)
        if sub_r.status_code not in (200, 201, 202):
            raise RuntimeError(f"fal.ai từ chối yêu cầu (HTTP {sub_r.status_code}): {sub_r.text[:320]}")

        sub_data = sub_r.json()
        direct_url = _extract_video_url(sub_data)
        if direct_url:
            out_mp4.write_bytes(requests.get(direct_url, timeout=90).content)
            return out_mp4

        status_url = sub_data.get("status_url")
        response_url = sub_data.get("response_url")
        req_id = sub_data.get("request_id")
        if not status_url and req_id:
            status_url = f"https://queue.fal.run/{ep}/requests/{req_id}/status"
            response_url = f"https://queue.fal.run/{ep}/requests/{req_id}"

        start_t = time.time()
        while time.time() - start_t < 480:
            time.sleep(3.5)
            sr = requests.get(status_url, headers={"Authorization": f"Key {key}"}, timeout=25)
            if sr.status_code not in (200, 202):
                continue
            sdata = sr.json()
            state = str(sdata.get("status", "")).upper()
            if status_cb:
                status_cb(f"fal.ai GPU đang dựng video... [{state} • {int(time.time() - start_t)}s]")
            if state == "COMPLETED":
                break
            if state in ("FAILED", "ERROR", "CANCELLED"):
                raise RuntimeError(f"Render MC Ảo thất bại: {sdata}")
        else:
            raise RuntimeError("Quá thời gian chờ render trên fal.ai.")

        res_url = _extract_video_url(requests.get(response_url, headers={"Authorization": f"Key {key}"}, timeout=45).json())
        if not res_url:
            raise RuntimeError("Không tìm thấy video kết quả từ fal.ai.")
        out_mp4.write_bytes(requests.get(res_url, timeout=120).content)
        return out_mp4