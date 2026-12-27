# SPDX-License-Identifier: MIT
"""Bounded local flight history. Never ingest application logs."""
import json
import os
from pathlib import Path
import tempfile
import time

FIELDS = {
    'desktop': 'starting ready delayed stopped',
    'gpu': 'checking disabled cpu fallback vulkan available unavailable failed timeout',
    'backend': 'cuda intel amd cpu',
    'phase': 'idle starting downloading transcribing',
    'event': 'start change probe job_failed export_warning finished cancelled skipped storage_warning',
}


CHOICES = {key: tuple(values.split()) for key, values in FIELDS.items()}


def filtered(row):
    result = {k: row[k] if row.get(k) in choices else 'unknown'
              for k, choices in CHOICES.items()}
    seconds = row.get('seconds')
    result['seconds'] = seconds if type(seconds) is int and 0 <= seconds <= 315360000 else 0
    result['cpu_mode'] = row.get('cpu_mode') is True
    return result


class History:
    def __init__(self, root=Path('/config')):
        self.path = root / 'buzz-history.json'
        self.mode = os.getenv('BUZZ_HISTORY', 'normal').lower()
        self.rows = []
        self._events = None
        self.last = None
        self.counts = {}
        self.next_write = self.urgent = 0
        self.dirty = False
        self.status = 'off'
        if self.mode not in ('normal', 'errors'):
            return
        self.status = 'pending'
        try:
            with self.path.open('rb') as stream:
                rows = json.loads(stream.read(65536))
            if isinstance(rows, list):
                for row in rows[-96:]:
                    if isinstance(row, dict):
                        stamp = row.get('utc')
                        self.rows.append(dict(filtered(row), utc=stamp if type(stamp) is int else 0))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, RecursionError):
            self.status = 'unreadable'

    def observe(self, seconds, desktop, gpu, backend, cpu_mode, jobs, storage, probing):
        if self.status == 'off':
            return
        now = time.monotonic()
        warning = any(v in ('low', 'check') for v in storage.values())
        state = (desktop, gpu, backend, cpu_mode, jobs['phase'], warning, probing)
        event = 'start' if self.last is None else 'change'
        if self.last and probing and not self.last[-1]:
            event = 'probe'
        if warning and (not self.last or not self.last[-2]):
            event = 'storage_warning'
        for key, label in [('finished', 'finished'), ('cancelled', 'cancelled'),
                           ('skipped', 'skipped'), ('export_warnings', 'export_warning'),
                           ('failed', 'job_failed')]:
            value = jobs.get(key, 0)
            if value > self.counts.get(key, 0):
                event = label
            self.counts[key] = max(value, self.counts.get(key, 0))
        critical = (event in ('export_warning', 'job_failed', 'storage_warning')
                    or desktop in ('delayed', 'stopped') or gpu in ('timeout', 'failed'))
        first = self.last is None
        if (first or critical or self.mode == 'normal') and (state != self.last or event != 'change'):
            row = filtered(dict(seconds=seconds, desktop=desktop, gpu=gpu, backend=backend,
                                cpu_mode=cpu_mode, phase=jobs['phase'], event=event))
            self.rows = self.rows[-95:] + [dict(row, utc=int(time.time()))]
            self._events = None
            self.dirty = True
            if critical or event == 'probe' or desktop == 'stopped' or (
                    jobs['phase'] == 'transcribing' and self.last and self.last[4] != 'transcribing'):
                self.next_write = min(self.next_write, self.urgent)
        self.last = state
        if self.dirty and now >= self.next_write:
            self.save(now)
            if first and self.status == "saved":
                self.urgent = now

    def save(self, now):
        self.next_write, self.urgent = now + 60, now + 10
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', dir=self.path.parent, delete=False) as stream:
                tmp = stream.name
                json.dump(self.rows, stream, separators=(',', ':'))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, self.path)
            tmp = None
            self.dirty, self.status = False, 'saved'
        except OSError:
            self.status = 'write_failed'
            self.urgent = self.next_write
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    def public(self):
        if self._events is None:
            self._events = [filtered(row) for row in self.rows[-40:]]
        return {'status': self.status, 'pending': self.dirty,
                'events': [row.copy() for row in self._events]}
