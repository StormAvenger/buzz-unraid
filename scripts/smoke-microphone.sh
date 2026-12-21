#!/bin/sh
# SPDX-License-Identifier: MIT
# Disposable checks for the browser microphone (BUZZ_MICROPHONE, default on).
# on:  a test tone written to the base's Remote Microphone pipe must reach
#      Buzz's recording path (PortAudio -> ALSA default -> PulseAudio), and the
#      secure web port must serve HTTPS while the web port stays HTTP.
# off: no microphone service, ALSA routing or secure listener.
set -eu
buzz_image=${1:?image}
buzz_name=""
cleanup() {
    if [ -n "$buzz_name" ]; then
        docker logs "$buzz_name" > "${TMPDIR:-/tmp}/$buzz_name.log" 2>&1 || true
        docker rm -fv "$buzz_name" >/dev/null 2>&1 || true
        buzz_name=""
    fi
}
trap cleanup EXIT INT TERM

start_healthy() {
    buzz_name="buzz-smoke-mic-$1-$$"
    mode_env=""
    web_mode="${2:-auto}"
    if [ "$1" != default ]; then
        mode_env="BUZZ_MICROPHONE=$1"
    fi
    docker create --name "$buzz_name" --platform linux/amd64 --shm-size=1g \
        -v /config -v /uploads -v /output \
        -e BUZZ_FORCE_CPU=true -e BUZZ_WEB_MODE="$web_mode" ${mode_env:+-e "$mode_env"} "$buzz_image" >/dev/null
    docker start "$buzz_name" >/dev/null
    attempt=0
    while [ "$attempt" -lt 60 ]; do
        if [ "$(docker inspect --format '{{.State.Health.Status}}' "$buzz_name")" = healthy ]; then
            return 0
        fi
        if [ "$(docker inspect --format '{{.State.Running}}' "$buzz_name")" != true ]; then
            break
        fi
        attempt=$((attempt + 1))
        sleep 5
    done
    docker logs --tail 100 "$buzz_name"
    printf 'FAIL: BUZZ_MICROPHONE=%s did not become healthy\n' "$1" >&2
    exit 1
}

# start.sh exports the base settings to the init process (PID 1), and internal
# cont-env values live in /tmp/.cont-env-internal; neither reaches `docker exec`.
in_container() {
    # A stalled audio path must fail the check, not hang CI.
    timeout 180 docker exec -i "$@"
}

start_healthy default
in_container "$buzz_name" sh -c '. /tmp/.cont-env-internal && exec python -' <<'PY'
import json, math, os, struct, threading, time
from pathlib import Path
init_env = dict(item.split("=", 1) for item in Path("/proc/1/environ").read_text().split("\0") if "=" in item)
assert init_env.get("WEB_MICROPHONE") == "1", init_env.get("WEB_MICROPHONE")
assert init_env.get("SECURE_CONNECTION") == "0", init_env.get("SECURE_CONNECTION")
import ssl
from urllib.request import urlopen
with urlopen("http://127.0.0.1:5800/") as response:
    assert b"buzz-startup" in response.read()
with urlopen("https://127.0.0.1:5801/", context=ssl._create_unverified_context()) as response:
    assert b"buzz-startup" in response.read()
assert json.loads(Path("/tmp/.webdata.json").read_text())["microphoneSupport"] is True
assert "type pulse" in Path("/etc/asound.conf").read_text()
import numpy as np
import sounddevice as sd
rate = 48000
tone = struct.pack(f"<{rate}h", *(int(8000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(rate)))
stop = threading.Event()
def feed():
    # Stand-in for the browser stream: same s16le/48 kHz/mono format, real-time pace.
    # No O_CREAT: protected_fifos refuses it for FIFOs in sticky /tmp, even as root.
    with os.fdopen(os.open("/tmp/vnc-microphone.fifo", os.O_WRONLY), "wb", buffering=0) as fifo:
        while not stop.is_set():
            for offset in range(0, len(tone), 1920):
                if stop.is_set():
                    break
                fifo.write(tone[offset:offset + 1920])
                time.sleep(0.02)
threading.Thread(target=feed, daemon=True).start()
time.sleep(0.5)
recorded = sd.rec(rate, samplerate=rate, channels=1, dtype="int16")
sd.wait()
stop.set()
peak = int(np.abs(recorded).max())
assert peak > 2000, f"Remote Microphone tone did not reach PortAudio (peak {peak})"
print(f"PASS: browser microphone tone reached Buzz's recording path (peak {peak})")
PY
# Buzz runs as 99:100; it must see an input device through the same route.
in_container --user 99:100 "$buzz_name" sh -c '. /tmp/.cont-env-internal && exec python -c "
import sounddevice as sd
device = sd.query_devices(kind=\"input\")
assert device[\"max_input_channels\"] >= 1, device
print(\"PASS: app user default input:\", device[\"name\"])"'
cleanup

start_healthy off
in_container "$buzz_name" sh -c '. /tmp/.cont-env-internal && exec python -' <<'PY'
import json, socket
from pathlib import Path
init_env = dict(item.split("=", 1) for item in Path("/proc/1/environ").read_text().split("\0") if "=" in item)
assert init_env.get("WEB_MICROPHONE") == "0", init_env.get("WEB_MICROPHONE")
assert json.loads(Path("/tmp/.webdata.json").read_text())["microphoneSupport"] is False
assert not Path("/etc/asound.conf").exists()
assert ":5801" not in Path("/var/tmp/nginx/listen.conf").read_text()
with socket.socket() as probe:
    assert probe.connect_ex(("127.0.0.1", 5801)) != 0
print("PASS: BUZZ_MICROPHONE=off disables the microphone, ALSA routing and the secure port")
PY
cleanup
start_healthy off dual
in_container "$buzz_name" python - <<'PY'
import ssl
from urllib.request import urlopen
from pathlib import Path
assert not Path("/etc/asound.conf").exists()
with urlopen("https://127.0.0.1:5801/", context=ssl._create_unverified_context(), timeout=5) as r:
    assert b"buzz-startup" in r.read()
PY
cleanup
start_healthy https
in_container "$buzz_name" python - <<'PY'
import ssl
from urllib.request import urlopen
from pathlib import Path
assert ":5801" not in Path("/var/tmp/nginx/listen.conf").read_text()
with urlopen("https://127.0.0.1:5800/", context=ssl._create_unverified_context(), timeout=5) as r:
    assert b"buzz-startup" in r.read()
PY
cleanup
printf '%s\n' 'PASS: browser microphone modes'
