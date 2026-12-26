# SPDX-License-Identifier: MIT
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("beta", ROOT / "scripts/beta.py")
beta = importlib.util.module_from_spec(spec)
spec.loader.exec_module(beta)


class BetaTests(unittest.TestCase):
    def test_prereleases_only(self):
        notes = (ROOT / "docs/BETA.md").read_text(encoding="utf8")
        version, body = beta.candidate(notes)
        self.assertRegex(version, r"-(beta|rc)\.")
        for value in ["0.5.0-rc.1", "0.2.0-beta.4"]:
            self.assertEqual(beta.candidate("# v" + value + "\n" + body)[0], value)
        for value in ["1.0.0", "1.0.0-rc.0", "latest", "1.0.0-beta.2 extra", "1.0.0-beta.0"]:
            with self.assertRaises(ValueError):
                beta.candidate("# v" + value + "\n" + body)

    def test_public_beta_matches_version_build_and_revision(self):
        version, sha = "1.0.0-beta.1", "a" * 40
        blob = json.dumps({"config": {"Labels": {"org.opencontainers.image.version": version,
                                                "org.opencontainers.image.revision": sha}}}).encode()
        config = "sha256:" + hashlib.sha256(blob).hexdigest()
        manifest = json.dumps({"config": {"digest": config}}).encode()
        for channel, local, revision in [(manifest, config, sha), (b"old", config, sha),
                                         (manifest, "other", sha), (manifest, config, "old")]:
            responses = [io.BytesIO(data) for data in (b'{"token":"test"}', manifest, channel, blob)]
            with patch.object(beta, "urlopen", side_effect=responses), patch.object(beta, "run", return_value=local):
                if (channel, local, revision) == (manifest, config, sha):
                    self.assertEqual(beta.public_digest("ghcr.io/example/app", version, revision),
                                     "sha256:" + hashlib.sha256(manifest).hexdigest())
                else:
                    with self.assertRaises(ValueError):
                        beta.public_digest("ghcr.io/example/app", version, revision)
