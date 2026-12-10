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
    folder_id = "1l4bvAIpMuhkaxcAVDb9NZGG23gz2CRuE"
    try:
        import streamlit as st
        if "gdrive" in st.secrets:
            cfg = dict(st.secrets["gdrive"])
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
                    break
    if cfg.get("folder_id"):
        folder_id = str(cfg["folder_id"]).strip()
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


# Ghi de tat ca cac ham doc config / build service hien co trong module nay
for _fn_name in ["_load_gdrive_cfg", "_get_gdrive_config", "load_gdrive_config"]:
    if _fn_name in globals():
        globals()[_fn_name] = _read_gdrive_toml_dict

for _bs_name in ["_build_service", "_get_drive_service", "_get_gdrive_service", "get_drive_service"]:
    if _bs_name in globals():
        globals()[_bs_name] = _build_gdrive_oauth_or_sa_service

# _STRICT_GDRIVE_UPLOAD_VERIFY_
def check_gdrive_auth_mode() -> tuple[bool, str]:
    """Kiem tra xem he thong dang dung OAuth Google One Pro hay Service Account 0GB."""
    try:
        import streamlit as _st_gd
        gd_sec = dict(_st_gd.secrets.get("gdrive", {})) if "gdrive" in _st_gd.secrets else {}
    except Exception:
        gd_sec = {}
    if gd_sec.get("refresh_token") and gd_sec.get("client_id") and gd_sec.get("client_secret"):
        return True, "OAuth Google One Pro (Có dung lượng lưu video)"
    if gd_sec.get("type") == "service_account":
        return False, "Service Account (0 GB trên Gmail cá nhân — cần thêm refresh_token OAuth vào Secrets)"
    return False, "Chưa cấu hình OAuth Google Drive"

# _TAB_ROUTED_GDRIVE_UPLOAD_
import time as _gd_time
from googleapiclient.http import MediaFileUpload as _GdMediaFileUpload

TAB_FOLDER_MAP = {
    "tab6": "02_Videos_Remix_Tab6",
    "tab7": "01_Videos_Reels_Tab7",
    "tab8": "03_Videos_Shopee_Tab8",
}

def _infer_target_subfolder(file_path: str, source_tab: str = "") -> str:
    st_key = (source_tab or "").strip().lower()
    if st_key in TAB_FOLDER_MAP:
        return TAB_FOLDER_MAP[st_key]
    fname = Path(file_path).name.lower()
    if "remix" in fname or "rmx" in fname:
        return TAB_FOLDER_MAP["tab6"]
    if "fbreel" in fname or "reel" in fname:
        return TAB_FOLDER_MAP["tab7"]
    if "shopee" in fname or "sp_" in fname:
        return TAB_FOLDER_MAP["tab8"]
    return TAB_FOLDER_MAP["tab6"]

def _get_or_create_drive_subfolder(service, root_folder_id: str, subfolder_name: str) -> str:
    safe_name = subfolder_name.replace("'", "\'")
    q = (
        f"'{root_folder_id}' in parents and name = '{safe_name}' "
        "and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    )
    res = service.files().list(q=q, fields="files(id, name)", pageSize=5).execute()
    files = res.get("files", [])
    if files:
        return files[0]["id"]
    meta = {
        "name": subfolder_name,
        "mimeType": "application/vnd.google-apps.folder",
        "parents": [root_folder_id],
    }
    created = service.files().create(body=meta, fields="id").execute()
    return created["id"]

def upload_video_to_gdrive(file_path: str, title: str = "", source_tab: str = "", folder_name: str = "") -> dict:
    """Tai video MP4 len dung thu muc con cua Tab 6 / Tab 7 / Tab 8 trong AI_Video_Studio_Output."""
    p = Path(file_path)
    if not p.exists() or not p.is_file():
        return {"ok": False, "error": f"Khong tim thay file: {file_path}"}
    try:
        service, root_fid = _build_service()
        if not service or not root_fid:
            return {"ok": False, "error": "Chua ket noi duoc Google Drive OAuth Pro trong Secrets."}
        target_sub = (folder_name or "").strip() or _infer_target_subfolder(str(p), source_tab=source_tab)
        sub_fid = _get_or_create_drive_subfolder(service, root_fid, target_sub)
        up_name = (title or "").strip() or p.name
        if not up_name.lower().endswith(p.suffix.lower()):
            up_name += p.suffix

        # Tranh trung lap neu file cung ten da ton tai trong thu muc con
        safe_up = up_name.replace("'", "\'")
        q_dup = f"'{sub_fid}' in parents and name = '{safe_up}' and trashed = false"
        dup = service.files().list(q=q_dup, fields="files(id, webViewLink)", pageSize=1).execute().get("files", [])
        media = _GdMediaFileUpload(str(p), mimetype="video/mp4", resumable=True)
        if dup:
            updated = service.files().update(
                fileId=dup[0]["id"],
                media_body=media,
                fields="id, name, webViewLink",
            ).execute()
            return {
                "ok": True,
                "id": updated.get("id", ""),
                "name": updated.get("name", up_name),
                "folder_name": target_sub,
                "view_url": updated.get("webViewLink", ""),
            }

        meta = {"name": up_name, "parents": [sub_fid]}
        created = service.files().create(body=meta, media_body=media, fields="id, name, webViewLink").execute()
        return {
            "ok": True,
            "id": created.get("id", ""),
            "name": created.get("name", up_name),
            "folder_name": target_sub,
            "view_url": created.get("webViewLink", ""),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}

def auto_sync_tab_video_to_gdrive(video_obj, tab_key: str, only_recent_sec: int = 300) -> dict:
    """Tu dong day video moi xuat cua Tab len Google Drive dung thu muc con."""
    try:
        if not isinstance(video_obj, (str, Path)):
            return {}
        p = Path(str(video_obj))
        if p.suffix.lower() not in (".mp4", ".mov", ".mkv") or not p.exists() or not p.is_file():
            return {}
        if p.stat().st_size < 20_000:
            return {}
        if only_recent_sec > 0 and (_gd_time.time() - p.stat().st_mtime) > only_recent_sec:
            return {}
        import streamlit as _st
        synced = _st.session_state.setdefault("_gd_auto_synced_set", {})
        sig = f"{tab_key}:{p.resolve()}:{int(p.stat().st_mtime)}"
        if sig in synced:
            return synced[sig]
        res = upload_video_to_gdrive(str(p), source_tab=tab_key)
        if res.get("ok"):
            synced[sig] = res
            _st.success(
                f"☁️ Đã tự động lưu vào Google Drive (`AI_Video_Studio_Output / {res['folder_name']}`): "
                f"**{res['name']}**" + (f" — [Mở trên Drive]({res['view_url']})" if res.get("view_url") else "")
            )
        elif res.get("error"):
            _st.warning(f"⚠️ Chưa đẩy được lên Google Drive: {res['error']}")
        return res
    except Exception:
        return {}
