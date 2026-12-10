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
import re as _re_ai
import subprocess as _sp_ai
import tempfile as _tf_ai
import unicodedata as _ud_ai
import urllib.request as _ureq_ai
from datetime import datetime as _dt_ai
from pathlib import Path as _AiPath

_GENERIC_FILE_STEM_PAT = _re_ai.compile(
    r"^(fbreel|reel|remix|rmx|shopee|sp|video|vid|out|output|final|clip|trim|merged|export)[-_0-9a-f]*$",
    flags=_re_ai.IGNORECASE,
)

def _is_generic_code_name(name: str) -> bool:
    s = str(name or "").strip()
    if not s:
        return True
    return bool(_GENERIC_FILE_STEM_PAT.match(s))

def _ai_clean_folder_label(raw: str, fallback: str = "Review_San_Pham") -> str:
    s = str(raw or "").strip()
    if not s or _is_generic_code_name(s):
        return fallback
    s = _re_ai.sub(r'[\\/:*?"<>|]+', " ", s)
    s = _re_ai.sub(r"\s+", " ", s).strip()
    return s[:68] if s else fallback

def _ai_slug_stem(raw: str, fallback: str = "review_san_pham") -> str:
    s = str(raw or "").strip()
    if not s or _is_generic_code_name(s):
        return fallback
    s = s.replace("đ", "d").replace("Đ", "D")
    s = _ud_ai.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = _re_ai.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_")
    return s[:48].strip("_") or fallback

def _extract_context_from_session_and_sidecars(vp: _AiPath) -> dict:
    """Gom toan bo kich ban, phu de, ten san pham, link tu file di kem va session_state."""
    ctx = {
        "product_name": "",
        "script_or_sub": "",
        "existing_title": "",
        "existing_caption": "",
        "existing_comment": "",
        "existing_hashtags": "",
        "product_url": "",
    }
    # 1. Tim file .srt, .txt, .json cung ten hoac nam gan video
    for ext in (".srt", ".txt", ".json"):
        sc = vp.with_suffix(ext)
        if sc.exists() and sc.is_file() and sc.stat().st_size < 60_000:
            try:
                raw_c = sc.read_text(encoding="utf-8", errors="ignore").strip()
                if raw_c:
                    ctx["script_or_sub"] += "\n" + raw_c[:2000]
            except Exception:
                pass

    # 2. Quet file log/queue gan nhat trong data/ (neu co thong tin san pham gan voi video nay)
    for q_cand in [_AiPath("data/mobile_queue.json"), _AiPath("data/fb_reels_history.json"), _AiPath("data/shopee_queue.json")]:
        if q_cand.exists() and q_cand.is_file():
            try:
                q_raw = q_cand.read_text(encoding="utf-8", errors="ignore")
                if vp.stem in q_raw:
                    ctx["script_or_sub"] += "\n" + q_raw[:2000]
            except Exception:
                pass

    # 3. Quet st.session_state tim ten san pham, kich ban, link
    try:
        import streamlit as _st_ai
        for k, v in _st_ai.session_state.items():
            if not isinstance(v, (str, int, float)):
                continue
            sv = str(v).strip()
            if not sv or len(sv) > 5000:
                continue
            kl = str(k).lower()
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
            elif len(ctx["script_or_sub"]) < 1800 and any(t in kl for t in ("script", "kich_ban", "kichban", "sub", "voice_text", "tts_text", "prompt", "topic", "chu_de")):
                ctx["script_or_sub"] += "\n" + sv[:1200]
    except Exception:
        pass
    return ctx

def _extract_video_keyframe_b64(vp: _AiPath) -> str:
    """Trich 1 khung hinh giua video (.jpg base64) de Gemini nhin thay san pham that neu thieu text."""
    try:
        with _tf_ai.TemporaryDirectory() as td:
            jpg_p = _AiPath(td) / "frame.jpg"
            cmd = [
                "ffmpeg", "-y", "-ss", "00:00:02", "-i", str(vp),
                "-frames:v", "1", "-q:v", "5", "-vf", "scale=540:-1", str(jpg_p)
            ]
            _sp_ai.run(cmd, stdout=_sp_ai.DEVNULL, stderr=_sp_ai.DEVNULL, timeout=12)
            if jpg_p.exists() and jpg_p.stat().st_size > 1000:
                return _b64_ai.b64encode(jpg_p.read_bytes()).decode("ascii")
    except Exception:
        pass
    return ""

