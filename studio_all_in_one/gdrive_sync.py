# _FORCE_PRO_OAUTH_HOOK_
import json
import shutil
import re
# === GD_SCRUB_STALE_PRODUCT_START ===
import re as _gd_re
import unicodedata as _gd_ud

_GD_STALE_TOKENS = ('tokyolife', 'balo chong trom', 'chong tham nuoc')

def _gd_norm_ascii(s: str) -> str:
    s = _gd_ud.normalize('NFD', str(s or ''))
    s = ''.join(ch for ch in s if _gd_ud.category(ch) != 'Mn')
    s = s.replace('\u0111', 'd').replace('\u0110', 'D')
    return _gd_re.sub(r'\s+', ' ', s).strip().lower()

def _gd_clean_prod_name(label: str) -> str:
    s = str(label or '').strip()
    s = _gd_re.sub(r'(?i)^video[_\s-]*', '', s)
    s = _gd_re.sub(r'[_\s-]\d{3,6}$', '', s)
    s = _gd_re.sub(r'[_-]+', ' ', s).strip()
    return s or 's\u1ea3n ph\u1ea9m ch\u00ednh h\u00e3ng'

def _gd_sanitize_pack(pack: dict, label: str = '') -> dict:
    out = dict(pack or {})
    prod = _gd_clean_prod_name(label or out.get('product_name', ''))
    p_norm = _gd_norm_ascii(prod)
    cap = str(out.get('caption') or '').strip()
    cap_norm = _gd_norm_ascii(cap)
    if any((tok in cap_norm and tok not in p_norm) for tok in _GD_STALE_TOKENS) or not cap:
        out['caption'] = (
            f'Tr\u1ea3i nghi\u1ec7m th\u1ef1c t\u1ebf {prod} c\u1ef1c k\u1ef3 \u01b0ng \u00fd. '
            'B\u1ea5m ngay gi\u1ecf h\u00e0ng g\u00f3c tr\u00e1i m\u00e0n h\u00ecnh \u0111\u1ec3 \u0111\u1eb7t h\u00e0ng gi\u00e1 t\u1ed1t nh\u00e9!'
        )
    title = str(out.get('title') or '').strip()
    t_norm = _gd_norm_ascii(title)
    if (not title) or ('san pham sieu tien loi' in t_norm) or any((tok in t_norm and tok not in p_norm) for tok in _GD_STALE_TOKENS):
        out['title'] = f'Review th\u1ef1c t\u1ebf {prod} - \u0110\u00e1ng mua nh\u1ea5t h\u00f4m nay'
    return out
# === GD_SCRUB_STALE_PRODUCT_END ===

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

DEFAULT_FOLDER_ID = "1nUnhBboCf2W1aKbKI4G5Co_Ejta8p256"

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
def extract_gdrive_folder_id(raw_val: str) -> str:
    import re as _re_gd
    s = str(raw_val or "").strip()
    if not s:
        return ""
    m = _re_gd.search(r"/folders/([a-zA-Z0-9_-]{10,})", s)
    if m:
        return m.group(1)
    m2 = _re_gd.search(r"[?&]id=([a-zA-Z0-9_-]{10,})", s)
    if m2:
        return m2.group(1)
    return s.split("?")[0].strip("/").strip()


def _read_gdrive_toml_dict():
    """
    Merge cấu hình Google Drive theo thứ tự ưu tiên từ thấp đến cao:
    1. .streamlit/secrets.toml (local)
    2. st.secrets["gdrive"] (Streamlit Cloud Secrets)
    3. Admin Cấu Hình / GitHub Vault (GDRIVE_FOLDER_ID, GDRIVE_REFRESH_TOKEN, GDRIVE_CLIENT_ID, GDRIVE_CLIENT_SECRET)
    => Chỉ cần đổi Link thư mục hoặc Token trên trang Admin là ghi đè ngay lập tức toàn hệ thống!
    """
    cfg = {}
    folder_id = ""

    # Lớp 1: File secrets.toml cục bộ (nếu có)
    for cand in [Path(".streamlit/secrets.toml"), Path(__file__).resolve().parent.parent / ".streamlit/secrets.toml"]:
        if cand.exists():
            try:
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
                    cfg.update(dict(parsed["gdrive"]))
                    if cfg.get("folder_id"):
                        folder_id = extract_gdrive_folder_id(str(cfg["folder_id"]))
                    break
            except Exception:
                pass

    # Lớp 2: st.secrets["gdrive"] trên Streamlit Cloud
    try:
        import streamlit as st
        if "gdrive" in st.secrets:
            st_gd = dict(st.secrets["gdrive"])
            for k, v in st_gd.items():
                if str(v or "").strip():
                    cfg[k] = str(v).strip()
            if st_gd.get("folder_id"):
                folder_id = extract_gdrive_folder_id(str(st_gd["folder_id"]))
    except Exception:
        pass

    # Lớp 3 (ƯU TIÊN CAO NHẤT): Giá trị lưu tại trang Admin Cấu Hình / GitHub Vault
    try:
        from studio_all_in_one.admin_config import _read_runtime_overrides as _ac_ov_gd, get_secret as _ac_get_gd
        ov = _ac_ov_gd() if callable(_ac_ov_gd) else {}
        rt = str(ov.get("GDRIVE_REFRESH_TOKEN") or "").strip() or ("" if cfg.get("refresh_token") else _ac_get_gd("GDRIVE_REFRESH_TOKEN"))
        cid = str(ov.get("GDRIVE_CLIENT_ID") or "").strip() or ("" if cfg.get("client_id") else _ac_get_gd("GDRIVE_CLIENT_ID"))
        csec = str(ov.get("GDRIVE_CLIENT_SECRET") or "").strip() or ("" if cfg.get("client_secret") else _ac_get_gd("GDRIVE_CLIENT_SECRET"))
        fid = str(ov.get("GDRIVE_FOLDER_ID") or "").strip() or str(_ac_get_gd("GDRIVE_FOLDER_ID") or "").strip()

        if fid:
            folder_id = extract_gdrive_folder_id(fid)
            cfg["folder_id"] = folder_id
        if cid:
            cfg["client_id"] = cid
        if csec:
            cfg["client_secret"] = csec
        if rt:
            cfg["refresh_token"] = rt
            cfg["auth_mode"] = "oauth_user"
            cfg.setdefault("token_uri", "https://oauth2.googleapis.com/token")
    except Exception:
        pass

    if folder_id:
        cfg["folder_id"] = folder_id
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


def test_gdrive_connection() -> dict:
    """Kiểm tra trực tiếp kết nối Google Drive & quyền truy cập thư mục đích đang cấu hình."""
    try:
        service, raw_fid = _build_gdrive_oauth_or_sa_service()
        if service is None:
            return {"ok": False, "error": "Chưa có đủ thông tin OAuth (client_id, client_secret, refresh_token)."}
        about = service.about().get(fields="user(emailAddress,displayName)").execute()
        user_info = about.get("user") or {}
        email = str(user_info.get("emailAddress") or "")
        fid = extract_gdrive_folder_id(raw_fid)
        folder_name = ""
        folder_url = ""
        if fid:
            try:
                meta = service.files().get(fileId=fid, fields="id,name,trashed").execute()
                if meta and not meta.get("trashed"):
                    folder_name = str(meta.get("name") or fid)
                    folder_url = f"https://drive.google.com/drive/folders/{meta['id']}"
                else:
                    return {"ok": False, "email": email, "error": f"Thư mục ID '{fid}' đã bị xóa vào thùng rác."}
            except Exception as _ef:
                return {"ok": False, "email": email, "error": f"Token Google OK ({email}) nhưng KHÔNG truy cập được thư mục ID '{fid}': {_ef}"}
        return {
            "ok": True,
            "email": email,
            "folder_id": fid,
            "folder_name": folder_name or "(Sẽ tự tạo AI_Video_Studio_Output)",
            "folder_url": folder_url,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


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
    r"^(fbreel|reel|remix|rmx|shopee|sp|video|vid|out|output|final|clip|trim|merged|export)[-_0-9a-zA-Z]*$",
    flags=_re_ai.IGNORECASE,
)

_HEX_COLOR_PAT = _re_ai.compile(r"^#[0-9a-fA-F]{3,8}$")
_NEURAL_VOICE_PAT = _re_ai.compile(r"^[a-z]{2}-[A-Z]{2}-[A-Za-z0-9]+Neural$", flags=_re_ai.IGNORECASE)
_SUB_INDEX_KEY_PAT = _re_ai.compile(r"^(?:remix|rmx|fb7|tab\d+)_sub_\d+$", flags=_re_ai.IGNORECASE)

_BANNED_VAGUE_PRODUCT_NAMES = {
    "san pham hot trend",
    "san pham tien ich",
    "review san pham",
    "san pham gia dung",
    "san pham ban chay",
    "san pham moi",
    "do gia dung",
    "video review",
    "hien dan (fade-in)",
    "hien dan fade in",
    "vi-vn-hoaimyneural",
    "vi-vn-namminhneural",
    "nhun nhe (pop)",
    "tinh",
}

_UI_CONFIG_KEY_BLACKLIST = (
    "anim", "color", "colour", "font", "pos", "align", "size", "radius",
    "bg_", "_bg", "stroke", "shadow", "bold", "upper", "pick", "preset",
    "speed", "pitch", "vol", "mode", "style", "y_pct", "x_pct", "chunk",
    "words", "burn", "cover", "old_sub", "wm_", "logo", "opacity", "margin",
    "angle", "fade", "zoom", "mirror", "grade", "shuffle", "out_res",
    "sharpen", "crop", "bgm", "gdrive", "active_preset", "pending",
    "slider", "btn", "chk", "debug", "smooth", "filter", "sample",
    "voice_id", "tts_voice", "voice_name", "channel_slogan", "slogan",
)

_UI_JUNK_SUBSTRINGS = (
    "hoaimyneural",
    "namminhneural",
    "fade-in",
    "hien dan",
    "nhun nhe",
    "chuan tiktok/reels",
    "nu mien bac",
    "nu mien nam",
    "nam mien bac",
    "nam mien nam",
    "review tiktok (nang luong)",
    "xin chao ca nha, hom nay minh review mot mon do sieu tien loi",
    "chay xung quanh vien",
    "theo doi gia dinh su do",
    "khong dung",
    "thu muc co san",
)


def _strip_accents_lower(s: str) -> str:
    s = str(s or "").strip().replace("đ", "d").replace("Đ", "D")
    s = _ud_ai.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    return _re_ai.sub(r"\s+", " ", s).strip().lower()


def _is_ui_junk_value(val: str) -> bool:
    s = str(val or "").strip()
    if not s:
        return True
    if _HEX_COLOR_PAT.match(s) or _NEURAL_VOICE_PAT.match(s):
        return True
    low = _strip_accents_lower(s)
    if low in _BANNED_VAGUE_PRODUCT_NAMES:
        return True
    if any(tok in low for tok in _UI_JUNK_SUBSTRINGS):
        return True
    return False


def _is_generic_code_name(name: str) -> bool:
    s = str(name or "").strip()
    if not s or len(s) < 3:
        return True
    if _is_ui_junk_value(s):
        return True
    if _GENERIC_FILE_STEM_PAT.match(s):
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
        if s and not _is_ui_junk_value(s):
            lines.append(s)
    return " ".join(lines)


