# SPDX-License-Identifier: MIT
"""Qt callbacks and file descriptor transport for the Rust workspace."""
from array import array
from contextlib import ExitStack
import errno
import json
import os
import socket
import subprocess

from buzz_download import Download

ROOTS = ("input", "uploads", "output")
RUNTIME = "/opt/buzz/buzz-runtime"


class Invalid(ValueError):
    pass


def failure(error):
    if isinstance(error, Invalid):
        return str(error)
    if isinstance(error, FileExistsError):
        return "Name already in use."
    if isinstance(error, FileNotFoundError):
        return "Item disappeared. Refresh this folder."
    if isinstance(error, PermissionError):
        return "Check share permissions."
    if isinstance(error, OSError):
        reason = {
            errno.EROFS: "Share is read-only. Check the container mount.",
            errno.ENOSPC: "No space or free file entries on the destination disk.",
            errno.EXDEV: "Cannot move across filesystems. Use the host file manager.",
            errno.ENOTEMPTY: "Folder is not empty.",
            errno.EIO: "Storage I/O error. Check the host logs.",
        }.get(error.errno)
        if reason:
            return reason
        if error.errno in errno.errorcode:
            return f"Storage rejected the operation ({errno.errorcode[error.errno]}). Check the share."
    return "Operation unavailable. Check storage, permissions and filesystem support."


def error(data):
    if "errno" in data:
        return OSError(data["errno"], "Storage operation failed")
    return Invalid(data["error"])


class Workspace:
    def __init__(self, roots, busy=lambda: False, review=None):
        self.roots = {k: os.fspath(v) for k, v in roots.items() if k in ROOTS}
        self.busy = busy
        self.review = review

    def request(self, request):
        # Roots are server-owned. Never merge client input into the envelope.
        payload = json.dumps({"roots": self.roots, "request": request},
                             ensure_ascii=False, separators=(",", ":")).encode()
        with ExitStack() as channels:
            receiver, sender = socket.socketpair()
            channels.enter_context(receiver)
            channels.enter_context(sender)
            with subprocess.Popen([RUNTIME, "files"], env={}, stdin=subprocess.PIPE,
                                  stdout=sender, stderr=subprocess.DEVNULL) as child:
                sender.close()
                try:
                    child.stdin.write(payload + b"\n")
                    child.stdin.flush()
                    result = self.receive(receiver, child.stdin, request)
                except BaseException:
                    child.kill()
                    raise
                return result

    def receive(self, sock, reply, request):
        # One busy check immediately before each mutation. SCM_RIGHTS carries
        # validated files only, never paths to reopen after the worker exits.
        with ExitStack() as held:
            inputs = []
            while True:
                marker, ancillary, flags, _ = sock.recvmsg(
                    1, socket.CMSG_SPACE(200 * array("i").itemsize), socket.MSG_CMSG_CLOEXEC)
                for level, kind, raw in ancillary:
                    if (level, kind) == (socket.SOL_SOCKET, socket.SCM_RIGHTS):
                        for fd in array("i", raw):
                            inputs.append(held.enter_context(os.fdopen(fd, "rb")))
                if flags & socket.MSG_CTRUNC or marker not in (b"?", b"=", b"+", b"L"):
                    raise Invalid("Storage worker stopped. Refresh before retrying.")
                if marker != b"?":
                    break
                reply.write(b"1" if self.busy() else b"0")
                reply.flush()
            with sock.makefile("rb") as stream:
                raw = stream.readline(32 << 20)
            if not raw.endswith(b"\n"):
                raise Invalid("Incomplete worker response. Refresh before retrying.")
            if marker == b"L":
                return raw
            data = json.loads(raw)
            if "errno" in data or "error" in data:
                raise error(data)
            if marker == b"+":
                if not inputs or len(inputs) != len(data["items"]):
                    raise Invalid("Incomplete download. Refresh and try again.")
                download = Download(inputs, data["items"], request["op"] == "zip")
                download.stack = held.pop_all()
                return download
            for item in data.get("errors", ()):
                item["message"] = failure(error(item.pop("failure")))
            return data

    def review_paths(self, parts, entries):
        return self.request({"op": "review", "path": parts, "items": entries})["items"]

    def execute(self, request, *, serialized=False):
        data = self.request(request)
        if request.get("op") == "review":
            if not self.review:
                raise Invalid("Select supported recordings.")
            self.review(request["path"], request["items"])
            return {"review": True}
        if isinstance(data, bytes) and not serialized:
            return json.loads(data)
        return data
