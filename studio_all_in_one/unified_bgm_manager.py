from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg"}

BGM_DIRS: list[Path] = [
    PROJECT_ROOT / "assets" / "bgm_drops",
    PROJECT_ROOT / "studio_all_in_one" / "bgm",
    PROJECT_ROOT / "bgm",
    PROJECT_ROOT / "assets" / "music",
]

TRIM_CACHE_DIR = PROJECT_ROOT / "data" / "bgm_trimmed_cache"


def _rel_dir_label(p: Path) -> str:
    try:
        return p.parent.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
    except Exception:
        return str(p.parent)


def _rel_file_posix(p: Path) -> str:
    try:
        return p.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
    except Exception:
        return str(p)


def list_all_unified_bgms(min_bytes: int = 8000) -> list[Path]:
    """Quet dong bo TAT CA thu muc nhac nen trong he thong (Tab 6, Tab 7 va cac tab khac dung chung 1 kho)."""
    out: list[Path] = []
    seen_resolved: set[str] = set()
    for d in BGM_DIRS:
        if not d.exists() or not d.is_dir():
            continue
        files = sorted(
            [f for f in d.iterdir() if f.is_file() and f.suffix.lower() in AUDIO_EXTS],
            key=lambda x: x.name.lower(),
        )
        for f in files:
            try:
                if f.stat().st_size < min_bytes:
                    continue
                rk = str(f.resolve()).lower()
                if rk in seen_resolved:
                    continue
                seen_resolved.add(rk)
                out.append(f)
            except Exception:
                continue
    return out