def _resolve_gemini_api_key_safe() -> str:
    """Doc GEMINI_API_KEY an toan trong ca main thread lan background thread (khong phu thuoc st.secrets)."""
    root_dir = _AiPath(__file__).resolve().parent.parent
    for dat_cand in (
        root_dir / "presets" / "runtime_secrets.dat",
        root_dir / "presets" / "BACKUP_CONFIG_DO_NOT_DELETE.dat",
    ):
        if dat_cand.exists():
            try:
                raw_s = dat_cand.read_text(encoding="utf-8", errors="ignore").strip()
                if raw_s.startswith("GITCFG:"):
                    dec = _json_ai.loads(_b64_ai.b64decode(raw_s[7:][::-1]).decode("utf-8"))
                    if isinstance(dec, dict):
                        for k_try in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_KEY"):
                            v = str(dec.get(k_try) or "").strip()
                            if v:
                                return v
            except Exception:
                pass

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

    for sec_toml in (_AiPath(".streamlit/secrets.toml"), root_dir / ".streamlit" / "secrets.toml"):
        if sec_toml.exists():
            try:
                raw_t = sec_toml.read_text(encoding="utf-8", errors="ignore")
                m = _re_ai.search(r'GEMINI_API_KEY\s*=\s*["\x27]([^"\x27]+)["\x27]', raw_t)
                if m:
                    return m.group(1).strip()
            except Exception:
                pass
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
    """Chi lay phu de THAT (tu ai_data, o nhap sub, file .srt), loc bo 100% thong so UI."""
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

    def _add_sub(text_val: str):
        cleaned = _clean_srt_to_plain_text(text_val) if "-->" in str(text_val) else str(text_val or "").strip()
        cleaned = _re_ai.sub(r"\s+", " ", cleaned).strip()
        if len(cleaned) >= 8 and not _is_ui_junk_value(cleaned):
            sub_chunks.append(cleaned[:2500])

    for ext in (".srt", ".ass"):
        sc = vp.with_suffix(ext)
        if sc.exists() and sc.is_file() and sc.stat().st_size < 100_000:
            try:
                _add_sub(sc.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                pass

    try:
        import streamlit as _st_ai
        ss = _st_ai.session_state

        for ai_k in ("fb7_ai_data", "remix_ai_data"):
            ai_obj = ss.get(ai_k)
            if isinstance(ai_obj, dict):
                subs_list = ai_obj.get("subs")
                if isinstance(subs_list, list):
                    joined_s = " ".join(str(x).strip() for x in subs_list if str(x).strip() and not _is_ui_junk_value(str(x)))
                    _add_sub(joined_s)
                orig_tr = str(ai_obj.get("original_transcript") or "").strip()
                if orig_tr and not _is_ui_junk_value(orig_tr):
                    _add_sub(orig_tr)
                cap_ai = str(ai_obj.get("caption") or "").strip()
                if cap_ai and not _is_ui_junk_value(cap_ai) and not ctx["existing_caption"]:
                    ctx["existing_caption"] = cap_ai

        indexed_subs = []
        for k, v in ss.items():
            if _SUB_INDEX_KEY_PAT.match(str(k)) and isinstance(v, str):
                sv = v.strip()
                if sv and not _is_ui_junk_value(sv):
                    indexed_subs.append((str(k), sv))
        if indexed_subs:
            indexed_subs.sort(key=lambda x: x[0])
            _add_sub(" ".join(x[1] for x in indexed_subs))

        for k, v in ss.items():
            kl = str(k).lower()
            if any(bad in kl for bad in _UI_CONFIG_KEY_BLACKLIST):
                continue
            if not isinstance(v, (str, int, float)):
                continue
            sv = str(v).strip()
            if not sv or len(sv) > 5000 or _is_ui_junk_value(sv):
                continue

            if not ctx["product_name"] and any(t in kl for t in ("product_name", "ten_sp", "tensp", "prod_brief", "prod_name", "item_name")):
                if not _is_generic_code_name(sv):
                    ctx["product_name"] = sv
            elif not ctx["existing_title"] and any(t in kl for t in ("hook_title", "video_title", "post_title", "tieu_de", "tieude")):
                if not _is_generic_code_name(sv):
                    ctx["existing_title"] = sv
            elif not ctx["existing_caption"] and any(t in kl for t in ("caption", "noi_dung", "noidung")):
                if len(sv) >= 15:
                    ctx["existing_caption"] = sv
            elif not ctx["existing_comment"] and any(t in kl for t in ("comment", "cmt", "binh_luan", "binhluan", "pin_cmt")):
                if len(sv) >= 8:
                    ctx["existing_comment"] = sv
            elif not ctx["existing_hashtags"] and any(t in kl for t in ("hashtag", "the_tag")):
                if "#" in sv:
                    ctx["existing_hashtags"] = sv
            elif not ctx["product_url"] and any(t in kl for t in ("aff_link", "affiliate", "product_url", "product_link")):
                if sv.startswith("http"):
                    ctx["product_url"] = sv
    except Exception:
        pass

    if not sub_chunks:
        try:
            v_mtime = vp.stat().st_mtime
            cand_files = []
            for base_d in (vp.parent, _AiPath("output"), _AiPath("outputs"), _AiPath("fb_reels_out"), _AiPath("temp")):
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
                _add_sub(sf.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            pass

    ctx["script_or_sub"] = "\n".join(dict.fromkeys(sub_chunks))[:4000]
    return ctx


def _extract_video_media_clues(vp: _AiPath) -> tuple[list[str], str]:
    """Trich 3 khung hinh (.jpg) + 16 giay am thanh (.mp3) de Gemini nghe & nhin san pham that."""
    frames = []
    audio_b64 = ""
    try:
        try:
            import imageio_ffmpeg as _ioff
            ff_exe = _ioff.get_ffmpeg_exe()
        except Exception:
            ff_exe = "ffmpeg"

        with _tf_ai.TemporaryDirectory() as td:
            for idx, ts in enumerate(("00:00:01", "00:00:04", "00:00:08")):
                jpg_p = _AiPath(td) / f"f_{idx}.jpg"
                cmd = [
                    ff_exe, "-y", "-ss", ts, "-i", str(vp),
                    "-frames:v", "1", "-q:v", "5", "-vf", "scale=540:-1", str(jpg_p),
                ]
                _sp_ai.run(cmd, stdout=_sp_ai.DEVNULL, stderr=_sp_ai.DEVNULL, timeout=12)
                if jpg_p.exists() and jpg_p.stat().st_size > 1000:
                    frames.append(_b64_ai.b64encode(jpg_p.read_bytes()).decode("ascii"))

            mp3_p = _AiPath(td) / "voice_sample.mp3"
            cmd_a = [
                ff_exe, "-y", "-i", str(vp), "-t", "16",
                "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", str(mp3_p),
            ]
            _sp_ai.run(cmd_a, stdout=_sp_ai.DEVNULL, stderr=_sp_ai.DEVNULL, timeout=15)
            if mp3_p.exists() and 2000 < mp3_p.stat().st_size < 600_000:
                audio_b64 = _b64_ai.b64encode(mp3_p.read_bytes()).decode("ascii")
    except Exception:
        pass
    return frames, audio_b64


def _extract_gemini_text_from_response(body: dict) -> str:
    """Bo qua cac part 'thought=True' cua gemini-2.5-flash de lay dung chuoi JSON ket qua."""
    cands = body.get("candidates") or []
    if not cands:
        return ""
    parts = ((cands[0].get("content") or {}).get("parts")) or []
    texts = []
    for pt in parts:
        if isinstance(pt, dict) and not pt.get("thought") and pt.get("text"):
            texts.append(str(pt["text"]))
    return "\n".join(texts).strip()


def _list_available_gemini_models(api_key: str) -> list[str]:
    """Tu dong hoi Google API danh sach model flash/pro dang hoat dong voi key nay (tranh loi 404)."""
    preferred = [
        "gemini-2.5-flash",
        "gemini-2.0-flash",
        "gemini-2.0-flash-001",
        "gemini-1.5-flash",
        "gemini-1.5-flash-latest",
        "gemini-2.5-pro",
    ]
    discovered = []
    try:
        u = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
        req = _ureq_ai.Request(u, method="GET")
        with _ureq_ai.urlopen(req, timeout=12) as resp:
            data = _json_ai.loads(resp.read().decode("utf-8"))
        for m in data.get("models") or []:
            methods = m.get("supportedGenerationMethods") or []
            if "generateContent" not in methods:
                continue
            raw_name = str(m.get("name") or "").strip()
            short_name = raw_name.split("/")[-1] if "/" in raw_name else raw_name
            low_n = short_name.lower()
            if any(x in low_n for x in ("embedding", "aqa", "imagen", "veo", "tts", "gemma")):
                continue
            if "flash" in low_n or "pro" in low_n:
                discovered.append(short_name)
    except Exception:
        pass

    ordered = []
    for cand in preferred + discovered:
        if cand and cand not in ordered:
            ordered.append(cand)
    return ordered[:8]


def _generate_post_pack_with_gemini(vp: _AiPath, ctx: dict) -> dict:
    """Goi Gemini voi responseSchema bat buoc de loc chinh xac ten san pham tu phu de THAT + audio/video."""
    clean_prod = ctx.get("product_name") or ctx.get("existing_title") or ""
    if _is_generic_code_name(clean_prod):
        clean_prod = ""

    sub_text = (ctx.get("script_or_sub") or "").strip()
    if _is_ui_junk_value(sub_text):
        sub_text = ""

    def _extract_product_noun_local(sub_s: str) -> str:
        low_s = _strip_accents_lower(sub_s)
        orig_words = sub_s.split()
        norm_words = [_strip_accents_lower(w) for w in orig_words]
        # Danh sach tu khoa dau cum danh tu san pham pho bien
        head_nouns = (
            "may", "noi", "bep", "quat", "den", "ke", "tu", "hop", "tui", "balo",
            "ao", "quan", "vay", "giay", "dep", "mu", "non", "kinh", "dong",
            "kem", "sua", "serum", "son", "phan", "nuoc", "sap", "tinh", "dau",
            "ban", "ghe", "nem", "goi", "chan", "ga", "rem", "tham", "choi",
            "coc", "binh", "ly", "bat", "dia", "dua", "thia", "dao", "thot",
            "tai", "loa", "sac", "cap", "op", "gia", "moc", "khay", "gio",
            "bo", "set", "combo", "dung", "thiet", "phu", "do", "vien", "mieng",
        )
        stop_after = {"nay", "do", "kia", "day", "chuyen", "sieu", "cuc", "rat", "qua", "nha", "nhe", "luon", "roi", "ma", "thi", "la", "de", "cho", "voi", "va"}
        for idx, nw in enumerate(norm_words):
            if nw in head_nouns and idx + 1 < len(orig_words):
                phrase = [orig_words[idx]]
                for j in range(idx + 1, min(len(orig_words), idx + 6)):
                    w_clean = _re_ai.sub(r"[,.;:!?\"'()]+$", "", orig_words[j])
                    if not w_clean or _strip_accents_lower(w_clean) in stop_after:
                        break
                    phrase.append(w_clean)
                if len(phrase) >= 2:
                    cand = " ".join(phrase).strip(" ,.;:!?")
                    if not _is_generic_code_name(cand):
                        return cand[0].upper() + cand[1:]
        return ""

    heuristic_prod = clean_prod or _extract_product_noun_local(sub_text)

    result = {
        "product_name": heuristic_prod or f"Video_{vp.stem}",
        "title": ctx.get("existing_title") if not _is_generic_code_name(ctx.get("existing_title", "")) else "Tr\u1ea3i nghi\u1ec7m th\u1ef1c t\u1ebf s\u1ea3n ph\u1ea9m si\u00eau ti\u1ec7n l\u1ee3i",
        "caption": ctx.get("existing_caption") or (sub_text[:320] if len(sub_text) >= 25 else "D\u00f9ng th\u1ef1c t\u1ebf r\u1ed3i m\u1edbi th\u1ea5y gi\u1ea3i quy\u1ebft \u0111\u01b0\u1ee3c bao nhi\u00eau b\u1ea5t ti\u1ec7n h\u1eb1ng ng\u00e0y!"),
        "comment": ctx.get("existing_comment") or "Link s\u1ea3n ph\u1ea9m ch\u00ednh h\u00e3ng m\u00ecnh \u0111\u1ec3 s\u1eb5n \u1edf gi\u1ecf h\u00e0ng / b\u00ecnh lu\u1eadn n\u00e0y cho m\u1ecdi ng\u01b0\u1eddi tham kh\u1ea3o nh\u00e9!",
        "hashtags": ctx.get("existing_hashtags") or "#reviewchantat #giadinhsudo #gocreview #hangtotgiatot #xuhuong #shopeevideo",
        "product_url": ctx.get("product_url") or "",
        "ai_error": "",
    }

    api_key = (ctx.get("gemini_api_key") or _resolve_gemini_api_key_safe()).strip()
    if not api_key:
        result["ai_error"] = "Khong tim thay GEMINI_API_KEY"
        return result

    frames_b64, audio_b64 = ([], "")
    if len(sub_text) < 30 and vp.exists() and vp.is_file():
        frames_b64, audio_b64 = _extract_video_media_clues(vp)

    prompt = (
        "Ban la chuyen gia phan tich video review ban hang (Facebook Reels, TikTok, Shopee Video).\n"
        "NHIEM VU SO 1 (QUAN TRONG NHAT): Doc ky PHU DE / LOI THOAI duoi day, nghe file am thanh giong doc va nhin 3 khung hinh video (neu dinh kem) de LOC RA DUNG TEN SAN PHAM CU THE dang duoc review.\n"
        "QUY TAC BAT BUOC VE TEN SAN PHAM (product_name):\n"
        "- Viet bang tieng Viet co dau ro rang, dai 3 den 8 tu, chi dung ten mon do/san pham cu the (vi du: 'May hut bui giuong nem', 'Ke gia vi xoay 360 do', 'Sap thom phong Nhat Ban').\n"
        "- TUYET DOI CAM dat ten chung chung ('San pham hot trend', 'San pham tien ich', 'Review san pham') va cam lay ca cau thoai dai lam ten san pham.\n\n"
        "DU LIEU DAU VAO:\n"
        f"- Goi y san pham: {clean_prod or '(Tu loc tu phu de hoac am thanh/hinh anh video)'}\n"
        f"- PHU DE / LOI THOAI VIDEO:\n{sub_text or '(Khong co text phu de - hay nghe file am thanh va nhin khung hinh dinh kem)'}\n"
        f"- Link san pham: {ctx.get('product_url') or '(Chua gan link)'}\n\n"
        "Hay tra ve ket qua bang tieng Viet co dau tu nhien, cuon hut theo dung JSON schema."
    )

    parts = [{"text": prompt}]
    for fb in frames_b64:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": fb}})
    if audio_b64:
        parts.append({"inline_data": {"mime_type": "audio/mp3", "data": audio_b64}})

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "temperature": 0.5,
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "product_name": {"type": "STRING"},
                    "title": {"type": "STRING"},
                    "caption": {"type": "STRING"},
                    "comment": {"type": "STRING"},
                    "hashtags": {"type": "STRING"},
                },
                "required": ["product_name", "title", "caption", "comment", "hashtags"],
            },
        },
    }

    last_err = ""
    models_to_try = _list_available_gemini_models(api_key)
    import time as _tm_retry
    expanded_models = []
    for _m in models_to_try[:4]:
        expanded_models.extend([_m, _m])
    for _attempt_i, model_name in enumerate(expanded_models):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
            req = _ureq_ai.Request(
                url,
                data=_json_ai.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with _ureq_ai.urlopen(req, timeout=35) as resp:
                body = _json_ai.loads(resp.read().decode("utf-8"))
            raw_txt = _extract_gemini_text_from_response(body)
            raw_txt = _re_ai.sub(r"^```(?:json)?|```$", "", raw_txt, flags=_re_ai.MULTILINE).strip()
            parsed = _json_ai.loads(raw_txt)
            if isinstance(parsed, dict):
                got_valid_name = False
                for k in ("product_name", "title", "caption", "comment", "hashtags"):
                    val = str(parsed.get(k, "")).strip()
                    if val and not _is_generic_code_name(val):
                        result[k] = val
                        if k == "product_name":
                            got_valid_name = True
                if got_valid_name:
                    result["ai_error"] = ""
                    return result
        except Exception as ex:
            err_msg = str(ex)
            if hasattr(ex, "read"):
                try:
                    err_body = ex.read().decode("utf-8", errors="ignore")
                    err_msg = f"{ex} | {err_body[:180]}"
                except Exception:
                    pass
            last_err = f"{model_name}: {err_msg}"
            if "503" in err_msg or "429" in err_msg:
                _tm_retry.sleep(1.2)
            continue

    result["ai_error"] = last_err
    return result


def save_auto_ai_product_bundle_to_gdrive(video_path: str, source_tab: str = "tab1") -> dict:
    """Tu dong loc dung ten san pham tu phu de that / audio video + sinh content AI + luu Google Drive."""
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
        if any(k in t_low for k in ("tab7", "tab2", "reel", "fb")) or name_low.startswith("fbreel"):
            tab_sub = "02_Auto_Facebook_Reels"
        elif any(k in t_low for k in ("tab8", "tab3", "shopee")) or name_low.startswith("shopee"):
            tab_sub = "03_Auto_Shopee_Video"
        else:
            tab_sub = "01_Remix_Video_AI"

        tab_folder_id = _get_or_create_subfolder(service, root_id, tab_sub)
        ctx = _extract_context_from_session_and_sidecars(vp)
        pack = _generate_post_pack_with_gemini(vp, ctx)

        now_dt = _dt_ai.now()
        folder_label = _ai_clean_folder_label(pack["product_name"], fallback=f"Video_{vp.stem}")
        ts_folder = now_dt.strftime("%d-%m-%Y %Hh%M")
        ts_file = now_dt.strftime("%d-%m-%Y_%Hh%M")

        prod_folder_name = f"{folder_label} ({ts_folder})"
        prod_folder_id = _get_or_create_subfolder(service, tab_folder_id, prod_folder_name)

        stem = _ai_slug_stem(pack["product_name"], fallback=vp.stem)
        video_drive_name = f"{stem}_{ts_file}{vp.suffix}"
        txt_drive_name = f"{stem}_{ts_file}.txt"

        pack = _gd_sanitize_pack(pack, pack.get("product_name", ""))
        txt_content = [
            f"TÊN SẢN PHẨM: {pack['product_name']}",
            f"NGÀY GIỜ TẠO: {now_dt.strftime('%d/%m/%Y %H:%M:%S')}",
        ]
        if pack.get("product_url"):
            txt_content.append(f"LINK SẢN PHẨM: {pack['product_url']}")
        txt_content.extend([
            "=" * 50,
            "1. TIÊU ĐỀ / HOOK:",
            pack["title"],
            "",
            "2. CAPTION BÀI ĐĂNG:",
            pack["caption"],
            "",
            "3. BÌNH LUẬN GHIM (CMT):",
            pack["comment"],
            "",
            "4. HASHTAG:",
            pack["hashtags"],
        ])
        if pack.get("ai_error"):
            txt_content.extend(["", f"[GHI CHÚ HỆ THỐNG AI]: {pack['ai_error']}"])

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
        tab_hint = source_tab or category or folder_name or "tab1"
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
# === MASTER_GDRIVE_V5_START ===
import mimetypes as _mg_mime
import os as _mg_os
import tempfile as _mg_tf
import threading as _mg_th
import time as _mg_tm
from pathlib import Path as _MgPath
from studio_all_in_one.product_namer import extract_product_label_and_stem as _mg_extract_prod, now_vn as _mg_now_vn

_MG_UPLOADED_KEYS = set()
_MG_LOCK = _mg_th.Lock()

def _mg_route_tab(source_tab: str, vp: _MgPath) -> tuple[str, str]:
    t = f"{source_tab} {vp}".lower()
    if "tab4" in t or "douyin" in t:
        return "tab4", "04_Douyin_Viet_Hoa"
    if "tab2" in t or "tab7" in t or "reel" in t or "fbreel" in t:
        return "tab2", "02_Auto_Facebook_Reels"
    if "tab3" in t or "tab8" in t or "shopee" in t:
        return "tab3", "03_Auto_Shopee_Video"
    return "tab1", "01_Remix_Video_AI"

if "_get_or_create_subfolder" in globals() and not getattr(_get_or_create_subfolder, "_mg_v5", False):
    _orig_sub_mg = _get_or_create_subfolder
    _RENAME_OLD_FOLDERS = {
        "02_Videos_Remix_Tab6": "01_Remix_Video_AI",
        "01_Videos_Reels_Tab7": "02_Auto_Facebook_Reels",
        "03_Videos_Shopee_Tab8": "03_Auto_Shopee_Video",
    }
    def _get_or_create_subfolder(service, parent_id: str, folder_name: str):
        return _orig_sub_mg(service, parent_id, _RENAME_OLD_FOLDERS.get(str(folder_name).strip(), folder_name))
    _get_or_create_subfolder._mg_v5 = True

def save_auto_ai_product_bundle_to_gdrive(video_path: str, source_tab: str = "tab2") -> dict:
    vp = _MgPath(str(video_path or "").strip())
    if not vp.exists() or not vp.is_file():
        return {"ok": False, "error": f"Khong tim thay file: {video_path}"}

    canon = f"{vp.resolve()}:{int(vp.stat().st_mtime)}"
    with _MG_LOCK:
        if canon in _MG_UPLOADED_KEYS:
            return {"ok": True, "skipped": True}
        _MG_UPLOADED_KEYS.add(canon)

    try:
        service, raw_root_id = _build_service()
        if not service:
            raise RuntimeError("Chua ket noi Google Drive OAuth Pro")
        root_id = _ensure_valid_root_folder_id(service, raw_root_id) if "_ensure_valid_root_folder_id" in globals() else raw_root_id
        _, tab_folder_name = _mg_route_tab(source_tab, vp)
        tab_fid = _get_or_create_subfolder(service, root_id, tab_folder_name)

        ctx = _extract_context_from_session_and_sidecars(vp) if "_extract_context_from_session_and_sidecars" in globals() else {}
        pack = _generate_post_pack_with_gemini(vp, ctx) if "_generate_post_pack_with_gemini" in globals() else {}
        prod_label, file_stem = _mg_extract_prod(
            (ctx.get("script_or_sub") or "") + "\n" + (pack.get("caption") or ""),
            pack.get("product_name") or ctx.get("product_name") or vp.stem,
        )

        folder_dt = _mg_now_vn("%d-%m-%Y %Hh%M")
        prod_folder_name = f"{prod_label} ({folder_dt})"
        prod_fid = _get_or_create_subfolder(service, tab_fid, prod_folder_name)

        vid_drive_name = f"{file_stem}{vp.suffix}"
        txt_drive_name = f"{file_stem}.txt"

        pack = _gd_sanitize_pack(pack, prod_label)
        txt_lines = [
            f"TÊN SẢN PHẨM: {prod_label}",
            f"NGÀY GIỜ TẠO: {_mg_now_vn('%d/%m/%Y %H:%M:%S')}",
            "=" * 50,
            "1. TIÊU ĐỀ / HOOK:",
            pack.get("title", prod_label),
            "",
            "2. CAPTION BÀI ĐĂNG:",
            pack.get("caption", ""),
            "",
            "3. BÌNH LUẬN GHIM (CMT):",
            pack.get("comment", ""),
            "",
            "4. HASHTAG:",
            pack.get("hashtags", "#reviewchantat #giadinhsudo #xuhuong"),
        ]
        local_txt = vp.parent / txt_drive_name
        local_txt.write_text("\n".join(txt_lines) + "\n", encoding="utf-8")

        from googleapiclient.http import MediaFileUpload as _MgMedia

        def _up(lf: _MgPath, dn: str, fb_mime: str):
            mt, _ = _mg_mime.guess_type(str(lf))
            mt = mt or fb_mime
            sn = dn.replace("'", "\\'")
            ex = service.files().list(q=f"name = '{sn}' and '{prod_fid}' in parents and trashed = false", fields="files(id, name, webViewLink)").execute().get("files", [])
            media = _MgMedia(str(lf), mimetype=mt, resumable=True)
            if ex:
                return service.files().update(fileId=ex[0]["id"], media_body=media, fields="id, name, webViewLink").execute()
            return service.files().create(body={"name": dn, "parents": [prod_fid]}, media_body=media, fields="id, name, webViewLink").execute()

        uv = _up(vp, vid_drive_name, "video/mp4")
        ut = _up(local_txt, txt_drive_name, "text/plain; charset=utf-8")
        return {
            "ok": True,
            "folder_name": f"{tab_folder_name} / {prod_folder_name}",
            "product_folder": prod_folder_name,
            "folder_url": f"https://drive.google.com/drive/folders/{prod_fid}",
            "video_name": uv.get("name", vid_drive_name),
            "txt_name": ut.get("name", txt_drive_name),
        }
    except Exception as exc:
        with _MG_LOCK:
            _MG_UPLOADED_KEYS.discard(canon)
        return {"ok": False, "error": str(exc)}

def scan_and_enqueue_recent_tab_video(tab_key: str = "tab2", only_recent_sec: int = 1800) -> dict:
    now = _mg_tm.time()
    if "_BG_SCAN_LAST_TS" in globals():
        if (now - _BG_SCAN_LAST_TS.get(tab_key, 0.0)) < 6.0:
            return {}
        _BG_SCAN_LAST_TS[tab_key] = now

    norm_tab, _ = _mg_route_tab(tab_key, _MgPath("x.mp4"))
    scan_dirs = [
        _MgPath("fb_reels_out"), _MgPath("output"), _MgPath("outputs"),
        _MgPath("output/douyin_out"), _MgPath("studio_all_in_one/output"),
        _MgPath(_mg_tf.gettempdir()),
    ]
    newest_p, newest_m = None, 0.0
    for d in scan_dirs:
        if not d.exists() or not d.is_dir():
            continue
        try:
            with _mg_os.scandir(d) as it:
                for e in it:
                    if not e.is_file() or not e.name.lower().endswith((".mp4", ".mov")):
                        continue
                    if e.name.lower().startswith(("dy_src_", "raw_", "input_", "upload_")):
                        continue
                    ep = _MgPath(e.path)
                    # Tin tuong tab_key duoc truyen vao thay vi loai bo file da doi ten theo san pham
                    pass
                    st_e = e.stat()
                    if st_e.st_size >= 50_000 and (now - st_e.st_mtime) <= only_recent_sec and st_e.st_mtime > newest_m:
                        newest_m, newest_p = st_e.st_mtime, ep
        except Exception:
            continue
    if newest_p is not None and "enqueue_background_gdrive_sync" in globals():
        return enqueue_background_gdrive_sync(str(newest_p), tab_key=norm_tab, only_recent_sec=only_recent_sec)
    return {}
# === MASTER_GDRIVE_V5_END ===

# === SMART_PRODUCT_FILE_NAMING_START ===
import unicodedata as _ud_nm
from datetime import datetime as _dt_nm, timedelta as _td_nm, timezone as _tz_nm

_VN_TZ_NM = _tz_nm(_td_nm(hours=7))
_TECH_STEM_RE_NM = re.compile(
    r"^(?:fbreel_[a-z0-9]+|remix_[a-z0-9]+|output(?:_fix)?|final|temp|tmp|video(?:_\d+)?|clip_\d+|raw_\d+)$",
    flags=re.IGNORECASE,
)


def _slugify_vi_filename(text: str, max_len: int = 44) -> str:
    s = str(text or "").strip()
    s = s.replace("đ", "d").replace("Đ", "D")
    s = _ud_nm.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_")
    return s[:max_len].strip("_")


def _extract_vi_product_phrase(raw_text: str) -> str:
    """Trich cum danh tu san pham tieng Viet (VD: 'Den long...', 'May hut bui...') tu phu de / tieu de."""
    txt_clean = re.sub(r"\s+", " ", str(raw_text or "")).strip()
    if not txt_clean:
        return ""
    orig_words = txt_clean.split()
    norm_words = [
        _ud_nm.normalize("NFKD", w.replace("đ", "d").replace("Đ", "D")).encode("ascii", "ignore").decode("ascii").lower()
        for w in orig_words
    ]
    norm_words = [re.sub(r"[^a-z0-9]", "", w) for w in norm_words]

    # Cac cum 2 tu khoa san pham pho bien
    two_word_heads = {
        ("den", "long"), ("den", "ngu"), ("den", "led"), ("den", "pin"), ("den", "hoc"), ("den", "ban"),
        ("may", "hut"), ("may", "xay"), ("may", "ep"), ("may", "say"), ("may", "rua"), ("may", "loc"), ("may", "phun"),
        ("noi", "chien"), ("noi", "com"), ("noi", "ap"), ("noi", "lau"), ("bep", "tu"), ("bep", "hong"), ("bep", "nuong"),
        ("ke", "gia"), ("ke", "de"), ("ke", "dung"), ("ke", "goc"), ("tu", "nhua"), ("tu", "vai"), ("hop", "dung"),
        ("tui", "xach"), ("tui", "deo"), ("tui", "dung"), ("ao", "chong"), ("ao", "khoac"), ("ao", "thun"),
        ("kem", "chong"), ("kem", "duong"), ("sua", "rua"), ("sua", "tam"), ("nuoc", "tay"), ("nuoc", "hoa"),
        ("sap", "thom"), ("tinh", "dau"), ("ban", "chai"), ("chai", "xit"), ("binh", "giu"), ("coc", "giu"),
        ("tai", "nghe"), ("loa", "bluetooth"), ("sac", "du"), ("op", "lung"), ("gia", "do"), ("moc", "treo"),
    }
    single_heads = {
        "den", "may", "noi", "bep", "quat", "ke", "tu", "hop", "tui", "balo",
        "ao", "quan", "vay", "giay", "dep", "mu", "non", "kinh", "kem", "sua",
        "serum", "son", "sap", "ban", "ghe", "nem", "goi", "chan", "tham", "choi",
        "binh", "ly", "bat", "dia", "dao", "thot", "loa", "khay", "gio",
    }
    stop_words = {
        "nay", "do", "kia", "day", "chuyen", "sieu", "cuc", "rat", "qua", "nha", "nhe",
        "luon", "roi", "ma", "thi", "la", "de", "cho", "voi", "va", "hoac", "nhung", "vi",
        "khi", "luc", "dang", "se", "da", "duoc", "bi", "co", "khong", "chua", "het",
    }

    best_idx = -1
    for i in range(len(norm_words) - 1):
        if (norm_words[i], norm_words[i + 1]) in two_word_heads:
            best_idx = i
            break
    if best_idx < 0:
        for i, nw in enumerate(norm_words):
            if nw in single_heads and i + 1 < len(norm_words):
                best_idx = i
                break

    if best_idx >= 0:
        phrase = [orig_words[best_idx]]
        for j in range(best_idx + 1, min(len(orig_words), best_idx + 6)):
            w_c = re.sub(r"[,.;:!?\"'()\[\]]+$", "", orig_words[j]).strip()
            if not w_c:
                break
            nw_j = re.sub(
                r"[^a-z0-9]", "",
                _ud_nm.normalize("NFKD", w_c.replace("đ", "d").replace("Đ", "D")).encode("ascii", "ignore").decode("ascii").lower(),
            )
            if nw_j in stop_words and len(phrase) >= 2:
                break
            phrase.append(w_c)
        if len(phrase) >= 2:
            cand = " ".join(phrase).strip(" ,.;:!?")
            return cand[0].upper() + cand[1:]
    return ""


def _read_nearby_sub_and_meta(vp: Path, extra_ctx: dict | None = None) -> dict:
    ctx = dict(extra_ctx or {})
    # 1. Doc file .srt / .txt cung thu muc hoac cung ten
    sub_chunks = []
    if ctx.get("script_or_sub"):
        sub_chunks.append(str(ctx["script_or_sub"]))
    for cand_f in [vp.with_suffix(".srt"), vp.with_suffix(".txt"), vp.parent / "subs.srt", vp.parent / "script.txt"]:
        if cand_f.exists() and cand_f.is_file():
            try:
                raw_s = cand_f.read_text(encoding="utf-8", errors="ignore")
                # Loai bo so thu tu & timestamp SRT
                lines_s = [
                    ln.strip() for ln in raw_s.splitlines()
                    if ln.strip() and not ln.strip().isdigit() and "-->" not in ln
                ]
                if lines_s:
                    sub_chunks.append(" ".join(lines_s))
            except Exception:
                pass
    # 2. Doc job.json neu nam trong thu muc job ngam
    job_jf = vp.parent / "job.json"
    if job_jf.exists():
        try:
            jd = json.loads(job_jf.read_text(encoding="utf-8", errors="ignore"))
            params = jd.get("params") if isinstance(jd.get("params"), dict) else {}
            if not ctx.get("matched_rule") and jd.get("matched_rule"):
                ctx["matched_rule"] = str(jd["matched_rule"])
            if not ctx.get("folder_tag") and jd.get("folder_tag"):
                ctx["folder_tag"] = str(jd["folder_tag"])
            if not ctx.get("existing_title") and params.get("hook_title"):
                ctx["existing_title"] = str(params["hook_title"])
            if not ctx.get("existing_caption") and params.get("custom_caption"):
                ctx["existing_caption"] = str(params["custom_caption"])
            if isinstance(params.get("new_subs"), list) and params["new_subs"]:
                sub_chunks.append(" ".join(str(x) for x in params["new_subs"] if x))
        except Exception:
            pass

    if sub_chunks:
        ctx["script_or_sub"] = "\n".join(sub_chunks)[:2000]
    return ctx


def rename_video_by_product_name(video_path: str | Path, ctx: dict | None = None) -> Path:
    """Doi ten file .mp4 theo ten san pham (VD: Den_long_09h15.mp4) thay vi fbreel_xxx / output_fix."""
    vp = Path(video_path)
    if not vp.exists() or not vp.is_file():
        return vp
    rich_ctx = _read_nearby_sub_and_meta(vp, ctx)

    # Uu tien: product_name -> matched_rule -> folder_tag -> trich tu sub/hook/caption -> ten file goc (neu khong phai ma ky thuat)
    prod_cand = str(rich_ctx.get("product_name") or "").strip()
    if not prod_cand or _TECH_STEM_RE_NM.match(prod_cand) or prod_cand.lower().startswith("video_"):
        for k_hint in ("matched_rule", "folder_tag"):
            v_h = str(rich_ctx.get(k_hint) or "").strip()
            if v_h and v_h.lower() not in ("tự động", "tu dong", "default", "(tự dò theo tên file video)") and not _TECH_STEM_RE_NM.match(v_h):
                prod_cand = v_h.replace("_", " ").strip()
                break

    if not prod_cand or _TECH_STEM_RE_NM.match(prod_cand) or prod_cand.lower().startswith("video_"):
        combined_text = " . ".join(
            str(rich_ctx.get(k) or "") for k in ("existing_title", "script_or_sub", "existing_caption")
        )
        prod_cand = _extract_vi_product_phrase(combined_text)

    if not prod_cand and not _TECH_STEM_RE_NM.match(vp.stem) and not vp.stem.lower().startswith("video_"):
        prod_cand = vp.stem.replace("_", " ").strip()

    if not prod_cand:
        return vp

    slug = _slugify_vi_filename(prod_cand, max_len=40)
    if not slug or _TECH_STEM_RE_NM.match(slug):
        return vp

    ts_tag = _dt_nm.now(_VN_TZ_NM).strftime("%H%M")
    if slug.endswith(f"_{ts_tag}"):
        new_name = f"{slug}{vp.suffix}"
    else:
        new_name = f"{slug}_{ts_tag}{vp.suffix}"
    new_path = vp.with_name(new_name)
    if new_path == vp:
        return vp
    try:
        shutil.move(str(vp), str(new_path))
        return new_path
    except Exception:
        try:
            shutil.copy2(str(vp), str(new_path))
            return new_path
        except Exception:
            return vp


if "save_auto_ai_product_bundle_to_gdrive" in globals() and callable(globals()["save_auto_ai_product_bundle_to_gdrive"]):
    _orig_save_bundle_nm = globals()["save_auto_ai_product_bundle_to_gdrive"]

    def save_auto_ai_product_bundle_to_gdrive(video_path: str, source_tab: str = "tab1", extra_ctx: dict | None = None):
        vp_in = Path(str(video_path or "").strip())
        merged_ctx = _read_nearby_sub_and_meta(vp_in, extra_ctx)
        # Loc truoc ten san pham cuc bo neu chua co de khong bao gio roi ve Video_output_fix / Video_fbreel_xxx
        if not merged_ctx.get("product_name"):
            extracted = _extract_vi_product_phrase(
                " . ".join(str(merged_ctx.get(k) or "") for k in ("existing_title", "script_or_sub", "existing_caption"))
            )
            if extracted:
                merged_ctx["product_name"] = extracted
            elif merged_ctx.get("matched_rule") and str(merged_ctx["matched_rule"]).lower() not in ("tự động", "default"):
                merged_ctx["product_name"] = str(merged_ctx["matched_rule"]).replace("_", " ").strip()
            elif merged_ctx.get("folder_tag") and not _TECH_STEM_RE_NM.match(str(merged_ctx["folder_tag"])):
                merged_ctx["product_name"] = str(merged_ctx["folder_tag"]).replace("_", " ").strip()

        vp_renamed = rename_video_by_product_name(vp_in, merged_ctx)
        import inspect as _insp_nm
        _orig_params = _insp_nm.signature(_orig_save_bundle_nm).parameters
        if "extra_ctx" in _orig_params or any(p.kind == _insp_nm.Parameter.VAR_KEYWORD for p in _orig_params.values()):
            return _orig_save_bundle_nm(str(vp_renamed), source_tab=source_tab, extra_ctx=merged_ctx)
        return _orig_save_bundle_nm(str(vp_renamed), source_tab=source_tab)
# === SMART_PRODUCT_FILE_NAMING_END ===

# === VIDEO_META_INDEX_BRIDGE_START ===
_META_INDEX_FILE = Path("data") / "video_meta_index.json"


def save_video_meta_record(video_path: str | Path, ctx: dict | None = None) -> None:
    """Luu kem Tieu de, Caption, Ten/Ma san pham theo ten file video de Tab 5 & Tab 3 tu dong hien thi."""
    try:
        vp = Path(video_path)
        rich = _read_nearby_sub_and_meta(vp, ctx) if "_read_nearby_sub_and_meta" in globals() else dict(ctx or {})
        prod_name = str(rich.get("product_name") or rich.get("matched_rule") or rich.get("folder_tag") or "").strip()
        if not prod_name and "_extract_vi_product_phrase" in globals():
            prod_name = _extract_vi_product_phrase(
                " . ".join(str(rich.get(k) or "") for k in ("existing_title", "script_or_sub", "existing_caption"))
            )
        title_val = str(rich.get("existing_title") or rich.get("title") or prod_name or vp.stem).strip()
        caption_val = str(rich.get("existing_caption") or rich.get("caption") or "").strip()
        if not caption_val and rich.get("script_or_sub"):
            caption_val = str(rich["script_or_sub"]).strip()[:400]
        prod_url = str(rich.get("product_url") or "").strip()
        prod_ref = prod_name
        if prod_url and prod_url not in prod_ref:
            prod_ref = f"{prod_name} | {prod_url}".strip(" |")

        _META_INDEX_FILE.parent.mkdir(parents=True, exist_ok=True)
        db = {}
        if _META_INDEX_FILE.exists():
            try:
                db = json.loads(_META_INDEX_FILE.read_text(encoding="utf-8"))
            except Exception:
                db = {}
        if not isinstance(db, dict):
            db = {}

        rec = {
            "filename": vp.name,
            "product_name": prod_name,
            "product_ref": prod_ref,
            "title": title_val,
            "caption": caption_val,
            "product_url": prod_url,
            "updated_at": _dt_nm.now(_VN_TZ_NM).strftime("%d/%m/%Y %H:%M") if "_dt_nm" in globals() else "",
        }
        db[vp.name] = rec
        db[str(vp.resolve())] = rec
        # Giu toi da 200 ban ghi gan nhat
        if len(db) > 400:
            for old_k in list(db.keys())[:-300]:
                db.pop(old_k, None)
        _META_INDEX_FILE.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")

        # Dong bo them vao hang cho Shopee Video neu module ton tai
        try:
            from studio_all_in_one.shopee_video_scheduler import add_publish_item
            add_publish_item(
                video_path=str(vp),
                title=title_val,
                caption=caption_val,
                product_ref=prod_ref,
                dedupe_by_filename=True,
            )
        except Exception:
            pass
    except Exception:
        pass


def get_video_meta_record(video_path: str | Path) -> dict:
    """Doc lai Tieu de, Caption, Ten/Ma san pham cua 1 file video."""
    vp = Path(video_path)
    db = {}
    if _META_INDEX_FILE.exists():
        try:
            db = json.loads(_META_INDEX_FILE.read_text(encoding="utf-8"))
        except Exception:
            db = {}
    if isinstance(db, dict):
        for k in (str(vp.resolve()), vp.name):
            if isinstance(db.get(k), dict):
                return db[k]
    # Fallback doc tu job.json / file .srt cung thu muc
    rich = _read_nearby_sub_and_meta(vp, {}) if "_read_nearby_sub_and_meta" in globals() else {}
    prod_name = str(rich.get("matched_rule") or rich.get("folder_tag") or "").strip()
    if not prod_name and "_extract_vi_product_phrase" in globals():
        prod_name = _extract_vi_product_phrase(
            " . ".join(str(rich.get(k) or "") for k in ("existing_title", "script_or_sub", "existing_caption"))
        )
    return {
        "filename": vp.name,
        "product_name": prod_name,
        "product_ref": prod_name,
        "title": str(rich.get("existing_title") or prod_name or vp.stem).strip(),
        "caption": str(rich.get("existing_caption") or rich.get("script_or_sub") or "").strip()[:500],
        "product_url": "",
    }


if "rename_video_by_product_name" in globals() and callable(globals()["rename_video_by_product_name"]):
    _orig_rename_meta = globals()["rename_video_by_product_name"]

    def rename_video_by_product_name(video_path: str | Path, ctx: dict | None = None) -> Path:
        res_p = _orig_rename_meta(video_path, ctx)
        save_video_meta_record(res_p, ctx)
        return res_p
# === VIDEO_META_INDEX_BRIDGE_END ===

# === BACKGROUND_GDRIVE_WORKER_START ===
import threading as _bg_gd_th
import uuid as _bg_gd_uuid
from datetime import datetime as _bg_gd_dt, timedelta as _bg_gd_td, timezone as _bg_gd_tz

_BG_GD_TZ = _bg_gd_tz(_bg_gd_td(hours=7))
_BG_GD_STATE_FILE = Path("data") / "gdrive_bg_jobs.json"
_BG_GD_LOCK = _bg_gd_th.Lock()


def _load_bg_gd_jobs() -> list[dict]:
    if not _BG_GD_STATE_FILE.exists():
        return []
    try:
        data = json.loads(_BG_GD_STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_bg_gd_jobs(jobs: list[dict]) -> None:
    _BG_GD_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    _BG_GD_STATE_FILE.write_text(json.dumps(jobs[:80], ensure_ascii=False, indent=2), encoding="utf-8")


def list_background_gdrive_jobs(limit: int = 30) -> list[dict]:
    with _BG_GD_LOCK:
        return _load_bg_gd_jobs()[:limit]


def _run_bg_gdrive_job_thread(job_id: str) -> None:
    with _BG_GD_LOCK:
        jobs = _load_bg_gd_jobs()
        target = next((j for j in jobs if j.get("id") == job_id), None)
        if not target:
            return
        target["status"] = "running"
        target["progress"] = 25
        target["message"] = "Đang lọc tên sản phẩm & tạo thư mục trên Google Drive Pro..."
        _save_bg_gd_jobs(jobs)
        v_path = str(target.get("video_path") or "")
        src_tab = str(target.get("source_tab") or "tab1")
        ctx = dict(target.get("extra_ctx") or {})

    try:
        res = save_auto_ai_product_bundle_to_gdrive(v_path, source_tab=src_tab, extra_ctx=ctx)
        with _BG_GD_LOCK:
            jobs = _load_bg_gd_jobs()
            target = next((j for j in jobs if j.get("id") == job_id), None)
            if target:
                if res.get("ok"):
                    target["status"] = "done"
                    target["progress"] = 100
                    target["folder_name"] = res.get("folder_name", "")
                    target["folder_url"] = res.get("folder_url", "")
                    target["file_url"] = res.get("view_url", "")
                    target["message"] = f"Đã đẩy xong vào {res.get('folder_name', 'Google Drive Pro')}"
                else:
                    target["status"] = "error"
                    target["progress"] = 100
                    target["message"] = str(res.get("error") or "Lỗi đẩy lên Google Drive")
                _save_bg_gd_jobs(jobs)
    except Exception as exc:
        with _BG_GD_LOCK:
            jobs = _load_bg_gd_jobs()
            target = next((j for j in jobs if j.get("id") == job_id), None)
            if target:
                target["status"] = "error"
                target["progress"] = 100
                target["message"] = str(exc)
                _save_bg_gd_jobs(jobs)


def enqueue_background_gdrive_sync(
    video_path: str = "",
    source_tab: str = "",
    extra_ctx: dict | None = None,
    tab_key: str = "",
    category: str = "",
    folder_name: str = "",
    file_path: str = "",
    **kwargs,
) -> dict:
    video_path = str(video_path or file_path or "").strip()
    source_tab = str(source_tab or tab_key or category or folder_name or "tab1").strip()
    vp = Path(str(video_path or "").strip())
    if not vp.exists():
        raise FileNotFoundError(f"Không tìm thấy tệp video: {vp}")
    job_id = _bg_gd_uuid.uuid4().hex[:10]
    now_str = _bg_gd_dt.now(_BG_GD_TZ).strftime("%H:%M:%S %d/%m/%Y")
    job_rec = {
        "id": job_id,
        "filename": vp.name,
        "video_path": str(vp.resolve()),
        "source_tab": source_tab,
        "extra_ctx": dict(extra_ctx or {}),
        "status": "queued",
        "progress": 10,
        "created_at": now_str,
        "message": "Đang xếp hàng đẩy lên Google Drive Pro...",
        "folder_name": "",
        "folder_url": "",
        "file_url": "",
    }
    with _BG_GD_LOCK:
        jobs = _load_bg_gd_jobs()
        jobs.insert(0, job_rec)
        _save_bg_gd_jobs(jobs)

    th = _bg_gd_th.Thread(target=_run_bg_gdrive_job_thread, args=(job_id,), daemon=True)
    th.start()
    return job_rec


def retry_background_gdrive_job(job_id: str) -> bool:
    with _BG_GD_LOCK:
        jobs = _load_bg_gd_jobs()
        target = next((j for j in jobs if j.get("id") == job_id), None)
        if not target:
            return False
        target["status"] = "queued"
        target["progress"] = 10
        target["message"] = "Đang thử đẩy lại..."
        _save_bg_gd_jobs(jobs)
    th = _bg_gd_th.Thread(target=_run_bg_gdrive_job_thread, args=(job_id,), daemon=True)
    th.start()
    return True
# === BACKGROUND_GDRIVE_WORKER_END ===

# === CROSS_TAB_META_LOOKUP_START ===
import tempfile as _tf_meta


def _deep_lookup_video_metadata(video_path: str | Path) -> dict:
    """Truy xuat Tieu de, Caption, Ten/Ma san pham tu moi nguon (index, FB history, drafts, Shopee queue, bg jobs)."""
    vp = Path(video_path)
    stem_low = vp.stem.lower()
    name_low = vp.name.lower()

    out = {
        "filename": vp.name,
        "product_name": "",
        "product_ref": "",
        "title": "",
        "caption": "",
        "product_url": "",
    }

    def _fill_from_dict(d: dict):
        if not isinstance(d, dict):
            return
        params = d.get("params") if isinstance(d.get("params"), dict) else {}
        cand_prod = str(
            d.get("product_name")
            or d.get("product_ref")
            or d.get("matched_rule")
            or d.get("rule_name")
            or d.get("folder_tag")
            or params.get("product_name")
            or ""
        ).strip()
        if cand_prod and cand_prod.lower() not in ("tự động", "tu dong", "default", "(tự dò theo tên file video)"):
            if not out["product_name"]:
                out["product_name"] = cand_prod.split("|")[0].strip()
            if not out["product_ref"]:
                out["product_ref"] = cand_prod

        cand_url = str(d.get("product_url") or d.get("affiliate_url") or d.get("link") or "").strip()
        if cand_url and not out["product_url"]:
            out["product_url"] = cand_url

        cand_title = str(
            d.get("title")
            or d.get("existing_title")
            or d.get("hook_title")
            or params.get("hook_title")
            or ""
        ).strip()
        if cand_title and cand_title.lower() != stem_low and not out["title"]:
            out["title"] = cand_title

        cand_cap = str(
            d.get("caption")
            or d.get("existing_caption")
            or d.get("custom_caption")
            or d.get("message")
            or params.get("custom_caption")
            or ""
        ).strip()
        if cand_cap and not out["caption"]:
            out["caption"] = cand_cap

        if not out["caption"] and isinstance(params.get("new_subs"), list) and params["new_subs"]:
            out["caption"] = " ".join(str(x) for x in params["new_subs"] if x).strip()[:450]

    # 1. Kiem tra video_meta_index.json
    if "_META_INDEX_FILE" in globals() and _META_INDEX_FILE.exists():
        try:
            db = json.loads(_META_INDEX_FILE.read_text(encoding="utf-8"))
            if isinstance(db, dict):
                for k in (str(vp.resolve()), vp.name, vp.stem):
                    if isinstance(db.get(k), dict):
                        _fill_from_dict(db[k])
        except Exception:
            pass

    # 2. Quet cac file JSON lich su & hang cho trong studio_all_in_one/ va data/
    cand_json_files = [
        Path("studio_all_in_one/fb_post_history.json"),
        Path("studio_all_in_one/pending_draft_comments.json"),
        Path("studio_all_in_one/shopee_publish_queue.json"),
        Path("data/fb_post_history.json"),
        Path("data/pending_draft_comments.json"),
        Path("data/shopee_publish_queue.json"),
    ]
    for jf in cand_json_files:
        if not jf.exists():
            continue
        try:
            raw_j = json.loads(jf.read_text(encoding="utf-8", errors="ignore"))
            items = raw_j if isinstance(raw_j, list) else (list(raw_j.values()) if isinstance(raw_j, dict) else [])
            for it in items:
                if not isinstance(it, dict):
                    continue
                blob_s = json.dumps(it, ensure_ascii=False).lower()
                if name_low in blob_s or (len(stem_low) >= 6 and stem_low in blob_s):
                    _fill_from_dict(it)
        except Exception:
            pass

    # 3. Quet job.json & file .srt/.txt trong thu muc cha va thu muc tam bg_jobs
    search_dirs = [vp.parent]
    tmp_base = Path(_tf_meta.gettempdir())
    for sub_tmp in ("fb_reels_bg_jobs", "ai_video_studio_bg_jobs", "shopee_video_bg_jobs"):
        d_t = tmp_base / sub_tmp
        if d_t.exists():
            search_dirs.append(d_t)

    for sdir in search_dirs:
        if not sdir.exists():
            continue
        for jf in sdir.rglob("job.json"):
            try:
                raw_txt = jf.read_text(encoding="utf-8", errors="ignore")
                if name_low in raw_txt.lower() or (len(stem_low) >= 6 and stem_low in raw_txt.lower()) or jf.parent == vp.parent:
                    _fill_from_dict(json.loads(raw_txt))
            except Exception:
                pass

    # 4. Doc file .srt / .txt cung ten hoac cung thu muc
    sub_text = ""
    for sf in [vp.with_suffix(".srt"), vp.with_suffix(".txt"), vp.parent / "subs.srt", vp.parent / "script.txt"]:
        if sf.exists() and sf.is_file():
            try:
                lines_s = [
                    ln.strip() for ln in sf.read_text(encoding="utf-8", errors="ignore").splitlines()
                    if ln.strip() and not ln.strip().isdigit() and "-->" not in ln
                ]
                if lines_s:
                    sub_text = " ".join(lines_s)
                    break
            except Exception:
                pass

    if not out["caption"] and sub_text:
        out["caption"] = sub_text[:450]

    # 5. Loc cum danh tu san pham (VD: 'Den long...') neu product_name van trong
    if not out["product_name"] and "_extract_vi_product_phrase" in globals():
        extracted_p = _extract_vi_product_phrase(f"{out['title']} . {sub_text} . {out['caption']}")
        if extracted_p:
            out["product_name"] = extracted_p

    if out["product_name"] and not out["product_ref"]:
        out["product_ref"] = out["product_name"]
    if out["product_url"] and out["product_url"] not in out["product_ref"]:
        out["product_ref"] = f"{out['product_ref']} | {out['product_url']}".strip(" |")

    if not out["title"]:
        out["title"] = out["product_name"] or vp.stem

    return out


get_video_meta_record = _deep_lookup_video_metadata
# === CROSS_TAB_META_LOOKUP_END ===

# === AI_SUB_PRODUCT_DETECTOR_ALL_TABS_START ===
import urllib.request as _ureq_ai

_AI_PROD_CACHE: dict[str, dict] = {}


def _ai_guess_product_from_sub(sub_and_text: str, fallback_title: str = "") -> dict:
    """Dung Gemini AI doc noi dung sub/loi thoai de doan chinh xac ten san pham & tao tieu de/caption."""
    cleaned = re.sub(r"\s+", " ", str(sub_and_text or "")).strip()
    if len(cleaned) < 8:
        return {}
    cache_k = cleaned[:300]
    if cache_k in _AI_PROD_CACHE:
        return dict(_AI_PROD_CACHE[cache_k])

    api_key = ""
    if "_resolve_gemini_api_key_safe" in globals() and callable(globals()["_resolve_gemini_api_key_safe"]):
        api_key = str(globals()["_resolve_gemini_api_key_safe"]() or "").strip()
    if not api_key:
        try:
            from studio_all_in_one.admin_config import get_secret
            api_key = str(get_secret("GEMINI_API_KEY") or "").strip()
        except Exception:
            api_key = ""
    if not api_key:
        return {}

    models = ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest"]
    if "_list_available_gemini_models" in globals() and callable(globals()["_list_available_gemini_models"]):
        try:
            avail = globals()["_list_available_gemini_models"](api_key)
            if avail:
                models = [m for m in avail if "flash" in m][:3] or avail[:2]
        except Exception:
            pass

    prompt = (
        "Ban la chuyen gia thuong mai dien tu Viet Nam. Hay doc doan phu de / loi thoai video duoi day "
        "va xac dinh CHINH XAC ten san pham dang duoc review/gioi thieu trong video.\n"
        "Yeu cau:\n"
        "- product_name: Ten san pham tieng Viet co dau, ngan gon 2-6 tu (VD: 'Den long Hoi An', 'May hut bui giuong nem', 'Ke gia vi xoay 360'). Tuyet doi khong tra ve ma file hay cau dai.\n"
        "- title: Tieu de hook thu hut 6-12 tu.\n"
        "- caption: Caption ngan gon 1-2 cau kem 3-4 hashtag lien quan.\n\n"
        f"Tieu de goi y: {fallback_title}\n"
        f"Noi dung phu de / loi thoai:\n{cleaned[:1800]}"
    )

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 350,
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "product_name": {"type": "STRING"},
                    "title": {"type": "STRING"},
                    "caption": {"type": "STRING"},
                },
                "required": ["product_name", "title", "caption"],
            },
        },
    }

    for mdl in models:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={api_key}"
            req = _ureq_ai.Request(
                url,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with _ureq_ai.urlopen(req, timeout=14) as resp:
                raw_resp = json.loads(resp.read().decode("utf-8", errors="ignore"))
            cands = raw_resp.get("candidates") or []
            if not cands:
                continue
            parts = ((cands[0].get("content") or {}).get("parts")) or []
            txt_json = "".join(str(p.get("text") or "") for p in parts).strip()
            if txt_json.startswith("```"):
                txt_json = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt_json).strip()
            parsed = json.loads(txt_json)
            if isinstance(parsed, dict) and str(parsed.get("product_name") or "").strip():
                p_clean = str(parsed["product_name"]).strip(" .,;:!?\"'")
                if len(p_clean) >= 2 and not _TECH_STEM_RE_NM.match(p_clean):
                    res_obj = {
                        "product_name": p_clean[0].upper() + p_clean[1:],
                        "title": str(parsed.get("title") or "").strip(),
                        "caption": str(parsed.get("caption") or "").strip(),
                    }
                    _AI_PROD_CACHE[cache_k] = res_obj
                    return dict(res_obj)
        except Exception:
            continue
    return {}


