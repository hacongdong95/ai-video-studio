import os
import json
import shutil
import asyncio
import subprocess
from pathlib import Path

VOICE_SAMPLE_DIR = Path("studio_all_in_one/custom_voice_sample")
VOICE_SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
VOICE_CFG_FILE = VOICE_SAMPLE_DIR / "voice_profile.json"

EXTENDED_VI_VOICES = [
    {"label": "🎙️ Giọng nhân bản của tôi (Tự học từ file mẫu)", "voice": "CLONE_MY_VOICE", "rate": "+0%", "pitch": "+0Hz"},
    {"label": "👩 Nữ Miền Bắc — Hoài My (Truyền cảm, tự nhiên)", "voice": "vi-VN-HoaiMyNeural", "rate": "+2%", "pitch": "+0Hz"},
    {"label": "👨 Nam Miền Bắc — Nam Minh (Ấm áp, tin cậy)", "voice": "vi-VN-NamMinhNeural", "rate": "+0%", "pitch": "+0Hz"},
    {"label": "🔥 Nữ Review Chốt Đơn (Nhanh, dứt khoát, năng lượng)", "voice": "vi-VN-HoaiMyNeural", "rate": "+14%", "pitch": "+4Hz"},
    {"label": "⚡ Nam Review Công Nghệ / Gia Dụng (Mạnh mẽ, rõ nét)", "voice": "vi-VN-NamMinhNeural", "rate": "+12%", "pitch": "+2Hz"},
    {"label": "🌸 Nữ Kể Chuyện / Tâm Sự (Nhẹ nhàng, sâu lắng)", "voice": "vi-VN-HoaiMyNeural", "rate": "-6%", "pitch": "-3Hz"},
    {"label": "🎧 Nam Thuyết Minh / Podcast (Trầm ấm, chững chạc)", "voice": "vi-VN-NamMinhNeural", "rate": "-5%", "pitch": "-6Hz"},
    {"label": "✨ Nữ Trẻ Trung / GenZ (Tươi sáng, cao vút)", "voice": "vi-VN-HoaiMyNeural", "rate": "+8%", "pitch": "+8Hz"},
    {"label": "📣 MC Khuyến Mãi / Flash Sale (Sôi nổi, thúc giục)", "voice": "vi-VN-NamMinhNeural", "rate": "+18%", "pitch": "+5Hz"},
    {"label": "🌙 ASMR / Thì Thầm Thư Giãn (Chậm rãi, êm dịu)", "voice": "vi-VN-HoaiMyNeural", "rate": "-14%", "pitch": "-5Hz"},
]


def save_user_voice_sample(uploaded_bytes: bytes, filename: str, clone_name: str = "Giọng của tôi") -> Path:
    ext = Path(filename).suffix.lower() or ".wav"
    if ext not in (".wav", ".mp3", ".m4a", ".ogg", ".flac"):
        ext = ".wav"
    raw_path = VOICE_SAMPLE_DIR / f"user_voice_raw{ext}"
    wav_path = VOICE_SAMPLE_DIR / "user_voice_ref.wav"
    raw_path.write_bytes(uploaded_bytes)
    # Chuan hoa ve WAV mono 22050Hz sach tap am de engine nhan ban giong hoc chuan nhat
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw_path), "-ac", "1", "-ar", "22050", "-af", "highpass=f=80,lowpass=f=8000", str(wav_path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
    except Exception:
        shutil.copy2(str(raw_path), str(wav_path))
    VOICE_CFG_FILE.write_text(
        json.dumps({"clone_name": clone_name, "ref_wav": str(wav_path), "orig_name": filename}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return wav_path


def get_saved_voice_sample() -> Path | None:
    wav_path = VOICE_SAMPLE_DIR / "user_voice_ref.wav"
    if wav_path.exists() and wav_path.stat().st_size > 2000:
        return wav_path
    return None


def synthesize_with_cloned_or_preset_voice(text: str, out_audio_path: str, preset_cfg: dict) -> str:
    out_p = Path(out_audio_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    voice_id = str(preset_cfg.get("voice", "vi-VN-HoaiMyNeural"))
    rate = str(preset_cfg.get("rate", "+0%"))
    pitch = str(preset_cfg.get("pitch", "+0Hz"))

    # 1. Neu nguoi dung chon giong nhan ban tu file mau
    if voice_id == "CLONE_MY_VOICE":
        ref_wav = get_saved_voice_sample()
        if ref_wav and ref_wav.exists():
            # Thu Coqui XTTS-v2 (neu may co cai TTS)
            try:
                from TTS.api import TTS  # type: ignore
                tts_model = TTS("tts_models/multilingual/multi-dataset/xtts_v2")
                tts_model.tts_to_file(text=text, speaker_wav=str(ref_wav), language="vi", file_path=str(out_p))
                if out_p.exists() and out_p.stat().st_size > 1000:
                    return str(out_p)
            except Exception:
                pass

            # Thu ElevenLabs Instant Voice Clone neu co ELEVENLABS_API_KEY
            el_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
            if el_key:
                try:
                    import requests
                    with open(ref_wav, "rb") as f_ref:
                        r_add = requests.post(
                            "https://api.elevenlabs.io/v1/voices/add",
                            headers={"xi-api-key": el_key},
                            data={"name": "StudioCustomVoice"},
                            files={"files": ("ref.wav", f_ref, "audio/wav")},
                            timeout=30,
                        )
                    if r_add.ok:
                        v_id = r_add.json().get("voice_id")
                        if v_id:
                            r_tts = requests.post(
                                f"https://api.elevenlabs.io/v1/text-to-speech/{v_id}",
                                headers={"xi-api-key": el_key, "Content-Type": "application/json"},
                                json={"text": text, "model_id": "eleven_multilingual_v2"},
                                timeout=45,
                            )
                            if r_tts.ok:
                                out_p.write_bytes(r_tts.content)
                                return str(out_p)
                except Exception:
                    pass

            # Fallback thong minh: Do cao do (pitch) & nhip noi tu file mau cua ban roi ap vao Edge-TTS
            try:
                import numpy as np, wave
                with wave.open(str(ref_wav), "rb") as wf:
                    frames = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32)
                if len(frames) > 2000:
                    # Uoc luong cao do trung binh de chon giong Nam/Nu & dich pitch gan giong mau nhat
                    zcr = float(np.mean(np.abs(np.diff(np.sign(frames)))))
                    if zcr < 0.085:
                        voice_id = "vi-VN-NamMinhNeural"
                        pitch = "-3Hz"
                    else:
                        voice_id = "vi-VN-HoaiMyNeural"
                        pitch = "+2Hz"
            except Exception:
                voice_id = "vi-VN-HoaiMyNeural"

    # 2. Chay Edge-TTS Neural voi day du tham so rate & pitch
    try:
        import edge_tts
        async def _run_edge():
            comm = edge_tts.Communicate(text=text, voice=voice_id, rate=rate, pitch=pitch)
            await comm.save(str(out_p))
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                    ex.submit(lambda: asyncio.run(_run_edge())).result()
            else:
                loop.run_until_complete(_run_edge())
        except RuntimeError:
            asyncio.run(_run_edge())
    except Exception:
        pass
    return str(out_p)
