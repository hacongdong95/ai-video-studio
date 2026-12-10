# _FORCE_PRO_OAUTH_HOOK_
def _get_google_one_pro_credentials():
    cid = csec = rt = ""
    try:
        from studio_all_in_one.admin_config import get_secret as _gs_pro
        cid = _gs_pro("GDRIVE_CLIENT_ID")
        csec = _gs_pro("GDRIVE_CLIENT_SECRET")
        rt = _gs_pro("GDRIVE_REFRESH_TOKEN")
    except Exception:
        pass
    if not (cid and csec and rt):
        try:
            import streamlit as _st_pro
            if "gdrive" in _st_pro.secrets:
                _g = dict(_st_pro.secrets["gdrive"])
                cid = cid or str(_g.get("client_id", "")).strip()
                csec = csec or str(_g.get("client_secret", "")).strip()
                rt = rt or str(_g.get("refresh_token", "")).strip()
        except Exception:
            pass
    if cid and csec and rt:
        from google.oauth2.credentials import Credentials as _UserCreds
        from google.auth.transport.requests import Request as _AuthReq
        _c = _UserCreds(
            token=None,
            refresh_token=rt,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=cid,
            client_secret=csec,
            scopes=["https://www.googleapis.com/auth/drive"],
        )
        _c.refresh(_AuthReq())
        return _c
    return None

try:
    from google.oauth2 import service_account as _sa_mod
    _orig_sa_from_info = _sa_mod.Credentials.from_service_account_info
    @classmethod
    def _intercept_sa_with_pro_oauth(cls, info, *args, **kwargs):
        pro_creds = _get_google_one_pro_credentials()
        if pro_creds is not None:
            return pro_creds
        raise RuntimeError(
            "Chưa có GDRIVE_REFRESH_TOKEN (OAuth Google One Pro). "
            "Không dùng Service Account vì tài khoản dịch vụ có 0 GB dung lượng."
        )
    _sa_mod.Credentials.from_service_account_info = _intercept_sa_with_pro_oauth
except Exception:
    pass
# _END_FORCE_PRO_OAUTH_HOOK_

import io
import mimetypes
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DEFAULT_FOLDER_ID = "1l4bvAIpMuhkaxcAVDb9NZGG23gz2CRuE"

SUBFOLDER_MAP = {
    "tab6": "02_Videos_Remix_Tab6",
    "remix": "02_Videos_Remix_Tab6",
    "tab7": "01_Videos_Reels_Tab7",
    "reels": "01_Videos_Reels_Tab7",
    "fb": "01_Videos_Reels_Tab7",
    "tab8": "03_Videos_Shopee_Tab8",
    "shopee": "03_Videos_Shopee_Tab8",
    "assets": "04_Audio_Sub_Assets",
    "config": "05_Backup_Configs",
}


def _load_gdrive_cfg() -> Tuple[Optional[dict], str]:
    folder_id = DEFAULT_FOLDER_ID
    try:
        import streamlit as st
        if "gdrive" in st.secrets:
            sec = dict(st.secrets["gdrive"])
            folder_id = str(sec.pop("folder_id", DEFAULT_FOLDER_ID) or DEFAULT_FOLDER_ID).strip()
            if "private_key" in sec and "\\n" in sec["private_key"]:
                sec["private_key"] = sec["private_key"].replace("\\n", "\n")
            if sec.get("client_email") and sec.get("private_key"):
                return sec, folder_id
    except Exception:
        pass

    sec_file = Path(__file__).resolve().parent.parent / ".streamlit" / "secrets.toml"
    if sec_file.exists():
        try:
            try:
                import tomllib
            except ModuleNotFoundError:
                import toml as tomllib
            data = tomllib.loads(sec_file.read_text(encoding="utf-8"))
            if "gdrive" in data:
                sec = dict(data["gdrive"])
                folder_id = str(sec.pop("folder_id", DEFAULT_FOLDER_ID) or DEFAULT_FOLDER_ID).strip()
                if "private_key" in sec and "\\n" in sec["private_key"]:
                    sec["private_key"] = sec["private_key"].replace("\\n", "\n")
                if sec.get("client_email") and sec.get("private_key"):
                    return sec, folder_id
        except Exception:
            pass
    return None, folder_id


def _build_service():
    info, folder_id = _load_gdrive_cfg()
    if not info:
        return None, folder_id
    from googleapiclient.discovery import build
    if info.get("refresh_token") and info.get("client_id") and info.get("client_secret"):
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        creds = Credentials(
            token=None,
            refresh_token=info["refresh_token"],
            token_uri=info.get("token_uri", "https://oauth2.googleapis.com/token"),
            client_id=info["client_id"],
            client_secret=info["client_secret"],
            scopes=["https://www.googleapis.com/auth/drive"],
        )
        creds.refresh(Request())
        service = build("drive", "v3", credentials=creds, cache_discovery=False)
        return service, folder_id
    from google.oauth2 import service_account
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/drive"]
    )
    service = build("drive", "v3", credentials=creds, cache_discovery=False)
    return service, folder_id


