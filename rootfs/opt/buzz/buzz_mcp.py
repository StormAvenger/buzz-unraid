# SPDX-License-Identifier: MIT
"""Streamable HTTP adapter and Qt boundary for buzz-runtime mcp."""
from concurrent.futures import Future, TimeoutError
from hashlib import sha256
from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import queue
import secrets
import socketserver
import stat
import subprocess
import tempfile
import threading

from buzz_files import Invalid, RUNTIME


class Endpoint(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def reply(self, status, value=None):
        data = b"" if value is None else json.dumps(value).encode()
        self.send_response(status)
        if status == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        # Only nginx's internal auth subrequest uses this path. POST checks
        # again in case credentials were rotated between the two requests.
        bridge = self.server.bridge
        policy = bridge.policy
        auth = self.headers.get_all("Authorization", [])
        if self.server is bridge.server and self.path == "/verify" and policy and len(auth) == 1 and bridge.authorized(policy, auth[0]):
            return self.reply(204)
        self.reply(401)

    def do_POST(self):
        bridge = self.server.bridge
        policy = bridge.policy
        if self.server is not bridge.server or self.path != "/mcp" or not policy:
            return self.reply(404)
        if "Origin" in self.headers or "Transfer-Encoding" in self.headers:
            return self.reply(403)
        auth = self.headers.get_all("Authorization", [])
        if len(auth) != 1 or not bridge.authorized(policy, auth[0]):
            return self.reply(401)
        if self.headers.get_content_type() != "application/json":
            return self.reply(415)
        if self.headers.get("MCP-Protocol-Version", "2025-03-26") not in (
                "2025-11-25", "2025-06-18", "2025-03-26"):
            return self.reply(400)
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or len(length) > 5 or not 1 <= int(length) <= 16384:
            return self.reply(413)
        body = self.rfile.read(int(length))
        if len(body) != int(length):
            return self.reply(400)
        try:
            result = bridge.rpc(policy, body)
        except Exception:
            # No request bodies, tokens, paths or upstream exception text in logs.
            return self.reply(503)
        if bridge.policy is not policy:
            return self.reply(403)
        self.reply(202 if result is None else 200, result)


class Server(socketserver.UnixStreamServer):
    # Serial, bounded backlog. Desktop file transfers use a separate socket.
    request_queue_size = 4

    def handle_error(self, request, client_address):
        pass


class Bridge:
    def __init__(self, roots, window, state, config=Path("/config/.buzz-mcp.json")):
        self.roots = roots
        self.window = window
        self.config = config
        self.pending = queue.Queue(maxsize=1)
        self.policy = None
        self.allowed = os.getenv("BUZZ_MCP_ALLOWED", "on").lower() in ("1", "on", "yes", "true")
        self.sock = Path(state) / "mcp.sock"
        self.marker = Path(state) / "mcp.enabled"
        self.server = None
        self.ready = self.allowed
        if not self.allowed:
            return
        try:
            with config.open("rb") as stream:
                saved = json.loads(stream.read(1025))
            if (isinstance(saved, dict) and isinstance(saved.get("digest"), str)
                    and len(saved["digest"]) == 64 and saved["digest"].isascii()
                    and all(type(saved.get(k)) is bool for k in ("read", "submit"))):
                self.start()
                self.policy = saved
        except FileNotFoundError:
            pass
        except (OSError, ValueError, RuntimeError, RecursionError):
            print("[Buzz] MCP unavailable or disabled. Check settings and permissions.")

    def start(self):
        # No listener or polling thread until the user actually enables MCP.
        if self.server is not None:
            return
        self.sock.unlink(missing_ok=True)
        server = Server(str(self.sock), Endpoint)
        try:
            server.bridge = self
            server.timeout = 0.5
            self.sock.chmod(0o666)  # nginx runs under a separate container UID
            self.marker.touch()
            self.server = server
            threading.Thread(target=self.serve, args=(server,), daemon=True, name="buzz-mcp").start()
        except (OSError, RuntimeError) as exc:
            self.server = None
            server.server_close()
            self.marker.unlink(missing_ok=True)
            self.sock.unlink(missing_ok=True)
            raise OSError("MCP listener unavailable") from exc

    def serve(self, server):
        # Do not block the file manager on a slow or interrupted request at shutdown.
        with server:
            while self.server is server:
                server.handle_request()

    def stop(self):
        self.policy = None
        self.server = None
        self.marker.unlink(missing_ok=True)
        self.sock.unlink(missing_ok=True)

    @staticmethod
    def authorized(policy, header):
        scheme, _, token = header.partition(" ")
        return (scheme.lower() == "bearer" and len(token) == 64 and
                secrets.compare_digest(sha256(token.encode()).hexdigest(), policy["digest"]))

    def configure(self, request):
        # Called only by the same-origin desktop route. Never return saved secrets.
        op = request.get("operation")
        result = {}
        if op != "status":
            if not self.allowed or op not in ("rotate", "disable", "permissions"):
                raise Invalid("MCP is disabled by the container administrator.")
            if op == "disable":
                self.config.unlink(missing_ok=True)
                self.stop()
            else:
                if op == "permissions" and not self.policy:
                    raise Invalid("Enable MCP first.")
                if op == "rotate":
                    token = secrets.token_hex(32)
                    result["token"] = token
                    digest = sha256(token.encode()).hexdigest()
                else:
                    digest = self.policy["digest"]
                policy = dict(digest=digest,
                              read=request.get("read") is True,
                              submit=request.get("submit") is True)
                with tempfile.NamedTemporaryFile(mode="w", dir=self.config.parent, delete=False) as f:
                    temp = Path(f.name)
                    try:
                        json.dump(policy, f)
                        f.flush()
                        os.fsync(f.fileno())
                        self.start()
                        try:
                            temp.replace(self.config)
                        except OSError:
                            if self.policy is None:
                                self.stop()
                            raise
                    finally:
                        temp.unlink(missing_ok=True)
                self.policy = policy
        current = self.policy or {}
        return dict(result, ready=self.ready, enabled=bool(current),
                    read=current.get("read", True), submit=current.get("submit", True))

    def rpc(self, policy, body):
        context = dict(roots=self.roots, read=policy["read"], submit=policy["submit"],
                       version=os.getenv("DOCKER_IMAGE_VERSION", "dev"))
        data = json.dumps(context).encode() + b"\n" + body
        result = json.loads(subprocess.check_output(
            [RUNTIME, "mcp"], input=data, timeout=5, env={}, stderr=subprocess.DEVNULL))
        if not result or "qt" not in result:
            return result
        try:
            value = self.invoke(policy, result["qt"])
            text, failed = json.dumps(value), False
        except Invalid as exc:
            text, failed = str(exc), True
        return {"jsonrpc": "2.0", "id": result["id"], "result": {
            "isError": failed, "content": [{"type": "text", "text": text}]}}

    def invoke(self, policy, command):
        if not policy["submit"] or self.policy is not policy:
            raise Invalid("Access revoked.")
        action = command["invoke"]
        if action in ("models", "submit"):
            from buzz.model_loader import ModelType, TranscriptionModel, WhisperModelSize
            engine = (ModelType.WHISPER_CPP if os.getenv("BUZZ_VULKAN") in ("intel", "amd")
                      else ModelType.FASTER_WHISPER)

            def local(size):
                model = TranscriptionModel(model_type=engine, whisper_model_size=WhisperModelSize(size))
                try:
                    return model, model.get_local_model_path()
                except Exception:
                    return model, None

            if action == "models":
                return dict(engine=engine.name, installed=[s for s in command["models"] if local(s)[1]])
            command["options"], command["cache"] = local(command["model"])
            if not command["cache"]:
                raise Invalid("Install this model in Buzz first.")
        future = Future()
        try:
            self.pending.put_nowait((policy, command, future))
            return future.result(timeout=6)
        except (queue.Full, TimeoutError):
            if future.cancel():
                raise Invalid("Desktop busy. Try later.")
            raise Invalid("Check the Buzz queue before retrying.")

    def deliver(self):
        # Called by the existing Qt timer, never by the socket thread.
        try:
            policy, command, future = self.pending.get_nowait()
        except queue.Empty:
            return
        if not future.set_running_or_notify_cancel():
            return
        try:
            if self.policy is not policy:
                raise Invalid("Access revoked.")
            future.set_result(self.desktop(command))
        except Invalid as exc:
            future.set_exception(exc)
        except Exception:
            future.set_exception(Invalid("Check the Buzz queue before retrying."))

    def desktop(self, cmd):
        jobs = self.window.container_jobs
        if cmd["invoke"] == "status":
            key = cmd["job"]
            if key not in jobs.remote:
                raise Invalid("Unknown or expired job.")
            if str(jobs.active) == key:
                return dict(state=jobs.phase, percent=jobs.percent)
            return dict(state=jobs.remote[key])
        if cmd["invoke"] != "submit" or jobs.active is not None or jobs.pending:
            raise Invalid("Queue busy. Wait for Buzz to become idle.")
        from buzz.transcriber.transcriber import (
            FileTranscriptionOptions, FileTranscriptionTask, OutputFormat, TranscriptionOptions)
        path = cmd["path"]
        meta = os.lstat(path)
        if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or
                (meta.st_dev, meta.st_ino) != (cmd["dev"], cmd["ino"])):
            raise Invalid("Recording changed. List files again.")
        task = FileTranscriptionTask(
            transcription_options=TranscriptionOptions(model=cmd["options"]),
            file_transcription_options=FileTranscriptionOptions(
                file_paths=[path], output_formats=set(OutputFormat)),
            file_path=path, model_path=cmd["cache"], output_directory="/output")
        self.window.add_task(task)
        key = str(task.uid)
        if len(jobs.remote) >= 64:
            jobs.remote.pop(next(iter(jobs.remote)))
        jobs.remote[key] = "queued"
        return dict(job=key, state="queued")
