import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from studio_all_in_one import gdrive_batch_engine as eng


class TestGDriveBatchEngineQA(unittest.TestCase):
    def test_01_extract_folder_id(self):
        self.assertEqual(
            eng.extract_folder_id("https://drive.google.com/drive/folders/1Q7djOh4EkYHmgqG0yIDd1m96wBD1DKcT?usp=drive_link"),
            "1Q7djOh4EkYHmgqG0yIDd1m96wBD1DKcT",
        )
        self.assertEqual(
            eng.extract_folder_id("https://drive.google.com/drive/folders/1BF-qDOehq_1qTK46SXtBp14mvMbM_ppl?usp=sharing"),
            "1BF-qDOehq_1qTK46SXtBp14mvMbM_ppl",
        )
        self.assertEqual(eng.extract_folder_id("bad url"), "")

    def test_02_parse_and_natural_sort(self):
        raw = [
            {"name": "10.mp4", "stt": eng.parse_stt_from_name("10.mp4")},
            {"name": "2.mp4", "stt": eng.parse_stt_from_name("2.mp4")},
            {"name": "592.mp4", "stt": eng.parse_stt_from_name("592.mp4")},
            {"name": "1.mp4", "stt": eng.parse_stt_from_name("1.mp4")},
            {"name": "5. san pham.mp4", "stt": eng.parse_stt_from_name("5. san pham.mp4")},
        ]
        ordered = [x["name"] for x in eng.sort_video_items(raw)]
        self.assertEqual(ordered, ["1.mp4", "2.mp4", "5. san pham.mp4", "10.mp4", "592.mp4"])

    def test_03_mp4_integrity_validation(self):
        with tempfile.TemporaryDirectory() as td:
            p_html = Path(td) / "fake.mp4"
            p_html.write_bytes(b"<!DOCTYPE html><html>Google Drive virus scan</html>" + b"a" * 20000)
            self.assertFalse(eng.is_valid_mp4(p_html))

            p_small = Path(td) / "tiny.mp4"
            p_small.write_bytes(b"\x00\x00\x00\x18ftypmp42")
            self.assertFalse(eng.is_valid_mp4(p_small))

            p_ok = Path(td) / "real.mp4"
            p_ok.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 25000)
            self.assertTrue(eng.is_valid_mp4(p_ok))

    def test_04_srt_formatting_vietnamese(self):
        with tempfile.TemporaryDirectory() as td:
            srt_p = Path(td) / "out.srt"
            ok = eng.write_srt_segments(
                [{"start": 0.2, "end": 2.8, "text": "Nước giặt D-nee thơm dịu lành tính cho bé yêu"}],
                max_dur=10.0,
                srt_path=srt_p,
            )
            self.assertTrue(ok)
            content = srt_p.read_text(encoding="utf-8")
            self.assertIn("00:00:00,200 --> 00:00:02,800", content)
            self.assertIn("Nước giặt D-nee", content)

    def test_05_pillow_watermark_png(self):
        with tempfile.TemporaryDirectory() as td:
            wm_p = Path(td) / "wm.png"
            ok = eng.render_watermark_png("Gia Đình Su Đô", wm_p)
            self.assertTrue(ok)
            self.assertGreater(wm_p.stat().st_size, 200)

    def test_06_idempotent_upload_skip_and_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            p_ok = Path(td) / "1.mp4"
            p_ok.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 25000)

            mock_svc = MagicMock()
            mock_svc.files().list().execute.return_value = {"files": [{"id": "EXISTING_1", "name": "1.mp4"}]}

            ok_s, act_s, _ = eng.upload_drive_video_idempotent(p_ok, "DST_FOLDER_123456", "1.mp4", svc=mock_svc, overwrite=False)
            self.assertTrue(ok_s)
            self.assertEqual(act_s, "skipped")

            mock_svc.files().update().execute.return_value = {"id": "EXISTING_1", "name": "1.mp4", "webViewLink": "https://drive.google.com/file/d/EXISTING_1/view"}
            with patch("googleapiclient.http.MediaFileUpload", MagicMock()):
                ok_u, act_u, _ = eng.upload_drive_video_idempotent(p_ok, "DST_FOLDER_123456", "1.mp4", svc=mock_svc, overwrite=True)
            self.assertTrue(ok_u)
            self.assertEqual(act_u, "updated")

    def test_07_worker_graceful_stop(self):
        ev = threading.Event()
        ev.set()
        mock_svc = MagicMock()
        started = eng.start_batch_worker(
            [{"id": "f1", "name": "1.mp4", "stt": 1}],
            "1BF-qDOehq_1qTK46SXtBp14mvMbM_ppl",
            {"mode": "fast_postfx"},
            stop_event=ev,
            service_override=mock_svc,
        )
        self.assertTrue(started)
        for _ in range(30):
            if not eng.is_batch_running():
                break
            time.sleep(0.05)
        st = eng.load_batch_state()
        self.assertEqual(st.get("status"), "stopped")


if __name__ == "__main__":
    unittest.main(verbosity=2)
