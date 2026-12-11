import base64
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import requests

try:
    from studio_all_in_one.admin_config import get_secret as _get_secret
except Exception:
    def _get_secret(key_name: str) -> str:
        return (os.environ.get(key_name) or "").strip()

PRESETS_DIR = Path(__file__).resolve().parent / "presets"
PRESETS_FILE = PRESETS_DIR / "remix_presets.json"
_LOCK = threading.Lock()
MAX_LOGO_BYTES = 2 * 1024 * 1024  # 2MB
MAX_HISTORY_PER_PRESET = 5
_CACHE_TTL_SEC = 15.0

_MEM_CACHE: dict[str, Any] = {"ts": 0.0, "store": None, "sha": None, "source": "local"}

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
    "fade_sec": 0.25,
    "shuffle": True,
    "mirror": False,
    "grade": True,
    "zoom": True,
    "shuffle_mode": "Khóa Đầu & Cuối (Smart)",
    "use_scene_detect": True,
    "color_preset": "Ngẫu nhiên tự nhiên",
    "transition_mode": "Tự động xen kẽ",
    "cover_old_sub": False,
    "old_sub_y_start": 72,
    "old_sub_y_end": 88,
    "hook_title": "",
    "channel_slogan": "Theo dõi Gia Đình Su Đô để có thêm nhiều deal hời",
    "out_res_label": "720p HD (720×1280 — Nhanh)",
    "sharpen": True,
}


def _empty_store() -> dict[str, Any]:
    return {"schema_version": 2, "default_preset": "", "presets": {}, "trash": {}}


def _normalize_store(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return _empty_store()
    return {
        "schema_version": int(raw.get("schema_version") or 2),
        "default_preset": str(raw.get("default_preset") or ""),
        "presets": dict(raw["presets"]) if isinstance(raw.get("presets"), dict) else {},
        "trash": dict(raw["trash"]) if isinstance(raw.get("trash"), dict) else {},
    }


def _github_cfg() -> Optional[dict[str, str]]:
    token = _get_secret("GITHUB_PRESET_TOKEN")
    repo = _get_secret("GITHUB_PRESET_REPO").strip("/")
    if not token or "/" not in repo:
        return None
    branch = _get_secret("GITHUB_PRESET_BRANCH") or "main"
    path = (_get_secret("GITHUB_PRESET_PATH") or "remix_presets.json").lstrip("/")
    return {"token": token, "repo": repo, "branch": branch, "path": path}


def _gh_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "ai-video-studio/1.0",
    }


def _gh_fetch(cfg: dict[str, str]) -> tuple[dict[str, Any], Optional[str]]:
    url = f"https://api.github.com/repos/{cfg['repo']}/contents/{cfg['path']}"
    r = requests.get(url, headers=_gh_headers(cfg["token"]), params={"ref": cfg["branch"]}, timeout=15)
    if r.status_code == 404:
        return _empty_store(), None
    if r.status_code != 200:
        raise RuntimeError(f"GitHub read HTTP {r.status_code}: {r.text[:160]}")
    body = r.json()
    sha = body.get("sha")
    content_b64 = body.get("content") or ""
    raw_bytes = base64.b64decode(content_b64) if content_b64 else b"{}"
    return _normalize_store(json.loads(raw_bytes.decode("utf-8"))), sha


def _gh_put(cfg: dict[str, str], store: dict[str, Any], sha: Optional[str], message: str) -> Optional[str]:
    url = f"https://api.github.com/repos/{cfg['repo']}/contents/{cfg['path']}"
    encoded = base64.b64encode(json.dumps(store, ensure_ascii=False, indent=2).encode("utf-8")).decode("ascii")
    payload: dict[str, Any] = {
        "message": message,
        "content": encoded,
        "branch": cfg["branch"],
    }
    if sha:
        payload["sha"] = sha
    r = requests.put(url, headers=_gh_headers(cfg["token"]), json=payload, timeout=20)
    if r.status_code in (200, 201):
        return (r.json().get("content") or {}).get("sha")
    if r.status_code == 409:
        raise FileExistsError("GitHub SHA conflict (409)")
    raise RuntimeError(f"GitHub write HTTP {r.status_code}: {r.text[:180]}")


def _read_local_unlocked() -> dict[str, Any]:
    if not PRESETS_FILE.exists():
        return _empty_store()
    try:
        return _normalize_store(json.loads(PRESETS_FILE.read_text(encoding="utf-8")))
    except Exception:
        return _empty_store()


def _write_local_unlocked(store: dict[str, Any]) -> None:
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PRESETS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PRESETS_FILE)


