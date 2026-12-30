#!/bin/sh
# SPDX-License-Identifier: MIT
# Disposable CPU/browser integration test for a built Linux image.
set -eu
buzz_image=${1:-buzz-unraid:0.1.2-dev}
buzz_name="buzz-smoke-$$"
buzz_created=0
cleanup() {
    if [ "$buzz_created" = 1 ]; then
        docker logs "$buzz_name" > "${TMPDIR:-/tmp}/$buzz_name.log" 2>&1 || true
        docker rm -fv "$buzz_name" >/dev/null
    fi
}
trap cleanup EXIT INT TERM
# The anonymous /config mount is removed with this disposable container.
docker create --name "$buzz_name" --platform linux/amd64 \
    -p 127.0.0.1::5800 --shm-size=1g \
    -v /config -v /uploads -v /output \
    -e BUZZ_FORCE_CPU=true -e BUZZ_ALLOWED_HOSTS=localhost "$buzz_image" >/dev/null
buzz_created=1
wait_healthy() {
    buzz_attempt=0
    while [ "$buzz_attempt" -lt 60 ]; do
        if [ "$(docker inspect --format '{{.State.Health.Status}}' "$buzz_name")" = healthy ]; then
            return 0
        fi
        [ "$(docker inspect --format '{{.State.Running}}' "$buzz_name")" = true ] || break
        buzz_attempt=$((buzz_attempt + 1))
        sleep 5
    done
    docker logs --tail 100 "$buzz_name"
    printf '%s\n' 'FAIL: Buzz did not become healthy' >&2
    exit 1
}
docker start "$buzz_name" >/dev/null
wait_healthy
docker exec "$buzz_name" python -c '
import json
from pathlib import Path
from urllib.request import urlopen
mounts = [line.split() for line in Path("/proc/self/mountinfo").read_text().splitlines()]
assert any(parts[4] == "/dev/shm" and parts[parts.index("-") + 1] == "tmpfs" for parts in mounts)
assert (Path("/dev/shm/buzz-status/heartbeat.json").stat().st_dev == Path("/dev/shm").stat().st_dev)
assert (Path("/dev/shm/buzz-status/public.json").stat().st_dev == Path("/dev/shm").stat().st_dev)
# The monitor publishes every two seconds, independently of Docker health.
import time
deadline = time.monotonic() + 10
while True:
    with urlopen("http://127.0.0.1:5800/buzz-status.json", timeout=5) as response:
        assert "no-store" in response.headers["Cache-Control"]
        report = json.load(response)
    if report["desktop"] == "ready" or time.monotonic() >= deadline:
        break
    time.sleep(0.5)
assert report["schema"] == 1 and report["desktop"] == "ready"
assert set(report) == {"schema", "image_version", "buzz_version", "desktop", "gpu", "cpu_mode", "uptime_seconds", "updated_at", "events", "jobs", "storage", "history"}
history = report["history"]
assert set(history) == {"events", "status", "pending"}
assert history["status"] == "saved" and 0 < len(history["events"]) <= 40
assert Path("/config/buzz-history.json").stat().st_size > 0
for event in history["events"]:
    assert set(event) == {"seconds", "event", "desktop", "gpu", "backend", "cpu_mode", "phase"}
assert report["jobs"]["phase"] == "idle"
assert set(report["jobs"]) == {"phase", "percent", "elapsed", "export_warnings", "queued", "failed", "skipped", "finished", "cancelled"}
assert set(report["storage"]) <= {"config", "input", "output", "uploads"}
assert report["cpu_mode"] is True
# Measure only the status process on a disposable CPU boot, never user data.
monitors = []
for proc in Path("/proc").glob("[0-9]*/cmdline"):
    try:
        args = proc.read_bytes().split(b"\0")
    except (FileNotFoundError, PermissionError, ProcessLookupError):
        continue
    if len(args) >= 2 and args[0] == b"/opt/buzz/buzz-runtime" and args[1].isdigit():
        monitors.append(proc.parent)
assert len(monitors) == 1
print("Native monitor", next(line for line in (monitors[0] / "status").read_text().splitlines()
                            if line.startswith("VmRSS:")))
from buzz_exports import save_new
target = Path("/output/fixture.txt")
target.write_text("prior")
saved = save_new(target, target.parent, lambda p: Path(p).write_text("new"))
assert saved.name == "fixture (2).txt" and saved.read_text() == "new"
assert target.read_text() == "prior"
saved.unlink()
target.unlink()
assert report["gpu"]["state"] in {"checking", "cpu"}
with urlopen("http://127.0.0.1:5800/") as response:
    assert b"buzz-startup" in response.read()
