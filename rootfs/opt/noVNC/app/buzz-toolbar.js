// SPDX-License-Identifier: MIT
// Match index.html's versioned URL so this is the active desktop connection.
import UI from './ui.js?v=UNIQUE_VERSION';
import KeyTable from '../core/input/keysym.js';
import { jobView, storageView } from './buzz-workspace.js?v=UNIQUE_VERSION';
import { setupFiles } from './buzz-files.js?v=UNIQUE_VERSION';
import { setupStatus } from './buzz-status.js?v=UNIQUE_VERSION';

const toolbar = document.createElement('header');
toolbar.id = 'buzz-toolbar';
toolbar.innerHTML = `
    <a class="buzz-brand" href="./" aria-label="Buzz home"><img src="app/buzz-icon.svg" width="32" height="32" alt=""><span>Buzz</span></a>
    <nav aria-label="Workspace controls">
        <button title="Choose files or drop recordings onto the desktop" id="buzz-upload" type="button" disabled><i class="fas fa-upload" aria-hidden="true"></i>Upload</button>
        <button id="buzz-files" type="button" disabled aria-haspopup="dialog">Files</button>
        <button id="buzz-jobs" type="button" aria-haspopup="dialog">Jobs</button>
        <details id="buzz-audio-menu" hidden>
            <summary aria-label="Microphone"><i class="fas fa-microphone-slash" aria-hidden="true"></i></summary>
            <div class="buzz-audio-card">
                <strong id="buzz-mic-state"></strong>
                <p id="buzz-audio"></p>
                <button type="button" id="buzz-mic" aria-pressed="false">Send audio</button>
            </div>
        </details>
        <button id="buzz-more" type="button" aria-haspopup="dialog">Settings</button>
    </nav>
    <dialog id="buzz-panel" aria-labelledby="buzz-heading">
        <div class="buzz-panel-head">
            <h2 id="buzz-heading">Settings</h2>
            <button id="buzz-close" type="button" aria-label="Close panel">Close</button>
        </div>
        <section id="buzz-progress">
            <p id="buzz-phase" role="status"></p>
            <progress id="buzz-meter" max="100" aria-label="Current task progress" hidden></progress>
            <div id="buzz-stats"></div>
            <p id="buzz-warning" role="alert" hidden></p>
            <p>Counts cover this Buzz session. A finished task may still need an export. Manage individual jobs in the desktop.</p>
            <button type="button" id="buzz-results">Open job output</button>
            <label class="buzz-notify"><input type="checkbox" id="buzz-notify"> Show new completions in the tab title</label>
        </section>
        <section id="buzz-settings">
            <details open><summary>Transcription &amp; display</summary>
                <p id="buzz-engine"></p>
                <div class="buzz-actions">
                    <button type="button" id="buzz-import" disabled>Review uploads</button>
                    <button type="button" id="buzz-home" disabled>Return to main page</button>
                    <button type="button" id="buzz-transfer" disabled>Browse results</button>
                    <button type="button" id="buzz-screen">Fullscreen</button>
                </div>
            </details>
            <details id="buzz-mcp">
                <summary>AI integrations <span id="buzz-mcp-badge">MCP</span></summary>
                <p id="buzz-mcp-status" role="status"></p>
                <div id="buzz-mcp-controls" hidden>
                    <label class="buzz-switch"><input id="buzz-mcp-enabled" type="checkbox" role="switch"> Enable MCP for Hermes and other agents</label>
                    <p>Anyone with access to this desktop can create a key. Trusted agents may send filenames and text to their model provider. Use HTTPS or a private network.</p>
                    <label><input id="buzz-mcp-read" type="checkbox"> Read exported transcripts</label><br>
                    <label><input id="buzz-mcp-submit" type="checkbox"> List recordings and submit local jobs</label>
                    <p>Queue and GPU status are included. Agents cannot delete files or cancel jobs.</p>
                    <div class="buzz-actions">
                        <button type="button" id="buzz-mcp-save">Save permissions</button>
                        <button type="button" id="buzz-mcp-rotate">Rotate key</button>
                    </div>
                    <div id="buzz-mcp-connect" hidden>
                        <p>Run in Hermes. Choose bearer authentication and paste the key when prompted.</p>
                        <input aria-label="Hermes command" id="buzz-mcp-command" readonly>
                        <button type="button" id="buzz-mcp-copy">Copy command</button>
                        <label id="buzz-mcp-secret" hidden>Copy this key now. It appears only once.
                            <input autocomplete="off" id="buzz-mcp-key" readonly>
                        </label>
                    </div>
                </div>
            </details>
            <details><summary>Storage</summary>
                <div id="buzz-storage"></div>
            </details>
            <details><summary>How to transcribe a file</summary>
            <p>Upload or drop recordings. Open Files, select recordings, then choose Transcribe to review settings in Buzz. If folder watch already picked them up, close the transfer instead. Choose Results inside Files to download exports.</p></details>
            <details><summary>Diagnostics</summary>
                <p id="buzz-version"></p>
                <p>Anyone connected shares this desktop. Keep it on a trusted network. Diagnostics exclude names, media and task counts.</p>
                <p id="buzz-history-state"></p>
                <p>Download a filtered JSON file directly to this browser. Nothing is sent automatically.</p>
                <div class="buzz-actions" id="buzz-tools">
                    <button type="button" id="buzz-download-status">Download status</button>
                    <button type="button" id="buzz-download-history">Download with history</button>
                </div>
                <p id="buzz-history-help">History adds up to 40 recent events across sessions with relative times.</p>
                <details id="buzz-preview"><summary>Preview filtered reports</summary>
                    <label><input type="checkbox" id="buzz-include-history"> Include history in preview</label>
                    <pre id="buzz-report"></pre>
                </details>
            </details>
        </section>
    </dialog>
    <input id="buzz-upload-input" type="file" multiple hidden>
    <span id="buzz-transfer-status" role="status" class="visually-hidden">Connecting to file tools</span>`;
