# SPDX-License-Identifier: MIT
"""Small, allowlisted status snapshots. Never read application logs or media."""
import json
import os
from pathlib import Path
import sys
import time

# Docker supplies /dev/shm as tmpfs: frequent heartbeats stay off docker.img.
STATE = Path('/dev/shm/buzz-status')


def write_json(path, value):
    temporary = path.with_suffix(f'.{os.getpid()}.tmp')
    try:
        temporary.write_text(json.dumps(value))
        temporary.replace(path)
    except OSError:
        # A full shared-memory mount must not abort a Qt timer or the monitor.
        # Leave the old timestamp intact so health checks still fail closed.
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        return False
    return True


def install_readiness(application, window):
    """Only the live Qt event loop can mark a displayed Buzz window ready."""
    from PyQt6.QtCore import QTimer
    from buzz_file_service import install
    install(application, window, STATE)
    timer = QTimer(application)
    displayed = False

    def beat():
        nonlocal displayed
        displayed = displayed or window.isVisible()
        if displayed:
            write_json(STATE / 'heartbeat.json', {
                'pid': os.getpid(),
                'jobs': window.container_jobs.snapshot(),
                'cpu_mode': os.getenv('BUZZ_FORCE_CPU', 'false').lower() == 'true',
            })

    timer.timeout.connect(beat)
    timer.start(2000)
    application._container_readiness_timer = timer


def heartbeat(pid, directory=STATE, now=None):
    path = directory / 'heartbeat.json'
    try:
        data = json.loads(path.read_text())
        fresh = 0 <= (time.time() if now is None else now) - path.stat().st_mtime < 20
        return data if data.get('pid') == pid and fresh else {}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def ui_ready(pid, directory=STATE, now=None):
    data = heartbeat(pid, directory, now)
    return bool(data), data.get("cpu_mode") is True


def gpu_probe():
    import torch
    import ctranslate2
    if not torch.cuda.is_available():
        return {'state': 'unavailable'}
    gpu = {'state': 'failed'}
    try:
        props = torch.cuda.get_device_properties(0)
        gpu.update(model=props.name, memory_mib=props.total_memory // (1024 ** 2))
        a = torch.ones((32, 32), device='cuda', dtype=torch.float32)
        result = a @ a
        torch.cuda.synchronize()
        if result[0, 0].item() == 32 and 'int8_float32' in ctranslate2.get_supported_compute_types('cuda', 0):
            gpu['state'] = 'available'
    except Exception:
        pass  # Keep detected hardware, never return exception text.
    return gpu


if __name__ == '__main__':
    if sys.argv[1] == '--probe':
        try:
            print(json.dumps(gpu_probe()))
        except Exception:
            print(json.dumps({'state': 'failed'}))
