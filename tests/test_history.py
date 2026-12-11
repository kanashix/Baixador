import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from history import HISTORY_LIMIT, load_history, save_history
from app import Baixador


class DownloadHistoryTest(unittest.TestCase):
    def test_queue_update_records_only_completed_jobs(self):
        job = SimpleNamespace(status="queued")
        row = Mock()
        app = SimpleNamespace(rows={id(job): row}, record_history=Mock())
        for status in ("queued", "running", "failed", "canceled"):
            job.status = status
            Baixador.update_row(app, job)
        app.record_history.assert_not_called()
        job.status = "done"
        Baixador.update_row(app, job)
        app.record_history.assert_called_once_with(job)

    def test_missing_file_and_private_round_trip(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "baixador" / "historico.json"
            self.assertEqual(load_history(path), [])
            mega = "https://mega.nz/file/abcd1234#" + "A" * 43
            recent = [("https://bunkr.sk/a/example", "Bunkr"), (mega, "MEGA")]
            save_history(path, recent)
            self.assertEqual(load_history(path), recent)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_load_keeps_only_the_latest_valid_distinct_links(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "historico.json"
            urls = [f"https://bunkr.sk/a/example{i}" for i in range(HISTORY_LIMIT + 2)]
            path.write_text(json.dumps([urls[0], 1, "also-invalid", *urls]), encoding="utf-8")
            self.assertEqual(load_history(path), [(url, "Bunkr") for url in urls[:HISTORY_LIMIT]])


if __name__ == "__main__":
    unittest.main()
