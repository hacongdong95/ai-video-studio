import py_compile
import re
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from studio_all_in_one import gdrive_batch_engine as eng


class TestGDriveBatchAndReelsOptQA(unittest.TestCase):
    def test_01_extract_folder_id(self):
        self.assertEqual(
            eng.extract_folder_id("https://drive.google.com/drive/folders/1Q7djOh4EkYHmgqG0yIDd1m96wBD1DKcT?usp=drive_link"),
            "1Q7djOh4EkYHmgqG0yIDd1m96wBD1DKcT",
        )
        self.assertEqual(eng.extract_folder_id("bad url"), "")

    def test_02_natural_sort_preserves_names(self):
        raw = [
            {"name": "10.mp4", "stt": eng.parse_stt_from_name("10.mp4")},
            {"name": "2.mp4", "stt": eng.parse_stt_from_name("2.mp4")},
            {"name": "1.mp4", "stt": eng.parse_stt_from_name("1.mp4")},
        ]
        self.assertEqual([x["name"] for x in eng.sort_video_items(raw)], ["1.mp4", "2.mp4", "10.mp4"])

    def test_03_perimeter_orbit_opposite_phases_never_collide(self):
        for t in (0.0, 2.5, 6.0, 12.0, 18.5):
            lx, ly = eng.compute_perimeter_xy(t, 720, 1280, 90, 90, margin_px=24, speed_px_s=95.0, phase_frac=0.0)
            wx, wy = eng.compute_perimeter_xy(t, 720, 1280, 180, 48, margin_px=24, speed_px_s=95.0, phase_frac=0.5)
            self.assertGreater(abs(lx - wx) + abs(ly - wy), 250)

    def test_04_ffmpeg_perimeter_expr_no_semicolon(self):
        xe, ye = eng.build_ffmpeg_perimeter_expr(margin_px=24, speed_px_s=95.0, phase_frac=0.5)
        self.assertNotIn(";", xe)
        self.assertNotIn(";", ye)

    def test_05_live_preview_png_9_16(self):
        opts = {
            "enable_sub": True, "enable_wm": True, "watermark_text": "Gia Đình Su Đô",
            "wm_font_size": 28, "wm_color": "#FFFFFF", "wm_stroke": 2, "wm_opacity_pct": 65,
            "enable_logo": True, "logo_scale_pct": 13, "logo_opacity_pct": 88, "logo_circular": True,
            "logo_mode": "orbit", "orbit_margin": 24, "orbit_speed": 95,
        }
        png = eng.render_batch_preview_png(opts, t_preview=3.5)
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertGreater(len(png), 5000)

    def test_06_srt_vietnamese_utf8(self):
        with tempfile.TemporaryDirectory() as td:
            srt_p = Path(td) / "out.srt"
            self.assertTrue(eng.write_srt_segments([{"start": 0.2, "end": 2.8, "text": "Nước giặt D-nee thơm dịu cho bé"}], 10.0, srt_p))
            self.assertIn("Nước giặt D-nee", srt_p.read_text(encoding="utf-8"))

    def test_07_idempotent_upload(self):
        with tempfile.TemporaryDirectory() as td:
            p_ok = Path(td) / "1.mp4"
            p_ok.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 5000)
            mock_svc = MagicMock()
            mock_svc.files().list().execute.return_value = {"files": [{"id": "EX_1", "name": "1.mp4"}]}
            ok_s, act_s, _ = eng.upload_drive_video_idempotent(p_ok, "DST_FOLDER_123456", "1.mp4", svc=mock_svc, overwrite=False)
            self.assertTrue(ok_s and act_s == "skipped")

    def test_08_worker_graceful_stop(self):
        ev = threading.Event()
        ev.set()
        self.assertTrue(eng.start_batch_worker(
            [{"id": "f1", "name": "1.mp4", "stt": 1}],
            "1BF-qDOehq_1qTK46SXtBp14mvMbM_ppl",
            {"mode": "fast_postfx"}, stop_event=ev, service_override=MagicMock(),
        ))
        for _ in range(30):
            if not eng.is_batch_running():
                break
            time.sleep(0.05)
        self.assertEqual(eng.load_batch_state().get("status"), "stopped")

    def test_09_ffmpeg_real_perimeter_render_with_audio(self):
        ff = eng.get_ffmpeg_exe()
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            in_mp4 = td_p / "test_in.mp4"
            out_mp4 = td_p / "test_out.mp4"
            r = subprocess.run(
                [ff, "-y", "-hide_banner", "-loglevel", "error",
                 "-f", "lavfi", "-i", "testsrc2=s=360x640:d=1.5",
                 "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(in_mp4)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(r.returncode, 0, f"Tao video test loi: {r.stderr}")
            ok, msg = eng.process_single_video(
                in_mp4, out_mp4,
                {
                    "mode": "fast_postfx", "enable_sub": False,
                    "enable_wm": True, "watermark_text": "GiaDinhSuDo",
                    "wm_font_size": 24, "wm_color": "#FFFFFF", "wm_stroke": 2, "wm_opacity_pct": 70,
                    "enable_logo": True, "logo_scale_pct": 14, "logo_opacity_pct": 90,
                    "logo_circular": True, "logo_mode": "orbit",
                    "orbit_margin": 16, "orbit_speed": 100,
                },
                td_p,
            )
            self.assertTrue(ok, f"FFmpeg render chay vien that bai: {msg}")
            self.assertTrue(eng.is_valid_mp4(out_mp4))

    def test_10_compile_pages_and_tab_order_before_admin(self):
        for f in ("app_studio.py", "pages/7_Drive_Video_Batch.py", "studio_all_in_one/gdrive_batch_engine.py", "studio_all_in_one/gdrive_batch_ui.py"):
            py_compile.compile(f, doraise=True)
        for fp in Path("pages").glob("*Auto_Facebook_Reels*.py"):
            py_compile.compile(str(fp), doraise=True)
        app_txt = Path("app_studio.py").read_text(encoding="utf-8")
        pos_new = app_txt.find("7_Drive_Video_Batch.py")
        self.assertGreater(pos_new, 0, "Chua dang ky 7_Drive_Video_Batch.py trong app_studio.py")
        m_adm = re.search(r"st\.Page\([^)]*Admin[^)]*\)", app_txt, flags=re.IGNORECASE)
        if m_adm:
            self.assertLess(pos_new, m_adm.start(), "Tab moi phai nam TRUOC Admin!")


if __name__ == "__main__":
    unittest.main(verbosity=2)
