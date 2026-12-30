#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Add Buzz's toolbar, a small file-manager API and microphone proxy mode to the pinned GUI base."""
from pathlib import Path
import argparse


PATCHES = (
    ("../base/etc/nginx/default_site.conf", "server {", """# Guard all browser upgrades before dispatch to base services.
map $http_upgrade $buzz_upgrade {
    "" 0;
    default 1;
}
map $http_origin $buzz_origin {
    default "";
    ~^https?://([^/]+)$ $1;
}
map $host $buzz_allowed {
    include /etc/buzz-hosts.conf;
}
server {
    if ($buzz_allowed = 0) { return 403; }
    set $buzz_reject $buzz_upgrade;
    if ($buzz_origin = $http_host) { set $buzz_reject 0; }
    if ($buzz_reject) { return 403; }"""),
    ("../../etc/cont-init.d/10-web-microphone.sh", 'if is-bool-val-false "${SECURE_CONNECTION:-0}"; then', """# Buzz: the microphone is reached through an HTTPS proxy (for example Tailscale
# Serve) or Buzz's own secure web port, so Buzz-managed setups skip this check.
if is-bool-val-false "${SECURE_CONNECTION:-0}" && [ "${BUZZ_MICROPHONE_MANAGED:-0}" != 1 ]; then"""),
    ("service-worker.js", "    // File-manager downloads are large, one-off GETs; do not cache them.", """    // Status is live data, not an offline shell asset.
    if (url.pathname.endsWith('/buzz-status.json') || url.pathname.endsWith('/buzz-files')) return false;

    // File-manager downloads are large, one-off GETs; do not cache them."""),
    ("../base/etc/nginx/default_site.conf", "\troot /opt/noVNC;", """\troot /opt/noVNC;
    # MCP clients use bearer auth on a dedicated socket. Never route these
    # requests to the desktop or the settings/file-management handler.
    location = /buzz-mcp-verify {
        internal;
        access_log off;
        proxy_method GET;
        proxy_pass_request_body off;
        proxy_set_header Content-Length "";
        proxy_set_header Cookie "";
        proxy_set_header Authorization $http_authorization;
        proxy_pass http://unix:/dev/shm/buzz-status/mcp.sock:/verify;
    }
    location = /mcp {
        if (!-f /dev/shm/buzz-status/mcp.enabled) { return 404; }
        auth_request /buzz-mcp-verify;
        if ($request_method != POST) { return 405; }
        if ($http_origin != "") { return 403; }
        access_log off;
        client_max_body_size 16k;
        client_body_buffer_size 16k;
        proxy_set_header Cookie "";
        proxy_set_header Authorization $http_authorization;
        proxy_read_timeout 20s;
        proxy_pass http://unix:/dev/shm/buzz-status/mcp.sock:/mcp;
    }
    # Inherit the server's auth_request. No external port or arbitrary URI forwarding.
    location = /buzz-files {
        if ($request_method != POST) { return 405; }
        access_log off;
        client_max_body_size 128k;
        client_body_buffer_size 128k;
        proxy_set_header Host $http_host;
        proxy_set_header Cookie "";
        proxy_set_header Authorization "";
        proxy_buffering off;
        proxy_read_timeout 180s;
        proxy_pass http://unix:/dev/shm/buzz-status/files.sock:/buzz-files;
    }
    # Same authentication as the desktop. Only this allowlisted snapshot is public.
    location = /buzz-status.json {
        alias /dev/shm/buzz-status/public.json;
        default_type application/json;
        access_log off;
        add_header Cache-Control "no-store" always;
    }"""),
    ("index.html", "<body>", """<body>
    <section id="buzz-startup" role="status" aria-live="polite">
        <div class="buzz-startup-card">
            <h1 id="buzz-startup-title">Starting Buzz…</h1>
            <p id="buzz-startup-message">Preparing your transcription workspace. First startup can take a little longer.</p>
            <button id="buzz-retry" type="button" hidden>Retry connection</button>
            <p>You can leave this page open while Buzz starts.</p>
        </div>
    </section>"""),
    ("index.html", "</head>", """    <!-- Buzz file-transfer toolbar -->
    <link rel="stylesheet" href="app/buzz-toolbar.css?v=UNIQUE_VERSION">
    <script type="module" src="app/buzz-toolbar.js?v=UNIQUE_VERSION"></script>
</head>"""),
    ("app/fileManager.js", "        'disabled': [],", "        'disabled': [],\n        'directory': [],\n        'uploaded': [],"),
    ("app/fileManager.js", """                terminateUpload(false);
            }
        }
    }

    function terminateUpload""", """                const folder = activeUpload.destDir;
                terminateUpload(false);
                moduleEventCallbacks['uploaded'].forEach(func => func(folder));
            }
        }
    }

    function terminateUpload"""),
    ("app/fileManager.js", "        fileList.innerHTML = files.map(file => {",
     "        fileList.innerHTML = files.filter(file => file.name !== '.buzz-trash' && !file.name.startsWith('.buzz-copy-')).map(file => {"),
    ("app/fileManager.js", "    function openFileManager() {", "    function openFileManager(initialPath = '/') {"),
    ("app/fileManager.js", "            currentPath = '/';", "            currentPath = initialPath;"),
    ("app/fileManager.js", "                        renderFileList(data.req.path, data.files);", """                        renderFileList(data.req.path, data.files);
                        moduleEventCallbacks['directory'].forEach(func => func(data.req.path));"""),
    ("app/fileManager.js", """        open: function() {
            return openFileManager();
        },""", """        open: function(initialPath = '/') {
            return openFileManager(initialPath);
        },

        upload: function(files) {
            if (!webSocketConnected || !fileManagerOpened || !files.length) return false;
            if (activeUpload || currentPath !== '/uploads') return false;
            uploadFiles(files);
            return true;
        },"""),
)


def patch(root):
    # Validate every anchor before writing: upstream drift must fail the build.
    changes = {}
    for relative, old, new in PATCHES:
        path = root / relative
        source = changes.get(path, path.read_text())
        if source.count(old) != 1:
            raise ValueError(f"GUI base changed: expected one patch anchor in {relative}")
        changes[path] = source.replace(old, new, 1)
    for path, source in changes.items():
        path.write_text(source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path("/opt/noVNC"))
    patch(parser.parse_args().root)
