import base64
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable, Optional

import requests
from PIL import Image

from .config import FFMPEG

HTTP_HEADERS = {"User-Agent": "StudioClient/1.0"}


def _probe_duration_sec(audio_path: Path) -> float:
    cmd = [FFMPEG, "-i", str(audio_path)]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr or "")
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return 8.0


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
    full_dur = _probe_duration_sec(voice_wav)
    cmd = [FFMPEG, "-y", "-v", "error", "-i", str(voice_wav)]
    if max_duration is not None and max_duration > 0:
        cmd += ["-t", f"{max_duration:.2f}"]
    cmd += ["-ar", "44100", "-ac", "1", "-b:a", "128k", str(out_mp3)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out_mp3.exists():
        raise RuntimeError(f"FFmpeg cắt audio cho MC Ảo lỗi: {res.stderr[-260:]}")
    return min(full_dur, float(max_duration)) if (max_duration is not None and max_duration > 0) else full_dur


# =====================================================================
# PHƯƠNG ÁN 1: GOOGLE COLAB / KAGGLE GPU MIỄN PHÍ 100% (ASYNC JOB QUEUE)
# =====================================================================
def check_colab_server(colab_url: str) -> tuple[bool, str]:
    base = (colab_url or "").strip().rstrip("/")
    if not base.startswith("http"):
        return False, "Đường link Colab phải bắt đầu bằng https://"
    try:
        r = requests.get(f"{base}/health", headers=HTTP_HEADERS, timeout=12)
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
        raise RuntimeError("Chưa nhập đường link Google Colab GPU hợp lệ.")

    supports_async = False
    try:
        hr = requests.get(f"{base}/health", headers=HTTP_HEADERS, timeout=12)
        if hr.status_code == 200:
            supports_async = bool(hr.json().get("async_jobs", False))
    except Exception:
        pass

    with tempfile.TemporaryDirectory(prefix="colab_av_") as tmp_str:
        work = Path(tmp_str)
        img_jpg = work / "portrait.jpg"
        aud_mp3 = work / "voice_clip.mp3"
        _prepare_portrait_jpg(media_path, img_jpg, max_side=768)
        eff_dur = _slice_audio_to_mp3(voice_wav, aud_mp3, max_duration=max_duration)

        form_data = {
            "pose_style": pose_style,
            "steps": str(steps),
            "width": "512",
            "height": "512",
        }

        if not supports_async:
            if status_cb:
                status_cb(f"Đang gửi ảnh & {eff_dur:.1f}s giọng nói sang Colab GPU...")
            with open(img_jpg, "rb") as f_img, open(aud_mp3, "rb") as f_aud:
                resp = requests.post(
                    f"{base}/generate",
                    headers=HTTP_HEADERS,
                    files={
                        "image": ("portrait.jpg", f_img, "image/jpeg"),
                        "audio": ("voice.mp3", f_aud, "audio/mpeg"),
                    },
                    data=form_data,
                    timeout=600,
                )
            if resp.status_code != 200 or len(resp.content) < 5000:
                raise RuntimeError(f"Colab GPU báo lỗi (HTTP {resp.status_code}): {resp.text[:350]}")
            out_mp4.write_bytes(resp.content)
            return out_mp4

        if status_cb:
            status_cb(f"Đang gửi ảnh & {eff_dur:.1f}s giọng đọc vào hàng đợi GPU Colab...")

        with open(img_jpg, "rb") as f_img, open(aud_mp3, "rb") as f_aud:
            sub = requests.post(
                f"{base}/jobs",
                headers=HTTP_HEADERS,
                files={
                    "image": ("portrait.jpg", f_img, "image/jpeg"),
                    "audio": ("voice.mp3", f_aud, "audio/mpeg"),
                },
                data=form_data,
                timeout=60,
            )
        if sub.status_code not in (200, 201, 202):
            raise RuntimeError(f"Không gửi được lệnh sang Colab (HTTP {sub.status_code}): {sub.text[:300]}")

        job_id = sub.json().get("job_id")
        if not job_id:
            raise RuntimeError(f"Colab không trả về job_id: {sub.text[:250]}")

        start_t = time.time()
        net_errors = 0
        while time.time() - start_t < 600:
            time.sleep(3.5)
            try:
                sr = requests.get(f"{base}/jobs/{job_id}", headers=HTTP_HEADERS, timeout=20)
                if sr.status_code in (502, 503, 504):
                    net_errors += 1
                    if net_errors >= 6:
                        raise RuntimeError(f"Đường hầm Colab bị gián đoạn liên tiếp (HTTP {sr.status_code}).")
                    continue
                if sr.status_code != 200:
                    raise RuntimeError(f"Colab trả lỗi khi kiểm tra tiến độ (HTTP {sr.status_code}): {sr.text[:250]}")

                net_errors = 0
                st_data = sr.json()
                state = st_data.get("status", "")
                elapsed = st_data.get("elapsed", int(time.time() - start_t))
                stage = st_data.get("stage", "Đang dựng MC Ảo trên GPU...")
                tail = st_data.get("log_tail", "")

                if status_cb:
                    extra = f" | {tail}" if tail else ""
                    status_cb(f"{stage} ({elapsed}s){extra}")

                if state == "done":
                    break
                if state == "error":
                    raise RuntimeError(st_data.get("detail") or "EchoMimic V2 báo lỗi trên Colab.")
            except RuntimeError:
                raise
            except Exception as e:
                net_errors += 1
                if net_errors >= 6:
                    raise RuntimeError(f"Mất kết nối tới đường hầm Colab ({e})")
        else:
            raise RuntimeError("Quá thời gian chờ GPU Colab (10 phút). Hãy thử câu thoại ngắn hơn (3–6 giây).")

        if status_cb:
            status_cb("GPU đã dựng xong! Đang tải video MC Ảo về ghép phụ đề & nhạc nền...")

        dl = requests.get(f"{base}/jobs/{job_id}/result", headers=HTTP_HEADERS, timeout=120)
        if dl.status_code != 200 or len(dl.content) < 5000:
            raise RuntimeError(f"Không tải được video kết quả từ Colab (HTTP {dl.status_code}).")
        out_mp4.write_bytes(dl.content)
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