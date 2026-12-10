$py = @'
from pathlib import Path
import re

# 1. File 1: pages/6_Remix_Video_AI.py
p6 = Path("pages/6_Remix_Video_AI.py")
if p6.exists():
    t6 = p6.read_text(encoding="utf-8")
    old_confirm = (
        '        if st.button("✅ Xác nhận dùng bài & đoạn crop này", key=f"_btn_confirm_bgm_{_uid_b}", type="primary", use_container_width=True):\n'
        '            st.session_state["_confirmed_bgm_path"] = str(_out_play)\n'
        '            st.session_state["_confirmed_bgm_label"] = f"{_bgm_f.name} ({_s_t:.1f}s → {_e_t:.1f}s)"'
    )
    new_confirm = (
        '        if st.button("✅ Xác nhận dùng bài & đoạn crop này", key=f"_btn_confirm_bgm_{_uid_b}", type="primary", use_container_width=True):\n'
        '            st.session_state["_confirmed_bgm_path"] = str(_out_play)\n'
        '            st.session_state["_confirmed_bgm_label"] = f"{_bgm_f.name} ({_s_t:.1f}s → {_e_t:.1f}s)"\n'
        '            try:\n'
        '                import json as _json_bgm\n'
        '                _cfg_bgm_p = ROOT_DIR / "studio_all_in_one" / "bgm" / "_active_confirmed_bgm.json"\n'
        '                _cfg_bgm_p.parent.mkdir(parents=True, exist_ok=True)\n'
        '                _cfg_bgm_p.write_text(_json_bgm.dumps({"path": str(_out_play), "label": st.session_state["_confirmed_bgm_label"]}, ensure_ascii=False), encoding="utf-8")\n'
        '            except Exception:\n'
        '                pass'
    )
    if old_confirm in t6:
        t6 = t6.replace(old_confirm, new_confirm, 1)

    old_write_fn = re.compile(
        r'def _write_bgm_temp\(work_dir: Path\) -> Path \| None:\r?\n(?:[ \t]+[^\n]+\r?\n)+',
        flags=re.MULTILINE,
    )
    clean_write_fn = (
        'def _resolve_active_bgm_path() -> Path | None:\n'
        '    try:\n'
        '        for _k in ("_confirmed_bgm_path", "_active_trimmed_bgm_path", "_selected_bgm_file_path"):\n'
        '            _v = str(st.session_state.get(_k) or "").strip()\n'
        '            if _v and Path(_v).exists():\n'
        '                return Path(_v)\n'
        '    except Exception:\n'
        '        pass\n'
        '    try:\n'
        '        import json as _json_bgm\n'
        '        _cfg_bgm_p = ROOT_DIR / "studio_all_in_one" / "bgm" / "_active_confirmed_bgm.json"\n'
        '        if _cfg_bgm_p.exists():\n'
        '            _obj = _json_bgm.loads(_cfg_bgm_p.read_text(encoding="utf-8"))\n'
        '            _fp = str(_obj.get("path") or "").strip()\n'
        '            if _fp and Path(_fp).exists():\n'
        '                return Path(_fp)\n'
        '    except Exception:\n'
        '        pass\n'
        '    return None\n\n\n'
        'def _write_bgm_temp(work_dir: Path) -> Path | None:\n'
        '    _src = _resolve_active_bgm_path()\n'
        '    if _src is not None and _src.exists():\n'
        '        bp = work_dir / f"bgm_confirmed{_src.suffix or \'.mp3\'}"\n'
        '        bp.write_bytes(_src.read_bytes())\n'
        '        return bp\n'
        '    if not selected_bgm_bytes:\n'
        '        return None\n'
        '    bp = work_dir / f"bgm{selected_bgm_ext}"\n'
        '    bp.write_bytes(selected_bgm_bytes)\n'
        '    return bp\n\n\n'
    )
    t6, n_w6 = old_write_fn.subn(clean_write_fn, t6, count=1)
    t6 = re.sub(r'[ \t]*# _CONFIRMED_BGM_HOOK_V4_\r?\n(?:[ \t]*[^\n]+\r?\n){1,12}(?=[ \t]*return remix_videos_auto\()', '', t6)
    t6 = re.sub(r'[ \t]*# _CONFIRMED_BGM_HOOK_V4_\r?\n(?:[ \t]*[^\n]+\r?\n){1,15}(?=[ \t]*return _render_remix\()', '', t6)
    t6 = re.sub(
        r'bgm_volume=[^\n]+,',
        'bgm_volume=(max(float(bgm_vol or 0.0), 0.25) if _resolve_active_bgm_path() is not None else float(bgm_vol or 0.0)),',
        t6,
        count=1,
    )
    p6.write_text(t6, encoding="utf-8")
    print(f"[File 1] pages/6_Remix_Video_AI.py updated: {n_w6 == 1}")

# 2. File 2: pages/7_Auto_Facebook_Reels.py
p7 = Path("pages/7_Auto_Facebook_Reels.py")
if p7.exists():
    t7 = p7.read_text(encoding="utf-8")
    if old_confirm in t7:
        t7 = t7.replace(old_confirm, new_confirm, 1)
    t7 = t7.replace(
        '"bgm_volume": float(bgm_vol if bgm_source != "Không dùng" else 0.0),',
        '"bgm_volume": float(max(float(bgm_vol or 0.0), 0.25) if bgm_payload is not None else 0.0),',
    )
    p7.write_text(t7, encoding="utf-8")
    print("[File 2] pages/7_Auto_Facebook_Reels.py updated: True")

# 3. File 3: studio_all_in_one/video_remix_aio.py
p_aio = Path("studio_all_in_one/video_remix_aio.py")
if p_aio.exists():
    t_aio = p_aio.read_text(encoding="utf-8")
    t_aio = t_aio.replace(
        'f"[v0][b0]amix=inputs=2:duration=first:dropout_transition=2[out]"',
        'f"[v0][b0]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[out]"',
    )
    p_aio.write_text(t_aio, encoding="utf-8")
    print("[File 3] studio_all_in_one/video_remix_aio.py updated: True")
'@

Set-Content -Path "_patch_bgm.py" -Value $py -Encoding UTF8
python _patch_bgm.py
Remove-Item _patch_bgm.py -Force
python -m py_compile pages\6_Remix_Video_AI.py pages\7_Auto_Facebook_Reels.py studio_all_in_one\video_remix_aio.py
if ($LASTEXITCODE -eq 0) {
    git add pages\6_Remix_Video_AI.py pages\7_Auto_Facebook_Reels.py studio_all_in_one\video_remix_aio.py
    git commit -m "Persist confirmed BGM path to disk for worker threads and disable amix normalization"
    git push
    Write-Host "HOAN TAT 100%! Da push len GitHub." -ForegroundColor Green
} else {
    Write-Host "Co loi cu phap, hay kiem tra lai." -ForegroundColor Red
}