def _generate_post_pack_with_gemini(vp: _AiPath, ctx: dict) -> dict:
    """Goi Gemini (kem anh khung hinh video neu thieu kich ban) de viet content chuan review thuc chien."""
    clean_prod = ctx.get("product_name") or ctx.get("existing_title") or ""
    if _is_generic_code_name(clean_prod):
        clean_prod = ""

    result = {
        "product_name": clean_prod or "Sản phẩm hot trend",
        "title": ctx.get("existing_title") if not _is_generic_code_name(ctx.get("existing_title", "")) else "Dùng thử mới biết tại sao món này lại hot đến vậy!",
        "caption": ctx.get("existing_caption") or "Lúc đầu cũng phân vân không biết có đáng tiền không, nhưng dùng thực tế rồi mới thấy đúng chân ái luôn mọi người ạ. Gọn nhẹ, tiện lợi mà giải quyết đúng cái mình cần hằng ngày. Ai hay gặp tình trạng giống mình thì tham khảo ngay nhé!",
        "comment": ctx.get("existing_comment") or f"Mình để sẵn link sản phẩm chính hãng kèm mã giảm giá ngay ở giỏ hàng / bình luận này cho mọi người đỡ phải tìm nhé: {ctx.get('product_url') or '(Gắn link sản phẩm tại đây)'}",
        "hashtags": ctx.get("existing_hashtags") or "#reviewchantat #giadinhsudo #gocreview #hangtotgiatot #xuhuong #shopeevideo #tiktokshop",
        "product_url": ctx.get("product_url") or "",
    }

    if clean_prod and ctx.get("existing_title") and ctx.get("existing_caption") and ctx.get("existing_comment") and ctx.get("existing_hashtags"):
        return result

    api_key = ""
    try:
        from studio_all_in_one.admin_config import get_secret as _gs_gem
        api_key = str(_gs_gem("GEMINI_API_KEY") or "").strip()
    except Exception:
        pass
    if not api_key:
        import os as _os_gem
        api_key = (_os_gem.environ.get("GEMINI_API_KEY") or _os_gem.environ.get("GOOGLE_API_KEY") or "").strip()
    if not api_key:
        return result

    frame_b64 = ""
    if not clean_prod and len((ctx.get("script_or_sub") or "").strip()) < 40:
        frame_b64 = _extract_video_keyframe_b64(vp)

    prompt = (
        "Bạn là chuyên gia sáng tạo nội dung bán hàng video ngắn (Facebook Reels, TikTok, Shopee Video) phong cách review đời thực, gần gũi, cuốn hút (như kênh Gia Đình Su Đô).\n"
        "Nhiệm vụ: Quan sát khung hình sản phẩm đính kèm (nếu có) và đọc thông tin dưới đây để viết trọn bộ bài đăng chuyển đổi cao bằng tiếng Việt tự nhiên.\n\n"
        "DỮ LIỆU ĐẦU VÀO:\n"
        f"- Tên sản phẩm gợi ý: {clean_prod or '(Hãy tự nhận diện sản phẩm trong ảnh khung hình hoặc kịch bản, TUYỆT ĐỐI KHÔNG dùng mã file như fbreel_... làm tên sản phẩm)'}\n"
        f"- Link sản phẩm: {ctx.get('product_url') or '(Chưa gắn link)'}\n"
        f"- Kịch bản / Phụ đề / Ghi chú: {(ctx.get('script_or_sub') or '')[:2200]}\n\n"
        "YÊU CẦU VIẾT CONTENT (TRÁNH VĂN MẪU SÁO RỖNG):\n"
        "1. product_name: Tên sản phẩm cụ thể, rõ ràng (3-8 từ, tiếng Việt có dấu) để đặt tên thư mục Google Drive.\n"
        "2. title: Câu Hook giật tít 3 giây đầu (gợi tò mò, đánh trúng nỗi đau hoặc sự bất ngờ khi dùng thử, dưới 15 từ).\n"
        "3. caption: Đoạn mô tả 3-4 câu tự nhiên như người dùng thật chia sẻ trải nghiệm (nêu vấn đề gặp phải -> cảm nhận bất ngờ sau khi dùng -> lợi ích thực tế -> lời kêu gọi hành động nhẹ nhàng), có chèn emoji tinh tế. KHÔNG viết kiểu quảng cáo robot.\n"
        "4. comment: Bình luận ghim (CMT) tự nhiên để seeding dưới bài (ví dụ: chỉ chỗ bấm giỏ hàng góc trái / săn deal hời / lưu ý chọn phân loại), chèn link sản phẩm nếu có.\n"
        "5. hashtags: 6-8 hashtag chuẩn SEO ngách sản phẩm + #giadinhsudo #reviewchantat #xuhuong.\n\n"
        "Trả về DUY NHẤT 1 object JSON hợp lệ với đúng 5 khóa: product_name, title, caption, comment, hashtags."
    )

    parts = [{"text": prompt}]
    if frame_b64:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": frame_b64}})

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {"temperature": 0.85, "responseMimeType": "application/json"},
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
            with _ureq_ai.urlopen(req, timeout=25) as resp:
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
    """Tu dong goi AI sinh thong tin + tao folder ten san pham tren Google Drive + luu du video .mp4 & file .txt."""
    vp = _AiPath(str(video_path or "").strip())
    if not vp.exists() or not vp.is_file():
        return {"ok": False, "error": f"Khong tim thay file video: {video_path}"}

    try:
        service, raw_root_id = _build_service()
        if not service:
            return {"ok": False, "error": "Chua ket noi duoc Google Drive OAuth Pro"}
        root_id = _ensure_valid_root_folder_id(service, raw_root_id) if "_ensure_valid_root_folder_id" in globals() else raw_root_id

        t_low = (source_tab or "").strip().lower()
        if "tab7" in t_low or "reel" in t_low:
            tab_sub = "01_Videos_Reels_Tab7"
        elif "tab8" in t_low or "shopee" in t_low:
            tab_sub = "03_Videos_Shopee_Tab8"
        else:
            tab_sub = "02_Videos_Remix_Tab6"

        tab_folder_id = _get_or_create_subfolder(service, root_id, tab_sub)

        ctx = _extract_context_from_session_and_sidecars(vp)
        pack = _generate_post_pack_with_gemini(vp, ctx)

        folder_label = _ai_clean_folder_label(pack["product_name"], fallback="Review_San_Pham")
        ts_tag = _dt_ai.now().strftime("%d-%m_%H%M")
        prod_folder_name = f"{folder_label} ({ts_tag})"
        prod_folder_id = _get_or_create_subfolder(service, tab_folder_id, prod_folder_name)

        stem = _ai_slug_stem(pack["product_name"], fallback="review_san_pham")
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

