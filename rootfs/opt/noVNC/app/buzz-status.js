// SPDX-License-Identifier: MIT
// These are availability checks, not a claim about the backend of a running job.
const gpuMessages = {
    available: ['Available', 'green', 'CUDA compute and Faster Whisper checks passed. Each job uses the engine selected in Buzz.'],
    vulkan: ['Detected', 'yellow', 'Choose Whisper.cpp for files. GPU transcription has not been verified.'],
    checking: ['Checking', 'yellow', 'The GPU check waits for the desktop and queue to be idle.'],
    disabled: ['Check off', 'yellow', 'Startup CUDA testing is disabled. This does not disable GPU transcription.'],
    cpu: ['CPU mode', 'yellow', 'CPU mode is selected. Check Force CPU in Buzz and the container settings.'],
    unknown: ['Unknown', 'yellow', 'Waiting for fresh container status.'],
    fallback: ['CPU fallback', 'red', 'Vulkan unavailable. Check the render device and SUP_GROUP_IDS, then restart.'],
    unavailable: ['Unavailable', 'red', 'Check the Unraid NVIDIA Driver plugin and GPU passthrough, then restart.'],
    failed: ['Check failed', 'red', 'The compatibility test failed. Check the GPU driver and container settings.'],
    timeout: ['Timed out', 'red', 'The GPU check exceeded 45 seconds. Check the driver and restart the container.'],
};

export function gpuStatus(data) {
    const gpu = data?.gpu || {};
    const probe = Object.hasOwn(gpuMessages, gpu.state) ? gpu.state : 'unknown';
    const state = data?.cpu_mode && probe !== 'fallback' ? 'cpu' : probe;
    const [label, light, explanation] = gpuMessages[state];
    const backend = gpu.backend === 'intel' ? 'Intel / Vulkan' : gpu.backend === 'amd' ? 'AMD / Vulkan' :
        gpu.backend === 'cuda' ? 'NVIDIA / CUDA' : '';
    const rows = [
        ['Device', gpu.model || (probe === 'available' ? 'NVIDIA GPU' :
            probe === 'vulkan' ? 'Vulkan GPU' : ['unavailable', 'fallback'].includes(probe) ? 'None detected' : 'Not confirmed')],
        ['Backend', backend || (probe === 'cpu' ? 'CPU only' : 'Pending')],
    ];
    if (gpu.memory_mib) rows.push(['VRAM', (gpu.memory_mib / 1024).toFixed(1) + ' GiB']);
    rows.push(['Startup check', gpuMessages[probe][0]]);
    if (probe === 'available' || probe === 'vulkan')
        rows.push(['Engine', probe === 'available' ? 'Faster Whisper' : 'Whisper.cpp']);
    return {state, label, light, explanation, rows};
}

