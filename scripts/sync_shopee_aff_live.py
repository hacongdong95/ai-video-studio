#!/usr/bin/env python3
"""Theo doi C:\shopee_aff_tool\ket_qua_link_aff.txt va tu dong day len Google Docs + GitHub moi khi co link moi."""
import base64
import hashlib
import json
import os
import sys
import time
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parent.parent
LOCAL_CFG = ROOT / "presets" / "shopee_aff_sync_local.json"
SECRETS_FILES = [
    ROOT / "presets" / "BACKUP_CONFIG_DO_NOT_DELETE.dat",
    ROOT / "presets" / "runtime_secrets.dat",
]
SOURCE_TXT = Path(r"C:\shopee_aff_tool\ket_qua_link_aff.txt")


def _load_vault() -> dict:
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
    return vault


def _load_local_cfg() -> dict:
    if LOCAL_CFG.exists():
        try:
            return json.loads(LOCAL_CFG.read_text(encoding="utf-8-sig"))
        except Exception:
            pass
    return {}


def _push_to_gdoc_webapp(webapp_url: str, secret: str, content: str) -> tuple[bool, str]:
    if not webapp_url:
        return False, "Chua cau hinh GAS_WEBAPP_URL"
    try:
        r = requests.post(
            webapp_url,
            json={"secret": secret, "content": content},
            timeout=30,
        )
        if r.status_code == 200 and "OK" in r.text:
            return True, "Da cap nhat Google Docs thanh cong!"
        return False, f"Apps Script HTTP {r.status_code}: {r.text[:160]}"
    except Exception as e:
        return False, f"Loi gui Apps Script: {e}"


def _push_to_github(content: str, vault: dict, local_cfg: dict) -> tuple[bool, str]:
    tok = str(local_cfg.get("github_token") or vault.get("GITHUB_PRESET_TOKEN") or "").strip()
    repo = str(local_cfg.get("github_repo") or vault.get("GITHUB_PRESET_REPO") or "hacongdong95/ai-video-studio").strip()
    branch = str(local_cfg.get("github_branch") or vault.get("GITHUB_PRESET_BRANCH") or "main").strip()
    if not tok:
        return False, "Chua co GITHUB_PRESET_TOKEN (bo qua push GitHub)"

    api_url = f"https://api.github.com/repos/{repo}/contents/presets/shopee_aff_links_live.txt"
    headers = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"}
    sha = None
    try:
        r_get = requests.get(api_url, headers=headers, params={"ref": branch}, timeout=15)
        if r_get.status_code == 200:
            sha = (r_get.json() or {}).get("sha")
    except Exception:
        pass

    payload = {
        "message": "Auto-sync live Shopee affiliate links from PC [skip ci]",
        "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha
    try:
        r_put = requests.put(api_url, headers=headers, json=payload, timeout=20)
        if r_put.status_code in (200, 201):
            return True, "Da dong bo len GitHub (presets/shopee_aff_links_live.txt)!"
        return False, f"GitHub API {r_put.status_code}: {r_put.text[:140]}"
    except Exception as e:
        return False, f"Loi mang GitHub: {e}"


def main():
    local_cfg = _load_local_cfg()
    vault = _load_vault()
    webapp_url = str(local_cfg.get("gas_webapp_url") or os.environ.get("GAS_WEBAPP_URL") or "").strip()
    secret = str(local_cfg.get("gas_secret") or "su_do_sync_2026").strip()

    print("=== DONG BO TU DONG LINK AFF SHOPEE ===")
    print(f"File nguon : {SOURCE_TXT}")
    if webapp_url.endswith("/dev"):
        print("[CANH BAO] Ban dang dan link duoi /dev (Thu nghiem)! Hay Trien khai moi -> Ung dung web -> Bat ky ai de lay link duoi /exec.")
    print(f"Google Docs: {'DA KET NOI' if webapp_url else 'CHUA DAN GAS_WEBAPP_URL'}")
    print("Dang theo doi thay doi moi 5 giay... (Bam Ctrl+C de dung)\n")

    last_hash = ""
    while True:
        try:
            if SOURCE_TXT.exists():
                raw_bytes = SOURCE_TXT.read_bytes()
                cur_hash = hashlib.sha256(raw_bytes).hexdigest()
                if cur_hash != last_hash and raw_bytes.strip():
                    text = raw_bytes.decode("utf-8-sig", errors="replace").strip()
                    line_cnt = len([ln for ln in text.splitlines() if ln.strip()])
                    ts = time.strftime("%H:%M:%S")
                    print(f"[{ts}] Phat hien cap nhat moi ({line_cnt} dong) -> dang dong bo...")

                    if webapp_url:
                        ok_g, msg_g = _push_to_gdoc_webapp(webapp_url, secret, text)
                        print(f"   -> Google Docs: {'OK' if ok_g else 'LOI'} | {msg_g}")

                    ok_gh, msg_gh = _push_to_github(text, vault, local_cfg)
                    print(f"   -> GitHub Live: {'OK' if ok_gh else 'INFO'} | {msg_gh}")
                    last_hash = cur_hash
            else:
                if last_hash != "__MISSING__":
                    print(f"[CANH BAO] Chua thay file {SOURCE_TXT}, dang cho file duoc tao...")
                    last_hash = "__MISSING__"
        except KeyboardInterrupt:
            print("\nDa dung dong bo.")
            break
        except Exception as e:
            print(f"[LOI] {e}")
        time.sleep(5)


if __name__ == "__main__":
    main()