def _read_store_unlocked(force_refresh: bool = False) -> tuple[dict[str, Any], Optional[str]]:
    now = time.time()
    if not force_refresh and _MEM_CACHE["store"] is not None and (now - _MEM_CACHE["ts"]) < _CACHE_TTL_SEC:
        return _normalize_store(json.loads(json.dumps(_MEM_CACHE["store"]))), _MEM_CACHE["sha"]

    cfg = _github_cfg()
    if cfg is not None:
        try:
            store, sha = _gh_fetch(cfg)
            _write_local_unlocked(store)
            _MEM_CACHE.update({"ts": now, "store": store, "sha": sha, "source": f"github:{cfg['repo']}@{cfg['branch']}"})
            return _normalize_store(json.loads(json.dumps(store))), sha
        except Exception:
            # Du phong doc cache local neu mang loi tam thoi
            local_st = _read_local_unlocked()
            _MEM_CACHE.update({"ts": now, "store": local_st, "sha": None, "source": "local_fallback"})
            return local_st, None

    local_st = _read_local_unlocked()
    _MEM_CACHE.update({"ts": now, "store": local_st, "sha": None, "source": "local"})
    return local_st, None


def _mutate_store_unlocked(mutator, commit_msg: str) -> Any:
    """Thuc hien doc -> sua -> ghi an toan, tu retry 1 lan neu co xung dot SHA (409)."""
    cfg = _github_cfg()
    if cfg is None:
        store = _read_local_unlocked()
        result = mutator(store)
        _write_local_unlocked(store)
        _MEM_CACHE.update({"ts": time.time(), "store": store, "sha": None, "source": "local"})
        return result

    last_err: Optional[Exception] = None
    for _ in range(2):
        store, sha = _gh_fetch(cfg)
        result = mutator(store)
        try:
            new_sha = _gh_put(cfg, store, sha, commit_msg)
            _write_local_unlocked(store)
            _MEM_CACHE.update({
                "ts": time.time(),
                "store": store,
                "sha": new_sha,
                "source": f"github:{cfg['repo']}@{cfg['branch']}",
            })
            return result
        except FileExistsError as e:
            last_err = e
            continue
    raise RuntimeError(f"Xung đột khi lưu đồng thời lên GitHub, vui lòng bấm lưu lại. ({last_err})")


def get_storage_status() -> tuple[bool, str]:
    """Tra ve (is_persistent_cloud, mo_ta_ngan)."""
    cfg = _github_cfg()
    if cfg is not None:
        return True, f"☁️ Lưu vĩnh viễn: GitHub `{cfg['repo']}` (nhánh `{cfg['branch']}`)"
    return False, "💾 Lưu tạm: Local JSON (thêm `GITHUB_PRESET_TOKEN` + `GITHUB_PRESET_REPO` để không mất khi reboot)"


def list_presets() -> dict[str, dict[str, Any]]:
    with _LOCK:
        store, _ = _read_store_unlocked()
        return dict(store["presets"])


def get_default_preset_name() -> str:
    with _LOCK:
        store, _ = _read_store_unlocked()
        name = store.get("default_preset", "")
        return name if name in store["presets"] else ""


def set_default_preset_name(name: str) -> None:
    clean = (name or "").strip()
    with _LOCK:
        def _mut(st: dict[str, Any]) -> None:
            st["default_preset"] = clean if clean in st["presets"] else ""
        _mutate_store_unlocked(_mut, f"Set default preset: {clean or 'none'}")


def get_preset_data(name: str) -> Optional[dict[str, Any]]:
    """Bu gia tri mac dinh tren RAM cho truong moi, KHONG sua ban goc da luu."""
    clean = (name or "").strip()
    if not clean:
        return None
    with _LOCK:
        store, _ = _read_store_unlocked()
        item = store["presets"].get(clean)
        if not isinstance(item, dict):
            return None
        merged = dict(DEFAULT_REMIX_VALUES)
        data = item.get("data")
        if isinstance(data, dict):
            merged.update(data)
        return merged


def get_preset_history(name: str) -> list[dict[str, Any]]:
    clean = (name or "").strip()
    if not clean:
        return []
    with _LOCK:
        store, _ = _read_store_unlocked()
        item = store["presets"].get(clean)
        if isinstance(item, dict) and isinstance(item.get("history"), list):
            return list(item["history"])
        return []


