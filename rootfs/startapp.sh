#!/bin/sh
# SPDX-License-Identifier: MIT
set -eu
# Do not add the user-writable uploads folder to Python's module search path.
cd /opt/buzz
export PYTHONSAFEPATH=1 PYTHONNOUSERSITE=1
# Set the loader path BEFORE starting Python, including its spawned workers.
. /opt/buzz/library-paths.sh
# The monitor follows this PID through exec and exits when Buzz exits.
rm -f /dev/shm/buzz-status/heartbeat.json /dev/shm/buzz-status/public.json
for directory in /config /uploads /output; do
    if [ ! -w "$directory" ] || [ ! -x "$directory" ]; then
        echo "$directory is not writable. Check USER_ID/GROUP_ID and the mapped folder permissions." >&2
        exit 1
    fi
done
mkdir -p "$BUZZ_MODEL_ROOT"
if [ "${BUZZ_VULKAN:-off}" = off ]; then
    /opt/venv/bin/python /opt/buzz/buzz_observability.py "$$" &
fi
printf '%s\n' '[Buzz container] Opening Buzz. For NVIDIA only, run python /opt/buzz/gpu-check.py.'
if [ "${BUZZ_VULKAN:-off}" != off ]; then
    exec /opt/venv/bin/python /opt/buzz/launch_buzz.py
fi
exec /opt/venv/bin/python -m buzz
