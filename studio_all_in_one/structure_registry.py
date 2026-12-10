import json
from pathlib import Path
import streamlit as st

STRUCT_DIR = Path(__file__).resolve().parent.parent / "presets" / "structures"

@st.cache_data(ttl=60, show_spinner=False)
def list_structures() -> list[dict]:
    STRUCT_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    for jf in sorted(STRUCT_DIR.glob("*.json")):
        try:
            d = json.loads(jf.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                d["_file"] = jf.name
                d.setdefault("name", jf.stem)
                items.append(d)
        except Exception:
            continue
    return items

def save_structure(filename: str, payload: dict) -> Path:
    STRUCT_DIR.mkdir(parents=True, exist_ok=True)
    safe_fn = filename if filename.endswith(".json") else f"{filename}.json"
    out = STRUCT_DIR / safe_fn
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    list_structures.clear()
    return out

def render_quick_structure_selector(tab_key: str) -> dict:
    """Hien thi 1 o chon Cau truc mau gon nhe o dau Tab 6 / Tab 7 de ap dung nhanh thong so."""
    structs = list_structures()
    if not structs:
        return {}
    options = [s["_file"] for s in structs]
    labels = {s["_file"]: f"{s.get('name', s['_file'])} ({s.get('num_segments', 4)} phân đoạn)" for s in structs}
    default_idx = 0
    for idx, s in enumerate(structs):
        if str(s.get("target_tab", "")).lower() == tab_key.lower():
            default_idx = idx
            break

    col_sel, col_info = st.columns([2, 3])
    with col_sel:
        chosen_file = st.selectbox(
            "⚡ Chọn cấu trúc dựng sẵn (từ presets/structures)",
            options=options,
            index=default_idx,
            format_func=lambda f: labels.get(f, f),
            key=f"quick_struct_{tab_key}",
        )
    chosen_cfg = next((s for s in structs if s["_file"] == chosen_file), structs[0])
    st.session_state[f"_active_structure_{tab_key}"] = chosen_cfg
    with col_info:
        st.caption(f"📋 {chosen_cfg.get('description', '')} | Tỷ lệ: **{chosen_cfg.get('aspect_ratio', '9:16')}** • Số phân đoạn: **{chosen_cfg.get('num_segments', 4)}**")
    return chosen_cfg
