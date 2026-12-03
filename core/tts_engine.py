import asyncio
import concurrent.futures
import inspect
import os
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Callable, Optional

import edge_tts
import numpy as np

from .config import FFMPEG, PIPER_EXE, PIPER_MODEL
from .script_gen import split_sentences

SAMPLE_RATE = 24000


def piper_available() -> bool:
    return os.name == "nt" and PIPER_EXE.exists() and PIPER_MODEL.exists()


def _run_async(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        return ex.submit(asyncio.run, coro).result()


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


def _proportional_words(sentence: str, duration: float) -> list[dict]:
    words = sentence.split()
    if not words:
        return []
    weights = [max(1, len(w)) for w in words]
    total_w = sum(weights)
    cur = 0.0
    out = []
    for w, wt in zip(words, weights):
        d = max(0.06, duration * (wt / total_w))
        out.append({"text": w, "start": cur, "end": cur + d})
        cur += d
    return out


async def _edge_stream_once(sentence: str, voice: str, rate: str, out_mp3: Path) -> list[dict]:
    sig = inspect.signature(edge_tts.Communicate.__init__)
    kwargs = {"rate": rate}
    if "boundary" in sig.parameters:
        kwargs["boundary"] = "WordBoundary"
    comm = edge_tts.Communicate(sentence, voice, **kwargs)

    audio_buf = bytearray()
    words: list[dict] = []
    async for chunk in comm.stream():
        ctype = chunk.get("type")
        if ctype == "audio":
            audio_buf.extend(chunk["data"])
        elif ctype == "WordBoundary":
            off = float(chunk.get("offset", 0)) / 10_000_000.0
            dur = float(chunk.get("duration", 0)) / 10_000_000.0
            txt = str(chunk.get("text", "")).strip()
            if txt:
                words.append({"text": txt, "start": off, "end": off + max(0.05, dur)})

    if not audio_buf:
        raise RuntimeError("Không nhận được dữ liệu âm thanh từ Edge-TTS.")
    out_mp3.write_bytes(bytes(audio_buf))
    return words


def _synth_edge_chunk(sentence: str, voice: str, rate: str, out_mp3: Path) -> list[dict]:
    last_err = ""
    for attempt in range(4):
        out_mp3.unlink(missing_ok=True)
        try:
            words = _run_async(_edge_stream_once(sentence, voice, rate, out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 0:
                return words
        except Exception as e:
            last_err = str(e)[-280:]
        time.sleep(1.5 * (attempt + 1))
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
    """
    Tạo file WAV giọng đọc và trả về:
      - total_dur (giây)
      - segments: [{"text": ..., "start": ..., "end": ..., "words": [{"text", "start", "end"}]}]
    """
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
            raw_words: list[dict] = []

            if engine == "piper" and piper_available():
                raw_wav = work_dir / f"piper_{i:03d}.wav"
                _synth_piper_chunk(sent, speed_pct, raw_wav)
                dur = _normalize_to_wav(raw_wav, norm_wav)
            else:
                raw_mp3 = work_dir / f"edge_{i:03d}.mp3"
                try:
                    raw_words = _synth_edge_chunk(sent, edge_voice, rate_str, raw_mp3)
                    dur = _normalize_to_wav(raw_mp3, norm_wav)
                except Exception:
                    if auto_fallback_piper and piper_available():
                        raw_wav = work_dir / f"piper_fb_{i:03d}.wav"
                        _synth_piper_chunk(sent, speed_pct, raw_wav)
                        dur = _normalize_to_wav(raw_wav, norm_wav)
                        raw_words = []
                    else:
                        raise

            if not raw_words:
                raw_words = _proportional_words(sent, dur)

            shifted_words = [
                {
                    "text": w["text"],
                    "start": cursor + min(w["start"], dur),
                    "end": cursor + min(max(w["end"], w["start"] + 0.05), dur),
                }
                for w in raw_words
            ]

            wav_chunks.append(norm_wav)
            segments.append({
                "text": sent,
                "start": cursor,
                "end": cursor + dur,
                "words": shifted_words,
            })
            cursor += dur + (pause_sec if i < len(sentences) - 1 else 0.18)

        silence_bytes = b"\x00\x00" * int(SAMPLE_RATE * pause_sec)
        tail_bytes = b"\x00\x00" * int(SAMPLE_RATE * 0.18)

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


def _write_pcm_wav(path: Path, samples: np.ndarray, sr: int = 44100) -> None:
    pcm = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _generate_sfx_pop(path: Path, sr: int = 44100) -> None:
    dur = 0.16
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
    freq = 220.0 + 480.0 * (t / dur)
    phase = 2.0 * np.pi * np.cumsum(freq) / sr
    env = np.sin(np.pi * np.minimum(1.0, t / 0.025)) * np.exp(-t * 22.0)
    _write_pcm_wav(path, 0.55 * np.sin(phase) * env, sr)


def _generate_sfx_ding(path: Path, sr: int = 44100) -> None:
    dur = 0.48
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
    sig = 0.55 * np.sin(2.0 * np.pi * 1046.5 * t) + 0.25 * np.sin(2.0 * np.pi * 2093.0 * t)
    env = np.minimum(1.0, t / 0.01) * np.exp(-t * 7.5)
    _write_pcm_wav(path, 0.48 * sig * env, sr)


def mix_voice_and_bgm(
    voice_wav: Path,
    out_wav: Path,
    bgm_path: Optional[Path] = None,
    bgm_volume: float = 0.12,
    voice_volume: float = 1.15,
    mastering: bool = True,
    enable_sfx: bool = False,
    sfx_hook: bool = False,
    sfx_cta_start: Optional[float] = None,
) -> float:
    """Trộn giọng (kèm Studio EQ/Compressor), nhạc nền và hiệu ứng SFX Pop/Ding."""
    with wave.open(str(voice_wav), "rb") as wf:
        dur = wf.getnframes() / float(wf.getframerate())

    with tempfile.TemporaryDirectory(prefix="mix_") as tmp_str:
        work_dir = Path(tmp_str)
        cmd = [FFMPEG, "-y", "-v", "error", "-i", str(voice_wav)]
        filter_parts: list[str] = []
        mix_labels: list[str] = ["[v]"]
        in_idx = 1

        if mastering:
            v_flt = (
                f"[0:a]aresample=44100,aformat=channel_layouts=stereo,"
                f"highpass=f=85,"
                f"equalizer=f=220:t=q:w=1.2:g=2.5,"
                f"equalizer=f=3200:t=q:w=1.2:g=2.8,"
                f"acompressor=threshold=-18dB:ratio=3:attack=5:release=60:makeup=2,"
                f"alimiter=limit=0.95,volume={voice_volume:.2f}[v]"
            )
        else:
            v_flt = f"[0:a]aresample=44100,aformat=channel_layouts=stereo,volume={voice_volume:.2f}[v]"
        filter_parts.append(v_flt)

        if bgm_path is not None and bgm_path.exists() and bgm_volume > 0:
            cmd += ["-stream_loop", "-1", "-i", str(bgm_path)]
            fade_len = min(1.5, dur * 0.25)
            fade_start = max(0.0, dur - fade_len)
            filter_parts.append(
                f"[{in_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
                f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
                f"volume={bgm_volume:.3f},"
                f"afade=t=in:st=0:d=0.4,"
                f"afade=t=out:st={fade_start:.3f}:d={fade_len:.3f}[m]"
            )
            mix_labels.append("[m]")
            in_idx += 1

        if enable_sfx and sfx_hook:
            pop_wav = work_dir / "pop.wav"
            _generate_sfx_pop(pop_wav)
            cmd += ["-i", str(pop_wav)]
            filter_parts.append(
                f"[{in_idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.55[sfx1]"
            )
            mix_labels.append("[sfx1]")
            in_idx += 1

        if enable_sfx and sfx_cta_start is not None and 0.3 < sfx_cta_start < dur:
            ding_wav = work_dir / "ding.wav"
            _generate_sfx_ding(ding_wav)
            cmd += ["-i", str(ding_wav)]
            delay_ms = int(sfx_cta_start * 1000)
            filter_parts.append(
                f"[{in_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
                f"adelay={delay_ms}|{delay_ms},volume=0.50[sfx2]"
            )
            mix_labels.append("[sfx2]")
            in_idx += 1

        if len(mix_labels) == 1:
            flt = filter_parts[0]
            out_map = "[v]"
        else:
            flt = ";".join(filter_parts) + (
                f";{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:"
                f"dropout_transition=0:normalize=0,alimiter=limit=0.96[out]"
            )
            out_map = "[out]"

        cmd += ["-filter_complex", flt, "-map", out_map, "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg trộn âm thanh lỗi: {res.stderr[-400:]}")
    return dur