def auto_sync_tab_video_to_gdrive(video_obj, tab_key: str = "tab6", only_recent_sec: int = 1800) -> dict:
    import time as _ai_t
    if not isinstance(video_obj, (str, _AiPath)):
        return {}
    vp = _AiPath(str(video_obj))
    if vp.suffix.lower() not in (".mp4", ".mov", ".mkv") or not vp.exists() or not vp.is_file():
        return {}
    if vp.stat().st_size < 10_000:
        return {}
    if only_recent_sec > 0 and (_ai_t.time() - vp.stat().st_mtime) > only_recent_sec:
        return {}
    try:
        import streamlit as _st_ai_sync
        synced = _st_ai_sync.session_state.setdefault("_gd_ai_bundle_synced_map", {})
        sig = f"{tab_key}:{vp.resolve()}:{int(vp.stat().st_mtime)}"
        if sig in synced:
            return synced[sig]
        out = save_auto_ai_product_bundle_to_gdrive(str(vp), source_tab=tab_key)
        synced[sig] = out
        if out.get("ok"):
            _st_ai_sync.success(
                f"Đã tự động tạo bộ nội dung AI & lưu vào Google Drive (**{out['folder_name']}**): "
                f"`{out['video_name']}` + `{out['txt_name']}` — [Mở thư mục]({out['folder_url']})"
            )
        elif out.get("error"):
            _st_ai_sync.warning(f"Chưa đẩy được bộ sản phẩm lên Google Drive: {out['error']}")
        return out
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


