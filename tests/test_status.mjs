// SPDX-License-Identifier: MIT
import test from 'node:test';
import assert from 'node:assert/strict';
import { buildDiagnostics } from '../rootfs/opt/noVNC/app/buzz-status.js';

test('diagnostics exclude unknown fields and raw logs at every level', () => {
    const privateValue = '/config/private-recording.wav';
    const report = buildDiagnostics({
        image_version: '0.1.2-dev', buzz_version: '1.4.5', desktop: privateValue,
        gpu: {state: 'available', uuid: 'private-device-id'}, uptime_seconds: 25,
        environment: {token: 'secret'}, logs: privateValue,
        events: [{seconds: 1, desktop: 'ready', gpu: 'available', transcript: privateValue}, null],
    }, true, true);
    const encoded = JSON.stringify(report);
    for (const value of [privateValue, 'private-device-id', 'secret', 'environment']) {
        assert.ok(!encoded.includes(value));
    }
    assert.equal(report.current.desktop, 'unknown');
    assert.equal(report.current.gpu, 'available');
    assert.equal(report.desktop_connected, true);
});

test('download remains useful before status is available and bounds event history', () => {
    const empty = buildDiagnostics(null, false, false);
    assert.equal(empty.image_version, 'unknown');
    assert.equal(empty.current.gpu, 'unknown');
    assert.equal(empty.status_received_recently, false);
    const report = buildDiagnostics({events: Array(100).fill({seconds: 3, desktop: 'ready'})}, true, false);
    assert.equal(report.events.length, 40);
});

import { jobView, storageView } from '../rootfs/opt/noVNC/app/buzz-workspace.js';

test('unknown, stale and invalid observations never display made-up progress', () => {
    for (const jobs of [null, {}, {phase: 'idle', percent: 84}, {phase: 'starting', percent: 102}]) {
        assert.equal(jobView(jobs).percent, null);
    }
    const busy = jobView({phase: 'transcribing', queued: 3, percent: 0});
    assert.equal(busy.percent, 0);
    assert.match(busy.stats, /3 queued/);
    assert.equal(jobView({phase: 'downloading', percent: 42}).label, 'Jobs 42%');
});

test('job and mount summaries cannot disclose paths or unknown fields', () => {
    const input = {input: 'ok', config: 'low', output: '/private', token: 'secret',
        phase: 'transcribing', finished: 'secret', filename: '/private'};
    assert.match(storageView(input), /Under 1 GiB/);
    const displayed = storageView(input) + JSON.stringify(jobView(input));
    assert.doesNotMatch(displayed, /private|secret/);
    const report = buildDiagnostics({jobs: input, storage: input}, true, true);
    assert.ok(!('jobs' in report) && !('storage' in report));
});

import { matchesResult } from '../rootfs/opt/noVNC/app/buzz-workspace.js';

test('results filter handles mixed case, Unicode and exact extensions', () => {
    assert.ok(matchesResult('Caf\u00e9.SRT', 'cafe\u0301', 'srt'));
    assert.ok(!matchesResult('talk.srt.tmp', 'talk', 'srt'));
    assert.ok(matchesResult('Lecture.VTT', ' lect ', ''));
    assert.ok(!matchesResult('Lecture.txt', 'talk', ''));
});

test('elapsed time and warnings are distinct from progress and job failures', () => {
    const current = jobView({phase:'transcribing',elapsed:125,percent:20,export_warnings:1});
    assert.equal(current.warnings, 1);
    assert.match(current.phase, /2m 5s/);
    assert.equal(current.percent, 20);
    assert.equal(jobView({phase:'idle',elapsed:125}).phase, 'Idle');
});
