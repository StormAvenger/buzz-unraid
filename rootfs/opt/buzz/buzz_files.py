# SPDX-License-Identifier: MIT
"""Scoped file operations for the single-user Buzz workspace."""
from contextlib import contextmanager
import ctypes
import errno
import hashlib
from itertools import islice
import os
from pathlib import Path
import re
import shutil
import stat
import uuid
from buzz_download import Download

ROOTS = ("input", "uploads", "output")
MEDIA = set("wav flac mp3 aac m4a oga ogg opus wma mp4 webm mkv mov avi mpeg mpg m4v".split())
TEXT = {"txt", "srt", "vtt", "md", "csv", "json"}
AUDIO = {"wav", "mp3", "flac", "ogg", "opus", "m4a", "aac"}
TRASH = ".buzz-trash"
MAX_BATCH = 200
MAX_ZIP = 256 * 1024 * 1024
MAX_COPY = 4 * 1024 ** 3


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


def rename_exclusive(source, target):
    if os.name == "nt":
        os.rename(source, target)
        return
    # Never fall back to replacing an existing destination on network shares.
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    if rename(-100, os.fsencode(source), -100, os.fsencode(target), 1):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


UNSUPPORTED = {errno.EINVAL, errno.ENOSYS, errno.EOPNOTSUPP, errno.ENOTSUP}


def move_new(source, target):
    try:
        return rename_exclusive(source, target)
    except OSError as error:
        if error.errno not in UNSUPPORTED:
            raise
    # Some FUSE shares reject RENAME_NOREPLACE. link creates a new name
    # exclusively, without copying data or ever replacing an existing file.
    before = source.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise Invalid("This share cannot safely move folders. Use the host file manager.")
    try:
        os.link(source, target, follow_symlinks=False)
    except OSError as error:
        if error.errno in UNSUPPORTED or error.errno == errno.EPERM:
            raise Invalid("Share rejected safe rename and hard links. Use the host file manager.") from error
        raise
    # A failed second step may leave both names. Never remove the destination
    # on error, since another writer may have replaced it in the meantime.
    try:
        if not (os.path.samestat(before, target.lstat()) and os.path.samestat(before, source.lstat())):
            raise Invalid("File identity changed. Check both locations before retrying.")
        source.unlink()
    except OSError as error:
        raise Invalid("Linked but could not finish moving. Check both locations before retrying.") from error


