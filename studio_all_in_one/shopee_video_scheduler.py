from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

VN_TZ = timezone(timedelta(hours=7))
DATA_DIR = Path(__file__).resolve().parent / "shopee_jobs"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_FILE = DATA_DIR / "publish_queue.json"


def now_vn() -> datetime:
    return datetime.now(VN_TZ)


def load_publish_items() -> list[dict[str, Any]]:
    if not DB_FILE.exists():
        return []
    try:
        data = json.loads(DB_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_publish_items(items: list[dict[str, Any]]) -> None:
    DB_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def add_publish_item(
    video_path: str,
    title: str,
    caption: str,
    product_ref: str = "",
    schedule_str: str = "",
) -> dict[str, Any]:
    items = load_publish_items()
    item = {
        "id": uuid.uuid4().hex[:10],
        "video_path": str(video_path),
        "title": title.strip(),
        "caption": caption.strip(),
        "product_ref": product_ref.strip(),
        "schedule_str": schedule_str.strip(),
        "created_at": now_vn().strftime("%Y-%m-%d %H:%M"),
        "shopee_posted": False,
        "tiktok_posted": False,
    }
    items.insert(0, item)
    save_publish_items(items)
    return item


def toggle_platform_status(item_id: str, platform: str) -> None:
    key = "shopee_posted" if platform == "shopee" else "tiktok_posted"
    items = load_publish_items()
    for it in items:
        if it.get("id") == item_id:
            it[key] = not bool(it.get(key, False))
            break
    save_publish_items(items)


def delete_publish_item(item_id: str) -> None:
    items = [it for it in load_publish_items() if it.get("id") != item_id]
    save_publish_items(items)
