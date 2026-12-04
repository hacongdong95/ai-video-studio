import asyncio
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Optional

import edge_tts

from .config import EDGE_VOICE_PRESETS, FFMPEG, TMP_DIR

VOICES = {
    "Hoài My – Review Tự Nhiên (Nữ)": "vi-VN-HoaiMyNeural",
    "Nam Minh – Reviewer Chuẩn (Nam)": "vi-VN-NamMinhNeural",
    "Nữ miền Nam (Hoài My - tự nhiên)": "vi-VN-HoaiMyNeural",
    "Nam miền Bắc (Nam Minh - rõ ràng)": "vi-VN-NamMinhNeural",
    "Nữ tiếng Anh (Jenny - tự nhiên)": "en-US-JennyNeural",
    "Nam tiếng Anh (Guy - rõ ràng)": "en-US-GuyNeural",
}


def clean_tts_text(text: str) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", text)
    cleaned = re.sub(r"[^\w\s,.;:!?()\-%/'\"…đĐ]", " ", cleaned, flags=re.UNICODE)
    return re.sub(r"\s+", " ", cleaned).strip()


def split_tts_sentences(text: str) -> list[str]:
    cleaned = clean_tts_text(text)
    if not cleaned:
        return []
    raw_parts = re.split(r"(?<=[.!?…])\s+", cleaned)
    out: list[str] = []
    for part in raw_parts:
        p = part.strip()
        if p:
            out.append(p)
    return out or [cleaned]


def _resolve_voice_and_rate(voice_label: str, speed_pct: int = 0, pitch_hz: int = 0) -> tuple[str, str, str]:
    if voice_label in EDGE_VOICE_PRESETS:
        preset = EDGE_VOICE_PRESETS[voice_label]
        voice_id = preset["voice"]
        total_rate = int(speed_pct) + int(preset.get("rate_offset", 0))
        eff_pitch = int(pitch_hz) + int(preset.get("pitch", 0))
    else:
        voice_id = VOICES.get(voice_label, "vi-VN-HoaiMyNeural")
        total_rate = int(speed_pct)
        eff_pitch = int(pitch_hz)

    rate_str = f"{total_rate:+d}%"
    pitch_str = f"{eff_pitch:+d}Hz"
    return voice_id, rate_str, pitch_str


async def _synth_async(text: str, voice_id: str, out_path: Path, rate_str: str = "+0%", pitch_str: str = "+0Hz") -> None:
    comm = edge_tts.Communicate(text=text, voice=voice_id, rate=rate_str, pitch=pitch_str)
    await comm.save(str(out_path))


def synth_edge_chunk(
    text: str,
    voice_label: str,
    out_file: Path,
    speed_pct: int = 0,
    pitch_hz: int = 0,
) -> Path:
    voice_id, rate_str, pitch_str = _resolve_voice_and_rate(voice_label, speed_pct=speed_pct, pitch_hz=pitch_hz)
    last_err = ""
    for attempt in range(4):
        out_file.unlink(missing_ok=True)
        try:
            asyncio.run(_synth_async(text, voice_id, out_file, rate_str=rate_str, pitch_str=pitch_str))
            if out_file.exists() and out_file.stat().st_size > 0:
                return out_file
            last_err = "File âm thanh rỗng."
        except Exception as e:
            last_err = str(e)[:250]
            # Dự phòng CLI edge-tts nếu event loop báo lỗi
            try:
                cmd = [
                    sys.executable, "-m", "edge_tts",
                    "--voice", voice_id,
                    f"--rate={rate_str}",
                    f"--pitch={pitch_str}",
                    "--text=" + text,
                    "--write-media", str(out_file),
                ]
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
                if res.returncode == 0 and out_file.exists() and out_file.stat().st_size > 0:
                    return out_file
            except Exception:
                pass
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Lỗi tạo giọng edge-tts: {last_err}")


def join_audio_chunks_wav(chunk_files: list[Path], out_wav: Path, pause_sec: float = 0.25) -> Path:
    if not chunk_files:
        raise ValueError("Không có đoạn âm thanh nào để ghép.")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [FFMPEG, "-y", "-v", "error"]
    for f in chunk_files:
        cmd += ["-i", str(f)]
    parts = [
        f"[{i}:a]aresample=24000,aformat=channel_layouts=mono,apad=pad_dur={max(0.0, float(pause_sec))}[a{i}]"
        for i in range(len(chunk_files))
    ]
    labels = "".join(f"[a{i}]" for i in range(len(chunk_files)))
    flt = ";".join(parts) + f";{labels}concat=n={len(chunk_files)}:v=0:a=1[out]"
    cmd += ["-filter_complex", flt, "-map", "[out]", "-c:a", "pcm_s16le", str(out_wav)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out_wav.exists():
        raise RuntimeError(f"FFmpeg ghép giọng lỗi: {res.stderr[-300:]}")
    return out_wav


def synthesize_text_to_wav(
    text: str,
    out_wav: Path,
    voice_label: str = "Hoài My – Review Tự Nhiên (Nữ)",
    speed_pct: int = 0,
    pitch_hz: int = 0,
    pause_sec: float = 0.22,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> Path:
    sentences = split_tts_sentences(text)
    if not sentences:
        raise ValueError("Vui lòng nhập nội dung chữ trước khi tạo giọng đọc.")
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    chunks: list[Path] = []
    try:
        for idx, sent in enumerate(sentences):
            if progress_cb:
                progress_cb(idx, len(sentences))
            chunk_path = TMP_DIR / f"tts_part_{idx:03d}.mp3"
            synth_edge_chunk(sent, voice_label, chunk_path, speed_pct=speed_pct, pitch_hz=pitch_hz)
            chunks.append(chunk_path)
        return join_audio_chunks_wav(chunks, out_wav, pause_sec=pause_sec)
    finally:
        for c in chunks:
            c.unlink(missing_ok=True)


def text_to_speech_mp3(
    text: str,
    voice_label: str = "Nữ miền Nam (Hoài My - tự nhiên)",
    rate: str = "+0%",
    out_dir: str = "tmp_audio",
) -> bytes:
    cleaned = clean_tts_text(text)
    if not cleaned:
        raise ValueError("Vui lòng nhập nội dung chữ trước khi tạo giọng đọc.")
    voice_id = VOICES.get(voice_label, "vi-VN-HoaiMyNeural")
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    out_file = target_dir / "mc_script_voice.mp3"
    asyncio.run(_synth_async(cleaned, voice_id, out_file, rate_str=rate, pitch_str="+0Hz"))
    return out_file.read_bytes()