document.body.prepend(toolbar);


const uploadButton = document.getElementById('buzz-upload');
const homeButton = document.getElementById('buzz-home');
const filesButton = document.getElementById('buzz-files');
const picker = document.getElementById('buzz-upload-input');
const status = document.getElementById('buzz-transfer-status');
const byId = id => document.getElementById('buzz-' + id);
const panel = byId('panel');
function setupMcp() {
    const field = name => byId('mcp-' + name);
    const section = byId('mcp');
    const status = field('status');
    const clear = () => {
        field('key').value = '';
        field('secret').hidden = true;
    };
    let sequence = 0;
    async function change(operation) {
        const ticket = ++sequence;
        if (operation !== 'permissions') clear();
        field('controls').hidden = true;
        status.textContent = 'Checking MCP settings…';
        try {
            const res = await fetch('./buzz-files', {
                method: 'POST', cache: 'no-store',
                headers: {'Content-Type':'application/json', 'X-Buzz-Files':'1'},
                body: JSON.stringify({action:'mcp', operation,
                    read:field('read').checked, submit:field('submit').checked})
            });
            if (!res.ok) throw new Error();
            const data = await res.json();
            if (sequence !== ticket || !panel.open) return;
            field('badge').textContent = data.ready ? (data.enabled ? 'On' : 'Off') : 'Blocked';
            field('badge').classList.toggle('active', Boolean(data.enabled));
            if (!data.ready) {
                status.textContent = 'Disabled by the Docker administrator. Allow AI integrations (MCP) in the container settings to unlock this feature.';
                return;
            }
            field('controls').hidden = false;
            field('read').checked = data.read;
            field('submit').checked = data.submit;
            field('enabled').checked = data.enabled;
            field('save').hidden = field('rotate').hidden = field('connect').hidden = !data.enabled;
            status.textContent = operation === 'permissions' ? 'Permissions saved. Refresh tools in your agent.' :
                data.enabled ? 'Enabled. Turning off revokes the key.' : 'Off. Choose permissions before enabling.';
            if (data.token && section.open) {
                field('key').value = data.token;
                field('secret').hidden = false;
            }
        } catch {
            if (sequence === ticket) status.textContent = 'Could not verify settings. Reopen this section to check.';
        }
    }
    field('command').value = 'hermes mcp add buzz --url ' + location.origin + '/mcp';
    field('copy').onclick = async () => {
        const command = field('command');
        command.select();
        try {
            await navigator.clipboard.writeText(command.value);
            status.textContent = 'Command copied.';
        } catch { status.textContent = 'Copy the selected command manually.'; }
    };
    field('enabled').onchange = () => change(field('enabled').checked ? 'rotate' : 'disable');
    field('save').onclick = () => change('permissions');
    field('rotate').onclick = () => {
        if (window.confirm('Revoke the current key and issue a new one? All connected agents will need the new key.')) change('rotate');
    };
    section.ontoggle = () => { if (!section.open) clear(); };
    panel.addEventListener('close', () => {
        if (!panel.open) { ++sequence; section.open = false; clear(); }
    });
    return () => change('status');
}
const refreshMcp = setupMcp();

