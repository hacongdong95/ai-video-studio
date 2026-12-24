import subprocess
import json
import sys

# _VN_TZ_BOOTSTRAP_
import os as _os_tz
import time as _time_tz
from datetime import datetime as _dt_tz, timezone as _tz_tz, timedelta as _td_tz
_os_tz.environ["TZ"] = "Asia/Ho_Chi_Minh"
if hasattr(_time_tz, "tzset"):
    try:
        _time_tz.tzset()
    except Exception:
        pass
VN_TZ = _tz_tz(_td_tz(hours=7))


def now_vn() -> _dt_tz:
    return _dt_tz.now(VN_TZ)
# _END_VN_TZ_BOOTSTRAP_

import tempfile
import time
from pathlib import Path
from urllib.parse import quote

import streamlit as st
# === BGM_CLIMAX_AND_DEFAULT_HELPERS_START ===
def _get_default_bgm_cfg_path() -> Path:
    p = ROOT_DIR / "presets" / "default_bgm_config.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load_saved_default_bgm_cfg() -> dict:
    try:
        p = _get_default_bgm_cfg_path()
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _save_default_bgm_cfg(cfg: dict) -> bool:
    try:
        p = _get_default_bgm_cfg_path()
        raw_txt = json.dumps(cfg, ensure_ascii=False, indent=2)
        p.write_text(raw_txt, encoding="utf-8")
        try:
            import base64 as _b64_bgm, requests as _rq_bgm
            from studio_all_in_one.admin_config import get_secret as _gs_bgm
            gh_tok = _gs_bgm("GITHUB_PRESET_TOKEN")
            gh_repo = _gs_bgm("GITHUB_PRESET_REPO") or "hacongdong95/ai-video-studio"
            gh_branch = _gs_bgm("GITHUB_PRESET_BRANCH") or "main"
            if gh_tok and gh_repo:
                api_u = f"https://api.github.com/repos/{gh_repo}/contents/presets/default_bgm_config.json"
                hdrs = {"Authorization": f"Bearer {gh_tok}", "Accept": "application/vnd.github+json"}
                sha = None
                rg = _rq_bgm.get(f"{api_u}?ref={gh_branch}", headers=hdrs, timeout=8)
                if rg.status_code == 200:
                    sha = rg.json().get("sha")
                pl = {
                    "message": "Save default BGM configuration",
                    "content": _b64_bgm.b64encode(raw_txt.encode("utf-8")).decode("ascii"),
                    "branch": gh_branch,
                }
                if sha:
                    pl["sha"] = sha
                _rq_bgm.put(api_u, headers=hdrs, json=pl, timeout=10)
        except Exception:
            pass
        return True
    except Exception:
        return False


def _detect_bgm_climax_window(audio_path: Path, window_sec: float = 28.0) -> tuple[float, float, float]:
    """Quet nang luong RMS tung 0.5s bang PCM de bat dung doan cao trao / drop nhac."""
    import array as _arr_c, math as _math_c, shutil as _sh_c, subprocess as _sp_c
    ff_bin = _sh_c.which("ffmpeg")
    if not ff_bin:
        try:
            import imageio_ffmpeg
            ff_bin = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ff_bin = "ffmpeg"

    dur = 60.0
    try:
        cmd = [
            ff_bin, "-v", "error",
            "-i", str(audio_path),
            "-vn", "-ac", "1", "-ar", "8000",
            "-f", "s16le", "pipe:1",
        ]
        pr = _sp_c.run(cmd, capture_output=True, timeout=15)
        raw_pcm = pr.stdout or b""
        if len(raw_pcm) >= 8000:
            samples = _arr_c.array("h")
            samples.frombytes(raw_pcm[: len(raw_pcm) - (len(raw_pcm) % 2)])
            sr = 8000
            dur = round(len(samples) / float(sr), 1)
            step_n = sr // 2
            rms_frames: list[float] = []
            for off in range(0, len(samples) - step_n + 1, step_n):
                chunk = samples[off : off + step_n]
                sq = sum(int(x) * int(x) for x in chunk)
                rms_frames.append(_math_c.sqrt(sq / float(step_n)))

            if len(rms_frames) >= 8:
                req_w = float(window_sec or 28.0)
                if req_w > dur * 0.65:
                    req_w = max(15.0, min(28.0, dur * 0.45))
                win = min(max(12.0, req_w), max(10.0, dur - 2.0))
                win_frames = max(4, int(round(win / 0.5)))

                prefix = [0.0]
                for v in rms_frames:
                    prefix.append(prefix[-1] + v)

                best_i = 0
                best_score = -1.0
                skip_intro = 2 if dur >= 18.0 else 0
                max_i = max(skip_intro, len(rms_frames) - win_frames)
                for i in range(skip_intro, max_i + 1):
                    win_mean = (prefix[i + win_frames] - prefix[i]) / float(win_frames)
                    prev_i = max(0, i - 4)
                    prev_mean = (prefix[i] - prefix[prev_i]) / float(max(1, i - prev_i)) if i > prev_i else win_mean
                    onset_boost = max(0.0, win_mean - prev_mean) * 0.45
                    score = win_mean + onset_boost
                    if score > best_score:
                        best_score = score
                        best_i = i

                st_sec = round(best_i * 0.5, 1)
                en_sec = round(min(dur, st_sec + win), 1)
                if en_sec - st_sec >= 5.0:
                    return st_sec, en_sec, dur
    except Exception:
        pass

    win_fb = min(25.0, max(10.0, dur * 0.45))
    st_fb = round(min(dur * 0.25, max(0.0, dur - win_fb)), 1)
    return st_fb, round(min(dur, st_fb + win_fb), 1), dur
# === BGM_CLIMAX_AND_DEFAULT_HELPERS_END ===


# === SAFE_LOGO_CACHE_HELPER_START ===
from pathlib import Path as _McPath

@st.cache_data(ttl=3600, show_spinner=False)
def _cached_brand_logo_bytes(path_str: str) -> bytes:
    try:
        p = _McPath(str(path_str))
        if p.exists() and p.is_file() and p.stat().st_size > 100:
            return p.read_bytes()
    except Exception:
        pass
    return b""
# === SAFE_LOGO_CACHE_HELPER_END ===
# === INSTANT_WIDGET_RERUN_CACHE_START ===
import subprocess as _sp_inst
import time as _tm_inst
from pathlib import Path as _InstPath

if "_inst_ffmpeg_trim_cache_installed" not in globals():
    _inst_ffmpeg_trim_cache_installed = True
    _orig_sp_run_inst = _sp_inst.run
    _memo_sp_inst = {}

    def _fast_sp_run_inst(cmd, *args, **kwargs):
        try:
            if isinstance(cmd, (list, tuple)) and len(cmd) >= 4:
                exe = str(cmd[0]).lower()
                # Neu la lenh ffmpeg cat nhac nghe thu (-ss ... -t ...) ra file _out_play da ton tai -> bo qua chay lai!
                if exe.endswith("ffmpeg") and "-ss" in cmd and "-t" in cmd:
                    out_arg = str(cmd[-1])
                    out_p = _InstPath(out_arg)
                    if out_p.suffix.lower() in (".mp3", ".wav", ".m4a") and out_p.exists() and out_p.stat().st_size > 2048:
                        class _DummyCompleted:
                            returncode = 0
                            stdout = b""
                            stderr = b""
                        return _DummyCompleted()
                if exe.endswith("ffprobe"):
                    key = tuple(str(x) for x in cmd)
                    now = _tm_inst.time()
                    hit = _memo_sp_inst.get(key)
                    if hit and (now - hit[0]) < 600:
                        return hit[1]
                    res = _orig_sp_run_inst(cmd, *args, **kwargs)
                    _memo_sp_inst[key] = (now, res)
                    return res
        except Exception:
            pass
        return _orig_sp_run_inst(cmd, *args, **kwargs)

    _sp_inst.run = _fast_sp_run_inst
# === INSTANT_WIDGET_RERUN_CACHE_END ===


# _AUTO_GDRIVE_TAB_HOOK_
try:
    import streamlit as _st_gd_hook
    from pathlib import Path as _GdPath
    from studio_all_in_one.gdrive_sync import auto_sync_tab_video_to_gdrive as _auto_gd_sync
    _st_gd_hook._active_gd_tab_key = 'tab6'
    if not hasattr(_st_gd_hook, '_orig_st_video_unwrapped'):
        _st_gd_hook._orig_st_video_unwrapped = _st_gd_hook.video
    if not getattr(_st_gd_hook.video, '_gd_safe_ram_wrapped', False):
        def _wrapped_st_video_safe(data, *args, **kwargs):
            _play_data = data
            _is_path = isinstance(data, (str, _GdPath))
            if _is_path:
                _p_obj = _GdPath(str(data))
                if _p_obj.exists() and _p_obj.is_file():
                    try:
                        _play_data = _p_obj.read_bytes()
                    except Exception:
                        _play_data = data
            _tkey = getattr(_st_gd_hook, '_active_gd_tab_key', '')
            if _tkey and _is_path:
                try:
                    _auto_gd_sync(data, tab_key=_tkey, only_recent_sec=300)
                except Exception:
                    pass
            return _st_gd_hook._orig_st_video_unwrapped(_play_data, *args, **kwargs)
        _wrapped_st_video_safe._gd_safe_ram_wrapped = True
        _st_gd_hook.video = _wrapped_st_video_safe
except Exception:
    pass
# _END_AUTO_GDRIVE_TAB_HOOK_

# _HYDRATE_SECRETS_HOOK_
try:
    from studio_all_in_one.github_config_sync import hydrate_from_st_secrets as _hsec
    _hsec()
except Exception:
    pass
# _AUTO_PREFILL_DEFAULT_GSHEET_
try:
    import json as _gs_js
    from pathlib import Path as _gs_P
    _gs_mf = _gs_P("studio_all_in_one/sheets_sync_bundle/sheets_manifest.json")
    if _gs_mf.exists():
        _gs_d = _gs_js.loads(_gs_mf.read_text(encoding="utf-8"))
        _def_url = str(_gs_d.get("default_sheet_url", "")).strip()
        _def_id = str(_gs_d.get("default_sheet_id", "")).strip()
        if _def_url:
            for _sk in list(st.session_state.keys()):
                if any(w in _sk.lower() for w in ("sheet_url", "gsheet_url", "spreadsheet_url")) and not str(st.session_state.get(_sk, "")).strip():
                    st.session_state[_sk] = _def_url
            st.session_state.setdefault("default_google_sheet_url", _def_url)
            st.session_state.setdefault("default_google_sheet_id", _def_id)
except Exception:
    pass

# _GUARD_BOOL_RMX_
for _ck in ['rmx_burn_sub', 'rmx_chunk_sub', 'rmx_cover_old_sub', 'rmx_crop_gemini_logo', 'rmx_mirror', 'rmx_sharpen', 'rmx_sub_bg_on', 'rmx_sub_bold', 'rmx_sub_shadow', 'rmx_sub_upper', 'rmx_tts_chk', 'rmx_use_scene_detect', 'rmx_zoom']:
    if _ck in st.session_state and not isinstance(st.session_state[_ck], bool):
        st.session_state[_ck] = bool(st.session_state[_ck]) if isinstance(st.session_state[_ck], (int, float)) else True

from studio_all_in_one.bg_worker import run_with_smooth_progress

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from studio_all_in_one.admin_config import get_secret
from studio_all_in_one.bgm_helper import (
    BGM_MOOD_PRESETS,
    download_bgm_bytes,
    list_local_bgm,
    save_bgm_to_library,
    search_freesound_cc0,
)
from studio_all_in_one.mc_avatar_aio import get_voice_labels, synth_voice_mp3
from studio_all_in_one.preset_manager import (
    DEFAULT_REMIX_VALUES,
    decode_logo_bytes,
    delete_preset,
    encode_logo_bytes,
    export_preset_json,
    get_default_preset_name,
    get_preset_data,
    get_preset_history,
    get_storage_status,
    restore_preset_version,
    import_preset_json,
    list_presets,
    save_preset,
    set_default_preset_name,
)
from studio_all_in_one.video_remix_aio import (

    

    COLOR_PRESETS,
    RESOLUTION_PRESETS,
    REWRITE_STYLES,
    SHUFFLE_MODES,
    SUB_POS_PRESETS,
    TRANSITION_MODES,
    WM_MODES,
    extract_combined_audio_mp3,
    generate_sub_from_product_or_images,
    ai_sort_video_clips_order,
    remix_videos_auto,
    render_style_preview_png,
    transcribe_and_rewrite_subs,
)
pass  # set_page_config da dat tai app.py
st.title("🔁 Remix & Biến Đổi Video AI (Sub • Giọng Đọc • Watermark • BGM)")

# _GDRIVE_PRO_SYNC_PANEL_
pass  # [Da chuyen giao dien Google Drive sang Tab 9]

st.caption("Tải 1 hoặc nhiều video → AI tự lấy lời thoại cũ viết sub & caption mới → Đồng bộ 1–1 giọng TTS, sub & cảnh quay → Lưu/dùng lại mẫu tùy biến.")

BGM_SOURCES = ["Không dùng", "Thư mục có sẵn (bgm/)", "Tải file nhạc lên", "Tìm CC0 (Freesound API)"]
# === DEFAULT_BGM_AUTOLOAD_RMX ===
try:
    if not st.session_state.get("_rmx_default_bgm_loaded"):
        st.session_state["_rmx_default_bgm_loaded"] = True
        _def_bgm = _load_saved_default_bgm_cfg()
        if _def_bgm:
            _d_src = str(_def_bgm.get("bgm_source") or "").strip()
            if _d_src in BGM_SOURCES:
                st.session_state["rmx_bgm_source"] = _d_src
            if _def_bgm.get("bgm_vol") is not None:
                st.session_state["rmx_bgm_vol"] = float(_def_bgm["bgm_vol"])
            _d_name = str(_def_bgm.get("bgm_local_name") or "").strip()
            if _d_name:
                st.session_state["rmx_bgm_local_name"] = _d_name
                st.session_state["rmx_bgm_repo_pick"] = _d_name
            _d_orig = str(_def_bgm.get("orig_path") or "").strip()
            _d_path = str(_def_bgm.get("confirmed_path") or "").strip()
            _d_st = float(_def_bgm.get("start_sec") or 0.0)
            _d_en = float(_def_bgm.get("end_sec") or 0.0)
            if _d_orig and Path(_d_orig).exists():
                st.session_state["_selected_bgm_file_path"] = _d_orig
                st.session_state[f"_rmx_pending_def_crop"] = (_d_st, _d_en)
            if _d_path and Path(_d_path).exists():
                st.session_state["_confirmed_bgm_path"] = _d_path
                st.session_state["_active_trimmed_bgm_path"] = _d_path
                st.session_state["_confirmed_bgm_label"] = str(_def_bgm.get("confirmed_label") or f"{_d_name} ({_d_st:.1f}s → {_d_en:.1f}s)")
