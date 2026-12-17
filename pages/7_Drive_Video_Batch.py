from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

_ROOT_APP = str(Path(__file__).resolve().parent.parent)
if _ROOT_APP not in sys.path:
    sys.path.insert(0, _ROOT_APP)

try:
    from studio_all_in_one.github_config_sync import hydrate_from_st_secrets as _hsec
    _hsec()
except Exception:
    pass

from studio_all_in_one.gdrive_batch_ui import render_gdrive_batch_page

render_gdrive_batch_page()
