# SPDX-License-Identifier: MIT
"""Bounded response streams over held, prevalidated workspace descriptors."""
from contextlib import ExitStack
import os
import select
import struct
import subprocess

HELPER = "/opt/buzz/buzz-native"


class Download:
    def __init__(self, files, zipped, reader):
        self.stack = ExitStack()
        self.zipped = zipped
        self.size = 22 if zipped else 0
        self.inputs = []
        with ExitStack() as opened:
            for path, item in files:
                src = opened.enter_context(reader(path, item))
                name = item["name"].encode()
                self.inputs.append((src, name, item["size"]))
                # ZIP32 stored entry: local header, descriptor and central entry.
                self.size += item["size"] + (92 + 2 * len(name) if zipped else 0)
            self.stack = opened.pop_all()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self.stack.close()

    def send(self, dst, connection=None):
        if not self.zipped:
            src, _, remaining = self.inputs[0]
            if remaining and hasattr(connection, "sendfile"):
                dst.flush()
                if connection.sendfile(src, count=remaining) != remaining:
                    raise OSError("Short download")
                return
            while remaining:
                block = src.read(min(remaining, 128 * 1024))
                if not block:
                    raise OSError("Short download")
                dst.write(block)
                remaining -= len(block)
            return

        # No filenames in argv, no shell, no credentials or user environment.
        manifest = b"".join(struct.pack("<BII", len(name), src.fileno(), size) + name
                            for src, name, size in self.inputs)
        with subprocess.Popen([HELPER, "zip"], env={}, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              pass_fds=tuple(src.fileno() for src, _, _ in self.inputs)) as child:
            try:
                with child.stdin:
                    child.stdin.write(manifest)
                remaining = self.size
                while remaining:
                    if not select.select([child.stdout], [], [], 30)[0]:
                        raise OSError("ZIP read timeout")
                    block = os.read(child.stdout.fileno(), min(remaining, 128 * 1024))
                    if not block:
                        raise OSError("Incomplete ZIP")
                    remaining -= len(block)
                    dst.write(block)
                if child.wait(timeout=5):
                    raise OSError("ZIP worker failed")
            finally:
                if child.poll() is None:
                    child.kill()
