# SPDX-License-Identifier: MIT
"""Scoped file operations for the single-user Buzz workspace."""
from contextlib import contextmanager
import subprocess
import json
import errno
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
from buzz_download import Download

ROOTS = ("input", "uploads", "output")
MEDIA = set("wav flac mp3 aac m4a oga ogg opus wma mp4 webm mkv mov avi mpeg mpg m4v".split())
TEXT = {"txt", "srt", "vtt", "md", "csv", "json"}
AUDIO = {"wav", "mp3", "flac", "ogg", "opus", "m4a", "aac"}
MAX_BATCH = 200
MAX_ZIP = 256 * 1024 * 1024
RUNTIME = "/opt/buzz/buzz-runtime"


class Invalid(ValueError):
    pass


def component(name):
    if (not isinstance(name, str) or not name or name.startswith(".")
            or name != name.strip() or name.endswith(".")
            or re.search(r'[/\\:\x00-\x1f\x7f]', name) or len(name.encode()) > 255):
        raise Invalid("Choose a visible file or folder name without path separators.")
    return name


def location(parts, roots):
    if (not isinstance(parts, list) or not 1 <= len(parts) <= 32
            or not all(isinstance(p, str) for p in parts) or parts[0] not in roots):
        raise Invalid("Choose an available workspace folder.")
    return [component(part) for part in parts]


@contextmanager
def directory(start, parts=()):
    # On the Linux runtime every component is opened relative to a held parent.
    # The final fd stays pinned even if a share is renamed during the operation.
    if os.name == "nt":  # local Windows development fixtures
        path = Path(start)
        for part in ("", *parts):
            path = path / part
            if path.is_symlink() or path.is_junction() or not path.is_dir():
                raise NotADirectoryError()
        yield path
        return
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(start, flags)
    try:
        for part in parts:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield Path("/proc/self/fd") / str(fd)
    finally:
        os.close(fd)


@contextmanager
def worker(parent, target):
    """One Rust worker per batch. Only pass the two pinned directories."""
    src, dst = int(parent.name), int(target.name)
    with subprocess.Popen([RUNTIME, "files", str(src), str(dst)], env={},
                          pass_fds=tuple({src, dst}), stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        def send(**request):
            child.stdin.write(json.dumps(request, ensure_ascii=False).encode() + b"\n")
            child.stdin.flush()
            line = child.stdout.readline(32 << 20)
            if not line.endswith(b"\n"):
                raise Invalid("Storage worker stopped. Refresh before retrying.")
            data = json.loads(line)
            if "error" in data:
                raise Invalid(data["error"])
            if "errno" in data:
                raise OSError(data["errno"], "Storage operation failed")
            return data
        try:
            yield send
        finally:
            child.stdin.close()
            child.stdout.close()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()


def describe(path):
    name = component(path.name)
    info = path.lstat()
    folder = stat.S_ISDIR(info.st_mode)
    if not (folder or stat.S_ISREG(info.st_mode)) or (os.name == "nt" and path.is_junction()):
        raise Invalid("Only ordinary files and directories are supported.")
    # An opaque change detector prevents actions on stale selections.
    # Same fields and order as files.rs. The name is the final field.
    seconds, nanos = divmod(info.st_mtime_ns, 10**9)
    changed, fraction = divmod(info.st_ctime_ns, 10**9)
    stamp = f"{info.st_dev}:{info.st_ino}:{info.st_size}:{seconds}:{nanos}:{changed}:{fraction}:{name}"
    tag = hashlib.sha256(stamp.encode()).hexdigest()
    ext = path.suffix[1:].lower() if not folder else ""
    return dict(key=name, name=name, folder=folder, stamp=tag,
                size=0 if folder else info.st_size, modified=int(info.st_mtime),
                ext=ext, media=ext in MEDIA, preview=ext in TEXT or ext in AUDIO)


@contextmanager
def reader(path, item):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                 getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or not os.path.samestat(info, path.lstat())
                or describe(path)["stamp"] != item["stamp"]):
            raise Invalid("The file changed. Refresh and try again.")
        yield stream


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