# Test the protected workspace through nginx using only anonymous test volumes.
from urllib.request import Request
from urllib.error import HTTPError
def files(origin, binary=False, **query):
    request = Request("http://127.0.0.1:5800/buzz-files", data=json.dumps(query).encode(),
                      headers={"Origin":origin,"Content-Type":"application/json","X-Buzz-Files":"1"})
    with urlopen(request, timeout=10) as reply:
        assert "no-store" in reply.headers["Cache-Control"]
        return reply.read() if binary else json.load(reply)
origin = "http://127.0.0.1:5800"
try:
    urlopen(Request(origin + "/", headers={"Host":"other.test"}), timeout=5)
except HTTPError as error:
    assert error.code == 403
else:
    raise AssertionError("unknown host accepted")
assert not Path("/var/tmp/nginx/fmgr.conf").exists()
for source in ("https://other.test", "null", "", origin + ".invalid"):
    headers = {"Upgrade": "websocket", "Connection": "Upgrade"}
    if source:
        headers["Origin"] = source
    try:
        urlopen(Request(origin + "/", headers=headers), timeout=5)
    except HTTPError as error:
        assert error.code == 403
    else:
        raise AssertionError("foreign upgrade accepted")
try:
    urlopen(origin + "/buzz-files", timeout=5)
except HTTPError as error:
    assert error.code == 405
else:
    raise AssertionError("workspace accepted GET")
# Exercise the actual nginx -> MCP socket -> Rust path, with no user files.
def mcp(method, params, token, expected=200, **extra):
    message = {"jsonrpc":"2.0","method":method,"params":params}
    if expected != 202:
        message["id"] = 1
    headers = {"Content-Type":"application/json","Authorization":"Bearer " + token,
               "Accept":"application/json, text/event-stream", **extra}
    try:
        with urlopen(Request(origin + "/mcp", data=json.dumps(message).encode(),
                             headers=headers), timeout=10) as response:
            assert response.status == expected
            if expected == 200:
                return json.load(response)
    except HTTPError as error:
        assert error.code == expected
assert not files(origin, action="mcp", operation="status")["enabled"]
mcp("tools/list", {}, "invalid", 404)
key = files(origin, action="mcp", operation="rotate", read=True, submit=True)["token"]
mcp("tools/list", {}, "invalid", 401)
mcp("tools/list", {}, key, 403, Origin=origin)
assert mcp("initialize", {"protocolVersion":"2025-06-18"}, key)["result"]["protocolVersion"] == "2025-06-18"
mcp("notifications/initialized", {}, key, 202)
assert len(mcp("tools/list", {}, key)["result"]["tools"]) == 8
assert not mcp("tools/call", {"name":"buzz_queue"}, key)["result"]["isError"]
assert not mcp("tools/call", {"name":"buzz_list_models"}, key)["result"]["isError"]
target.write_text("synthetic transcript")
args = {"name":"buzz_get_transcript","arguments":{"file":target.name}}
result = mcp("tools/call", args, key)["result"]
assert json.loads(result["content"][0]["text"])["text"] == "synthetic transcript"
target.unlink()
assert files(origin, action="mcp", operation="permissions", read=False, submit=True)["enabled"]
assert mcp("tools/call", args, key)["error"]["code"] == -32602
new_key = files(origin, action="mcp", operation="rotate", read=False, submit=False)["token"]
mcp("tools/list", {}, key, 401)
assert mcp("tools/call", args, new_key)["error"]["code"] == -32602
assert not files(origin, action="mcp", operation="disable")["enabled"]
mcp("tools/list", {}, new_key, 404)
print("PASS: MCP handshake, authentication, discovery, transcript and revocation")
# Exercise actual native streaming, including the old spill boundary and UTF-8.
import io, zipfile
fixtures = {"sample-ø.txt": b"text", "empty.txt": b"", "large.wav": b"abc123" * 800000}
for name, data in fixtures.items():
    (Path("/uploads") / name).write_bytes(data)
def upload_sample(data):
    return urlopen(Request(origin + "/buzz-upload", data=data, headers={
        "Origin":origin, "X-Buzz-Files":"1", "Content-Type":"application/octet-stream",
        "X-Buzz-Name":"sample-new.wav".encode().hex()}), timeout=5)