def restore_preset_version(name: str, history_index: int) -> bool:
    clean = (name or "").strip()
    if not clean:
        return False
    with _LOCK:
        def _mut(st: dict[str, Any]) -> bool:
            item = st["presets"].get(clean)
            if not isinstance(item, dict):
                return False
            hist = item.get("history")
            if not isinstance(hist, list) or not (0 <= history_index < len(hist)):
                return False
            target = hist[history_index]
            cur_snap = {
                "owner": item.get("owner", ""),
                "updated_at": item.get("updated_at", ""),
                "data": dict(item.get("data") or {}),
            }
            new_hist = [cur_snap] + [h for i, h in enumerate(hist) if i != history_index]
            item["data"] = dict(target.get("data") or {})
            item["owner"] = str(target.get("owner") or item.get("owner") or "")
            item["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            item["history"] = new_hist[:MAX_HISTORY_PER_PRESET]
            return True
        return bool(_mutate_store_unlocked(_mut, f"Restore preset version: {clean}"))


def encode_logo_bytes(logo_bytes: Optional[bytes]) -> str:
    if not logo_bytes or len(logo_bytes) > MAX_LOGO_BYTES:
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
    """Gop (merge) du lieu moi vao du lieu cu de GIU NGUYEN cac truong legacy, dong thoi luu snapshot lich su."""
    clean_name = " ".join((name or "").split()).strip()[:60]
    if not clean_name:
        raise ValueError("Vui lòng nhập tên mẫu tùy biến (Preset) trước khi lưu.")
    clean_owner = " ".join((owner or "").split()).strip()[:40]
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    with _LOCK:
        def _mut(st: dict[str, Any]) -> None:
            existing = st["presets"].get(clean_name)
            old_data = dict(existing.get("data") or {}) if isinstance(existing, dict) else {}
            history = list(existing.get("history") or []) if isinstance(existing, dict) else []

            if isinstance(existing, dict) and old_data:
                history.insert(0, {
                    "owner": str(existing.get("owner") or ""),
                    "updated_at": str(existing.get("updated_at") or ""),
                    "data": old_data,
                })
                history = history[:MAX_HISTORY_PER_PRESET]

            # Giu lai toan bo key cu + cap nhat key moi (khong xoa bo truong legacy)
            merged_data = {**old_data, **(data or {})}
            st["presets"][clean_name] = {
                "owner": clean_owner or (str(existing.get("owner") or "") if isinstance(existing, dict) else ""),
                "updated_at": now_str,
                "data": merged_data,
                "history": history,
            }
            if set_as_default:
                st["default_preset"] = clean_name

        _mutate_store_unlocked(_mut, f"Save preset: {clean_name}")
    return clean_name


def delete_preset(name: str) -> bool:
    """Xoa mem: chuyen vao muc trash trong JSON de phong xoa nham."""
    clean = (name or "").strip()
    if not clean:
        return False
    with _LOCK:
        def _mut(st: dict[str, Any]) -> bool:
            if clean not in st["presets"]:
                return False
            removed = st["presets"].pop(clean)
            removed["deleted_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            st.setdefault("trash", {})[f"{clean}__{int(time.time())}"] = removed
            if st.get("default_preset") == clean:
                st["default_preset"] = ""
            return True
        return bool(_mutate_store_unlocked(_mut, f"Delete preset (soft): {clean}"))


def export_preset_json(name: str, data: dict[str, Any], owner: str = "") -> bytes:
    payload = {
        "name": (name or "custom_preset").strip(),
        "owner": (owner or "").strip(),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "data": {**DEFAULT_REMIX_VALUES, **(data or {})},
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def import_preset_json(raw_bytes: bytes) -> tuple[str, dict[str, Any], str]:
    obj = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(obj, dict):
        raise ValueError("File JSON không đúng định dạng preset.")
    data_part = obj.get("data") if isinstance(obj.get("data"), dict) else obj
    merged = {**DEFAULT_REMIX_VALUES, **data_part}
    name = str(obj.get("name") or f"Imported_{datetime.now().strftime('%H%M')}").strip()[:60]
    owner = str(obj.get("owner") or "").strip()[:40]
    return name, merged, owner

# === GDRIVE_PRESET_PERSIST_START ===
import io as _io_pm
import threading as _th_pm

_GDRIVE_PRESET_FILENAME = "remix_presets.json"
_GDRIVE_PRESET_LOCK = _th_pm.Lock()
_GDRIVE_PRESET_BOOT_DONE = False


def _gdrive_preset_get_folder():
    try:
        from studio_all_in_one.gdrive_sync import _build_service, _get_or_create_subfolder
        service, raw_root_id = _build_service()
        if not service or not raw_root_id:
            return None, None
        cfg_fid = _get_or_create_subfolder(service, raw_root_id, "05_Backup_Configs")
        return service, cfg_fid
    except Exception:
        return None, None


def _gdrive_pull_presets() -> dict:
    service, cfg_fid = _gdrive_preset_get_folder()
    if not service or not cfg_fid:
        return {}
    try:
        from googleapiclient.http import MediaIoBaseDownload
        q = f"name = '{_GDRIVE_PRESET_FILENAME}' and '{cfg_fid}' in parents and trashed = false"
        files = service.files().list(q=q, fields="files(id, modifiedTime)").execute().get("files", [])
        if not files:
            return {}
        req = service.files().get_media(fileId=files[0]["id"])
        buf = _io_pm.BytesIO()
        dl = MediaIoBaseDownload(buf, req)
        done = False
        while not done:
            _, done = dl.next_chunk()
        data = json.loads(buf.getvalue().decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _gdrive_push_presets(store: dict) -> tuple[bool, str]:
    service, cfg_fid = _gdrive_preset_get_folder()
    if not service or not cfg_fid:
        return False, "Chua ket noi Google Drive Pro"
    try:
        from googleapiclient.http import MediaIoBaseUpload
        raw_bytes = json.dumps(store, ensure_ascii=False, indent=2).encode("utf-8")
        media = MediaIoBaseUpload(_io_pm.BytesIO(raw_bytes), mimetype="application/json", resumable=False)
        q = f"name = '{_GDRIVE_PRESET_FILENAME}' and '{cfg_fid}' in parents and trashed = false"
        ex = service.files().list(q=q, fields="files(id)").execute().get("files", [])
        if ex:
            service.files().update(fileId=ex[0]["id"], media_body=media).execute()
        else:
            service.files().create(
                body={"name": _GDRIVE_PRESET_FILENAME, "parents": [cfg_fid]},
                media_body=media,
                fields="id",
            ).execute()
        return True, "OK"
    except Exception as exc:
        return False, str(exc)


def _sync_presets_from_gdrive_once() -> None:
    global _GDRIVE_PRESET_BOOT_DONE
    if _GDRIVE_PRESET_BOOT_DONE:
        return
    with _GDRIVE_PRESET_LOCK:
        if _GDRIVE_PRESET_BOOT_DONE:
            return
        _GDRIVE_PRESET_BOOT_DONE = True
        remote_store = _gdrive_pull_presets()
        if not remote_store or not isinstance(remote_store.get("presets"), dict):
            return
        local_store = {}
        if PRESETS_FILE.exists():
            try:
                local_store = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
            except Exception:
                local_store = {}
        if not isinstance(local_store, dict):
            local_store = {}
        merged_presets = dict(remote_store.get("presets") or {})
        merged_presets.update(local_store.get("presets") or {})
        merged_store = {
            "default_preset": local_store.get("default_preset") or remote_store.get("default_preset") or "",
            "presets": merged_presets,
        }
        PRESETS_DIR.mkdir(parents=True, exist_ok=True)
        PRESETS_FILE.write_text(json.dumps(merged_store, ensure_ascii=False, indent=2), encoding="utf-8")


_orig_list_presets_pm = list_presets
_orig_get_preset_pm = get_preset
_orig_get_default_preset_pm = get_default_preset
_orig_save_preset_pm = save_preset
_orig_delete_preset_pm = delete_preset
_orig_set_default_preset_pm = set_default_preset
_orig_preset_storage_status_pm = preset_storage_status


def list_presets(*args, **kwargs):
    _sync_presets_from_gdrive_once()
    return _orig_list_presets_pm(*args, **kwargs)


def get_preset(*args, **kwargs):
    _sync_presets_from_gdrive_once()
    return _orig_get_preset_pm(*args, **kwargs)


def get_default_preset(*args, **kwargs):
    _sync_presets_from_gdrive_once()
    return _orig_get_default_preset_pm(*args, **kwargs)


def _push_current_local_presets_to_gdrive() -> None:
    if PRESETS_FILE.exists():
        try:
            cur = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
            if isinstance(cur, dict):
                _gdrive_push_presets(cur)
        except Exception:
            pass


def save_preset(*args, **kwargs):
    _sync_presets_from_gdrive_once()
    res = _orig_save_preset_pm(*args, **kwargs)
    _push_current_local_presets_to_gdrive()
    return res


def delete_preset(*args, **kwargs):
    _sync_presets_from_gdrive_once()
    res = _orig_delete_preset_pm(*args, **kwargs)
    _push_current_local_presets_to_gdrive()
    return res


def set_default_preset(*args, **kwargs):
    _sync_presets_from_gdrive_once()
    res = _orig_set_default_preset_pm(*args, **kwargs)
    _push_current_local_presets_to_gdrive()
    return res


def preset_storage_status(*args, **kwargs):
    ok_gh, msg_gh = _orig_preset_storage_status_pm(*args, **kwargs)
    if ok_gh:
        return ok_gh, msg_gh
    svc, _ = _gdrive_preset_get_folder()
    if svc is not None:
        return True, "☁️ Đồng bộ vĩnh viễn: Google Drive Pro (05_Backup_Configs/remix_presets.json)"
    return ok_gh, msg_gh
# === GDRIVE_PRESET_PERSIST_END ===
