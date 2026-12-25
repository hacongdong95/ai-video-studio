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
    """Xoa vinh vien danh sach bai nhac o TAT CA thu muc nhac nen + ban sao trung ten + cache cat nhac."""
    targets: dict[str, Path] = {}
    target_names_lower: set[str] = set()

    for raw_p in paths_to_delete or []:
        p = Path(str(raw_p))
        target_names_lower.add(p.name.lower())
        if p.exists() and p.is_file():
            targets[str(p.resolve()).lower()] = p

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
    """Dong bo xoa dung cac file nhac vua xoa len GitHub (1 lan duy nhat cho ca loat)."""
    if not (PROJECT_ROOT / ".git").exists():
        return False, "Môi trường hiện tại không có thư mục .git cục bộ (bỏ qua bước git push)."
    if not deleted_rel_paths:
        return True, "Không có file nào cần đồng bộ GitHub."
    try:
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
    """Bang nghe thu + tich chon nhieu bai + xoa 1 lan dong bo toan he thong (khong load lai trang khi nghe/tich)."""
    import streamlit as st

    frag_decorator = getattr(st, "fragment", lambda fn: fn)

    def _rerun_frag() -> None:
        try:
            st.rerun(scope="fragment")
        except TypeError:
            st.rerun()

    def _execute_batch_delete(paths_to_del: list[str], do_git_sync: bool) -> None:
        sel_k = f"{key_prefix}_sel_set"
        ms_ver_k = f"{key_prefix}_ms_ver"
        tbl_ver_k = f"{key_prefix}_tbl_ver"
        pv_ver_k = f"{key_prefix}_pv_ver"
        res = delete_bgm_everywhere(paths_to_del, delete_same_name_across_all_dirs=True)
        msg = f"✅ Đã xóa vĩnh viễn {res['deleted_count']} bài nhạc trên toàn bộ hệ thống (cả bản trùng tên & cache)."
        lvl = "ok"
        if res["errors"]:
            lvl = "warn"
            msg += f" Một số file lỗi: {'; '.join(res['errors'][:3])}"
        if do_git_sync and res["deleted_rel_paths"]:
            ok_g, g_msg = sync_bgm_deletions_to_github(res["deleted_rel_paths"])
            msg += f" | ☁️ {g_msg}"
            if not ok_g:
                lvl = "warn"
        st.session_state[f"{key_prefix}_flash"] = (lvl, msg)
        st.session_state[sel_k] = set()
        st.session_state[ms_ver_k] = int(st.session_state.get(ms_ver_k, 0)) + 1
        st.session_state[tbl_ver_k] = int(st.session_state.get(tbl_ver_k, 0)) + 1
        st.session_state[pv_ver_k] = int(st.session_state.get(pv_ver_k, 0)) + 1
        st.rerun()

    @frag_decorator
    def _render_body() -> None:
        all_files = list_all_unified_bgms()
        dir_counts: dict[str, int] = {}
        for f in all_files:
            dl = _rel_dir_label(f)
            dir_counts[dl] = dir_counts.get(dl, 0) + 1
        summary_txt = " | ".join(f"`{k}`: {v} bài" for k, v in dir_counts.items()) or "Kho nhạc đang trống"

        sel_k = f"{key_prefix}_sel_set"
        ms_ver_k = f"{key_prefix}_ms_ver"
        tbl_ver_k = f"{key_prefix}_tbl_ver"
        pv_ver_k = f"{key_prefix}_pv_ver"
        pv_path_k = f"{key_prefix}_pv_path"

        all_path_set = {str(f) for f in all_files}
        if sel_k not in st.session_state or not isinstance(st.session_state[sel_k], set):
            st.session_state[sel_k] = set()
        else:
            st.session_state[sel_k] = {p for p in st.session_state[sel_k] if p in all_path_set}

        for vk in (ms_ver_k, tbl_ver_k, pv_ver_k):
            if vk not in st.session_state:
                st.session_state[vk] = 0

        sel_set: set[str] = st.session_state[sel_k]
        badge = f" — Đang chọn xóa: {len(sel_set)} bài" if sel_set else ""

        with st.expander(
            f"🗑️ Quản lý, Nghe thử & Xóa nhiều nhạc nền cùng lúc ({len(all_files)} bài{badge})",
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

            # 1) Bo loc nhanh
            c1, c2, c3, c4 = st.columns([2.2, 1.5, 1.0, 1.0])
            kw = c1.text_input(
                "🔍 Tìm tên bài nhạc",
                value="",
                placeholder="Nhập từ khóa (VD: drop_01, tet, remix, cinematic...)",
                key=f"{key_prefix}_kw",
            ).strip().lower()
            folder_opts = ["Tất cả thư mục"] + sorted(dir_counts.keys())
            f_pick = c2.selectbox("📂 Lọc thư mục", options=folder_opts, key=f"{key_prefix}_fdir")

            filtered: list[Path] = []
            for f in all_files:
                dl = _rel_dir_label(f)
                if f_pick != "Tất cả thư mục" and dl != f_pick:
                    continue
                if kw and kw not in f.name.lower() and kw not in dl.lower():
                    continue
                filtered.append(f)

            c3.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
            if c3.button("☑️ Chọn hết đang lọc", use_container_width=True, key=f"{key_prefix}_sel_all"):
                st.session_state[sel_k] = sel_set | {str(f) for f in filtered}
                st.session_state[ms_ver_k] += 1
                st.session_state[tbl_ver_k] += 1
                _rerun_frag()

            c4.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
            if c4.button("⬜ Bỏ chọn tất cả", use_container_width=True, key=f"{key_prefix}_clr_all"):
                st.session_state[sel_k] = set()
                st.session_state[ms_ver_k] += 1
                st.session_state[tbl_ver_k] += 1
                _rerun_frag()

            if not filtered:
                st.warning("Không tìm thấy bài nhạc nào khớp bộ lọc.")
                return

            # 2) KHU VUC NGHE THU NHANH + TICH CHON NHIEU BAI KHONG LOAD LAI TRANG
            st.markdown("##### 🎧 Nghe thử & Đánh dấu nhiều bài cần xóa (xong hết mới bấm Xóa 1 lần)")
            filtered_paths = [str(f) for f in filtered]
            pv_labels = [
                f"{'🗑️ ' if str(f) in sel_set else ''}[{_rel_dir_label(f)}] {f.name}"
                for f in filtered
            ]
            saved_pv_path = str(st.session_state.get(pv_path_k) or "")
            cur_idx = filtered_paths.index(saved_pv_path) if saved_pv_path in filtered_paths else 0

            nav_c1, nav_c2, nav_c3 = st.columns([3.2, 0.9, 0.9])
            picked_lbl = nav_c1.selectbox(
                f"Bài đang nghe ({cur_idx + 1}/{len(filtered)})",
                options=pv_labels,
                index=cur_idx,
                key=f"{key_prefix}_pv_sel_{st.session_state[pv_ver_k]}",
            )
            cur_idx = pv_labels.index(picked_lbl)
            cur_file = filtered[cur_idx]
            cur_path_str = str(cur_file)
            st.session_state[pv_path_k] = cur_path_str

            nav_c2.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
            if nav_c2.button("⬅️ Trước", use_container_width=True, key=f"{key_prefix}_pv_prev"):
                new_idx = (cur_idx - 1) % len(filtered)
                st.session_state[pv_path_k] = str(filtered[new_idx])
                st.session_state[pv_ver_k] += 1
                _rerun_frag()

            nav_c3.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
            if nav_c3.button("Tiếp ➡️", use_container_width=True, key=f"{key_prefix}_pv_next"):
                new_idx = (cur_idx + 1) % len(filtered)
                st.session_state[pv_path_k] = str(filtered[new_idx])
                st.session_state[pv_ver_k] += 1
                _rerun_frag()

            aud_c1, aud_c2 = st.columns([2.2, 1.8])
            with aud_c1:
                try:
                    ext = cur_file.suffix.lower().lstrip(".")
                    mime_t = "audio/mp3" if ext == "mp3" else f"audio/{ext}"
                    st.audio(cur_file.read_bytes(), format=mime_t)
                except Exception as e:
                    st.warning(f"Không phát được file này: {e}")

            with aud_c2:
                is_cur_marked = cur_path_str in sel_set
                if not is_cur_marked:
                    if st.button(
                        "☑️ Chọn xóa bài đang nghe & Nghe tiếp ➡️",
                        type="secondary",
                        use_container_width=True,
                        key=f"{key_prefix}_mark_next",
                    ):
                        st.session_state[sel_k] = sel_set | {cur_path_str}
                        new_idx = (cur_idx + 1) % len(filtered)
                        st.session_state[pv_path_k] = str(filtered[new_idx])
                        st.session_state[pv_ver_k] += 1
                        st.session_state[ms_ver_k] += 1
                        st.session_state[tbl_ver_k] += 1
                        _rerun_frag()
                else:
                    b_unm, b_skp = st.columns([1.1, 1.0])
                    if b_unm.button("↩️ Bỏ chọn bài này", use_container_width=True, key=f"{key_prefix}_unmark_cur"):
                        st.session_state[sel_k] = sel_set - {cur_path_str}
                        st.session_state[pv_ver_k] += 1
                        st.session_state[ms_ver_k] += 1
                        st.session_state[tbl_ver_k] += 1
                        _rerun_frag()
                    if b_skp.button("⏭️ Nghe bài tiếp", use_container_width=True, key=f"{key_prefix}_skip_marked"):
                        new_idx = (cur_idx + 1) % len(filtered)
                        st.session_state[pv_path_k] = str(filtered[new_idx])
                        st.session_state[pv_ver_k] += 1
                        _rerun_frag()

            # 3) O CHON NHIEU BAI CUNG LUC NGAY DUOI DOAN NGHE THU
            all_label_to_path: dict[str, str] = {}
            all_path_to_label: dict[str, str] = {}
            for f in all_files:
                lb = f"[{_rel_dir_label(f)}] {f.name}"
                all_label_to_path[lb] = str(f)
                all_path_to_label[str(f)] = lb

            ms_widget_key = f"{key_prefix}_ms_{st.session_state[ms_ver_k]}"
            default_ms_labels = [all_path_to_label[p] for p in sorted(sel_set) if p in all_path_to_label]

            def _on_ms_change() -> None:
                picked = st.session_state.get(ms_widget_key) or []
                st.session_state[sel_k] = {all_label_to_path[x] for x in picked if x in all_label_to_path}
                st.session_state[tbl_ver_k] = int(st.session_state.get(tbl_ver_k, 0)) + 1

            st.multiselect(
                f"📋 Danh sách các bài đã chọn để xóa ({len(sel_set)} bài — tích chọn thêm nhiều bài tại đây rồi bấm Xóa 1 lần):",
                options=list(all_label_to_path.keys()),
                default=default_ms_labels,
                placeholder="Gõ tên để chọn thêm nhiều bài cùng lúc hoặc bấm nút 'Chọn xóa bài đang nghe' ở trên...",
                key=ms_widget_key,
                on_change=_on_ms_change,
            )

            has_git = (PROJECT_ROOT / ".git").exists()
            q_c1, q_c2 = st.columns([1.8, 2.2])
            auto_git = q_c1.checkbox(
                "☁️ Xóa luôn trên GitHub (đồng bộ Web/Cloud)",
                value=has_git,
                disabled=not has_git,
                key=f"{key_prefix}_auto_git",
            )
            cur_sel_now = list(st.session_state[sel_k])
            if q_c2.button(
                f"🗑️ XÓA VĨNH VIỄN {len(cur_sel_now)} bài đã chọn (Xóa 1 lần ở TẤT CẢ mọi nơi)"
                if cur_sel_now
                else "🗑️ Chọn ít nhất 1 bài ở trên để xóa",
                type="primary",
                disabled=(len(cur_sel_now) == 0),
                use_container_width=True,
                key=f"{key_prefix}_btn_del_top",
            ):
                _execute_batch_delete(cur_sel_now, bool(auto_git))

            # 4) BANG TICH CHON HANG LOAT (BOC TRONG FORM -> TICH 50 O LIEN TIEP KHONG LOAD LAI)
            with st.form(f"{key_prefix}_tbl_form", clear_on_submit=False):
                st.caption("☑️ Hoặc tích nhanh nhiều dòng bên dưới (tích thoải mái không bị nháy load lại trang, xong bấm nút Xóa ở đáy bảng):")
                rows = [
                    {
                        "Xóa": (str(f) in st.session_state[sel_k]),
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
                    height=340,
                    key=f"{key_prefix}_tbl_{st.session_state[tbl_ver_k]}",
                )
                f_c1, f_c2 = st.columns([1.6, 2.4])
                btn_sync_tbl = f_c1.form_submit_button("💾 Cập nhật tích chọn lên danh sách trên", use_container_width=True)
                btn_del_tbl = f_c2.form_submit_button(
                    "🗑️ XÓA VĨNH VIỄN tất cả các bài đã tích (1 lần duy nhất)",
                    type="primary",
                    use_container_width=True,
                )

            if btn_sync_tbl or btn_del_tbl:
                shown_paths = {str(r["_path"]) for r in edited}
                checked_in_tbl = {str(r["_path"]) for r in edited if r.get("Xóa")}
                merged_sel = (st.session_state[sel_k] - shown_paths) | checked_in_tbl
                st.session_state[sel_k] = merged_sel
                if btn_del_tbl:
                    if not merged_sel:
                        st.warning("Bạn chưa tích chọn bài nào để xóa.")
                    else:
                        _execute_batch_delete(list(merged_sel), bool(auto_git))
                else:
                    st.session_state[ms_ver_k] += 1
                    st.session_state[pv_ver_k] += 1
                    st.session_state[tbl_ver_k] += 1
                    _rerun_frag()

    _render_body()
