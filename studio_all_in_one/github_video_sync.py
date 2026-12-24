import os
import json
import base64
import shutil
import subprocess
import urllib.request
import urllib.error
from pathlib import Path

SHARED_VID_DIR = Path("shared_videos")
SHARED_VID_DIR.mkdir(parents=True, exist_ok=True)
MAX_SYNC_VIDEOS = 15
MAX_FILE_MB = 45.0
REPO_SLUG = "hacongdong95/ai-video-studio"
BRANCH = "main"


def _get_github_token() -> str:
    tok = os.environ.get("GITHUB_TOKEN", "").strip() or os.environ.get("GH_TOKEN", "").strip()
    if tok:
        return tok
    try:
        import streamlit as st
        for k in ("GITHUB_TOKEN", "GH_TOKEN", "github_token"):
            if k in st.secrets and str(st.secrets[k]).strip():
                return str(st.secrets[k]).strip()
    except Exception:
        pass
    return ""


def _prune_old_shared_videos() -> None:
    vids = sorted(
        [p for p in SHARED_VID_DIR.glob("*.mp4") if p.is_file()],
        key=lambda x: x.stat().st_mtime,
        reverse=True,
    )
    for old_p in vids[MAX_SYNC_VIDEOS:]:
        try:
            old_p.unlink()
        except Exception:
            pass


def get_github_raw_url(filename: str) -> str:
    return f"https://raw.githubusercontent.com/{REPO_SLUG}/{BRANCH}/shared_videos/{filename}"


def _api_upsert_file(gh_token: str, repo_path: str, local_path: Path, message: str) -> tuple[bool, str]:
    api_url = f"https://api.github.com/repos/{REPO_SLUG}/contents/{repo_path}"
    headers = {
        "Authorization": f"Bearer {gh_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "ai-video-studio-sync",
    }
    sha = None
    try:
        req_get = urllib.request.Request(f"{api_url}?ref={BRANCH}", headers=headers, method="GET")
        with urllib.request.urlopen(req_get, timeout=20) as resp:
            sha = json.loads(resp.read().decode("utf-8")).get("sha")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return False, f"GitHub API GET lỗi HTTP {e.code}"
    except Exception as e:
        return False, f"GitHub API GET lỗi: {e}"

    b64_content = base64.b64encode(local_path.read_bytes()).decode("ascii")
    payload = {
        "message": message,
        "content": b64_content,
        "branch": BRANCH,
    }
    if sha:
        payload["sha"] = sha

    req_put = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={**headers, "Content-Type": "application/json"},
        method="PUT",
    )
    try:
        with urllib.request.urlopen(req_put, timeout=90) as resp:
            if resp.status in (200, 201):
                return True, "OK"
            return False, f"HTTP {resp.status}"
    except urllib.error.HTTPError as e:
        err_txt = e.read().decode("utf-8", errors="ignore")
        return False, f"HTTP {e.code}: {err_txt[:180]}"
    except Exception as e:
        return False, str(e)


def push_video_to_github(src_video_path: str) -> tuple[bool, str, str]:
    src = Path(src_video_path)
    if not src.exists():
        return False, "Không tìm thấy file video nguồn.", ""
    size_mb = src.stat().st_size / (1024 * 1024)
    if size_mb > MAX_FILE_MB:
        return False, f"Video nặng {size_mb:.1f} MB (vượt ngưỡng {MAX_FILE_MB:.0f} MB của GitHub).", ""

    SHARED_VID_DIR.mkdir(parents=True, exist_ok=True)
    dest = SHARED_VID_DIR / src.name
    if src.resolve() != dest.resolve():
        shutil.copy2(str(src), str(dest))
    _prune_old_shared_videos()

    # 1. Uu tien dung GitHub REST API neu co GITHUB_TOKEN (chay duoc tren ca Streamlit Cloud & PC)
    gh_tok = _get_github_token()
    if gh_tok:
        ok_vid, msg_vid = _api_upsert_file(
            gh_tok,
            f"shared_videos/{dest.name}",
            dest,
            f"Sync rendered video {dest.name} via GitHub API",
        )
        for meta_cand in ["video_meta_index.json", "studio_all_in_one/video_meta_index.json"]:
            mp = Path(meta_cand)
            if mp.exists():
                _api_upsert_file(gh_tok, meta_cand, mp, f"Update metadata for {dest.name}")
        if ok_vid:
            return True, f"Đã đẩy `{dest.name}` ({size_mb:.1f} MB) lên GitHub!", get_github_raw_url(dest.name)
        return False, f"Lỗi đẩy qua GitHub API: {msg_vid}", ""

    # 2. Fallback dung git push cuc bo (tren may tinh o nha / cong ty)
    try:
        files_to_add = ["shared_videos"]
        for meta_cand in ["video_meta_index.json", "studio_all_in_one/video_meta_index.json"]:
            if Path(meta_cand).exists():
                files_to_add.append(meta_cand)
        subprocess.run(["git", "add", "-A"] + files_to_add, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        subprocess.run(
            ["git", "commit", "-m", f"Sync rendered video {dest.name} to GitHub"],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            timeout=30,
        )
        p_push = subprocess.run(["git", "push"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
        if p_push.returncode == 0:
            return True, f"Đã đẩy `{dest.name}` ({size_mb:.1f} MB) lên GitHub!", get_github_raw_url(dest.name)
        return (
            False,
            "Chưa cấu hình `GITHUB_TOKEN` trong Streamlit Secrets nên Cloud chưa tự đẩy lên GitHub được (video vẫn đã lưu sẵn trong `output/` để dùng ngay ở Tab 8).",
            "",
        )
    except Exception as e:
        return False, f"Chưa cấu hình `GITHUB_TOKEN` trên Cloud ({e}).", ""
