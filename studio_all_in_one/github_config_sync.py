import base64
import json
import os
import urllib.request
from pathlib import Path

CFG_REPO_PATH = "config/cloud_persistent_settings.dat"
_PATTERNS = [
    ".env",
    "studio_all_in_one/*.json",
    "config/*.json",
    "data/*.json",
    "*config*.json",
    "*token*.json",
    "*settings*.json",
    "*fanpage*.json",
]

def _encode_payload(raw_bytes: bytes) -> str:
    b64 = base64.b64encode(raw_bytes).decode("ascii")
    return "CFGv1:" + b64[::-1]

def _decode_payload(text: str) -> bytes:
    s = text.strip()
    if s.startswith("CFGv1:"):
        return base64.b64decode(s[6:][::-1])
    return b"{}"

def collect_and_pack_local_configs() -> str:
    bundle = {}
    for pat in _PATTERNS:
        for p in Path(".").glob(pat):
            if p.is_file() and p.name != "credentials.json" and "client_secret" not in p.name:
                bundle[p.as_posix()] = base64.b64encode(p.read_bytes()).decode("ascii")
    return _encode_payload(json.dumps(bundle, ensure_ascii=False).encode("utf-8"))

def save_local_snapshot_file():
    out = Path(CFG_REPO_PATH)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(collect_and_pack_local_configs(), encoding="utf-8")
    return str(out)

def restore_configs_from_local_repo_file(force: bool = False) -> int:
    src = Path(CFG_REPO_PATH)
    if not src.exists():
        return 0
    try:
        bundle = json.loads(_decode_payload(src.read_text(encoding="utf-8")).decode("utf-8"))
    except Exception:
        return 0
    restored = 0
    for rel_p, b64_data in bundle.items():
        dest = Path(rel_p)
        if dest.exists() and not force:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(base64.b64decode(b64_data))
        restored += 1
    if Path(".env").exists():
        for ln in Path(".env").read_text(encoding="utf-8", errors="ignore").splitlines():
            if "=" in ln and not ln.strip().startswith("#"):
                k, v = ln.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k and v and not os.environ.get(k):
                    os.environ[k] = v
    return restored

def push_configs_to_github_api(github_token: str, repo: str = "hacongdong95/ai-video-studio", branch: str = "main") -> dict:
    """Day truc tiep cau hinh da ma hoa len GitHub tu giao dien Web Admin."""
    if not github_token:
        return {"ok": False, "error": "Thieu GITHUB_TOKEN"}
    encoded_txt = collect_and_pack_local_configs()
    Path(CFG_REPO_PATH).parent.mkdir(parents=True, exist_ok=True)
    Path(CFG_REPO_PATH).write_text(encoded_txt, encoding="utf-8")

    api_url = f"https://api.github.com/repos/{repo}/contents/{CFG_REPO_PATH}"
    headers = {
        "Authorization": f"token {github_token}",
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "ai-video-studio",
    }
    sha = None
    try:
        req_get = urllib.request.Request(f"{api_url}?ref={branch}", headers=headers)
        with urllib.request.urlopen(req_get, timeout=15) as resp:
            sha = json.loads(resp.read().decode("utf-8")).get("sha")
    except Exception:
        pass

    payload = {
        "message": "Sync persistent app configs from Web Admin",
        "content": base64.b64encode(encoded_txt.encode("utf-8")).decode("ascii"),
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha

    req_put = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={**headers, "Content-Type": "application/json"},
        method="PUT",
    )
    try:
        with urllib.request.urlopen(req_put, timeout=20) as resp:
            return {"ok": resp.status in (200, 201)}
    except Exception as e:
        return {"ok": False, "error": str(e)}

# _HYDRATE_ST_SECRETS_
def hydrate_from_st_secrets():
    """Do toan bo gia tri tu Streamlit Cloud Secrets (st.secrets) vao os.environ, .env va file JSON cau hinh."""
    try:
        import streamlit as st
        sec = dict(st.secrets)
    except Exception:
        return False

    if not sec:
        return False

    flat = {}
    for k, v in sec.items():
        if isinstance(v, (str, int, float, bool)):
            flat[str(k)] = str(v).strip()
        elif isinstance(v, dict):
            for sk, sv in v.items():
                if isinstance(sv, (str, int, float, bool)):
                    flat[f"{k}_{sk}"] = str(sv).strip()
                    if str(sk) not in flat:
                        flat[str(sk)] = str(sv).strip()

    # Anh xa cac ten bien dong nghia (viet hoa / viet thuong)
    aliases = {
        "GEMINI_API_KEY": ["gemini_api_key", "GOOGLE_API_KEY", "google_api_key", "API_KEY"],
        "FB_PAGE_ID": ["fb_page_id", "PAGE_ID", "page_id", "DEFAULT_PAGE_ID"],
        "FB_PAGE_ACCESS_TOKEN": ["fb_page_access_token", "PAGE_ACCESS_TOKEN", "page_access_token", "FB_TOKEN", "fb_token"],
        "FREESOUND_API_KEY": ["freesound_api_key"],
    }
    for canonical, alts in aliases.items():
        val = flat.get(canonical)
        if not val:
            for a in alts:
                if flat.get(a):
                    val = flat[a]
                    break
        if val:
            flat[canonical] = val
            flat[canonical.lower()] = val

    for k, v in flat.items():
        if v:
            os.environ[k] = v

    # Ghi ra .env neu thieu de cac module doc dotenv nhan ngay
    env_lines = [f'{k}="{v}"' for k, v in flat.items() if k.isupper() and v]
    if env_lines:
        Path(".env").write_text("\n".join(env_lines) + "\n", encoding="utf-8")

    # Khoi tao lai fb_page_token.json neu co trong st.secrets
    if flat.get("FB_PAGE_ID") and flat.get("FB_PAGE_ACCESS_TOKEN"):
        fb_obj = {
            "page_id": flat["FB_PAGE_ID"],
            "page_access_token": flat["FB_PAGE_ACCESS_TOKEN"],
        }
        for target_json in [
            Path("studio_all_in_one/fb_page_token.json"),
            Path("config/fb_page_token.json"),
        ]:
            target_json.parent.mkdir(parents=True, exist_ok=True)
            target_json.write_text(json.dumps(fb_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    # Khoi tao lai file cau hinh admin chung neu ton tai thu muc config/data
    admin_obj = {k.lower(): v for k, v in flat.items() if v}
    for cfg_cand in [
        Path("config/admin_config.json"),
        Path("studio_all_in_one/admin_config.json"),
    ]:
        if cfg_cand.exists():
            try:
                cur_j = json.loads(cfg_cand.read_text(encoding="utf-8"))
                if isinstance(cur_j, dict):
                    cur_j.update(admin_obj)
                    cfg_cand.write_text(json.dumps(cur_j, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass
    return True
