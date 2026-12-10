import base64
import hmac
import json
import os
import threading
from pathlib import Path

import requests
import streamlit as st

RUNTIME_FILE = Path(__file__).resolve().parent / ".runtime_secrets.json"
_GH_SECRETS_PATH = "presets/.runtime_secrets_vault.json"
_LOCK = threading.Lock()
_GH_SYNCED_BOOT = False

MANAGED_KEYS = [
    ("GEMINI_API_KEY", "Gemini API Key", "Dùng tạo ảnh mẫu, viết prompt Flow, sinh sub & caption"),
    ("COLAB_URL", "Link Colab GPU", "Đường hầm https://xxxx.trycloudflare.com cho MC Ảo"),
    ("FREESOUND_API_KEY", "Freesound API Key (tuỳ chọn)", "Tìm & tải nhạc nền CC0 không bản quyền trực tiếp"),
    ("GITHUB_PRESET_TOKEN", "GitHub Token lưu Preset (tuỳ chọn)", "Fine-grained PAT (Contents: Read & Write) cho repo lưu preset"),
    ("GITHUB_PRESET_REPO", "GitHub Repo lưu Preset (tuỳ chọn)", "VD: hacongdong95/ai-video-studio-presets"),
    ("GITHUB_PRESET_BRANCH", "GitHub Branch lưu Preset", "Mặc định: main (hoặc data-presets nếu dùng chung repo)"),
    ("FAL_KEY", "fal.ai API Key (tuỳ chọn)", "Dùng nếu bật render MC Ảo qua fal.ai"),
    ("ELEVENLABS_API_KEY", "ElevenLabs API Key (tuỳ chọn)", "Dùng nếu bật giọng đọc ElevenLabs"),
    ("PRODUCT_TO_PERSON_API_KEY", "Product Inserter API Key (tuỳ chọn)", "Dùng nếu bật API ghép sản phẩm bên thứ 3"),
]


def _lookup_st_secrets_any_depth(obj, target_upper: str) -> str:
    try:
        items = obj.items()
    except Exception:
        return ""
    for k, v in items:
        ks = str(k).strip().upper()
        if isinstance(v, (str, int, float, bool)):
            if ks == target_upper and str(v).strip():
                return str(v).strip()
        else:
            found = _lookup_st_secrets_any_depth(v, target_upper)
            if found:
                return found
    return ""


def _read_base_secret(key_name: str) -> str:
    ku = key_name.strip().upper()
    aliases = {
        "GEMINI_API_KEY": ["GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_KEY"],
        "FB_PAGE_ID": ["FB_PAGE_ID", "PAGE_ID", "DEFAULT_PAGE_ID"],
        "FB_PAGE_ACCESS_TOKEN": ["FB_PAGE_ACCESS_TOKEN", "PAGE_ACCESS_TOKEN", "FB_TOKEN"],
        "GITHUB_PRESET_TOKEN": ["GITHUB_PRESET_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"],
    }.get(ku, [ku])

    for cand in aliases:
        env_val = (os.environ.get(cand) or os.environ.get(cand.lower()) or "").strip()
        if env_val:
            return env_val
    try:
        for cand in aliases:
            if cand in st.secrets and str(st.secrets[cand]).strip():
                return str(st.secrets[cand]).strip()
            found = _lookup_st_secrets_any_depth(st.secrets, cand)
            if found:
                return found
    except Exception:
        pass
    return ""


def _gh_vault_cfg() -> tuple[str, str, str]:
    tok = _read_base_secret("GITHUB_PRESET_TOKEN")
    repo = _read_base_secret("GITHUB_PRESET_REPO") or "hacongdong95/ai-video-studio"
    branch = _read_base_secret("GITHUB_PRESET_BRANCH") or "main"
    return tok, repo, branch


def _pull_secrets_from_github_once() -> None:
    global _GH_SYNCED_BOOT
    if _GH_SYNCED_BOOT or RUNTIME_FILE.exists():
        _GH_SYNCED_BOOT = True
        return
    _GH_SYNCED_BOOT = True
    tok, repo, branch = _gh_vault_cfg()
    if not (tok and repo):
        return
    try:
        url = f"https://api.github.com/repos/{repo}/contents/{_GH_SECRETS_PATH}?ref={branch}"
        r = requests.get(
            url,
            headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"},
            timeout=10,
        )
        if r.status_code == 200:
            raw = base64.b64decode(r.json().get("content", "")).decode("utf-8")
            data = json.loads(raw)
            if isinstance(data, dict) and data:
                RUNTIME_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _push_secrets_to_github(data: dict[str, str]) -> None:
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
            "message": "Sync runtime API secrets vault",
            "content": base64.b64encode(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if sha:
            payload["sha"] = sha
        requests.put(api_url, headers=headers, json=payload, timeout=12)
    except Exception:
        pass


def _read_runtime_overrides() -> dict[str, str]:
    _pull_secrets_from_github_once()
    with _LOCK:
        if not RUNTIME_FILE.exists():
            return {}
        try:
            data = json.loads(RUNTIME_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): str(v).strip() for k, v in data.items() if str(v).strip()}
        except Exception:
            pass
    return {}


