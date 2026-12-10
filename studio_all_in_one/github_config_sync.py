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
def _deep_flatten_secrets(obj, out_dict):
    try:
        items = obj.items()
    except Exception:
        return
    for k, v in items:
        ks = str(k).strip()
        if isinstance(v, (str, int, float, bool)):
            sv = str(v).strip()
            if sv:
                out_dict[ks] = sv
                out_dict[ks.upper()] = sv
                out_dict[ks.lower()] = sv
        else:
            _deep_flatten_secrets(v, out_dict)

def hydrate_from_st_secrets():
    """Do toan bo st.secrets (ke ca object AttrDict cua Streamlit Cloud) vao os.environ, .env va moi file JSON cau hinh."""
    flat = {}
    try:
        import streamlit as st
        _deep_flatten_secrets(st.secrets, flat)
    except Exception:
        pass

    if not flat:
        return {"ok": False, "keys": []}

    aliases = {
        "GEMINI_API_KEY": ["gemini_api_key", "GOOGLE_API_KEY", "google_api_key", "API_KEY", "gemini_key"],
        "FB_PAGE_ID": ["fb_page_id", "PAGE_ID", "page_id", "DEFAULT_PAGE_ID", "default_page_id"],
        "FB_PAGE_ACCESS_TOKEN": ["fb_page_access_token", "PAGE_ACCESS_TOKEN", "page_access_token", "FB_TOKEN", "fb_token", "access_token"],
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

    # Ghi .env
    env_lines = [f'{k}="{v}"' for k, v in flat.items() if k.isupper() and v]
    if env_lines:
        Path(".env").write_text("\n".join(env_lines) + "\n", encoding="utf-8")

    # Ghi tat ca cac file JSON cau hinh ma he thong co the doc
    fb_id = flat.get("FB_PAGE_ID", "")
    fb_tk = flat.get("FB_PAGE_ACCESS_TOKEN", "")
    gem_k = flat.get("GEMINI_API_KEY", "")

    if fb_id or fb_tk:
        fb_payload = {
            "page_id": fb_id,
            "fb_page_id": fb_id,
            "page_access_token": fb_tk,
            "fb_page_access_token": fb_tk,
            "access_token": fb_tk,
            "pages": [{"id": fb_id, "name": "Default Fanpage", "access_token": fb_tk}] if fb_id and fb_tk else [],
        }
        for jp in [
            Path("studio_all_in_one/fb_page_token.json"),
            Path("studio_all_in_one/fb_config.json"),
            Path("studio_all_in_one/fanpage_config.json"),
            Path("config/fb_page_token.json"),
            Path("config/fb_config.json"),
            Path("fb_page_token.json"),
        ]:
            jp.parent.mkdir(parents=True, exist_ok=True)
            jp.write_text(json.dumps(fb_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    admin_payload = {k.lower(): v for k, v in flat.items() if v}
    if gem_k:
        admin_payload["gemini_api_key"] = gem_k
        admin_payload["GEMINI_API_KEY"] = gem_k
    for ap in [
        Path("studio_all_in_one/admin_config.json"),
        Path("studio_all_in_one/app_config.json"),
        Path("studio_all_in_one/settings.json"),
        Path("config/admin_config.json"),
        Path("config/app_config.json"),
        Path("config/settings.json"),
        Path("admin_config.json"),
    ]:
        ap.parent.mkdir(parents=True, exist_ok=True)
        existing = {}
        if ap.exists():
            try:
                existing = json.loads(ap.read_text(encoding="utf-8"))
            except Exception:
                existing = {}
        if isinstance(existing, dict):
            existing.update(admin_payload)
            ap.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")

    return {"ok": True, "has_gemini": bool(gem_k), "has_fb": bool(fb_id and fb_tk), "keys": sorted([k for k in flat if k.isupper()])}
