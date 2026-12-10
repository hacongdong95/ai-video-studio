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

# _GDRIVE_CONFIG_PERSIST_
_CONFIG_PATTERNS = [
    ".env",
    "studio_all_in_one/*.json",
    "config/*.json",
    "data/*.json",
    "*config*.json",
    "*token*.json",
    "*settings*.json",
    "*fanpage*.json",
]

def _collect_local_config_files():
    found = []
    seen = set()
    for pat in _CONFIG_PATTERNS:
        for p in Path(".").glob(pat):
            if p.is_file() and p.name != "credentials.json" and "client_secret" not in p.name:
                rp = p.as_posix()
                if rp not in seen:
                    seen.add(rp)
                    found.append(p)
    return found

def backup_configs_to_gdrive():
    """Day toan bo file cau hinh (API key, Fanpage token, settings) len thu muc 05_Backup_Configs tren Google Drive Pro."""
    import json
    from googleapiclient.http import MediaFileUpload
    service, root_id = _build_gdrive_oauth_or_sa_service() if "_build_gdrive_oauth_or_sa_service" in globals() else (None, None)
    if not service or not root_id:
        return {"ok": False, "error": "Chua ket noi duoc Google Drive Pro"}

    # Tim hoac tao thu muc 05_Backup_Configs
    q = f"name='05_Backup_Configs' and '{root_id}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false"
    res = service.files().list(q=q, fields="files(id, name)").execute().get("files", [])
    if res:
        cfg_folder_id = res[0]["id"]
    else:
        meta = {"name": "05_Backup_Configs", "mimeType": "application/vnd.google-apps.folder", "parents": [root_id]}
        cfg_folder_id = service.files().create(body=meta, fields="id").execute()["id"]

    files = _collect_local_config_files()
    manifest = {}
    uploaded = 0
    for f in files:
        safe_name = f.as_posix().replace("/", "__")
        manifest[safe_name] = f.as_posix()
        fq = f"name='{safe_name}' and '{cfg_folder_id}' in parents and trashed=false"
        ex = service.files().list(q=fq, fields="files(id)").execute().get("files", [])
        media = MediaFileUpload(str(f), resumable=False)
        if ex:
            service.files().update(fileId=ex[0]["id"], media_body=media).execute()
        else:
            service.files().create(body={"name": safe_name, "parents": [cfg_folder_id]}, media_body=media, fields="id").execute()
        uploaded += 1

    # Luu manifest anh xa duong dan goc bang RAM (khong bi khoa file WinError 32)
    import io
    from googleapiclient.http import MediaIoBaseUpload
    mq = f"name='_gdrive_cfg_manifest.json' and '{cfg_folder_id}' in parents and trashed=false"
    mex = service.files().list(q=mq, fields="files(id)").execute().get("files", [])
    m_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    m_media = MediaIoBaseUpload(io.BytesIO(m_bytes), mimetype="application/json", resumable=False)
    if mex:
        service.files().update(fileId=mex[0]["id"], media_body=m_media).execute()
    else:
        service.files().create(body={"name": "_gdrive_cfg_manifest.json", "parents": [cfg_folder_id]}, media_body=m_media, fields="id").execute()
    return {"ok": True, "uploaded": uploaded, "files": list(manifest.values())}

def restore_configs_from_gdrive(force=False):
    """Tu dong keo toan bo cau hinh tu 05_Backup_Configs ve may/server khi Streamlit Cloud khoi dong lai."""
    import json, os, io
    from googleapiclient.http import MediaIoBaseDownload
    service, root_id = _build_gdrive_oauth_or_sa_service() if "_build_gdrive_oauth_or_sa_service" in globals() else (None, None)
    if not service or not root_id:
        return {"ok": False, "restored": 0}

    q = f"name='05_Backup_Configs' and '{root_id}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false"
    res = service.files().list(q=q, fields="files(id)").execute().get("files", [])
    if not res:
        return {"ok": True, "restored": 0}
    cfg_folder_id = res[0]["id"]

    files = service.files().list(q=f"'{cfg_folder_id}' in parents and trashed=false", fields="files(id, name)").execute().get("files", [])
    by_name = {f["name"]: f["id"] for f in files}
    manifest = {}
    if "_gdrive_cfg_manifest.json" in by_name:
        req = service.files().get_media(fileId=by_name["_gdrive_cfg_manifest.json"])
        buf = io.BytesIO()
        dl = MediaIoBaseDownload(buf, req)
        done = False
        while not done:
            _, done = dl.next_chunk()
        try:
            manifest = json.loads(buf.getvalue().decode("utf-8"))
        except Exception:
            manifest = {}

    restored = 0
    for fname, fid in by_name.items():
        if fname == "_gdrive_cfg_manifest.json":
            continue
        rel_path = manifest.get(fname, fname.replace("__", "/"))
        dest = Path(rel_path)
        if dest.exists() and not force:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = service.files().get_media(fileId=fid)
        buf = io.BytesIO()
        dl = MediaIoBaseDownload(buf, req)
        done = False
        while not done:
            _, done = dl.next_chunk()
        dest.write_bytes(buf.getvalue())
        restored += 1

    # Nap bien tu .env vao os.environ neu co
    if Path(".env").exists():
        for ln in Path(".env").read_text(encoding="utf-8", errors="ignore").splitlines():
            if "=" in ln and not ln.strip().startswith("#"):
                k, v = ln.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and v and not os.environ.get(k):
                    os.environ[k] = v
    return {"ok": True, "restored": restored}
