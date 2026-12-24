import re
from pathlib import Path

import requests

BGM_DIR = Path(__file__).resolve().parent / "bgm"
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".ogg"}

BGM_MOOD_PRESETS = {
    "Lofi chill – Skincare / Gia dụng / Decor": "lofi chill background",
    "Upbeat funk – Unboxing / Chốt đơn nhanh": "upbeat happy pop loop",
    "Cafe acoustic – Vlog / Đời thường": "acoustic guitar chill loop",
    "Cute ukulele – Đồ ăn / Phụ kiện xinh": "cute ukulele happy",
    "Tech electronic – Công nghệ / Chuyển cảnh": "minimal electronic beat",
}


def list_local_bgm() -> list[Path]:
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    return sorted(
        [p for p in BGM_DIR.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS],
        key=lambda x: x.name.lower(),
    )


def search_freesound_cc0(query: str, api_key: str, limit: int = 8) -> list[dict]:
    key = (api_key or "").strip()
    if not key:
        raise ValueError("Chưa cấu hình FREESOUND_API_KEY (thêm trong trang 9 Admin Cau Hinh).")
    r = requests.get(
        "https://freesound.org/apiv2/search/text/",
        params={
            "query": (query or "lofi chill").strip(),
            "filter": 'license:"Creative Commons 0" duration:[12 TO 240]',
            "fields": "id,name,duration,previews,username",
            "page_size": max(1, min(15, int(limit))),
            "token": key,
        },
        timeout=20,
    )
    r.raise_for_status()
    out: list[dict] = []
    for item in r.json().get("results", []):
        previews = item.get("previews") or {}
        mp3_url = previews.get("preview-hq-mp3") or previews.get("preview-lq-mp3")
        if mp3_url:
            out.append({
                "id": item.get("id"),
                "name": str(item.get("name") or f"track_{item.get('id')}").strip(),
                "author": str(item.get("username") or "").strip(),
                "duration": round(float(item.get("duration") or 0), 1),
                "url": mp3_url,
            })
    return out


def download_bgm_bytes(mp3_url: str) -> bytes:
    r = requests.get(mp3_url, timeout=35)
    r.raise_for_status()
    return r.content


def save_bgm_to_library(mp3_bytes: bytes, raw_name: str) -> Path:
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^a-zA-Z0-9_\-]+", "_", Path(raw_name).stem).strip("_") or "bgm_track"
    dst = BGM_DIR / f"{stem[:50]}.mp3"
    dst.write_bytes(mp3_bytes)
    return dst

# === UNIFIED_BGM_DROPS_SYNC_START ===
_orig_list_local_bgm_sync = list_local_bgm if "list_local_bgm" in globals() else None

def list_local_bgm() -> list[Path]:
    """Chi lay kho nhac chinh trong studio_all_in_one/bgm (va bgm/), KHONG tron assets/bgm_drops neu kho chinh da co bai."""
    exts = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
    base_root = Path(__file__).resolve().parent.parent
    primary_dirs = [base_root / "studio_all_in_one" / "bgm", base_root / "bgm"]
    found: list[Path] = []
    seen: set[str] = set()
    for d in primary_dirs:
        if d.exists() and d.is_dir():
            for f in sorted(d.iterdir()):
                if f.is_file() and f.suffix.lower() in exts and f.name.lower() not in seen:
                    seen.add(f.name.lower())
                    found.append(f)
    if found:
        return found
    fb = base_root / "assets" / "bgm_drops"
    if fb.exists() and fb.is_dir():
        return [f for f in sorted(fb.iterdir()) if f.is_file() and f.suffix.lower() in exts]
    return []
# === UNIFIED_BGM_DROPS_SYNC_END ===