# === CACHE_GDRIVE_LIST_SPEEDUP_START ===
if "list_gdrive_videos" in globals():
    _orig_list_gdrive_videos_uncached = list_gdrive_videos
    try:
        import streamlit as _st_gd_cache

        @_st_gd_cache.cache_data(ttl=180, show_spinner=False)
        def _cached_list_gdrive_videos(limit: int = 40):
            return _orig_list_gdrive_videos_uncached(limit=limit)

        def list_gdrive_videos(limit: int = 40):
            return _cached_list_gdrive_videos(limit=limit)
    except Exception:
        pass
# === CACHE_GDRIVE_LIST_SPEEDUP_END ===


# === BACKGROUND_GDRIVE_WORKER_START ===
import os as _bg_os
import threading as _bg_th
import time as _bg_tm
from datetime import datetime as _bg_dt
from pathlib import Path as _BgPath

_BG_GDRIVE_LOCK = _bg_th.Lock()
_BG_GDRIVE_JOBS = {}
_BG_SCAN_LAST_TS = {}
_BG_CTX_TLS = _bg_th.local()

if "_extract_context_from_session_and_sidecars" in globals() and not getattr(
    _extract_context_from_session_and_sidecars, "_bg_tls_wrapped", False
):
    _orig_extract_ctx_bg = _extract_context_from_session_and_sidecars

    def _extract_context_from_session_and_sidecars(vp):
        pre = getattr(_BG_CTX_TLS, "pre_ctx", None)
        if isinstance(pre, dict):
            return dict(pre)
        return _orig_extract_ctx_bg(vp)

    _extract_context_from_session_and_sidecars._bg_tls_wrapped = True

def _bg_worker_run_upload(vp_str: str, tab_key: str, pre_ctx: dict, sig: str):
    with _BG_GDRIVE_LOCK:
        if sig in _BG_GDRIVE_JOBS:
            _BG_GDRIVE_JOBS[sig]["status"] = "running"
    try:
        _BG_CTX_TLS.pre_ctx = pre_ctx
        if "save_auto_ai_product_bundle_to_gdrive" in globals():
            res = save_auto_ai_product_bundle_to_gdrive(vp_str, source_tab=tab_key)
        else:
            res = upload_video_to_gdrive(video_path=vp_str, source_tab=tab_key)
        with _BG_GDRIVE_LOCK:
            if sig in _BG_GDRIVE_JOBS:
                _BG_GDRIVE_JOBS[sig]["status"] = "done" if (isinstance(res, dict) and res.get("ok")) else "error"
                _BG_GDRIVE_JOBS[sig]["result"] = res if isinstance(res, dict) else {"ok": bool(res)}
                _BG_GDRIVE_JOBS[sig]["finished_at"] = _bg_dt.now().strftime("%H:%M:%S")
    except Exception as exc:
        with _BG_GDRIVE_LOCK:
            if sig in _BG_GDRIVE_JOBS:
                _BG_GDRIVE_JOBS[sig]["status"] = "error"
                _BG_GDRIVE_JOBS[sig]["result"] = {"ok": False, "error": str(exc)}
                _BG_GDRIVE_JOBS[sig]["finished_at"] = _bg_dt.now().strftime("%H:%M:%S")
    finally:
        _BG_CTX_TLS.pre_ctx = None

