import base64
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

PRESETS_DIR = Path(__file__).resolve().parent / "presets"
PRESETS_FILE = PRESETS_DIR / "remix_presets.json"
_LOCK = threading.Lock()
MAX_LOGO_BYTES = 2 * 1024 * 1024  # 2MB

DEFAULT_REMIX_VALUES: dict[str, Any] = {
    # Giong doc & BGM
    "voice_pick": "🇻🇳 Hoài My – Nữ miền Nam (Tự nhiên)",
    "speed_pct": 0,
    "pitch_hz": 0,
    "tts_chk": True,
    "bgm_source": "Không dùng",
    "bgm_vol": 0.14,
    "bgm_local_name": "",
    # Sub
    "burn_sub": True,
    "sub_pos_preset": "Dưới – Chuẩn TikTok/Reels (76%)",
    "sub_y_pct": 76,
    "sub_align": "Giữa",
    "sub_anim": "Tĩnh",
    "sub_font_size": 36,
    "sub_max_w": 86,
    "sub_line_sp": 1.28,
    "sub_stroke_w": 2,
    "sub_text_color": "#FFF59B",
    "sub_stroke_color": "#000000",
    "sub_bg_color": "#0E0E12",
    "sub_bg_op": 72,
    "sub_bg_on": True,
    "sub_bg_radius": 16,
    "sub_bold": True,
    "sub_upper": False,
    "sub_shadow": True,
    "chunk_sub": True,
    "words_per_chunk": 5,
    # Watermark
    "wm_type": "Tắt",
    "wm_mode": "Chạy xung quanh viền",
    "wm_text": "@tenkenh_cua_ban",
    "wm_font_sz": 26,
    "wm_color": "#FFFFFF",
    "wm_stroke": 1,
    "wm_logo_w": 22,
    "wm_opacity": 55,
    "wm_speed": 1.0,
    "wm_angle": 0,
    "wm_margin": 24,
    "wm_x_pct": 50,
    "wm_y_pct": 12,
    "wm_logo_b64": "",
    # Bien doi hinh anh
    "reframe_mode": "crop",
    "fade_sec": 0.3,
    "shuffle": True,
    "mirror": False,
    "shuffle_mode": "Khóa Đầu & Cuối (Smart)",
    "use_scene_detect": True,
    "color_preset": "Ngẫu nhiên tự nhiên",
    "transition_mode": "Tự động xen kẽ",
    "cover_old_sub": False,
    "old_sub_y_start": 72,
    "old_sub_y_end": 88,
    "hook_title": "",
    "grade": True,
    "zoom": True,
}


def _read_store_unlocked() -> dict[str, Any]:
    if not PRESETS_FILE.exists():
        return {"default_preset": "", "presets": {}}
    try:
        raw = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("presets"), dict):
            return {
                "default_preset": str(raw.get("default_preset") or ""),
                "presets": raw["presets"],
            }
    except Exception:
        pass
    return {"default_preset": "", "presets": {}}


def _write_store_unlocked(store: dict[str, Any]) -> None:
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PRESETS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PRESETS_FILE)


def list_presets() -> dict[str, dict[str, Any]]:
    with _LOCK:
        return dict(_read_store_unlocked()["presets"])


def get_default_preset_name() -> str:
    with _LOCK:
        st_data = _read_store_unlocked()
        name = st_data.get("default_preset", "")
        return name if name in st_data["presets"] else ""


def set_default_preset_name(name: str) -> None:
    clean = (name or "").strip()
    with _LOCK:
        st_data = _read_store_unlocked()
        st_data["default_preset"] = clean if clean in st_data["presets"] else ""
        _write_store_unlocked(st_data)


def get_preset_data(name: str) -> Optional[dict[str, Any]]:
    clean = (name or "").strip()
    if not clean:
        return None
    with _LOCK:
        item = _read_store_unlocked()["presets"].get(clean)
        if not isinstance(item, dict):
            return None
        merged = dict(DEFAULT_REMIX_VALUES)
        data = item.get("data")
        if isinstance(data, dict):
            merged.update(data)
        return merged


def encode_logo_bytes(logo_bytes: Optional[bytes]) -> str:
    if not logo_bytes:
        return ""
    if len(logo_bytes) > MAX_LOGO_BYTES:
        return ""
    return base64.b64encode(logo_bytes).decode("ascii")


def decode_logo_bytes(logo_b64: str) -> Optional[bytes]:
    s = (logo_b64 or "").strip()
    if not s:
        return None
    try:
        return base64.b64decode(s)
    except Exception:
        return None


def save_preset(
    name: str,
    data: dict[str, Any],
    owner: str = "",
    set_as_default: bool = False,
) -> str:
    clean_name = " ".join((name or "").split()).strip()[:60]
    if not clean_name:
        raise ValueError("Vui lòng nhập tên mẫu tùy biến (Preset) trước khi lưu.")
    clean_owner = " ".join((owner or "").split()).strip()[:40]
    payload = dict(DEFAULT_REMIX_VALUES)
    for k in DEFAULT_REMIX_VALUES:
        if k in data:
            payload[k] = data[k]

    with _LOCK:
        st_data = _read_store_unlocked()
        st_data["presets"][clean_name] = {
            "owner": clean_owner,
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "data": payload,
        }
        if set_as_default:
            st_data["default_preset"] = clean_name
        _write_store_unlocked(st_data)
    return clean_name


def delete_preset(name: str) -> bool:
    clean = (name or "").strip()
    if not clean:
        return False
    with _LOCK:
        st_data = _read_store_unlocked()
        if clean not in st_data["presets"]:
            return False
        del st_data["presets"][clean]
        if st_data.get("default_preset") == clean:
            st_data["default_preset"] = ""
        _write_store_unlocked(st_data)
    return True


def export_preset_json(name: str, data: dict[str, Any], owner: str = "") -> bytes:
    payload = {
        "name": (name or "custom_preset").strip(),
        "owner": (owner or "").strip(),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "data": {k: data.get(k, DEFAULT_REMIX_VALUES[k]) for k in DEFAULT_REMIX_VALUES},
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def import_preset_json(raw_bytes: bytes) -> tuple[str, dict[str, Any], str]:
    obj = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(obj, dict):
        raise ValueError("File JSON không đúng định dạng preset.")
    data_part = obj.get("data") if isinstance(obj.get("data"), dict) else obj
    merged = dict(DEFAULT_REMIX_VALUES)
    for k in DEFAULT_REMIX_VALUES:
        if k in data_part:
            merged[k] = data_part[k]
    name = str(obj.get("name") or f"Imported_{datetime.now().strftime('%H%M')}").strip()[:60]
    owner = str(obj.get("owner") or "").strip()[:40]
    return name, merged, owner