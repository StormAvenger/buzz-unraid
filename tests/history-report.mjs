// SPDX-License-Identifier: MIT
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source = readFileSync(new URL('../rootfs/opt/noVNC/app/buzz-status.js', import.meta.url));
const {buildDiagnostics} = await import('data:text/javascript;base64,' + source.toString('base64'));
const data = {image_version:'PrivateHost', history:{events:[{phase:'privateCanary', utc:123,
    desktop:'ready', backend:'cuda', event:'job_failed', token:'privateCanary'}]}};
assert.equal(buildDiagnostics(data, true, true).history, undefined);
const report = buildDiagnostics(data, true, true, true);
assert.equal(report.history[0].event, 'job_failed');
assert.doesNotMatch(JSON.stringify(report), /privateCanary|PrivateHost|utc|123/i);

data.storage = {config: 'ok', uploads: 'privateCanary', secret: 'privateCanary'};
data.history.status = 'saved';
const snapshot = buildDiagnostics(data, true, true);
assert.equal(snapshot.storage.config, 'ok');
assert.equal(snapshot.storage.uploads, 'unknown');
assert.equal(snapshot.history_status, 'saved');
assert.doesNotMatch(JSON.stringify(snapshot), /privateCanary|secret/);
