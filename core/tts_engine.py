import asyncio
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Optional

import edge_tts
import requests

from .config import EDGE_VOICE_PRESETS, FFMPEG, PIPER_EXE, PIPER_MODEL, TMP_DIR
from .script_gen import clean_text, split_sentences

VOICES = {
    "Hoài My – Review Tự Nhiên (Nữ)": "vi-VN-HoaiMyNeural",
    "Nam Minh – Reviewer Chuẩn (Nam)": "vi-VN-NamMinhNeural",
    "Nữ miền Nam (Hoài My - tự nhiên)": "vi-VN-HoaiMyNeural",
    "Nam miền Bắc (Nam Minh - rõ ràng)": "vi-VN-NamMinhNeural",
    "Nữ tiếng Anh (Jenny - tự nhiên)": "en-US-JennyNeural",
    "Nam tiếng Anh (Guy - rõ ràng)": "en-US-GuyNeural",
}


def piper_available() -> bool:
    return PIPER_EXE.exists() and PIPER_MODEL.exists()


def fetch_elevenlabs_voices(api_key: str) -> dict[str, str]:
    key = (api_key or "").strip()
    if not key:
        return {}
    try:
        r = requests.get(
            "https://api.elevenlabs.io/v1/voices",
            headers={"xi-api-key": key},
            timeout=15,
        )
        if r.status_code != 200:
            return {}
        out: dict[str, str] = {}
        for v in r.json().get("voices", []):
            vid = v.get("voice_id")
            name = v.get("name")
            if vid and name:
                out[f"{name} (ElevenLabs)"] = vid
        return out
    except Exception:
        return {}


def _resolve_edge_params(voice_label: str, speed_pct: int = 0, pitch_hz: int = 0) -> tuple[str, str, str]:
    if voice_label in EDGE_VOICE_PRESETS:
        preset = EDGE_VOICE_PRESETS[voice_label]
        voice_id = preset["voice"]
        eff_rate = int(speed_pct) + int(preset.get("rate_offset", 0))
        eff_pitch = int(pitch_hz) + int(preset.get("pitch", 0))
    else:
        voice_id = VOICES.get(voice_label, "vi-VN-HoaiMyNeural")
        eff_rate = int(speed_pct)
        eff_pitch = int(pitch_hz)
    return voice_id, f"{eff_rate:+d}%", f"{eff_pitch:+d}Hz"


async def _edge_save_async(text: str, voice_id: str, rate_str: str, pitch_str: str, out_path: Path) -> None:
    comm = edge_tts.Communicate(text=text, voice=voice_id, rate=rate_str, pitch=pitch_str)
    await comm.save(str(out_path))