def _cleanup_deleted_refs(deleted_names_lower: set[str]) -> None:
    """Go ten bai nhac da xoa khoi file cau hinh mac dinh & session_state de khong bao loi thieu file."""
    cfg_json = PROJECT_ROOT / "presets" / "default_bgm_config.json"
    if cfg_json.exists():
        try:
            jd = json.loads(cfg_json.read_text(encoding="utf-8-sig"))
            changed = False
            if isinstance(jd, dict):
                for k, v in list(jd.items()):
                    if isinstance(v, str) and Path(v).name.lower() in deleted_names_lower:
                        jd[k] = ""
                        changed = True
            if changed:
                cfg_json.write_text(json.dumps(jd, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    try:
        import streamlit as st
        for sk in list(st.session_state.keys()):
            val = st.session_state.get(sk)
            if isinstance(val, str) and val.strip():
                bn = Path(val).name.lower()
                if bn in deleted_names_lower or val.strip().lower() in deleted_names_lower:
                    st.session_state.pop(sk, None)
        try:
            st.cache_data.clear()
        except Exception:
            pass
    except Exception:
        pass


def delete_bgm_everywhere(
    paths_to_delete: list[str | Path],
    delete_same_name_across_all_dirs: bool = True,
) -> dict[str, Any]:
    """
    Xoa vinh vien danh sach bai nhac o TAT CA thu muc nhac nen + ban sao trung ten + cache cat nhac.
    """
    targets: dict[str, Path] = {}
    target_names_lower: set[str] = set()

    for raw_p in paths_to_delete or []:
        p = Path(str(raw_p))
        target_names_lower.add(p.name.lower())
        if p.exists() and p.is_file():
            targets[str(p.resolve()).lower()] = p

    # Quet toan bo cac thu muc nhac de xoa luon ban sao cung ten o thu muc khac
    if delete_same_name_across_all_dirs and target_names_lower:
        for d in BGM_DIRS:
            if not d.exists() or not d.is_dir():
                continue
            for f in d.iterdir():
                if f.is_file() and f.name.lower() in target_names_lower:
                    targets[str(f.resolve()).lower()] = f

    deleted_rel: list[str] = []
    deleted_names: set[str] = set()
    errors: list[str] = []

    for f in targets.values():
        rel_p = _rel_file_posix(f)
        try:
            f.unlink(missing_ok=True)
            deleted_rel.append(rel_p)
            deleted_names.add(f.name.lower())
        except Exception as e:
            errors.append(f"{rel_p}: {e}")

    # Don cache nhac da crop de khong con luu ban cu
    if deleted_rel and TRIM_CACHE_DIR.exists():
        for cf in TRIM_CACHE_DIR.iterdir():
            if cf.is_file() and cf.suffix.lower() in AUDIO_EXTS:
                try:
                    cf.unlink(missing_ok=True)
                except Exception:
                    pass

    if deleted_names:
        _cleanup_deleted_refs(deleted_names)

    return {
        "deleted_count": len(deleted_rel),
        "deleted_rel_paths": sorted(set(deleted_rel)),
        "errors": errors,
    }


def sync_bgm_deletions_to_github(deleted_rel_paths: list[str]) -> tuple[bool, str]:
    """Dong bo xoa dung cac file nhac vua xoa len GitHub (khong cham vao cac file khac)."""
    if not (PROJECT_ROOT / ".git").exists():
        return False, "Môi trường hiện tại không có thư mục .git cục bộ (bỏ qua bước git push)."
    if not deleted_rel_paths:
        return True, "Không có file nào cần đồng bộ GitHub."
    try:
        # Chi stage dung cac file vua xoa bang git rm --cached --ignore-unmatch (theo tung cum 40 file)
        for i in range(0, len(deleted_rel_paths), 40):
            chunk = deleted_rel_paths[i : i + 40]
            subprocess.run(
                ["git", "rm", "-f", "--ignore-unmatch", "--"] + chunk,
                cwd=str(PROJECT_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
        st_chk = subprocess.run(
            ["git", "diff", "--cached", "--name-only"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        staged = [ln.strip() for ln in (st_chk.stdout or "").splitlines() if ln.strip()]
        if not staged:
            return True, "Các bài vừa xóa chỉ nằm trên máy tính (chưa có trên GitHub), đã xóa sạch 100% trên máy."

        c_res = subprocess.run(
            ["git", "commit", "-m", f"Delete {len(staged)} unwanted BGM tracks across all folders"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        if c_res.returncode != 0:
            return False, f"Lỗi git commit: {(c_res.stderr or c_res.stdout).strip()[:220]}"

        br_res = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        branch = (br_res.stdout or "main").strip() or "main"
        p_res = subprocess.run(
            ["git", "push", "origin", branch],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        if p_res.returncode != 0:
            return False, f"Đã xóa trên máy & commit cục bộ, nhưng git push báo lỗi: {(p_res.stderr or p_res.stdout).strip()[:240]}"
        return True, f"Đã đồng bộ xóa {len(staged)} bài lên GitHub (origin/{branch})!"
    except Exception as e:
        return False, f"Lỗi đồng bộ GitHub: {e}"


def render_global_bgm_manager_ui(key_prefix: str = "t6_bgm_mgr", expanded: bool = True) -> None:
    """Bang hien thi & tich chon xoa nhac nen dong bo toan he thong ngay trong Tab 6."""
    import streamlit as st

    all_files = list_all_unified_bgms()
    dir_counts: dict[str, int] = {}
    for f in all_files:
        dl = _rel_dir_label(f)
        dir_counts[dl] = dir_counts.get(dl, 0) + 1
    summary_txt = " | ".join(f"`{k}`: {v} bài" for k, v in dir_counts.items()) or "Kho nhạc đang trống"

    with st.expander(
        f"🗑️ Quản lý & Xóa nhạc nền đồng bộ toàn hệ thống ({len(all_files)} bài — Xóa là mất ở TẤT CẢ các Tab)",
        expanded=expanded,
    ):
        flash = st.session_state.pop(f"{key_prefix}_flash", None)
        if flash:
            lvl, msg = flash
            if lvl == "ok":
                st.success(msg)
            elif lvl == "warn":
                st.warning(msg)
            else:
                st.error(msg)

        st.caption(f"📂 Kho nhạc hợp nhất (Tab 6, Tab 7 & toàn bộ app dùng chung): {summary_txt}")
        if not all_files:
            st.info("Hiện không có bài nhạc nào trong các thư mục kho nhạc.")
            return

        ver_k = f"{key_prefix}_ver"
        chk_k = f"{key_prefix}_def_chk"
        if ver_k not in st.session_state:
            st.session_state[ver_k] = 0
        if chk_k not in st.session_state:
            st.session_state[chk_k] = False

        c1, c2, c3, c4 = st.columns([2.2, 1.5, 1.0, 1.0])
        kw = c1.text_input(
            "🔍 Tìm tên bài nhạc",
            value="",
            placeholder="Nhập từ khóa (VD: drop_01, tet, remix, cinematic...)",
            key=f"{key_prefix}_kw",
        ).strip().lower()
        folder_opts = ["Tất cả thư mục"] + sorted(dir_counts.keys())
        f_pick = c2.selectbox("📂 Lọc thư mục", options=folder_opts, key=f"{key_prefix}_fdir")
        c3.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        if c3.button("☑️ Tích đang lọc", use_container_width=True, key=f"{key_prefix}_sel_all"):
            st.session_state[chk_k] = True
            st.session_state[ver_k] = int(st.session_state[ver_k]) + 1
            st.rerun()
        c4.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        if c4.button("⬜ Bỏ tích hết", use_container_width=True, key=f"{key_prefix}_clr_all"):
            st.session_state[chk_k] = False
            st.session_state[ver_k] = int(st.session_state[ver_k]) + 1
            st.rerun()

        filtered: list[Path] = []
        for f in all_files:
            dl = _rel_dir_label(f)
            if f_pick != "Tất cả thư mục" and dl != f_pick:
                continue
            if kw and kw not in f.name.lower() and kw not in dl.lower():
                continue
            filtered.append(f)

        if not filtered:
            st.warning("Không tìm thấy bài nhạc nào khớp bộ lọc.")
            return

        # Nghe thu nhanh 1 bai truoc khi tich xoa
        pv_c1, pv_c2 = st.columns([2.3, 1.7])
        pv_map = {f"[{_rel_dir_label(f)}] {f.name}": f for f in filtered}
        pv_pick = pv_c1.selectbox(
            f"🎧 Nghe thử trước khi xóa ({len(filtered)} bài đang hiện)",
            options=["-- Chọn bài để nghe thử --"] + list(pv_map.keys()),
            key=f"{key_prefix}_preview_pick",
        )
        with pv_c2:
            if pv_pick != "-- Chọn bài để nghe thử --" and pv_pick in pv_map:
                pf = pv_map[pv_pick]
                try:
                    ext = pf.suffix.lower().lstrip(".")
                    mime_t = "audio/mp3" if ext == "mp3" else f"audio/{ext}"
                    st.markdown("<div style='height:22px'></div>", unsafe_allow_html=True)
                    st.audio(pf.read_bytes(), format=mime_t)
                except Exception as e:
                    st.warning(f"Không phát được file này: {e}")

        def_chk = bool(st.session_state[chk_k])
        rows = [
            {
                "Xóa": def_chk,
                "Tên bài hát": f.name,
                "Thư mục": _rel_dir_label(f),
                "MB": round(f.stat().st_size / 1048576.0, 2),
                "_path": str(f),
            }
            for f in filtered
        ]

        edited = st.data_editor(
            rows,
            column_order=("Xóa", "Tên bài hát", "Thư mục", "MB"),
            column_config={
                "Xóa": st.column_config.CheckboxColumn("Xóa", width="small"),
                "Tên bài hát": st.column_config.TextColumn("Tên bài hát", disabled=True, width="large"),
                "Thư mục": st.column_config.TextColumn("Thư mục", disabled=True, width="medium"),
                "MB": st.column_config.NumberColumn("MB", format="%.2f", disabled=True, width="small"),
            },
            hide_index=True,
            use_container_width=True,
            height=380,
            key=f"{key_prefix}_tbl_{st.session_state[ver_k]}",
        )

        selected_paths = [str(r["_path"]) for r in edited if r.get("Xóa")]

        has_git = (PROJECT_ROOT / ".git").exists()
        act_c1, act_c2 = st.columns([1.8, 2.2])
        auto_git = act_c1.checkbox(
            "☁️ Xóa luôn trên GitHub (đồng bộ Web/Cloud)",
            value=has_git,
            disabled=not has_git,
            key=f"{key_prefix}_auto_git",
        )
        del_label = (
            f"🗑️ XÓA VĨNH VIỄN {len(selected_paths)} bài đã chọn (Xóa ở TẤT CẢ mọi nơi)"
            if selected_paths
            else "🗑️ Tích chọn ít nhất 1 bài ở bảng trên để xóa"
        )
        if act_c2.button(
            del_label,
            type="primary",
            disabled=(len(selected_paths) == 0),
            use_container_width=True,
            key=f"{key_prefix}_btn_del",
        ):
            res = delete_bgm_everywhere(selected_paths, delete_same_name_across_all_dirs=True)
            msg = f"✅ Đã xóa vĩnh viễn {res['deleted_count']} file nhạc trên toàn bộ hệ thống (cả bản trùng tên & cache)."
            lvl = "ok"
            if res["errors"]:
                lvl = "warn"
                msg += f" Một số file lỗi: {'; '.join(res['errors'][:3])}"
            if auto_git and res["deleted_rel_paths"]:
                ok_g, g_msg = sync_bgm_deletions_to_github(res["deleted_rel_paths"])
                msg += f" | ☁️ {g_msg}"
                if not ok_g:
                    lvl = "warn"
            st.session_state[f"{key_prefix}_flash"] = (lvl, msg)
            st.session_state[chk_k] = False
            st.session_state[ver_k] = int(st.session_state[ver_k]) + 1
            st.rerun()
