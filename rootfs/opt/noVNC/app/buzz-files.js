// SPDX-License-Identifier: MIT
// Folder-relative, short-lived selections. No paths go into diagnostics or storage.
export function batchMessage({done, errors}, items) {
    if (!errors.length) return done + ' completed.';
    const summary = done + ' completed, ' + errors.length + ' skipped. ';
    if (errors.length > 1 && errors.every(e => e.message === errors[0].message))
        return summary + errors[0].message;
    return summary + errors.slice(0, 3).map(e =>
        items[e.index].name + ' \u00b7 ' + e.message).join(' / ');
}

const fileOrder = new Intl.Collator(undefined, {numeric: true, sensitivity: 'base'});
const fileDate = new Intl.DateTimeFormat();

export function fileRows(rows, query, filter, order) {
    const text = query.trim().toLowerCase();
    const compare = fileOrder;
    return rows.filter(r => r.name.toLowerCase().includes(text) &&
        (!filter || (filter === 'media' ? r.media : filter === 'folder' ? r.folder : r.ext === filter)))
        .sort((a, b) => Number(b.folder) - Number(a.folder) ||
            (order === 'recent' ? b.modified - a.modified : order === 'size' ? b.size - a.size :
             order === 'type' ? compare.compare(a.ext, b.ext) : 0) || compare.compare(a.name, b.name));
}

export function fileSize(bytes) {
    const i = Math.min(4, Math.max(0, Math.floor(Math.log2(Math.max(1, bytes)) / 10)));
    return (bytes / 1024 ** i).toFixed(i ? 1 : 0) + ' ' + ['B', 'KiB', 'MiB', 'GiB', 'TiB'][i];
}

export function fileSelection(rows, keys, anchor, key, range, checked) {
    const result = new Set(keys);
    const start = rows.findIndex(r => r.key === anchor);
    const end = rows.findIndex(r => r.key === key);
    if (end < 0) return result;
    const group = range && start >= 0 ? rows.slice(Math.min(start, end), Math.max(start, end) + 1) : [rows[end]];
    for (const row of group) checked ? result.add(row.key) : result.delete(row.key);
    return result;
}

export function renamedFiles(items, name) {
    return items.map((item, index) => {
        if (items.length === 1) return name;
        const dot = item.name.lastIndexOf('.');
        const ext = !item.folder && dot > 0 ? item.name.slice(dot) : '';
        return name + '-' + String(index + 1).padStart(3, '0') + ext;
    });
}

