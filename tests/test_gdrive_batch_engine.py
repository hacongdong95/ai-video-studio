import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from studio_all_in_one import gdrive_batch_engine as eng


class TestGDriveBatchTabQA(unittest.TestCase):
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

    def test_02_natural_sort_preserves_names(self):
        raw = [
            {"name": "10.mp4", "stt": eng.parse_stt_from_name("10.mp4")},
            {"name": "2.mp4", "stt": eng.parse_stt_from_name("2.mp4")},
            {"name": "592.mp4", "stt": eng.parse_stt_from_name("592.mp4")},
            {"name": "1.mp4", "stt": eng.parse_stt_from_name("1.mp4")},
        ]
        self.assertEqual([x["name"] for x in eng.sort_video_items(raw)], ["1.mp4", "2.mp4", "10.mp4", "592.mp4"])

    def test_03_reject_html_accept_mp4(self):
        with tempfile.TemporaryDirectory() as td:
            p_html = Path(td) / "fake.mp4"
            p_html.write_bytes(b"<!DOCTYPE html><html>Google Drive</html>" + b"a" * 20000)
            self.assertFalse(eng.is_valid_mp4(p_html))
            p_ok = Path(td) / "real.mp4"
            p_ok.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 25000)
            self.assertTrue(eng.is_valid_mp4(p_ok))

    def test_04_srt_vietnamese_utf8(self):
        with tempfile.TemporaryDirectory() as td:
            srt_p = Path(td) / "out.srt"
            self.assertTrue(eng.write_srt_segments([{"start": 0.2, "end": 2.8, "text": "Nước giặt D-nee thơm dịu cho bé"}], 10.0, srt_p))
            txt = srt_p.read_text(encoding="utf-8")
            self.assertIn("00:00:00,200 --> 00:00:02,800", txt)
            self.assertIn("Nước giặt D-nee", txt)

    def test_05_pillow_watermark_png(self):
        with tempfile.TemporaryDirectory() as td:
            wm_p = Path(td) / "wm.png"
            self.assertTrue(eng.render_watermark_png("Gia Đình Su Đô", wm_p))
            self.assertGreater(wm_p.stat().st_size, 200)

    def test_06_idempotent_upload(self):
        with tempfile.TemporaryDirectory() as td:
            p_ok = Path(td) / "1.mp4"
            p_ok.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 25000)
            mock_svc = MagicMock()
            mock_svc.files().list().execute.return_value = {"files": [{"id": "EX_1", "name": "1.mp4"}]}

            ok_s, act_s, _ = eng.upload_drive_video_idempotent(p_ok, "DST_FOLDER_123456", "1.mp4", svc=mock_svc, overwrite=False)
            self.assertTrue(ok_s and act_s == "skipped")

            mock_svc.files().update().execute.return_value = {"id": "EX_1", "name": "1.mp4", "webViewLink": "https://drive.google.com/file/d/EX_1/view"}
            with patch("googleapiclient.http.MediaFileUpload", MagicMock()):
                ok_u, act_u, _ = eng.upload_drive_video_idempotent(p_ok, "DST_FOLDER_123456", "1.mp4", svc=mock_svc, overwrite=True)
            self.assertTrue(ok_u and act_u == "updated")

    def test_07_worker_graceful_stop(self):
        ev = threading.Event()
        ev.set()
        self.assertTrue(eng.start_batch_worker(
            [{"id": "f1", "name": "1.mp4", "stt": 1}],
            "1BF-qDOehq_1qTK46SXtBp14mvMbM_ppl",
            {"mode": "fast_postfx"},
            stop_event=ev,
            service_override=MagicMock(),
        ))
        for _ in range(30):
            if not eng.is_batch_running():
                break
            time.sleep(0.05)
        self.assertEqual(eng.load_batch_state().get("status"), "stopped")

    def test_08_tab_registered_before_admin_and_reels_clean(self):
        app_txt = Path("app_studio.py").read_text(encoding="utf-8")
        pos_new = app_txt.find("7_Drive_Video_Batch.py")
        self.assertGreater(pos_new, 0, "Chua dang ky 7_Drive_Video_Batch.py trong app_studio.py")
        m_adm = re.search(r"st\.Page\([^)]*Admin[^)]*\)", app_txt, flags=re.IGNORECASE)
        if m_adm:
            self.assertLess(pos_new, m_adm.start(), "Tab moi phai nam TRUOC tab Admin!")
        for fp in Path("pages").glob("*Auto_Facebook_Reels*.py"):
            self.assertNotIn("GDRIVE_BATCH_PRO_V2", fp.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