def save_runtime_overrides(updates: dict[str, str], clear_keys: list[str] | None = None) -> None:
    """Cap nhat key runtime dung chung & tu dong sao luu len GitHub Private Repo."""
    with _LOCK:
        current: dict[str, str] = {}
        if RUNTIME_FILE.exists():
            try:
                loaded = json.loads(RUNTIME_FILE.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    current = {str(k): str(v).strip() for k, v in loaded.items() if str(v).strip()}
            except Exception:
                current = {}

        for ck in (clear_keys or []):
            current.pop(ck, None)

        for k, v in updates.items():
            cleaned = (v or "").strip()
            if cleaned:
                if k == "COLAB_URL":
                    cleaned = cleaned.rstrip("/")
                current[k] = cleaned

        RUNTIME_FILE.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        _push_secrets_to_github(current)


def reset_runtime_overrides() -> None:
    with _LOCK:
        RUNTIME_FILE.unlink(missing_ok=True)
        _push_secrets_to_github({})


def get_secret(key_name: str) -> str:
    """Lay key CHI DUNG O SERVER. Khong truyen vao value= cua st.text_input cong khai."""
    overrides = _read_runtime_overrides()
    if key_name in overrides and overrides[key_name]:
        return overrides[key_name]
    val = _read_base_secret(key_name)
    return val.rstrip("/") if key_name == "COLAB_URL" else val


def get_secret_source(key_name: str) -> str:
    overrides = _read_runtime_overrides()
    if key_name in overrides and overrides[key_name]:
        return "Admin Runtime (GitHub Sync)"
    if (os.environ.get(key_name) or "").strip():
        return "Biến môi trường"
    try:
        if key_name in st.secrets and str(st.secrets[key_name]).strip():
            return "Streamlit Secrets"
    except Exception:
        pass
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
    return bool(_read_base_secret("ADMIN_PASSWORD"))


def verify_admin_password(entered: str) -> bool:
    expected = _read_base_secret("ADMIN_PASSWORD")
    if not expected or not entered:
        return False
    return hmac.compare_digest(entered.strip().encode("utf-8"), expected.encode("utf-8"))


def build_secrets_toml_snippet() -> str:
    lines = ["# Copy dan vao Streamlit Cloud -> Manage app -> Settings -> Secrets"]
    admin_pw = _read_base_secret("ADMIN_PASSWORD")
    lines.append(f'ADMIN_PASSWORD = "{admin_pw}"' if admin_pw else 'ADMIN_PASSWORD = "doi_mat_khau_manh_cua_ban"')
    for key_name, _, _ in MANAGED_KEYS:
        val = get_secret(key_name)
        if val:
            safe_val = val.replace(chr(92), chr(92) * 2).replace('"', chr(92) + '"')
            lines.append(f'{key_name} = "{safe_val}"')
    return chr(10).join(lines)

# _LOCAL_GIT_REPO_VAULT_FALLBACK_
_REPO_VAULT_JSON = Path(__file__).resolve().parent.parent / "presets" / ".runtime_secrets_vault.json"
LAST_SECRETS_ERROR = ""

def inspect_st_secrets_status() -> dict:
    """Tra ve danh sach ten khoa (khong lo gia tri) va loi parse neu co trong st.secrets."""
    global LAST_SECRETS_ERROR
    try:
        top_keys = list(st.secrets.keys())
        nested = {}
        for k in top_keys:
            val = st.secrets[k]
            if hasattr(val, "keys"):
                nested[str(k)] = list(val.keys())
        LAST_SECRETS_ERROR = ""
        return {"ok": True, "top": [str(x) for x in top_keys], "nested": nested, "error": ""}
    except Exception as e:
        LAST_SECRETS_ERROR = str(e)
        return {"ok": False, "top": [], "nested": {}, "error": str(e)}

def _scan_st_secrets_recursive(obj, target_upper: str) -> str:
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
            found = _scan_st_secrets_recursive(v, target_upper)
            if found:
                return found
    return ""

def _load_git_vault_dict() -> dict:
    for cand in [RUNTIME_FILE, _REPO_VAULT_JSON]:
        if cand.exists():
            try:
                data = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data:
                    return data
            except Exception:
                pass
    return {}

def _resolve_secret_final(key_name: str) -> str:
    ku = key_name.strip().upper()
    aliases = {
        "GEMINI_API_KEY": ["GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_KEY"],
        "FB_PAGE_ID": ["FB_PAGE_ID", "PAGE_ID", "DEFAULT_PAGE_ID"],
        "FB_PAGE_ACCESS_TOKEN": ["FB_PAGE_ACCESS_TOKEN", "PAGE_ACCESS_TOKEN", "FB_TOKEN"],
        "ADMIN_PASSWORD": ["ADMIN_PASSWORD", "ADMIN_PASS", "PASSWORD"],
    }.get(ku, [ku])

    # 1. Quet toan bo st.secrets (ca cap 1 lan ben trong [gdrive] / section con)
    inspect_st_secrets_status()
    for cand in aliases:
        try:
            if cand in st.secrets and str(st.secrets[cand]).strip():
                return str(st.secrets[cand]).strip()
        except Exception:
            pass
        found = _scan_st_secrets_recursive(st.secrets, cand)
        if found:
            return found

    # 2. Quet bien moi truong os.environ
    for cand in aliases:
        ev = (os.environ.get(cand) or os.environ.get(cand.lower()) or "").strip()
        if ev:
            return ev

    # 3. Quet file vault trong Git repo (presets/.runtime_secrets_vault.json)
    vault = _load_git_vault_dict()
    for cand in aliases:
        for vk, vv in vault.items():
            if str(vk).strip().upper() == cand and str(vv).strip():
                return str(vv).strip()
    return ""

def get_secret(key_name: str, default: str = "") -> str:
    val = _resolve_secret_final(key_name)
    return val if val else default

def admin_password_configured() -> bool:
    return bool(_resolve_secret_final("ADMIN_PASSWORD"))

def verify_admin_password(pw_in: str) -> bool:
    expected = _resolve_secret_final("ADMIN_PASSWORD")
    if not expected or not pw_in:
        return False
    return hmac.compare_digest(str(pw_in).strip(), str(expected).strip())
