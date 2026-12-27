# SPDX-License-Identifier: MIT
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rootfs/opt/buzz'))
from buzz_history import History


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_batch_restart_and_privacy(self):
        h = History(self.root)
        def tick(t, phase='idle'):
            with patch('buzz_history.time.monotonic', return_value=t):
                h.observe(t, 'ready', 'available', 'cuda', False,
                          dict(phase=phase, path='/private'), {}, False)
        tick(0)
        h.public()["events"][0]["private"] = True
        self.assertNotIn("private", h.public()["events"][0])
        with patch.object(h, 'save', wraps=h.save) as save:
            tick(90)
            save.assert_not_called()
            for t in range(100, 301):
                tick(t, 'idle' if t % 2 else 'starting')
            self.assertLessEqual(save.call_count, 4)
        self.assertEqual(len(h.public()["events"]), 40)
        tick(400)
        self.assertEqual(len(History(self.root).rows), 96)
        h.path.write_text('[{"event":"private","utc":100,"path":"private"}]')
        public = json.dumps(History(self.root).public())
        self.assertNotIn('private', public)
        self.assertNotIn('utc', public)

    def test_unwritable_and_disabled(self):
        h = History(self.root / 'missing')
        args = (0, 'starting', 'checking', 'cuda', False, {'phase':'idle'}, {}, False)
        h.observe(*args)
        self.assertEqual(h.status, 'write_failed')
        with patch.dict('os.environ', BUZZ_HISTORY='off'):
            off = History(self.root)
            off.observe(*args)
            self.assertFalse(off.path.exists())