except Exception:
    pass
SUB_ALIGNS = ["Giữa", "Trái", "Phải"]
SUB_ANIMS = ["Tĩnh", "Hiện dần (Fade-in)", "Nhún nhẹ (Pop)"]
WM_TYPES = ["Tắt", "Chữ (Text)", "Ảnh Logo", "Cả 2 (Logo góc dưới phải + Chữ chạy)"]

# === DEFAULT_SUDO_LOGO_INIT_START ===
try:
    from pathlib import Path as _LogoInitPath
    _def_logo_p = _LogoInitPath(__file__).resolve().parent.parent / "studio_all_in_one" / "brand_logo_sudo_clean.png"
    if _def_logo_p.exists() and _def_logo_p.stat().st_size > 100 and not st.session_state.get("rmx_wm_logo_saved_bytes"):
        st.session_state["rmx_wm_logo_saved_bytes"] = _def_logo_p.read_bytes()
    if st.session_state.pop("rmx_pending_reset_def_logo", False):
        _def_logo_rst_top = _LogoInitPath(__file__).resolve().parent.parent / "studio_all_in_one" / "brand_logo_sudo_clean.png"
        if _def_logo_rst_top.exists() and _def_logo_rst_top.stat().st_size > 100:
            st.session_state["rmx_wm_logo_saved_bytes"] = _def_logo_rst_top.read_bytes()
        st.session_state["rmx_wm_logo_w"] = 10
        st.session_state["rmx_wm_logo_opacity"] = 35
    if not st.session_state.get("rmx_wm_moving_logo_default_v2"):
        st.session_state["rmx_wm_moving_logo_default_v2"] = True
        st.session_state.setdefault("rmx_wm_mode", "Chạy xung quanh viền")
        if str(st.session_state.get("rmx_wm_mode") or "").strip().lower() in ("", "góc dưới phải", "goc duoi phai"):
            st.session_state["rmx_wm_mode"] = "Chạy xung quanh viền"
    if not st.session_state.get("rmx_wm_dual_v1_init"):
        st.session_state["rmx_wm_dual_v1_init"] = True
        st.session_state["rmx_wm_type"] = "Cả 2 (Logo góc dưới phải + Chữ chạy)"
        if not str(st.session_state.get("rmx_wm_text") or "").strip():
            st.session_state["rmx_wm_text"] = "GiaDinhSuDo"
        st.session_state["rmx_wm_logo_w"] = 10
        st.session_state["rmx_wm_logo_opacity"] = 35
        st.session_state["rmx_wm_opacity"] = 65
except Exception:
    pass
# === DEFAULT_SUDO_LOGO_INIT_END ===

REFRAME_MODES = ["crop", "blur", "card"]

v_labels = get_voice_labels()


def _safe_choice(val, options: list, fallback_idx: int = 0):
    return val if val in options else options[fallback_idx]



