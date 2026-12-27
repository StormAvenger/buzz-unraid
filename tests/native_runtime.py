# SPDX-License-Identifier: MIT
"""Build once outside the checkout for the Linux integration tests."""
import atexit
from functools import cache
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


@cache
def binary():
    if sys.platform != "linux":
        raise unittest.SkipTest("Native integration requires Linux file descriptors")
    root = Path(__file__).resolve().parents[1]
    target = tempfile.TemporaryDirectory()
    atexit.register(target.cleanup)
    subprocess.run(["cargo", "build", "--locked", "--manifest-path",
                    str(root / "scripts/runtime/Cargo.toml"), "--target-dir", target.name], check=True)
    return str(Path(target.name) / "debug/buzz-runtime")
