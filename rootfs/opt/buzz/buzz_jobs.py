# SPDX-License-Identifier: MIT
"""Session-only counters for the native Qt queue. No paths or media metadata."""
import math
import time

OUTCOMES = ("finished", "failed", "cancelled", "skipped")


class Jobs:
    def __init__(self):
        self.pending = set()
        self.remote = {}  # Recent MCP jobs only. Never part of diagnostics.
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
        if str(uid) in self.remote:
            self.remote[str(uid)] = outcome

    def snapshot(self):
        elapsed = int(time.monotonic() - self.started) if self.started is not None else 0
        return dict(self.totals, elapsed=elapsed, export_warnings=self.export_warnings, queued=len(self.pending), phase=self.phase, percent=self.percent)
