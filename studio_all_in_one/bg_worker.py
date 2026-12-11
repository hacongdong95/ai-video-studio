import streamlit as st
import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from studio_all_in_one.video_remix_aio import (
    extract_combined_audio_mp3,
    remix_videos_auto,
    transcribe_and_rewrite_subs,
)

_JOBS_DIR = Path(tempfile.gettempdir()) / "ai_video_studio_bg_jobs"
_JOBS_DIR.mkdir(parents=True, exist_ok=True)
_LOCK = threading.Lock()
_RENDER_SEM = threading.Semaphore(1)  # Xep hang 1 video/lan de tranh tran 1GB RAM tren Streamlit Cloud
_JOB_TTL_SEC = 3 * 3600  # Tu dong xoa job cu sau 3 gio


@dataclass
class RemixBgJob:
    job_id: str
    title: str
    created_at: str
    created_ts: float
    status: str = "queued"  # queued | running | done | error
    progress_pct: int = 5
    stage: str = "Đang chờ tới lượt trong hàng đợi..."
    error: str = ""
    out_mp4: Optional[Path] = None
    work_dir: Optional[Path] = None
    ai_caption: str = ""
    ai_subs: list[str] = field(default_factory=list)
    ai_source: str = ""


_JOBS: dict[str, RemixBgJob] = {}


def _cleanup_old_jobs_unlocked() -> None:
    now = time.time()
    expired = [jid for jid, j in _JOBS.items() if (now - j.created_ts) > _JOB_TTL_SEC and j.status in ("done", "error")]
    for jid in expired:
        job = _JOBS.pop(jid, None)
        if job and job.work_dir and job.work_dir.exists():
            shutil.rmtree(job.work_dir, ignore_errors=True)


def list_bg_jobs() -> list[RemixBgJob]:
    with _LOCK:
        _cleanup_old_jobs_unlocked()
        return sorted(_JOBS.values(), key=lambda j: j.created_ts, reverse=True)


def get_bg_job(job_id: str) -> Optional[RemixBgJob]:
    with _LOCK:
        return _JOBS.get(job_id)


def delete_bg_job(job_id: str) -> None:
    with _LOCK:
        job = _JOBS.pop(job_id, None)
        if job and job.status != "running" and job.work_dir and job.work_dir.exists():
            shutil.rmtree(job.work_dir, ignore_errors=True)


def _update_job(job_id: str, **kwargs: Any) -> None:
    with _LOCK:
        j = _JOBS.get(job_id)
        if j is not None:
            for k, v in kwargs.items():
                setattr(j, k, v)


