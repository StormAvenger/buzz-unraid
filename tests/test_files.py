# SPDX-License-Identifier: MIT
import errno
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import shutil
import socket
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile
from concurrent.futures import Future

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/opt/buzz"))
from buzz_files import transfer, Workspace, Invalid, component
from buzz_file_service import Handler, Reviews, permitted, same_origin


class FileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.build.cleanup)
        cls.helper = str(Path(cls.build.name) / "buzz-native")
        if sys.platform == "linux" and shutil.which("rustc"):
            subprocess.run(["rustc", "--edition", "2021", str(Path(__file__).resolve().parents[1]
                            / "scripts/native.rs"), "-o", cls.helper], check=True)

    def receive(self, stream):
        out = io.BytesIO()
        with stream, patch("buzz_download.HELPER", self.helper):
            stream.send(out)
            self.assertEqual(stream.size, out.tell())
        return out.getvalue()

    def test_socket_download(self):
        sender, receiver = socket.socketpair()
        with sender, receiver, self.call("download", self.rows()[1:]) as stream:
            with sender.makefile("wb") as out:
                out.write(b"headers")
                stream.send(out, sender)
            sender.shutdown(socket.SHUT_WR)
            with receiver.makefile("rb") as data:
                self.assertEqual(data.read(), b"headerssound")

    def test_partial_native_copy_then_fallback(self):
        payload = bytes(range(256)) * 1025

        def partial(src, dst, count):
            if os.lseek(src, 0, os.SEEK_CUR):
                raise OSError(errno.EXDEV, "cross-device")
            return os.write(dst, os.read(src, 37))

        path = self.here / "source"
        path.write_bytes(payload)
        with patch("os.copy_file_range", partial, create=True):
            with path.open("rb") as src, tempfile.TemporaryFile() as out:
                transfer(src, out, len(payload))
                out.seek(0)
                self.assertEqual(out.read(), payload)
        for size in (len(payload) - 1, len(payload) + 1):
            with path.open("rb") as src, tempfile.TemporaryFile() as out:
                with self.assertRaises(Invalid):
                    transfer(src, out, size)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.roots = {n: self.base / n for n in ("uploads", "input", "output")}
        for root in self.roots.values():
            root.mkdir()
        self.files = Workspace(self.roots)
        self.here = self.roots["uploads"]
        (self.here / "lecture 2.wav").write_bytes(b"sound")
        (self.here / "lecture 1.txt").write_text("Notes")
        (self.roots["input"] / "a.mp3").write_bytes(b"testing")

    def call(self, op, items=None, path=None, **more):
        return self.files.execute(dict(op=op, path=path or ["uploads"], items=items, **more))

    def rows(self, **kw):
        return sorted(self.call("list", **kw)["rows"], key=lambda r: r["name"])

    def test_scopes_and_components(self):
        for key in ["", "..", ".dir", "dir/file", "a\\b", "c:", "\0", "a\n", "x" * 256, None]:
            with self.assertRaises(Invalid):
                component(key)
        for path in [["config"], ["input", ".."], ["uploads", "x/y"], ["output", ".buzz-trash"]]:
            with self.assertRaises(Invalid):
                self.call("list", path=path)
        self.assertEqual(permitted({"WEB_FILE_MANAGER": "0", "WEB_FILE_MANAGER_ALLOWED_PATHS": "/uploads"}), {})
        self.assertEqual(permitted({"WEB_FILE_MANAGER": "1", "WEB_FILE_MANAGER_ALLOWED_PATHS": "/input,/config"}),
                         {"input": "/input"})

    def test_listing_and_text_preview(self):
        (self.here / ".hidden").touch()
        (self.here / "café.txt").write_bytes("Привет".encode())
        row = self.rows()[0]
        self.assertEqual(len(self.rows()), 3)
        with self.call("preview", [row]) as stream:
            self.assertEqual(self.receive(stream).decode(), "Привет")
        self.assertEqual(row["name"], "café.txt")

    def test_batch_move_and_folder_rename(self):
        self.call("mkdir", name="Batch")
        dest = ["uploads", "Batch"]
        result = self.call("move", self.rows()[1:], to=dest)
        self.assertEqual(result["done"], 2)
        self.assertEqual(len(self.rows(path=dest)), 2)
        self.assertEqual(self.call("rename", self.rows(), name="Reviewed")["done"], 1)
        self.assertTrue((self.here / "Reviewed" / "lecture 2.wav").is_file())

    def test_batch_rename_and_reject_conflicting_plan(self):
        with self.assertRaises(Invalid):
            self.call("rename", self.rows(), names=["lecture 2.wav", "out.txt"])
        result = self.call("rename", self.rows(), names=["part-001.txt", "part-002.wav"])
        self.assertEqual(result["done"], 2)
        self.assertEqual((self.here / "part-002.wav").read_bytes(), b"sound")

    def test_copy_from_input_does_not_modify_it(self):
        path = ["input"]
        entries = self.rows(path=path)
        for op in ("rename", "trash", "purge", "restore", "move", "mkdir"):
            with self.assertRaises(Invalid):
                self.call(op, entries, path=path, to=["output"])
        self.assertEqual(self.call("copy", entries, path=path, to=["output"])["done"], 1)
        self.assertEqual(self.rows(path=path), entries)
        self.assertEqual((self.roots["output"] / "a.mp3").read_bytes(), b"testing")

    def test_copy_partial_batch_and_no_overwrite(self):
        existing = self.roots["output"] / "lecture 1.txt"
        existing.write_text("keep")
        result = self.call("copy", self.rows(), to=["output"])
        self.assertEqual(result["done"], 1)
        self.assertEqual(result["errors"][0]["index"], 0)
        self.assertEqual(existing.read_text(), "keep")
        self.assertFalse(list(existing.parent.glob(".buzz-copy-*")))

    def test_batch_trash_restore_and_permanent_delete(self):
        self.assertEqual(self.call("trash", self.rows())["done"], 2)
        self.assertFalse(self.rows())
        lost = self.rows(trash=True)
        self.assertEqual(len(lost), 2)
        self.assertEqual(self.call("restore", lost[:1])["done"], 1)
        self.assertEqual(self.call("purge", lost[1:])["done"], 1)
        self.assertFalse(self.rows(trash=True))
        self.assertEqual(self.rows()[0]["name"], "lecture 1.txt")

    def test_purge_refuses_live_file_and_nonempty_tree(self):
        self.call("mkdir", name="Batch")
        (self.here / "Batch" / "original").touch()
        self.assertEqual(self.call("purge", self.rows())["done"], 0)
        self.call("trash", self.rows()[:1])
        self.assertEqual(self.call("purge", self.rows(trash=True))["done"], 0)
        self.call("restore", self.rows(trash=True))
        self.assertTrue((self.here / "Batch" / "original").exists())

    @unittest.skipUnless(sys.platform == "linux", "Linux renameat2 fallback")
    @patch("buzz_files.rename_exclusive", side_effect=OSError(errno.EINVAL, "unsupported"))
    def test_share_trash_restore_batch_and_conflict(self, rename):
        for i in range(20):
            (self.here / f"test-{i}.wav").write_bytes(bytes([i]))
        originals = {p.name: p.read_bytes() for p in self.here.iterdir()}
        self.assertEqual(self.call("trash", self.rows()), dict(done=22, errors=[]))
        self.assertEqual(self.rows(), [])
        existing = self.here / "lecture 2.wav"
        existing.write_bytes(b"new")
        result = self.call("restore", self.rows(trash=True))
        self.assertEqual(result["done"], 21)
        self.assertEqual(result["errors"][0]["message"], "Name already in use.")
        self.assertEqual(existing.read_bytes(), b"new")
        existing.unlink()
        self.assertEqual(self.call("restore", self.rows(trash=True))["done"], 1)
        self.assertEqual({p.name: p.read_bytes() for p in self.here.iterdir() if p.is_file()}, originals)

    def test_no_unsafe_trash_retry(self):
        items = self.rows()
        for code in (errno.EACCES, errno.EROFS, errno.EXDEV, errno.ENOSPC):
            with patch("buzz_files.rename_exclusive", side_effect=OSError(code, "private")), \
                    patch("buzz_files.os.link") as link:
                result = self.call("trash", items)
                self.assertEqual(result["done"], 0)
                self.assertNotIn("private", str(result))
                link.assert_not_called()
        self.assertEqual(self.rows(), items)

    @patch("buzz_files.rename_exclusive", side_effect=OSError(errno.EOPNOTSUPP, "unsupported"))
    def test_trash_missing_links_and_failed_unlink(self, rename):
        item = self.rows()[:1]
        with patch("buzz_files.os.link", side_effect=OSError(errno.EPERM, "denied")):
            result = self.call("trash", item)
            self.assertIn("hard links", result["errors"][0]["message"])
        self.assertEqual(self.rows(trash=True), [])

    @unittest.skipUnless(sys.platform == "linux", "Linux renameat2 fallback")
    @patch("buzz_files.rename_exclusive", side_effect=OSError(errno.ENOSYS, "unsupported"))
    def test_trash_failed_unlink_preserves_both_names(self, rename):
        item = self.rows()[:1]
        with patch.object(Path, "unlink", side_effect=PermissionError()):
            result = self.call("trash", item)
            self.assertIn("both locations", result["errors"][0]["message"])
        self.assertEqual(len(self.rows(trash=True)), 1)
        self.assertEqual((self.here / item[0]["name"]).read_text(), "Notes")

    def test_restore_conflict_stays_recoverable(self):
        self.call("trash", self.rows())
        existing = self.here / "lecture 2.wav"
        existing.write_bytes(b"newer")
        self.assertEqual(self.call("restore", self.rows(trash=True))["done"], 1)
        self.assertEqual(existing.read_bytes(), b"newer")
        self.assertEqual(len(self.rows(trash=True)), 1)

    def test_selection_change_and_active_job_guards(self):
        old = self.rows()
        (self.here / old[0]["name"]).write_text("New content")
        self.assertEqual(self.call("trash", old[:1])["done"], 0)
        self.files.busy = lambda: True
        self.assertEqual(self.call("trash", self.rows())["done"], 0)
        self.assertEqual(len(self.rows()), 2)

    def test_invalid_batches(self):
        one = self.rows()[0]
        for items in ([], [one, one], [None], [{"key": str(n)} for n in range(201)]):
            with self.assertRaises(Invalid):
                self.call("zip", items)
        with self.assertRaises(Invalid):
            self.call("move", self.rows(), to=["input"])

    def test_zip_contents_limits_and_download(self):
        if Path(self.helper).exists():
            with zipfile.ZipFile(io.BytesIO(self.receive(self.call("zip", self.rows())))) as z:
                self.assertEqual(z.read("lecture 1.txt"), b"Notes")
                self.assertEqual(z.read("lecture 2.wav"), b"sound")
        with self.call("download", self.rows()[1:]) as stream:
            self.assertEqual(self.receive(stream), b"sound")
        with patch("buzz_files.MAX_ZIP", 8):
            with self.assertRaises(Invalid):
                self.call("zip", self.rows())

    def test_links_excluded_even_as_intermediate_folder(self):
        try:
            (self.here / "linked").symlink_to(self.roots["input"], target_is_directory=True)
        except OSError:
            self.skipTest("Host cannot create a directory symlink")
        self.assertEqual(len(self.rows()), 2)
        with self.assertRaises(OSError):
            self.call("mkdir", path=["uploads", "linked"], name="blocked")
        self.assertFalse((self.roots["input"] / "blocked").exists())

    def test_batch_review_and_cancelled_requests(self):
        reviews = Reviews()
        opened = []
        self.files.review = lambda path, entries: reviews.requests.put_nowait((path, entries, Future()))
        with self.assertRaises(Invalid):
            self.call("review", self.rows())
        self.assertTrue(self.call("review", self.rows()[1:])["review"])
        reviews.deliver(self.files, opened.append)
        self.assertEqual(opened, [[str(self.here / "lecture 2.wav")]])
        cancelled = Future()
        cancelled.cancel()
        reviews.requests.put((["uploads"], self.rows()[1:], cancelled))
        reviews.deliver(self.files, opened.append)
        self.assertEqual(len(opened), 1)

    def test_origin_and_type(self):
        headers = {"Host": "local.test:8449", "Origin": "https://local.test:8449",
                   "X-Buzz-Files": "1", "Content-Type": "application/json"}
        self.assertTrue(same_origin(headers))
        for key in headers:
            self.assertFalse(same_origin({**headers, key: "incorrect"}))
        self.assertFalse(same_origin({**headers, "Sec-Fetch-Site": "cross-site"}))

    def test_http_handler_with_memory_transport(self):
        def post(origin, data, missing=0):
            body = json.dumps(data).encode()
            req = (f"POST /buzz-files HTTP/1.0\r\nHost: local.test\r\nOrigin: {origin}\r\n"
                   f"X-Buzz-Files: 1\r\nContent-Type: application/json\r\nContent-Length: {len(body)+missing}\r\n\r\n")
            out = bytearray()
            client = SimpleNamespace(makefile=lambda *_: io.BytesIO(req.encode() + body), sendall=out.extend,
                                     settimeout=lambda value: self.assertEqual(value, 30))
            Handler(client, "", SimpleNamespace(workspace=self.files))
            return bytes(out)
        request = {"op": "list", "path": ["uploads"]}
        self.assertIn(b"400 Bad Request", post("https://local.test",
                      dict(request, op="mkdir", name="partial"), missing=1))
        self.assertFalse((self.here / "partial").exists())
        self.assertIn(b"403 Forbidden", post("https://other.test", request))
        result = post("https://local.test", request)
        self.assertIn(b"Cache-Control: no-store", result)
        self.assertEqual(len(json.loads(result.split(b"\r\n\r\n")[1])["rows"]), 2)
        self.assertIn(b"400 Bad Request", post("https://local.test", {"op": "list", "path": ["config"]}))
