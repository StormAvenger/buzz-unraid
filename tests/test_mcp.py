# SPDX-License-Identifier: MIT
import http.client
import subprocess
import time
from native_runtime import binary
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rootfs/opt/buzz"))
from buzz_jobs import Jobs
from buzz_mcp import Bridge, Invalid


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.config = self.path / "settings"
        self.window = type("Window", (), {"container_jobs": Jobs()})()

    def start(self, enabled=None, login="0"):
        with patch.dict(os.environ, {"WEB_AUTHENTICATION": login}):
            if enabled is None:
                os.environ.pop("BUZZ_MCP_ALLOWED", None)
            else:
                os.environ["BUZZ_MCP_ALLOWED"] = enabled
            self.bridge = Bridge({}, self.window, self.path, self.config)
        self.addCleanup(self.bridge.stop)

    def worker(self):
        child = subprocess.Popen([binary(), "serve", str(self.path), "{}"], stdin=subprocess.PIPE)
        def cleanup():
            child.stdin.close()
            child.wait(timeout=4)
        self.addCleanup(cleanup)
        for _ in range(200):
            if (self.path / "files.sock").exists():
                return
            time.sleep(.01)
        self.fail("Rust listener unavailable")

    def post(self, token="", body=b"{}", **headers):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(3)
            sock.connect(str(self.path / "files.sock"))
            client = http.client.HTTPConnection("localhost")
            client.sock = sock
            client.request("POST", "/mcp", body, {"Authorization": "Bearer " + token,
                           "Content-Type": "application/json", **headers})
            return client.getresponse().status

    def test_linux_transport_and_discovery(self):
        self.worker()
        self.start()
        token = self.bridge.configure(dict(operation="rotate", read=True, submit=True))["token"]
        body = json.dumps({"jsonrpc":"2.0","id":1,"method":"tools/list"}).encode()
        headers = {}
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(3)
            sock.connect(str(self.path / "files.sock"))
            client = http.client.HTTPConnection("localhost")
            client.sock = sock
            client.request("POST", "/mcp", body, {
                "Authorization": "Bearer " + token, "Content-Type": "application/json", **headers})
            response = client.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(len(json.loads(response.read())["result"]["tools"]), 8)
        self.bridge.configure(dict(operation="disable"))
        self.assertFalse(self.bridge.sock.exists())
        self.assertFalse(self.bridge.marker.exists())

    def test_default_available_but_idle(self):
        self.start()
        status = self.bridge.configure({"operation": "status"})
        self.assertTrue(status["ready"])
        self.assertFalse(status["enabled"])
        self.assertIsNone(self.bridge.server)
        self.assertFalse(self.bridge.sock.exists())
        self.assertFalse(self.bridge.marker.exists())
        self.assertFalse(self.config.exists())

    def test_admin_off_overrides_login_and_saved_policy(self):
        self.config.write_text(json.dumps(dict(digest="a"*64, read=True, submit=True)))
        for flag in ("off", "0", "false", "invalid"):
            self.start(flag, login="1")
            self.assertFalse(self.bridge.ready)
            self.assertIsNone(self.bridge.server)
            self.assertIsNone(self.bridge.policy)
            with self.assertRaises(Invalid):
                self.bridge.configure({"operation": "rotate"})
            self.assertTrue(self.config.exists())

    def test_boundary_and_revocation(self):
        self.start()
        self.worker()
        self.assertEqual(self.post(), 404)
        key = self.bridge.configure(dict(operation="rotate", read=True))["token"]
        self.assertNotIn(key, self.config.read_text())
        self.assertNotIn("token", self.bridge.configure(dict(operation="status")))
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.post(), 401)
        self.assertEqual(self.post(key, Origin="https://example.org"), 403)
        self.assertEqual(self.post(key, b"x"*16385), 413)
        self.assertEqual(self.post(key, b'{"jsonrpc":"2.0","method":"notifications/initialized"}'), 202)
        settings = self.bridge.configure(dict(operation="permissions", submit=True))
        self.assertNotIn("token", settings)
        self.assertFalse(settings["read"])
        self.assertTrue(self.bridge.authorized(self.bridge.policy, "Bearer " + key))
        other = self.bridge.configure(dict(operation="rotate"))["token"]
        self.assertEqual(self.post(key), 401)
        self.bridge.configure(dict(operation="disable"))
        self.assertEqual(self.post(other), 404)
        self.assertFalse(self.config.exists())

    def test_recent_jobs_private(self):
        self.start("off")
        jobs = self.window.container_jobs
        jobs.remote["job-id"] = "queued"
        jobs.queue("job-id")
        cmd = dict(invoke="status", job="job-id")
        jobs.update("job-id", "transcribing", 0.5)
        self.assertEqual(self.bridge.desktop(cmd)["percent"], 50)
        self.assertNotIn("job-id", json.dumps(jobs.snapshot()))
        jobs.end("job-id", "finished")
        self.assertEqual(self.bridge.desktop(cmd)["state"], "finished")
        with self.assertRaises(Invalid):
            self.bridge.desktop(dict(invoke="status", job="unknown"))