def smart_rename_and_index_video(video_path: str | Path, ctx: dict | None = None) -> Path:
    """Ham dung chung cho MOI TAB: Doc sub -> Goi AI doan ten san pham -> Doi ten file .mp4 -> Luu metadata."""
    vp = Path(video_path)
    if not vp.exists() or not vp.is_file():
        return vp

    rich = _read_nearby_sub_and_meta(vp, ctx)
    sub_blob = " . ".join(
        str(rich.get(k) or "") for k in ("script_or_sub", "existing_title", "existing_caption")
    ).strip(" .")

    cur_prod = str(rich.get("product_name") or "").strip()
    if not cur_prod or _TECH_STEM_RE_NM.match(cur_prod) or cur_prod.lower().startswith("video_"):
        ai_res = _ai_guess_product_from_sub(sub_blob, fallback_title=str(rich.get("existing_title") or ""))
        if ai_res.get("product_name"):
            rich["product_name"] = ai_res["product_name"]
            if not rich.get("existing_title") and ai_res.get("title"):
                rich["existing_title"] = ai_res["title"]
            if not rich.get("existing_caption") and ai_res.get("caption"):
                rich["existing_caption"] = ai_res["caption"]

    new_vp = rename_video_by_product_name(vp, rich)
    save_video_meta_record(new_vp, rich)
    return new_vp