def enqueue_background_gdrive_sync(
    video_path: str,
    tab_key: str = "tab6",
    only_recent_sec: int = 1800,
    force: bool = False,
) -> dict:
    """Day luong tao folder ten san pham + AI .txt + upload Drive vao thread ngam (<1ms tren UI)."""
    if not isinstance(video_path, (str, _BgPath)):
        return {}
    vp = _BgPath(str(video_path))
    if vp.suffix.lower() not in (".mp4", ".mov", ".mkv") or not vp.exists() or not vp.is_file():
        return {}
    try:
        st_info = vp.stat()
    except Exception:
        return {}
    if st_info.st_size < 10_000:
        return {}
    if not force and only_recent_sec > 0 and (_bg_tm.time() - st_info.st_mtime) > only_recent_sec:
        return {}

    sig = f"{tab_key}:{vp.resolve()}:{int(st_info.st_mtime)}"
    with _BG_GDRIVE_LOCK:
        existing = _BG_GDRIVE_JOBS.get(sig)
        if existing and not force:
            return dict(existing)
        job = {
            "sig": sig,
            "tab": tab_key,
            "file_name": vp.name,
            "file_path": str(vp.resolve()),
            "status": "queued",
            "queued_at": _bg_dt.now().strftime("%H:%M:%S"),
            "finished_at": "",
            "result": {},
        }
        _BG_GDRIVE_JOBS[sig] = job

    # Chup nhanh ngu canh phu de / session_state tren main thread (mat ~1ms) truoc khi chay ngam
    pre_ctx = {}
    try:
        if "_extract_context_from_session_and_sidecars" in globals():
            pre_ctx = _extract_context_from_session_and_sidecars(vp)
    except Exception:
        pre_ctx = {}

    th = _bg_th.Thread(
        target=_bg_worker_run_upload,
        args=(str(vp.resolve()), tab_key, pre_ctx, sig),
        daemon=True,
    )
    th.start()
    return dict(job)

def scan_and_enqueue_recent_tab_video(tab_key: str = "tab7", only_recent_sec: int = 900) -> dict:
    """Quet cuc nhanh (toi da 1 lan moi 10 giay) tim video moi xuat de day ngam len Drive."""
    now = _bg_tm.time()
    if (now - _BG_SCAN_LAST_TS.get(tab_key, 0.0)) < 10.0:
        return {}
    _BG_SCAN_LAST_TS[tab_key] = now

    scan_dirs = [
        _BgPath("fb_reels_out"),
        _BgPath("output"),
        _BgPath("outputs"),
        _BgPath("studio_all_in_one/output"),
        _BgPath("studio_all_in_one/outputs"),
        _BgPath("data/output"),
    ]
    newest_p = None
    newest_m = 0.0
    for d in scan_dirs:
        if not d.exists() or not d.is_dir():
            continue
        try:
            with _bg_os.scandir(d) as it:
                for entry in it:
                    if not entry.is_file():
                        continue
                    low_n = entry.name.lower()
                    if not low_n.endswith((".mp4", ".mov")):
                        continue
                    st_e = entry.stat()
                    if st_e.st_size < 10_000:
                        continue
                    if (now - st_e.st_mtime) <= only_recent_sec and st_e.st_mtime > newest_m:
                        newest_m = st_e.st_mtime
                        newest_p = _BgPath(entry.path)
        except Exception:
            continue
    if newest_p is not None:
        return enqueue_background_gdrive_sync(str(newest_p), tab_key=tab_key, only_recent_sec=only_recent_sec)
    return {}

def get_background_gdrive_jobs() -> list:
    with _BG_GDRIVE_LOCK:
        return list(reversed(list(_BG_GDRIVE_JOBS.values())))

def auto_sync_tab_video_to_gdrive(video_obj, tab_key: str = "tab6", only_recent_sec: int = 1800) -> dict:
    """Ghi de chay ngam 100% de Tab 6 / Tab 7 khong bao gio bi do khi xuat hoac tuong tac."""
    return enqueue_background_gdrive_sync(video_obj, tab_key=tab_key, only_recent_sec=only_recent_sec)
# === BACKGROUND_GDRIVE_WORKER_END ===
