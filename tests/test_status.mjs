// SPDX-License-Identifier: MIT
import test from 'node:test';
import assert from 'node:assert/strict';
import { buildDiagnostics, gpuStatus } from '../rootfs/opt/noVNC/app/buzz-status.js';

test('GPU indicator distinguishes compatibility from detection, fallback and CPU preference', () => {
    const gpu = {state: 'available', backend: 'cuda', model: 'NVIDIA GTX 1080', memory_mib: 8192};
    assert.equal(gpuStatus({gpu}).light, 'green');
    assert.ok(gpuStatus({gpu}).rows.some(row => row[1] === '8.0 GiB'));
    assert.equal(gpuStatus({gpu, cpu_mode:true}).light, 'yellow');
    assert.equal(gpuStatus(null).light, 'yellow');
    for (const state of ['checking','disabled','cpu','vulkan','unknown','constructor'])
        assert.equal(gpuStatus({gpu:{state}}).light, 'yellow');
    for (const state of ['fallback','unavailable','failed','timeout'])
        assert.equal(gpuStatus({gpu:{state}}).light, 'red');
    assert.equal(gpuStatus({gpu:{state:'fallback'}, cpu_mode:true}).light, 'red');
    assert.ok(!JSON.stringify(buildDiagnostics({gpu}, true, true)).includes(gpu.model));
});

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

import { batchMessage, fileRows, fileSize, fileSelection, renamedFiles } from '../rootfs/opt/noVNC/app/buzz-files.js';

const recordings = ['clip10.wav', 'clip2.wav', 'Clip1.TXT', 'Inbox'].map((name,i) => ({
    name, key:i, size:100-i, modified:10+i, folder:i===3, media:i<2,
    ext: i===3 ? '' : name.split('.')[1].toLowerCase()
}));

test('folders first, natural sort, search and media filter', () => {
    assert.deepEqual(fileRows(recordings, '', '', 'name').map(x => x.key), [3,2,1,0]);
    assert.deepEqual(fileRows(recordings, ' CLIP ', 'media', 'size').map(x => x.key), [0,1]);
    assert.deepEqual(fileRows(recordings, '', 'txt', 'recent').map(x => x.key), [2]);
    assert.deepEqual(fileRows(recordings, '', 'folder', 'type').map(x => x.key), [3]);
    assert.equal(fileSize(0), '0 B');
    assert.equal(fileSize(3 * 1024 ** 2), '3.0 MiB');
});

test('range select in both directions and deselect while preserving unrelated rows', () => {
    const keys = new Set([3]);
    const selected = fileSelection(recordings, keys, 2, 0, true, true);
    assert.deepEqual([...selected], [3,0,1,2]);
    assert.deepEqual([...fileSelection(recordings, selected, 1, 2, true, false)], [3,0]);
    assert.deepEqual([...keys], [3]);
    assert.deepEqual([...fileSelection(recordings, keys, 44, 0, true, true)], [3,0]);
});

test('batch rename keeps extensions and respects displayed order', () => {
    assert.deepEqual(renamedFiles(recordings.slice(1), 'Week 3'), ['Week 3-001.wav', 'Week 3-002.TXT', 'Week 3-003']);
    assert.deepEqual(renamedFiles(recordings.slice(0,1), 'final.wav'), ['final.wav']);
});

test('repeated storage errors appear once and mixed errors identify files', () => {
    const items = Array.from({length: 22}, (_, i) => ({name: 'test-' + i}));
    const errors = items.map((_, index) => ({index, message: 'Read-only.'}));
    assert.equal(batchMessage({done: 0, errors}, items), '0 completed, 22 skipped. Read-only.');
    errors[1].message = 'Missing.';
    assert.match(batchMessage({done: 0, errors}, items), /test-1 .* Missing/);
});