# === AI_SUB_PRODUCT_DETECTOR_ALL_TABS_END ===

# === SMART_PRODUCT_FILE_NAMING_V2_START ===
import unicodedata as _ud_nm2
from datetime import datetime as _dt_nm2, timedelta as _td_nm2, timezone as _tz_nm2

_VN_TZ_NM2 = _tz_nm2(_td_nm2(hours=7))
_BAD_STEM_RE_V2 = re.compile(
    r"^(?:\d{1,6}|v\d+|vid_?\d+|clip_?\d+|raw_?\d+|img_?\d+|pxl_?\d+|zalo_?\d+|"
    r"fbreel_[a-z0-9]+|remix_[a-z0-9]+|shopee_[a-z0-9]+|douyin_[a-z0-9]+|tiktok_[a-z0-9]+|"
    r"output(?:_fix)?|final(?:_\d+)?|temp|tmp|video(?:_\d+)?|download(?:_\d+)?|untitled)$",
    flags=re.IGNORECASE,
)


def _is_generic_stem_v2(val: str) -> bool:
    s = re.sub(r"[^a-zA-Z0-9_]+", "", str(val or "").strip())
    if not s or len(s) < 3 or s.isdigit():
        return True
    return bool(_BAD_STEM_RE_V2.match(s))


