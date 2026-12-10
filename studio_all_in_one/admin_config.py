import base64
import hmac
import json
import os
import threading
from pathlib import Path

import requests
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
RUNTIME_FILE = Path(__file__).resolve().parent / ".runtime_secrets.json"
GIT_VAULT_DAT = ROOT_DIR / "presets" / "runtime_secrets.dat"
GIT_VAULT_BACKUP = ROOT_DIR / "presets" / "BACKUP_CONFIG_DO_NOT_DELETE.dat"
GIT_VAULT_JSON = ROOT_DIR / "presets" / ".runtime_secrets_vault.json"
_GH_SECRETS_PATH = "presets/runtime_secrets.dat"
_LOCK = threading.Lock()

MANAGED_KEYS = [
    ("GEMINI_API_KEY", "Gemini API Key", "Dùng tạo ảnh mẫu, viết prompt Flow, sinh sub & caption"),
    ("FB_PAGE_ID", "Fanpage ID mặc định", "ID Fanpage Facebook dùng đăng Reels tự động"),
    ("FB_PAGE_ACCESS_TOKEN", "Fanpage Access Token", "Token trang Facebook dùng đăng Reels & bình luận"),
    ("COLAB_URL", "Link Colab GPU", "Đường hầm https://xxxx.trycloudflare.com cho MC Ảo"),
    ("FREESOUND_API_KEY", "Freesound API Key (tuỳ chọn)", "Tìm & tải nhạc nền CC0 không bản quyền trực tiếp"),
    ("GITHUB_PRESET_TOKEN", "GitHub Token lưu Preset (tuỳ chọn)", "Fine-grained PAT (Contents: Read & Write) cho repo lưu preset"),
    ("GITHUB_PRESET_REPO", "GitHub Repo lưu Preset (tuỳ chọn)", "VD: hacongdong95/ai-video-studio"),
    ("GITHUB_PRESET_BRANCH", "GitHub Branch lưu Preset", "Mặc định: main"),
    ("FAL_KEY", "fal.ai API Key (tuỳ chọn)", "Dùng nếu bật render MC Ảo qua fal.ai"),
    ("ELEVENLABS_API_KEY", "ElevenLabs API Key (tuỳ chọn)", "Dùng nếu bật giọng đọc ElevenLabs"),
    ("PRODUCT_TO_PERSON_API_KEY", "Product Inserter API Key (tuỳ chọn)", "Dùng nếu bật API ghép sản phẩm bên thứ 3"),
]

_KEY_ALIASES = {
    "GEMINI_API_KEY": ["GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_KEY"],
    "FB_PAGE_ID": ["FB_PAGE_ID", "PAGE_ID", "DEFAULT_PAGE_ID"],
    "FB_PAGE_ACCESS_TOKEN": ["FB_PAGE_ACCESS_TOKEN", "PAGE_ACCESS_TOKEN", "FB_TOKEN"],
    "ADMIN_PASSWORD": ["ADMIN_PASSWORD", "ADMIN_PASS", "PASSWORD"],
    "GITHUB_PRESET_TOKEN": ["GITHUB_PRESET_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"],
}


def encode_git_vault(data: dict[str, str]) -> str:
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return "GITCFG:" + base64.b64encode(raw).decode("ascii")[::-1]


def decode_git_vault(text: str) -> dict[str, str]:
    s = (text or "").strip()
    if s.startswith("GITCFG:"):
        try:
            raw = base64.b64decode(s[7:][::-1]).decode("utf-8")
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                return {str(k).strip(): str(v).strip() for k, v in loaded.items() if str(v).strip()}
        except Exception:
            pass
    return {}


def _load_git_vault() -> dict[str, str]:
    merged: dict[str, str] = {}
    if GIT_VAULT_BACKUP.exists():
        try:
            merged.update(decode_git_vault(GIT_VAULT_BACKUP.read_text(encoding="utf-8")))
        except Exception:
            pass
    for jf in (GIT_VAULT_JSON, RUNTIME_FILE):
        if jf.exists():
            try:
                d = json.loads(jf.read_text(encoding="utf-8"))
                if isinstance(d, dict):
                    for k, v in d.items():
                        if str(v).strip():
                            merged[str(k).strip()] = str(v).strip()
            except Exception:
                pass
    if GIT_VAULT_DAT.exists():
        try:
            merged.update(decode_git_vault(GIT_VAULT_DAT.read_text(encoding="utf-8")))
        except Exception:
            pass
    return merged


def _scan_st_secrets(obj, target_upper: str) -> str:
    try:
        items = obj.items()
    except Exception:
        return ""
    for k, v in items:
        ks = str(k).strip().upper()
        if isinstance(v, (str, int, float, bool)):
            sv = str(v).strip()
            if ks == target_upper and sv:
                return sv
        else:
            found = _scan_st_secrets(v, target_upper)
            if found:
                return found
    return ""


