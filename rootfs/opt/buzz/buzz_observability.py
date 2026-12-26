# SPDX-License-Identifier: MIT
"""Small, allowlisted status snapshots. Never read application logs or media."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

# Docker supplies /dev/shm as tmpfs: frequent heartbeats stay off docker.img.
STATE = Path('/dev/shm/buzz-status')
GPU_CODES = {'fallback', 'vulkan', 'checking', 'available', 'unavailable', 'failed', 'timeout', 'cpu'}


def write_json(path, value):
    temporary = path.with_suffix(f'.{os.getpid()}.tmp')
    temporary.write_text(json.dumps(value))
    temporary.replace(path)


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
    # All output is generated here. No nvidia-smi serials, UUIDs, paths, or raw
    # exception messages can enter the browser report.
    if os.getenv("BUZZ_VULKAN", "off") in ("intel", "amd"):
        state = os.getenv("BUZZ_PROBE_STATE")
        if state == "vulkan":
            return {"state": state, "model": os.getenv("BUZZ_PROBE_MODEL", "")}
        return {"state": "fallback" if state == "fallback" else "cpu"}
    if os.getenv("BUZZ_FORCE_CPU", "false").lower() == "true":
        return {"state": "cpu"}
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


def finish_probe(process, started, now):
    if process.poll() is None:
        if now - started < 45:
            return None
        process.kill()
        process.communicate()
        return {'state': 'timeout'}
    output, _ = process.communicate()
    try:
        data = json.loads(output) if process.returncode == 0 else {}
        code = data.get('state')
        if code not in ('available', 'unavailable', 'failed', 'vulkan', 'cpu', 'fallback'):
            return {'state': 'failed'}
        gpu = {'state': code}
        model = data.get('model')
        if code in ('available', 'failed', 'vulkan') and isinstance(model, str) and re.fullmatch(
                r'(?:NVIDIA|GeForce|Tesla|Quadro|AMD|Radeon|Intel|Mesa Intel)[ A-Za-z0-9()+.,_-]{1,86}', model):
            gpu['model'] = model
        memory = data.get('memory_mib')
        if code in ('available', 'failed') and type(memory) is int and 0 < memory <= 1048576:
            gpu['memory_mib'] = memory
        return gpu
    except (ValueError, AttributeError):
        return {'state': 'failed'}


def monitor(pid):
    from buzz_jobs import public_jobs, storage_checks
    import threading
    storage = {}
    def refresh():
        while True:
            storage.update(storage_checks())
            time.sleep(60)
    threading.Thread(target=refresh, daemon=True).start()
    version = Path('/usr/share/buzz-container/VERSION').read_text().strip()
    version = version if re.fullmatch(r'[0-9A-Za-z.+-]{1,48}', version) else 'unknown'
    started = time.monotonic()
    gpu = {'state': 'checking'}
    process = subprocess.Popen([sys.executable, __file__, '--probe'],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    events = []
    previous = None
    try:
        while True:
            elapsed = int(time.monotonic() - started)
            alive = Path(f'/proc/{pid}').exists()
            beat = heartbeat(pid)
            ready, cpu_mode = bool(beat), beat.get('cpu_mode') is True
            state = 'ready' if ready else ('starting' if elapsed < 120 else 'delayed')
            if not alive:
                state = 'stopped'
            if gpu['state'] == 'checking':
                result = finish_probe(process, started, time.monotonic())
                if result:
                    gpu = result
                    vendor = os.getenv('BUZZ_VULKAN')
                    if gpu['state'] != 'cpu':
                        gpu['backend'] = vendor if vendor in ('intel', 'amd') else 'cuda'
            current = (state, gpu['state'], cpu_mode)
            if current != previous:
                events.append({'seconds': elapsed, 'desktop': state,
                               'gpu': gpu['state'], 'cpu_mode': cpu_mode})
                events = events[-40:]
                previous = current
            write_json(STATE / 'public.json', {
                'schema': 1, 'image_version': version, 'buzz_version': '1.4.5',
                'desktop': state, 'gpu': gpu, 'cpu_mode': cpu_mode,
                'uptime_seconds': elapsed, 'updated_at': int(time.time()),
                'events': events, 'jobs': public_jobs(beat.get('jobs')), 'storage': storage.copy(),
            })
            if not alive:
                return
            time.sleep(2)
    finally:
        if process.poll() is None:
            process.kill()
        process.communicate()


if __name__ == '__main__':
    if sys.argv[1] == '--probe':
        try:
            print(json.dumps(gpu_probe()))
        except Exception:
            print(json.dumps({'state': 'failed'}))
    else:
        monitor(int(sys.argv[1]))
