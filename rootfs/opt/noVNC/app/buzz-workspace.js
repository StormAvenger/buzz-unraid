// SPDX-License-Identifier: MIT
export function jobView(jobs) {
    const names = {starting: 'Starting task', transcribing: 'Processing', downloading: 'Downloading', idle: 'Idle'};
    if (!jobs || !Object.hasOwn(names, jobs.phase)) {
        return {label: 'Jobs', phase: 'Waiting for the desktop', stats: '', percent: null};
    }
    const count = key => Number.isSafeInteger(jobs[key]) && jobs[key] >= 0 ? jobs[key] : 0;
    const busy = jobs.phase !== 'idle';
    const percent = busy && Number.isInteger(jobs.percent) && jobs.percent >= 0 && jobs.percent <= 100
        ? jobs.percent : null;
    const seconds = count('elapsed');
    const duration = busy && seconds ? '  /  ' + Math.floor(seconds / 60) + 'm ' + seconds % 60 + 's' : '';
    return {
        warnings: count('export_warnings'),
        label: percent !== null ? 'Jobs ' + percent + '%' : (busy || count('queued') ? 'Jobs •' : 'Jobs'),
        phase: names[jobs.phase] + (percent === null ? '' : '  ' + percent + '%') + duration,
        stats: ['queued', 'finished', 'failed', 'cancelled', 'skipped'].map(k => count(k) + ' ' + k).join('  ·  '),
        percent,
    };
}

export function storageView(storage) {
    const names = {input: 'Input', uploads: 'Uploads', output: 'Results', config: 'Settings'};
    const states = {ok: 'Ready', low: 'Under 1 GiB free', check: 'Check mapping and permissions'};
    return Object.entries(names).map(([key, name]) => name + '    ' +
        (Object.hasOwn(states, storage?.[key]) ? states[storage[key]] : 'Checking…')).join('\n');
}

export function matchesResult(name, query, format) {
    const key = name.normalize('NFC').toLocaleLowerCase();
    return key.includes(query.trim().normalize('NFC').toLocaleLowerCase()) &&
        (!format || key.endsWith('.' + format));
}