def _read_env_or_st_secrets(key_name: str) -> str:
    ku = key_name.strip().upper()
    cands = _KEY_ALIASES.get(ku, [ku])
    for c in cands:
        ev = (os.environ.get(c) or os.environ.get(c.lower()) or "").strip()
        if ev:
            return ev
    try:
        for c in cands:
            if c in st.secrets and str(st.secrets[c]).strip():
                return str(st.secrets[c]).strip()
            found = _scan_st_secrets(st.secrets, c)
            if found:
                return found
    except Exception:
        pass
    return ""


def _read_base_secret(key_name: str) -> str:
    return get_secret(key_name)


def _gh_vault_cfg() -> tuple[str, str, str]:
    tok = get_secret("GITHUB_PRESET_TOKEN")
    repo = get_secret("GITHUB_PRESET_REPO") or "hacongdong95/ai-video-studio"
    branch = get_secret("GITHUB_PRESET_BRANCH") or "main"
    return tok, repo, branch


def _push_vault_to_github(encoded_text: str) -> None:
    tok, repo, branch = _gh_vault_cfg()
    if not (tok and repo):
        return
    try:
        api_url = f"https://api.github.com/repos/{repo}/contents/{_GH_SECRETS_PATH}"
        headers = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"}
        sha = None
        r_get = requests.get(f"{api_url}?ref={branch}", headers=headers, timeout=10)
        if r_get.status_code == 200:
            sha = r_get.json().get("sha")
        payload = {
            "message": "Sync encrypted runtime secrets to Git repo",
            "content": base64.b64encode(encoded_text.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if sha:
            payload["sha"] = sha
        requests.put(api_url, headers=headers, json=payload, timeout=12)
    except Exception:
        pass


def save_runtime_overrides(updates: dict[str, str], clear_keys: list[str] | None = None) -> None:
    with _LOCK:
        current = _load_git_vault()
        for ck in (clear_keys or []):
            current.pop(ck, None)
        for k, v in updates.items():
            cleaned = (v or "").strip()
            if cleaned:
                if k == "COLAB_URL":
                    cleaned = cleaned.rstrip("/")
                current[k.strip().upper()] = cleaned
        GIT_VAULT_DAT.parent.mkdir(parents=True, exist_ok=True)
        enc = encode_git_vault(current)
        GIT_VAULT_DAT.write_text(enc, encoding="utf-8")
        RUNTIME_FILE.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        _push_vault_to_github(enc)


def reset_runtime_overrides() -> None:
    with _LOCK:
        RUNTIME_FILE.unlink(missing_ok=True)


def get_secret(key_name: str, default: str = "") -> str:
    ku = key_name.strip().upper()
    cands = _KEY_ALIASES.get(ku, [ku])
    vault = _load_git_vault()
    for c in cands:
        for vk, vv in vault.items():
            if vk.strip().upper() == c and vv.strip():
                val = vv.strip()
                return val.rstrip("/") if ku == "COLAB_URL" else val
    base = _read_env_or_st_secrets(ku)
    if base:
        return base.rstrip("/") if ku == "COLAB_URL" else base
    return default


def get_secret_source(key_name: str) -> str:
    ku = key_name.strip().upper()
    cands = _KEY_ALIASES.get(ku, [ku])
    vault = _load_git_vault()
    for c in cands:
        if any(vk.strip().upper() == c and vv.strip() for vk, vv in vault.items()):
            return "Git Repo Vault (presets/runtime_secrets.dat)"
    if _read_env_or_st_secrets(ku):
        return "Streamlit Secrets / Env"
    return "Chưa cấu hình"


def mask_secret(val: str) -> str:
    s = (val or "").strip()
    if not s:
        return "Chưa có"
    if s.startswith("http"):
        return s[:18] + "••••" + s[-10:] if len(s) > 32 else "https://••••"
    if len(s) <= 8:
        return "••••" + s[-2:]
    return f"{s[:4]}••••••{s[-4:]}"


def admin_password_configured() -> bool:
    return bool(get_secret("ADMIN_PASSWORD"))


def verify_admin_password(entered: str) -> bool:
    expected = get_secret("ADMIN_PASSWORD")
    if not expected or not entered:
        return False
    return hmac.compare_digest(entered.strip().encode("utf-8"), expected.strip().encode("utf-8"))


def build_secrets_toml_snippet() -> str:
    lines = ["# Backup cấu hình TOML"]
    admin_pw = get_secret("ADMIN_PASSWORD")
    lines.append(f'ADMIN_PASSWORD = "{admin_pw}"' if admin_pw else 'ADMIN_PASSWORD = "doi_mat_khau_cua_ban"')
    for key_name, _, _ in MANAGED_KEYS:
        val = get_secret(key_name)
        if val:
            safe_val = val.replace(chr(92), chr(92) * 2).replace('"', chr(92) + '"')
            lines.append(f'{key_name} = "{safe_val}"')
    return chr(10).join(lines)
