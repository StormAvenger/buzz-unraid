# SPDX-License-Identifier: MIT
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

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

    @patch.object(status.subprocess, 'Popen')
    def test_lightweight_startup_modes(self, spawn):
        for env, expected in [({'BUZZ_FORCE_CPU':'true'}, 'cpu'),
                              ({'BUZZ_CUDA_PROBE':'off'}, 'disabled'),
                              ({'BUZZ_VULKAN':'intel', 'BUZZ_PROBE_STATE':'vulkan'}, 'vulkan'),
                              ({'BUZZ_VULKAN':'amd', 'BUZZ_PROBE_STATE':'fallback'}, 'fallback')]:
            with patch.dict(os.environ, env, clear=True):
                probe = status.StartupProbe()
                self.assertEqual(probe.update(10, True, {})['state'], expected)
                probe.close()
        spawn.assert_not_called()

    @patch.dict(os.environ, {}, clear=True)
    @patch.object(status.subprocess, 'Popen')
    def test_defer_until_idle_and_limit_only_probe_threads(self, spawn):
        child = spawn.return_value
        child.poll.return_value = None
        probe = status.StartupProbe()
        idle = dict(phase='idle', queued=0)
        for now, ready, jobs in [(0, False, idle), (20, True, idle),
                                 (22, True, dict(idle, queued=1)), (24, True, idle),
                                 (28, True, dict(idle, phase='transcribing')), (50, True, idle)]:
            self.assertEqual(probe.update(now, ready, jobs)['state'], 'checking')
        spawn.assert_not_called()
        self.assertEqual(probe.update(54, True, idle)['state'], 'checking')
        self.assertEqual(spawn.call_args.kwargs['env']['OMP_NUM_THREADS'], '1')
        self.assertNotIn('OMP_NUM_THREADS', os.environ)
        child.communicate.side_effect = status.subprocess.TimeoutExpired('probe', 1)
        for now in (100, 110, 120):
            self.assertEqual(probe.update(now, True, idle)['state'], 'timeout')
        child.kill.assert_called_once()
        spawn.assert_called_once()
        child.communicate.assert_called_once_with(timeout=1)

    @patch.dict(os.environ, {}, clear=True)
    @patch.object(status.subprocess, 'Popen', side_effect=OSError('resource pressure'))
    def test_failed_spawn_does_not_loop(self, spawn):
        probe = status.StartupProbe()
        for now in range(100):
            result = probe.update(now, True, dict(phase='idle', queued=0))
        spawn.assert_called_once()
        self.assertEqual(result['state'], 'failed')

    def test_probe_only_exposes_valid_display_fields(self):
        process = Mock(returncode=0)
        process.poll.return_value = 0
        for model in ('NVIDIA GeForce GTX 1080', 'Intel(R) Arc(tm) A380 Graphics', 'AMD Radeon RX 6600'):
            process.communicate.return_value = (json.dumps(dict(state='available', model=model,
                memory_mib=8192, uuid='PRIVATE', serial='PRIVATE')), None)
            self.assertEqual(status.finish_probe(process, 0, 1),
                             dict(state='available', model=model, memory_mib=8192))
        process.communicate.return_value = (json.dumps(dict(state='available',
            model='NVIDIA /config/private', memory_mib=-1)), None)
        self.assertEqual(status.finish_probe(process, 0, 1), dict(state='available'))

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

    def test_gpu_failures_never_export_raw_process_output(self):
        for output in [b'private exception /config/recording.wav', b'{"state":"checking"}', b'null',
                       b'{"state":"available","token":"secret","path":"/config/private"}']:
            process = Mock(returncode=0)
            process.poll.return_value = 0
            process.communicate.return_value = (output, None)
            result = status.finish_probe(process, 0, 1)
            self.assertEqual(set(result), {'state'})
            self.assertIn(result['state'], {'available', 'failed'})
            self.assertNotIn('secret', json.dumps(result))

    def test_gpu_probe_timeout_is_bounded_and_reaped(self):
        process = Mock()
        process.poll.return_value = None
        self.assertIsNone(status.finish_probe(process, 0, 44))
        self.assertEqual(status.finish_probe(process, 0, 46), {'state': 'timeout'})
        process.kill.assert_called_once()
        process.communicate.assert_called_once()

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
