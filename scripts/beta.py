#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Publish a reviewed beta on a protected main push, never a stable release."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.request import Request, urlopen


def candidate(text):
    title, _, body = text.partition("\n")
    match = re.fullmatch(r"# v((?:[0-9]+\.){2}[0-9]+-(?:beta|rc)\.[1-9][0-9]*)", title)
    if not match or len(match[1]) > 128 or not body.strip().startswith("**In short:**"):
        raise ValueError("Expected a beta or RC version and reviewed release notes")
    for heading in ("**Type:**", "**Should you update?**", "## What's new", "## Upgrade notes", "## Known limitations"):
        if heading not in body:
            raise ValueError("Missing release section " + heading)
    return match[1], body.strip()


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def public_digest(image, version, revision):
    repo = image.removeprefix("ghcr.io/")
    with urlopen(f"https://ghcr.io/token?service=ghcr.io&scope=repository:{repo}:pull", timeout=30) as response:
        token = json.load(response)["token"]

    def fetch(path):
        req = Request(f"https://ghcr.io/v2/{repo}/{path}", headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.docker.distribution.manifest.v2+json, application/vnd.oci.image.manifest.v1+json"})
        with urlopen(req, timeout=30) as response:
            return response.read()

    manifest = fetch("manifests/" + version)
    if manifest != fetch("manifests/beta"):
        raise ValueError("Public beta and version differ")
    config = json.loads(manifest)["config"]["digest"]
    if config != run("docker", "image", "inspect", "--format", "{{.Id}}", image + ":" + version):
        raise ValueError("Published image differs from the tested build")
    blob = fetch("blobs/" + config)
    if "sha256:" + hashlib.sha256(blob).hexdigest() != config:
        raise ValueError("Invalid image configuration")
    labels = json.loads(blob)["config"]["Labels"]
    if (labels.get("org.opencontainers.image.version") != version or
            labels.get("org.opencontainers.image.revision") != revision):
        raise ValueError("Incorrect image labels")
    return "sha256:" + hashlib.sha256(manifest).hexdigest()


def main():
    version, body = candidate(Path("docs/BETA.md").read_text(encoding="utf8"))
    if len(sys.argv) == 1:
        print("beta=" + version)
        return
    env = os.environ
    tag = "v" + version
    sha = env["GITHUB_SHA"]
    repo = env["GITHUB_REPOSITORY"]
    if (env["GITHUB_EVENT_NAME"] != "push" or env["GITHUB_REF"] != "refs/heads/main"
            or env["RELEASE_TAG"] != tag or env["VERSION"] != version
            or run("gh", "api", f"repos/{repo}/commits/main", "--jq", ".sha") != sha):
        raise ValueError("Publish only the current reviewed main beta")
    url = "https://github.com/" + repo
    dep = json.loads(Path("release-output/dependency-image.json").read_text())
    assets = url + "/releases/download/" + tag
    if sys.argv[1] == "create":
        digest = "Pending publication"
    elif sys.argv[1] == "verify":
        digest = public_digest(env["IMAGE"], version, sha)
        body = body.replace(" Wait for image publication to finish.", "")
    else:
        raise ValueError("Unknown action")
    notes = Path(env["RUNNER_TEMP"]) / "beta-notes.md"
    notes.write_text(f"""{body}

## Security

[Security summary]({assets}/SECURITY-SUMMARY.md) and [image scan]({assets}/image-scan.json) are attached during publication.

<details>
<summary>Technical details</summary>

- Image `{env['IMAGE']}:{version}` — {digest}
- Revision `{sha}`
- Dependency `{dep['image']}`
- [Matching sources]({dep['sources']}) for `{dep['key']}`
- [Container checks and publication]({url}/actions/runs/{env['GITHUB_RUN_ID']})

</details>
""", encoding="utf8")
    if sys.argv[1] == "verify":
        run("gh", "release", "edit", tag, "--notes-file", str(notes))
        return
    tags = run("gh", "api", "--paginate", f"repos/{repo}/tags?per_page=100",
               "--jq", ".[] | [.name,.commit.sha] | @tsv")
    existing = dict(line.split("\t") for line in tags.splitlines())
    if tag in existing and existing[tag] != sha:
        raise ValueError("Never reuse a tag at a different commit")
    if tag not in existing:
        run("gh", "api", "--method", "POST", f"repos/{repo}/git/refs",
            "-f", "ref=refs/tags/" + tag, "-f", "sha=" + sha)
    if subprocess.run(["gh", "release", "view", tag], stdout=subprocess.DEVNULL).returncode:
        run("gh", "release", "create", tag, "--verify-tag", "--prerelease", "--latest=false",
            "--title", "Buzz " + version + " Early Access", "--notes-file", str(notes))


if __name__ == "__main__":
    main()
