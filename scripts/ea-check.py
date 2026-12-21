#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Validate or build a clean local EA candidate. Never pushes an image."""
import argparse
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.2.0-beta.1"
IMAGE = "buzz-unraid:" + VERSION


def run(*args):
    print("+", *args, flush=True)
    subprocess.run(args, cwd=ROOT, check=True)


def read(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-only", action="store_true")
    args = parser.parse_args()
    py = sys.executable
    if read("git", "status", "--porcelain"):
        parser.error("Use a clean checkout with the candidate committed")
    rev = read("git", "rev-parse", "HEAD")
    if not ET.parse(ROOT / "scripts/early-access.xml.in").findtext("Repository").endswith(":" + VERSION):
        parser.error("EA template and candidate version disagree")
    run(py, "-B", "scripts/check-public-files.py")
    run(py, "-B", "-m", "unittest", "discover", "-s", "tests")
    run("node", "--test", "tests/test_status.mjs")
    for script in sorted((ROOT / "rootfs/opt/noVNC/app").glob("buzz-*.js")):
        run("node", "--check", str(script.relative_to(ROOT)))
    run(py, "-B", "scripts/dependency.py", "key")
    if args.source_only:
        print("PASS: source checks only")
        return
    missing = [x for x in ("docker", "sh", "google-chrome") if not shutil.which(x)]
    if platform.system() != "Linux" or missing:
        parser.error("Linux build host required. Missing tools: " + ", ".join(missing))
    run("docker", "info", "--format", "{{.OSType}}")
    run("docker", "compose", "config", "--quiet")
    run("docker", "compose", "-f", "compose.yaml", "-f", "compose.nvidia.yaml", "config", "--quiet")
    run("env", "RENDER_NODE=/dev/dri/renderD128", "RENDER_GID=109", "BUZZ_VULKAN=intel",
        "docker", "compose", "-f", "compose.yaml", "-f", "compose.vulkan.yaml", "config", "--quiet")
    run(py, "scripts/test-toolbar.py")
    run("sh", "scripts/check-build-context.sh")
    run(py, "scripts/dependency.py", "build", "--bootstrap", "--revision", rev,
        "--version", VERSION, "--image", IMAGE)
    run("sh", "scripts/smoke-test.sh", IMAGE)
    run(py, "scripts/dependency.py", "layer-proof", "--image", IMAGE)
    reference = json.loads((ROOT / "release-output/dependency-reference.json").read_text())
    run("sh", "scripts/image-records.sh", reference["image"], "dependency-output")
    run("sh", "scripts/image-records.sh", IMAGE, "release-output")
    print("PASS: local image checks. Complete source collection, hardware and release review separately.")


if __name__ == "__main__":
    main()