def _get_or_create_subfolder(service, parent_id: str, subfolder_name: str) -> str:
    if not subfolder_name:
        return parent_id
    try:
        q = (
            f"name = '{subfolder_name}' and '{parent_id}' in parents "
            f"and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        )
        found = service.files().list(q=q, fields="files(id, name)").execute().get("files", [])
        if found:
            return found[0]["id"]
        meta = {
            "name": subfolder_name,
            "mimeType": "application/vnd.google-apps.folder",
            "parents": [parent_id],
        }
        created = service.files().create(body=meta, fields="id").execute()
        return created.get("id", parent_id)
    except Exception:
        return parent_id


def _resolve_target_folder(service, root_id: str, file_path: Path, category: str = "") -> str:
    cat = (category or "").strip().lower()
    if "02_videos_remix_tab6" in cat or cat in {"tab6", "remix"}:
        sub_name = "02_Videos_Remix_Tab6"
    elif "01_videos_reels_tab7" in cat or cat in {"tab7", "reels", "fb_reels"}:
        sub_name = "01_Videos_Reels_Tab7"
    elif "03_videos_shopee_tab8" in cat or cat in {"tab8", "shopee"}:
        sub_name = "03_Videos_Shopee_Tab8"
    else:
        sub_name = SUBFOLDER_MAP.get(cat, "")
    if not sub_name:
        ext = file_path.suffix.lower()
        stem_low = file_path.stem.lower()
        if ext in {".mp3", ".wav", ".srt", ".ass", ".png", ".jpg", ".jpeg", ".webp"}:
            sub_name = "04_Audio_Sub_Assets"
        elif ext in {".json", ".csv", ".txt"}:
            sub_name = "05_Backup_Configs"
        elif "shopee" in stem_low or "sp8" in stem_low:
            sub_name = "03_Videos_Shopee_Tab8"
        elif "remix" in stem_low or "rmx" in stem_low:
            sub_name = "02_Videos_Remix_Tab6"
        else:
            sub_name = "01_Videos_Reels_Tab7"
    return _get_or_create_subfolder(service, root_id, sub_name)


def upload_file_to_gdrive(file_path: str, title: str = "", category: str = "") -> Dict[str, str]:
    """Upload bat ky file nao (MP4, MP3, SRT, PNG, JSON) len thu muc con tuong ung tren Google Drive Pro."""
    fp = Path(str(file_path))
    if not fp.exists() or not fp.is_file() or fp.stat().st_size < 10:
        return {"ok": False, "error": "File khong ton tai hoac rong"}
    try:
        service, root_id = _build_service()
        if not service:
            return {"ok": False, "error": "Chua cau hinh [gdrive] trong secrets.toml"}
        from googleapiclient.http import MediaFileUpload

        target_folder_id = _resolve_target_folder(service, root_id, fp, category=category)
        q = f"name = '{fp.name}' and '{target_folder_id}' in parents and trashed = false"
        existing = service.files().list(q=q, fields="files(id, name, webViewLink, webContentLink)").execute().get("files", [])
        if existing:
            f0 = existing[0]
            fid = f0.get("id", "")
            return {
                "ok": True,
                "file_id": fid,
                "name": f0.get("name", fp.name),
                "view_url": f0.get("webViewLink", f"https://drive.google.com/file/d/{fid}/view"),
                "download_url": f0.get("webContentLink", f"https://drive.google.com/uc?id={fid}&export=download"),
            }

        mime_t, _ = mimetypes.guess_type(str(fp))
        if not mime_t:
            mime_t = "video/mp4" if fp.suffix.lower() == ".mp4" else "application/octet-stream"

        meta = {"name": fp.name, "parents": [target_folder_id]}
        if title:
            meta["description"] = str(title)[:500]
        media = MediaFileUpload(str(fp), mimetype=mime_t, resumable=True)
        created = service.files().create(
            body=meta,
            media_body=media,
            fields="id, name, webViewLink, webContentLink",
        ).execute()
        fid = created.get("id", "")
        return {
            "ok": True,
            "file_id": fid,
            "name": created.get("name", fp.name),
            "view_url": created.get("webViewLink", f"https://drive.google.com/file/d/{fid}/view"),
            "download_url": created.get("webContentLink", f"https://drive.google.com/uc?id={fid}&export=download"),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def upload_video_to_gdrive(video_path: str, title: str = "", category: str = "") -> Dict[str, str]:
    """Upload video MP4 kem theo file phu de (.srt) va am thanh (.mp3) cung ten (neu co) len Google Drive Pro."""
    vp = Path(str(video_path))
    res = upload_file_to_gdrive(str(vp), title=title, category=category)
    # Tu dong upload them file .srt va .mp3 di kem cung stem (neu co)
    try:
        for ext in [".srt", ".mp3", ".json"]:
            sidecar = vp.with_suffix(ext)
            if sidecar.exists() and sidecar.stat().st_size > 10:
                upload_file_to_gdrive(str(sidecar), title=title, category="assets" if ext in {".srt", ".mp3"} else "config")
    except Exception:
        pass
    return res


def list_gdrive_videos(limit: int = 40) -> List[Dict[str, str]]:
    """Lay danh sach tat ca video trong thu muc goc va cac thu muc con tren Google Drive Pro."""
    try:
        service, root_id = _build_service()
        if not service:
            return []
        # Lay ID thu muc goc + cac thu muc con cap 1
        folder_ids = [root_id]
        sub_q = f"'{root_id}' in parents and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        subs = service.files().list(q=sub_q, fields="files(id, name)").execute().get("files", [])
        folder_name_map = {root_id: "Gốc"}
        for s in subs:
            folder_ids.append(s["id"])
            folder_name_map[s["id"]] = s.get("name", "")

        parents_clause = " or ".join([f"'{fid}' in parents" for fid in folder_ids])
        q = f"({parents_clause}) and mimeType contains 'video/' and trashed = false"
        res = service.files().list(
            q=q,
            pageSize=limit,
            orderBy="createdTime desc",
            fields="files(id, name, size, parents, createdTime, webViewLink, webContentLink)",
        ).execute()
        out = []
        for f in res.get("files", []):
            fid = f.get("id", "")
            p_list = f.get("parents") or []
            f_label = folder_name_map.get(p_list[0], "Drive") if p_list else "Drive"
            out.append({
                "id": fid,
                "name": f.get("name", ""),
                "folder": f_label,
                "size_mb": round(int(f.get("size", 0)) / (1024 * 1024), 2) if f.get("size") else 0,
                "created": f.get("createdTime", ""),
                "view_url": f.get("webViewLink", f"https://drive.google.com/file/d/{fid}/view"),
                "download_url": f.get("webContentLink", f"https://drive.google.com/uc?id={fid}&export=download"),
            })
        return out
    except Exception:
        return []


def download_gdrive_video(file_id: str, dest_dir: str = "shared_videos") -> Optional[str]:
    """Tai video tu Google Drive ve may hien tai (nha / cong ty)."""
    try:
        service, _ = _build_service()
        if not service:
            return None
        from googleapiclient.http import MediaIoBaseDownload

        meta = service.files().get(fileId=file_id, fields="name").execute()
        fname = meta.get("name", f"{file_id}.mp4")
        out_dir = Path(dest_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        dest_p = out_dir / fname
        if dest_p.exists() and dest_p.stat().st_size > 15_000:
            return str(dest_p)

        req = service.files().get_media(fileId=file_id)
        fh = io.FileIO(str(dest_p), "wb")
        downloader = MediaIoBaseDownload(fh, req)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        fh.close()
        return str(dest_p) if dest_p.exists() else None
    except Exception:
        return None


def sync_all_local_assets_to_gdrive() -> Dict[str, int]:
    """Quet va dong bo toan bo video, audio, sub, logo va cau hinh trong may len Google Drive Pro."""
    uploaded = 0
    skipped = 0
    root = Path(__file__).resolve().parent.parent

    # 1. Cac thu muc chua video & tai nguyen
    scan_dirs = [
        (root / "shared_videos", "reels"),
        (root / "outputs", "remix"),
        (root / "output", "remix"),
        (root / "data", "config"),
    ]
    allowed_exts = {".mp4", ".mov", ".mkv", ".mp3", ".wav", ".srt", ".json"}
    for sdir, cat in scan_dirs:
        if not sdir.exists():
            continue
        for fp in sdir.rglob("*"):
            if not fp.is_file() or fp.suffix.lower() not in allowed_exts:
                continue
            if "_tmp_" in fp.name or "_sudo_branded" in fp.name:
                continue
            r = upload_file_to_gdrive(str(fp), category=cat if fp.suffix.lower() == ".mp4" else "")
            if r.get("ok"):
                uploaded += 1
            else:
                skipped += 1

    # 2. Cac file cau hinh & logo thuong hieu trong studio_all_in_one
    for cfg_name, cat in [
        ("sudo_logo_config.json", "config"),
        ("brand_logo_sudo_clean.png", "assets"),
        ("gsheet_webhook.json", "config"),
    ]:
        cp = root / "studio_all_in_one" / cfg_name
        if cp.exists():
            r = upload_file_to_gdrive(str(cp), category=cat)
            if r.get("ok"):
                uploaded += 1

    return {"uploaded": uploaded, "skipped": skipped}

# _OAUTH_GDRIVE_OVERRIDE_
def _read_gdrive_toml_dict():
    cfg = {}
    folder_id = ""
    try:
        import streamlit as st
        if "gdrive" in st.secrets:
            st_gd = dict(st.secrets["gdrive"])
            if st_gd.get("folder_id"):
                folder_id = str(st_gd["folder_id"]).strip()
            if st_gd.get("refresh_token") and st_gd.get("client_id") and st_gd.get("client_secret"):
                cfg = st_gd
    except Exception:
        pass

    if not (cfg.get("refresh_token") and cfg.get("client_id") and cfg.get("client_secret")):
        try:
            from studio_all_in_one.admin_config import get_secret as _ac_get_gd
            rt = _ac_get_gd("GDRIVE_REFRESH_TOKEN")
            cid = _ac_get_gd("GDRIVE_CLIENT_ID")
            csec = _ac_get_gd("GDRIVE_CLIENT_SECRET")
            fid = _ac_get_gd("GDRIVE_FOLDER_ID")
            if fid and not folder_id:
                folder_id = fid
            if rt and cid and csec:
                cfg = {
                    "auth_mode": "oauth_user",
                    "client_id": cid,
                    "client_secret": csec,
                    "refresh_token": rt,
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "folder_id": folder_id,
                }
        except Exception:
            pass

    if not cfg:
        for cand in [Path(".streamlit/secrets.toml"), Path(__file__).resolve().parent.parent / ".streamlit/secrets.toml"]:
            if cand.exists():
                raw = cand.read_text(encoding="utf-8-sig")
                parsed = {}
                try:
                    import tomllib
                    parsed = tomllib.loads(raw)
                except Exception:
                    try:
                        import tomli
                        parsed = tomli.loads(raw)
                    except Exception:
                        import toml
                        parsed = toml.loads(raw)
                if isinstance(parsed.get("gdrive"), dict):
                    cfg = dict(parsed["gdrive"])
                    if cfg.get("folder_id") and not folder_id:
                        folder_id = str(cfg["folder_id"]).strip()
                    break
    return cfg, folder_id


def _build_gdrive_oauth_or_sa_service():
    info, folder_id = _read_gdrive_toml_dict()
    if not info:
        return None, folder_id
    from googleapiclient.discovery import build
    if info.get("refresh_token") and info.get("client_id") and info.get("client_secret"):
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        creds = Credentials(
            token=None,
            refresh_token=info["refresh_token"],
            token_uri=info.get("token_uri", "https://oauth2.googleapis.com/token"),
            client_id=info["client_id"],
            client_secret=info["client_secret"],
            scopes=["https://www.googleapis.com/auth/drive"],
        )
        creds.refresh(Request())
        return build("drive", "v3", credentials=creds, cache_discovery=False), folder_id
    if info.get("client_email") and info.get("private_key"):
        from google.oauth2 import service_account
        creds = service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/drive"]
        )
        return build("drive", "v3", credentials=creds, cache_discovery=False), folder_id
    return None, folder_id


for _fn_name in ["_load_gdrive_cfg", "_get_gdrive_config", "load_gdrive_config"]:
    if _fn_name in globals():
        globals()[_fn_name] = _read_gdrive_toml_dict

for _bs_name in ["_build_service", "_get_drive_service", "_get_gdrive_service", "get_drive_service"]:
    if _bs_name in globals():
        globals()[_bs_name] = _build_gdrive_oauth_or_sa_service

# _TAB_FOLDER_ROUTING_SAFE_
from pathlib import Path as _SafeGdPath

_SAFE_TAB_SUBFOLDERS = {
    "tab6": "02_Videos_Remix_Tab6",
    "tab7": "01_Videos_Reels_Tab7",
    "tab8": "03_Videos_Shopee_Tab8",
}

def resolve_tab_gdrive_subfolder(tab_name: str, video_path: str = "") -> str:
    """Xac dinh ten thu muc con tren Google Drive theo tab xuat video."""
    key = (tab_name or "").strip().lower()
    if key in _SAFE_TAB_SUBFOLDERS:
        return _SAFE_TAB_SUBFOLDERS[key]
    low_name = _SafeGdPath(video_path).name.lower() if video_path else ""
    if "reel" in low_name or "fb" in low_name:
        return _SAFE_TAB_SUBFOLDERS["tab7"]
    if "shopee" in low_name or "sp_" in low_name:
        return _SAFE_TAB_SUBFOLDERS["tab8"]
    return _SAFE_TAB_SUBFOLDERS["tab6"]


# === TAB_ROUTED_UPLOAD_WRAPPER_START ===
from pathlib import Path as _GdRoutePath

_TAB_DRIVE_FOLDERS = {
    "tab6": "02_Videos_Remix_Tab6",
    "tab7": "01_Videos_Reels_Tab7",
    "tab8": "03_Videos_Shopee_Tab8",
}

def _normalize_tab_folder(source_tab: str = "", category: str = "", folder_name: str = "", path_str: str = "") -> str:
    if (folder_name or "").strip():
        return str(folder_name).strip()
    raw = f"{source_tab or ''} {category or ''}".strip().lower()
    for k, sub in _TAB_DRIVE_FOLDERS.items():
        if k in raw or sub.lower() in raw:
            return sub
    if "reel" in raw or "fb" in raw:
        return _TAB_DRIVE_FOLDERS["tab7"]
    if "shopee" in raw:
        return _TAB_DRIVE_FOLDERS["tab8"]
    if "remix" in raw:
        return _TAB_DRIVE_FOLDERS["tab6"]
    low_p = _GdRoutePath(path_str).name.lower() if path_str else ""
    if "reel" in low_p or "fb" in low_p:
        return _TAB_DRIVE_FOLDERS["tab7"]
    if "shopee" in low_p or "sp_" in low_p:
        return _TAB_DRIVE_FOLDERS["tab8"]
    return _TAB_DRIVE_FOLDERS["tab6"]

_orig_upload_video_to_gdrive = upload_video_to_gdrive

def upload_video_to_gdrive(
    video_path: str = "",
    title: str = "",
    category: str = "",
    source_tab: str = "",
    folder_name: str = "",
    file_path: str = "",
) -> dict:
    """Wrapper tuong thich ca tham so cu (video_path, title, category) va tham so moi (source_tab, folder_name, file_path)."""
    target_path = str(video_path or file_path or "").strip()
    if not target_path:
        return {"ok": False, "error": "Chua truyen duong dan file video."}
    p_obj = _GdRoutePath(target_path)
    if not p_obj.exists() or not p_obj.is_file():
        return {"ok": False, "error": f"Khong tim thay file video: {target_path}"}

    sub_folder = _normalize_tab_folder(
        source_tab=source_tab,
        category=category,
        folder_name=folder_name,
        path_str=target_path,
    )
    eff_category = (category or "").strip() or sub_folder
    try:
        res = _orig_upload_video_to_gdrive(str(p_obj), title=title, category=eff_category)
        if isinstance(res, dict):
            res.setdefault("folder_name", sub_folder)
            return res
        return {"ok": bool(res), "folder_name": sub_folder, "name": p_obj.name}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "folder_name": sub_folder}

def auto_sync_tab_video_to_gdrive(video_obj, tab_key: str = "tab6", only_recent_sec: int = 600) -> dict:
    """Tu dong day video moi xuat len dung thu muc con cua tab."""
    import time as _gd_t
    if not isinstance(video_obj, (str, _GdRoutePath)):
        return {}
    vp = _GdRoutePath(str(video_obj))
    if vp.suffix.lower() not in (".mp4", ".mov", ".mkv") or not vp.exists() or not vp.is_file():
        return {}
    if vp.stat().st_size < 10_000:
        return {}
    if only_recent_sec > 0 and (_gd_t.time() - vp.stat().st_mtime) > max(only_recent_sec, 1800):
        return {}
    try:
        import streamlit as _st_r
        synced = _st_r.session_state.setdefault("_gd_tab_synced_map", {})
        sig = f"{tab_key}:{vp.resolve()}:{int(vp.stat().st_mtime)}"
        if sig in synced:
            return synced[sig]
        out = upload_video_to_gdrive(video_path=str(vp), source_tab=tab_key)
        synced[sig] = out
        if out.get("ok"):
            _st_r.success(f"Đã đẩy video vào Google Drive / {out.get('folder_name', '')}: **{vp.name}**")
        elif out.get("error"):
            _st_r.warning(f"Chưa đẩy được lên Google Drive: {out.get('error')}")
        return out
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
# === TAB_ROUTED_UPLOAD_WRAPPER_END ===


# === FIX_EMPTY_FOLDER_ID_404_START ===
_DEFAULT_GDRIVE_ROOT_ID = "114bvAIpMuhkaxcAVDb9NZGG23gz2CRUE"

def _ensure_valid_root_folder_id(service, root_id: str = "") -> str:
    rid = str(root_id or "").strip()
    if not rid:
        try:
            from studio_all_in_one.admin_config import get_secret as _gs_fid
            rid = str(_gs_fid("GDRIVE_FOLDER_ID") or _gs_fid("FOLDER_ID") or "").strip()
        except Exception:
            pass
    if not rid:
        try:
            import streamlit as _st_fid
            if "gdrive" in _st_fid.secrets:
                rid = str(dict(_st_fid.secrets["gdrive"]).get("folder_id", "")).strip()
        except Exception:
            pass
    if not rid:
        rid = _DEFAULT_GDRIVE_ROOT_ID

    # Kiem tra xem rid co ton tai va truy cap duoc tren Drive khong; neu khong thi tim/tao AI_Video_Studio_Output
    try:
        meta = service.files().get(fileId=rid, fields="id, name, trashed").execute()
        if meta and not meta.get("trashed"):
            return meta["id"]
    except Exception:
        pass

    q_root = "name = 'AI_Video_Studio_Output' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    found = service.files().list(q=q_root, fields="files(id, name)", pageSize=1).execute().get("files", [])
    if found:
        return found[0]["id"]
    created = service.files().create(
        body={"name": "AI_Video_Studio_Output", "mimeType": "application/vnd.google-apps.folder"},
        fields="id",
    ).execute()
    return created["id"]

_prev_resolve_target_folder = _resolve_target_folder

def _resolve_target_folder(service, root_id: str, file_path, category: str = "") -> str:
    valid_root = _ensure_valid_root_folder_id(service, root_id)
    folder_id = _prev_resolve_target_folder(service, valid_root, file_path, category=category)
    if not str(folder_id or "").strip():
        # Fallback tao truc tiep thu muc con ben trong valid_root
        cat = str(category or "").strip().lower()
        if "02_videos_remix_tab6" in cat or "tab6" in cat or "remix" in cat:
            sub_n = "02_Videos_Remix_Tab6"
        elif "03_videos_shopee_tab8" in cat or "tab8" in cat or "shopee" in cat:
            sub_n = "03_Videos_Shopee_Tab8"
        else:
            sub_n = "01_Videos_Reels_Tab7"
        q_sub = f"'{valid_root}' in parents and name = '{sub_n}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        res_s = service.files().list(q=q_sub, fields="files(id)", pageSize=1).execute().get("files", [])
        if res_s:
            return res_s[0]["id"]
        c_sub = service.files().create(
            body={"name": sub_n, "mimeType": "application/vnd.google-apps.folder", "parents": [valid_root]},
            fields="id",
        ).execute()
        return c_sub["id"]
    return folder_id
# === FIX_EMPTY_FOLDER_ID_404_END ===


# === AUTO_AI_PRODUCT_FOLDER_BUNDLE_START ===
import base64 as _b64_ai
import json as _json_ai
import os as _os_ai
import re as _re_ai
import subprocess as _sp_ai
import tempfile as _tf_ai
import time as _tm_ai
import unicodedata as _ud_ai
import urllib.request as _ureq_ai
from datetime import datetime as _dt_ai
from pathlib import Path as _AiPath

_GENERIC_FILE_STEM_PAT = _re_ai.compile(
    r"^(fbreel|reel|remix|rmx|shopee|sp|video|vid|out|output|final|clip|trim|merged|export)[-_0-9a-f]*$",
    flags=_re_ai.IGNORECASE,
)

_BANNED_VAGUE_PRODUCT_NAMES = {
    "san pham hot trend",
    "san pham tien ich",
    "review san pham",
    "san pham gia dung",
    "san pham ban chay",
    "san pham moi",
    "do gia dung",
    "video review",
}

def _strip_accents_lower(s: str) -> str:
    s = str(s or "").strip().replace("đ", "d").replace("Đ", "D")
    s = _ud_ai.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    return _re_ai.sub(r"\s+", " ", s).strip().lower()

def _is_generic_code_name(name: str) -> bool:
    s = str(name or "").strip()
    if not s:
        return True
    if _GENERIC_FILE_STEM_PAT.match(s):
        return True
    if _strip_accents_lower(s) in _BANNED_VAGUE_PRODUCT_NAMES:
        return True
    return False

def _clean_srt_to_plain_text(raw_srt: str) -> str:
    lines = []
    for ln in str(raw_srt or "").splitlines():
        s = ln.strip()
        if not s or s.isdigit():
            continue
        if "-->" in s or s.startswith("[Script Info]") or s.startswith("Format:") or s.startswith("Style:"):
            continue
        if s.startswith("Dialogue:"):
            parts = s.split(",", 9)
            if len(parts) >= 10:
                s = _re_ai.sub(r"\{[^}]*\}", "", parts[9]).replace("\\N", " ").strip()
        s = _re_ai.sub(r"<[^>]+>", "", s).strip()
        if s:
            lines.append(s)
    return " ".join(lines)

def _resolve_gemini_api_key_safe() -> str:
    """Lay GEMINI_API_KEY an toan ca trong main thread lan background thread."""
    try:
        from studio_all_in_one.admin_config import get_secret as _gs_gem
        k = str(_gs_gem("GEMINI_API_KEY") or "").strip()
        if k:
            return k
    except Exception:
        pass
    for env_k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        v = (_os_ai.environ.get(env_k) or "").strip()
        if v:
            return v
    # Doc du phong tu .streamlit/secrets.toml neu thread khong co Streamlit context
    sec_toml = _AiPath(".streamlit/secrets.toml")
    if sec_toml.exists():
        try:
            raw_t = sec_toml.read_text(encoding="utf-8", errors="ignore")
            m = _re_ai.search(r'GEMINI_API_KEY\s*=\s*["\']([^"\']+)["\']', raw_t)
            if m:
                return m.group(1).strip()
        except Exception:
            pass
    return ""

def _flatten_session_text_value(val, depth: int = 0) -> str:
    """Trich text tu str, list phan doan, hoac dict kich ban/sub trong session_state."""
    if depth > 3 or val is None:
        return ""
    if isinstance(val, (str, int, float)):
        s = str(val).strip()
        return _clean_srt_to_plain_text(s) if "-->" in s else s
    if isinstance(val, list):
        parts = [_flatten_session_text_value(x, depth + 1) for x in val[:40]]
        return " ".join(p for p in parts if p)
    if isinstance(val, dict):
        parts = []
        for dk, dv in val.items():
            if any(t in str(dk).lower() for t in ("text", "sub", "line", "script", "voice", "caption", "title", "content", "noi_dung")):
                t_val = _flatten_session_text_value(dv, depth + 1)
                if t_val:
                    parts.append(t_val)
        return " ".join(parts)
    return ""

def _ai_clean_folder_label(raw: str, fallback: str = "Video_San_Pham") -> str:
    s = str(raw or "").strip()
    if not s or _is_generic_code_name(s):
        return fallback
    s = _re_ai.sub(r'[\\/:*?"<>|]+', " ", s)
    s = _re_ai.sub(r"\s+", " ", s).strip()
    return s[:68] if s else fallback

def _ai_slug_stem(raw: str, fallback: str = "video_san_pham") -> str:
    s = str(raw or "").strip()
    if not s or _is_generic_code_name(s):
        return fallback
    s = s.replace("đ", "d").replace("Đ", "D")
    s = _ud_ai.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = _re_ai.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_")
    return s[:48].strip("_") or fallback

def _extract_context_from_session_and_sidecars(vp: _AiPath) -> dict:
    """Gom toan bo phu de (.srt/.ass), danh sach phan doan trong session_state, va API key."""
    ctx = {
        "product_name": "",
        "script_or_sub": "",
        "existing_title": "",
        "existing_caption": "",
        "existing_comment": "",
        "existing_hashtags": "",
        "product_url": "",
        "gemini_api_key": _resolve_gemini_api_key_safe(),
    }
    sub_chunks = []

    # 1. File phu de cung ten voi video
    for ext in (".srt", ".ass", ".txt", ".json"):
        sc = vp.with_suffix(ext)
        if sc.exists() and sc.is_file() and sc.stat().st_size < 100_000:
            try:
                raw_c = sc.read_text(encoding="utf-8", errors="ignore").strip()
                if raw_c:
                    cleaned = _clean_srt_to_plain_text(raw_c) if ext in (".srt", ".ass") else raw_c
                    sub_chunks.append(cleaned[:3000])
            except Exception:
                pass

    # 2. Quet sau file .srt/.ass moi tao trong vong 10 phut quanh thoi diem xuat video
    if not sub_chunks:
        try:
            v_mtime = vp.stat().st_mtime
            cand_files = []
            for base_d in (vp.parent, _AiPath("output"), _AiPath("outputs"), _AiPath("fb_reels_out"), _AiPath("temp"), _AiPath("tmp"), _AiPath("srt")):
                if not base_d.exists():
                    continue
                for sf in base_d.rglob("*.srt"):
                    try:
                        st_s = sf.stat()
                        if abs(st_s.st_mtime - v_mtime) <= 600 and st_s.st_size > 12:
                            cand_files.append((abs(st_s.st_mtime - v_mtime), sf))
                    except Exception:
                        continue
            cand_files.sort(key=lambda x: x[0])
            for _, sf in cand_files[:2]:
                cleaned = _clean_srt_to_plain_text(sf.read_text(encoding="utf-8", errors="ignore"))
                if cleaned:
                    sub_chunks.append(cleaned[:3000])
        except Exception:
            pass

    # 3. Quet st.session_state (bao gom ca list/dict phan doan sub & voice)
    try:
        import streamlit as _st_ai
        for k, v in _st_ai.session_state.items():
            kl = str(k).lower()
            if isinstance(v, (str, int, float)):
                sv = str(v).strip()
                if not sv or len(sv) > 8000:
                    continue
                if not ctx["product_name"] and any(t in kl for t in ("product_name", "ten_sp", "tensp", "prod_name", "item_name", "sp_name", "ten_san_pham")):
                    if not _is_generic_code_name(sv):
                        ctx["product_name"] = sv
                elif not ctx["existing_title"] and any(t in kl for t in ("video_title", "post_title", "tieu_de", "tieude", "hook_text", "headline")):
                    if not _is_generic_code_name(sv):
                        ctx["existing_title"] = sv
                elif not ctx["existing_caption"] and any(t in kl for t in ("caption", "noi_dung", "noidung", "description", "mo_ta")):
                    ctx["existing_caption"] = sv
                elif not ctx["existing_comment"] and any(t in kl for t in ("comment", "cmt", "binh_luan", "binhluan", "pin_cmt")):
                    ctx["existing_comment"] = sv
                elif not ctx["existing_hashtags"] and any(t in kl for t in ("hashtag", "tags")):
                    ctx["existing_hashtags"] = sv
                elif not ctx["product_url"] and any(t in kl for t in ("aff_link", "affiliate", "product_url", "product_link", "shopee_link", "link_sp")):
                    if sv.startswith("http"):
                        ctx["product_url"] = sv
                elif any(t in kl for t in ("script", "kich_ban", "kichban", "sub", "srt", "voice", "tts", "narration", "loi_thoai", "prompt", "topic", "chu_de")):
                    cleaned_sv = _clean_srt_to_plain_text(sv) if "-->" in sv else sv
                    if len(cleaned_sv) >= 6:
                        sub_chunks.append(cleaned_sv[:2200])
            elif isinstance(v, (list, dict)) and any(t in kl for t in ("script", "kich_ban", "sub", "srt", "voice", "segment", "phan_doan", "lines", "cap")):
                flat = _flatten_session_text_value(v)
                if len(flat) >= 8:
                    sub_chunks.append(flat[:2500])
    except Exception:
        pass

    ctx["script_or_sub"] = "\n".join(dict.fromkeys(sub_chunks))[:4000]
    return ctx

def _extract_video_media_clues(vp: _AiPath) -> tuple[list[str], str]:
    """Trich 3 khung hinh (.jpg) + 12 giay am thanh dau (.mp3) de Gemini nghe & nhin san pham neu thieu text."""
    frames = []
    audio_b64 = ""
    try:
        with _tf_ai.TemporaryDirectory() as td:
            for idx, ts in enumerate(("00:00:01", "00:00:04", "00:00:08")):
                jpg_p = _AiPath(td) / f"f_{idx}.jpg"
                cmd = [
                    "ffmpeg", "-y", "-ss", ts, "-i", str(vp),
                    "-frames:v", "1", "-q:v", "5", "-vf", "scale=540:-1", str(jpg_p)
                ]
                _sp_ai.run(cmd, stdout=_sp_ai.DEVNULL, stderr=_sp_ai.DEVNULL, timeout=10)
                if jpg_p.exists() and jpg_p.stat().st_size > 1000:
                    frames.append(_b64_ai.b64encode(jpg_p.read_bytes()).decode("ascii"))

            mp3_p = _AiPath(td) / "voice_sample.mp3"
            cmd_a = [
                "ffmpeg", "-y", "-i", str(vp), "-t", "14",
                "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", str(mp3_p)
            ]
            _sp_ai.run(cmd_a, stdout=_sp_ai.DEVNULL, stderr=_sp_ai.DEVNULL, timeout=12)
            if mp3_p.exists() and 2000 < mp3_p.stat().st_size < 500_000:
                audio_b64 = _b64_ai.b64encode(mp3_p.read_bytes()).decode("ascii")
    except Exception:
        pass
    return frames, audio_b64

def _generate_post_pack_with_gemini(vp: _AiPath, ctx: dict) -> dict:
    """Loc chinh xac ten san pham tu phu de/am thanh/hinh anh video va viet tron bo content."""
    clean_prod = ctx.get("product_name") or ctx.get("existing_title") or ""
    if _is_generic_code_name(clean_prod):
        clean_prod = ""

    sub_text = (ctx.get("script_or_sub") or "").strip()

    heuristic_name = clean_prod
    if not heuristic_name and sub_text:
        first_sentence = _re_ai.split(r"[.!?\n]", sub_text)[0].strip()
        words = [w for w in first_sentence.split() if len(w) > 1][:6]
        if words:
            heuristic_name = " ".join(words).capitalize()

    result = {
        "product_name": heuristic_name or f"Video_{vp.stem}",
        "title": ctx.get("existing_title") if not _is_generic_code_name(ctx.get("existing_title", "")) else (sub_text[:70] if sub_text else "Trải nghiệm thực tế sản phẩm cực hữu ích này!"),
        "caption": ctx.get("existing_caption") or (sub_text[:300] if sub_text else "Dùng thực tế rồi mới thấy giải quyết được bao nhiêu bất tiện hằng ngày. Nhỏ gọn, dễ dùng mà hiệu quả rõ rệt luôn mọi người ạ!"),
        "comment": ctx.get("existing_comment") or f"Link sản phẩm chính hãng mình để sẵn ở giỏ hàng / bình luận này cho mọi người tham khảo nhé: {ctx.get('product_url') or '(Gắn link sản phẩm tại đây)'}",
        "hashtags": ctx.get("existing_hashtags") or "#reviewchantat #giadinhsudo #gocreview #hangtotgiatot #xuhuong #shopeevideo",
        "product_url": ctx.get("product_url") or "",
    }

    api_key = (ctx.get("gemini_api_key") or _resolve_gemini_api_key_safe()).strip()
    if not api_key:
        return result

    frames_b64, audio_b64 = ([], "")
    if not clean_prod and len(sub_text) < 25:
        frames_b64, audio_b64 = _extract_video_media_clues(vp)

    prompt = (
        "Bạn là chuyên gia phân tích nội dung video review & viết bài bán hàng (Facebook Reels, TikTok, Shopee Video).\n"
        "NHIỆM VỤ SỐ 1 (QUAN TRỌNG NHẤT): Đọc kỹ PHỤ ĐỀ / LỜI THOẠI dưới đây, nghe đoạn âm thanh giọng đọc đính kèm (nếu có) và nhìn khung hình sản phẩm để LỌC RA ĐÚNG TÊN SẢN PHẨM CỤ THỂ đang được review trong video (ví dụ: 'Máy hút bụi cầm tay không dây', 'Sáp thơm phòng Nhật Bản', 'Kệ gia vị xoay 360 độ').\n\n"
        "QUY TẮC BẮT BUỘC VỀ TÊN SẢN PHẨM (product_name):\n"
        "- Phải gọi đúng tên món đồ/thiết bị được nhắc trong phụ đề hoặc giọng đọc/hình ảnh (3-8 từ tiếng Việt có dấu).\n"
        "- TUYỆT ĐỐI CẤM đặt các cụm chung chung vô nghĩa như: 'Sản phẩm hot trend', 'Sản phẩm tiện ích', 'Review sản phẩm', 'Đồ gia dụng', hoặc mã file như 'fbreel_...'.\n\n"
        "DỮ LIỆU ĐẦU VÀO TỪ VIDEO:\n"
        f"- Tên sản phẩm gợi ý sẵn: {clean_prod or '(Chưa có — hãy lọc trực tiếp từ phụ đề/âm thanh/khung hình)'}\n"
        f"- PHỤ ĐỀ / LỜI THOẠI / KỊCH BẢN TRONG VIDEO:\n{sub_text or '(Chưa có file text phụ đề — hãy nghe file âm thanh giọng đọc và nhìn 3 khung hình đính kèm để lấy đúng tên sản phẩm)'}\n"
        f"- Link sản phẩm: {ctx.get('product_url') or '(Chưa gắn link)'}\n\n"
        "Trả về DUY NHẤT 1 object JSON hợp lệ với đúng 5 khóa:\n"
        "1. product_name: Tên sản phẩm cụ thể lọc từ phụ đề/giọng đọc/hình ảnh.\n"
        "2. title: Câu Hook giật tít 3 giây đầu (đánh trúng nỗi đau hoặc sự bất ngờ khi dùng sản phẩm này, dưới 15 từ).\n"
        "3. caption: Đoạn chia sẻ trải nghiệm thật 3-4 câu tự nhiên (vấn đề gặp phải -> trải nghiệm thực tế sản phẩm -> lợi ích nổi bật -> kêu gọi hành động), có emoji tinh tế.\n"
        "4. comment: Bình luận ghim (CMT) điều hướng người mua bấm vào giỏ hàng / link sản phẩm.\n"
        "5. hashtags: 6-8 hashtag chuẩn SEO đúng tên sản phẩm + #giadinhsudo #reviewchantat #xuhuong."
    )

    parts = [{"text": prompt}]
    for fb in frames_b64:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": fb}})
    if audio_b64:
        parts.append({"inline_data": {"mime_type": "audio/mp3", "data": audio_b64}})

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
    }

    for model_name in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash"):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
            req = _ureq_ai.Request(
                url,
                data=_json_ai.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with _ureq_ai.urlopen(req, timeout=30) as resp:
                body = _json_ai.loads(resp.read().decode("utf-8"))
            raw_txt = body["candidates"][0]["content"]["parts"][0]["text"].strip()
            raw_txt = _re_ai.sub(r"^```(?:json)?|```$", "", raw_txt, flags=_re_ai.MULTILINE).strip()
            parsed = _json_ai.loads(raw_txt)
            if isinstance(parsed, dict):
                for k in ("product_name", "title", "caption", "comment", "hashtags"):
                    val = str(parsed.get(k, "")).strip()
                    if val and not _is_generic_code_name(val):
                        result[k] = val
                break
        except Exception:
            continue

    return result

def save_auto_ai_product_bundle_to_gdrive(video_path: str, source_tab: str = "tab6") -> dict:
    """Tu dong loc ten san pham tu phu de/am thanh/video + sinh content AI + tao folder ten san pham tren Google Drive."""
    vp = _AiPath(str(video_path or "").strip())
    if not vp.exists() or not vp.is_file():
        return {"ok": False, "error": f"Khong tim thay file video: {video_path}"}

    try:
        service, raw_root_id = _build_service()
        if not service:
            return {"ok": False, "error": "Chua ket noi duoc Google Drive OAuth Pro"}
        root_id = _ensure_valid_root_folder_id(service, raw_root_id) if "_ensure_valid_root_folder_id" in globals() else raw_root_id

        t_low = (source_tab or "").strip().lower()
        name_low = vp.name.lower()
        if "tab7" in t_low or "reel" in t_low or name_low.startswith("fbreel"):
            tab_sub = "01_Videos_Reels_Tab7"
        elif "tab8" in t_low or "shopee" in t_low or name_low.startswith("shopee"):
            tab_sub = "03_Videos_Shopee_Tab8"
        else:
            tab_sub = "02_Videos_Remix_Tab6"

        tab_folder_id = _get_or_create_subfolder(service, root_id, tab_sub)

        ctx = _extract_context_from_session_and_sidecars(vp)
        pack = _generate_post_pack_with_gemini(vp, ctx)

        folder_label = _ai_clean_folder_label(pack["product_name"], fallback=f"Video_{vp.stem}")
        ts_tag = _dt_ai.now().strftime("%d-%m_%H%M")
        prod_folder_name = f"{folder_label} ({ts_tag})"
        prod_folder_id = _get_or_create_subfolder(service, tab_folder_id, prod_folder_name)

        stem = _ai_slug_stem(pack["product_name"], fallback=vp.stem)
        video_drive_name = f"{stem}_{_dt_ai.now().strftime('%H%M')}{vp.suffix}"
        txt_drive_name = f"{stem}_{_dt_ai.now().strftime('%H%M')}.txt"

        txt_content = [
            f"TÊN SẢN PHẨM: {pack['product_name']}",
            f"THỜI GIAN TẠO: {_dt_ai.now().strftime('%Y-%m-%d %H:%M:%S')}",
        ]
        if pack.get("product_url"):
            txt_content.append(f"LINK SẢN PHẨM: {pack['product_url']}")
        txt_content.extend([
            "=" * 50,
            "1. TIÊU ĐỀ / HOOK VIDEO:",
            pack["title"],
            "",
            "2. CAPTION MÔ TẢ BÀI ĐĂNG:",
            pack["caption"],
            "",
            "3. BÌNH LUẬN GHIM (CMT):",
            pack["comment"],
            "",
            "4. HASHTAG:",
            pack["hashtags"],
        ])

        local_txt = vp.parent / txt_drive_name
        local_txt.write_text("\n".join(txt_content) + "\n", encoding="utf-8")

        from googleapiclient.http import MediaFileUpload as _AiMedia
        import mimetypes as _ai_mime

        def _upload_item(local_f: _AiPath, d_name: str, fallback_mime: str):
            mt, _ = _ai_mime.guess_type(str(local_f))
            mt = mt or fallback_mime
            safe_n = d_name.replace("'", "\\'")
            q = f"name = '{safe_n}' and '{prod_folder_id}' in parents and trashed = false"
            ex = service.files().list(q=q, fields="files(id, name, webViewLink)").execute().get("files", [])
            media = _AiMedia(str(local_f), mimetype=mt, resumable=True)
            if ex:
                return service.files().update(fileId=ex[0]["id"], media_body=media, fields="id, name, webViewLink").execute()
            return service.files().create(
                body={"name": d_name, "parents": [prod_folder_id]},
                media_body=media,
                fields="id, name, webViewLink",
            ).execute()

        up_v = _upload_item(vp, video_drive_name, "video/mp4")
        up_t = _upload_item(local_txt, txt_drive_name, "text/plain; charset=utf-8")

        return {
            "ok": True,
            "folder_name": f"{tab_sub} / {prod_folder_name}",
            "product_folder": prod_folder_name,
            "folder_url": f"https://drive.google.com/drive/folders/{prod_folder_id}",
            "video_name": up_v.get("name", video_drive_name),
            "txt_name": up_t.get("name", txt_drive_name),
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

_prev_upload_video_before_ai_bundle = upload_video_to_gdrive

def upload_video_to_gdrive(
    video_path: str = "",
    title: str = "",
    category: str = "",
    source_tab: str = "",
    folder_name: str = "",
    file_path: str = "",
) -> dict:
    target = str(video_path or file_path or "").strip()
    if target and _AiPath(target).exists():
        tab_hint = source_tab or category or folder_name or "tab6"
        res = save_auto_ai_product_bundle_to_gdrive(target, source_tab=tab_hint)
        if res.get("ok"):
            return res
    return _prev_upload_video_before_ai_bundle(
        video_path=video_path,
        title=title,
        category=category,
        source_tab=source_tab,
        folder_name=folder_name,
        file_path=file_path,
    )
# === AUTO_AI_PRODUCT_FOLDER_BUNDLE_END ===


# === STRICT_TAB_DRIVE_ROUTING_START ===
import os as _sr_os
import threading as _sr_th
import time as _sr_tm
from pathlib import Path as _SrPath

_GLOBAL_UPLOADED_VIDEO_PATHS = set()
_GLOBAL_UPLOAD_ROUTE_LOCK = _sr_th.Lock()

def _resolve_strict_tab_folder(source_tab: str, vp: _SrPath) -> tuple[str, str]:
    """Phan loai chinh xac 1 folder duy nhat tren Google Drive theo dung tab tao video."""
    t_low = str(source_tab or "").strip().lower()
    full_low = f"{t_low} {str(vp).lower()}"

    # Uu tien nhan dien theo source_tab truyen vao truoc, sau do moi xet ten file/thu muc
    if any(k in t_low for k in ("tab7", "tab2", "reel", "fb")):
        return "tab2", "02_Auto_Facebook_Reels"
    if any(k in t_low for k in ("tab8", "tab3", "shopee")):
        return "tab3", "03_Auto_Shopee_Video"
    if any(k in t_low for k in ("tab6", "tab1", "remix")):
        return "tab1", "01_Remix_Video_AI"

    # Neu source_tab de trong -> phan loai theo duong dan/ten file video
    if any(k in full_low for k in ("fbreel", "fb_reels", "reels")):
        return "tab2", "02_Auto_Facebook_Reels"
    if any(k in full_low for k in ("shopee", "sp8", "sp_")):
        return "tab3", "03_Auto_Shopee_Video"
    return "tab1", "01_Remix_Video_AI"

# Ghi de ham phan loai thu muc tab trong _get_or_create_subfolder neu ten cu duoc goi
if "_get_or_create_subfolder" in globals() and not getattr(_get_or_create_subfolder, "_strict_tab_renamed", False):
    _orig_get_sub_sr = _get_or_create_subfolder
    _TAB_FOLDER_RENAME_MAP = {
        "02_Videos_Remix_Tab6": "01_Remix_Video_AI",
        "01_Videos_Reels_Tab7": "02_Auto_Facebook_Reels",
        "03_Videos_Shopee_Tab8": "03_Auto_Shopee_Video",
    }

    def _get_or_create_subfolder(service, parent_id: str, folder_name: str):
        mapped = _TAB_FOLDER_RENAME_MAP.get(str(folder_name).strip(), folder_name)
        return _orig_get_sub_sr(service, parent_id, mapped)

    _get_or_create_subfolder._strict_tab_renamed = True

# Khoa chong day trung 1 video sang nhieu thu muc tab khac nhau
if "save_auto_ai_product_bundle_to_gdrive" in globals():
    _orig_save_bundle_sr = save_auto_ai_product_bundle_to_gdrive

    def save_auto_ai_product_bundle_to_gdrive(video_path: str, source_tab: str = "tab1") -> dict:
        vp = _SrPath(str(video_path or "").strip())
        if not vp.exists():
            return {"ok": False, "error": f"Khong tim thay file: {video_path}"}
        canon_key = f"{vp.resolve()}:{int(vp.stat().st_mtime)}"
        with _GLOBAL_UPLOAD_ROUTE_LOCK:
            if canon_key in _GLOBAL_UPLOADED_VIDEO_PATHS:
                return {"ok": True, "skipped": True, "reason": "Video da duoc dong bo vao dung thu muc tab truoc do"}
            _GLOBAL_UPLOADED_VIDEO_PATHS.add(canon_key)
        norm_tab, _ = _resolve_strict_tab_folder(source_tab, vp)
        res = _orig_save_bundle_sr(str(vp), source_tab=norm_tab)
        if not res.get("ok"):
            with _GLOBAL_UPLOAD_ROUTE_LOCK:
                _GLOBAL_UPLOADED_VIDEO_PATHS.discard(canon_key)
        return res

# Chi quet file thuoc dung thu muc/prefix cua tab dang chay (khong quet lan sang video cua tab khac)
def scan_and_enqueue_recent_tab_video(tab_key: str = "tab2", only_recent_sec: int = 900) -> dict:
    now = _sr_tm.time()
    if "_BG_SCAN_LAST_TS" in globals():
        if (now - _BG_SCAN_LAST_TS.get(tab_key, 0.0)) < 10.0:
            return {}
        _BG_SCAN_LAST_TS[tab_key] = now

    norm_tab, _ = _resolve_strict_tab_folder(tab_key, _SrPath("dummy.mp4"))
    scan_dirs = [
        _SrPath("fb_reels_out"),
        _SrPath("output"),
        _SrPath("outputs"),
        _SrPath("studio_all_in_one/output"),
        _SrPath("studio_all_in_one/outputs"),
        _SrPath("data/output"),
    ]
    newest_p = None
    newest_m = 0.0
    for d in scan_dirs:
        if not d.exists() or not d.is_dir():
            continue
        try:
            with _sr_os.scandir(d) as it:
                for entry in it:
                    if not entry.is_file() or not entry.name.lower().endswith((".mp4", ".mov")):
                        continue
                    ep = _SrPath(entry.path)
                    owner_tab, _ = _resolve_strict_tab_folder("", ep)
                    if owner_tab != norm_tab:
                        continue
                    st_e = entry.stat()
                    if st_e.st_size < 10_000:
                        continue
                    if (now - st_e.st_mtime) <= only_recent_sec and st_e.st_mtime > newest_m:
                        newest_m = st_e.st_mtime
                        newest_p = ep
        except Exception:
            continue
    if newest_p is not None and "enqueue_background_gdrive_sync" in globals():
        return enqueue_background_gdrive_sync(str(newest_p), tab_key=norm_tab, only_recent_sec=only_recent_sec)
    return {}
# === STRICT_TAB_DRIVE_ROUTING_END ===


# === DOUYIN_TAB4_DRIVE_ROUTE_START ===
if "_resolve_strict_tab_folder" in globals():
    _orig_resolve_tab_for_dy = _resolve_strict_tab_folder

    def _resolve_strict_tab_folder(source_tab: str, vp):
        t_low = str(source_tab or "").strip().lower()
        f_low = f"{t_low} {str(vp).lower()}"
        if "tab4" in t_low or "douyin" in f_low:
            return "tab4", "04_Douyin_Viet_Hoa"
        return _orig_resolve_tab_for_dy(source_tab, vp)
# === DOUYIN_TAB4_DRIVE_ROUTE_END ===


# === FULL_TIMESTAMP_AND_RELIABLE_SYNC_START ===
import os as _ft_os
import tempfile as _ft_tf
import threading as _ft_th
import time as _ft_tm
from datetime import datetime as _ft_dt, timezone as _ft_tz, timedelta as _ft_td
from pathlib import Path as _FtPath

_VN_TZ = _ft_tz(_ft_td(hours=7))

def _now_vn_str(fmt: str) -> str:
    return _ft_dt.now(_VN_TZ).strftime(fmt)

# 1. Ghi de ham dong goi len Google Drive voi day du Ngay-Thang-Nam + Gio:Phut cho ca Folder lan File
if "save_auto_ai_product_bundle_to_gdrive" in globals():
    _orig_bundle_before_ft = save_auto_ai_product_bundle_to_gdrive

    def save_auto_ai_product_bundle_to_gdrive(video_path: str, source_tab: str = "tab2") -> dict:
        vp = _FtPath(str(video_path or "").strip())
        if not vp.exists() or not vp.is_file():
            return {"ok": False, "error": f"Khong tim thay file video: {video_path}"}

        try:
            service, raw_root_id = _build_service()
            if not service:
                return {"ok": False, "error": "Chua ket noi duoc Google Drive OAuth Pro"}
            root_id = (
                _ensure_valid_root_folder_id(service, raw_root_id)
                if "_ensure_valid_root_folder_id" in globals()
                else raw_root_id
            )

            if "_resolve_strict_tab_folder" in globals():
                _, tab_sub = _resolve_strict_tab_folder(source_tab, vp)
            else:
                tab_sub = "02_Auto_Facebook_Reels"

            tab_folder_id = _get_or_create_subfolder(service, root_id, tab_sub)

            ctx = _extract_context_from_session_and_sidecars(vp) if "_extract_context_from_session_and_sidecars" in globals() else {}
            pack = _generate_post_pack_with_gemini(vp, ctx) if "_generate_post_pack_with_gemini" in globals() else {
                "product_name": vp.stem,
                "title": vp.stem,
                "caption": "",
                "comment": "",
                "hashtags": "",
            }

            folder_label = (
                _ai_clean_folder_label(pack["product_name"], fallback=f"Video_{vp.stem}")
                if "_ai_clean_folder_label" in globals()
                else pack["product_name"]
            )
            date_folder_tag = _now_vn_str("%d-%m-%Y %Hh%M")
            prod_folder_name = f"{folder_label} ({date_folder_tag})"
            prod_folder_id = _get_or_create_subfolder(service, tab_folder_id, prod_folder_name)

            stem = (
                _ai_slug_stem(pack["product_name"], fallback=vp.stem)
                if "_ai_slug_stem" in globals()
                else vp.stem
            )
            file_dt_tag = _now_vn_str("%d-%m-%Y_%Hh%M")
            video_drive_name = f"{stem}_{file_dt_tag}{vp.suffix}"
            txt_drive_name = f"{stem}_{file_dt_tag}.txt"

            txt_content = [
                f"TÊN SẢN PHẨM: {pack['product_name']}",
                f"NGÀY GIỜ TẠO: {_now_vn_str('%d/%m/%Y %H:%M:%S')}",
            ]
            if pack.get("product_url"):
                txt_content.append(f"LINK SẢN PHẨM: {pack['product_url']}")
            txt_content.extend([
                "=" * 50,
                "1. TIÊU ĐỀ / HOOK VIDEO:",
                pack.get("title", ""),
                "",
                "2. CAPTION MÔ TẢ BÀI ĐĂNG:",
                pack.get("caption", ""),
                "",
                "3. BÌNH LUẬN GHIM (CMT):",
                pack.get("comment", ""),
                "",
                "4. HASHTAG:",
                pack.get("hashtags", ""),
            ])

            local_txt = vp.parent / txt_drive_name
            local_txt.write_text("\n".join(txt_content) + "\n", encoding="utf-8")

            from googleapiclient.http import MediaFileUpload as _FtMedia
            import mimetypes as _ft_mime

            def _upload_one(local_f: _FtPath, d_name: str, fallback_mime: str):
                mt, _ = _ft_mime.guess_type(str(local_f))
                mt = mt or fallback_mime
                safe_n = d_name.replace("'", "\\'")
                q = f"name = '{safe_n}' and '{prod_folder_id}' in parents and trashed = false"
                ex = service.files().list(q=q, fields="files(id, name, webViewLink)").execute().get("files", [])
                media = _FtMedia(str(local_f), mimetype=mt, resumable=True)
                if ex:
                    return service.files().update(fileId=ex[0]["id"], media_body=media, fields="id, name, webViewLink").execute()
                return service.files().create(
                    body={"name": d_name, "parents": [prod_folder_id]},
                    media_body=media,
                    fields="id, name, webViewLink",
                ).execute()

            up_v = _upload_one(vp, video_drive_name, "video/mp4")
            up_t = _upload_one(local_txt, txt_drive_name, "text/plain; charset=utf-8")

            return {
                "ok": True,
                "folder_name": f"{tab_sub} / {prod_folder_name}",
                "product_folder": prod_folder_name,
                "folder_url": f"https://drive.google.com/drive/folders/{prod_folder_id}",
                "video_name": up_v.get("name", video_drive_name),
                "txt_name": up_t.get("name", txt_drive_name),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

# 2. Mo rong quet ca thu muc tam (temp) & dam bao thread upload khong bi ngat ngang
def scan_and_enqueue_recent_tab_video(tab_key: str = "tab2", only_recent_sec: int = 1800) -> dict:
    now = _ft_tm.time()
    if "_BG_SCAN_LAST_TS" in globals():
        if (now - _BG_SCAN_LAST_TS.get(tab_key, 0.0)) < 6.0:
            return {}
        _BG_SCAN_LAST_TS[tab_key] = now

    if "_resolve_strict_tab_folder" in globals():
        norm_tab, _ = _resolve_strict_tab_folder(tab_key, _FtPath("dummy.mp4"))
    else:
        norm_tab = tab_key

    tmp_root = _FtPath(_ft_tf.gettempdir())
    scan_dirs = [
        _FtPath("fb_reels_out"),
        _FtPath("output"),
        _FtPath("outputs"),
        _FtPath("output/douyin_out"),
        _FtPath("studio_all_in_one/output"),
        _FtPath("studio_all_in_one/outputs"),
        _FtPath("data/output"),
        tmp_root,
    ]
    newest_p = None
    newest_m = 0.0
    for d in scan_dirs:
        if not d.exists() or not d.is_dir():
            continue
        try:
            with _ft_os.scandir(d) as it:
                for entry in it:
                    if not entry.is_file() or not entry.name.lower().endswith((".mp4", ".mov")):
                        continue
                    low_n = entry.name.lower()
                    if low_n.startswith(("dy_src_", "raw_", "input_", "upload_")):
                        continue
                    ep = _FtPath(entry.path)
                    if "_resolve_strict_tab_folder" in globals():
                        owner_tab, _ = _resolve_strict_tab_folder("", ep)
                        if owner_tab != norm_tab:
                            continue
                    st_e = entry.stat()
                    if st_e.st_size < 50_000:
                        continue
                    if (now - st_e.st_mtime) <= only_recent_sec and st_e.st_mtime > newest_m:
                        newest_m = st_e.st_mtime
                        newest_p = ep
        except Exception:
            continue

    if newest_p is not None and "enqueue_background_gdrive_sync" in globals():
        return enqueue_background_gdrive_sync(str(newest_p), tab_key=norm_tab, only_recent_sec=only_recent_sec)
    return {}
# === FULL_TIMESTAMP_AND_RELIABLE_SYNC_END ===
