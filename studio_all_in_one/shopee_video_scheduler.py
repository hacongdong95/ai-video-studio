from __future__ import annotations
import json, re, uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

VN_TZ = timezone(timedelta(hours=7))
ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "studio_all_in_one" / "output"
DATA_DIR = Path(__file__).resolve().parent / "shopee_jobs"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_FILE = DATA_DIR / "publish_queue.json"
META_INDEX_FILE = DATA_DIR / "video_meta_index.json"

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm"}
AUDIO_OR_TEMP_DIRS = {"bgm", "music", "tts", "audio", "voice", "voices", "tmp_audio", "trimmed_bgm"}


def now_vn() -> datetime:
    return datetime.now(VN_TZ)


def _has_real_video_stream(p: Path) -> bool:
    try:
        # Kiem tra nhanh header file: file MP3 thuong bat dau bang ID3 hoac sync frame 0xFF 0xFB/0xF3/0xF2
        with p.open("rb") as f:
            head = f.read(16)
        if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
            return False
        if b"ftyp" not in head and p.suffix.lower() == ".mp4":
            return False
        import subprocess
        try:
            import imageio_ffmpeg
            ff_exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ff_exe = "ffmpeg"
        proc = subprocess.run(
            [ff_exe, "-hide_banner", "-i", str(p)],
            capture_output=True,
            text=True,
            timeout=6,
        )
        info = (proc.stderr or "") + (proc.stdout or "")
        return "Video:" in info
    except Exception:
        return p.stat().st_size > 400_000


def is_valid_video_file(p: Path) -> bool:
    try:
        if not p.exists() or not p.is_file():
            return False
        if p.suffix.lower() not in VIDEO_EXTS:
            return False
        if p.stat().st_size < 250_000:
            return False
        parts_lower = {part.lower() for part in p.parts}
        if parts_lower & AUDIO_OR_TEMP_DIRS:
            return False
        name_low = p.name.lower()
        if any(tok in name_low for tok in ("bgm", "tts", "voice", "audio", "trimmed_", "mp3", "sound", "music")):
            return False
        return _has_real_video_stream(p)
    except Exception:
        return False



def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, type(default)) else default
    except Exception:
        return default


def _save_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_publish_items() -> list[dict[str, Any]]:
    raw = _load_json(DB_FILE, [])
    # Loc bo moi muc khong phai file video (.mp3, .wav, .m4a...)
    cleaned = [
        it for it in raw
        if Path(str(it.get("video_path", ""))).suffix.lower() in VIDEO_EXTS
    ]
    if len(cleaned) != len(raw):
        _save_json(DB_FILE, cleaned)
    return cleaned


def save_publish_items(items: list[dict[str, Any]]) -> None:
    cleaned = [
        it for it in items
        if Path(str(it.get("video_path", ""))).suffix.lower() in VIDEO_EXTS
    ]
    _save_json(DB_FILE, cleaned)


def _humanize_stem(stem: str) -> str:
    s = re.sub(r"^(remix_ai_|fb_reels_|studio_aio_|mc_ao_|thu_do_|out_|video_)+", "", stem, flags=re.IGNORECASE)
    s = re.sub(r"[_-]?\d{8,14}$", "", s)
    s = s.replace("_", " ").replace("-", " ").strip()
    return s.capitalize() if s else stem


def save_video_metadata(video_path: str | Path, title: str = "", caption: str = "", product_ref: str = "", source_tab: str = "") -> dict[str, str]:
    p = Path(str(video_path))
    if p.suffix.lower() not in VIDEO_EXTS:
        return {"title": "", "caption": "", "product_ref": "", "source_tab": ""}
    idx = _load_json(META_INDEX_FILE, {})
    prev = idx.get(p.name) or (idx.get(str(p.resolve())) if p.exists() else None) or {}
    rec = {
        "video_path": str(p),
        "file_name": p.name,
        "title": (title or prev.get("title") or _humanize_stem(p.stem)).strip(),
        "caption": (caption or prev.get("caption") or "").strip(),
        "product_ref": (product_ref or prev.get("product_ref") or "").strip(),
        "source_tab": (source_tab or prev.get("source_tab") or "").strip(),
        "updated_at": now_vn().strftime("%Y-%m-%d %H:%M:%S"),
    }
    idx[p.name] = rec
    if p.exists():
        idx[str(p.resolve())] = rec
    _save_json(META_INDEX_FILE, idx)
    return rec


