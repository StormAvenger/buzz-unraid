# SPDX-License-Identifier: MIT
from concurrent.futures import ThreadPoolExecutor
import errno
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

module = runpy.run_path(str(Path(__file__).resolve().parents[1] / "rootfs/opt/buzz/buzz_exports.py"))
save_new = module["save_new"]


class ExportTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "lecture.txt"

    def save(self, name):
        return save_new(self.path, self.root, lambda f: Path(f).write_text(name))

    def test_concurrent_exports_preserve_existing(self):
        self.path.write_text("prior")
        values = ["job" + str(i) for i in range(8)]
        with ThreadPoolExecutor(max_workers=4) as executor:
            paths = list(executor.map(self.save, values))
        self.assertEqual(self.path.read_text(), "prior")
        self.assertEqual({p.read_text() for p in paths}, set(values))
        self.assertEqual(len(list(self.root.iterdir())), 9)

    def test_partial_writer_leaves_original_untouched(self):
        def incomplete(path):
            Path(path).write_text("unfinished")
            raise OSError("disk full")
        self.path.write_text("prior")
        with self.assertRaises(OSError):
            save_new(self.path, self.root, incomplete)
        self.assertEqual(list(self.root.iterdir()), [self.path])
        self.assertEqual(self.path.read_text(), "prior")

    def test_outside_target_is_rejected(self):
        with self.assertRaises(ValueError):
            save_new(self.root.parent / "wrong.txt", self.root, lambda f: self.fail())

    @patch("os.link", side_effect=OSError(errno.EOPNOTSUPP, "user share"))
    def test_non_linkable_filesystem(self, link):
        self.assertEqual(self.save("old"), self.path)
        self.assertEqual(self.save("new").name, "lecture (2).txt")
        self.assertEqual(self.path.read_text(), "old")

    def test_partial_batch_reports_error_and_keeps_work(self):
        task = NS(file_transcription_options=NS(output_formats=["txt", "srt"]),
                  output_directory=self.root, file_path="private.wav",
                  transcription_options=NS(language=None, model=None, task=None))
        def writer(path, segments, output_format):
            if output_format == "txt":
                raise OSError("sensitive details")
            Path(path).write_text(segments[0])
        with self.assertLogs(level="WARNING") as captured:
            module["export_task"](task, ["words"], lambda **kw: self.path.with_suffix(
                "." + kw["output_format"]), writer)
        self.assertTrue(task.container_export_failed)
        self.assertEqual(self.path.with_suffix(".srt").read_text(), "words")
        self.assertNotIn("sensitive", str(captured.output))