def selected(parent, entry):
    path = parent / component(entry.get("key"))
    item = describe(path)
    if entry.get("stamp") != item["stamp"]:
        raise Invalid("Selection changed. Refresh before continuing.")
    return path, item


class Workspace:
    def __init__(self, roots, busy=lambda: False, review=None):
        self.roots = {key: Path(value) for key, value in roots.items() if key in ROOTS}
        self.busy = busy
        self.review = review

    def folder(self, parts):
        return directory(self.roots[parts[0]], parts[1:])

    def execute(self, request):
        op = request.get("op")
        parts = location(request.get("path"), self.roots)
        with self.folder(parts) as folder:
            if op == "list":
                with worker(folder, folder) as send:
                    return dict(**send(op="list", trash=request.get("trash") is True),
                                free=shutil.disk_usage(folder).free, roots=list(self.roots))
            if op == "mkdir" and parts[0] != "input":
                with worker(folder, folder) as send:
                    send(op="mkdir", name=component(request.get("name")))
                return dict(done=1, errors=[])
            items = request.get("items")
            if (not isinstance(items, list) or not 1 <= len(items) <= MAX_BATCH
                    or not all(isinstance(i, dict) and isinstance(i.get("key"), str) for i in items)
                    or len({i["key"] for i in items}) != len(items)):
                raise Invalid("Select 1 to 200 distinct items.")
            if op in ("preview", "download", "zip", "review"):
                return self.read(folder, parts, items, op)
            if op not in ("rename", "move", "copy", "trash", "restore", "purge"):
                raise Invalid("Unknown file action.")
            if parts[0] == "input" and op != "copy":
                raise Invalid("Input is read-only.")
            if op == "rename":
                names = request.get("names", [request.get("name")])
                if not isinstance(names, list) or len(names) != len(items):
                    raise Invalid("Provide a new name for every item.")
                names = [component(name) for name in names]
                if len(set(names)) != len(names):
                    raise Invalid("Choose distinct destination names.")
                if set(names).intersection(i["key"] for i in items):
                    raise Invalid("Use new names outside the original selection.")
            dest = location(request.get("to"), self.roots) if op in ("move", "copy") else parts
            if dest[0] == "input" or (op == "move" and dest[0] != parts[0]):
                raise Invalid("Move within a share or copy to a writable share.")
            errors = []
            with self.folder(dest) as target, worker(folder, target) as send:
                for i, entry in enumerate(items):
                    try:
                        if op != "copy" and self.busy():
                            raise Invalid("Wait for active and queued jobs to finish.")
                        send(op=op, item={"key": entry["key"], "stamp": entry.get("stamp")},
                             name=names[i] if op == "rename" else None)
                    except (OSError, ValueError) as exc:
                        errors.append(dict(index=i, message=failure(exc)))
            return dict(done=len(items) - len(errors), errors=errors)

    def read(self, parent, parts, entries, op):
        files = []
        for entry in entries:
            path, item = selected(parent, entry)
            if item["folder"]:
                raise Invalid("Select files only.")
            files.append((path, item))
        if op == "review":
            if not self.review or not all(i["media"] for _, i in files):
                raise Invalid("Select supported recordings.")
            self.review(parts, entries)
            return dict(review=True)
        if op == "zip":
            if sum(i["size"] for _, i in files) > MAX_ZIP:
                raise Invalid("Select up to 256 MiB per ZIP.")
            return Download(files, True, reader)
        path, item = files[0]
        if len(files) != 1 or (op == "preview" and not item["preview"]):
            raise Invalid("Choose one supported file.")
        limit = (1024 * 1024 if item["ext"] in TEXT else 32 * 1024 * 1024) if op == "preview" else MAX_ZIP
        if item["size"] > limit:
            raise Invalid("Too large for this view. Use Options > Transfer files for large downloads.")
        return Download(files, False, reader)
