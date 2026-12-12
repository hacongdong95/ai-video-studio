#!/usr/bin/env python3
"""Runner 24/7 cho GitHub Actions: kiem tra Reels hen lich da len song va tu ban binh luan kem link + anh."""
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if "streamlit" not in sys.modules:
    try:
        import streamlit  # noqa: F401
    except ImportError:
        _st_stub = types.ModuleType("streamlit")
        _st_stub.secrets = {}
        _st_stub.session_state = {}
        _st_stub.cache_data = lambda *a, **kw: (lambda fn: fn)
        _st_stub.cache_resource = lambda *a, **kw: (lambda fn: fn)
        sys.modules["streamlit"] = _st_stub

from studio_all_in_one.fb_reels_publisher import (
    check_and_flush_published_drafts,
    load_pending_draft_comments,
)


def main() -> int:
    pending = load_pending_draft_comments()
    if not pending:
        print("[24/7 WATCHER] Khong co Reels nao dang cho binh luan. Ket thuc nhanh.")
        return 0

    print(f"[24/7 WATCHER] Dang kiem tra {len(pending)} Reels trong hang doi...")
    logs = check_and_flush_published_drafts()
    if not logs:
        print("[24/7 WATCHER] Cac Reels trong hang doi chua den gio len song. Se kiem tra lai sau 5 phut.")
    else:
        for line in logs:
            print(" ", line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