def _slugify_vi_v2(text: str, max_len: int = 42) -> str:
    s = str(text or "").strip().replace("đ", "d").replace("Đ", "D")
    s = _ud_nm2.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_")
    return s[:max_len].strip("_")


def _extract_product_from_text_v2(raw_text: str) -> str:
    """Trich ten san pham tieng Viet tu sub/caption: uu tien cum danh tu, fallback 5 tu dau sach."""
    if "_extract_vi_product_phrase" in globals():
        p1 = str(globals()["_extract_vi_product_phrase"](raw_text) or "").strip()
        if p1 and not _is_generic_stem_v2(_slugify_vi_v2(p1)):
            return p1

    # Fallback: lay dong dau tien sach (bo hashtag, link, emoji, tu cam than dau cau)
    for ln in str(raw_text or "").splitlines():
        s = re.sub(r"https?://\S+|#\S+", "", ln).strip()
        s = re.sub(r"[^\w\sÀ-ỹà-ỹ-]", " ", s)
        s = re.sub(r"\s+", " ", s).strip()
        if len(s) < 4:
            continue
        words = s.split()
        lead_junk = {
            "mọi", "người", "ơi", "các", "bác", "nhà", "mình", "xem", "này", "nè",
            "trời", "ui", "trời", "chị", "em", "anh", "cô", "chú", "hôm", "nay",
            "review", "unbox", "đập", "hộp", "siêu", "phẩm", "deal", "hời", "săn",
        }
        while len(words) > 2 and words[0].lower() in lead_junk:
            words.pop(0)
        cand = " ".join(words[:5]).strip()
        if len(cand) >= 4 and not _is_generic_stem_v2(_slugify_vi_v2(cand)):
            return cand
    return ""


