# SPDX-License-Identifier: MIT
import json
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

jobs = runpy.run_path(str(Path(__file__).resolve().parents[1] / "rootfs/opt/buzz/buzz_jobs.py"))


class JobsTests(unittest.TestCase):
    def test_session_events(self):
        model = jobs["Jobs"]()
        model.queue("recording")
        model.queue("recording")
        model.queue("other")
        self.assertEqual(model.snapshot()["queued"], 2)
        model.update("recording", "downloading", 0.25)
        self.assertEqual(model.snapshot()["percent"], 25)
        model.update("recording", "transcribing", 0.65)
        model.end("other", "cancelled")
        self.assertEqual(model.snapshot()["percent"], 65)
        model.end("recording", "finished")
        model.end("recording", "failed")
        model.update("recording", "starting")
        result = model.snapshot()
        self.assertNotIn("recording", json.dumps(result))
        self.assertEqual(result, {"phase": "idle", "percent": None, "queued": 0, "elapsed": 0, "export_warnings": 0, "finished": 1,
                                  "failed": 0, "skipped": 0, "cancelled": 1})

    @patch("time.monotonic", side_effect=[2.0, 40.0])
    def test_time_and_export_failure(self, clock):
        model = jobs["Jobs"]()
        model.queue("id")
        model.update("id", "starting")
        model.update("id", "transcribing", 0.1)
        self.assertEqual(model.snapshot()["elapsed"], 38)
        model.export_warning("id")
        model.end("id", "finished")
        self.assertEqual(model.snapshot()["elapsed"], 0)
        self.assertEqual(model.snapshot()["export_warnings"], 1)
        self.assertEqual(model.snapshot()["finished"], 1)

    def test_retry_and_missing_progress(self):
        model = jobs["Jobs"]()
        for outcome in ("failed", "skipped", "finished"):
            model.queue("id")
            model.update("id", "transcribing", float("nan"))
            self.assertIsNone(model.snapshot()["percent"])
            model.end("id", outcome)
            self.assertEqual(model.snapshot()[outcome], 1)

    def test_safe_snapshot(self):
        for raw in [None, [], {"phase": "private", "queued": -1, "finished": True, "percent": 500,
                               "path": "/config/private", "error": "private"}]:
            self.assertEqual(jobs["public_jobs"](raw), jobs["Jobs"]().snapshot())

    @patch("os.access", return_value=True)
    @patch("os.path.isdir", return_value=True)
    @patch("shutil.disk_usage")
    def test_storage_states(self, usage, directory, access):
        usage.return_value.free = 850
        self.assertEqual(jobs["storage_checks"]()["output"], "low")
        self.assertEqual(jobs["storage_checks"]()["input"], "ok")
        usage.side_effect = OSError("private")
        self.assertEqual(jobs["storage_checks"]()["config"], "check")
        access.return_value = False
        self.assertEqual(jobs["storage_checks"]()["input"], "check")
