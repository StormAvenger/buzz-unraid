# SPDX-License-Identifier: MIT
import http.client
import io
from types import SimpleNamespace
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
from buzz_mcp import Bridge, Endpoint, Invalid


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.config = self.path / "settings"
        self.window = type("Window", (), {"container_jobs": Jobs()})()

    def start(self, enabled=True):
        with patch.dict(os.environ, {"BUZZ_MCP_ALLOWED": str(int(enabled)), "WEB_AUTHENTICATION": "0"}):
            self.bridge = Bridge({}, self.window, self.path, self.config)
        if self.bridge.ready:
            self.addCleanup(self.bridge.server.server_close)
            self.addCleanup(self.bridge.server.shutdown)

    def post(self, token="", body=b"{}", **headers):
        handler = Endpoint.__new__(Endpoint)
        handler.server = SimpleNamespace(bridge=self.bridge)
        handler.wfile = io.BytesIO()
        fields = {"Authorization": "Bearer " + token, "Content-Type": "application/json",
                  "Content-Length": str(len(body)), **headers}
        raw = "".join(f"{k}: {v}\r\n" for k, v in fields.items())
        handler.rfile = io.BytesIO(b"POST /mcp HTTP/1.0\r\n" + raw.encode() + b"\r\n" + body)
        handler.handle()
        return int(handler.wfile.getvalue().split()[1])

    def test_linux_transport_and_discovery(self):
        helper = binary()
        self.start()
        token = self.bridge.configure(dict(operation="rotate", read=True, submit=True))["token"]
        body = json.dumps({"jsonrpc":"2.0","id":1,"method":"tools/list"}).encode()
        headers = {}
        with patch("buzz_mcp.RUNTIME", helper), socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(3)
            sock.connect(str(self.path / "mcp.sock"))
            client = http.client.HTTPConnection("localhost")
            client.sock = sock
            client.request("POST", "/mcp", body, {
                "Authorization": "Bearer " + token, "Content-Type": "application/json", **headers})
            response = client.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(len(json.loads(response.read())["result"]["tools"]), 8)

    def test_default_off(self):
        self.start(False)
        self.assertFalse(self.bridge.ready)
        self.assertFalse(self.config.exists())
        with self.assertRaises(Invalid):
            self.bridge.configure({"operation": "rotate"})

    def test_boundary_and_revocation(self):
        self.start(False)
        self.bridge.ready = True
        self.assertEqual(self.post(), 404)
        key = self.bridge.configure(dict(operation="rotate", read=True))["token"]
        self.assertNotIn(key, self.config.read_text())
        self.assertNotIn("token", self.bridge.configure(dict(operation="status")))
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.post(), 401)
        self.assertEqual(self.post(key, Origin="https://example.org"), 403)
        self.assertEqual(self.post(key, b"x"*16385), 413)
        with patch.object(self.bridge, "rpc", return_value=None):
            self.assertEqual(self.post(key), 202)
        other = self.bridge.configure(dict(operation="rotate"))["token"]
        self.assertEqual(self.post(key), 401)
        self.bridge.configure(dict(operation="disable"))
        self.assertEqual(self.post(other), 404)
        self.assertFalse(self.config.exists())

    def test_recent_jobs_private(self):
        self.start(False)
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