def _infer_product_name_ai_fast_v2(text_blob: str, api_key: str = "") -> str:
    """Goi nhanh Gemini trich dung 2-5 tu ten san pham tieng Viet (timeout 8s, khong lam treo render)."""
    blob = re.sub(r"\s+", " ", str(text_blob or "")).strip()[:900]
    if len(blob) < 8:
        return ""
    key = str(api_key or "").strip()
    if not key:
        try:
            from studio_all_in_one.admin_config import get_secret
            key = str(get_secret("GEMINI_API_KEY") or "").strip()
        except Exception:
            key = ""
    if not key:
        return ""
    try:
        import requests as _rq_ai
        prompt = (
            "Đọc đoạn phụ đề/mô tả video bán hàng sau và trả về DUY NHẤT tên sản phẩm chính "
            "(2 đến 5 từ tiếng Việt ngắn gọn, không dấu câu, không giải thích, VD: Nồi chiên không dầu, Đèn lồng trung thu):\n"
            + blob
        )
        r = _rq_ai.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={key}",
            json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.1, "maxOutputTokens": 24}},
            timeout=8,
        )
        if r.status_code == 200:
            cands = (r.json() or {}).get("candidates") or []
            if cands:
                parts = ((cands[0].get("content") or {}).get("parts") or [])
                if parts:
                    ans = str(parts[0].get("text") or "").splitlines()[0].strip(" .,:;\"'*#-")
                    if 3 <= len(ans) <= 45 and not _is_generic_stem_v2(_slugify_vi_v2(ans)):
                        return ans
    except Exception:
        pass
    return ""


