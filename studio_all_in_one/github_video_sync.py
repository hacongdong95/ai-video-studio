import shutil
import subprocess
from pathlib import Path

SHARED_VID_DIR = Path("shared_videos")
SHARED_VID_DIR.mkdir(parents=True, exist_ok=True)
MAX_SYNC_VIDEOS = 15
MAX_FILE_MB = 45.0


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
    try:
        r = subprocess.run(
            ["git", "config", "--get", "remote.origin.url"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        remote = r.stdout.strip()
        # Chuyen https://github.com/user/repo.git -> https://raw.githubusercontent.com/user/repo/main/shared_videos/file.mp4
        if "github.com" in remote:
            slug = remote.split("github.com")[-1].lstrip(":/").removesuffix(".git")
            return f"https://raw.githubusercontent.com/{slug}/main/shared_videos/{filename}"
    except Exception:
        pass
    return ""


def push_video_to_github(src_video_path: str) -> tuple[bool, str, str]:
    src = Path(src_video_path)
    if not src.exists():
        return False, "Không tìm thấy file video nguồn.", ""
    size_mb = src.stat().st_size / (1024 * 1024)
    if size_mb > MAX_FILE_MB:
        return False, f"Video nặng {size_mb:.1f} MB (vượt ngưỡng an toàn {MAX_FILE_MB:.0f} MB của GitHub).", ""

    SHARED_VID_DIR.mkdir(parents=True, exist_ok=True)
    dest = SHARED_VID_DIR / src.name
    if src.resolve() != dest.resolve():
        shutil.copy2(str(src), str(dest))

    _prune_old_shared_videos()

    try:
        files_to_add = ["shared_videos"]
        for meta_cand in ["video_meta_index.json", "studio_all_in_one/video_meta_index.json"]:
            if Path(meta_cand).exists():
                files_to_add.append(meta_cand)
        subprocess.run(["git", "add", "-A"] + files_to_add, check=True, capture_output=True, text=True, timeout=30)
        subprocess.run(
            ["git", "commit", "-m", f"Sync rendered video {dest.name} to GitHub"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        p_push = subprocess.run(["git", "push"], capture_output=True, text=True, timeout=90)
        if p_push.returncode == 0:
            raw_url = get_github_raw_url(dest.name)
            return True, f"Đã đẩy `{dest.name}` ({size_mb:.1f} MB) lên GitHub!", raw_url
        return False, f"Lỗi git push: {p_push.stderr.strip() or p_push.stdout.strip()}", ""
    except Exception as e:
        return False, f"Lỗi đồng bộ GitHub: {e}", ""
