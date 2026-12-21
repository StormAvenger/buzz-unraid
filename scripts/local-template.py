#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Generate an Unraid template for an image built locally instead of GHCR."""
import argparse
from pathlib import Path
import sys
import re
import xml.etree.ElementTree as ET

def configure(root, hardware, node=None, group=None, secure=False):
    fields = {item.get("Target"): item for item in root.findall("Config")}
    params = root.find("ExtraParams")
    if hardware != "nvidia":
        params.text = params.text.replace("--runtime=nvidia ", "")
        root.remove(fields["NVIDIA_VISIBLE_DEVICES"])
        root.remove(fields["NVIDIA_DRIVER_CAPABILITIES"])
    if hardware in ("intel", "amd"):
        if not re.fullmatch(r"/dev/dri/renderD[0-9]+", node or ""):
            raise ValueError("Specify one /dev/dri/renderD device")
        if not group or not re.fullmatch(r"[1-9][0-9]*", group):
            raise ValueError("Specify the non-root numeric render group")
        params.text += f" --device={node}:{node}"
        fields["SUP_GROUP_IDS"].text = group
        fields["BUZZ_VULKAN"].text = hardware
        root.find("Requires").text = "Experimental Vulkan. Use Whisper.cpp with the mapped render device."
    elif hardware == "cpu":
        fields["BUZZ_FORCE_CPU"].text = "true"
        root.find("Requires").text = "CPU mode on amd64. No GPU required."
    if secure:
        fields["BUZZ_WEB_MODE"].text = "secure"
        root.find("WebUI").text = "https://[IP]:[PORT:5800]/"
        root.remove(fields["5801"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="buzz-unraid:dev")
    parser.add_argument("--hardware", choices=("nvidia", "intel", "amd", "cpu"), default="nvidia")
    parser.add_argument("--node")
    parser.add_argument("--group")
    parser.add_argument("--secure", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    tree = ET.parse(root / "scripts/early-access.xml.in")
    tree.getroot().find("Repository").text = args.image
    # Keep this generated development template independent of the public feed.
    tree.getroot().find("TemplateURL").text = ""
    try:
        configure(tree.getroot(), args.hardware, args.node, args.group, args.secure)
    except ValueError as exc:
        parser.error(str(exc))
    ET.indent(tree, space="  ")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    tree.write(sys.stdout, encoding="unicode", xml_declaration=True)