def rename_video_by_product_name(video_path: str | Path, ctx: dict | None = None) -> Path:
    """Doi ten file MP4 theo ten san pham (bo qua ten so 01/02, fbreel_xxx, output_fix)."""
    vp = Path(video_path)
    if not vp.exists() or not vp.is_file():
        return vp
    rich_ctx = _read_nearby_sub_and_meta(vp, ctx) if "_read_nearby_sub_and_meta" in globals() else dict(ctx or {})

    prod_cand = ""
    # 1. Uu tien product_name / matched_rule / folder_tag NEU khong phai ten so/ky thuat
    skip_labels = {
        "tự động", "tu dong", "default", "không gắn link", "khong gan link",
        "nhập tay trực tiếp", "nhap tay truc tiep", "(tự dò theo tên file video)",
    }
    for k_hint in ("product_name", "matched_rule", "folder_tag"):
        v_h = str(rich_ctx.get(k_hint) or "").strip()
        if v_h and v_h.lower() not in skip_labels and not _is_generic_stem_v2(_slugify_vi_v2(v_h)):
            prod_cand = v_h.replace("_", " ").strip()
            break

    # 2. Doc tu sub / hook / caption (uu tien AI Gemini -> trich cum danh tu -> 5 tu dau)
    combined_text = "\n".join(
        str(rich_ctx.get(k) or "").strip()
        for k in ("existing_title", "script_or_sub", "existing_caption")
        if str(rich_ctx.get(k) or "").strip()
    )
    if not prod_cand and combined_text:
        prod_cand = _infer_product_name_ai_fast_v2(combined_text, str(rich_ctx.get("gemini_api_key") or ""))
    if not prod_cand and combined_text:
        prod_cand = _extract_product_from_text_v2(combined_text)

    # 3. Chi dung ten file goc neu khong phai ten so / ten ky thuat
    if not prod_cand and not _is_generic_stem_v2(vp.stem):
        prod_cand = vp.stem.replace("_", " ").strip()

    slug = _slugify_vi_v2(prod_cand, max_len=40)
    if not slug or _is_generic_stem_v2(slug):
        return vp

    ts_tag = _dt_nm2.now(_VN_TZ_NM2).strftime("%H%M")
    new_name = f"{slug}{vp.suffix}" if slug.endswith(f"_{ts_tag}") else f"{slug}_{ts_tag}{vp.suffix}"
    new_path = vp.with_name(new_name)
    if new_path == vp:
        return vp
    try:
        shutil.move(str(vp), str(new_path))
        return new_path
    except Exception:
        try:
            shutil.copy2(str(vp), str(new_path))
            return new_path
        except Exception:
            return vp
# === SMART_PRODUCT_FILE_NAMING_V2_END ===

# === MARKETING_COPY_V6_START ===
import json as _mc6_json
import os as _mc6_os
import re as _mc6_re
import unicodedata as _mc6_ud
import requests as _mc6_req
from datetime import datetime as _mc6_dt, timezone as _mc6_tz, timedelta as _mc6_td
from pathlib import Path as _Mc6Path

_MC6_VN_TZ = _mc6_tz(_mc6_td(hours=7))
_MC6_VN_DIAC_RE = _mc6_re.compile(
    r"[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]",
    _mc6_re.I,
)


def _mc6_ascii(s: str) -> str:
    t = _mc6_ud.normalize("NFC", str(s or "")).replace("đ", "d").replace("Đ", "D")
    t = _mc6_ud.normalize("NFD", t)
    t = "".join(ch for ch in t if _mc6_ud.category(ch) != "Mn")
    return _mc6_re.sub(r"\s+", " ", t).strip().lower()


def _mc6_is_slug_junk(s: str) -> bool:
    t = str(s or "").strip()
    if not t:
        return True
    if _mc6_re.match(r"^(?:video_|fbreel_|remix_|clip_|out_|mashup_)", t, _mc6_re.I):
        return True
    if "_" in t and not _MC6_VN_DIAC_RE.search(t):
        return True
    if len(t.split()) >= 4 and not _MC6_VN_DIAC_RE.search(t):
        return True
    return False


def _mc6_get_gemini_key() -> str:
    try:
        from studio_all_in_one.admin_config import get_secret as _ac_sec
        k = str(_ac_sec("GEMINI_API_KEY") or "").strip()
        if k:
            return k
    except Exception:
        pass
    return str(_mc6_os.environ.get("GEMINI_API_KEY") or _mc6_os.environ.get("GOOGLE_API_KEY") or "").strip()


def _mc6_read_srt_lines(srt_path: _Mc6Path) -> list[str]:
    if not srt_path.exists():
        return []
    out = []
    try:
        for ln in srt_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = ln.strip()
            if not s or s.isdigit() or "-->" in s:
                continue
            s = _mc6_re.sub(r"<[^>]+>", "", s).strip()
            if s and (not out or out[-1] != s):
                out.append(s)
    except Exception:
        pass
    return out


def _mc6_collect_video_context(vp: _Mc6Path) -> dict:
    """Gom toan bo ngu canh THAT cua video: ten SP tieng Viet co dau, tieu de, caption, loi thoai sub_lines."""
    ctx = {
        "product_name": "",
        "shopee_title": "",
        "shopee_caption": "",
        "sub_lines": [],
        "sub_text": "",
    }
    # 1. Doc sidecar .meta.json / .json cung ten hoac trong thu muc
    sidecars = [
        vp.with_suffix(".meta.json"),
        vp.parent / f"{vp.stem}.meta.json",
        vp.with_suffix(".json"),
        vp.parent / "_last_tab7_meta.json",
    ]
    for cand in sidecars:
        if cand.exists() and cand.is_file():
            try:
                jd = _mc6_json.loads(cand.read_text(encoding="utf-8", errors="ignore"))
                if isinstance(jd, dict):
                    for k in ("product_name", "shopee_title", "shopee_caption", "sub_text"):
                        if jd.get(k) and not ctx[k]:
                            ctx[k] = str(jd[k]).strip()
                    if isinstance(jd.get("sub_lines"), list) and not ctx["sub_lines"]:
                        ctx["sub_lines"] = [str(x).strip() for x in jd["sub_lines"] if str(x).strip()]
            except Exception:
                pass

    # 2. Doc file .srt cung ten neu chua co sub_lines
    if not ctx["sub_lines"]:
        srt_lines = _mc6_read_srt_lines(vp.with_suffix(".srt"))
        if srt_lines:
            ctx["sub_lines"] = srt_lines

    # 3. Lay them tu Streamlit session_state neu dang chay trong app
    try:
        import streamlit as _st6
        ss = getattr(_st6, "session_state", {}) or {}
        if not ctx["product_name"]:
            for k in ("p8_product_name", "tab8_product_name", "product_name", "prod_name"):
                v = str(ss.get(k) or "").strip()
                if v and not _mc6_is_slug_junk(v):
                    ctx["product_name"] = v
                    break
        for list_k in ("tab8_results", "p8_results", "mashup_results"):
            rows = ss.get(list_k)
            if isinstance(rows, list):
                for row in rows:
                    if isinstance(row, dict) and vp.name in str(row.get("video_path") or row.get("path") or ""):
                        ctx["product_name"] = ctx["product_name"] or str(row.get("product_name") or "").strip()
                        ctx["shopee_title"] = ctx["shopee_title"] or str(row.get("shopee_title") or "").strip()
                        ctx["shopee_caption"] = ctx["shopee_caption"] or str(row.get("shopee_caption") or "").strip()
                        if not ctx["sub_lines"] and isinstance(row.get("sub_lines"), list):
                            ctx["sub_lines"] = [str(x).strip() for x in row["sub_lines"] if str(x).strip()]
                        if not ctx["sub_text"]:
                            ctx["sub_text"] = str(row.get("sub_text") or "").strip()
    except Exception:
        pass

    if not ctx["sub_text"] and ctx["sub_lines"]:
        ctx["sub_text"] = " ".join(ctx["sub_lines"]).strip()
    elif ctx["sub_text"] and not ctx["sub_lines"]:
        ctx["sub_lines"] = [s.strip() for s in _mc6_re.split(r"(?<=[.!?])\s+|\n+", ctx["sub_text"]) if len(s.strip()) >= 8]

    return ctx