def describe(path, key=None):
    name = component(path.name)
    info = path.lstat()
    folder = stat.S_ISDIR(info.st_mode)
    if not (folder or stat.S_ISREG(info.st_mode)) or (os.name == "nt" and path.is_junction()):
        raise Invalid("Only ordinary files and directories are supported.")
    # An opaque change detector prevents actions on stale selections.
    tag = hashlib.sha256(str((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
                              info.st_ctime_ns, name)).encode()).hexdigest()
    ext = path.suffix[1:].lower() if not folder else ""
    return dict(key=key or name, name=name, folder=folder, stamp=tag,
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


def transfer(src, dst, size):
    # Fresh streams only. Both descriptor offsets advance on partial copies.
    remaining = size
    if hasattr(os, "copy_file_range"):
        while remaining:
            try:
                count = os.copy_file_range(src.fileno(), dst.fileno(), min(remaining, 8 << 20))
            except OSError as exc:
                if exc.errno not in UNSUPPORTED and exc.errno not in (errno.EXDEV, errno.EPERM):
                    raise
                break
            if not count:
                break
            remaining -= count
    if remaining:
        # Cross-mount and unsupported share fallback.
        buf = memoryview(bytearray(min(remaining, 128 << 10)))
        while remaining:
            count = src.readinto(buf[:remaining])
            if not count:
                raise Invalid("A file changed during transfer.")
            dst.write(buf[:count])
            remaining -= count
    if src.read(1):
        raise Invalid("A file changed during transfer.")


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


@contextmanager
def selected(parent, entry, trash):
    if not isinstance(entry, dict):
        raise Invalid("Invalid selection.")
    key = component(entry.get("key"))
    if trash:
        if not re.fullmatch("[0-9a-f]{32}", key):
            raise Invalid("Invalid trash entry.")
        with directory(parent / TRASH, (key,)) as slot:
            contents = list(islice(slot.iterdir(), 2))
            if len(contents) != 1:
                raise Invalid("Trash entry needs manual review.")
            yield checked(contents[0], entry)
    else:
        yield checked(parent / key, entry)


def checked(path, entry):
    item = describe(path)
    if entry.get("stamp") != item["stamp"]:
        raise Invalid("Selection changed. Refresh before continuing.")
    return path, item


def listing(parent, trash):
    rows, skipped = [], 0
    if trash and not (parent / TRASH).exists():
        return dict(rows=[], skipped=0)
    with _listing_dir(parent, trash) as base, os.scandir(base) as entries_iter:
        for entry in entries_iter:
            if entry.name.startswith("."):
                continue
            p = Path(entry.path)
            if len(rows) + skipped >= 10000:
                raise Invalid("This folder exceeds 10,000 entries. Use the desktop file manager.")
            try:
                if trash:
                    if not re.fullmatch("[0-9a-f]{32}", p.name):
                        raise Invalid()
                    with directory(p) as slot:
                        entries = list(islice(slot.iterdir(), 2))
                        if len(entries) != 1:
                            raise Invalid()
                        rows.append(describe(entries[0], p.name))
                else:
                    rows.append(describe(p))
            except (OSError, ValueError):
                skipped += 1
    return dict(rows=rows, skipped=skipped)


@contextmanager
def _listing_dir(parent, trash):
    if trash:
        with directory(parent / TRASH) as folder:
            yield folder
    else:
        yield parent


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
                return dict(**listing(folder, request.get("trash") is True),
                            free=shutil.disk_usage(folder).free, roots=list(self.roots))
            if op == "mkdir" and parts[0] != "input":
                (folder / component(request.get("name"))).mkdir()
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
            with self.folder(dest) as target:
                for i, entry in enumerate(items):
                    try:
                        with selected(folder, entry, op in ("restore", "purge")) as (path, item):
                            self.change(op, folder, path, target, item, names[i] if op == "rename" else None)
                        if op in ("restore", "purge"):
                            with directory(folder / TRASH) as bin_dir:
                                try:
                                    (bin_dir / entry["key"]).rmdir()
                                except OSError:
                                    pass
                    except (OSError, ValueError) as exc:
                        errors.append(dict(index=i, message=failure(exc)))
            return dict(done=len(items) - len(errors), errors=errors)

    def change(self, op, parent, path, target, item, name):
        if op != "copy" and self.busy():
            raise Invalid("Wait for active and queued jobs to finish.")
        if op == "trash":
            (parent / TRASH).mkdir(mode=0o700, exist_ok=True)
            with directory(parent / TRASH) as bin_dir:
                key = uuid.uuid4().hex
                (bin_dir / key).mkdir(mode=0o700)
                try:
                    with directory(bin_dir / key) as slot:
                        move_new(path, slot / item["name"])
                except Exception:
                    # Only clean up an empty slot. Preserve the original failure.
                    try:
                        (bin_dir / key).rmdir()
                    except OSError:
                        pass
                    raise
        elif op == "purge":
            # Never recursively erase a tree. Nonempty folders must be restored first.
            if item["folder"]:
                path.rmdir()
            else:
                path.unlink()
        elif op == "copy":
            if item["folder"] or item["size"] > MAX_COPY:
                raise Invalid("Copy individual files up to 4 GiB each.")
            tmp = target / (".buzz-copy-" + uuid.uuid4().hex)
            with reader(path, item) as src, tmp.open("xb") as out:
                try:
                    transfer(src, out, item["size"])
                    out.flush()
                    os.fsync(out.fileno())
                    out.close()
                    move_new(tmp, target / item["name"])
                finally:
                    out.close()
                    tmp.unlink(missing_ok=True)
        else:
            move_new(path, target / (component(name) if op == "rename" else item["name"]))

    def read(self, parent, parts, entries, op):
        files = []
        for entry in entries:
            with selected(parent, entry, False) as (path, item):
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
