# SPDX-License-Identifier: MIT
"""Select a Mesa driver before Buzz snapshots the worker environment."""
import os
from pathlib import Path
import re
import subprocess
import sys


def configure(env, directory=Path("/usr/share/vulkan/icd.d")):
    vendor = env.get("BUZZ_VULKAN", "off")
    if vendor == "off" or env.get("BUZZ_FORCE_CPU", "false") != "false":
        return
    drivers = {"intel": "intel", "amd": "radeon"}
    if vendor not in drivers:
        raise SystemExit("BUZZ_VULKAN must be off, intel or amd")
    files = list(directory.glob(drivers[vendor] + "_icd*.json"))
    if len(files) == 1:
        env.update(VK_DRIVER_FILES=str(files[0]), VK_ICD_FILENAMES=str(files[0]))
        try:
            summary = subprocess.check_output(
                ["vulkaninfo", "--summary"], env=env, timeout=15,
                stderr=subprocess.DEVNULL, text=True, errors="replace")
            for block in re.split(r"(?m)^\s*GPU\d+\s*:", summary):
                if not re.search(r"deviceType.*(DISCRETE|INTEGRATED)_GPU", block):
                    continue
                model = re.search(r"(?m)^\s*deviceName[ \t]*=[ \t]*(.+)$", block)
                print(f"[Buzz] {vendor} Vulkan device detected. Select Whisper.cpp for files.")
                return model[1].strip()[:96] if model else ""
        except (OSError, subprocess.SubprocessError):
            pass
    env["BUZZ_FORCE_CPU"] = "true"
    env["BUZZ_VULKAN_FALLBACK"] = "1"
    print("[Buzz] Vulkan unavailable. Check render node and SUP_GROUP_IDS. Using CPU.")


if __name__ == "__main__":
    model = configure(os.environ)
    os.environ["BUZZ_PROBE_STATE"] = "fallback" if os.getenv("BUZZ_VULKAN_FALLBACK") == "1" else (
        "vulkan" if os.getenv("BUZZ_FORCE_CPU", "false") == "false" else "cpu")
    subprocess.Popen([sys.executable, "/opt/buzz/buzz_observability.py", str(os.getpid())],
                     env=dict(os.environ, BUZZ_PROBE_MODEL=model or ""))
    sys.stdout.flush()
    os.execv(sys.executable, [sys.executable, "-m", "buzz"])