with upload_sample(b"first") as response:
    assert response.status == 201
try:
    upload_sample(b"second")
except HTTPError as error:
    assert error.code == 409
else:
    raise AssertionError("upload overwrote existing file")
assert Path("/uploads/sample-new.wav").read_bytes() == b"first"
Path("/uploads/sample-new.wav").unlink()
items = [r for r in files(origin, op="list", path=["uploads"])["rows"] if r["name"] in fixtures]
assert len(items) == 3
# Hold a response open with no consumer. Listings must use a different worker.
slow = Path("/uploads/slow-test.wav")
with slow.open("wb") as handle:
    handle.truncate(300 << 20)
slow_item = next(row for row in files(origin, op="list", path=["uploads"])["rows"]
                 if row["name"] == slow.name)
request = Request(origin + "/buzz-files", data=json.dumps({
    "op":"download", "path":["uploads"], "items":[slow_item]}).encode(),
    headers={"Origin":origin,"Content-Type":"application/json","X-Buzz-Files":"1"})
with urlopen(request, timeout=5) as stalled:
    assert int(stalled.headers["Content-Length"]) == slow.stat().st_size
    assert stalled.read(1) == bytes(1)
    assert files(origin, op="list", path=["uploads"])["rows"]
slow.unlink()
bundle = files(origin, binary=True, op="zip", path=["uploads"], items=items)
with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
    assert archive.testzip() is None
    for name, data in fixtures.items():
        assert archive.read(name) == data
for row in items:
    assert files(origin, binary=True, op="download", path=["uploads"], items=[row]) == fixtures[row["name"]]
    (Path("/uploads") / row["name"]).unlink()
assert files(origin, op="mkdir", path=["uploads"], name="Samples")["done"] == 1
rows = files(origin, op="list", path=["uploads"])["rows"]
folder = next(row for row in rows if row["name"] == "Samples")
assert files(origin, op="trash", path=["uploads"], items=[folder])["done"] == 1
lost = files(origin, op="list", path=["uploads"], trash=True)["rows"]
assert files(origin, op="restore", path=["uploads"], items=lost)["done"] == 1
try:
    files("https://other.test", op="list", path=["uploads"])
except HTTPError as error:
    assert error.code == 403
else:
    raise AssertionError("unexpected origin accepted")
# Microphone available by default: ALSA routes to PulseAudio and the secure web
# port serves the same page over HTTPS while 5800 stays plain HTTP.
import ssl
assert "type pulse" in Path("/etc/asound.conf").read_text()
with urlopen("https://127.0.0.1:5801/", context=ssl._create_unverified_context()) as response:
    assert b"buzz-startup" in response.read()
'
docker exec -e SECURE_CONNECTION=1 -e WEB_LISTENING_PORT=5801 "$buzz_name" /opt/buzz/buzz-runtime health
docker exec --user 99:100 "$buzz_name" python /opt/buzz/check-install.py
docker exec --user 99:100 "$buzz_name" python -c \
    'from pathlib import Path; [ (Path(p)/"smoke.txt").write_text("persistent") for p in ("/config", "/uploads", "/output") ]'
docker stats --no-stream --format 'Cold start after smoke checks: {{.MemUsage}}, {{.PIDs}} tasks' "$buzz_name"
docker restart "$buzz_name" >/dev/null
wait_healthy
docker stats --no-stream --format 'Warm start: {{.MemUsage}}, {{.PIDs}} tasks' "$buzz_name"
docker exec "$buzz_name" python -c '
import json
from urllib.request import urlopen
import time
deadline = time.monotonic() + 10
while True:
    with urlopen("http://127.0.0.1:5800/buzz-status.json", timeout=5) as response:
        report = json.load(response)
    if report["desktop"] == "ready" and report["gpu"]["state"] == "cpu":
        break
    if time.monotonic() >= deadline:
        raise AssertionError((report["desktop"], report["gpu"]["state"]))
    time.sleep(0.5)
'
[ "$(docker inspect --format '{{.State.OOMKilled}}' "$buzz_name")" = false ]
# Verify the mounted files survive a restart.
docker exec "$buzz_name" python -c \
    'from pathlib import Path; assert all((Path(p)/"smoke.txt").read_text() == "persistent" for p in ("/config", "/uploads", "/output"))'
printf '%s\n' 'PASS: browser readiness, Buzz startup, user writes and restart persistence'
cleanup
buzz_created=0
sh "$(dirname "$0")/smoke-microphone.sh" "$buzz_image"
