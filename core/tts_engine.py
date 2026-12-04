import asyncio
from pathlib import Path
import edge_tts

VOICES = {
    "Nữ miền Nam (Hoài My - tự nhiên)": "vi-VN-HoaiMyNeural",
    "Nam miền Bắc (Nam Minh - rõ ràng)": "vi-VN-NamMinhNeural",
    "Nữ tiếng Anh (Jenny - tự nhiên)": "en-US-JennyNeural",
    "Nam tiếng Anh (Guy - rõ ràng)": "en-US-GuyNeural",
}


async def _synth_async(text: str, voice_id: str, out_path: Path, rate: str = "+0%") -> None:
    communicate = edge_tts.Communicate(text=text, voice=voice_id, rate=rate)
    await communicate.save(str(out_path))


def text_to_speech_mp3(
    text: str,
    voice_label: str = "Nữ miền Nam (Hoài My - tự nhiên)",
    rate: str = "+0%",
    out_dir: str = "tmp_audio",
) -> bytes:
    clean_text = (text or "").strip()
    if not clean_text:
        raise ValueError("Vui lòng nhập nội dung chữ trước khi tạo giọng đọc.")

    voice_id = VOICES.get(voice_label, "vi-VN-HoaiMyNeural")
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    out_file = target_dir / "mc_script_voice.mp3"

    asyncio.run(_synth_async(clean_text, voice_id, out_file, rate=rate))
    return out_file.read_bytes()