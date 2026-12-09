import os
import json
import urllib.request
from pathlib import Path

DEFAULT_WEBHOOK = "https://script.google.com/macros/s/AKfycby2t4WoiNRebdj4jVReX-3dNOIR_q9PIpD732Z7CT2HpuRW_wOLRwrfWMtY_rv53rc2/exec"


def get_webhook_url() -> str:
    env_u = os.environ.get("GSHEET_WEBHOOK_URL", "").strip()
    if env_u:
        return env_u
    try:
        import streamlit as st
        if "GSHEET_WEBHOOK_URL" in st.secrets and str(st.secrets["GSHEET_WEBHOOK_URL"]).strip():
            return str(st.secrets["GSHEET_WEBHOOK_URL"]).strip()
    except Exception:
        pass
    mf = Path("studio_all_in_one/sheets_sync_bundle/sheets_manifest.json")
    if mf.exists():
        try:
            u = json.loads(mf.read_text(encoding="utf-8")).get("apps_script_webhook_url", "").strip()
            if u:
                return u
        except Exception:
            pass
    return DEFAULT_WEBHOOK


def append_video_row_to_gsheet(
    video_file: str = "",
    title: str = "",
    caption: str = "",
    product_ref: str = "",
    product_link: str = "",
    price: str = "",
    script: str = "",
    status: str = "Đã lưu thành quả",
) -> tuple[bool, str]:
    url = get_webhook_url()
    if not url:
        return False, "Chưa có URL Apps Script"
    payload = {
        "product_ref": str(product_ref or ""),
        "product_link": str(product_link or ""),
        "price": str(price or ""),
        "title": str(title or ""),
        "script": str(script or ""),
        "caption": str(caption or ""),
        "video_file": Path(str(video_file)).name if video_file else "",
        "status": str(status or "Đã lưu thành quả"),
    }
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            return True, body
    except Exception as e:
        return False, str(e)
