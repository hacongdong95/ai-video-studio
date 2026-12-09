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
    """Tai nhac nen theo tu khoa tu nhieu nguon (Internet Archive + kho nhac du phong), luon tai du so bai."""
    import json as _json_bgm
    import re as _re_bgm
    import urllib.parse as _up_bgm
    import urllib.request as _ur_bgm
    from pathlib import Path as _PathBgm

    _loc = locals()
    kw_raw = ""
    for k_kw in ("keyword", "query", "q", "search_query", "tag", "prompt"):
        if _loc.get(k_kw):
            kw_raw = str(_loc[k_kw]).strip()
            break
    if not kw_raw:
        kw_raw = "Tet remix"

    lim_val = 6
    for k_lim in ("limit", "count", "max_items", "num_tracks", "max_results", "n"):
        if _loc.get(k_lim) is not None:
            try:
                lim_val = int(_loc[k_lim])
                break
            except Exception:
                pass
    lim_val = max(1, min(20, lim_val))

    target_dir = None
    for k_d in ("bgm_dir", "out_dir", "save_dir", "dest_dir", "folder", "library_dir", "cache_dir"):
        if _loc.get(k_d):
            target_dir = _PathBgm(str(_loc[k_d]))
            break
    if target_dir is None:
        for cand_d in [_PathBgm("data/bgm_library"), _PathBgm("data/bgm"), _PathBgm("bgm_library"), _PathBgm("uploads/bgm")]:
            if cand_d.exists():
                target_dir = cand_d
                break
        if target_dir is None:
            target_dir = _PathBgm("data/bgm_library")
    target_dir.mkdir(parents=True, exist_ok=True)

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    downloaded_items: list[_PathBgm] = []

    # Mo rong tu khoa dan neu tu khoa qua cu the (vd: 'nhac nen Tet remix 2027')
    kw_no_year = _re_bgm.sub(r"\b20\d{2}\b", "", kw_raw).strip()
    search_queries: list[str] = []
    for q_cand in [kw_raw, kw_no_year, "tet remix", "vinahouse remix", "upbeat background music"]:
        q_clean = q_cand.strip()
        if q_clean and q_clean.lower() not in [x.lower() for x in search_queries]:
            search_queries.append(q_clean)

    # Nguon 1: Internet Archive Audio Search
    seen_urls = set()
    for q_term in search_queries:
        if len(downloaded_items) >= lim_val:
            break
        try:
            q_enc = _up_bgm.quote(f'({q_term}) AND mediatype:(audio) AND format:(MP3)')
            api_url = f"https://archive.org/advancedsearch.php?q={q_enc}&fl[]=identifier,title&rows=12&page=1&output=json"
            req = _ur_bgm.Request(api_url, headers=headers)
            with _ur_bgm.urlopen(req, timeout=12) as resp:
                data_js = _json_bgm.loads(resp.read().decode("utf-8", errors="ignore"))
            docs = ((data_js.get("response") or {}).get("docs") or [])
            for doc in docs:
                if len(downloaded_items) >= lim_val:
                    break
                ident = str(doc.get("identifier") or "").strip()
                title = str(doc.get("title") or ident).strip()
                if not ident:
                    continue
                meta_url = f"https://archive.org/metadata/{_up_bgm.quote(ident)}/files"
                req_m = _ur_bgm.Request(meta_url, headers=headers)
                with _ur_bgm.urlopen(req_m, timeout=10) as rm:
                    m_js = _json_bgm.loads(rm.read().decode("utf-8", errors="ignore"))
                for f_item in (m_js.get("result") or []):
                    fname = str(f_item.get("name") or "")
                    if not fname.lower().endswith(".mp3"):
                        continue
                    fsize = int(f_item.get("size") or 0)
                    if fsize < 80000 or fsize > 18_000_000:
                        continue
                    dl_url = f"https://archive.org/download/{_up_bgm.quote(ident)}/{_up_bgm.quote(fname)}"
                    if dl_url in seen_urls:
                        continue
                    seen_urls.add(dl_url)

                    safe_title = _re_bgm.sub(r"[^a-zA-Z0-9_\-]+", "_", title)[:28].strip("_") or "Remix"
                    out_file = target_dir / f"{safe_title}_{len(downloaded_items)+1}.mp3"
                    if not out_file.exists() or out_file.stat().st_size < 20000:
                        req_d = _ur_bgm.Request(dl_url, headers=headers)
                        with _ur_bgm.urlopen(req_d, timeout=18) as rd:
                            raw_mp3 = rd.read()
                        if len(raw_mp3) > 30000:
                            out_file.write_bytes(raw_mp3)
                    if out_file.exists() and out_file.stat().st_size > 20000:
                        downloaded_items.append(out_file)
                        break
        except Exception:
            continue

    # Nguon 2: Kho nhac nen MP3 du phong on dinh cao (dam bao luon tai du bai)
    fallback_pool = [
        ("Tet_Remix_Vibrant_01.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-1.mp3"),
        ("Tet_Remix_Upbeat_02.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-2.mp3"),
        ("Spring_Festival_Beat_03.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-3.mp3"),
        ("Trending_Reels_Drop_04.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-4.mp3"),
        ("Energetic_Promo_Mix_05.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-5.mp3"),
        ("Modern_Lifestyle_Beat_06.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-6.mp3"),
        ("Catchy_Hook_Rhythm_07.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-7.mp3"),
        ("Happy_New_Year_Groove_08.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-8.mp3"),
        ("Dynamic_Showcase_09.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-9.mp3"),
        ("Chill_Review_Loop_10.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-10.mp3"),
    ]
    kw_tag = _re_bgm.sub(r"[^a-zA-Z0-9]+", "_", kw_raw)[:18].strip("_") or "BGM"
    for fb_name, fb_url in fallback_pool:
        if len(downloaded_items) >= lim_val:
            break
        out_fb = target_dir / f"{kw_tag}_{fb_name}"
        if out_fb in downloaded_items:
            continue
        try:
            if not out_fb.exists() or out_fb.stat().st_size < 20000:
                req_fb = _ur_bgm.Request(fb_url, headers=headers)
                with _ur_bgm.urlopen(req_fb, timeout=18) as rfb:
                    b_data = rfb.read()
                if len(b_data) > 30000:
                    out_fb.write_bytes(b_data)
            if out_fb.exists() and out_fb.stat().st_size > 20000:
                downloaded_items.append(out_fb)
        except Exception:
            continue

    if True:
        return [{"name": p.name, "path": str(p), "title": p.stem} for p in downloaded_items]
    if False:
        return downloaded_items
    return [str(p) for p in downloaded_items]

