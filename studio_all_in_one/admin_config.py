import hmac
import json
import os
import threading
from pathlib import Path

import streamlit as st

RUNTIME_FILE = Path(__file__).resolve().parent / ".runtime_secrets.json"
_LOCK = threading.Lock()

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


def _read_runtime_overrides() -> dict[str, str]:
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
    """Cap nhat key runtime dung chung cho tat ca user (chi luu phia server, khong day len Git)."""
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


def reset_runtime_overrides() -> None:
    with _LOCK:
        RUNTIME_FILE.unlink(missing_ok=True)


def _read_base_secret(key_name: str) -> str:
    env_val = (os.environ.get(key_name) or "").strip()
    if env_val:
        return env_val
    try:
        if key_name in st.secrets:
            return str(st.secrets[key_name]).strip()
    except Exception:
        pass
    return ""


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
        return "Admin Runtime"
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
            safe_val = val.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'{key_name} = "{safe_val}"')
    return "\n".join(lines)