#!/bin/sh
# SPDX-License-Identifier: MIT
# Clean images only. No application-data mounts, environment dumps or raw logs.
set -eu
image=$1
output=$2
mkdir -p "$output"
docker run --rm --network none --user "$(id -u):$(id -g)" --entrypoint /opt/venv/bin/python \
    -v "$PWD/scripts/release-inventory.py:/inventory.py:ro" \
    -v "$PWD/$output:/release-output" "$image" /inventory.py /release-output
docker image inspect --format '{{json .Config.Labels}}' "$image" > "$output/image-labels.json"
docker image inspect --format '{{.Size}}' "$image" > "$output/image-bytes.txt"
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock:ro \
    -v "$PWD/$output:/reports" \
    ghcr.io/aquasecurity/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36 image \
    --timeout 20m --scanners vuln --list-all-pkgs --format json --output /reports/image-scan.json "$image"
python3 scripts/security-summary.py "$output/image-scan.json" "$output/SECURITY-SUMMARY.md"
python3 scripts/check-image-scan.py "$output/image-scan.json"