function openPanel(jobs) {
    byId('heading').textContent = jobs ? 'Session jobs' : 'Settings';
    byId('progress').hidden = !jobs;
    byId('settings').hidden = jobs;
    byId('preview').open = false;
    byId('include-history').checked = false;
    panel.showModal();
    if (!jobs) refreshMcp();
    panel.scrollTop = 0;
}
byId('more').onclick = () => openPanel(false);
byId('jobs').onclick = () => openPanel(true);
byId('close').onclick = () => panel.close();
byId('results').onclick = () => { panel.close(); openFiles('output'); };
byId('screen').hidden = !document.fullscreenEnabled;
byId('screen').onclick = async () => {
    try {
        if (document.fullscreenElement) await document.exitFullscreen();
        else await document.documentElement.requestFullscreen();
    } catch { byId('screen').textContent = 'Fullscreen unavailable'; }
};
document.addEventListener('fullscreenchange', () => {
    byId('screen').textContent = document.fullscreenElement ? 'Exit fullscreen' : 'Fullscreen';
});
const originalTitle = document.title;
let lastCount = null;
byId('notify').onchange = () => { document.title = originalTitle; };
window.addEventListener('focus', () => { document.title = originalTitle; });
toolbar.addEventListener('buzz-status', ({detail: {data, ready, explanation}}) => {
    const jobs = ready ? data?.jobs : null;
    const view = jobView(jobs);
    byId('jobs').textContent = view.label;
    byId('phase').textContent = view.phase;
    byId('meter').hidden = view.percent === null;
    byId('meter').value = view.percent ?? 0;
    byId('stats').textContent = view.stats;
    byId('warning').hidden = !view.warnings;
    byId('warning').textContent = view.warnings ?
        view.warnings + ' jobs had export errors. Check free space and permissions, then save again from Buzz history.' : '';
    if (view.warnings && view.percent === null) byId('jobs').textContent = 'Jobs (!)';
    byId('engine').textContent = explanation;
    byId('version').textContent = data ? 'Buzz ' + data.buzz_version + '  /  Container ' + data.image_version : 'Waiting for status';
    byId('storage').textContent = storageView(data?.storage);
    byId('results').disabled = filesButton.disabled;
    if (jobs && lastCount !== null && jobs.finished > lastCount &&
        byId('notify').checked && document.hidden) document.title = 'Task finished · Buzz';
    if (jobs) lastCount = jobs.finished;
});
setupStatus(toolbar, UI);

function reviewUploads() {
    if (!UI.connected || !UI.rfb || UI.rfb.viewOnly) return;
    const desktop = UI.rfb;
    try {
        desktop.sendKey(KeyTable.XK_Control_L, 'ControlLeft', true);
        desktop.sendKey(KeyTable.XK_Alt_L, 'AltLeft', true);
        desktop.sendKey('u'.charCodeAt(0), 'KeyU', true);
    } finally {
        desktop.sendKey('u'.charCodeAt(0), 'KeyU', false);
        desktop.sendKey(KeyTable.XK_Alt_L, 'AltLeft', false);
        desktop.sendKey(KeyTable.XK_Control_L, 'ControlLeft', false);
    }
    desktop.focus();
}
byId('import').onclick = () => { panel.close(); reviewUploads(); };
window.addEventListener('pagehide', () => UI.microphone?.stop({graceful: false}));
for (const eventName of ['dragover', 'drop']) {
    window.addEventListener(eventName, event => {
        if (!event.dataTransfer?.types.includes('Files')) return;
        event.preventDefault();
        if (eventName === 'drop' && !uploadButton.disabled && !panel.open && !byId('library')?.open &&
            !document.querySelector('.modal.show') && event.dataTransfer.files.length) {
            upload(Array.from(event.dataTransfer.files));
        }
    });
}

const updateDesktopReady = () => {
    byId('import').disabled = homeButton.disabled = !UI.connected || !UI.rfb || UI.rfb.viewOnly;
};
new MutationObserver(updateDesktopReady).observe(document.documentElement,
    {attributes: true, attributeFilter: ['class']});
updateDesktopReady();

homeButton.addEventListener('click', () => {
    if (!UI.connected || !UI.rfb || UI.rfb.viewOnly) return;
    if (!window.confirm('Return to the main page? This closes any live recording window.')) return;
    panel.close();
    UI.microphone?.stop();
    const desktop = UI.rfb;
    // Buzz handles this shortcut itself; no page reload or process restart.
    try {
        desktop.sendKey(KeyTable.XK_Control_L, 'ControlLeft', true);
        desktop.sendKey(KeyTable.XK_Alt_L, 'AltLeft', true);
        desktop.sendKey(KeyTable.XK_Home, 'Home', true);
    } finally {
        desktop.sendKey(KeyTable.XK_Home, 'Home', false);
        desktop.sendKey(KeyTable.XK_Alt_L, 'AltLeft', false);
        desktop.sendKey(KeyTable.XK_Control_L, 'ControlLeft', false);
    }
    desktop.focus();
});

