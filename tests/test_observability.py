# SPDX-License-Identifier: MIT
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('observability', ROOT / 'rootfs/opt/buzz/buzz_observability.py')
status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(status)


class ObservabilityTests(unittest.TestCase):
    def test_status_write_failure_preserves_previous_snapshot_and_recovers(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "public.json"
            self.assertTrue(status.write_json(path, {"seq": 1}))
            with patch.object(Path, "replace", side_effect=OSError("full")):
                self.assertFalse(status.write_json(path, {"seq": 2}))
            self.assertEqual(list(path.parent.iterdir()), [path])
            self.assertEqual(json.loads(path.read_text()), {"seq": 1})
            self.assertTrue(status.write_json(path, {"seq": 3}))

    def test_readiness_requires_same_process_and_recent_event_loop(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(status.ui_ready(21, root), (False, False))
            status.write_json(root / 'heartbeat.json', {'pid': 21, 'cpu_mode': True})
            self.assertEqual(status.ui_ready(21, root), (True, True))
            self.assertFalse(status.ui_ready(22, root)[0])
            os.utime(root / 'heartbeat.json', (time.time() - 25,) * 2)
            self.assertFalse(status.ui_ready(21, root)[0])
            (root / 'heartbeat.json').write_text('not json')
            self.assertFalse(status.ui_ready(21, root)[0])

    def test_web_patch_fails_atomically_and_inherits_desktop_auth(self):
        spec = importlib.util.spec_from_file_location('webpatch', ROOT / 'scripts/patch-web-ui.py')
        web = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(web)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'noVNC'
            for relative, old, _ in web.PATCHES:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('a') as f:
                    f.write(old + '\n')
            web.patch(root)
            server = (root / '../base/etc/nginx/default_site.conf').read_text()
            self.assertIn('location = /buzz-status.json', server)
            self.assertNotIn('auth_request off', server)
            self.assertIn('alias /dev/shm/buzz-status/public.json;', server)
            before = {p: p.read_bytes() for p in Path(directory).rglob('*') if p.is_file()}
            with self.assertRaises(ValueError):
                web.patch(root)
            self.assertEqual(before, {p: p.read_bytes() for p in before})


if __name__ == '__main__':
    unittest.main()
