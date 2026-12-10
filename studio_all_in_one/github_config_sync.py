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