// Browser microphone (BUZZ_MICROPHONE, default on): mirror the base's sidebar control,
// which owns permission, device choice and streaming. Hidden when the option is off.
const micSection = document.getElementById('noVNC_microphone_section');
const micBase = document.getElementById('noVNC_microphone_button');
const micButton = document.getElementById('buzz-mic');
const audioMenu = byId('audio-menu');
const micIcon = audioMenu.querySelector('i');
const micLabel = byId('mic-state');
document.addEventListener('click', event => {
    if (!audioMenu.contains(event.target)) audioMenu.open = false;
});
document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && audioMenu.open) {
        audioMenu.open = false;
        audioMenu.querySelector('summary').focus();
    }
});
const updateMic = () => {
    audioMenu.hidden = !micSection || !micBase || micSection.classList.contains('noVNC_hidden');
    byId('audio').textContent = audioMenu.hidden ? 'Microphone forwarding is disabled or unavailable.' :
        !window.isSecureContext ? 'Open the HTTPS address of your mapped secure port or trusted proxy to enable microphone access.' :
        'Sending audio forwards sound to the shared desktop. Choose Record in Buzz to transcribe it. Use the sidebar to select an input.';
    if (audioMenu.hidden) return;
    const on = micBase.getAttribute('aria-pressed') === 'true';
    // Browsers only expose microphones to https:// pages (or localhost).
    const secure = window.isSecureContext;
    micButton.hidden = !secure;
    micButton.textContent = on ? 'Stop sending audio' : 'Send audio';
    audioMenu.classList.toggle('sending', on);
    micButton.disabled = !secure || micBase.disabled;
    micButton.setAttribute('aria-pressed', String(on));
    micIcon.className = `fas ${on ? 'fa-microphone' : 'fa-microphone-slash'}`;
    micLabel.textContent = !secure ? 'Mic needs HTTPS' : on ? 'Sending audio' : 'Mic off';
    const trigger = audioMenu.querySelector('summary');
    trigger.title = micLabel.textContent;
    trigger.setAttribute('aria-label', 'Microphone · ' + micLabel.textContent);
    micButton.title = secure ? micBase.title
        : 'Browsers only allow microphones on https:// pages. Open Buzz through your HTTPS proxy '
            + '(for example Tailscale Serve) or your mapped HTTPS port.';
};
if (micSection && micBase) {
    new MutationObserver(updateMic).observe(micSection, {attributes: true, attributeFilter: ['class']});
    new MutationObserver(updateMic).observe(micBase,
        {attributes: true, attributeFilter: ['disabled', 'aria-pressed', 'title']});
    micButton.addEventListener('click', () => {
        if (!micBase.disabled) micBase.click();
    });
}
updateMic();

// Keep the desktop below the toolbar and resize it on narrow screens as well.
new ResizeObserver(() => {
    document.documentElement.style.setProperty('--buzz-toolbar-height', `${toolbar.offsetHeight}px`);
    window.dispatchEvent(new Event('resize'));
}).observe(toolbar);

const openFiles = setupFiles(toolbar, () => picker.click());
filesButton.onclick = () => openFiles('uploads');
byId('transfer').onclick = () => { panel.close(); openFiles('output'); };
uploadButton.disabled = filesButton.disabled = byId('transfer').disabled = false;
uploadButton.onclick = () => picker.click();
picker.onchange = () => {
    const files = Array.from(picker.files);
    picker.value = '';
    upload(files);
};

async function upload(files) {
    if (uploadButton.disabled || !files.length) return;
    uploadButton.disabled = true;
    let completed = 0;
    try {
        for (const file of files) {
            uploadButton.textContent = 'Sending ' + (completed + 1) + '/' + files.length;
            const encoded = Array.from(new TextEncoder().encode(file.name),
                byte => byte.toString(16).padStart(2, '0')).join('');
            const response = await fetch('./buzz-upload', {
                method: 'POST', credentials: 'same-origin', redirect: 'error',
                headers: {'Content-Type':'application/octet-stream','X-Buzz-Files':'1','X-Buzz-Name':encoded},
                body: file,
            });
            if (!response.ok || (await response.json()).done !== 1)
                throw Error('Check the name, free space and permissions.');
            completed++;
        }
        status.textContent = completed + ' uploaded. Open Files to review.';
        if (!panel.open && !byId('library').open) openFiles('uploads');
    } catch {
        window.alert(completed + ' uploaded. Transfer stopped. Check duplicate names, storage and permissions.');
    } finally {
        uploadButton.disabled = false;
        uploadButton.textContent = 'Upload';
    }
}
