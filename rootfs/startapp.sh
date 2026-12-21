#!/bin/sh
# SPDX-License-Identifier: MIT
set -eu
# Do not add the user-writable uploads folder to Python's module search path.
cd /opt/buzz
export PYTHONSAFEPATH=1 PYTHONNOUSERSITE=1
# Set the loader path BEFORE starting Python, including its spawned workers.
. /opt/buzz/library-paths.sh
# The monitor follows this PID through exec and exits when Buzz exits.
rm -f /dev/shm/buzz-status/heartbeat.json
if [ "${BUZZ_VULKAN:-off}" = off ]; then
    /opt/venv/bin/python /opt/buzz/buzz_observability.py "$$" &
fi
/opt/venv/bin/python /opt/buzz/first-run.py
printf '%s\n' '[Buzz container] Opening Buzz. For NVIDIA only, run python /opt/buzz/gpu-check.py.'
if [ "${BUZZ_VULKAN:-off}" != off ]; then
    exec /opt/venv/bin/python /opt/buzz/launch_buzz.py
fi
exec /opt/venv/bin/python -m buzz