def _worker_entry(
    job_id: str,
    src_paths: list[Path],
    bgm_path: Optional[Path],
    params: dict[str, Any],
) -> None:
    try:
        _update_job(job_id, status="queued", progress_pct=8, stage="Đang xếp hàng trên server (an toàn khi thoát tab)...")
        with _RENDER_SEM:
            _update_job(job_id, status="running", progress_pct=15, stage="Đang chuẩn bị kịch bản & lời thoại...")
            subs_to_use: list[str] = list(params.get("new_subs") or [])

            # Neu chay che do tu dong viet sub bang AI trong luong nen
            if params.get("auto_ai_rewrite"):
                _update_job(job_id, progress_pct=22, stage="Đang tách âm thanh & gọi Gemini viết lại sub...")
                work_dir = Path(params["work_dir"])
                aud_mp3 = extract_combined_audio_mp3(src_paths, work_dir / "extracted_audio.mp3", max_sec=90)
                ai_res = transcribe_and_rewrite_subs(
                    audio_mp3=aud_mp3,
                    gemini_api_key=str(params.get("gemini_api_key") or ""),
                    rewrite_style=str(params.get("rewrite_style") or "Trẻ trung, bắt trend TikTok/Reels"),
                    num_segments=int(params.get("num_segments") or 4),
                    extra_note=str(params.get("extra_note") or ""),
                    similarity_pct=int(params.get("similarity_pct") or 60),
                    previous_subs=params.get("previous_subs") or [],
                    channel_slogan=str(params.get("channel_slogan") or ""),
                )
                subs_to_use = list(ai_res.get("subs") or subs_to_use)
                _update_job(
                    job_id,
                    ai_caption=str(ai_res.get("caption") or ""),
                    ai_subs=subs_to_use,
                    ai_source=str(ai_res.get("source") or ""),
                )

            _update_job(job_id, progress_pct=42, stage="Đang tạo giọng đọc TTS & dựng hình 30fps (có thể thoát tab)...")
            out_mp4 = Path(params["out_mp4"])
            remix_videos_auto(
                video_paths=src_paths,
                new_subs=subs_to_use,
                out_mp4=out_mp4,
                target_duration_sec=float(params.get("target_duration_sec", 18.0)),
                num_segments=int(params.get("num_segments", 4)),
                shuffle_mode=params.get("shuffle_mode"),
                use_scene_detect=bool(params.get("use_scene_detect", True)),
                mirror_flip=bool(params.get("mirror_flip", False)),
                auto_grade=True,
                color_preset=str(params.get("color_preset", "Ngẫu nhiên tự nhiên")),
                zoom_effect=bool(params.get("zoom_effect", True)),
                reframe_mode=str(params.get("reframe_mode", "crop")),
                transition_mode=str(params.get("transition_mode", "Tự động xen kẽ")),
                fade_sec=float(params.get("fade_sec", 0.25)),
                cover_old_sub=bool(params.get("cover_old_sub", False)),
                old_sub_band=tuple(params.get("old_sub_band", (72, 88))),
                hook_title=str(params.get("hook_title", "")),
                burn_sub=bool(params.get("burn_sub", True)),
                enable_tts=bool(params.get("enable_tts", True)),
                voice_label=str(params.get("voice_label", "🇻🇳 Hoài My – Nữ miền Nam (Tự nhiên)")),
                speed_pct=int(params.get("speed_pct", 0)),
                pitch_hz=int(params.get("pitch_hz", 0)),
                sub_cfg=params.get("sub_cfg"),
                wm_cfg=params.get("wm_cfg"),
                bgm_path=bgm_path,
                bgm_volume=float(params.get("bgm_volume", 0.14)),
                out_size=tuple(params.get("out_size", (720, 1280))),
                sharpen=bool(params.get("sharpen", True)),
            )

            if not out_mp4.exists() or out_mp4.stat().st_size < 1000:
                raise RuntimeError("Không tạo được file MP4 đầu ra hợp lệ.")
            try:
                from studio_all_in_one.gdrive_sync import rename_video_by_product_name as _bg_rn
                out_mp4 = _bg_rn(out_mp4, {
                    "script_or_sub": "\n".join(subs_to_use) if isinstance(subs_to_use, list) else str(subs_to_use or ""),
                    "existing_title": str(params.get("hook_title") or ""),
                    "existing_caption": str(params.get("custom_caption") or ""),
                })
            except Exception:
                pass

            _update_job(
                job_id,
                status="done",
                progress_pct=100,
                stage="Hoàn tất! Sẵn sàng tải về.",
                out_mp4=out_mp4,
            )
    except Exception as exc:
        _update_job(
            job_id,
            status="error",
            progress_pct=100,
            stage="Lỗi khi xử lý ngầm",
            error=str(exc),
        )


def submit_remix_bg_job(
    uploaded_files: list[tuple[str, bytes]],
    bgm_file: Optional[tuple[str, bytes]],
    title: str,
    params: dict[str, Any],
) -> RemixBgJob:
    """Copy du lieu vao thu muc rieng cua job va khoi chay luong nen doc lap voi WebSocket."""
    if not uploaded_files:
        raise ValueError("Vui lòng tải lên ít nhất 1 video gốc trước khi chạy.")

    job_id = uuid.uuid4().hex[:8]
    work_dir = _JOBS_DIR / f"job_{job_id}"
    work_dir.mkdir(parents=True, exist_ok=True)

    src_paths: list[Path] = []
    for idx, (fname, raw_bytes) in enumerate(uploaded_files):
        ext = Path(fname or f"in_{idx}.mp4").suffix or ".mp4"
        dst = work_dir / f"src_{idx}{ext}"
        dst.write_bytes(raw_bytes)
        src_paths.append(dst)

    bgm_path: Optional[Path] = None
    if bgm_file is not None and bgm_file[1]:
        b_ext = Path(bgm_file[0] or "bgm.mp3").suffix or ".mp3"
        bgm_path = work_dir / f"bgm_custom{b_ext}"
        bgm_path.write_bytes(bgm_file[1])
    elif params.get("existing_bgm_path"):
        cand = Path(str(params["existing_bgm_path"]))
        if cand.exists():
            bgm_path = work_dir / f"bgm_lib{cand.suffix}"
            shutil.copy2(cand, bgm_path)

    out_mp4 = work_dir / f"remix_{job_id}.mp4"
    job_params = dict(params)
    job_params["work_dir"] = str(work_dir)
    job_params["out_mp4"] = str(out_mp4)

    job = RemixBgJob(
        job_id=job_id,
        title=(title or f"Video #{job_id}").strip()[:50],
        created_at=datetime.now().strftime("%H:%M:%S"),
        created_ts=time.time(),
        work_dir=work_dir,
    )

    with _LOCK:
        _cleanup_old_jobs_unlocked()
        _JOBS[job_id] = job

    t = threading.Thread(
        target=_worker_entry,
        args=(job_id, src_paths, bgm_path, job_params),
        name=f"remix-bg-{job_id}",
        daemon=True,
    )
    t.start()
    return job


