#!/usr/bin/env python3
"""Runner 24/7 doc lap hoan toan cho GitHub Actions: khong phu thuoc moviepy/streamlit."""
import base64
import json
import os
import re
import tempfile
import time
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parent.parent
PENDING_DAT = ROOT / "presets" / "pending_fb_comments.dat"
SECRETS_FILES = [
    ROOT / "presets" / "BACKUP_CONFIG_DO_NOT_DELETE.dat",
    ROOT / "presets" / "runtime_secrets.dat",
]
GRAPH_BASE = "https://graph.facebook.com/v21.0"


def _encode_pending_dat(data: dict) -> str:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return "CMTQ1:" + base64.b64encode(raw).decode("ascii")[::-1]


def _decode_pending_dat(text: str) -> dict:
    try:
        s = str(text or "").strip()
        if s.startswith("CMTQ1:"):
            obj = json.loads(base64.b64decode(s[6:][::-1]).decode("utf-8"))
            if isinstance(obj, dict):
                return obj
    except Exception:
        pass
    return {}


def _load_vault_secrets() -> dict:
    vault = {}
    for fp in SECRETS_FILES:
        if not fp.exists():
            continue
        try:
            raw = fp.read_text(encoding="utf-8", errors="ignore").strip()
            if raw.startswith("GITCFG:"):
                obj = json.loads(base64.b64decode(raw[7:][::-1]).decode("utf-8"))
                if isinstance(obj, dict):
                    vault.update(obj)
        except Exception:
            pass
    for k in ("FB_PAGE_ID", "FB_PAGE_ACCESS_TOKEN"):
        if os.environ.get(k):
            vault[k] = os.environ[k].strip()
    return vault


def _sanitize_ea_token(raw: str) -> str:
    s = str(raw or "").strip()
    m = re.search(r"(EA[A-Za-z0-9]{20,})", s)
    return m.group(1) if m else s


def _check_reel_live(video_id: str, page_id: str, token: str) -> tuple[bool, str]:
    post_id_found = ""
    try:
        r = requests.get(
            f"{GRAPH_BASE}/{video_id}",
            params={"fields": "status,published,permalink_url,post_id", "access_token": token},
            timeout=15,
        )
        if r.status_code == 200:
            jd = r.json() or {}
            post_id_found = str(jd.get("post_id") or "").strip()
            if jd.get("published") is True:
                return True, post_id_found
            st_obj = jd.get("status") or {}
            pub_phase = st_obj.get("publishing_phase") or {}
            pub_status = str(pub_phase.get("publish_status") or "").strip().lower()
            if pub_status == "published":
                return True, post_id_found
            if pub_status in ("scheduled", "draft", "unpublished"):
                return False, post_id_found
            if str(st_obj.get("video_status") or "").strip().lower() == "ready" and str(jd.get("permalink_url") or "").strip():
                if not pub_status:
                    return True, post_id_found
    except Exception:
        pass

    if page_id:
        try:
            r_list = requests.get(
                f"{GRAPH_BASE}/{page_id}/video_reels",
                params={"fields": "id,status", "limit": 15, "access_token": token},
                timeout=15,
            )
            if r_list.status_code == 200:
                for it in (r_list.json() or {}).get("data") or []:
                    if str(it.get("id") or "") == str(video_id):
                        p_st = str(((it.get("status") or {}).get("publishing_phase") or {}).get("status") or "").lower()
                        p_pub = str(((it.get("status") or {}).get("publishing_phase") or {}).get("publish_status") or "").lower()
                        if p_pub == "published" or (p_st == "complete" and p_pub not in ("scheduled", "draft", "unpublished")):
                            return True, post_id_found
        except Exception:
            pass
    return False, post_id_found