export function setupFiles(toolbar, transfer) {
    const dialog = document.createElement('dialog');
    dialog.id = 'buzz-library';
    dialog.setAttribute('aria-labelledby', 'bf-heading');
    dialog.innerHTML = [
        '<div class="bf-head"><h2 id="bf-heading">Files</h2><button data-id="close">Close</button></div>',
        '<div class="bf-roots"><div data-id="roots"></div><span data-id="space"></span></div>',
        '<div class="bf-actions"><nav data-id="path" aria-label="Current folder"></nav>',
        '<button data-id="refresh">Refresh</button><button data-id="mkdir">New folder</button>',
        '<button data-id="bin">Trash</button></div>',
        '<div class="bf-controls"><input data-id="search" type="search" placeholder="Search this folder" aria-label="Search this folder">',
        '<select data-id="filter" aria-label="File type"><option value="">All types</option>',
        '<option value="media">Recordings</option><option value="folder">Folders</option>',
        '<option value="txt">TXT</option><option value="srt">SRT</option><option value="vtt">VTT</option></select>',
        '<select data-id="sort" aria-label="Sort files"><option value="name">Name A–Z</option>',
        '<option value="recent">Newest first</option><option value="size">Largest first</option>',
        '<option value="type">File type</option></select></div>',
        '<div class="bf-actions" data-id="pastebar" hidden><span data-id="pending"></span>',
        '<button data-id="paste" class="bf-primary">Place here</button><button data-id="cancel">Cancel</button></div>',
        '<form data-id="editor" hidden><label data-id="caption" for="bf-name"></label>',
        '<div class="bf-controls"><input type="text" required id="bf-name" data-id="name" maxlength="255">',
        '<button type="submit" class="bf-primary">Save</button><button type="button" data-id="discard">Cancel</button></div>',
        '<div data-id="example" aria-live="polite"></div></form>',
        '<div class="bf-select"><label><input type="checkbox" data-id="all"> Select visible</label>',
        '<span data-id="summary" aria-live="polite"></span></div>',
        '<div data-id="list" class="bf-list" role="group" aria-label="Folder contents"></div>',
        '<div class="bf-actions" data-id="tools" hidden>',
        '<button data-id="review" class="bf-primary">Transcribe</button><button data-id="preview">Preview</button>',
        '<button data-id="download">Download</button><button data-id="zip">ZIP</button>',
        '<button data-id="related">Related files</button><button data-id="rename">Rename</button><button data-id="move">Move</button>',
        '<button data-id="copy">Copy</button><button data-id="trash" class="bf-danger">Move to trash</button>',
        '<button data-id="restore">Restore</button><button data-id="purge" class="bf-danger">Delete forever</button></div>',
        '<div class="bf-foot"><span data-id="message" role="status"></span>',
        '<button data-id="transfer">Upload files</button></div>',
        '<dialog data-id="viewer" aria-label="File preview"><div class="bf-head"><strong data-id="title"></strong>',
        '<button data-id="dismiss">Close preview</button></div><div data-id="content"></div></dialog>'
    ].join('');
    toolbar.append(dialog);
    const el = id => dialog.querySelector('[data-id="' + id + '"]');
    const button = (title, action) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.textContent = title;
        b.onclick = action;
        return b;
    };
    const labels = {input: 'Input', uploads: 'Uploads', output: 'Results'};
    let editing = null;
    let path = ['uploads'], rows = [], visible = [], trash = false;
    let keys = new Set(), anchor = null, clipboard = null, busy = false, audioURL;
    const selection = () => visible.filter(row => keys.has(row.key));
    const refs = items => items.map(({key, stamp}) => ({key, stamp}));
    const message = text => { el('message').textContent = text; };
    const readonly = () => path[0] === 'input';
    const details = items => items.length + ' selected · ' +
        fileSize(items.reduce((total, row) => total + row.size, 0)) +
        (items.some(row => row.folder) ? ' + folder contents' : '');

    async function api(data, binary = false) {
        const response = await fetch('./buzz-files', {
            method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
            headers: {'Content-Type': 'application/json', 'X-Buzz-Files': '1'},
            body: JSON.stringify({path, ...data})
        });
        if (!response.ok) {
            const value = await response.json().catch(() => ({}));
            throw Error(value.error || 'Files unavailable. Check your session.');
        }
        if (binary) {
            if (response.headers.get('Content-Type') !== 'application/octet-stream') throw Error('Download unavailable.');
            if (binary === 'stream') return response.body;
            return response.blob();
        }
        return response.json();
    }

    async function run(fn) {
        if (busy) return;
        busy = true;
        dialog.setAttribute('aria-busy', 'true');
        message('Working…');
        try { await fn(); }
        catch (e) { message(e.message || 'Request failed. Refresh before retrying.'); }
        finally {
            busy = false;
            dialog.removeAttribute('aria-busy');
        }
    }

    function update(singleRow = null) {
        const items = selection(), single = items.length === 1, files = items.every(r => !r.folder);
        el('summary').textContent = items.length ? details(items) : visible.length + ' of ' + rows.length;
        el('all').checked = items.length > 0 && items.length === visible.length;
        el('all').indeterminate = items.length > 0 && items.length < visible.length;
        el('all').disabled = !visible.length;
        el('tools').hidden = !items.length || Boolean(clipboard);
        const show = {
            review: !trash && items.every(r => r.media), preview: !trash && single && items[0].preview,
            download: !trash && single && files, zip: !trash && files,
            related: !trash && single && files, rename: !trash && !readonly(), move: !trash && !readonly(),
            copy: !trash && files, trash: !trash && !readonly(), restore: trash, purge: trash
        };
        for (const [id, allowed] of Object.entries(show)) el(id).hidden = !allowed;
        el('pastebar').hidden = !clipboard;
        el('paste').disabled = !clipboard || readonly() || trash ||
            (clipboard.op === 'move' && clipboard.path[0] !== path[0]);
        if (clipboard) el('pending').textContent = (clipboard.op === 'move' ? 'Move ' : 'Copy ') +
            clipboard.items.length + ' · Choose a destination folder';
        const lines = el('list').children;
        const stop = singleRow === null ? lines.length : singleRow + 1;
        for (let i = singleRow ?? 0; i < stop; i++) {
            const row = lines[i];
            const selected = keys.has(visible[i].key);
            row.firstElementChild.checked = selected;
            row.classList.toggle('bf-selected', selected);
        }
    }

    function draw(reset = true) {
        stopEditing();
        if (reset) { keys.clear(); anchor = null; }
        visible = fileRows(rows, el('search').value, el('filter').value, el('sort').value);
        const list = el('list');
        list.replaceChildren();
        if (!visible.length) list.textContent = rows.length ? 'No matches. Try another search or file type.' :
            trash ? 'No deleted items in this folder.' : 'This folder is empty.';
        const group = document.createDocumentFragment();
        for (const [index, row] of visible.entries()) {
            const line = document.createElement('div');
            line.className = 'bf-row';
            const box = document.createElement('input');
            box.type = 'checkbox';
            box.setAttribute('aria-label', 'Select ' + row.name);
            function choose(event, checked) {
                if (event.shiftKey) keys = fileSelection(visible, keys, anchor, row.key, true, checked);
                else if (checked) keys.add(row.key);
                else keys.delete(row.key);
                if (!event.shiftKey || anchor === null) anchor = row.key;
                update(event.shiftKey ? null : index);
            }
            box.onclick = event => choose(event, box.checked);
            const name = button(row.name, event => {
                if (row.folder && !trash && !event.ctrlKey && !event.metaKey && !event.shiftKey)
                    go([...path, row.name]);
                else choose(event, !keys.has(row.key));
            });
            name.className = 'bf-name';
            name.title = row.name;
            const kind = document.createElement('span');
            kind.textContent = row.folder ? 'Folder' : row.ext.toUpperCase().slice(0, 6) || 'File';
            kind.className = 'bf-kind';
            const info = document.createElement('span');
            info.className = 'bf-info';
            info.textContent = (row.folder ? '' : fileSize(row.size) + ' · ') +
                (Math.abs(row.modified) <= 8640000000000 ? fileDate.format(row.modified * 1000) : 'Unknown date');
            if (!trash && !readonly()) {
                line.draggable = true;
                line.ondragstart = e => {
                    if (busy || clipboard) { e.preventDefault(); return; }
                    if (!keys.has(row.key)) {
                        keys = new Set([row.key]);
                        update();
                    }
                    e.dataTransfer.effectAllowed = 'move';
                    e.dataTransfer.setData('application/x-buzz-selection', 'move');
                };
                if (row.folder) {
                    line.ondragover = e => {
                        if (e.dataTransfer.types.includes('application/x-buzz-selection') && !keys.has(row.key))
                            e.preventDefault();
                    };
                    line.ondrop = e => {
                        if (!e.dataTransfer.types.includes('application/x-buzz-selection')) return;
                        e.preventDefault();
                        const batch = selection();
                        if (busy || keys.has(row.key) || !batch.length || batch.length > 200) return;
                        if (window.confirm('Move ' + batch.length + ' items to ' + row.name + '?'))
                            run(() => change('move', path, batch, {to: [...path, row.name]}));
                    };
                }
            }
            line.append(box, kind, name, info);
            group.append(line);
        }
        list.append(group);
        update();
    }

    async function load(next, bin, note, reset = true) {
        const data = await api({op: 'list', path: next, trash: bin});
        path = next.slice();
        rows = data.rows;
        trash = bin;
        if (reset) el('filter').value = el('search').value = '';
        el('roots').replaceChildren(...data.roots.map(root => {
            const b = button(labels[root], () => go([root]));
            b.setAttribute('aria-pressed', String(root === path[0]));
            return b;
        }));
        el('space').textContent = fileSize(data.free) + ' free';
        el('path').replaceChildren(...path.map((part, i) =>
            button(i === 0 ? labels[part] : part, () => go(path.slice(0, i + 1)))));
        el('bin').textContent = trash ? 'Back to folder' : 'Trash';
        el('bin').hidden = readonly();
        el('mkdir').hidden = readonly() || trash;
        draw();
        message(note || (data.skipped ? data.skipped + ' unsupported items hidden.' :
            trash ? 'Trash for this folder. Restore items before moving them.' :
            readonly() ? 'Read-only input. Copy files to a writable folder to organize them.' :
            'Shift-click for a range. Ctrl+A selects visible items.'));
    }

    function go(next, bin = false) { return run(() => load(next, bin)); }
    function open(root = 'uploads') {
        if (busy) return;
        clipboard = null;
        rows = [];
        keys.clear();
        el('list').replaceChildren();
        el('roots').replaceChildren();
        el('path').replaceChildren();
        el('space').textContent = '';
        el('mkdir').hidden = el('bin').hidden = el('tools').hidden = el('pastebar').hidden = true;
        el('summary').textContent = '';
        path = [root];
        trash = false;
        dialog.showModal();
        go(path);
    }

    async function change(action, source, items, extra) {
        const result = await api({op: action, path: source, items: refs(items), ...extra});
        clipboard = null;
        const note = batchMessage(result, items);
        await load(path, trash, note, false);
    }

    function stopEditing() {
        editing = null;
        el('editor').hidden = true;
        el('name').value = '';
        el('example').textContent = '';
    }
    el('discard').onclick = stopEditing;
    el('name').oninput = () => {
        if (!editing || editing.items.length < 2) return;
        const names = renamedFiles(editing.items, el('name').value);
        el('example').textContent = names.slice(0, 3).join(' / ') + (names.length > 3 ? ' ...' : '');
    };
    el('editor').onsubmit = event => {
        event.preventDefault();
        if (!editing || busy) return;
        const {action, items} = editing;
        const name = el('name').value;
        const extra = action === 'mkdir' ? {name} : {names: renamedFiles(items, name)};
        if (items.length > 1 && !window.confirm('Rename ' + items.length + ' items in the order shown?')) return;
        run(() => change(action, path, items, extra));
    };
    function command(action) {
        if (busy) return;
        const items = selection();
        if (items.length > 200) return message('Select up to 200 items per action.');
        if (!items.length && action !== 'mkdir') return;
        if (action === 'copy' || action === 'move') {
            clipboard = {op: action, path: path.slice(), items};
            keys.clear();
            update();
            return;
        }
        if (action === 'mkdir' || action === 'rename') {
            editing = {action, items: action === 'mkdir' ? [] : items};
            el('caption').textContent = action === 'mkdir' ? 'New folder name' :
                items.length === 1 ? 'New name' : 'Name prefix for ' + items.length + ' items in display order';
            el('editor').hidden = false;
            el('name').value = action === 'rename' && items.length === 1 ? items[0].name : '';
            el('example').textContent = '';
            el('name').focus();
            el('name').select();
            return;
        }
        if (action === 'trash' || action === 'purge' || action === 'restore') {
            const label = {trash: 'Move to this folder’s trash?', purge: 'Permanently delete? This cannot be undone.', restore: 'Restore to this folder?'}[action];
            if (window.confirm(label + '\n' + details(items) + '\n' +
                items.slice(0, 4).map(r => r.name).join('\n') + (items.length > 4 ? '\n…' : '')))
                run(() => change(action, path, items, {}));
            return;
        }
        if (action === 'review') {
            if (!window.confirm('Review ' + items.length + ' recordings in Buzz? Skip this step if folder watch already imported them.')) return;
            run(async () => {
                await api({op: action, items: refs(items)});
                dialog.close();
            });
            return;
        }
        run(async () => {
            if (action === 'download' && window.showSaveFilePicker && items[0].size > 256 * 1024 * 1024) {
                const handle = await window.showSaveFilePicker({suggestedName: items[0].name});
                const body = await api({op: action, items: refs(items)}, 'stream');
                await body.pipeTo(await handle.createWritable());
                message('Saved.');
                return;
            }
            const blob = await api({op: action, items: refs(items)}, true);
            if (action === 'preview') await showPreview(items[0], blob);
            else {
                const link = document.createElement('a');
                link.href = URL.createObjectURL(blob);
                link.download = action === 'zip' ? 'Buzz-selection.zip' : items[0].name;
                link.click();
                setTimeout(() => URL.revokeObjectURL(link.href), 30000);
            }
            message('Ready.');
        });
    }

    async function showPreview(row, blob) {
        el('title').textContent = row.name;
        const content = el('content');
        content.replaceChildren();
        if (['wav','mp3','ogg','flac','m4a','aac','opus'].includes(row.ext)) {
            const audio = document.createElement('audio');
            audio.controls = true;
            audioURL = URL.createObjectURL(blob);
            audio.src = audioURL;
            audio.onerror = () => { content.textContent = 'This browser cannot play the recording.'; };
            content.append(audio);
        } else {
            const pre = document.createElement('pre');
            pre.textContent = await blob.text();
            const words = pre.textContent.match(/\S+/gu)?.length || 0;
            const copy = button('Copy text', async () => {
                try { await navigator.clipboard.writeText(pre.textContent); copy.textContent = 'Copied'; }
                catch { copy.textContent = 'Select text to copy manually'; }
            });
            content.append(words + ' words ', copy, pre);
        }
        el('viewer').showModal();
    }

    for (const id of ['mkdir','rename','copy','move','trash','restore','purge','preview','review','download','zip'])
        el(id).onclick = () => command(id);
    el('related').onclick = () => {
        const stem = row => row.name.replace(/\.[^.]+$/, '').toLowerCase();
        const first = selection()[0];
        if (!first) return;
        keys = new Set(visible.filter(row => !row.folder && stem(row) === stem(first)).map(row => row.key));
        update();
        message('Selected visible files with the same base name.');
    };
    el('dismiss').onclick = () => el('viewer').close();
    el('viewer').onclose = () => {
        el('content').querySelector('audio')?.pause();
        el('content').replaceChildren();
        if (audioURL) URL.revokeObjectURL(audioURL);
        audioURL = null;
    };
    el('paste').onclick = () => {
        const batch = clipboard;
        if (batch && window.confirm('Place ' + batch.items.length + ' items in /' + path.join('/') + '? Existing names are skipped.'))
            run(() => change(batch.op, batch.path, batch.items, {to: path}));
    };
    el('cancel').onclick = () => { clipboard = null; update(); };
    el('close').onclick = () => dialog.close();
    el('transfer').onclick = () => { dialog.close(); transfer(); };
    el('refresh').onclick = () => run(() => load(path, trash, '', false));
    el('bin').onclick = () => go(path, !trash);
    el('search').oninput = () => draw();
    el('filter').onchange = () => draw();
    el('sort').onchange = () => draw(false);
    function toggleAll(on) { keys = new Set(on ? visible.map(r => r.key) : []); anchor = null; update(); }
    el('all').onchange = () => toggleAll(el('all').checked);
    dialog.addEventListener('cancel', e => { if (busy) e.preventDefault(); });
    dialog.addEventListener('click', e => {
        if (busy) { e.preventDefault(); e.stopImmediatePropagation(); }
    }, true);
    dialog.addEventListener('keydown', event => {
        event.stopPropagation();
        if (busy || el('viewer').open || event.target.matches('input[type=search],input[type=text],select')) return;
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'a') {
            event.preventDefault();
            toggleAll(true);
        }
        if (event.key === 'Delete' && !readonly() && !trash && !clipboard && !event.repeat) {
            event.preventDefault();
            command('trash');
        }
    });
    dialog.onclose = () => {
        stopEditing();
        rows = [];
        visible = [];
        keys.clear();
        clipboard = null;
        el('list').replaceChildren();
        el('search').value = '';
        message('');
    };
    return open;
}
