# SPDX-License-Identifier: MIT
"""Protect existing exports. Only used for automatic file transcriptions."""
import logging
import os
from pathlib import Path
import subprocess
import tempfile


RUNTIME = "/opt/buzz/buzz-runtime"


def save_new(path, directory, writer):
    dest = Path(path)
    if dest.parent.resolve(strict=True) != Path(directory).resolve(strict=True):
        raise ValueError("Automatic export must stay in its selected folder")
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".buzz-write-") as work:
        staged = Path(work) / ("result" + dest.suffix)
        writer(str(staged))
        directory_fd = os.open(dest.parent, os.O_DIRECTORY | os.O_RDONLY)
        try:
            with staged.open("r+b") as stream:
                fd = stream.fileno()
                name = subprocess.check_output(
                    [RUNTIME, "export", str(fd), str(directory_fd)],
                    pass_fds=(fd, directory_fd), input=dest.name.encode(),
                    stderr=subprocess.DEVNULL, env={}).decode()
                if not name or Path(name).name != name:
                    raise OSError("Invalid export response")
                return dest.with_name(name)
        finally:
            os.close(directory_fd)


def export_task(task, segments, make_path, write_output):
    task.container_export_failed = False
    for fmt in task.file_transcription_options.output_formats:
        try:
            options = task.transcription_options
            directory = (task.output_directory or os.getenv("BUZZ_OUTPUT_DIRECTORY")
                         or os.path.dirname(task.file_path))
            path = make_path(file_path=task.file_path, output_format=fmt,
                             language=options.language, output_directory=directory,
                             model=options.model, task=options.task)
            save_new(path, directory, lambda stage: write_output(
                path=stage, segments=segments, output_format=fmt))
        except Exception:
            # Preserve completed work in Buzz and keep the original input.
            task.container_export_failed = True
            logging.warning("Automatic export failed. Check storage and re-export from history.")
