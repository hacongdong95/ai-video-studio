import re
import subprocess
import sys
from pathlib import Path

BGM_DIR = Path(__file__).resolve().parent / "bgm"


def _ensure_ytdlp() -> bool:
    try:
        import yt_dlp  # noqa: F401
        return True
    except Exception:
        for extra in [[], ["--user"], ["--break-system-packages"]]:
            try:
                subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", *extra, "yt-dlp"])
                import yt_dlp  # noqa: F401
                return True
            except Exception:
                continue
        return False


def _trim_audio_to_max_60s(src_mp3: Path, dst_mp3: Path, max_sec: int = 60, raw_dur: float = 0.0) -> bool:
    """Cat file am thanh xuong toi da 60 giay (neu bai dai > 85s thi lay doan cao trao tu giay 15 -> 75)."""
    start_sec = 15 if raw_dur and raw_dur > 85 else 0
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        str(start_sec),
        "-t",
        str(max_sec),
        "-i",
        str(src_mp3),
        "-vn",
        "-acodec",
        "libmp3lame",
        "-b:a",
        "128k",
        str(dst_mp3),
    ]
    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return res.returncode == 0 and dst_mp3.exists() and dst_mp3.stat().st_size > 8_000


def fetch_tiktok_remix_bgm_batch(
    keyword: str = "nhạc nền tiktok remix không lời hot trend 2026",
    limit: int = 30,
    max_clip_sec: int = 60,
) -> list[Path]:
    """Tu dong tim & tai toi da 30 ban nhac TikTok Remix, tu dong cat gon <= 60s luu vao studio_all_in_one/bgm/."""
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    if not _ensure_ytdlp():
        raise RuntimeError("Không thể cài đặt thư viện yt-dlp để tải nhạc tự động.")

    import yt_dlp

    q = (keyword or "nhạc nền tiktok remix không lời hot trend").strip()
    n = max(1, min(40, int(limit or 30)))
    clip_sec = max(15, min(60, int(max_clip_sec or 60)))
    saved_files: list[Path] = []

    existing_ids = {p.stem.split("_")[-1] for p in BGM_DIR.glob("TT_Remix_*.mp3")}

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": str(BGM_DIR / "_raw_tt_%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "ignoreerrors": True,
        # Chi lay cac video/audio tu 15s den toi da 4 phut (tranh mixtape dai 1 tieng)
        "match_filter": yt_dlp.utils.match_filter_func("duration >= 15 & duration <= 240"),
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "128",
            }
        ],
    }

    search_query = f"ytsearch{min(60, n * 2)}:{q}"
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(search_query, download=True)
        entries = (info or {}).get("entries") or []
        for ent in entries:
            if not ent:
                continue
            vid_id = str(ent.get("id") or "").strip()
            short_id = vid_id[:6]
            raw_mp3 = BGM_DIR / f"_raw_tt_{vid_id}.mp3"
            if not raw_mp3.exists():
                continue

            if short_id in existing_ids:
                raw_mp3.unlink(missing_ok=True)
                continue

            raw_title = re.sub(r"[^\w\s-]", "", str(ent.get("title") or vid_id)).strip()
            clean_title = re.sub(r"\s+", "_", raw_title)[:42] or vid_id
            final_mp3 = BGM_DIR / f"TT_Remix_{clean_title}_{short_id}.mp3"
            raw_dur = float(ent.get("duration") or 0.0)

            ok_trim = _trim_audio_to_max_60s(raw_mp3, final_mp3, max_sec=clip_sec, raw_dur=raw_dur)
            raw_mp3.unlink(missing_ok=True)

            if ok_trim:
                existing_ids.add(short_id)
                saved_files.append(final_mp3)
                if len(saved_files) >= n:
                    break

    return saved_files
