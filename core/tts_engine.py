import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import Callable, Optional

from .config import FFMPEG, PIPER_EXE, PIPER_MODEL
from .script_gen import split_sentences

SAMPLE_RATE = 24000


def piper_available() -> bool:
    return os.name == "nt" and PIPER_EXE.exists() and PIPER_MODEL.exists()


def _normalize_to_wav(src: Path, dst: Path) -> float:
    cmd = [
        FFMPEG, "-y", "-v", "error",
        "-i", str(src),
        "-ar", str(SAMPLE_RATE),
        "-ac", "1",
        "-c:a", "pcm_s16le",
        str(dst),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not dst.exists():
        raise RuntimeError(f"FFmpeg chuẩn hóa audio thất bại: {res.stderr[-300:]}")
    with wave.open(str(dst), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def _synth_edge_chunk(sentence: str, voice: str, rate: str, out_mp3: Path) -> None:
    cmd = [
        sys.executable, "-m", "edge_tts",
        "--voice", voice,
        f"--rate={rate}",
        "--text=" + sentence,
        "--write-media", str(out_mp3),
    ]
    last_err = ""
    for attempt in range(4):
        out_mp3.unlink(missing_ok=True)
        try:
            res = subprocess.run(
                cmd, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=90,
            )
            if res.returncode == 0 and out_mp3.exists() and out_mp3.stat().st_size > 0:
                return
            last_err = (res.stderr or res.stdout or "").strip()[-300:]
        except subprocess.TimeoutExpired:
            last_err = "quá thời gian chờ"
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Edge-TTS lỗi ở câu «{sentence}»: {last_err}")


def _synth_piper_chunk(sentence: str, speed_pct: int, out_wav: Path) -> None:
    if not piper_available():
        raise RuntimeError("Piper Offline chỉ khả dụng khi chạy cục bộ trên Windows.")
    factor = max(0.5, min(1.5, 1.0 + speed_pct / 100.0))
    length_scale = round(1.0 / factor, 3)

    cmd = [
        str(PIPER_EXE),
        "--model", str(PIPER_MODEL),
        "--output_file", str(out_wav),
        "--length_scale", str(length_scale),
    ]
    out_wav.unlink(missing_ok=True)
    res = subprocess.run(
        cmd,
        input=sentence.encode("utf-8"),
        capture_output=True,
        cwd=str(PIPER_EXE.parent),
        timeout=60,
    )
    if res.returncode != 0 or not out_wav.exists() or out_wav.stat().st_size == 0:
        err = res.stderr.decode("utf-8", errors="replace")[-300:]
        raise RuntimeError(f"Piper TTS lỗi ở câu «{sentence}»: {err}")


def create_voice_with_timings(
    text: str,
    engine: str,
    edge_voice: str,
    speed_pct: int,
    pause_sec: float,
    out_wav: Path,
    auto_fallback_piper: bool = True,
    progress: Optional[Callable[[int, int], None]] = None,
) -> tuple[float, list[dict]]:
    sentences = split_sentences(text)
    if not sentences:
        raise RuntimeError("Lời thoại rỗng sau khi làm sạch.")

    rate_str = f"{speed_pct:+d}%"
    wav_chunks: list[Path] = []
    segments: list[dict] = []
    cursor = 0.0

    with tempfile.TemporaryDirectory(prefix="tts_") as tmp_str:
        work_dir = Path(tmp_str)
        for i, sent in enumerate(sentences):
            if progress:
                progress(i, len(sentences))

            norm_wav = work_dir / f"norm_{i:03d}.wav"

            if engine == "piper" and piper_available():
                raw_wav = work_dir / f"piper_{i:03d}.wav"
                _synth_piper_chunk(sent, speed_pct, raw_wav)
                dur = _normalize_to_wav(raw_wav, norm_wav)
            else:
                raw_mp3 = work_dir / f"edge_{i:03d}.mp3"
                try:
                    _synth_edge_chunk(sent, edge_voice, rate_str, raw_mp3)
                    dur = _normalize_to_wav(raw_mp3, norm_wav)
                    time.sleep(0.35)
                except Exception:
                    if auto_fallback_piper and piper_available():
                        raw_wav = work_dir / f"piper_fb_{i:03d}.wav"
                        _synth_piper_chunk(sent, speed_pct, raw_wav)
                        dur = _normalize_to_wav(raw_wav, norm_wav)
                    else:
                        raise

            wav_chunks.append(norm_wav)
            segments.append({"text": sent, "start": cursor, "end": cursor + dur})
            cursor += dur + (pause_sec if i < len(sentences) - 1 else 0.15)

        silence_frames = int(SAMPLE_RATE * pause_sec)
        silence_bytes = b"\x00\x00" * silence_frames
        tail_bytes = b"\x00\x00" * int(SAMPLE_RATE * 0.15)

        with wave.open(str(out_wav), "wb") as out_wf:
            out_wf.setnchannels(1)
            out_wf.setsampwidth(2)
            out_wf.setframerate(SAMPLE_RATE)
            for idx, wf_path in enumerate(wav_chunks):
                with wave.open(str(wf_path), "rb") as in_wf:
                    out_wf.writeframes(in_wf.readframes(in_wf.getnframes()))
                out_wf.writeframes(silence_bytes if idx < len(wav_chunks) - 1 else tail_bytes)

    with wave.open(str(out_wav), "rb") as check_wf:
        total_dur = check_wf.getnframes() / float(check_wf.getframerate())
    return total_dur, segments


def prepare_uploaded_voice(src_audio: Path, out_wav: Path) -> float:
    return _normalize_to_wav(src_audio, out_wav)


def mix_voice_and_bgm(
    voice_wav: Path,
    out_wav: Path,
    bgm_path: Optional[Path] = None,
    bgm_volume: float = 0.12,
    voice_volume: float = 1.15,
) -> float:
    with wave.open(str(voice_wav), "rb") as wf:
        dur = wf.getnframes() / float(wf.getframerate())

    if bgm_path is None or not bgm_path.exists() or bgm_volume <= 0:
        cmd = [
            FFMPEG, "-y", "-v", "error",
            "-i", str(voice_wav),
            "-af", f"volume={voice_volume}",
            "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
            str(out_wav),
        ]
    else:
        fade_len = min(1.5, dur * 0.25)
        fade_start = max(0.0, dur - fade_len)
        flt = (
            f"[0:a]aresample=44100,aformat=channel_layouts=stereo,volume={voice_volume}[v];"
            f"[1:a]aresample=44100,aformat=channel_layouts=stereo,"
            f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
            f"volume={bgm_volume:.3f},"
            f"afade=t=in:st=0:d=0.4,"
            f"afade=t=out:st={fade_start:.3f}:d={fade_len:.3f}[m];"
            f"[v][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[out]"
        )
        cmd = [
            FFMPEG, "-y", "-v", "error",
            "-i", str(voice_wav),
            "-stream_loop", "-1", "-i", str(bgm_path),
            "-filter_complex", flt,
            "-map", "[out]",
            "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
            str(out_wav),
        ]

    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg trộn nhạc nền lỗi: {res.stderr[-400:]}")
    return dur