def _mc6_pick_best_video_sentence(sub_lines: list[str], sub_text: str) -> str:
    """Lay truc tiep 1-2 cau dat gia nhat ngay trong loi thoai video lam caption."""
    sents = [s.strip() for s in (sub_lines or []) if len(s.strip()) >= 12]
    if not sents and sub_text:
        sents = [s.strip() for s in _mc6_re.split(r"(?<=[.!?])\s+|\n+", sub_text) if len(s.strip()) >= 12]
    if not sents:
        return ""
    cta_re = _mc6_re.compile(r"\b(?:giỏ\s*hàng|góc\s*trái|đặt\s*hàng|bấm\s*ngay|nhấn\s*ngay|link\s*bên\s*dưới)\b", _mc6_re.I)
    non_cta = [s for s in sents if not cta_re.search(s)]
    pool = non_cta if non_cta else sents
    picked = pool[:2] if len(pool) >= 2 and len(" ".join(pool[:2])) <= 170 else [pool[0]]
    cap = " ".join(picked).strip().rstrip(".") + "."
    if not cta_re.search(cap):
        cap += " Mình để sẵn ở giỏ hàng góc trái màn hình nhé!"
    return cap


def _mc6_build_hashtags(product_name: str, extra_tags: list[str] | None = None) -> str:
    tags: list[str] = []

    def _add(t: str):
        tk = _mc6_re.sub(r"[^a-z0-9]", "", _mc6_ascii(t))
        if 3 <= len(tk) <= 28:
            ht = f"#{tk}"
            if ht not in tags:
                tags.append(ht)

    for et in (extra_tags or []):
        _add(et)

    pn_ascii = _mc6_ascii(product_name)
    pn_words = [
        w for w in _mc6_re.findall(r"[a-z0-9]+", pn_ascii)
        if w not in {"cho", "cua", "va", "voi", "co", "khong", "ket", "noi", "loai", "chinh", "hang"}
    ]
    if len(pn_words) >= 2:
        _add("".join(pn_words[:3]))
        _add("".join(pn_words[-2:]))
    elif pn_words:
        _add(pn_words[0])

    for base in ("reviewchanthat", "giadinhsudo", "shopeevideo", "xuhuong", "hangtotgiatot"):
        _add(base)
    return " ".join(tags[:7])


def _mc6_generate_marketing_pack(vp: _Mc6Path, ctx: dict) -> dict:
    """Tao bo copy 100% tieng Viet co dau, copy la dang ngay, lay y dat gia tu chinh loi thoai video."""
    prod = str(ctx.get("product_name") or "").strip()
    if _mc6_is_slug_junk(prod):
        prod = ""
    raw_stem = _mc6_re.sub(r"^(?:Video_|fbreel_|remix_|mashup_)", "", vp.stem, flags=_mc6_re.I)
    raw_stem = _mc6_re.sub(r"_(?:V\d+|\d{4,8})+$", "", raw_stem).replace("_", " ").strip()

    sub_text = str(ctx.get("sub_text") or "").strip()
    sub_lines = list(ctx.get("sub_lines") or [])
    cur_title = str(ctx.get("shopee_title") or "").strip()
    cur_cap = str(ctx.get("shopee_caption") or "").strip()

    api_key = _mc6_get_gemini_key()
    ai_pack = None
    if api_key and (prod or sub_text or raw_stem):
        prompt = (
            "Bạn là chuyên gia Content Marketing Shopee Video / TikTok / Facebook Reels (phong cách Gia Đình Su Đô: chân thật, súc tích, copy là đăng ngay).\n"
            f"- Tên sản phẩm gốc: {prod or '(chưa có dấu — suy ra tiếng Việt có dấu chuẩn từ: ' + raw_stem + ')'}\n"
            f"- Tiêu đề gợi ý hiện có: {cur_title or '(chưa có)'}\n"
            f"- Lời thoại / phụ đề TRONG VIDEO:\n{sub_text[:1200] or '(chưa có)'}\n\n"
            "YÊU CẦU BẮT BUỘC:\n"
            "1. `product_name_vi`: Tên sản phẩm 100% TIẾNG VIỆT CÓ DẤU ĐẦY ĐỦ, hoàn chỉnh (KHÔNG không dấu, KHÔNG cắt cụt chữ, KHÔNG dính mã file).\n"
            "2. `hook_title`: 1 tiêu đề đăng bài 100% TIẾNG VIỆT CÓ DẤU (8-16 từ), hấp dẫn, đúng sản phẩm & điểm ăn tiền nhất (CẤM kiểu 'Review thực tế ... - Đáng mua nhất hôm nay').\n"
            "3. `caption`: 1-2 câu ngắn (20-45 từ) lấy/chắt lọc trực tiếp câu hay nhất từ lời thoại trong video, giọng người dùng chia sẻ thật, cuối dẫn tự nhiên về giỏ hàng góc trái. Cấm văn mẫu sáo rỗng.\n"
            "4. `pinned_comment`: 1 bình luận ghim ngắn gọn, nhắc đúng tên sản phẩm có dấu + mời xem ưu đãi ở giỏ hàng góc trái.\n"
            "5. `hashtags`: 3-4 từ khóa hashtag không dấu đúng ngách sản phẩm.\n"
            "Chỉ trả về DUY NHẤT 1 JSON hợp lệ:\n"
            '{"product_name_vi":"...","hook_title":"...","caption":"...","pinned_comment":"...","hashtags":["..."]}'
        )
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 450, "responseMimeType": "application/json"},
        }
        for model in ("gemini-2.5-flash-lite", "gemini-2.5-flash"):
            try:
                r = _mc6_req.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
                    json=payload,
                    timeout=10,
                )
                if r.status_code != 200:
                    continue
                jd = r.json() or {}
                parts = (((jd.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
                txt = "".join(str(pt.get("text") or "") for pt in parts).strip()
                m_j = _mc6_re.search(r"\{[\s\S]*\}", txt)
                if m_j:
                    ai_pack = _mc6_json.loads(m_j.group(0))
                    break
            except Exception:
                continue

    if isinstance(ai_pack, dict) and str(ai_pack.get("hook_title") or "").strip():
        prod_vi = str(ai_pack.get("product_name_vi") or prod or raw_stem).strip()
        hook_vi = str(ai_pack.get("hook_title") or "").strip()
        cap_vi = str(ai_pack.get("caption") or "").strip()
        cmt_vi = str(ai_pack.get("pinned_comment") or "").strip()
        ht_list = ai_pack.get("hashtags") if isinstance(ai_pack.get("hashtags"), list) else []
    else:
        prod_vi = prod or raw_stem or "Sản phẩm tiện ích"
        hook_vi = cur_title if (cur_title and _MC6_VN_DIAC_RE.search(cur_title)) else f"{prod_vi}: Dùng thực tế có đáng mua không?"
        cap_vi = _mc6_pick_best_video_sentence(sub_lines, sub_text)
        if not cap_vi:
            cap_vi = cur_cap if (cur_cap and _MC6_VN_DIAC_RE.search(cur_cap)) else f"Trải nghiệm thực tế {prod_vi} — gọn nhẹ, tiện dụng, đặt ngay tại giỏ hàng góc trái màn hình nhé!"
        cmt_vi = f"Mình có gắn sẵn {prod_vi} chính hãng ở giỏ hàng góc trái màn hình, mọi người bấm vào xem ưu đãi hôm nay nhé!"
        ht_list = []

    return {
        "product_name": prod_vi,
        "hook_title": hook_vi,
        "caption": cap_vi,
        "pinned_comment": cmt_vi,
        "hashtags": _mc6_build_hashtags(prod_vi, ht_list),
    }


def _mc6_format_bundle_txt(pack: dict) -> str:
    now_s = _mc6_dt.now(_MC6_VN_TZ).strftime("%d/%m/%Y %H:%M:%S")
    return (
        f"TÊN SẢN PHẨM: {pack['product_name']}\n"
        f"NGÀY GIỜ TẠO: {now_s}\n"
        f"{'=' * 50}\n"
        f"1. TIÊU ĐỀ / HOOK:\n"
        f"{pack['hook_title']}\n\n"
        f"2. CAPTION BÀI ĐĂNG:\n"
        f"{pack['caption']}\n\n"
        f"3. BÌNH LUẬN GHIM (CMT):\n"
        f"{pack['pinned_comment']}\n\n"
        f"4. HASHTAG:\n"
        f"{pack['hashtags']}\n"
    )


if "save_auto_ai_product_bundle_to_gdrive" in globals() and not getattr(save_auto_ai_product_bundle_to_gdrive, "_mc6_wrapped", False):
    _mc6_orig_save_bundle = save_auto_ai_product_bundle_to_gdrive

    def save_auto_ai_product_bundle_to_gdrive(video_path: str, source_tab: str = "tab2", **kwargs) -> dict:
        vp = _Mc6Path(str(video_path or "").strip())
        if not vp.exists() or not vp.is_file():
            return _mc6_orig_save_bundle(video_path, source_tab=source_tab)

        ctx = _mc6_collect_video_context(vp)
        for k_in in ("product_name", "shopee_title", "shopee_caption", "sub_text"):
            if kwargs.get(k_in) and not ctx.get(k_in):
                ctx[k_in] = str(kwargs[k_in]).strip()
        if isinstance(kwargs.get("sub_lines"), list) and not ctx.get("sub_lines"):
            ctx["sub_lines"] = [str(x).strip() for x in kwargs["sub_lines"] if str(x).strip()]

        pack = _mc6_generate_marketing_pack(vp, ctx)
        local_txt = vp.with_suffix(".txt")
        try:
            local_txt.write_text(_mc6_format_bundle_txt(pack), encoding="utf-8")
        except Exception:
            pass

        res = _mc6_orig_save_bundle(str(vp), source_tab=source_tab)
        if not isinstance(res, dict):
            res = {"ok": bool(res)}

        # Cap nhat lai file .txt & ten thu muc tieng Viet co dau tren Google Drive
        try:
            service, _ = _build_service()
            folder_url = str(res.get("folder_url") or "")
            m_fid = _mc6_re.search(r"/folders/([A-Za-z0-9_-]+)", folder_url)
            folder_id = str(res.get("folder_id") or (m_fid.group(1) if m_fid else "")).strip()
            if service and folder_id:
                from googleapiclient.http import MediaFileUpload as _Mc6Media
                q = f"'{folder_id}' in parents and mimeType = 'text/plain' and trashed = false"
                ex_txts = service.files().list(q=q, fields="files(id, name)").execute().get("files", [])
                media = _Mc6Media(str(local_txt), mimetype="text/plain; charset=utf-8", resumable=True)
                if ex_txts:
                    service.files().update(fileId=ex_txts[0]["id"], media_body=media).execute()
                else:
                    service.files().create(
                        body={"name": local_txt.name, "parents": [folder_id]},
                        media_body=media,
                        fields="id",
                    ).execute()
                cur_fn = str(res.get("product_folder") or res.get("folder_name") or "")
                if _mc6_is_slug_junk(cur_fn) or cur_fn.lower().startswith("video_"):
                    clean_fn = _mc6_re.sub(r'[\\/:*?"<>|]+', " ", pack["product_name"]).strip()[:60]
                    ts_vn = _mc6_dt.now(_MC6_VN_TZ).strftime("%d-%m-%Y %Hh%M")
                    new_fn = f"{clean_fn} ({ts_vn})"
                    service.files().update(fileId=folder_id, body={"name": new_fn}).execute()
                    res["product_folder"] = new_fn
        except Exception:
            pass

        res["marketing_pack"] = pack
        res["local_txt"] = str(local_txt)
        return res

    save_auto_ai_product_bundle_to_gdrive._mc6_wrapped = True
# === MARKETING_COPY_V6_END ===
