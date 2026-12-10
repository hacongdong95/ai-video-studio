from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import streamlit as st
# _HYDRATE_SECRETS_HOOK_
try:
    from studio_all_in_one.github_config_sync import hydrate_from_st_secrets as _hsec
    _hsec()
except Exception:
    pass
# _AUTO_RESTORE_GDRIVE_CFG_
try:
    import streamlit as _st_cfg
    if not _st_cfg.session_state.get("_gdrive_cfg_restored_once"):
        from studio_all_in_one.github_config_sync import restore_configs_from_local_repo_file as _rgh
        _rgh(force=False)
        from studio_all_in_one.gdrive_sync import restore_configs_from_gdrive as _rcfg
        _rcfg(force=False)
        _st_cfg.session_state["_gdrive_cfg_restored_once"] = True
except Exception:
    pass

from moviepy import (
    VideoFileClip,
    AudioFileClip,
    concatenate_videoclips,
)

ROOT = Path(__file__).parent

UPLOAD_VIDEO_DIR = ROOT / "uploads_video"
OUTPUT_DIR = ROOT / "output"
DATA_DIR = ROOT / "data"
ASSET_MUSIC = ROOT / "assets" / "music"

for d in [
    UPLOAD_VIDEO_DIR,
    OUTPUT_DIR,
    DATA_DIR,
]:
    d.mkdir(exist_ok=True)

VOICE_FILE = DATA_DIR / "voice.wav"
RESULT_FILE = OUTPUT_DIR / "output.mp4"

st.set_page_config(
    page_title="TikTok Affiliate Studio",
    layout="wide"
)

# --- BAO MAT GIAO DIEN: AN MANAGE APP / TOOLBAR / VIEW SOURCE ---
st.markdown(
    """
    <style>
    /* Giu lai stToolbar de hien nut mo menu trai tren dien thoai */
    [data-testid="stDecoration"] {display: none !important;}
    [data-testid="stStatusWidget"] {display: none !important;}
    #MainMenu {visibility: hidden !important; display: none !important;}
    footer {visibility: hidden !important; display: none !important;}
    .stAppDeployButton {display: none !important;}
    div[class*="viewerBadge_container"] {display: none !important;}
    div[class*="styles_viewerBadge"] {display: none !important;}
    button[title="Manage app"] {display: none !important;}
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("🚀 TikTok Affiliate Studio V2")

product_name = st.text_input(
    "Tên sản phẩm"
)

uploaded_videos = st.file_uploader(
    "Upload video sản phẩm",
    accept_multiple_files=True,
    type=["mp4","mov"]
)
def save_videos():

    files = []

    for item in uploaded_videos:

        path = UPLOAD_VIDEO_DIR / item.name

        with open(path, "wb") as f:
            f.write(item.getbuffer())

        files.append(path)

    return files


def random_cut_video(video_file):

    result = []

    clip = VideoFileClip(
        str(video_file)
    )

    duration = clip.duration

    for i in range(5):

        start = random.uniform(
            0,
            max(
                1,
                duration - 4
            )
        )

        end = min(
            start + random.uniform(
                1.5,
                3
            ),
            duration
        )

        out = (
            Path(tempfile.gettempdir())
            /
            f"{video_file.stem}_{i}.mp4"
        )

        small = clip.subclipped(
            start,
            end
        )

        small.write_videofile(
            str(out),
            codec="libx264",
            audio_codec="aac",
            logger=None
        )

        small.close()

        result.append(out)

    clip.close()

    return result
def remix_video(video_files):

    clips = []

    all_parts = []

    for video in video_files:

        all_parts.extend(
            random_cut_video(video)
        )

    random.shuffle(all_parts)

    all_parts = all_parts[:10]

    for part in all_parts:

        clips.append(
            VideoFileClip(
                str(part)
            )
        )

    final = concatenate_videoclips(
        clips,
        method="compose"
    )

    final.write_videofile(
        str(RESULT_FILE),
        codec="libx264",
        audio_codec="aac",
        fps=30,
        logger=None
    )

    final.close()

if st.button(
    "🚀 Generate Remix Video"
):

    if not uploaded_videos:

        st.error(
            "Upload ít nhất 1 video"
        )

        st.stop()

    with st.spinner(
        "Đang remix..."
    ):

        videos = save_videos()

        remix_video(
            videos
        )

    st.success(
        "Đã tạo video"
    )

    st.video(
        str(
            RESULT_FILE
        )
    )

    st.download_button(
        "⬇️ Tải Video",
        data=RESULT_FILE.read_bytes(),
        file_name="output.mp4",
        mime="video/mp4"
    )  