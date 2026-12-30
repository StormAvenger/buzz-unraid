# SPDX-License-Identifier: MIT
"""One local socket behind the desktop's existing nginx authentication."""
from concurrent.futures import Future, TimeoutError
from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import queue
import socketserver
import subprocess
import threading

from buzz_files import RUNTIME, ROOTS, Workspace, Invalid, failure


def permitted(env):
    if env.get("BUZZ_FILES_ENABLED", env.get("WEB_FILE_MANAGER", "0")).lower() not in ("1", "on", "true", "yes"):
        return {}
    allowed = env.get("WEB_FILE_MANAGER_ALLOWED_PATHS", "").split(",")
    return {key: "/" + key for key in ROOTS if "/" + key in allowed}


def same_origin(headers):
    origin = headers.get("Origin", "")
    host = headers.get("Host", "")
    return (bool(host) and origin in ("http://" + host, "https://" + host)
            and headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"
            and headers.get("X-Buzz-Files") == "1"
            and headers.get("Content-Type") == "application/json")


class Handler(BaseHTTPRequestHandler):
    # The service is serial. A stalled socket must not block every later request.
    timeout = 30

    def log_message(self, *args):
        pass

    def respond(self, status, data):
        with_data = isinstance(data, (dict, bytes))
        if with_data:
            if isinstance(data, dict):
                data = json.dumps(data).encode()
            size = len(data)
        else:
            size = data.size
        try:
            self.send_response(status)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Type", "application/json" if with_data else "application/octet-stream")
            self.send_header("Content-Length", str(size))
            self.end_headers()
            if with_data:
                self.wfile.write(data)
            else:
                data.send(self.wfile, self.connection)
        finally:
            if not with_data:
                data.close()

    def do_POST(self):
        if self.path != "/buzz-files" or not same_origin(self.headers):
            return self.respond(403, {"error": "Check the browser origin and proxy Host setting."})
        try:
            length = int(self.headers.get("Content-Length", "-1"))
            if not 1 <= length <= 131072:
                raise Invalid("Request too large. Select fewer items.")
            payload = self.rfile.read(length)
            if len(payload) != length:
                raise Invalid("Incomplete file request.")
            request = json.loads(payload)
            if not isinstance(request, dict):
                raise Invalid("Invalid request.")
            if request.get("action") == "mcp":
                result = self.server.mcp.configure(request)
            else:
                result = self.server.workspace.execute(request, serialized=True)
        except (ValueError, TypeError, RecursionError, OSError) as exc:
            return self.respond(400, {"error": failure(exc)})
        self.respond(200, result)


class Reviews:
    def __init__(self):
        self.requests = queue.Queue(maxsize=1)

    def submit(self, parts, entries):
        future = Future()
        try:
            self.requests.put_nowait((parts, entries, future))
            future.result(timeout=8)
        except (TimeoutError, queue.Full):
            if future.cancel():
                raise Invalid("Desktop busy. Close any open dialog and retry.")
            raise Invalid("Check the desktop before retrying this batch.")

    def deliver(self, workspace, open_batch):
        try:
            parts, entries, future = self.requests.get_nowait()
        except queue.Empty:
            return
        if not future.set_running_or_notify_cancel():
            return
        try:
            open_batch(workspace.review_paths(parts, entries))
        except Exception:
            future.set_exception(Invalid("Close other dialogs and check that the files still exist."))
        else:
            future.set_result(True)


def install(application, window, state):
    roots = permitted(os.environ)
    if not roots:
        return
    from PyQt6.QtCore import QTimer
    from buzz.widgets.transcriber.file_transcriber_widget import FileTranscriberWidget

    class Server(socketserver.UnixStreamServer):
        # Serial execution bounds temporary storage and prevents concurrent mutations.
        def handle_error(self, request, client_address):
            print("[Buzz] File request failed or disconnected.")

    reviews = Reviews()
    jobs = window.container_jobs

    def busy():
        return jobs.active is not None or bool(jobs.pending)

    def open_batch(paths):
        if application.activeModalWidget() or any(
                isinstance(w, FileTranscriberWidget) and w.isVisible()
                for w in application.topLevelWidgets()):
            raise Invalid("Close the active dialog.")
        window.open_file_transcriber_widget(paths)

    workspace = Workspace(roots, busy, reviews.submit)
    public = Path(state) / "files.sock"
    public.unlink(missing_ok=True)
    sock = Path(state) / "control.sock"
    sock.unlink(missing_ok=True)
    server = Server(str(sock), Handler)
    server.workspace = workspace
    from buzz_mcp import Bridge
    server.mcp = Bridge(roots, window, state)
    sock.chmod(0o600)
    application._buzz_transfers = subprocess.Popen(
        [RUNTIME, "serve", str(state), json.dumps(roots)], env={},
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    application.aboutToQuit.connect(application._buzz_transfers.stdin.close)
    timer = QTimer(application)
    timer.timeout.connect(lambda: reviews.deliver(workspace, open_batch))
    if server.mcp.allowed:
        timer.timeout.connect(server.mcp.deliver)
    timer.start(200)
    application._buzz_review_timer = timer
    threading.Thread(target=server.serve_forever, daemon=True, name="buzz-files").start()
