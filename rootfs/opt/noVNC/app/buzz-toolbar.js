// SPDX-License-Identifier: MIT
// Reuse the base's file manager, transfer progress, and server-side path checks.
import FileManager from './fileManager.js';
// Match index.html's versioned URL so this is the active desktop connection.
import UI from './ui.js?v=UNIQUE_VERSION';
import KeyTable from '../core/input/keysym.js';
import { setupStatus } from './buzz-status.js?v=UNIQUE_VERSION';

const toolbar = document.createElement('header');
toolbar.id = 'buzz-toolbar';
toolbar.innerHTML = `
    <a class="buzz-brand" href="./" aria-label="Buzz home"><img src="app/buzz-icon.svg" width="32" height="32" alt=""><span>Buzz</span></a>
    <span class="buzz-toolbar-hint">Your transcription workspace</span>
    <nav aria-label="Workspace controls">
        <button id="buzz-home" type="button" disabled title="Close live recording and return to the main page">
            <i class="fas fa-arrow-left" aria-hidden="true"></i> Back to main page
        </button>
        <button id="buzz-mic" type="button" hidden aria-pressed="false">
            <i class="fas fa-microphone-slash" aria-hidden="true"></i> <span>Microphone off</span>
        </button>
        <button id="buzz-upload" type="button" disabled>
            <i class="fas fa-upload" aria-hidden="true"></i> Upload files
        </button>
        <button id="buzz-download" type="button" disabled>
            <i class="fas fa-download" aria-hidden="true"></i> Download transcripts
        </button>
        <button id="buzz-files" type="button" disabled>
            <i class="fas fa-folder-open" aria-hidden="true"></i> Manage files
        </button>
    </nav>
    <input id="buzz-upload-input" type="file" multiple hidden>
    <span id="buzz-transfer-status" role="status" class="visually-hidden">Connecting to file tools</span>`;
document.body.prepend(toolbar);
setupStatus(toolbar, UI);

const uploadButton = document.getElementById('buzz-upload');
const homeButton = document.getElementById('buzz-home');
const downloadButton = document.getElementById('buzz-download');
const filesButton = document.getElementById('buzz-files');
const picker = document.getElementById('buzz-upload-input');
const status = document.getElementById('buzz-transfer-status');
const modal = document.getElementById('fmgr_modal');
const title = document.getElementById('fmgr_modal_label');
const sidebarButton = document.getElementById('noVNC_file_manager_button');
const help = document.createElement('p');
help.id = 'buzz-transfer-help';
help.className = 'text-body-secondary mb-3';
modal.querySelector('.fmgr-dialog').prepend(help);
modal.querySelector('.fmgr-current-path').parentElement.classList.add('buzz-folder-path');

let mode = null;
let pendingFiles = null;
const updateReady = () => {
    const ready = !sidebarButton.classList.contains('noVNC_hidden');
    uploadButton.disabled = downloadButton.disabled = filesButton.disabled = !ready;
    status.textContent = ready ? 'File tools ready' : 'File tools unavailable';
};
new MutationObserver(updateReady).observe(sidebarButton, {attributes: true, attributeFilter: ['class']});
updateReady();

const updateDesktopReady = () => {
    homeButton.disabled = !UI.connected || !UI.rfb || UI.rfb.viewOnly;
};
new MutationObserver(updateDesktopReady).observe(document.documentElement,
    {attributes: true, attributeFilter: ['class']});
updateDesktopReady();

