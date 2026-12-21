#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Bundle version-specific, isolated Unraid templates without guessing a GPU group."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def bundle(version, destination):
    if not re.fullmatch(r"\d+\.\d+\.\d+-(?:beta|rc)\.\d+", version):
        raise ValueError("Only beta and RC images may use these profiles")
    image = "ghcr.io/stormavenger/buzz-unraid:" + version
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for hardware in ("nvidia", "cpu"):
            for secure in (False, True):
                cmd = [sys.executable, str(ROOT / "scripts/local-template.py"),
                       "--image", image, "--hardware", hardware]
                if secure:
                    cmd.append("--secure")
                data = subprocess.check_output(cmd)
                xml = ET.fromstring(data)
                if xml.findtext("Repository") != image or xml.findtext("TemplateURL"):
                    raise ValueError("Unexpected template target")
                suffix = "-https" if secure else ""
                archive.writestr(f"my-Buzz-EA-{hardware}{suffix}.xml", data)
        archive.write(ROOT / "docs/EA-TESTING.md", "README.md")
        archive.write(ROOT / "docs/WORKSPACE.md", "WORKSPACE.md")
        archive.write(ROOT / "docs/FILES.md", "FILES.md")
        archive.write(ROOT / "docs/VULKAN.md", "VULKAN.md")
        archive.write(ROOT / "scripts/local-template.py", "scripts/local-template.py")
        archive.write(ROOT / "scripts/early-access.xml.in", "scripts/early-access.xml.in")
        archive.writestr("IMAGE.txt", image + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    bundle(args.version, args.destination)
