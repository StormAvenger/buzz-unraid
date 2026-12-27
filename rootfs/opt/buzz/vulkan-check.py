# SPDX-License-Identifier: MIT
"""Run a local public speech fixture without exporting its transcript or logs."""
import argparse
import importlib.util
import os
from pathlib import Path
import re
import subprocess

import sys


def verified(result):
    return (result.returncode == 0 and bool(result.stdout.strip()) and
            bool(re.search(rb"using Vulkan[0-9]* backend\b", result.stderr, re.I)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("wav", type=Path)
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("Run as the desktop user with its render group, never root.")
    if os.getenv("BUZZ_VULKAN") not in ("amd", "intel"):
        parser.error("Select intel or amd first.")
    if os.getenv("BUZZ_VULKAN_CHECK_READY") != "1":
        os.execv("/opt/buzz/buzz-runtime", ["buzz-runtime", "vulkan-check", *sys.argv[1:]])
    if os.getenv("BUZZ_FORCE_CPU", "false") != "false":
        parser.error("CPU mode active. Vulkan inference was not tested.")
    package = importlib.util.find_spec("buzz")
    cli = Path(package.origin).parent / "whisper_cpp" / "whisper-cli"
    if not all(p.is_file() for p in (cli, args.model, args.wav)):
        parser.error("Missing bundled whisper-cli, local GGML model or WAV fixture.")
    try:
        result = subprocess.run([str(cli), "-m", str(args.model.resolve()),
                                 "-f", str(args.wav.resolve()), "-nt"],
                                capture_output=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired):
        parser.error("whisper-cli failed to start or timed out.")
    if not verified(result):
        parser.error("No successful transcription with a confirmed Vulkan backend.")
    print("PASS: whisper-cli selected Vulkan and returned transcription output.")


if __name__ == "__main__":
    main()