def run_with_smooth_progress(fn, *args, label: str = "Đang xử lý...", est_sec: float = 25.0, **kwargs):
    """Chay tac vu nen voi thanh tien trinh nhich tung 1% (0% -> 99%), tuyet doi khong dung o 96%."""
    import concurrent.futures
    import time

    _t0 = time.time()
    _est = max(3.0, float(est_sec or 15.0))
    _box = st.empty()

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as _ex:
        _fut = _ex.submit(fn, *args, **kwargs)
        _last_pct = 0
        while not _fut.done():
            _el = max(0.0, time.time() - _t0)
            if _el <= _est * 0.80:
                _pct = int((_el / (_est * 0.80)) * 84)
            else:
                # Tu 84% -> 99%: tiem can mem, nhich tung 1% theo thoi gian thuc, khong bao gio dung o 96%
                _over = (_el - _est * 0.80) / max(6.0, _est * 1.1)
                _pct = 84 + int(15 * (1.0 - (1.0 / (1.0 + _over))))
            _pct = max(_last_pct, min(99, _pct))
            _last_pct = _pct

            _rem = max(1, int(round((_est * (100 - _pct)) / max(10, _pct)))) if _pct < 95 else max(1, int(round((100 - _pct) * 1.2)))
            _mm, _ss = divmod(_rem, 60)
            _eta = f"{_mm:02d}:{_ss:02d}"
            _sub_note = " (đang hoàn tất xuất file...)" if _pct >= 92 else ""

            with _box.container():
                st.markdown(f"⚙️ **{label}** — **{_pct}%** *(Còn khoảng `{_eta}`{_sub_note})*")
                st.progress(_pct / 100.0)
            time.sleep(0.25)

        _res = _fut.result()

    with _box.container():
        st.markdown(f"✅ **{label}** — **100%** *(Hoàn tất!)*")
        st.progress(1.0)
    time.sleep(0.25)
    _box.empty()
    return _res
    result_box: dict = {"done": False, "val": None, "err": None}

    def _runner():
        try:
            result_box["val"] = fn(*args, **kwargs)
        except Exception as exc:
            result_box["err"] = exc
        finally:
            result_box["done"] = True

    t = threading.Thread(target=_runner, daemon=True)
    t.start()

    box = st.empty()
    start_ts = time.time()
    disp_pct = 2
    est = max(6.0, float(est_sec or 25.0))

    _t0_bg = time.time()
    while not result_box["done"]:
        elapsed = time.time() - start_ts
        _el = max(0.0, time.time() - _t0_bg)
        _est = max(2.0, float(est_sec or 12.0))
        if _el <= _est * 0.85:
            target = (_el / (_est * 0.85)) * 0.88
        else:
            _extra = (_el - _est * 0.85) / max(4.0, _est * 0.9)
            target = min(0.99, 0.88 + 0.11 * (1.0 - (1.0 / (1.0 + _extra))))
        if disp_pct < target:
            step = 2 if (target - disp_pct) >= 4 else 1
            _el = max(0.0, time.time() - _t0_bg)
            _est = max(2.0, float(est_sec or 12.0))
            if _el <= _est * 0.85:
                disp_pct = int((_el / (_est * 0.85)) * 88)
            else:
                _extra = (_el - _est * 0.85) / max(4.0, _est * 0.9)
                disp_pct = min(99, 88 + int(11 * (1.0 - (1.0 / (1.0 + _extra)))))
        elif disp_pct < 96:
            disp_pct += 1

        rem = max(2, int(round(max(2.0, est - elapsed))))
        with box.container(border=True):
            st.markdown(f"⚙️ **{label}** — **{disp_pct}%** *(Còn khoảng `{rem // 60:02d}:{rem % 60:02d}`)*")
            st.progress(disp_pct / 100.0)
        time.sleep(0.32)

    if result_box["err"] is not None:
        box.empty()
        raise result_box["err"]

    with box.container(border=True):
        st.markdown(f"✅ **{label}** — **100%** *(Hoàn tất)*")
        st.progress(1.0)
    time.sleep(0.25)
    box.empty()
    return result_box["val"]