def lookup_video_metadata(video_path: str | Path) -> dict[str, str]:
    p = Path(str(video_path))
    idx = _load_json(META_INDEX_FILE, {})
    found = idx.get(p.name) or (idx.get(str(p.resolve())) if p.exists() else None)
    if not found:
        for it in load_publish_items():
            if Path(str(it.get("video_path", ""))).name == p.name:
                found = {
                    "title": str(it.get("title", "")),
                    "caption": str(it.get("caption", "")),
                    "product_ref": str(it.get("product_ref", "")),
                    "source_tab": str(it.get("source_tab", "")),
                }
                break
    if found:
        return {
            "title": str(found.get("title") or _humanize_stem(p.stem)).strip(),
            "caption": str(found.get("caption") or "").strip(),
            "product_ref": str(found.get("product_ref") or "").strip(),
            "source_tab": str(found.get("source_tab") or "").strip(),
        }
    return {"title": _humanize_stem(p.stem), "caption": "", "product_ref": "", "source_tab": ""}


def add_publish_item(video_path: str, title: str, caption: str, product_ref: str = "", schedule_str: str = "", source_tab: str = "", dedupe_by_filename: bool = False) -> dict[str, Any]:
    p = Path(str(video_path))
    if p.suffix.lower() not in VIDEO_EXTS:
        return {}
    meta = save_video_metadata(p, title=title, caption=caption, product_ref=product_ref, source_tab=source_tab)
    items = load_publish_items()
    if dedupe_by_filename:
        for idx_i, existing in enumerate(items):
            if Path(str(existing.get("video_path", ""))).name == p.name:
                if meta["title"]: existing["title"] = meta["title"]
                if meta["caption"]: existing["caption"] = meta["caption"]
                if meta["product_ref"]: existing["product_ref"] = meta["product_ref"]
                if source_tab: existing["source_tab"] = source_tab
                existing["video_path"] = str(p)
                items.insert(0, items.pop(idx_i))
                save_publish_items(items)
                return existing
    item = {
        "id": uuid.uuid4().hex[:10],
        "video_path": str(p),
        "title": meta["title"] or p.stem,
        "caption": meta["caption"],
        "product_ref": meta["product_ref"],
        "source_tab": source_tab or meta["source_tab"],
        "schedule_str": (schedule_str or now_vn().strftime("%d/%m/%Y %H:%M")).strip(),
        "created_at": now_vn().strftime("%Y-%m-%d %H:%M"),
        "shopee_posted": False,
        "tiktok_posted": False,
    }
    items.insert(0, item)
    save_publish_items(items)
    return item


def auto_register_exported_video(video_path: str | Path, title: str = "", caption: str = "", product_ref: str = "", source_tab: str = "") -> dict[str, Any] | None:
    try:
        p = Path(str(video_path))
        if not is_valid_video_file(p):
            return None
        return add_publish_item(
            str(p),
            title=title,
            caption=caption,
            product_ref=product_ref,
            schedule_str=now_vn().strftime("%d/%m/%Y %H:%M"),
            source_tab=source_tab,
            dedupe_by_filename=True,
        )
    except Exception:
        return None


def sync_all_recent_outputs_to_queue(limit: int = 35) -> int:
    scan_dirs = [OUT_DIR, ROOT_DIR / "output", ROOT_DIR / "outputs", DATA_DIR / "uploaded_videos"]
    found_files: list[Path] = []
    seen_names: set[str] = set()
    for d in scan_dirs:
        if not d.exists():
            continue
        for f in d.rglob("*"):
            if is_valid_video_file(f) and f.name not in seen_names:
                seen_names.add(f.name)
                found_files.append(f)
    found_files.sort(key=lambda x: x.stat().st_mtime, reverse=True)
    recent = found_files[:limit]
    items = load_publish_items()
    existing_names = {Path(str(it.get("video_path", ""))).name for it in items}
    added = 0
    for f in reversed(recent):
        if f.name in existing_names:
            continue
        meta = lookup_video_metadata(f)
        mtime_str = datetime.fromtimestamp(f.stat().st_mtime, VN_TZ).strftime("%d/%m/%Y %H:%M")
        items.insert(0, {
            "id": uuid.uuid4().hex[:10],
            "video_path": str(f),
            "title": meta["title"] or _humanize_stem(f.stem),
            "caption": meta["caption"],
            "product_ref": meta["product_ref"],
            "source_tab": meta["source_tab"] or "Tự động đồng bộ",
            "schedule_str": mtime_str,
            "created_at": mtime_str,
            "shopee_posted": False,
            "tiktok_posted": False,
        })
        existing_names.add(f.name)
        added += 1
    if added > 0:
        save_publish_items(items)
    return added


def toggle_platform_status(item_id: str, platform: str) -> None:
    key = "shopee_posted" if platform == "shopee" else "tiktok_posted"
    items = load_publish_items()
    for it in items:
        if it.get("id") == item_id:
            it[key] = not bool(it.get(key, False))
            break
    save_publish_items(items)


def delete_publish_item(item_id: str) -> None:
    save_publish_items([it for it in load_publish_items() if it.get("id") != item_id])


def clear_all_publish_items() -> None:
    save_publish_items([])
