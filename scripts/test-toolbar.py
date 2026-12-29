#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Drive the real toolbar in a disposable Chromium profile with fake transport."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

APP = Path(__file__).resolve().parents[1] / "rootfs/opt/noVNC/app"
PAGE = """<!doctype html><meta charset="utf-8"><title>Fixture</title>
<style>body {margin:0}.visually-hidden {position:absolute;width:1px;height:1px;overflow:hidden}</style>
<section id="buzz-startup"><h1 id="buzz-startup-title"></h1>
<p id="buzz-startup-message"></p><button id="buzz-retry"></button></section>
<div id="fmgr_modal" hidden><div class="fmgr-dialog"><div class="fmgr-file-list"></div>
<span class="fmgr-current-path"></span><button class="fmgr-upload-btn"></button></div></div>
<div id="fmgr_modal_label"></div><button id="noVNC_file_manager_button"></button>
<div id="noVNC_microphone_section"><button id="noVNC_microphone_button"></button></div>
"""
MOCK = """
const callbacks = {};
const sent = [];
const KeyTable = {XK_u:117, XK_Control_L:65507, XK_Alt_L:65513};
const UI = {connected:true,rfb:{sendKey(...keys){sent.push(keys)},focus(){}}};
const folders = [];
const FileManager = {addEventListener(name,cb){callbacks[name]=cb},open(path){folders.push(path)}};
const bootstrap = {Modal:{getOrCreateInstance(el){return {
    show(){el.hidden=false},hide(){el.hidden=true;el.dispatchEvent(new Event('hidden.bs.modal'))}
}}}};
let mcpOn = false;
const fetch = async (url, opts) => url === './buzz-files' && JSON.parse(opts.body).action === 'mcp' ? {
    ok:true, json:async () => {
        const req = JSON.parse(opts.body);
        if (req.operation === 'rotate') mcpOn = true;
        if (req.operation === 'disable') mcpOn = false;
        return {ready:true,enabled:mcpOn,read:true,submit:true,token:req.operation === 'rotate' ? 'fixture' : null};
    }
} : url === './buzz-files' ? {ok:true, json:async () => ({
    rows:['test2.wav','test10.wav','private.txt'].map((name,i) => ({
        name, key:name, size:1024, modified:1, stamp:'abc', ext:name.split('.')[1], media:i<2
    })), roots:['uploads','input','output'], free:1073741824
})} : ({ok:true, json:async () => ({
    history:{status:'saved',events:[{event:'start',path:'PRIVATE'}]},
    schema:1, desktop:'ready', updated_at:1234, gpu:{state:'vulkan',backend:'intel',model:'Intel Arc A380'},
    jobs:{phase:'transcribing',percent:51,queued:3,finished:1,filename:'PRIVATE'},
    storage:{config:'ok',output:'low'}, image_version:'dev', buzz_version:'1.4.5'
})});
"""
CHECKS = """
setTimeout(async () => {
    function check(value, message) { if (!value) throw Error(message); }
    check(byId('jobs').textContent === 'Jobs 51%', 'progress');
    check(toolbar.scrollWidth <= document.documentElement.clientWidth + 1, 'overflow');
    const indicator = toolbar.querySelector('.buzz-gpu');
    indicator.querySelector('summary').click();
    const bounds = indicator.querySelector('div').getBoundingClientRect();
    check(indicator.open && indicator.dataset.light === 'yellow', 'gpu light');
    check(indicator.textContent.includes('Intel Arc A380') && indicator.textContent.includes('Whisper.cpp'), 'gpu info');
    check(bounds.left >= 0 && bounds.right <= innerWidth && bounds.width > 0, 'gpu panel width');
    document.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape'}));
    check(!indicator.open, 'gpu close');
    byId('jobs').click();
    check(panel.open && byId('stats').textContent.includes('3 queued'), 'job dialog');
    byId('close').click();
    byId('more').click();
    await new Promise(resolve => setTimeout(resolve, 10));
    check(byId('heading').textContent === 'Settings' && byId('mcp-badge').textContent === 'Off', 'default settings');
    byId('mcp').open = true;
    byId('mcp-enabled').click();
    await new Promise(resolve => setTimeout(resolve, 10));
    check(mcpOn && byId('mcp-key').value === 'fixture' && !byId('mcp-connect').hidden, 'enable MCP');
    byId('mcp-enabled').click();
    await new Promise(resolve => setTimeout(resolve, 10));
    check(!mcpOn && !byId('mcp-key').value && byId('mcp-connect').hidden, 'disable MCP');
    byId('mcp').open = false;
    check(byId('storage').textContent.includes('Under 1 GiB'), 'storage');
    const downloads = [];
    HTMLAnchorElement.prototype.click = function(){downloads.push(this.download)};
    byId('download-status').click();
    byId('download-history').click();
    check(downloads.join() === 'buzz-diagnostics.json,buzz-diagnostics-history.json', 'direct downloads');
    byId('preview').open = true;
    byId('include-history').click();
    check(JSON.parse(byId('report').textContent).history.length === 1, 'preview');
    check(!byId('report').hidden && !byId('report').textContent.includes('PRIVATE'), 'privacy');
    byId('close').click();
    byId('audio-menu').querySelector('summary').click();
    check(byId('audio-menu').open && byId('mic-state').textContent, 'microphone menu');
    document.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape'}));
    check(!byId('audio-menu').open, 'microphone close');
    const dt = new DataTransfer();
    dt.items.add(new File(['sample'], 'sample.wav'));
    let received;
    FileManager.upload = files => {received = files[0].name; return true};
    window.dispatchEvent(new DragEvent('drop',{dataTransfer:dt}));
    check(folders.at(-1) === '/uploads', 'drop folder');
    callbacks.directory('/uploads');
    check(received === 'sample.wav', 'drop transfer');
    bootstrap.Modal.getOrCreateInstance(modal).hide();
    byId('files').click();
    await new Promise(resolve => setTimeout(resolve, 15));
    const lib = byId('library');
    const control = id => lib.querySelector('[data-id="' + id + '"]');
    check(lib.open && control('list').children.length === 3, 'file browser');
    check(lib.scrollWidth <= lib.clientWidth + 1, 'file browser width');
    const first = control('list').firstElementChild;
    first.querySelector('input').click();
    check(first.classList.contains('bf-selected') && control('all').indeterminate, 'single selection');
    first.querySelector('input').click();
    check(!first.classList.contains('bf-selected') && !control('all').indeterminate, 'clear selection');
    control('all').click();
    check(control('summary').textContent.includes('3 selected'), 'select visible');
    control('filter').value = 'media';
    control('filter').dispatchEvent(new Event('change'));
    check(!control('all').checked && control('tools').hidden, 'filter deselects');
    control('all').click();
    check(!control('review').hidden && !control('zip').hidden, 'recording batch');
    control('bin').click();
    await new Promise(resolve => setTimeout(resolve, 15));
    control('all').click();
    check(control('trash').hidden && !control('restore').hidden, 'restore');
    control('close').click();
    openManager('download');
    check(folders.at(-1) === '/output' && !filter.hidden, 'output');
    const entry = document.createElement('div');
    entry.setAttribute('data-fmgr-file-name', 'sample.srt');
    modal.querySelector('.fmgr-file-list').append(entry);
    format.value = 'txt';
    format.dispatchEvent(new Event('change'));
    check(entry.classList.contains('buzz-filtered'), 'format filter');
    format.value = 'srt';
    format.dispatchEvent(new Event('change'));
    check(!entry.classList.contains('buzz-filtered'), 'matching format');
    bootstrap.Modal.getOrCreateInstance(modal).hide();
    openManager('upload');
    check(review.hidden, 'early review');
    callbacks.uploaded('/uploads');
    check(!review.hidden, 'review');
    review.click();
    check(sent.length === 6 && sent[2][0] === 117 && sent[5][2] === false, 'key release');
    document.body.dataset.test = 'passed';
}, 100);
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser", nargs="?", default="google-chrome")
    args = parser.parse_args()
    scripts = []
    for name in ("buzz-workspace", "buzz-status", "buzz-files", "buzz-toolbar"):
        src = (APP / (name + ".js")).read_text(encoding="utf8")
        scripts.append(re.sub(r"^import .*?;|^export ", "", src, flags=re.M))
    with tempfile.TemporaryDirectory() as folder:
        page = Path(folder) / "test.html"
        css = (APP / "buzz-toolbar.css").read_text(encoding="utf8")
        page.write_text(PAGE + "<style>" + css + "</style><script type=module>" +
                        MOCK + "\n".join(scripts) + CHECKS + "</script>", encoding="utf8")
        for width in (360, 768, 1366):
            result = subprocess.run([args.browser, "--headless", "--disable-background-networking",
                                     "--disable-breakpad", "--disable-crash-reporter", "--metrics-recording-only",
                                     "--disable-component-update", "--disable-sync",
                                     "--host-resolver-rules=MAP * ~NOTFOUND", "--no-first-run", "--no-default-browser-check",
                                     f"--user-data-dir={folder}/profile-{width}",
                                     f"--window-size={width},840", "--virtual-time-budget=600",
                                     "--dump-dom", page.as_uri()], timeout=35, capture_output=True)
            if result.returncode or b'data-test="passed"' not in result.stdout:
                raise SystemExit(f"Toolbar failed at requested width {width}, exit {result.returncode}. " +
                                 result.stderr.decode(errors="replace")[-350:])
            print(f"PASS: toolbar interaction at requested width {width}")


if __name__ == "__main__":
    main()
