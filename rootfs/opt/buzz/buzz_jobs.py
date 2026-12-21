# SPDX-License-Identifier: MIT
"""Session-only counters for the native Qt queue. No paths or media metadata."""
import math
import time
import os
import shutil

COUNTERS = ("queued", "finished", "failed", "cancelled", "skipped")
OUTCOMES = COUNTERS[1:]
COUNTERS += ("export_warnings",)
PHASES = ("idle", "starting", "downloading", "transcribing")
MOUNTS = {"input": "/input", "uploads": "/uploads", "output": "/output", "config": "/config"}


class Jobs:
    def __init__(self):
        self.pending = set()
        self.export_warnings = 0
        self.started = None
        self.active = None
        self.phase = "idle"
        self.percent = None
        self.totals = dict.fromkeys(OUTCOMES, 0)

    def queue(self, uid):
        if self.active != uid:
            self.pending.add(uid)

    def update(self, uid, phase, fraction=None):
        if uid != self.active and uid not in self.pending:
            return
        if self.active not in (None, uid):
            return
        self.pending.discard(uid)
        if self.active is None:
            self.started = time.monotonic()
        self.active = uid
        self.phase = phase
        self.percent = None
        if type(fraction) in (float, int) and 0 <= fraction <= 1 and math.isfinite(fraction):
            self.percent = int(fraction * 100)

    def export_warning(self, uid):
        if uid == self.active or uid in self.pending:
            self.export_warnings += 1

    def end(self, uid, outcome):
        if uid == self.active:
            self.active = None
            self.started = None
            self.phase = "idle"
            self.percent = None
        elif uid in self.pending:
            self.pending.remove(uid)
        else:
            return
        self.totals[outcome] += 1

    def snapshot(self):
        elapsed = int(time.monotonic() - self.started) if self.started is not None else 0
        return dict(self.totals, elapsed=elapsed, export_warnings=self.export_warnings, queued=len(self.pending), phase=self.phase, percent=self.percent)


def public_jobs(value):
    data = value if isinstance(value, dict) else {}
    counts = {k: data[k] if type(data.get(k)) is int and 0 <= data[k] <= 9999999 else 0
              for k in (*COUNTERS, "elapsed")}
    phase = data.get("phase")
    percent = data.get("percent")
    return dict(counts, phase=phase if phase in PHASES else "idle",
                percent=percent if type(percent) is int and 0 <= percent <= 100 else None)


def storage_checks():
    result = {}
    for key, path in MOUNTS.items():
        try:
            mode = os.R_OK if key == "input" else os.W_OK
            if not os.access(path, mode | os.X_OK) or not os.path.isdir(path):
                result[key] = "check"
            elif key != "input" and shutil.disk_usage(path).free < 1024 ** 3:
                result[key] = "low"
            else:
                result[key] = "ok"
        except OSError:
            result[key] = "check"
    return result
