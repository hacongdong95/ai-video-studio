import json
import os
import threading
import time
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
JOBS_ROOT = ROOT_DIR / "outputs" / "tab8_jobs"
LATEST_PTR = JOBS_ROOT / "latest_job.json"

JOB_LOCK = threading.Lock()
STATE_LOCK = threading.Lock()
ACTIVE_JOBS: set[str] = set()

def _ensure_dir() -> None:
    JOBS_ROOT.mkdir(parents=True, exist_ok=True)

def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    raw = json.dumps(payload, ensure_ascii=False, indent=2)
    for _ in range(5):
        try:
            tmp.write_text(raw, encoding="utf-8")
            os.replace(str(tmp), str(target))
            return
        except PermissionError:
            time.sleep(0.05)
    target.write_text(raw, encoding="utf-8")

def _safe_read_json(target: Path) -> dict[str, Any] | None:
    if not target.exists():
        return None
    for _ in range(3):
        try:
            return json.loads(target.read_text(encoding="utf-8"))
        except Exception:
            time.sleep(0.04)
    return None

def job_dir(job_id: str) -> Path:
    return JOBS_ROOT / str(job_id)

def status_path(job_id: str) -> Path:
    return job_dir(job_id) / "status.json"

def write_job(job_id: str, data: dict[str, Any], set_latest: bool = False) -> None:
    _ensure_dir()
    data["updated_ts"] = time.time()
    with STATE_LOCK:
        _atomic_write_json(status_path(job_id), data)
        if set_latest:
            _atomic_write_json(LATEST_PTR, {"job_id": job_id, "updated_ts": data["updated_ts"]})

def read_job(job_id: str) -> dict[str, Any] | None:
    data = _safe_read_json(status_path(job_id))
    if not data:
        return None
    if data.get("status") in ("queued", "running") and job_id not in ACTIVE_JOBS:
        age = time.time() - float(data.get("updated_ts") or 0)
        if age > 300:
            data["status"] = "error"
            data["stage"] = "Tiến trình bị gián đoạn do server khởi động lại."
            data["error_msg"] = "Máy chủ vừa khởi động lại hoặc ngủ đông khi job đang chạy. Hãy bấm chạy lại."
            write_job(job_id, data)
    return data

def read_latest_job() -> dict[str, Any] | None:
    ptr = _safe_read_json(LATEST_PTR)
    if not ptr or not ptr.get("job_id"):
        return None
    return read_job(str(ptr["job_id"]))

def clear_latest_job() -> None:
    with STATE_LOCK:
        try:
            LATEST_PTR.unlink(missing_ok=True)
        except Exception:
            pass

def mark_active(job_id: str) -> None:
    with STATE_LOCK:
        ACTIVE_JOBS.add(job_id)

def unmark_active(job_id: str) -> None:
    with STATE_LOCK:
        ACTIVE_JOBS.discard(job_id)