def _post_comment_with_photo(target_id: str, page_id: str, token: str, text: str, img_b64: str) -> tuple[bool, str]:
    photo_id = ""
    if img_b64 and page_id:
        try:
            raw_jpg = base64.b64decode(img_b64)
            if len(raw_jpg) > 100:
                with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
                    tf.write(raw_jpg)
                    tmp_jpg = Path(tf.name)
                try:
                    with open(tmp_jpg, "rb") as fh:
                        r_up = requests.post(
                            f"{GRAPH_BASE}/{page_id}/photos",
                            data={"published": "false", "access_token": token},
                            files={"source": ("product.jpg", fh, "image/jpeg")},
                            timeout=25,
                        )
                    if r_up.status_code == 200:
                        photo_id = str((r_up.json() or {}).get("id") or "").strip()
                finally:
                    tmp_jpg.unlink(missing_ok=True)
        except Exception:
            pass

    payload = {"access_token": token}
    if text:
        payload["message"] = text
    if photo_id:
        payload["attachment_id"] = photo_id

    if "message" not in payload and "attachment_id" not in payload:
        return False, "Khong co noi dung binh luan hoac anh hop le"

    r_cmt = requests.post(f"{GRAPH_BASE}/{target_id}/comments", data=payload, timeout=20)
    if r_cmt.status_code == 200 and (r_cmt.json() or {}).get("id"):
        return True, f"Da dang binh luan thanh cong (id={r_cmt.json()['id']}, anh={'co' if photo_id else 'khong'})"
    return False, f"FB API {r_cmt.status_code}: {r_cmt.text[:180]}"


def main() -> int:
    if not PENDING_DAT.exists():
        print("[24/7 WATCHER] Chua co file presets/pending_fb_comments.dat. Ket thuc nhanh.")
        return 0

    queue = _decode_pending_dat(PENDING_DAT.read_text(encoding="utf-8", errors="ignore"))
    if not queue:
        print("[24/7 WATCHER] Khong co Reels nao dang cho binh luan. Ket thuc nhanh.")
        return 0

    vault = _load_vault_secrets()
    def_pid = str(vault.get("FB_PAGE_ID") or "").strip()
    def_tok = _sanitize_ea_token(vault.get("FB_PAGE_ACCESS_TOKEN") or "")

    print(f"[24/7 WATCHER] Dang kiem tra {len(queue)} Reels trong hang doi...")
    changed = False
    now = time.time()

    for vid, item in list(queue.items()):
        if (now - float(item.get("created_ts") or now)) > 31 * 86400:
            queue.pop(vid, None)
            changed = True
            continue

        pid = str(item.get("page_id") or "").strip() or def_pid
        tok = _sanitize_ea_token(item.get("access_token") or "") or def_tok
        title_lbl = item.get("title") or vid

        if not tok:
            print(f"  [CANH BAO] [{title_lbl}]: Thieu FB_PAGE_ACCESS_TOKEN")
            continue

        is_live, live_post_id = _check_reel_live(vid, pid, tok)
        if not is_live:
            print(f"  [CHO LICH] [{title_lbl}]: Chua den gio cong khai.")
            continue

        cmt_txt = str(item.get("comment_with_link") or "").strip()
        img_b64 = str(item.get("comment_image_b64") or "").strip()

        cand_ids = []
        for raw_cid in (live_post_id, vid):
            c = str(raw_cid or "").strip()
            if not c:
                continue
            if pid and "_" not in c:
                pref = f"{pid}_{c}"
                if pref not in cand_ids:
                    cand_ids.append(pref)
            if c not in cand_ids:
                cand_ids.append(c)
        ok_c, msg_c = False, "Chua co target_id hop le"
        for tid in cand_ids:
            ok_try, msg_try = _post_comment_with_photo(tid, pid, tok, cmt_txt, img_b64)
            if ok_try:
                ok_c, msg_c = True, msg_try
                break
            msg_c = msg_try

        if ok_c:
            print(f"  [THANH CONG] [{title_lbl}]: {msg_c}")
            queue.pop(vid, None)
            changed = True
        else:
            print(f"  [THU LAI SAU] [{title_lbl}]: {msg_c}")

    if changed:
        PENDING_DAT.write_text(_encode_pending_dat(queue), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
