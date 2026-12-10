from moviepy import *
import os

UPLOAD_DIR = "D:/ai-video-studio/uploads"

audio = AudioFileClip(
    "D:/ai-video-studio/voice.wav"
)

image_files = []

for f in os.listdir(UPLOAD_DIR):
    if f.lower().endswith(
        (".jpg", ".jpeg", ".png")
    ):
        image_files.append(
            os.path.join(
                UPLOAD_DIR,
                f
            )
        )

image_files.sort()

if not image_files:
    raise Exception(
        "Khong tim thay anh"
    )

duration_per_image = (
    audio.duration / len(image_files)
)

clips = []

for image in image_files:

    clip = (
        ImageClip(image)
        .with_duration(
            duration_per_image
        )
    )

    clips.append(clip)

video = concatenate_videoclips(
    clips,
    method="compose"
)

video = video.with_audio(audio)

video.write_videofile(
    "D:/ai-video-studio/output.mp4",
    fps=30
)