homeButton.addEventListener('click', () => {
    if (!UI.connected || !UI.rfb || UI.rfb.viewOnly) return;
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
const micIcon = micButton.querySelector('i');
const micLabel = micButton.querySelector('span');
const updateMic = () => {
    micButton.hidden = !micSection || !micBase || micSection.classList.contains('noVNC_hidden');
    if (micButton.hidden) return;
    const on = micBase.getAttribute('aria-pressed') === 'true';
    // Browsers only expose microphones to https:// pages (or localhost).
    const secure = window.isSecureContext;
    micButton.disabled = !secure || micBase.disabled;
    micButton.setAttribute('aria-pressed', String(on));
    micIcon.className = `fas ${on ? 'fa-microphone' : 'fa-microphone-slash'}`;
    micLabel.textContent = !secure ? 'Mic needs HTTPS' : on ? 'Microphone on' : 'Microphone off';
    micButton.title = secure ? micBase.title
        : 'Browsers only allow microphones on https:// pages. Open Buzz through your HTTPS proxy '
            + '(for example Tailscale Serve) or the Secure web port: https://SERVER-IP:8448.';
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

const MODES = {
    upload: {
        title: 'Upload files',
        help: 'After uploading, click + in Buzz and open your recordings from /uploads.',
        folder: '/uploads',
        empty: 'Your uploaded recordings will appear here.',
    },
    download: {
        title: 'Download transcripts',
        help: 'Choose a transcript or subtitle below to save it to your computer.',
        folder: '/output',
        empty: 'No transcripts yet. Completed exports will appear here.',
    },
    // Full base file manager: folders, rename and delete within the allowed paths.
    manage: {
        title: 'Manage files',
        help: 'Make folders, rename or delete files in /output and /uploads. '
            + 'Deleting is permanent. /input is read-only.',
        folder: '/output',
        empty: 'This folder is empty.',
    },
};

function openManager(nextMode, files = null) {
    mode = nextMode;
    pendingFiles = files;
    modal.classList.toggle('buzz-transfer-mode', mode !== 'manage');
    modal.classList.toggle('buzz-download-mode', mode === 'download');
    modal.classList.toggle('buzz-manage-mode', mode === 'manage');
    title.textContent = MODES[mode].title;
    help.textContent = MODES[mode].help;
    // Open first so the base's shown.bs.modal handler cannot reset the folder.
    FileManager.open(MODES[mode].folder);
    bootstrap.Modal.getOrCreateInstance(modal).show();
}

uploadButton.addEventListener('click', () => {
    picker.value = '';
    picker.click();
});
picker.addEventListener('change', () => {
    if (picker.files.length) openManager('upload', picker.files);
});
downloadButton.addEventListener('click', () => openManager('download'));
filesButton.addEventListener('click', () => openManager('manage'));

// Wait for the server to confirm /uploads before starting any selected files.
FileManager.addEventListener('directory', path => {
    if (mode === 'upload' && path === '/uploads' && pendingFiles) {
        const files = pendingFiles;
        pendingFiles = null;
        if (!FileManager.upload(files)) {
            status.textContent = 'Upload could not start. Close this window and try again.';
            help.textContent = status.textContent;
        }
    }
    const list = modal.querySelector('.fmgr-file-list');
    let empty = modal.querySelector('.buzz-empty-files');
    if (!list.children.length && mode) {
        if (!empty) {
            empty = document.createElement('p');
            empty.className = 'buzz-empty-files text-body-secondary py-4 text-center';
            list.after(empty);
        }
        empty.textContent = MODES[mode].empty;
    } else if (empty) {
        empty.remove();
    }
    // At the root, entries are the mapped folders themselves. Renaming one breaks
    // its mapping and deleting one would empty the whole share, so offer neither.
    for (const button of list.querySelectorAll(
        '[data-fmgr-file-action="rename"], [data-fmgr-file-action="delete"]')) {
        button.hidden = path === '/';
    }
    for (const button of list.querySelectorAll('[data-fmgr-file-action="download"]')) {
        const name = button.closest('.fmgr-file-list-entry').getAttribute('data-fmgr-file-name');
        button.textContent = 'Download';
        button.setAttribute('aria-label', `Download ${name}`);
    }
});

modal.addEventListener('hidden.bs.modal', () => {
    mode = null;
    pendingFiles = null;
    modal.classList.remove('buzz-transfer-mode', 'buzz-download-mode', 'buzz-manage-mode');
    title.textContent = 'File Manager';
    help.textContent = '';
    modal.querySelector('.buzz-empty-files')?.remove();
});

// Give the existing picker a visible label too; the sidebar remains available.
const chooseFiles = modal.querySelector('.fmgr-upload-btn');
chooseFiles.append(document.createTextNode(' Choose files'));