def _slice_bgm_clip_for_preview(audio_path: Path, start_sec: float, end_sec: float) -> Path:
    """Cat nhanh doan nhac tu start_sec den end_sec de nghe thu va dung khi ghep video."""
    import subprocess
    import hashlib
    s_val = max(0.0, float(start_sec))
    e_val = max(s_val + 1.0, float(end_sec))
    sig = hashlib.md5(f"{audio_path.resolve()}_{s_val:.1f}_{e_val:.1f}_{audio_path.stat().st_mtime}".encode()).hexdigest()[:12]
    out_dir = Path("data/bgm_trimmed_cache")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_mp3 = out_dir / f"trim_{sig}.mp3"
    if out_mp3.exists() and out_mp3.stat().st_size > 2000:
        return out_mp3
    cmd = [
        "ffmpeg", "-y", "-ss", f"{s_val:.2f}", "-to", f"{e_val:.2f}",
        "-i", str(audio_path), "-vn", "-acodec", "libmp3lame", "-q:a", "4", str(out_mp3)
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
    return out_mp3 if (out_mp3.exists() and out_mp3.stat().st_size > 2000) else audio_path


def _resolve_and_render_bgm_preview(selected_val, fallback_path=None):
    """Tim dung file nhac trong studio_all_in_one/bgm, cho phep crop doan cao trao va nghe thu ngay."""
    if not selected_val or str(selected_val).strip() in ("", "None", "Không dùng nhạc nền", "Tắt nhạc nền"):
        st.session_state.pop("_active_trimmed_bgm_path", None)
        return
    raw_s = str(selected_val).strip()
    clean_name = raw_s.split(" | ")[0].strip()

    cand_paths = []
    if fallback_path:
        cand_paths.append(Path(str(fallback_path)))
    cand_paths.extend([
        Path(raw_s),
        Path(clean_name),
        Path("studio_all_in_one/bgm") / clean_name,
        Path("assets/bgm_drops") / clean_name,
        Path("data/bgm_library") / clean_name,
        Path("data/bgm") / clean_name,
        Path("uploads/bgm") / clean_name,
    ])

    target_file = None
    for cp in cand_paths:
        try:
            if cp.exists() and cp.is_file() and cp.stat().st_size > 1000:
                target_file = cp
                break
        except Exception:
            continue

    if target_file is None:
        for base_d in [Path("studio_all_in_one/bgm"), Path("data"), Path("uploads")]:
            if base_d.exists():
                for found in base_d.rglob(Path(clean_name).name):
                    if found.is_file() and found.stat().st_size > 1000:
                        target_file = found
                        break
            if target_file is not None:
                break

    if target_file is None:
        return

    import hashlib
    track_uid = hashlib.md5(str(target_file.resolve()).encode()).hexdigest()[:10]
    range_key = f"bgm_trim_range_{track_uid}"
    dur_key = f"bgm_total_dur_{track_uid}"

    if dur_key not in st.session_state:
        _, _, total_d = _detect_bgm_climax_window(target_file, window_sec=45.0)
        st.session_state[dur_key] = max(5.0, float(total_d))
    total_dur = float(st.session_state[dur_key])

    if range_key not in st.session_state:
        st.session_state[range_key] = (0.0, min(60.0, total_dur))

    with st.container():
        c_title, c_climax = st.columns([2.2, 1.3])
        with c_title:
            st.caption(f"🎵 Bài đang chọn: **{target_file.name}** *(Tổng: {int(total_dur)}s)*")
        with c_climax:
            if st.button("🔥 Tự tìm đoạn cao trào", key=f"_btn_climax_{_uid_b}", use_container_width=True):
                _cs, _ce, _cdur = _detect_bgm_climax_window(_bgm_f, window_sec=28.0)
                st.session_state[f"_pending_crop_range_{_uid_b}"] = (float(_cs), float(_ce))
                st.session_state[f"_climax_msg_{_uid_b}"] = f"🔥 Đã bắt trúng đoạn cao trào: **{_cs:.1f}s → {_ce:.1f}s** (Tổng bài: {_cdur:.0f}s)"
                st.rerun()

        cur_s, cur_e = st.session_state[range_key]
        cur_s = max(0.0, min(float(cur_s), max(0.0, total_dur - 1.0)))
        cur_e = max(cur_s + 1.0, min(float(cur_e), total_dur))

        _pend_cr = st.session_state.pop(f"_pending_crop_range_{_uid_b}", None)
        if _pend_cr is None:
            _pend_cr = st.session_state.pop(f"_rmx_pending_def_crop", None)
        if isinstance(_pend_cr, (tuple, list)) and len(_pend_cr) == 2:
            _cr_max = float(float(round(total_dur, 1)))
            _p_s = min(round(max(0.0, float(_pend_cr[0])), 1), max(0.0, _cr_max - 1.0))
            _p_e = min(_cr_max, max(_p_s + 0.5, round(float(_pend_cr[1]), 1)))
            if _p_e > _cr_max:
                _p_e = _cr_max
            if _p_s >= _p_e:
                _p_s = max(0.0, _p_e - 1.0)
            st.session_state[f'slider_{range_key}'] = (float(_p_s), float(_p_e))
        _climax_banner = st.session_state.pop(f"_climax_msg_{_uid_b}", "")
        if _climax_banner:
            st.info(_climax_banner)
        sel_s, sel_e = st.slider(
            "✂️ Crop khoảng thời gian nhạc muốn lấy (giây):",
            min_value=0.0,
            max_value=float(round(total_dur, 1)),
            value=(float(round(cur_s, 1)), float(round(cur_e, 1))),
            step=0.5,
            key=f"slider_{range_key}",
            help="Kéo 2 đầu để cắt đúng đoạn hay / cao trào muốn dùng cho video.",
        )
        st.session_state[range_key] = (sel_s, sel_e)

        if sel_s <= 0.2 and sel_e >= total_dur - 0.3:
            active_clip = target_file
        else:
            active_clip = _slice_bgm_clip_for_preview(target_file, sel_s, sel_e)

        st.session_state["_active_trimmed_bgm_path"] = str(active_clip)
        mm_s, ss_s = divmod(int(sel_s), 60)
        mm_e, ss_e = divmod(int(sel_e), 60)
        st.caption(f"🎧 Nghe thử đoạn đã crop: **{mm_s:02d}:{ss_s:02d} → {mm_e:02d}:{ss_e:02d}** *(Thời lượng: {sel_e - sel_s:.1f}s)*")
        st.audio(active_clip.read_bytes(), format="audio/mp3")


def _apply_preset_to_state(data: dict) -> None:
    d = {**DEFAULT_REMIX_VALUES, **(data or {})}
    st.session_state["rmx_voice_pick"] = _safe_choice(d["voice_pick"], v_labels)
    st.session_state["rmx_speed_pct"] = max(-30, min(40, int(d["speed_pct"])))
    st.session_state["rmx_pitch_hz"] = max(-15, min(15, int(d["pitch_hz"])))
    st.session_state["rmx_tts_chk"] = bool(d["tts_chk"])
    st.session_state["rmx_bgm_source"] = _safe_choice(d["bgm_source"], BGM_SOURCES)
    st.session_state["rmx_bgm_vol"] = max(0.0, min(0.45, float(d["bgm_vol"])))
    st.session_state["rmx_bgm_local_name"] = str(d.get("bgm_local_name") or "")

    st.session_state["rmx_burn_sub"] = bool(d["burn_sub"])
    st.session_state["rmx_sub_pos_preset"] = _safe_choice(d["sub_pos_preset"], list(SUB_POS_PRESETS.keys()))
    st.session_state["rmx_sub_y_pct"] = max(8, min(92, int(d["sub_y_pct"])))
    st.session_state["rmx_sub_align"] = _safe_choice(d["sub_align"], SUB_ALIGNS)
    st.session_state["rmx_sub_anim"] = _safe_choice(d["sub_anim"], SUB_ANIMS)
    st.session_state["rmx_sub_font_size"] = max(20, min(64, int(d["sub_font_size"])))
    st.session_state["rmx_sub_max_w"] = max(50, min(94, int(d["sub_max_w"])))
    st.session_state["rmx_sub_line_sp"] = max(1.05, min(1.65, float(d["sub_line_sp"])))
    st.session_state["rmx_sub_stroke_w"] = max(0, min(6, int(d["sub_stroke_w"])))
    st.session_state["rmx_sub_text_color"] = str(d["sub_text_color"])
    st.session_state["rmx_sub_stroke_color"] = str(d["sub_stroke_color"])
    st.session_state["rmx_sub_bg_color"] = str(d["sub_bg_color"])
    st.session_state["rmx_sub_bg_op"] = max(0, min(100, int(d["sub_bg_op"])))
    st.session_state["rmx_sub_bg_on"] = bool(d["sub_bg_on"])
    st.session_state["rmx_sub_bg_radius"] = max(0, min(36, int(d["sub_bg_radius"])))
    st.session_state["rmx_sub_bold"] = bool(d["sub_bold"])
    st.session_state["rmx_sub_upper"] = bool(d["sub_upper"])
    st.session_state["rmx_sub_shadow"] = bool(d["sub_shadow"])
    st.session_state["rmx_chunk_sub"] = bool(d.get("chunk_sub", True))
    st.session_state["rmx_words_per_chunk"] = max(3, min(9, int(d.get("words_per_chunk", 5))))

    st.session_state["rmx_wm_type"] = _safe_choice(d.get("wm_type"), WM_TYPES, fallback_idx=3)
    st.session_state["rmx_wm_mode"] = _safe_choice(d["wm_mode"], WM_MODES)
    st.session_state["rmx_wm_text"] = str(d.get("wm_text") or "GiaDinhSuDo")
    st.session_state["rmx_wm_font_sz"] = max(14, min(64, int(d["wm_font_sz"])))
    st.session_state["rmx_wm_color"] = str(d["wm_color"])
    st.session_state["rmx_wm_stroke"] = max(0, min(4, int(d["wm_stroke"])))
    st.session_state["rmx_wm_logo_w"] = max(8, min(55, int(d["wm_logo_w"])))
    st.session_state["rmx_wm_opacity"] = max(10, min(100, int(d["wm_opacity"])))
    st.session_state["rmx_wm_logo_opacity"] = max(10, min(100, int(d.get("wm_logo_opacity", 35))))
    st.session_state["rmx_wm_speed"] = max(0.3, min(3.0, float(d["wm_speed"])))
    st.session_state["rmx_wm_angle"] = max(-45, min(45, int(d["wm_angle"])))
    st.session_state["rmx_wm_margin"] = max(8, min(100, int(d["wm_margin"])))
    st.session_state["rmx_wm_x_pct"] = max(0, min(100, int(d["wm_x_pct"])))
    st.session_state["rmx_wm_y_pct"] = max(0, min(100, int(d["wm_y_pct"])))
    _dec_rmx_lg = decode_logo_bytes(str(d.get("wm_logo_b64") or ""))
    if not _dec_rmx_lg:
        _fb_rmx_p = Path(__file__).resolve().parent.parent / "studio_all_in_one" / "brand_logo_sudo_clean.png"
        _dec_rmx_lg = _fb_rmx_p.read_bytes() if _fb_rmx_p.exists() else b""
    st.session_state["rmx_wm_logo_saved_bytes"] = _dec_rmx_lg

    st.session_state["rmx_reframe_mode"] = _safe_choice(d["reframe_mode"], REFRAME_MODES)
    st.session_state["rmx_fade_sec"] = max(0.0, min(0.5, float(d["fade_sec"])))
    st.session_state["rmx_shuffle"] = bool(d.get("shuffle", True))
    st.session_state["rmx_mirror"] = bool(d.get("mirror", False))
    st.session_state["rmx_grade"] = bool(d.get("grade", True))
    st.session_state["rmx_zoom"] = bool(d.get("zoom", True))
    st.session_state["rmx_shuffle_mode"] = _safe_choice(d.get("shuffle_mode"), SHUFFLE_MODES)
    st.session_state["rmx_use_scene_detect"] = bool(d.get("use_scene_detect", True))
    st.session_state["rmx_color_preset"] = _safe_choice(d.get("color_preset"), COLOR_PRESETS)
    st.session_state["rmx_transition_mode"] = _safe_choice(d.get("transition_mode"), TRANSITION_MODES)
    st.session_state["rmx_cover_old_sub"] = bool(d.get("cover_old_sub", False))
    st.session_state["rmx_old_sub_y_start"] = max(50, min(92, int(d.get("old_sub_y_start", 72))))
    st.session_state["rmx_old_sub_y_end"] = max(55, min(98, int(d.get("old_sub_y_end", 88))))
    st.session_state["rmx_hook_title"] = str(d.get("hook_title") or "")
    st.session_state["rmx_channel_slogan"] = str(d.get("channel_slogan", "Theo dõi Gia Đình Su Đô để có thêm nhiều deal hời"))
    st.session_state["rmx_out_res"] = _safe_choice(d.get("out_res_label"), list(RESOLUTION_PRESETS.keys()))
    st.session_state["rmx_sharpen"] = bool(d.get("sharpen", True))
    st.session_state["rmx_crop_gemini_logo"] = bool(d.get("crop_gemini_logo", False))



# _PENDING_PRESET_HOOK_RMX_
_pend_preset = st.session_state.pop("rmx_pending_preset_payload", None)
if isinstance(_pend_preset, dict):
    _apply_preset_to_state(_pend_preset)
# _END_PENDING_PRESET_HOOK_

def _collect_current_preset(logo_bytes: bytes | None) -> dict:
    return {
        "voice_pick": st.session_state.get("rmx_voice_pick", DEFAULT_REMIX_VALUES["voice_pick"]),
        "speed_pct": int(st.session_state.get("rmx_speed_pct", 0)),
        "pitch_hz": int(st.session_state.get("rmx_pitch_hz", 0)),
        "tts_chk": bool(st.session_state.get("rmx_tts_chk", True)),
        "bgm_source": st.session_state.get("rmx_bgm_source", "Không dùng"),
        "bgm_vol": float(st.session_state.get("rmx_bgm_vol", 0.14)),
        "bgm_local_name": str(st.session_state.get("rmx_bgm_local_name") or ""),
        "burn_sub": bool(st.session_state.get("rmx_burn_sub", True)),
        "sub_pos_preset": st.session_state.get("rmx_sub_pos_preset", DEFAULT_REMIX_VALUES["sub_pos_preset"]),
        "sub_y_pct": int(st.session_state.get("rmx_sub_y_pct", 76)),
        "sub_align": st.session_state.get("rmx_sub_align", "Giữa"),
        "sub_anim": st.session_state.get("rmx_sub_anim", "Tĩnh"),
        "sub_font_size": int(st.session_state.get("rmx_sub_font_size", 36)),
        "sub_max_w": int(st.session_state.get("rmx_sub_max_w", 86)),
        "sub_line_sp": float(st.session_state.get("rmx_sub_line_sp", 1.28)),
        "sub_stroke_w": int(st.session_state.get("rmx_sub_stroke_w", 2)),
        "sub_text_color": str(st.session_state.get("rmx_sub_text_color", "#FFF59B")),
        "sub_stroke_color": str(st.session_state.get("rmx_sub_stroke_color", "#000000")),
        "sub_bg_color": str(st.session_state.get("rmx_sub_bg_color", "#0E0E12")),
        "sub_bg_op": int(st.session_state.get("rmx_sub_bg_op", 72)),
        "sub_bg_on": bool(st.session_state.get("rmx_sub_bg_on", True)),
        "sub_bg_radius": int(st.session_state.get("rmx_sub_bg_radius", 16)),
        "sub_bold": bool(st.session_state.get("rmx_sub_bold", True)),
        "sub_upper": bool(st.session_state.get("rmx_sub_upper", False)),
        "sub_shadow": bool(st.session_state.get("rmx_sub_shadow", True)),
        "chunk_sub": bool(st.session_state.get("rmx_chunk_sub", True)),
        "words_per_chunk": int(st.session_state.get("rmx_words_per_chunk", 5)),
        "wm_type": st.session_state.get("rmx_wm_type", "Ảnh Logo"),
        "wm_mode": st.session_state.get("rmx_wm_mode", "Chạy xung quanh viền"),
        "wm_text": str(st.session_state.get("rmx_wm_text", "@tenkenh_cua_ban")),
        "wm_font_sz": int(st.session_state.get("rmx_wm_font_sz", 26)),
        "wm_color": str(st.session_state.get("rmx_wm_color", "#FFFFFF")),
        "wm_stroke": int(st.session_state.get("rmx_wm_stroke", 1)),
        "wm_logo_w": int(st.session_state.get("rmx_wm_logo_w", 22)),
        "wm_opacity": int(st.session_state.get("rmx_wm_opacity", 65)),
        "wm_logo_opacity": int(st.session_state.get("rmx_wm_logo_opacity", 35)),
        "wm_speed": float(st.session_state.get("rmx_wm_speed", 1.0)),
        "wm_angle": int(st.session_state.get("rmx_wm_angle", 0)),
        "wm_margin": int(st.session_state.get("rmx_wm_margin", 24)),
        "wm_x_pct": int(st.session_state.get("rmx_wm_x_pct", 50)),
        "wm_y_pct": int(st.session_state.get("rmx_wm_y_pct", 12)),
        "wm_logo_b64": encode_logo_bytes(logo_bytes),
        "reframe_mode": st.session_state.get("rmx_reframe_mode", "crop"),
        "fade_sec": float(st.session_state.get("rmx_fade_sec", 0.25)),
        "shuffle": st.session_state.get("rmx_shuffle_mode", SHUFFLE_MODES[0]) != "Giữ nguyên thứ tự",
        "mirror": bool(st.session_state.get("rmx_mirror", False)),
        "grade": st.session_state.get("rmx_color_preset", COLOR_PRESETS[0]) != "Giữ màu gốc",
        "zoom": bool(st.session_state.get("rmx_zoom", True)),
        "shuffle_mode": st.session_state.get("rmx_shuffle_mode", SHUFFLE_MODES[0]),
        "use_scene_detect": bool(st.session_state.get("rmx_use_scene_detect", True)),
        "color_preset": st.session_state.get("rmx_color_preset", COLOR_PRESETS[0]),
        "transition_mode": st.session_state.get("rmx_transition_mode", TRANSITION_MODES[0]),
        "cover_old_sub": bool(st.session_state.get("rmx_cover_old_sub", False)),
        "old_sub_y_start": int(st.session_state.get("rmx_old_sub_y_start", 72)),
        "old_sub_y_end": int(st.session_state.get("rmx_old_sub_y_end", 88)),
        "hook_title": str(st.session_state.get("rmx_hook_title") or ""),
        "channel_slogan": str(st.session_state.get("rmx_channel_slogan", "")),
        "out_res_label": st.session_state.get("rmx_out_res", "720p HD (720×1280 — Nhanh)"),
        "sharpen": bool(st.session_state.get("rmx_sharpen", True)),
        "crop_gemini_logo": bool(st.session_state.get("rmx_crop_gemini_logo", False)),
    }


def _on_sub_pos_change() -> None:
    chosen = st.session_state.get("rmx_sub_pos_preset", "")
    y_val = SUB_POS_PRESETS.get(chosen, -1)
    if y_val >= 0:
        st.session_state["rmx_sub_y_pct"] = int(y_val)


def _set_url_preset(name: str) -> None:
    try:
        if name:
            st.query_params["preset"] = name
        elif "preset" in st.query_params:
            del st.query_params["preset"]
    except Exception:
        pass


def _sync_subs_to_state(subs: list[str], total: int) -> None:

    for i in range(total):
        st.session_state[f"remix_sub_{i}"] = subs[i].strip() if i < len(subs) else ""


def _save_uploaded_videos(uploaded_list, work_dir: Path, prefix: str = "in") -> list[Path]:
    paths: list[Path] = []
    for idx, uv in enumerate(uploaded_list):
        vp = work_dir / f"{prefix}_{idx}{Path(uv.name).suffix or '.mp4'}"
        vp.write_bytes(uv.getvalue())
        paths.append(vp)
    return paths


def _run_gemini_rewrite(aud_mp3: Path | None, api_key: str, style: str, n_seg: int, note: str, sim_pct: int, slogan: str = "") -> dict:
    prev_hist = st.session_state.get("remix_sub_history", [])
    res = transcribe_and_rewrite_subs(
        audio_mp3=aud_mp3,
        gemini_api_key=api_key,
        rewrite_style=style,
        num_segments=n_seg,
        extra_note=note,
        similarity_pct=sim_pct,
        previous_subs=prev_hist,
        channel_slogan=slogan,
    )
    if not str(res.get("source", "")).startswith("Fallback") and res.get("subs"):
        st.session_state["remix_sub_history"] = (prev_hist + [res["subs"]])[-3:]
    return res


# Khoi tao state 1 lan moi phien: uu tien ?preset= tren URL -> preset mac dinh -> mac dinh goc
if not st.session_state.get("rmx_state_inited", False):
    url_preset = ""
    try:
        qp = st.query_params.get("preset", "")
        url_preset = qp[0] if isinstance(qp, list) else str(qp or "")
    except Exception:
        url_preset = ""

    boot_name = ""
    boot_data = None
    if url_preset:
        boot_data = get_preset_data(url_preset)
        if boot_data is not None:
            boot_name = url_preset
    if boot_data is None:
        def_name = get_default_preset_name()
        if def_name:
            boot_data = get_preset_data(def_name)
            if boot_data is not None:
                boot_name = def_name

    _apply_preset_to_state(boot_data or DEFAULT_REMIX_VALUES)
    st.session_state["rmx_active_preset"] = boot_name
    st.session_state["rmx_state_inited"] = True


with st.sidebar:
    st.subheader("⚙️ Trạng thái hệ thống")
    _srv_gem = get_secret("GEMINI_API_KEY")
    _srv_fs = get_secret("FREESOUND_API_KEY")
    st.write("✅ **Gemini AI:** Sẵn sàng" if _srv_gem else "⚠️ **Gemini AI:** Chưa cấu hình")
    st.write("✅ **Freesound BGM:** Sẵn sàng" if _srv_fs else "ℹ️ **Freesound BGM:** Chưa cấu hình (tuỳ chọn)")
    st.caption("Admin cập nhật key tại **9 Admin Cau Hinh** (key không bao giờ hiển thị ra trình duyệt).")
    with st.expander("Dùng key cá nhân (tuỳ chọn)", expanded=False):
        _user_gem = st.text_input("Gemini API Key riêng", value="", type="password", key="p6_user_gem").strip()
        _user_fs = st.text_input("Freesound API Key riêng", value="", type="password", key="p6_user_fs").strip()
    gem_key = _user_gem or _srv_gem
    fs_key = _user_fs or _srv_fs


st.subheader("1️⃣ Tải 1 hoặc nhiều video gốc")
uploaded_videos = st.file_uploader(
    "Chọn 1 hoặc nhiều file video (.mp4, .mov, .webm)",
    type=["mp4", "mov", "webm"],
    accept_multiple_files=True,
    key="remix_upload_vids",
)

c1, c2, c3, c4 = st.columns([1.1, 0.9, 1.5, 1.1])
num_segs = int(c1.slider("Số phân đoạn cắt ghép", min_value=2, max_value=8, value=4, step=1))
target_sec = int(c2.number_input("Thời lượng khi tắt TTS (s)", min_value=6, max_value=90, value=18, step=1))
style_pick = c3.selectbox("Phong cách viết lại sub", REWRITE_STYLES)
similarity_pct = int(
    c4.slider(
        "Độ giống sub gốc (%)",
        min_value=30,
        max_value=90,
        value=60,
        step=5,
        help="60% = giữ ~60% ý chính, biến đổi ~40% cách diễn đạt và né các bản đã tạo trước đó.",
    )
)
en1, en2 = st.columns([1.2, 1.3])
extra_note = en1.text_input(
    "Ghi chú thêm cho AI khi viết lại sub (tuỳ chọn)",
    placeholder="Ví dụ: Nhấn mạnh ưu đãi freeship, chất liệu bền...",
)
channel_slogan = en2.text_input(
    "Câu Slogan / CTA kênh chốt cuối video (AI tự biến tấu mỗi lần tạo)",
    key="rmx_channel_slogan",
    placeholder="VD: Theo dõi Gia Đình Su Đô để có thêm nhiều deal hời",
)

st.markdown("---")
st.subheader("2️⃣ Tùy biến đầy đủ (Giọng đọc • Nhạc nền • Sub • Watermark • Hình ảnh)")

all_presets = list_presets()
default_p_name = get_default_preset_name()
active_p_name = st.session_state.get("rmx_active_preset", "")

with st.container(border=True):
    st.markdown("**🔖 Mẫu tùy biến đã lưu (Preset — mỗi người tự tạo & dùng lại cho các phiên sau)**")
    _is_cloud, _st_msg = get_storage_status()
    st.caption(_st_msg)
    p_names = sorted(all_presets.keys(), key=lambda s: s.lower())
    pc1, pc2, pc3, pc4 = st.columns([3, 1, 1, 1])

    def _fmt_preset(name: str) -> str:
        meta = all_presets.get(name) or {}
        star = "⭐ " if name == default_p_name else ""
        owner = f" • {meta['owner']}" if meta.get("owner") else ""
        upd = f" ({meta['updated_at']})" if meta.get("updated_at") else ""
        return f"{star}{name}{owner}{upd}"

    if p_names:
        init_idx = p_names.index(active_p_name) if active_p_name in p_names else 0
        picked_preset = pc1.selectbox(
            "Chọn mẫu có sẵn",
            p_names,
            index=init_idx,
            format_func=_fmt_preset,
            label_visibility="collapsed",
        )
        if pc2.button("📥 Nạp mẫu", use_container_width=True):
            pdata = get_preset_data(picked_preset)
            if pdata is not None:
                st.session_state["rmx_pending_preset_payload"] = pdata
                st.rerun()
                st.session_state["rmx_active_preset"] = picked_preset
                _set_url_preset(picked_preset)
                st.toast(f"Đã nạp mẫu: {picked_preset}", icon="✅")
                st.rerun()
        if pc3.button("⭐ Mặc định", use_container_width=True, help="Tự động nạp mẫu này khi mở trang"):
            set_default_preset_name(picked_preset)
            st.toast(f"Đã đặt '{picked_preset}' làm mặc định!", icon="⭐")
            st.rerun()
        if pc4.button("🗑️ Xóa", use_container_width=True):
            if delete_preset(picked_preset):
                if st.session_state.get("rmx_active_preset") == picked_preset:
                    st.session_state["rmx_active_preset"] = ""
                    _set_url_preset("")
                st.toast(f"Đã xóa mẫu: {picked_preset}", icon="🗑️")
                st.rerun()
    else:
        pc1.info("Chưa có mẫu nào được lưu. Chỉnh thông số bên dưới rồi bấm **💾 Lưu mẫu tùy biến**.")

    if active_p_name and active_p_name in all_presets:
        st.caption(f"Đang dùng mẫu: **{active_p_name}** — bookmark đường dẫn có đuôi `?preset={quote(active_p_name)}` để lần sau mở ra tự nạp luôn.")
        _hist = get_preset_history(active_p_name)
        if _hist:
            with st.expander(f"🕒 Khôi phục phiên bản cũ của '{active_p_name}' ({len(_hist)} bản)", expanded=False):
                _h_idx = st.selectbox(
                    "Chọn bản cũ",
                    list(range(len(_hist))),
                    format_func=lambda i: f"Bản #{i + 1} – {_hist[i].get('updated_at', '?')} ({_hist[i].get('owner') or 'ẩn danh'})",
                    key="rmx_hist_pick",
                )
                if st.button("↩️ Khôi phục bản này", use_container_width=True):
                    if restore_preset_version(active_p_name, int(_h_idx)):
                        st.session_state["rmx_pending_preset_payload"] = get_preset_data(active_p_name) or DEFAULT_REMIX_VALUES
                        st.rerun()
                        st.toast("Đã khôi phục phiên bản cũ!", icon="↩️")
                        st.rerun()

t_voice, t_sub, t_wm, t_vid = st.tabs([
    "🎙️ Giọng đọc & Nhạc nền",
    "💬 Tùy biến Sub",
    "🏷️ Watermark (Chạy / Cố định)",
    "🎞️ Biến đổi hình ảnh",
])

with t_voice:
    vc1, vc2, vc3 = st.columns([2.2, 1, 1])
    voice_pick = vc1.selectbox("Chọn giọng đọc (16+ preset)", v_labels, key="rmx_voice_pick")
    speed_pct = int(vc2.slider("Tốc độ thêm (%)", min_value=-30, max_value=40, step=5, key="rmx_speed_pct"))
    pitch_hz = int(vc3.slider("Cao độ thêm (Hz)", min_value=-15, max_value=15, step=1, key="rmx_pitch_hz"))

    with st.expander("🛍️ Video không tiếng? Tạo Sub & Giọng đọc từ Tên / Ảnh / Câu gợi ý sản phẩm", expanded=False):
        _pc1, _pc2 = st.columns([1.6, 1.0])
        _prod_brief = _pc1.text_area(
            "Tên sản phẩm, công dụng hoặc các câu bạn muốn có trong sub",
            placeholder="VD: Máy xay sinh tố cầm tay mini 6 lưỡi, xay đá nhuyễn mịn trong 15 giây, pin sạc Type-C mang đi làm cực tiện...",
            height=92,
            key="rmx_prod_brief_input",
        )
        _prod_imgs = _pc2.file_uploader(
            "Ảnh sản phẩm (tuỳ chọn, tối đa 3 ảnh)",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True,
            key="rmx_prod_imgs_up",
        )
        _b_col1, _b_col2 = st.columns([1.15, 1.0])
        _clk_gen_prod = _b_col1.button(
            "🪄 Tạo Sub từ Tên / Ảnh Sản Phẩm",
            key="rmx_prod_sub_btn",
            type="primary",
            use_container_width=True,
        )
        _clk_aio_keep = _b_col2.button(
            "⚡ Giữ nguyên Sub mới & Chạy All-in-One",
            key="rmx_prod_aio_keep_btn",
            use_container_width=True,
        )
        if _clk_aio_keep:
            st.session_state["rmx_keep_custom_sub"] = True
            st.session_state["rmx_tts_chk"] = True
            st.session_state["rmx_burn_sub"] = True
            st.session_state["rmx_keep_orig_voice"] = False
            st.session_state["rmx_trigger_aio_now"] = True
            st.toast("Đang chạy All-in-One giữ nguyên bộ Sub vừa tạo!", icon="⚡")
        if _clk_gen_prod:
            if not gem_key:
                st.error("Thiếu GEMINI_API_KEY trong cấu hình Admin.")
            elif not (_prod_brief or "").strip() and not _prod_imgs:
                st.warning("Vui lòng nhập tên/mô tả sản phẩm hoặc tải lên ít nhất 1 ảnh sản phẩm.")
            else:
                _img_payload = [(f.getvalue(), f.type or "image/jpeg") for f in (_prod_imgs or [])[:3]]
                _target_n = max(1, int(locals().get("num_segs") or st.session_state.get("rmx_num_segs") or st.session_state.get("fb7_num_segs") or 4))
                _p_res = run_with_smooth_progress(
                    generate_sub_from_product_or_images,
                    gem_key,
                    product_brief=((_prod_brief or "").strip() + (chr(10) + "Ghi chú form kênh: " + str(locals().get("extra_note") or "").strip() if str(locals().get("extra_note") or "").strip() else "")),
                    image_bytes_list=_img_payload,
                    style=locals().get("style_pick", "Review chân thật, cuốn hút"),
                    num_segments=_target_n,
                    channel_slogan=str(locals().get("channel_slogan") or st.session_state.get("rmx_channel_slogan") or st.session_state.get("fb7_channel_slogan") or "").strip(),
                    label=f"Đang viết đúng {_target_n} câu sub & đổ xuống từng phân đoạn...",
                    est_sec=10.0,
                )
                if _p_res.get("_error"):
                    st.error(f"Lỗi Gemini API: {_p_res['_error']}")
                    st.stop()
                st.session_state["rmx_tts_chk"] = True
                st.session_state["rmx_burn_sub"] = True
                st.session_state["rmx_keep_orig_voice"] = False
                st.session_state["rmx_keep_custom_sub"] = True
                _new_segs = _p_res.get("segments", [])
                for _si, _stxt in enumerate(_new_segs):
                    st.session_state[f"remix_sub_{_si}"] = _stxt
                _cur_ai = dict(st.session_state.get("remix_ai_data") or {})
                _cur_ai["subs"] = list(_new_segs)
                if _p_res.get("caption"):
                    _cur_ai["caption"] = _p_res["caption"]
                    st.session_state["rmx_caption"] = _p_res["caption"]
                if _p_res.get("hook_title"):
                    _cur_ai["hook_title"] = _p_res["hook_title"]
                    st.session_state["rmx_hook_title"] = _p_res["hook_title"]
                st.session_state["remix_ai_data"] = _cur_ai
                st.session_state["rmx_segments"] = list(_new_segs)
                st.toast(f"Đã tạo {len(_new_segs)} câu sub & đổ xuống các phân đoạn!", icon="🛍️")
                st.rerun()

    tts_chk = st.checkbox("Thay bằng giọng đọc TTS theo sub mới (tự khớp 1–1 độ dài cảnh)", key="rmx_tts_chk")
    pv1, pv2 = st.columns([3, 1])
    preview_txt = pv1.text_input("Câu nghe thử giọng", value="Xin chào các bạn, hôm nay mình chia sẻ mẹo cực hay này nhé!")
    if pv2.button("🔊 Nghe thử", use_container_width=True):
        try:
            st.session_state["remix_voice_preview"] = run_with_smooth_progress(synth_voice_mp3, preview_txt, voice_label=voice_pick, speed_pct=speed_pct, pitch_hz=pitch_hz, label="Đang tạo giọng mẫu...", est_sec=35.0)
        except Exception as e:
            st.error(f"Lỗi nghe thử: {e}")
    if st.session_state.get("remix_voice_preview"):
        st.audio(st.session_state["remix_voice_preview"], format="audio/mp3")

    st.markdown("---")
    st.markdown("**🎵 Nhạc nền BGM (không bản quyền)**")
    bm1, bm2 = st.columns([2, 1])
    bgm_source = bm1.radio("Nguồn nhạc nền", BGM_SOURCES, horizontal=True, key="rmx_bgm_source")
    if "Thư mục có sẵn" in str(locals().get("_bgm_src_mode") or locals().get("bgm_source") or "Thư mục có sẵn (bgm/)"):
        _bgm_dir_p = Path("studio_all_in_one/bgm")
        _bgm_map = {}
        for _bd in (Path("assets/bgm_drops"), _bgm_dir_p):
            if _bd.exists():
                for _bp in _bd.glob("*.*"):
                    if _bp.is_file() and _bp.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg") and _bp.stat().st_size > 1000:
                        _bgm_map.setdefault(_bp.name, _bp)
        _bgm_files = sorted(_bgm_map.values(), key=lambda x: x.stat().st_mtime, reverse=True)
        _bgm_opts = [p.name for p in _bgm_files]
        if _bgm_opts:
            _prev_b = st.session_state.get("_selected_bgm_track_name", _bgm_opts[0])
            _def_i = _bgm_opts.index(_prev_b) if _prev_b in _bgm_opts else 0
            _picked_bgm = st.selectbox(
                "🎶 Chọn bài nhạc trong kho (gõ tên để tìm nhanh):",
                options=_bgm_opts,
                index=_def_i,
                key="_bgm_section_single_picker",
            )
            st.session_state["_selected_bgm_track_name"] = _picked_bgm
            _bgm_f = _bgm_map.get(_picked_bgm, _bgm_dir_p / _picked_bgm)
            st.session_state["_selected_bgm_file_path"] = str(_bgm_f)
    
            import hashlib as _hl_b, subprocess as _sp_b
            _uid_b = _hl_b.md5(str(_bgm_f.resolve()).encode()).hexdigest()[:10]
            _dur_k = f"_bgm_sec_dur_{_uid_b}"
            _rng_k = f"_bgm_sec_rng_{_uid_b}"
    
            if _dur_k not in st.session_state:
                _d_sec = 60.0
                try:
                    _pr = _sp_b.run(
                        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(_bgm_f)],
                        capture_output=True, text=True, timeout=8,
                    )
                    if _pr.stdout.strip():
                        _d_sec = max(5.0, float(_pr.stdout.strip()))
                except Exception:
                    pass
                st.session_state[_dur_k] = round(_d_sec, 1)
    
            _tot_sec = float(st.session_state[_dur_k])
            if _rng_k not in st.session_state:
                st.session_state[_rng_k] = (0.0, min(60.0, _tot_sec))
    
            _col_a, _col_b = st.columns([2.2, 1.3])
            with _col_a:
                st.caption(f"🎵 Bài đang chọn: **{_bgm_f.name}** *(Tổng: {int(_tot_sec)}s)*")
            with _col_b:
                if st.button("🔥 Tự tìm đoạn cao trào", key=f"_btn_climax_sec_{_uid_b}", use_container_width=True):
                    _bs = round(min(_tot_sec * 0.30, max(0.0, _tot_sec - min(45.0, _tot_sec))), 1)
                    try:
                        _rr = _sp_b.run(
                            ["ffmpeg", "-i", str(_bgm_f), "-af", "asetnsamples=n=44100:p=0,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level", "-f", "null", "-"],
                            capture_output=True, text=True, timeout=15,
                        )
                        _rms_l = [float(ln.split("RMS_level=")[-1].strip()) for ln in (_rr.stderr or "").splitlines() if "RMS_level=" in ln]
                        _w = max(1, int(round(min(45.0, _tot_sec))))
                        if len(_rms_l) > _w:
                            _bsc = -1e9
                            for _is in range(0, len(_rms_l) - _w + 1):
                                _sc = sum(_rms_l[_is : _is + _w]) / _w + (0.8 if _is >= 5 else 0.0)
                                if _sc > _bsc:
                                    _bsc = _sc
                                    _bs = float(_is)
                    except Exception:
                        pass
                    _be = round(min(_tot_sec, _bs + min(45.0, _tot_sec)), 1)
                    st.session_state[_rng_k] = (_bs, _be)
                    st.rerun()
    
            _cs, _ce = st.session_state[_rng_k]
            _cs = max(0.0, min(float(_cs), max(0.0, _tot_sec - 1.0)))
            _ce = max(_cs + 1.0, min(float(_ce), _tot_sec))
    
            _s_t, _e_t = st.slider(
                "✂️ Crop khoảng thời gian nhạc muốn lấy (giây):",
                min_value=0.0,
                max_value=_tot_sec,
                value=(round(_cs, 1), round(_ce, 1)),
                step=0.5,
                key=f"_sld_sec_{_uid_b}",
            )
            st.session_state[_rng_k] = (_s_t, _e_t)
    
            _out_play = _bgm_f
            if _s_t > 0.2 or _e_t < _tot_sec - 0.3:
                _cd = Path("data/bgm_trimmed_cache")
                _cd.mkdir(parents=True, exist_ok=True)
                _cm = _cd / f"crop_{_uid_b}_{_s_t:.1f}_{_e_t:.1f}.mp3"
                if not _cm.exists() or _cm.stat().st_size < 2000:
                    _sp_b.run(
                        ["ffmpeg", "-y", "-ss", f"{_s_t:.2f}", "-to", f"{_e_t:.2f}", "-i", str(_bgm_f), "-vn", "-acodec", "libmp3lame", "-q:a", "4", str(_cm)],
                        stdout=_sp_b.DEVNULL, stderr=_sp_b.DEVNULL, timeout=15,
                    )
                if _cm.exists() and _cm.stat().st_size > 2000:
                    _out_play = _cm
    
            st.session_state["_active_trimmed_bgm_path"] = str(_out_play)
            _m1, _s1 = divmod(int(_s_t), 60)
            _m2, _s2 = divmod(int(_e_t), 60)
            st.caption(f"🎧 Nghe thử đoạn đã crop: **{_m1:02d}:{_s1:02d} → {_m2:02d}:{_s2:02d}** *({_e_t - _s_t:.1f}s)*")
            st.audio(_out_play.read_bytes(), format="audio/mp3")

        _bc1, _bc2 = st.columns([1.3, 1.0])
        if _bc1.button("✅ Xác nhận dùng bài & đoạn crop này", key=f"_btn_confirm_bgm_{_uid_b}", type="primary", use_container_width=True):
            st.session_state["_confirmed_bgm_path"] = str(_out_play)
            st.session_state["_confirmed_bgm_label"] = f"{_bgm_f.name} ({_s_t:.1f}s → {_e_t:.1f}s)"
            try:
                _cfg_act = ROOT_DIR / "studio_all_in_one" / "bgm" / "_active_confirmed_bgm.json"
                _cfg_act.parent.mkdir(parents=True, exist_ok=True)
                _cfg_act.write_text(json.dumps({"path": str(_out_play), "orig_path": str(_bgm_f), "start_sec": float(_s_t), "end_sec": float(_e_t)}, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        if _bc2.button("💾 Lưu làm Nhạc nền Mặc định", key=f"_btn_save_def_bgm_{_uid_b}", use_container_width=True):
            st.session_state["_confirmed_bgm_path"] = str(_out_play)
            st.session_state["_confirmed_bgm_label"] = f"{_bgm_f.name} ({_s_t:.1f}s → {_e_t:.1f}s)"
            _cur_v_save = float(st.session_state.get("rmx_bgm_vol") or 0.24)
            _def_payload = {
                "bgm_source": "Thư mục có sẵn (bgm/)",
                "bgm_local_name": _bgm_f.name,
                "orig_path": str(_bgm_f),
                "confirmed_path": str(_out_play),
                "confirmed_label": f"{_bgm_f.name} ({_s_t:.1f}s → {_e_t:.1f}s)",
                "start_sec": float(_s_t),
                "end_sec": float(_e_t),
                "bgm_vol": _cur_v_save,
            }
            try:
                (ROOT_DIR / "studio_all_in_one" / "bgm" / "_active_confirmed_bgm.json").write_text(
                    json.dumps({"path": str(_out_play), "orig_path": str(_bgm_f), "start_sec": float(_s_t), "end_sec": float(_e_t)}, ensure_ascii=False),
                    encoding="utf-8",
                )
            except Exception:
                pass
            if _save_default_bgm_cfg(_def_payload):
                st.session_state[f"_saved_def_bgm_msg_{_uid_b}"] = f"💾 Đã lưu mặc định: **{_bgm_f.name}** ({_s_t:.1f}s → {_e_t:.1f}s | Âm lượng: {_cur_v_save:.2f}) — tự động áp dụng mỗi lần mở app!"
        _saved_def_banner = st.session_state.pop(f"_saved_def_bgm_msg_{_uid_b}", "")
        if _saved_def_banner:
            st.success(_saved_def_banner)
        elif ("_out_play" in locals() and st.session_state.get("_confirmed_bgm_path") == str(locals().get("_out_play"))) and st.session_state.get("_confirmed_bgm_label"):
            st.success(f"Đã chốt nhạc nền cho video: **{st.session_state['_confirmed_bgm_label']}**")
        else:
            st.caption("💡 Bấm **Xác nhận** để dùng cho video này, hoặc **💾 Lưu làm Nhạc nền Mặc định** để giữ cố định sau khi F5.")
    bgm_vol = float(bm2.slider("Âm lượng nhạc nền", min_value=0.0, max_value=0.45, step=0.02, key="rmx_bgm_vol"))

    selected_bgm_bytes: bytes | None = None
    selected_bgm_ext = ".mp3"

    if bgm_source == "Thư mục có sẵn (bgm/)":
        # Da gop chung voi kho nhac nen ben duoi (tranh trung 2 khung)
        local_files = list_local_bgm()
        if not local_files:
            st.info("Chưa có file nào trong `studio_all_in_one/bgm/`. Bạn có thể chép file `.mp3` vào đó hoặc tải qua Freesound bên cạnh.")
        else:
            local_names = [p.name for p in local_files]
            if st.session_state.get("rmx_bgm_local_name") not in local_names:
                st.session_state["rmx_bgm_local_name"] = local_names[0]
            # Da gop thanh 1 o chon nhac duy nhat (dong bo voi pick_name o tren)
            pick_name = locals().get('pick_name') or st.session_state.get('_unified_bgm_pick') or ''
            with st.expander("🎵 Kho nhạc nền & Tự động tải 30 bản TikTok Remix trend (≤ 60 giây)", expanded=True):
                from studio_all_in_one.tiktok_bgm_fetcher import BGM_DIR as _TT_BGM_DIR, fetch_tiktok_remix_bgm_batch
                _TT_BGM_DIR.mkdir(parents=True, exist_ok=True)
                _saved_bgm_files = sorted(_TT_BGM_DIR.glob("*.mp3"), key=lambda x: -x.stat().st_mtime)
                st.caption(f"📂 Hiện có **{len(_saved_bgm_files)}** bản nhạc trong kho (`studio_all_in_one/bgm/`).")
                _tt_c1, _tt_c2, _tt_c3 = st.columns([2.4, 0.8, 1.3])
                _tt_kw = _tt_c1.text_input("Từ khóa nhạc TikTok", value="nhạc nền tiktok remix không lời hot trend 2026", key="rmx_tt_bgm_kw")
                _tt_num = _tt_c2.number_input("Số bài", min_value=1, max_value=35, value=30, key="rmx_tt_bgm_num")
                _tt_c3.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
                if _tt_c3.button("⚡ Tải ngay về kho", key="rmx_tt_bgm_btn", use_container_width=True):
                    _dl_list = run_with_smooth_progress(
                        fetch_tiktok_remix_bgm_batch,
                        keyword=_tt_kw,
                        limit=int(_tt_num),
                        label=f"Đang tự động tải {int(_tt_num)} bản nhạc TikTok Remix (tự cắt ≤ 60s)...",
                        est_sec=55.0,
                    )
                    if _dl_list:
                        st.success(f"✅ Đã tải xong {len(_dl_list)} bản nhạc vào kho! Chọn ngay ở danh sách bên dưới.")
                        st.rerun()
                    else:
                        st.warning("Chưa tải được bài mới khớp từ khóa, hãy thử đổi từ khóa khác.")
                if _saved_bgm_files:
                    # Dong bo tu 1 o chon nhac duy nhat o tren
                    _pick_warehouse = locals().get('_selected_bgm_name') or locals().get('selected_bgm') or ''
                    if _pick_warehouse != "-- Không dùng nhạc từ kho --":
                        st.session_state["rmx_selected_warehouse_bgm"] = str(_TT_BGM_DIR / _pick_warehouse)
                    else:
                        st.session_state["rmx_selected_warehouse_bgm"] = ""
            pick_local = next((p for p in local_files if p.name == pick_name), None)
            if pick_local is not None:
                selected_bgm_bytes = pick_local.read_bytes()
                selected_bgm_ext = pick_local.suffix or ".mp3"
                st.audio(selected_bgm_bytes)
    elif bgm_source == "Tải file nhạc lên":
        bgm_up = st.file_uploader("Chọn file (.mp3, .wav, .m4a)", type=["mp3", "wav", "m4a"], key="remix_bgm_up")
        if bgm_up is not None:
            selected_bgm_bytes = bgm_up.getvalue()
            selected_bgm_ext = Path(bgm_up.name).suffix or ".mp3"
            st.audio(selected_bgm_bytes)
            if st.button("💾 Lưu bài này vào thư mục bgm/ dùng lần sau"):
                saved = save_bgm_to_library(selected_bgm_bytes, bgm_up.name)
                st.session_state["rmx_bgm_local_name"] = saved.name
                st.success(f"Đã lưu: {saved.name}")
    elif bgm_source == "Tìm CC0 (Freesound API)":
        fc1, fc2, fc3 = st.columns([2, 2, 1])
        # Da gop thanh 1 o chon nhac duy nhat (dong bo voi pick_name o tren)
        mood_pick = locals().get('pick_name') or st.session_state.get('_unified_bgm_pick') or ''
        fs_query = fc2.text_input("Hoặc nhập từ khóa", value=BGM_MOOD_PRESETS.get(mood_pick, ""))
        if fc3.button("🔍 Tìm nhạc", use_container_width=True):
            try:
                st.session_state["fs_results"] = run_with_smooth_progress(search_freesound_cc0, fs_query, fs_key, limit=8, label="Đang tìm nhạc CC0 trên Freesound...", est_sec=35.0)
            except Exception as e:
                st.warning(str(e))
        fs_res = st.session_state.get("fs_results") or []
        if fs_res:
            # Da gop thanh 1 o chon nhac duy nhat (dong bo voi pick_name o tren)
            chosen_tr = locals().get('pick_name') or st.session_state.get('_unified_bgm_pick') or ''
            fa1, fa2 = st.columns(2)
            if fa1.button("⬇️ Nạp & nghe thử bài này", use_container_width=True):
                try:
                    with st.spinner("Đang tải preview HQ..."):
                        st.session_state["fs_picked_bytes"] = download_bgm_bytes(chosen_tr["url"])
                        st.session_state["fs_picked_name"] = chosen_tr["name"]
                except Exception as e:
                    st.error(f"Lỗi tải nhạc: {e}")
            if st.session_state.get("fs_picked_bytes"):
                selected_bgm_bytes = st.session_state["fs_picked_bytes"]
                st.audio(selected_bgm_bytes, format="audio/mp3")
                if fa2.button("💾 Lưu vào thư mục bgm/", use_container_width=True):
                    sp = save_bgm_to_library(selected_bgm_bytes, st.session_state.get("fs_picked_name", "freesound"))
                    st.session_state["rmx_bgm_local_name"] = sp.name
                    st.success(f"Đã lưu vào thư mục bgm/: {sp.name}")

with t_sub:

    burn_sub_chk = st.checkbox("Chèn sub mới lên video", key="rmx_burn_sub")
    sc1, sc2, sc3, sc4 = st.columns(4)
    sc1.selectbox("Vị trí sub nhanh", list(SUB_POS_PRESETS.keys()), key="rmx_sub_pos_preset", on_change=_on_sub_pos_change)
    sub_y_pct = int(sc2.slider("Tọa độ dọc Y (%)", 8, 92, step=1, key="rmx_sub_y_pct"))
    sub_align = sc3.selectbox("Căn lề chữ", SUB_ALIGNS, key="rmx_sub_align")
    sub_anim = sc4.selectbox("Hiệu ứng chữ", SUB_ANIMS, key="rmx_sub_anim")

    sc5, sc6, sc7, sc8 = st.columns(4)
    sub_font_size = int(sc5.slider("Cỡ chữ sub", 20, 64, step=2, key="rmx_sub_font_size"))
    sub_max_w = int(sc6.slider("Độ rộng dòng (%)", 50, 94, step=2, key="rmx_sub_max_w"))
    sub_line_sp = float(sc7.slider("Giãn dòng", 1.05, 1.65, step=0.03, key="rmx_sub_line_sp"))
    sub_stroke_w = int(sc8.slider("Độ dày viền chữ", 0, 6, step=1, key="rmx_sub_stroke_w"))

    sc9, sc10, sc11, sc12 = st.columns(4)
    sub_text_color = sc9.color_picker("Màu chữ", key="rmx_sub_text_color")
    sub_stroke_color = sc10.color_picker("Màu viền", key="rmx_sub_stroke_color")
    sub_bg_color = sc11.color_picker("Màu hộp nền", key="rmx_sub_bg_color")
    sub_bg_op = int(sc12.slider("Độ mờ nền (%)", 0, 100, step=4, key="rmx_sub_bg_op"))

    sc13, sc14, sc15, sc16 = st.columns(4)
    sub_bg_on = sc13.checkbox("Bật hộp nền sau sub", key="rmx_sub_bg_on")
    sub_bg_radius = int(sc14.slider("Bo góc nền", 0, 36, step=2, key="rmx_sub_bg_radius"))
    sub_bold = sc15.checkbox("Chữ in đậm", key="rmx_sub_bold")
    sub_upper = sc16.checkbox("VIẾT HOA HẾT", key="rmx_sub_upper")

    cs1, cs2, cs3 = st.columns([1.1, 1.6, 1.3])
    sub_shadow = cs1.checkbox("Đổ bóng chữ", key="rmx_sub_shadow")
    chunk_sub_chk = cs2.checkbox("Ngắt sub ngắn kiểu TikTok (đồng bộ giọng)", key="rmx_chunk_sub")
    words_per_chunk = int(cs3.slider("Số từ mỗi nhịp sub", 3, 9, step=1, key="rmx_words_per_chunk"))

    sub_cfg = {
        "y_pct": sub_y_pct,
        "align": sub_align,
        "animation": sub_anim,
        "font_size": sub_font_size,
        "max_width_pct": sub_max_w,
        "line_spacing": sub_line_sp,
        "stroke_width": sub_stroke_w,
        "text_color": sub_text_color,
        "stroke_color": sub_stroke_color,
        "bg_enabled": sub_bg_on,
        "bg_color": sub_bg_color,
        "bg_opacity": sub_bg_op,
        "bg_radius": sub_bg_radius,
        "bold": sub_bold,
        "uppercase": sub_upper,
        "shadow": sub_shadow,
        "chunk_sub": chunk_sub_chk,
        "words_per_chunk": words_per_chunk,
    }

with t_wm:
    wc1, wc2 = st.columns(2)
    wm_type = wc1.selectbox("Loại Watermark", WM_TYPES, key="rmx_wm_type")
    wm_mode = wc2.selectbox("Kiểu vị trí / chuyển động (Chữ chạy)", WM_MODES, key="rmx_wm_mode")

    wm_logo_bytes: bytes | None = st.session_state.get("rmx_wm_logo_saved_bytes")
    if not wm_logo_bytes:
        _def_lg_ui = Path(__file__).resolve().parent.parent / "studio_all_in_one" / "brand_logo_sudo_clean.png"
        if _def_lg_ui.exists():
            wm_logo_bytes = _def_lg_ui.read_bytes()
            st.session_state["rmx_wm_logo_saved_bytes"] = wm_logo_bytes

    if wm_type == "Cả 2 (Logo góc dưới phải + Chữ chạy)":
        st.caption("✅ **Logo & Chữ** mặc định tự động chạy vòng quanh màn hình (lệch pha nhau, không đè nhau) để chống lấy cắp video. Chọn vị trí cố định nếu muốn ghim góc.")
        wl1, wl2, wl3 = st.columns([2.0, 1.0, 1.0])
        wm_logo_up = wl1.file_uploader(
            "Tải ảnh logo (.png nền trong suốt, <= 2MB)",
            type=["png", "jpg", "jpeg", "webp"],
            key="remix_wm_logo",
        )
        wl2.slider("Rộng logo (% khung)", 5, 30, step=1, key="rmx_wm_logo_w")
        wl3.slider("Độ mờ Logo (%)", 10, 100, step=5, key="rmx_wm_logo_opacity")
        if wm_logo_up is not None:
            wm_logo_bytes = wm_logo_up.getvalue()
            st.session_state["rmx_wm_logo_saved_bytes"] = wm_logo_bytes
        elif wm_logo_bytes:
            lg1, lg2 = st.columns([1, 4])
            lg1.image(wm_logo_bytes, caption="Logo góc phải", width=64)
            if lg2.button("🔄 Đặt lại logo mặc định", key="rmx_reset_def_logo"):
                st.session_state["rmx_pending_reset_def_logo"] = True
                st.rerun()

        wt1, wt2, wt3, wt4 = st.columns([2, 1, 1, 1])
        wt1.text_input("Nội dung chữ chạy (Text)", key="rmx_wm_text")
        wt2.slider("Cỡ chữ WM", 14, 64, step=2, key="rmx_wm_font_sz")
        wt3.color_picker("Màu WM", key="rmx_wm_color")
        wt4.slider("Viền WM", 0, 4, step=1, key="rmx_wm_stroke")

    elif wm_type == "Chữ (Text)":
        wt1, wt2, wt3, wt4 = st.columns([2, 1, 1, 1])
        wt1.text_input("Nội dung Watermark", key="rmx_wm_text")
        wt2.slider("Cỡ chữ WM", 14, 64, step=2, key="rmx_wm_font_sz")
        wt3.color_picker("Màu WM", key="rmx_wm_color")
        wt4.slider("Viền WM", 0, 4, step=1, key="rmx_wm_stroke")

    elif wm_type == "Ảnh Logo":
        wl1, wl2, wl3 = st.columns([2.0, 1.0, 1.0])
        wm_logo_up = wl1.file_uploader(
            "Tải ảnh logo (.png nền trong suốt, <= 2MB để lưu được vào Preset)",
            type=["png", "jpg", "jpeg", "webp"],
            key="remix_wm_logo",
        )
        wl2.slider("Chiều rộng logo (% khung)", 5, 55, step=1, key="rmx_wm_logo_w")
        wl3.slider("Độ mờ Logo (%)", 10, 100, step=5, key="rmx_wm_logo_opacity")
        if wm_logo_up is not None:
            wm_logo_bytes = wm_logo_up.getvalue()
            st.session_state["rmx_wm_logo_saved_bytes"] = wm_logo_bytes
        elif wm_logo_bytes:
            lg1, lg2 = st.columns([1, 3])
            lg1.image(wm_logo_bytes, caption="Logo đã lưu trong mẫu", width=80)
            if lg2.button("✖️ Gỡ logo đã lưu"):
                st.session_state["rmx_wm_logo_saved_bytes"] = None
                st.rerun()

    wm1, wm2, wm3, wm4 = st.columns(4)
    wm_opacity = int(wm1.slider("Độ rõ chữ / WM chạy (%)", 10, 100, step=5, key="rmx_wm_opacity"))
    wm_speed = float(wm2.slider("Tốc độ chạy", 0.3, 3.0, step=0.1, key="rmx_wm_speed"))
    wm_angle = int(wm3.slider("Góc xoay (độ)", -45, 45, step=5, key="rmx_wm_angle"))
    wm_margin = int(wm4.slider("Lề an toàn (px)", 8, 100, step=4, key="rmx_wm_margin"))

    if wm_mode in ("Tùy chỉnh (X%, Y%)", "Chạy ngang (Marquee)"):
        wx_c, wy_c = st.columns(2)
        if wm_mode == "Tùy chỉnh (X%, Y%)":
            wx_c.slider("Vị trí ngang X (%)", 0, 100, step=1, key="rmx_wm_x_pct")
        wy_c.slider("Vị trí dọc Y (%)", 0, 100, step=1, key="rmx_wm_y_pct")

    wm_cfg = {
        "type": wm_type,
        "mode": wm_mode,
        "text": str(st.session_state.get("rmx_wm_text", "GiaDinhSuDo")),
        "logo_bytes": wm_logo_bytes if wm_type in ("Ảnh Logo", "Cả 2 (Logo góc dưới phải + Chữ chạy)") else None,
        "font_size": int(st.session_state.get("rmx_wm_font_sz", 26)),
        "color": str(st.session_state.get("rmx_wm_color", "#FFFFFF")),
        "stroke_width": int(st.session_state.get("rmx_wm_stroke", 1)),
        "logo_width_pct": int(st.session_state.get("rmx_wm_logo_w", 10)),
        "logo_opacity": int(st.session_state.get("rmx_wm_logo_opacity", 35)),
        "opacity": wm_opacity,
        "speed": wm_speed,
        "angle": wm_angle,
        "margin": wm_margin,
        "x_pct": int(st.session_state.get("rmx_wm_x_pct", 50)),
        "y_pct": int(st.session_state.get("rmx_wm_y_pct", 12)),
    }

with t_vid:
    _layout_labels = {
        "crop": "Tràn khung (Crop)",
        "blur": "Nền mờ (Blur)",
        "card": "Khung thẻ bo góc (Mới)",
    }
    vi1, vi2, vi3 = st.columns(3)
    reframe_mode = vi1.selectbox("Bố cục khung 9:16", REFRAME_MODES, format_func=lambda x: _layout_labels.get(x, x), key="rmx_reframe_mode")
    shuffle_mode = vi2.selectbox("Cách sắp xếp phân cảnh", SHUFFLE_MODES, key="rmx_shuffle_mode")
    transition_mode = vi3.selectbox("Kiểu chuyển cảnh", TRANSITION_MODES, key="rmx_transition_mode")

    vi4, vi5, vi6 = st.columns([1.2, 1.2, 1.0])
    out_res_label = vi4.selectbox("Chất lượng xuất video (720p / 1080p)", list(RESOLUTION_PRESETS.keys()), key="rmx_out_res")
    color_preset = vi5.selectbox("Tông màu (dao động nhẹ ±3%)", COLOR_PRESETS, key="rmx_color_preset")
    fade_sec = float(vi6.slider("Độ dài Crossfade", 0.0, 0.5, step=0.05, key="rmx_fade_sec"))

    b1, b2, b3, b4, b5 = st.columns(5)
    sharpen_chk = b1.checkbox("Tăng nét (Sharpen HD)", key="rmx_sharpen")
    scene_detect_chk = b2.checkbox("Cắt cảnh thật (FFmpeg)", key="rmx_use_scene_detect")
    zoom_chk = b3.checkbox("Camera Motion", key="rmx_zoom")
    mirror_chk = b4.checkbox("Lật gương", key="rmx_mirror")
    cover_old_sub_chk = b5.checkbox("Che sub cứng cũ", key="rmx_cover_old_sub")
    crop_gemini_chk = st.checkbox("✂️ Cắt logo góc Gemini / Veo (Zoom crop 8% — chỉ bật khi dùng video tạo từ Veo/Gemini)", key="rmx_crop_gemini_logo")

    shuffle_chk = shuffle_mode != "Giữ nguyên thứ tự"
    grade_chk = color_preset != "Giữ màu gốc"

    hook_title = st.text_input(
        "Tiêu đề Hook cố định phía trên (tuỳ chọn, đẹp nhất với Khung thẻ bo góc)",
        placeholder="VD: Mẹo dùng cực bền ít ai biết!",
        key="rmx_hook_title",
    )
    old_sub_band = (72, 88)
    if cover_old_sub_chk:
        ob1, ob2 = st.columns(2)
        y_st = int(ob1.slider("Vùng mờ sub cũ – Từ Y (%)", 50, 92, step=1, key="rmx_old_sub_y_start"))
        y_en = int(ob2.slider("Vùng mờ sub cũ – Đến Y (%)", 55, 98, step=1, key="rmx_old_sub_y_end"))
        old_sub_band = (y_st, y_en)
    st.caption("Khi bật TTS, thời lượng từng cảnh tự khớp 1–1 theo độ dài thật của câu đọc và tự xóa sạch metadata gốc.")

# --- Thanh Luu / Xuat / Nhap Preset ---
with st.container(border=True):
    sv1, sv2, sv3, sv4 = st.columns([2.2, 1.4, 1.0, 1.3])
    save_name = sv1.text_input(
        "Tên mẫu cần lưu / ghi đè",
        value=active_p_name,
        placeholder="VD: Kênh Mỹ Phẩm – Hoa",
    )
    save_owner = sv2.text_input(
        "Người tạo (tuỳ chọn)",
        value=(all_presets.get(active_p_name) or {}).get("owner", ""),
        placeholder="VD: Hoa / Team A",
    )
    save_as_def = sv3.checkbox("Đặt mặc định", value=False)
    sv4.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    if sv4.button("💾 Lưu mẫu tùy biến", type="primary", use_container_width=True):
        try:
            cur_payload = _collect_current_preset(wm_logo_bytes if wm_type in ("Ảnh Logo", "Cả 2 (Logo góc dưới phải + Chữ chạy)") else None)
            saved_key = save_preset(save_name, cur_payload, owner=save_owner, set_as_default=save_as_def)
            st.session_state["rmx_active_preset"] = saved_key
            st.session_state["rmx_wm_logo_saved_bytes"] = decode_logo_bytes(cur_payload.get("wm_logo_b64", ""))
            _set_url_preset(saved_key)
            st.toast(f"Đã lưu mẫu '{saved_key}'!", icon="💾")
            st.rerun()
        except Exception as e:
            st.warning(str(e))

    ex1, ex2, ex3 = st.columns([1.2, 1.2, 2.0])
    cur_export_bytes = export_preset_json(
        save_name or active_p_name or "remix_preset",
        _collect_current_preset(wm_logo_bytes if wm_type in ("Ảnh Logo", "Cả 2 (Logo góc dưới phải + Chữ chạy)") else None),
        save_owner,
    )
    ex1.download_button(
        "⬇️ Xuất file .json (backup)",
        data=cur_export_bytes,
        file_name=f"{(save_name or active_p_name or 'remix_preset').replace(' ', '_')}.json",
        mime="application/json",
        use_container_width=True,
    )
    if ex2.button("🔄 Khôi phục mặc định gốc", use_container_width=True):
        st.session_state["rmx_pending_preset_payload"] = DEFAULT_REMIX_VALUES
        st.rerun()
        st.session_state["rmx_active_preset"] = ""
        _set_url_preset("")
        st.rerun()
    with ex3.expander("⬆️ Nhập mẫu từ file .json", expanded=False):
        imp_file = st.file_uploader("Chọn file preset (.json)", type=["json"], key="rmx_imp_json", label_visibility="collapsed")
        if imp_file is not None and st.button("Áp dụng & lưu file này", use_container_width=True):
            try:
                imp_name, imp_data, imp_owner = import_preset_json(imp_file.getvalue())
                saved_k = save_preset(imp_name, imp_data, owner=imp_owner)
                st.session_state["rmx_pending_preset_payload"] = imp_data
                st.rerun()
                st.session_state["rmx_active_preset"] = saved_k
                _set_url_preset(saved_k)
                st.toast(f"Đã nhập mẫu '{saved_k}'!", icon="✅")
                st.rerun()
            except Exception as e:
                st.error(f"Lỗi file JSON: {e}")

with st.expander("👁️ Xem trước bố cục Sub & Watermark (9:16) trước khi render", expanded=False):
    pv_t = st.slider("Kéo thử thời điểm (giây) để xem Watermark di chuyển", 0.0, 15.0, 2.0, 0.5)
    sample_sub = st.session_state.get("remix_sub_0") or "Ví dụ phụ đề mới hiển thị cực rõ trên khung dọc 9:16!"
    # _CONFIRMED_BGM_HOOK_V4_
    _c_bgm = st.session_state.get('_confirmed_bgm_path') or st.session_state.get('_active_trimmed_bgm_path') or st.session_state.get('_selected_bgm_file_path') or ''
    if _c_bgm and Path(str(_c_bgm)).exists():
        for _bn in ('_preview_bgm_path', 'bgm_path', 'selected_bgm_path', 'bgm_file', 'music_path', 'audio_bg_path', 'chosen_bgm'):
            if _bn in locals(): locals()[_bn] = str(_c_bgm)
    prev_bytes = render_style_preview_png(
        sample_sub,
        sub_cfg=sub_cfg,
        wm_cfg=wm_cfg,
        burn_sub=burn_sub_chk,
        t_preview=pv_t,
        reframe_mode=reframe_mode,
        hook_title=hook_title,
        cover_old_sub=cover_old_sub_chk,
        old_sub_band=old_sub_band,
    )
    st.image(prev_bytes, caption="Khung nét đứt mô phỏng vị trí nút TikTok/Reels", width=300)

st.markdown("---")
btn_col1, btn_col2 = st.columns([2, 1])
run_auto_all = btn_col1.button(
    "🚀 Auto Remix Từ A→Z (Tự lấy sub mới → Đồng bộ cảnh → Xuất video)",
    type="primary",
    use_container_width=True,
)
run_sub_only = btn_col2.button(
    "✨ Chỉ tạo & xem trước Sub mới",
    type="secondary",
    use_container_width=True,
)


def _resolve_active_bgm_info() -> dict:
    import json as _json
    try:
        cfg = ROOT_DIR / "studio_all_in_one" / "bgm" / "_active_confirmed_bgm.json"
        if cfg.exists():
            return _json.loads(cfg.read_text(encoding="utf-8"))
    except Exception:
        pass
    for key in ("_confirmed_bgm_path", "_active_trimmed_bgm_path", "_selected_bgm_file_path"):
        try:
            val = str(st.session_state.get(key) or "").strip()
            if val and Path(val).exists():
                return {"path": val}
        except Exception:
            pass
    return {}


def _resolve_active_bgm_path() -> Path | None:
    info = _resolve_active_bgm_info()
    for key in ("orig_path", "path"):
        fp = str(info.get(key) or "").strip()
        if fp and Path(fp).exists():
            return Path(fp)
    return None


def _write_bgm_temp(work_dir: Path) -> Path | None:
    if bgm_source == "Kh\u00f4ng d\u00f9ng":
        return None
    if bgm_source != "Th\u01b0 m\u1ee5c c\u00f3 s\u1eb5n (bgm/)" and selected_bgm_bytes:
        bp = work_dir / f"bgm{selected_bgm_ext}"
        bp.write_bytes(selected_bgm_bytes)
        return bp

    info = _resolve_active_bgm_info()
    orig = str(info.get("orig_path") or "").strip()
    start_sec = float(info.get("start_sec") or 0.0)

    if orig and Path(orig).exists():
        src = Path(orig)
        bp = work_dir / "bgm_cut.wav"
        dur = max(float(target_sec or 30.0) + 30.0, 120.0)
        try:
            from studio_all_in_one.video_remix_aio import FFMPEG as _FF_BIN
        except Exception:
            _FF_BIN = "ffmpeg"
        res = subprocess.run(
            [
                _FF_BIN, "-y", "-v", "error",
                "-ss", f"{start_sec:.2f}",
                "-i", str(src),
                "-t", f"{dur:.2f}",
                "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                str(bp),
            ],
            capture_output=True,
        )
        if res.returncode == 0 and bp.exists() and bp.stat().st_size > 1000:
            return bp

    s = _resolve_active_bgm_path()
    if s and s.exists():
        _ext = s.suffix or ".mp3"
        bp = work_dir / f"bgm_confirmed{_ext}"
        bp.write_bytes(s.read_bytes())
        return bp

    if not selected_bgm_bytes:
        return None
    bp = work_dir / f"bgm{selected_bgm_ext}"
    bp.write_bytes(selected_bgm_bytes)
    return bp


def _render_remix(v_paths: list[Path], subs_list: list[str], work_dir: Path) -> Path:
    out_file = ROOT_DIR / "studio_all_in_one" / "output" / f"remix_ai_{int(time.time())}.mp4"
    return remix_videos_auto(
        video_paths=v_paths,
        new_subs=subs_list,
        out_mp4=out_file,
        target_duration_sec=float(target_sec),
        num_segments=num_segs,
        shuffle_segments=shuffle_chk,
        shuffle_mode=shuffle_mode,
        use_scene_detect=scene_detect_chk,
        mirror_flip=mirror_chk,
        auto_grade=grade_chk,
        color_preset=color_preset,
        zoom_effect=zoom_chk,
        reframe_mode=reframe_mode,
        transition_mode=transition_mode,
        fade_sec=fade_sec,
        cover_old_sub=cover_old_sub_chk,
        old_sub_band=old_sub_band,
        hook_title=hook_title,
        burn_sub=burn_sub_chk,
        enable_tts=tts_chk,
        voice_label=voice_pick,
        speed_pct=speed_pct,
        pitch_hz=pitch_hz,
        sub_cfg=sub_cfg,
        wm_cfg=wm_cfg,
        bgm_path=_write_bgm_temp(work_dir),
        bgm_volume=(float(bgm_vol) if float(bgm_vol or 0.0) > 0.005 else (0.25 if _resolve_active_bgm_path() else 0.0)),
        out_size=RESOLUTION_PRESETS.get(out_res_label, (720, 1280)),
        sharpen=sharpen_chk,
        crop_gemini_logo=crop_gemini_chk,
    )


if run_auto_all:
    if not uploaded_videos:
        st.error("Hãy tải lên ít nhất 1 video gốc trước.")
    else:
        try:
            with tempfile.TemporaryDirectory(prefix="remix_auto_") as td:
                w = Path(td)
                v_paths = _save_uploaded_videos(uploaded_videos, w, prefix="auto")
                if len(v_paths) > 1 and gem_key:
                    v_paths = ai_sort_video_clips_order(v_paths, gem_key, product_hint=str(st.session_state.get('rmx_prod_brief_input', '')))
                aud_mp3 = extract_combined_audio_mp3(v_paths, w / "combined.mp3", max_sec=90)
                result = run_with_smooth_progress(_run_gemini_rewrite, aud_mp3, gem_key, style_pick, num_segs, extra_note, similarity_pct, channel_slogan, label="1/2 Đang tách tiếng gốc & nhờ Gemini tạo sub + caption mới...", est_sec=18.0)
                st.session_state["remix_ai_data"] = result
                subs_gen = result.get("subs") or []
                _sync_subs_to_state(subs_gen, num_segs)
                src_lbl = str(result.get("source", ""))
                if src_lbl.startswith("Fallback"):
                    st.warning(f"Chưa gọi được Gemini API nên tạm dừng dựng video: {src_lbl}")
                else:
                    out_file = run_with_smooth_progress(_render_remix, v_paths, subs_gen[:num_segs], w, label=f"2/2 Đã tạo sub bằng `{src_lbl}` — đang đồng bộ TTS 1–1, cắt cảnh & xuất video...", est_sec=35.0)
                    st.session_state["remix_last_mp4"] = str(out_file)
                    st.success(f"Hoàn tất! Đã tạo sub bằng `{src_lbl}` và tự động xuất video mới.")
        except Exception as e:
            st.error(f"Lỗi khi Auto Remix: {e}")

if run_sub_only:
    if not uploaded_videos:
        st.warning("Hãy tải lên ít nhất 1 video trước.")
    else:
        with st.spinner("Đang tách âm thanh video gốc và nhờ Gemini viết lại sub mới..."):
            with tempfile.TemporaryDirectory(prefix="remix_scan_") as td:
                w = Path(td)
                v_paths = _save_uploaded_videos(uploaded_videos, w, prefix="scan")
                if len(v_paths) > 1 and gem_key:
                    v_paths = ai_sort_video_clips_order(v_paths, gem_key, product_hint=str(st.session_state.get('rmx_prod_brief_input', '')))
                aud_mp3 = extract_combined_audio_mp3(v_paths, w / "combined.mp3", max_sec=90)
                result = _run_gemini_rewrite(aud_mp3, gem_key, style_pick, num_segs, extra_note, similarity_pct, channel_slogan)
        st.session_state["remix_ai_data"] = result
        _sync_subs_to_state(result.get("subs") or [], num_segs)
        src_lbl = str(result.get("source", ""))
        if src_lbl.startswith("Fallback"):
            st.warning(f"Chưa gọi được Gemini API — đang dùng mẫu dự phòng: {src_lbl}")
        else:
            st.success(f"Đã tự động điền sub {num_segs} phân cảnh & caption bằng `{src_lbl}`!")

ai_data = st.session_state.get("remix_ai_data")
if ai_data:
    with st.expander("📝 Lời thoại gốc nghe được từ video cũ", expanded=False):
        st.write(ai_data.get("original_transcript") or "(Không có)")
    st.markdown("**📌 Caption mới (copy đăng ngay):**")
    st.code(ai_data.get("caption", ""), language="text")

with st.expander("✏️ Xem / Sửa sub từng phân cảnh (đã tự điền sẵn) & Dựng lại video", expanded=bool(ai_data)):
    default_subs = (ai_data or {}).get("subs", [])
    edited_subs: list[str] = []
    cols_sub = st.columns(2)
    for i in range(num_segs):
        k = f"remix_sub_{i}"
        if k not in st.session_state:
            st.session_state[k] = default_subs[i].strip() if i < len(default_subs) else ""
        edited_subs.append(cols_sub[i % 2].text_input(f"Sub phân đoạn {i + 1}", key=k))

    # _SUDO_LOGO_POS_UI_
    with st.expander("🏷️ Logo thương hiệu Gia Đình Su Đô (Vị trí, Kích thước, Độ mờ & Lưu mặc định)", expanded=True):
        import json as _lg_json
        _lg_cfg_path = Path("studio_all_in_one/sudo_logo_config.json")
        _lg_defaults = {"pos": "Góc dưới bên phải (Mặc định)", "x_pct": 84, "y_pct": 86, "scale": 13, "crop_zoom": 100, "opacity": 90}
        if _lg_cfg_path.exists():
            try:
                _lg_defaults.update(_lg_json.loads(_lg_cfg_path.read_text(encoding="utf-8")))
            except Exception:
                pass
        _pos_choices = [
            "Góc dưới bên phải (Mặc định)",
            "Góc dưới bên trái",
            "Góc trên bên phải",
            "Góc trên bên trái",
            "🎯 Kéo tay tự do (Tọa độ X%, Y%)",
            "Tắt logo",
        ]
        _def_pos_idx = _pos_choices.index(_lg_defaults["pos"]) if _lg_defaults.get("pos") in _pos_choices else 0
        _c_ctrl, _c_prev = st.columns([1.45, 1])
        with _c_ctrl:
            _logo_pos_opt = st.radio(
                "Chế độ vị trí logo trên video",
                _pos_choices,
                index=_def_pos_idx,
                key="rmx_sudo_logo_pos",
            )
            if "Kéo tay" in str(_logo_pos_opt):
                _lx_pct = st.slider("↔️ Tọa độ ngang X (0% trái → 100% phải)", 0, 100, int(_lg_defaults.get("x_pct", 84)), key="rmx_sudo_logo_x_pct")
                _ly_pct = st.slider("↕️ Tọa độ dọc Y (0% trên → 100% dưới)", 0, 100, int(_lg_defaults.get("y_pct", 86)), key="rmx_sudo_logo_y_pct")
            else:
                _lx_pct, _ly_pct = int(_lg_defaults.get("x_pct", 84)), int(_lg_defaults.get("y_pct", 86))
            _logo_scale_pct = st.slider("📐 Kích thước logo trên video (% chiều ngang)", 3, 22, int(_lg_defaults.get("scale", 7)), key="rmx_sudo_logo_scale")
            _logo_crop_zoom = st.slider("✂️ Crop thu phóng trong vòng tròn (%)", 100, 165, int(_lg_defaults.get("crop_zoom", 100)), step=5, key="rmx_sudo_logo_crop_zoom")
            _logo_opacity_pct = st.slider("💧 Độ mờ / Trong suốt logo (15% mờ → 100% rõ nét)", 15, 100, int(_lg_defaults.get("opacity", 90)), step=5, key="rmx_sudo_logo_opacity")
            if st.button("💾 Lưu tùy chỉnh logo này dùng lâu dài", key="rmx_save_sudo_logo_cfg", use_container_width=True):
                _save_payload = {
                    "pos": str(_logo_pos_opt),
                    "x_pct": int(_lx_pct),
                    "y_pct": int(_ly_pct),
                    "scale": int(_logo_scale_pct),
                    "crop_zoom": int(_logo_crop_zoom),
                    "opacity": int(_logo_opacity_pct),
                }
                _lg_cfg_path.write_text(_lg_json.dumps(_save_payload, ensure_ascii=False, indent=2), encoding="utf-8")
                st.success("Đã lưu mặc định logo Gia Đình Su Đô! Mọi video sau sẽ tự áp dụng cấu hình này.")
        with _c_prev:
            _clean_lg_p = Path("studio_all_in_one/brand_logo_sudo_clean.png")
            try:
                from PIL import Image as _PILPrev, ImageDraw as _PILDrawPrev
                _fw, _fh = 270, 480
                _canvas = _PILPrev.new("RGBA", (_fw, _fh), (30, 35, 45, 255))
                _drw = _PILDrawPrev.Draw(_canvas)
                _drw.line([(_fw // 3, 0), (_fw // 3, _fh)], fill=(65, 75, 92, 255), width=1)
                _drw.line([(2 * _fw // 3, 0), (2 * _fw // 3, _fh)], fill=(65, 75, 92, 255), width=1)
                _drw.line([(0, _fh // 3), (_fw, _fh // 3)], fill=(65, 75, 92, 255), width=1)
                _drw.line([(0, 2 * _fh // 3), (_fw, 2 * _fh // 3)], fill=(65, 75, 92, 255), width=1)
                _drw.rectangle([10, 20, _fw - 10, _fh - 22], outline=(95, 115, 140, 255), width=1)
                if _clean_lg_p.exists() and "Tắt logo" not in str(_logo_pos_opt):
                    _im_p = _PILPrev.open(_clean_lg_p).convert("RGBA")
                    if int(_logo_crop_zoom) > 100:
                        _pw, _ph = _im_p.size
                        _cw = max(32, int(_pw * (100.0 / float(_logo_crop_zoom))))
                        _x0 = (_pw - _cw) // 2
                        _im_p = _im_p.crop((_x0, _x0, _x0 + _cw, _x0 + _cw)).resize((_pw, _ph), _PILPrev.LANCZOS)
                        _mk = _PILPrev.new("L", (_pw, _ph), 0)
                        _PILDrawPrev.Draw(_mk).ellipse((1, 1, _pw - 2, _ph - 2), fill=255)
                        _im_p.putalpha(_mk)
                    _lw = max(16, int(_fw * (float(_logo_scale_pct) / 100.0)))
                    _im_p = _im_p.resize((_lw, _lw), _PILPrev.LANCZOS)
                    if int(_logo_opacity_pct) < 100:
                        _r, _g, _b, _a = _im_p.split()
                        _a = _a.point(lambda p: int(p * (float(_logo_opacity_pct) / 100.0)))
                        _im_p = _PILPrev.merge("RGBA", (_r, _g, _b, _a))
                    if "Kéo tay" in str(_logo_pos_opt):
                        _px = int((_fw - _lw) * (float(_lx_pct) / 100.0))
                        _py = int((_fh - _lw) * (float(_ly_pct) / 100.0))
                    elif "Góc dưới bên trái" in str(_logo_pos_opt):
                        _px, _py = int(_fw * 0.035), int(_fh - _lw - _fh * 0.045)
                    elif "Góc trên bên phải" in str(_logo_pos_opt):
                        _px, _py = int(_fw - _lw - _fw * 0.035), int(_fh * 0.04)
                    elif "Góc trên bên trái" in str(_logo_pos_opt):
                        _px, _py = int(_fw * 0.035), int(_fh * 0.04)
                    else:
                        _px, _py = int(_fw - _lw - _fw * 0.035), int(_fh - _lw - _fh * 0.045)
                    _canvas.alpha_composite(_im_p, (max(0, min(_fw - _lw, _px)), max(0, min(_fh - _lw, _py))))
                st.image(_canvas, caption=f"Xem trước 9:16 (Size {_logo_scale_pct}% • Crop {_logo_crop_zoom}% • Mờ {_logo_opacity_pct}%)", use_container_width=False)
            except Exception:
                if _clean_lg_p.exists():
                    st.image(str(_clean_lg_p), width=110)
    if st.button("🎬 Dựng lại video (giữ nguyên sub đang hiện — không gọi AI viết lại)", use_container_width=True) or st.session_state.pop("rmx_trigger_aio_now", False):
        if not uploaded_videos:
            st.error("Vui lòng tải lên ít nhất 1 video gốc ở trên.")
        else:
            try:
                final_subs = [
                    (edited_subs[i].strip() or (default_subs[i].strip() if i < len(default_subs) else ""))
                    for i in range(num_segs)
                ]
                def _job_rebuild_keep_sub(_u_vids, _f_subs):
                    _td = Path(tempfile.mkdtemp(prefix="remix_build_"))
                    _vp = _save_uploaded_videos(_u_vids, _td, prefix="src")
                    if len(_vp) > 1 and gem_key:
                        _vp = ai_sort_video_clips_order(_vp, gem_key, product_hint=str(st.session_state.get('rmx_prod_brief_input', '')))
                    # _CONFIRMED_BGM_HOOK_V4_
                    _c_bgm = st.session_state.get('_confirmed_bgm_path') or st.session_state.get('_active_trimmed_bgm_path') or st.session_state.get('_selected_bgm_file_path') or ''
                    if _c_bgm and Path(str(_c_bgm)).exists():
                        for _bn in ('_preview_bgm_path', 'bgm_path', 'selected_bgm_path', 'bgm_file', 'music_path', 'audio_bg_path', 'chosen_bgm'):
                            if _bn in locals(): locals()[_bn] = str(_c_bgm)
                    # _FORCE_CONFIRMED_BGM_RENDER_
                    _bgm_pick_final = st.session_state.get('_confirmed_bgm_path') or st.session_state.get('_active_trimmed_bgm_path') or st.session_state.get('_selected_bgm_file_path') or ''
                    if _bgm_pick_final and Path(str(_bgm_pick_final)).exists():
                        st.session_state['_resolved_bgm_for_render'] = str(_bgm_pick_final)
                        for _k_bgm in ('_preview_bgm_path', 'bgm_path', 'selected_bgm_path', 'bgm_file', 'music_path', 'audio_bg_path', 'bgm_track'):
                            if _k_bgm in locals(): locals()[_k_bgm] = str(_bgm_pick_final)
                        for _k_vol in ('bgm_vol', 'bgm_volume', 'music_vol', 'music_volume', '_bgm_vol'):
                            if _k_vol in locals() and float(locals()[_k_vol] or 0.0) <= 0.001:
                                locals()[_k_vol] = 0.25
                    return _render_remix(_vp, _f_subs, _td)
                out_file = run_with_smooth_progress(
                    _job_rebuild_keep_sub,
                    uploaded_videos,
                    final_subs,
                    label="Đang dựng lại video theo sub & tùy biến hiện tại...",
                    est_sec=max(18.0, float(len(final_subs)) * 4.5),
                )
                st.session_state["remix_last_mp4"] = str(out_file)
                st.success("Đã dựng lại video thành công!")
            except Exception as e:
                st.error(f"Lỗi khi remix video: {e}")

last_mp4 = st.session_state.get("remix_last_mp4")
if last_mp4 and Path(last_mp4).exists():
    st.markdown("---")
    st.subheader("🎥 Video mới đã xuất")
    data_b = Path(last_mp4).read_bytes()
    # _SAVE_VIDEO_META_ONCE_
    try:
        if isinstance(data_b, (str, Path)) and st.session_state.get('_meta_saved_for') != str(data_b):
            from studio_all_in_one.shopee_video_scheduler import save_video_metadata as _sv_meta
            _m_title = str(st.session_state.get('rmx_hook_title') or st.session_state.get('rmx_hook_title') or st.session_state.get('fb7_hook_title') or '').strip()
            _m_cap = str(st.session_state.get('rmx_caption') or st.session_state.get('rmx_post_caption') or st.session_state.get('rmx_caption') or st.session_state.get('fb7_caption') or '').strip()
            _m_prod = str(st.session_state.get('rmx_product_name') or st.session_state.get('rmx_prod_name') or st.session_state.get('rmx_product_name') or st.session_state.get('fb7_product_name') or '').strip()
            _sv_meta(data_b, title=_m_title, caption=_m_cap, product_ref=_m_prod, source_tab='Tab 6: Remix Video AI')
            st.session_state['_meta_saved_for'] = str(data_b)
    except Exception: pass
    st.download_button(
        "⬇️ Tải video mới (.mp4)",
        data=data_b,
        file_name=Path(last_mp4).name,
        mime="video/mp4",
        use_container_width=True,
    )

# _VOICE_CLONE_AND_VOL_SINGLE_UI_
try:
    from studio_all_in_one.voice_cloner_studio import (
        EXTENDED_VI_VOICES as _EXT_VOICES,
        save_user_voice_sample as _save_v_sample,
        get_saved_voice_sample as _get_v_sample,
        synthesize_with_cloned_or_preset_voice as _synth_v_preview,
    )
    with st.expander("🎙️ Kho Giọng Đọc AI Mới & Nhân Bản Giọng Của Bạn (Voice Clone)", expanded=False):
        _vc_c1, _vc_c2 = st.columns([1.35, 1])
        with _vc_c1:
            _v_labels = [v["label"] for v in _EXT_VOICES]
            _picked_v_label = st.selectbox("Chọn phong cách giọng đọc Sub", _v_labels, index=1, key="rmx_ext_voice_style_sel")
            _picked_v_cfg = next((v for v in _EXT_VOICES if v["label"] == _picked_v_label), _EXT_VOICES[1])
            st.session_state["_active_ext_voice_cfg"] = _picked_v_cfg
        with _vc_c2:
            _tts_sub_vol = st.slider("🔊 Âm lượng giọng đọc Sub (TTS)", 0.5, 2.5, 1.35, step=0.05, key="rmx_tts_voice_vol_unique")
            st.session_state["_active_tts_voice_vol"] = float(_tts_sub_vol)

        _pv_col1, _pv_col2 = st.columns([1.2, 1.3])
        with _pv_col1:
            _sample_phrase = st.text_input(
                "Câu đọc thử nghiệm",
                value="Xin chào cả nhà, hôm nay mình review một món đồ siêu tiện lợi mà giá lại cực kỳ hời nhé!",
                key="rmx_voice_preview_text",
            )
        with _pv_col2:
            st.write("")
            if st.button("🔊 Nghe thử giọng đang chọn", key="rmx_btn_preview_voice", use_container_width=True):
                with st.spinner("Đang tạo âm thanh nghe thử..."):
                    _prev_mp3 = "studio_all_in_one/custom_voice_sample/preview_rmx.mp3"
                    _out_prev = _synth_v_preview(_sample_phrase, _prev_mp3, _picked_v_cfg)
                    if Path(_out_prev).exists() and Path(_out_prev).stat().st_size > 500:
                        st.session_state["rmx_last_voice_preview_file"] = str(_out_prev)
                    else:
                        st.warning("Chưa tạo được file nghe thử, kiểm tra lại kết nối hoặc mẫu giọng.")

        _last_prev_f = st.session_state.get("rmx_last_voice_preview_file", "")
        if _last_prev_f and Path(_last_prev_f).exists():
            st.audio(_last_prev_f, format="audio/mp3")

        st.markdown("**🧬 Tự học & đọc theo giọng mẫu của bạn (5–30 giây giọng nói rõ, ít tạp âm):**")
        _up_v_sample = st.file_uploader("Tải lên file thu âm giọng mẫu của bạn (.wav, .mp3, .m4a)", type=["wav", "mp3", "m4a", "ogg"], key="rmx_voice_clone_uploader")
        if _up_v_sample is not None:
            _saved_ref = _save_v_sample(_up_v_sample.getvalue(), _up_v_sample.name)
            st.success(f"Đã học và lưu giọng mẫu của bạn tại `{_saved_ref}`! Chọn mục đầu tiên **🎙️ Giọng nhân bản của tôi** ở trên rồi bấm **🔊 Nghe thử giọng đang chọn**.")
        _cur_ref = _get_v_sample()
        if _cur_ref:
            st.caption("✅ Đang lưu sẵn mẫu giọng gốc của bạn:")
            st.audio(str(_cur_ref))
except Exception:
    pass


# _RMX6_PREVIEW_AND_SAVE_TO_TAB8_
try:
    import shutil as _rmx6_sh
    _rmx6_cands = []
    import tempfile as _tf_scan
    _scan_roots = ["output", "outputs", "shared_videos", "studio_all_in_one/output", _tf_scan.gettempdir()]
    for _d_name in _scan_roots:
        _dp = Path(_d_name)
        if _dp.exists():
            _rmx6_cands.extend([p for p in _dp.rglob("*.mp4") if p.is_file() and p.stat().st_size > 20_000 and "_tmp" not in p.name.lower()])
    _ss_vid6 = st.session_state.get("rmx6_last_rendered_mp4") or st.session_state.get("last_rendered_video") or st.session_state.get("final_video_path")
    if _ss_vid6 and Path(str(_ss_vid6)).exists():
        _latest_rmx6_mp4 = Path(str(_ss_vid6))
    elif _rmx6_cands:
        _rmx6_cands.sort(key=lambda x: x.stat().st_mtime, reverse=True)
        _latest_rmx6_mp4 = _rmx6_cands[0]
    else:
        _latest_rmx6_mp4 = None

    if _latest_rmx6_mp4 and _latest_rmx6_mp4.exists():
        try:
            Path("output").mkdir(parents=True, exist_ok=True)
            _auto_out = Path("output") / _latest_rmx6_mp4.name
            if _latest_rmx6_mp4.resolve() != _auto_out.resolve() and not _auto_out.exists():
                import shutil as _sh_auto
                _sh_auto.copy2(str(_latest_rmx6_mp4), str(_auto_out))
            _gl_list = list(st.session_state.get("_global_latest_rendered_videos") or [])
            for _cand_p in [str(_auto_out.resolve()), str(_latest_rmx6_mp4.resolve())]:
                if Path(_cand_p).exists() and _cand_p not in _gl_list:
                    _gl_list.insert(0, _cand_p)
            st.session_state["_global_latest_rendered_videos"] = _gl_list[:30]
        except Exception:
            pass
    if _latest_rmx6_mp4 and _latest_rmx6_mp4.exists():
        _stamped_flag = f"_sudo_stamped_{_latest_rmx6_mp4.name}_{_latest_rmx6_mp4.stat().st_mtime_ns}"
        if not st.session_state.get(_stamped_flag):
            try:
                from studio_all_in_one.video_remix_aio import apply_sudo_logo_ffmpeg as _apply_lg
                _apply_lg(str(_latest_rmx6_mp4))
                st.session_state[_stamped_flag] = True
            except Exception:
                pass
    if _latest_rmx6_mp4 and _latest_rmx6_mp4.exists():
        st.divider()
        st.subheader("🎬 Xem trước video thành quả (Tab 6 Remix AI)")
        _c_v6, _c_act6 = st.columns([1.15, 1])
        with _c_v6:
            st.video(str(_latest_rmx6_mp4))
        with _c_act6:
            st.caption(f"File hiện tại: `{_latest_rmx6_mp4.name}` ({_latest_rmx6_mp4.stat().st_size / (1024*1024):.1f} MB)")
            if st.button("💾 Lưu thành quả & Đẩy lên GitHub (Tải về ĐT / Tab 8)", key="rmx6_btn_save_to_tab8", type="primary", use_container_width=True):
                _out_shared6 = Path("output")
                _out_shared6.mkdir(parents=True, exist_ok=True)
                _dest_mp46 = _out_shared6 / _latest_rmx6_mp4.name
                if _latest_rmx6_mp4.resolve() != _dest_mp46.resolve():
                    _rmx6_sh.copy2(str(_latest_rmx6_mp4), str(_dest_mp46))
                try:
                    from studio_all_in_one.shopee_video_scheduler import save_video_metadata as _sv_m6
                    _t6 = str(st.session_state.get("rmx_hook_title") or st.session_state.get("fb7_hook_title") or _dest_mp46.stem).strip()
                    _c6 = str(st.session_state.get("rmx_caption") or st.session_state.get("rmx_post_caption") or st.session_state.get("fb7_caption") or "").strip()
                    _p6_ref = str(st.session_state.get("rmx_product_name") or st.session_state.get("rmx_prod_name") or st.session_state.get("fb7_product_name") or "").strip()
                    _sv_m6(str(_dest_mp46), title=_t6, caption=_c6, product_ref=_p6_ref, source_tab="views/1_Remix_Video_AI.py")
                except Exception:
                    pass
                st.session_state["rmx6_last_rendered_mp4"] = str(_dest_mp46)
                try:
                    from studio_all_in_one.gsheet_webhook_sync import append_video_row_to_gsheet as _gs_append
                    _gs_append(video_file=str(_dest_mp46), title=_t6, caption=_c6, product_ref=_p6_ref, status="Đã xuất (Tab 6 Remix AI)")
                except Exception:
                    pass
                with st.spinner("Đang đồng bộ video thành quả lên GitHub..."):
                    from studio_all_in_one.github_video_sync import push_video_to_github as _push_gh_vid6
                    _ok_gh6, _msg_gh6, _raw_gh_url6 = _push_gh_vid6(str(_dest_mp46))
                if _ok_gh6:
                    st.success(f"{_msg_gh6} Đã sẵn sàng ở Tab 8 và tải trên điện thoại!")
                    if _raw_gh_url6:
                        st.session_state["rmx6_last_gh_raw_url"] = _raw_gh_url6
                else:
                    st.warning(f"Đã lưu cục bộ sang Tab 8 (`{_dest_mp46}`). {_msg_gh6}")

            if st.session_state.get("rmx6_last_gh_raw_url"):
                st.text_input("🔗 Link tải trực tiếp trên điện thoại (GitHub Raw):", value=st.session_state["rmx6_last_gh_raw_url"], key="rmx6_gh_url_box")

            with open(_latest_rmx6_mp4, "rb") as _f_dl6:
                st.download_button(
                    "⬇️ Tải video MP4 về máy",
                    data=_f_dl6.read(),
                    file_name=_latest_rmx6_mp4.name,
                    mime="video/mp4",
                    key="rmx6_dl_rendered_mp4",
                    use_container_width=True,
                )
except Exception:
    pass

# _MANUAL_TAB_GDRIVE_PUSH_
pass  # [Da chuyen giao dien Google Drive sang Tab 9]

# === TAB6_BG_GDRIVE_TRIGGER_START ===
try:
    from studio_all_in_one.gdrive_sync import scan_and_enqueue_recent_tab_video as _bg_scan_tab6
    _bg_scan_tab6("tab6", only_recent_sec=900)
except Exception:
    pass
st.caption("⚡ Video mới xuất sẽ tự động đồng bộ ngầm lên Google Drive — xem lại video thành quả & quản lý Drive tại **Tab 5 (Admin Cấu Hình)**.")
# === TAB6_BG_GDRIVE_TRIGGER_END ===

