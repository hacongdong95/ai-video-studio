import asyncio
import concurrent.futures
import inspect
import os
import random
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Callable, Optional

import edge_tts
import numpy as np
import requests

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


def _normalize_to_wav(src: Path, dst: Path, tempo: float = 1.0) -> float:
    """Chuẩn hóa audio về WAV 24kHz mono 16-bit PCM (hỗ trợ điều chỉnh nhẹ tốc độ không méo tiếng)."""
    cmd = [FFMPEG, "-y", "-v", "error", "-i", str(src)]
    if abs(tempo - 1.0) > 0.015:
        t_clamped = max(0.7, min(1.4, tempo))
        cmd += ["-af", f"atempo={t_clamped:.3f}"]
    cmd += ["-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(dst)]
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


# =====================================================================
# ENGINE 1: EDGE-TTS (Hỗ trợ Pitch + Rate + WordBoundary + Multilingual)
# =====================================================================
async def _edge_stream_once(sentence: str, voice: str, rate: str, pitch: str, out_mp3: Path) -> list[dict]:
    sig = inspect.signature(edge_tts.Communicate.__init__)
    kwargs = {"rate": rate}
    if "pitch" in sig.parameters:
        kwargs["pitch"] = pitch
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
        raise RuntimeError("Không nhận được âm thanh từ Edge-TTS.")
    out_mp3.write_bytes(bytes(audio_buf))
    return words


def _synth_edge_chunk(sentence: str, voice: str, speed_pct: int, pitch_hz: int, out_mp3: Path) -> list[dict]:
    rate_str = f"{max(-35, min(40, int(speed_pct))):+d}%"
    pitch_str = f"{max(-20, min(20, int(pitch_hz))):+d}Hz"
    last_err = ""
    for attempt in range(4):
        out_mp3.unlink(missing_ok=True)
        try:
            words = _run_async(_edge_stream_once(sentence, voice, rate_str, pitch_str, out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 0:
                return words
        except Exception as e:
            last_err = str(e)[-260:]
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Edge-TTS lỗi ở câu «{sentence}»: {last_err}")


# =====================================================================
# ENGINE 2: FPT.AI TTS (Giọng 3 miền Việt Nam cực thật)
# =====================================================================
def _synth_fpt_chunk(sentence: str, voice_id: str, speed_pct: int, api_key: str, out_mp3: Path) -> None:
    if not api_key or not api_key.strip():
        raise RuntimeError("Chưa nhập FPT.AI API Key (đăng ký miễn phí tại console.fpt.ai).")

    text_payload = sentence.strip()
    if len(text_payload) < 4:
        text_payload = text_payload + " ..."
    fpt_speed = max(-3, min(3, round(speed_pct / 10.0)))

    headers = {
        "api-key": api_key.strip(),
        "speed": str(fpt_speed),
        "voice": voice_id,
    }
    resp = requests.post(
        "https://api.fpt.ai/hmi/tts/v5",
        data=text_payload.encode("utf-8"),
        headers=headers,
        timeout=30,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"FPT.AI HTTP {resp.status_code}: {resp.text[:220]}")

    data = resp.json()
    if data.get("error", 0) != 0 or not data.get("async"):
        raise RuntimeError(f"FPT.AI từ chối yêu cầu: {data.get('message', data)}")

    audio_url = data["async"]
    for _ in range(22):
        time.sleep(0.75)
        try:
            dl = requests.get(audio_url, timeout=20)
            if dl.status_code == 200 and len(dl.content) > 600:
                out_mp3.write_bytes(dl.content)
                return
        except Exception:
            pass
    raise RuntimeError("FPT.AI quá thời gian chờ tải file âm thanh. Hãy thử lại.")


# =====================================================================
# ENGINE 3: VIETTEL AI TTS (Giọng 3 miền Review TikTok)
# =====================================================================
def _synth_viettel_chunk(sentence: str, voice_id: str, speed_pct: int, token: str, out_mp3: Path) -> None:
    if not token or not token.strip():
        raise RuntimeError("Chưa nhập Viettel AI Token (lấy tại viettelai.vn).")

    vt_speed = round(max(0.8, min(1.2, 1.0 + speed_pct / 100.0)), 2)
    payload = {
        "text": sentence.strip(),
        "voice": voice_id,
        "speed": vt_speed,
        "without_filter": False,
        "tts_return_option": 3,
        "timeout": 60000,
        "token": token.strip(),
    }
    resp = requests.post(
        "https://viettelai.vn/tts/speech_synthesis",
        json=payload,
        headers={"Content-Type": "application/json"},
        timeout=45,
    )
    ctype = (resp.headers.get("Content-Type") or "").lower()
    if resp.status_code == 200 and ("audio" in ctype or "octet-stream" in ctype) and len(resp.content) > 600:
        out_mp3.write_bytes(resp.content)
        return
    raise RuntimeError(f"Viettel AI lỗi (HTTP {resp.status_code}): {resp.text[:250]}")


# =====================================================================
# ENGINE 4: ELEVENLABS AI (Giọng AI cảm xúc tự nhiên nhất thế giới)
# =====================================================================
def fetch_elevenlabs_voices(api_key: str) -> dict[str, str]:
    """Tải toàn bộ danh sách giọng có sẵn & giọng Clone trong tài khoản ElevenLabs."""
    if not api_key or not api_key.strip():
        raise RuntimeError("Vui lòng nhập ElevenLabs API Key trước.")
    resp = requests.get(
        "https://api.elevenlabs.io/v1/voices",
        headers={"xi-api-key": api_key.strip()},
        timeout=20,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Không lấy được danh sách giọng ElevenLabs (HTTP {resp.status_code}): {resp.text[:200]}")
    out = {}
    for v in resp.json().get("voices", []):
        name = v.get("name", "Voice")
        cat = v.get("category", "")
        label = f"{name} ({cat})" if cat else name
        out[label] = v["voice_id"]
    return out


def _synth_elevenlabs_chunk(
    sentence: str,
    voice_id: str,
    api_key: str,
    model_id: str,
    stability: float,
    similarity: float,
    style_val: float,
    out_mp3: Path,
) -> None:
    if not api_key or not api_key.strip():
        raise RuntimeError("Chưa nhập ElevenLabs API Key (đăng ký miễn phí tại elevenlabs.io).")

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id.strip()}"
    headers = {
        "xi-api-key": api_key.strip(),
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }
    payload = {
        "text": sentence.strip(),
        "model_id": model_id,
        "voice_settings": {
            "stability": round(float(stability), 2),
            "similarity_boost": round(float(similarity), 2),
            "style": round(float(style_val), 2),
            "use_speaker_boost": True,
        },
    }
    resp = requests.post(url, json=payload, headers=headers, timeout=45)
    if resp.status_code == 200 and len(resp.content) > 600:
        out_mp3.write_bytes(resp.content)
        return
    try:
        detail = resp.json().get("detail", resp.text[:250])
    except Exception:
        detail = resp.text[:250]
    raise RuntimeError(f"ElevenLabs lỗi (HTTP {resp.status_code}): {detail}")


# =====================================================================
# ENGINE 5: PIPER OFFLINE (Windows cục bộ)
# =====================================================================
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


# =====================================================================
# ĐIỀU PHỐI TỔNG HỢP GIỌNG ĐỌC + MỐC KARAOKE + NGHE THỬ
# =====================================================================
def create_voice_with_timings(
    text: str,
    engine: str,
    voice_id: str,
    speed_pct: int,
    pause_sec: float,
    out_wav: Path,
    pitch_hz: int = 0,
    api_key: str = "",
    eleven_cfg: Optional[dict] = None,
    auto_fallback_piper: bool = True,
    progress: Optional[Callable[[int, int], None]] = None,
) -> tuple[float, list[dict]]:
    sentences = split_sentences(text)
    if not sentences:
        raise RuntimeError("Lời thoại rỗng sau khi làm sạch.")

    el = eleven_cfg or {}
    wav_chunks: list[tuple[Path, float]] = []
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

            elif engine == "fpt":
                raw_mp3 = work_dir / f"fpt_{i:03d}.mp3"
                _synth_fpt_chunk(sent, voice_id, speed_pct, api_key, raw_mp3)
                dur = _normalize_to_wav(raw_mp3, norm_wav)

            elif engine == "viettel":
                raw_mp3 = work_dir / f"vt_{i:03d}.mp3"
                _synth_viettel_chunk(sent, voice_id, speed_pct, api_key, raw_mp3)
                dur = _normalize_to_wav(raw_mp3, norm_wav)

            elif engine == "elevenlabs":
                raw_mp3 = work_dir / f"el_{i:03d}.mp3"
                _synth_elevenlabs_chunk(
                    sentence=sent,
                    voice_id=voice_id,
                    api_key=api_key,
                    model_id=el.get("model_id", "eleven_flash_v2_5"),
                    stability=el.get("stability", 0.45),
                    similarity=el.get("similarity", 0.78),
                    style_val=el.get("style", 0.35),
                    out_mp3=raw_mp3,
                )
                tempo = max(0.8, min(1.3, 1.0 + speed_pct / 100.0))
                dur = _normalize_to_wav(raw_mp3, norm_wav, tempo=tempo)

            else:
                raw_mp3 = work_dir / f"edge_{i:03d}.mp3"
                try:
                    raw_words = _synth_edge_chunk(sent, voice_id, speed_pct, pitch_hz, raw_mp3)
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

            # Tạo nhịp nghỉ tự nhiên (hơi dài hơn sau câu cảm thán/hỏi, có dao động nhẹ)
            if i < len(sentences) - 1:
                jitter = random.uniform(-0.03, 0.04) if pause_sec >= 0.1 else 0.0
                extra = 0.06 if sent.endswith(("?", "!")) else 0.0
                gap = max(0.0, pause_sec + extra + jitter)
            else:
                gap = 0.18

            wav_chunks.append((norm_wav, gap))
            segments.append({
                "text": sent,
                "start": cursor,
                "end": cursor + dur,
                "words": shifted_words,
            })
            cursor += dur + gap

        with wave.open(str(out_wav), "wb") as out_wf:
            out_wf.setnchannels(1)
            out_wf.setsampwidth(2)
            out_wf.setframerate(SAMPLE_RATE)
            for wf_path, gap_sec in wav_chunks:
                with wave.open(str(wf_path), "rb") as in_wf:
                    out_wf.writeframes(in_wf.readframes(in_wf.getnframes()))
                if gap_sec > 0:
                    out_wf.writeframes(b"\x00\x00" * int(SAMPLE_RATE * gap_sec))

    with wave.open(str(out_wav), "rb") as check_wf:
        total_dur = check_wf.getnframes() / float(check_wf.getframerate())
    return total_dur, segments


def synth_preview_wav(
    sample_text: str,
    engine: str,
    voice_id: str,
    speed_pct: int,
    pitch_hz: int = 0,
    api_key: str = "",
    eleven_cfg: Optional[dict] = None,
    eq_preset: str = "TikTok Review (Sáng & Nổi bật)",
) -> bytes:
    """Tạo đoạn âm thanh ngắn nghe thử ngay tại giao diện (đã qua xử lý EQ)."""
    sents = split_sentences(sample_text)
    snippet = sents[0] if sents else "Xin chào mọi người, hôm nay mình sẽ review nhanh một món đồ cực kỳ đáng mua nhé!"
    if len(snippet) > 150:
        snippet = snippet[:150]

    with tempfile.TemporaryDirectory(prefix="prev_") as tmp_str:
        raw_wav = Path(tmp_str) / "raw.wav"
        fin_wav = Path(tmp_str) / "fin.wav"
        create_voice_with_timings(
            text=snippet,
            engine=engine,
            voice_id=voice_id,
            speed_pct=speed_pct,
            pause_sec=0.15,
            out_wav=raw_wav,
            pitch_hz=pitch_hz,
            api_key=api_key,
            eleven_cfg=eleven_cfg,
            auto_fallback_piper=False,
        )
        mix_voice_and_bgm(raw_wav, fin_wav, eq_preset=eq_preset)
        return fin_wav.read_bytes()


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


def _build_vocal_eq_chain(eq_preset: str, voice_volume: float) -> str:
    base = "[0:a]aresample=44100,aformat=channel_layouts=stereo,"
    if "Podcast" in eq_preset:
        return (
            base
            + "highpass=f=70,equalizer=f=170:t=q:w=1.1:g=4.0,equalizer=f=2800:t=q:w=1.3:g=1.8,"
            + f"acompressor=threshold=-19dB:ratio=3.2:attack=5:release=70:makeup=2.2,alimiter=limit=0.95,volume={voice_volume:.2f}[v]"
        )
    if "Kể chuyện" in eq_preset:
        return (
            base
            + "highpass=f=80,equalizer=f=240:t=q:w=1.2:g=2.5,equalizer=f=6500:t=q:w=1.5:g=-1.5,"
            + f"acompressor=threshold=-20dB:ratio=2.2:attack=10:release=90:makeup=1.6,alimiter=limit=0.95,volume={voice_volume:.2f}[v]"
        )
    if "Nguyên bản" in eq_preset:
        return base + f"volume={voice_volume:.2f}[v]"
    # Mặc định: TikTok Review (Sáng & Nổi bật)
    return (
        base
        + "highpass=f=90,equalizer=f=220:t=q:w=1.2:g=2.2,equalizer=f=3400:t=q:w=1.2:g=3.2,"
        + f"acompressor=threshold=-17dB:ratio=3.5:attack=4:release=55:makeup=2.4,alimiter=limit=0.95,volume={voice_volume:.2f}[v]"
    )


def mix_voice_and_bgm(
    voice_wav: Path,
    out_wav: Path,
    bgm_path: Optional[Path] = None,
    bgm_volume: float = 0.12,
    voice_volume: float = 1.15,
    eq_preset: str = "TikTok Review (Sáng & Nổi bật)",
    enable_sfx: bool = False,
    sfx_hook: bool = False,
    sfx_cta_start: Optional[float] = None,
) -> float:
    with wave.open(str(voice_wav), "rb") as wf:
        dur = wf.getnframes() / float(wf.getframerate())

    with tempfile.TemporaryDirectory(prefix="mix_") as tmp_str:
        work_dir = Path(tmp_str)
        cmd = [FFMPEG, "-y", "-v", "error", "-i", str(voice_wav)]
        filter_parts: list[str] = [_build_vocal_eq_chain(eq_preset, voice_volume)]
        mix_labels: list[str] = ["[v]"]
        in_idx = 1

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
            filter_parts.append(f"[{in_idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.55[sfx1]")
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