export function setupStatus(toolbar, UI) {
    const gpu = document.createElement('details');
    gpu.className = 'buzz-gpu';
    const summary = document.createElement('summary');
    const description = document.createElement('p');
    const labelText = document.createElement('span');
    summary.append('GPU acceleration ', labelText);
    const panel = document.createElement('div');
    const list = document.createElement('dl');
    panel.append(list, description);
    gpu.append(summary, panel);
    document.addEventListener('pointerdown', event => {
        if (gpu.open && !gpu.contains(event.target)) gpu.open = false;
    });
    document.addEventListener('keydown', event => {
        if (gpu.open && event.key === 'Escape') {
            gpu.open = false;
            summary.focus();
        }
    });
    let previousGPU;
    toolbar.querySelector('nav').before(gpu);
    const overlay = document.getElementById('buzz-startup');
    const title = document.getElementById('buzz-startup-title');
    const message = document.getElementById('buzz-startup-message');
    const retry = document.getElementById('buzz-retry');
    const started = Date.now();
    let latest = null;
    let everReady = false;
    let lastSuccess = 0;
    let lastAdvance = 0;

    function render() {
        const fresh = latest && Date.now() - lastSuccess < 15000 && Date.now() - lastAdvance < 20000;
        const hasHistory = fresh && Array.isArray(latest.history?.events) && latest.history.events.length > 0;
        toolbar.querySelector('#buzz-download-history').disabled = !hasHistory;
        toolbar.querySelector('#buzz-include-history').disabled = !hasHistory;
        toolbar.querySelector('#buzz-history-help').textContent = hasHistory ?
            'Adds ' + latest.history.events.length + ' recent events across sessions with relative times.' :
            'No recent history available. Check the local history status above.';
        const historyLabel = toolbar.querySelector('#buzz-history-state');
        if (historyLabel) historyLabel.textContent = !fresh ? 'Waiting for history status' :
            ({saved: latest.history?.pending ? 'Local history · changes pending' : 'History saved under /config',
              off: 'Local history disabled', write_failed: 'Cannot save history. Check /config permissions and free space.'}
             [latest.history?.status] || 'History status unavailable');
        const ready = fresh && latest.desktop === 'ready' && UI.connected;
        const status = gpuStatus(fresh ? latest : null);
        const {state, label, light, explanation, rows} = status;
        const signature = JSON.stringify(status);
        if (signature !== previousGPU) {
            previousGPU = signature;
            gpu.dataset.state = state;
            gpu.dataset.light = light;
            labelText.textContent = label;
            summary.setAttribute('aria-label', 'GPU acceleration: ' + label);
            description.textContent = explanation;
            list.replaceChildren();
            for (const [term, value] of rows) {
                const dt = document.createElement('dt');
                const dd = document.createElement('dd');
                dt.textContent = term;
                dd.textContent = value;
                list.append(dt, dd);
            }
        }
        toolbar.dispatchEvent(new CustomEvent('buzz-status', {
            detail: {data: fresh ? latest : null, ready: Boolean(ready), explanation},
        }));
        overlay.hidden = Boolean(ready);
        if (ready) everReady = true;
        const delayed = Date.now() - started > 30000;
        retry.hidden = !delayed && !everReady;
        title.textContent = everReady ? 'Reconnecting to Buzz…' : 'Starting Buzz…';
        if (!fresh) {
            message.textContent = 'Waiting for container status. Keep this page open; if it stays here, retry or open Options for diagnostics.';
        } else if (latest.desktop === 'stopped') {
            message.textContent = 'Buzz has stopped. Its supervisor should reopen it automatically. If this repeats, download diagnostics.';
        } else if (latest.desktop === 'delayed') {
            message.textContent = 'Buzz is taking longer than expected. You can retry the connection or download diagnostics without restarting your jobs.';
        } else if (latest.desktop === 'ready') {
            message.textContent = 'Buzz is ready. Connecting your browser to the desktop…';
        } else {
            message.textContent = 'Preparing Buzz’s window. First startup can take a little longer.';
        }
    }

    async function poll() {
        try {
            const response = await fetch(`./buzz-status.json?t=${Date.now()}`, {
                cache: 'no-store', credentials: 'same-origin', signal: AbortSignal.timeout(5000),
            });
            if (!response.ok) throw new Error('Status unavailable');
            const data = await response.json();
            if (data.schema !== 1) throw new Error('Unsupported status');
            if (data.updated_at !== latest?.updated_at) lastAdvance = Date.now();
            latest = data;
            lastSuccess = Date.now();
        } catch {
            // Never include exception text, URLs, or browser history in reports.
        }
        render();
        window.setTimeout(poll, 2000);
    }
    retry.addEventListener('click', () => window.location.reload());
    const includeHistory = toolbar.querySelector('#buzz-include-history');
    const preview = toolbar.querySelector('#buzz-preview');
    const makeReport = history => buildDiagnostics(latest, UI.connected,
        Date.now() - lastSuccess < 15000 && Date.now() - lastAdvance < 20000, history);
    function refreshPreview() {
        if (preview.open) toolbar.querySelector('#buzz-report').textContent =
            JSON.stringify(makeReport(includeHistory.checked), null, 2);
    }
    preview.addEventListener('toggle', refreshPreview);
    includeHistory.addEventListener('change', refreshPreview);
    function download(history) {
        const report = makeReport(history);
        const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type: 'application/json'}));
        const link = document.createElement('a');
        link.href = url;
        link.download = history ? 'buzz-diagnostics-history.json' : 'buzz-diagnostics.json';
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 10000);
    }
    toolbar.querySelector('#buzz-download-status').onclick = () => download(false);
    toolbar.querySelector('#buzz-download-history').onclick = () => download(true);
    new MutationObserver(render).observe(document.documentElement,
        {attributes: true, attributeFilter: ['class']});
    render();
    poll();
}

export function buildDiagnostics(latest, connected, recent, includeHistory = false) {
    const cleanState = (value, allowed) => allowed.includes(value) ? value : 'unknown';
    const cleanVersion = value => typeof value === 'string' && /^v?\d+\.\d+\.\d+(?:-(?:rc|beta|alpha)\.?\d+)?$/.test(value) ? value : 'unknown';
    const cleanEvent = (event = {}) => ({
        seconds: Number.isSafeInteger(event.seconds) && event.seconds >= 0 ? event.seconds : 0,
        desktop: cleanState(event.desktop, ['starting', 'ready', 'delayed', 'stopped']),
        gpu: cleanState(event.gpu, Object.keys(gpuMessages)),
        cpu_mode: event.cpu_mode === true,
    });
    return {
        ...(includeHistory && Array.isArray(latest?.history?.events) ? {
            history: latest.history.events.slice(-40).map(item => ({
                ...cleanEvent(item || {}),
                backend: cleanState(item?.backend, ['intel', 'amd', 'cuda', 'cpu']),
                phase: cleanState(item?.phase, ['idle', 'starting', 'downloading', 'transcribing']),
                event: cleanState(item?.event, ['start', 'change', 'probe', 'job_failed',
                    'export_warning', 'finished', 'cancelled', 'skipped', 'storage_warning']),
            })),
        } : {}),
        schema: 1,
        privacy: 'Technical checks only. No raw logs, media, transcripts, credentials, private paths, hostnames, IP addresses, or GPU identifiers.',
        image_version: cleanVersion(latest?.image_version),
        buzz_version: cleanVersion(latest?.buzz_version),
        status_received_recently: recent === true,
        desktop_connected: connected === true,
        storage: Object.fromEntries(['config', 'input', 'output', 'uploads'].map(key =>
            [key, cleanState(latest?.storage?.[key], ['ok', 'low', 'check'])])),
        history_status: cleanState(latest?.history?.status, ['off', 'saved', 'pending', 'write_failed', 'unreadable']),
        current: cleanEvent({seconds: latest?.uptime_seconds, desktop: latest?.desktop,
            gpu: latest?.gpu?.state, cpu_mode: latest?.cpu_mode}),
        events: Array.isArray(latest?.events) ? latest.events.slice(-40).map(event => cleanEvent(event || {})) : [],
    };
}