def _synth_edge_to_mp3(sentence: str, voice_label: str, out_mp3: Path, speed_pct: int = 0, pitch_hz: int = 0) -> Path:
    voice_id, rate_str, pitch_str = _resolve_edge_params(voice_label, speed_pct=speed_pct, pitch_hz=pitch_hz)
    last_err = ""
    for attempt in range(4):
        out_mp3.unlink(missing_ok=True)
        try:
            asyncio.run(_edge_save_async(sentence, voice_id, rate_str, pitch_str, out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 0:
                return out_mp3
            last_err = "File MP3 tạo ra rỗng."
        except Exception as e:
            last_err = str(e)[:240]
            try:
                cmd = [
                    sys.executable, "-m", "edge_tts",
                    "--voice", voice_id,
                    f"--rate={rate_str}",
                    f"--pitch={pitch_str}",
                    "--text=" + sentence,
                    "--write-media", str(out_mp3),
                ]
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
                if res.returncode == 0 and out_mp3.exists() and out_mp3.stat().st_size > 0:
                    return out_mp3
            except Exception:
                pass
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Lỗi tạo giọng edge-tts cho câu «{sentence}»: {last_err}")


def _to_mono_24k_wav(src_audio: Path, dst_wav: Path, pad_sec: float = 0.0) -> float:
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [FFMPEG, "-y", "-v", "error", "-i", str(src_audio)]
    if pad_sec > 0:
        cmd += ["-af", f"aresample=24000,aformat=channel_layouts=mono,apad=pad_dur={pad_sec:.3f}"]
    else:
        cmd += ["-af", "aresample=24000,aformat=channel_layouts=mono"]
    cmd += ["-c:a", "pcm_s16le", str(dst_wav)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not dst_wav.exists():
        raise RuntimeError(f"FFmpeg chuyển đổi WAV lỗi: {res.stderr[-300:]}")
    probe = subprocess.run(
        [FFMPEG, "-i", str(dst_wav)],
        capture_output=True,
        text=True,
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", probe.stderr or "")
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return 1.5


def _concat_wavs(wav_files: list[Path], out_wav: Path) -> None:
    if not wav_files:
        raise RuntimeError("Không có đoạn WAV nào để ghép.")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    list_txt = out_wav.parent / f"{out_wav.stem}_concat.txt"
    try:
        lines = [f"file '{p.resolve().as_posix()}'" for p in wav_files]
        list_txt.write_text("\n".join(lines), encoding="utf-8")
        cmd = [
            FFMPEG, "-y", "-v", "error",
            "-f", "concat", "-safe", "0",
            "-i", str(list_txt),
            "-c:a", "pcm_s16le", str(out_wav),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not out_wav.exists():
            raise RuntimeError(f"FFmpeg ghép WAV lỗi: {res.stderr[-300:]}")
    finally:
        list_txt.unlink(missing_ok=True)


def prepare_uploaded_voice(uploaded_bytes: bytes, suffix: str, out_wav: Path) -> float:
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    ext = suffix if suffix.startswith(".") else f".{suffix or 'mp3'}"
    raw_in = TMP_DIR / f"upload_voice_raw{ext}"
    raw_in.write_bytes(uploaded_bytes)
    try:
        return _to_mono_24k_wav(raw_in, out_wav, pad_sec=0.0)
    finally:
        raw_in.unlink(missing_ok=True)


def _apply_eq_filter(eq_preset: str) -> str:
    if "TikTok Review" in eq_preset:
        return "highpass=f=90,equalizer=f=3200:width_type=q:w=1.5:g=3.5,equalizer=f=180:width_type=q:w=1.2:g=1.5"
    if "Studio Podcast" in eq_preset:
        return "highpass=f=75,equalizer=f=140:width_type=q:w=1.2:g=3.0,equalizer=f=2400:width_type=q:w=1.5:g=1.5"
    if "Kể chuyện" in eq_preset:
        return "highpass=f=85,lowpass=f=11000,equalizer=f=250:width_type=q:w=1.2:g=1.5"
    return ""


def mix_voice_and_bgm(
    voice_wav: Path,
    out_wav: Path,
    bgm_path: Optional[Path] = None,
    bgm_volume: float = 0.12,
    eq_preset: str = "TikTok Review (Sáng & Nổi bật)",
    enable_sfx: bool = False,
) -> Path:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    eq_filter = _apply_eq_filter(eq_preset)

    if bgm_path is not None and bgm_path.exists() and bgm_volume > 0.001:
        v_chain = f"[0:a]aresample=24000,aformat=channel_layouts=mono{',' + eq_filter if eq_filter else ''}[v0]"
        b_chain = f"[1:a]aloop=loop=-1:size=2e+09,aresample=24000,aformat=channel_layouts=mono,volume={float(bgm_volume):.3f}[b0]"
        flt = f"{v_chain};{b_chain};[v0][b0]amix=inputs=2:duration=first:dropout_transition=2[out]"
        cmd = [FFMPEG, "-y", "-v", "error", "-i", str(voice_wav), "-stream_loop", "-1", "-i", str(bgm_path), "-filter_complex", flt, "-map", "[out]", "-c:a", "pcm_s16le", str(out_wav)]
    else:
        cmd = [FFMPEG, "-y", "-v", "error", "-i", str(voice_wav)]
        if eq_filter:
            cmd += ["-af", eq_filter]
        cmd += ["-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(out_wav)]

    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out_wav.exists():
        raise RuntimeError(f"FFmpeg xử lý âm thanh lỗi: {res.stderr[-300:]}")
    return out_wav


def create_voice_with_timings(
    text: str,
    out_wav: Path,
    engine: Optional[str] = None,
    voice_engine: str = "Edge TTS (Miễn phí, nhanh)",
    voice_label: str = "Hoài My – Review Tự Nhiên (Nữ)",
    speed_pct: int = 0,
    pitch_hz: int = 0,
    pause_sec: float = 0.22,
    api_key: str = "",
    eleven_model: str = "eleven_flash_v2_5",
    progress_cb: Optional[Callable[[int, int], None]] = None,
    **kwargs,
) -> tuple[Path, list[dict]]:
    active_engine = engine or kwargs.get("tts_engine") or voice_engine
    sentences = split_sentences(clean_text(text))
    if not sentences:
        raise RuntimeError("Lời thoại rỗng sau khi làm sạch.")

    TMP_DIR.mkdir(parents=True, exist_ok=True)
    seg_wavs: list[Path] = []
    segments_meta: list[dict] = []
    cur_t = 0.0

    try:
        for i, sent in enumerate(sentences):
            if progress_cb:
                progress_cb(i, len(sentences))
            raw_mp3 = TMP_DIR / f"seg_{i:03d}.mp3"
            seg_wav = TMP_DIR / f"seg_{i:03d}.wav"

            if "Piper" in active_engine and piper_available():
                raw_wav = TMP_DIR / f"piper_{i:03d}.wav"
                cmd = [str(PIPER_EXE), "--model", str(PIPER_MODEL), "--output_file", str(raw_wav)]
                p = subprocess.run(cmd, input=sent + "\n", text=True, encoding="utf-8", capture_output=True, timeout=90)
                if p.returncode != 0 or not raw_wav.exists():
                    _synth_edge_to_mp3(sent, voice_label, raw_mp3, speed_pct=speed_pct, pitch_hz=pitch_hz)
                    dur = _to_mono_24k_wav(raw_mp3, seg_wav, pad_sec=pause_sec)
                else:
                    dur = _to_mono_24k_wav(raw_wav, seg_wav, pad_sec=pause_sec)
                    raw_wav.unlink(missing_ok=True)
            else:
                _synth_edge_to_mp3(sent, voice_label, raw_mp3, speed_pct=speed_pct, pitch_hz=pitch_hz)
                dur = _to_mono_24k_wav(raw_mp3, seg_wav, pad_sec=pause_sec)

            raw_mp3.unlink(missing_ok=True)
            seg_wavs.append(seg_wav)
            start_t = cur_t
            end_t = cur_t + dur
            segments_meta.append({
                "text": sent,
                "start": start_t,
                "end": end_t,
                "words": [],
            })
            cur_t = end_t

        _concat_wavs(seg_wavs, out_wav)
        return out_wav, segments_meta
    finally:
        for w in seg_wavs:
            w.unlink(missing_ok=True)


def synth_preview_wav(
    text: str,
    engine: Optional[str] = None,
    voice_engine: str = "Edge TTS (Miễn phí, nhanh)",
    voice_label: str = "Hoài My – Review Tự Nhiên (Nữ)",
    speed_pct: int = 0,
    pitch_hz: int = 0,
    api_key: str = "",
    eleven_model: str = "eleven_flash_v2_5",
    **kwargs,
) -> bytes:
    active_engine = engine or kwargs.get("tts_engine") or voice_engine
    sample = (clean_text(text) or "Xin chào, đây là giọng đọc thử nghiệm cho video Reels.").strip()
    if len(sample) > 180:
        sample = sample[:180].rsplit(" ", 1)[0] + "."
    with tempfile.TemporaryDirectory(prefix="prev_tts_") as td:
        out_wav = Path(td) / "preview.wav"
        create_voice_with_timings(
            text=sample,
            out_wav=out_wav,
            voice_engine=active_engine,
            voice_label=voice_label,
            speed_pct=speed_pct,
            pitch_hz=pitch_hz,
            pause_sec=0.15,
            api_key=api_key,
            eleven_model=eleven_model,
        )
        return out_wav.read_bytes()


def text_to_speech_mp3(
    text: str,
    voice_label: str = "Hoài My – Review Tự Nhiên (Nữ)",
    rate: str = "+0%",
    out_dir: str = "tmp_audio",
) -> bytes:
    cleaned = clean_text(text)
    if not cleaned:
        raise ValueError("Vui lòng nhập nội dung chữ trước khi tạo giọng đọc.")
    voice_id = VOICES.get(voice_label, "vi-VN-HoaiMyNeural")
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    out_file = target_dir / "mc_script_voice.mp3"
    asyncio.run(_edge_save_async(cleaned, voice_id, rate, "+0Hz", out_file))
    return out_file.read_bytes()