# SPDX-License-Identifier: MIT
"""Protect existing exports. Only used for automatic file transcriptions."""
import errno
import logging
import os
from pathlib import Path
import shutil
import tempfile


def _publish(staged, dest):
    """Install a completed file without replacing anything, even on a race."""
    try:
        os.link(staged, dest)
    except OSError as err:
        if err.errno not in (errno.EOPNOTSUPP, errno.EPERM, errno.EACCES, errno.EXDEV, errno.ENOSYS):
            raise
        # Some user shares cannot hard-link. Exclusive creation still protects
        # existing results, but the new file can be visible while copying.
        with staged.open("rb") as src:
            output = dest.open("xb")
            identity = os.fstat(output.fileno())
            try:
                with output:
                    shutil.copyfileobj(src, output)
                    output.flush()
                    os.fsync(output.fileno())
            except BaseException:
                if dest.exists() and os.path.samestat(identity, dest.lstat()):
                    dest.unlink(missing_ok=True)
                raise


def save_new(path, directory, writer):
    dest = Path(path)
    if dest.parent.resolve(strict=True) != Path(directory).resolve(strict=True):
        raise ValueError("Automatic export must stay in its selected folder")
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".buzz-write-") as work:
        staged = Path(work) / ("result" + dest.suffix)
        writer(str(staged))
        with staged.open("r+b") as stream:
            os.fsync(stream.fileno())
        for index in range(1, 10001):
            target = dest if index == 1 else dest.with_name(f"{dest.stem} ({index}){dest.suffix}")
            try:
                _publish(staged, target)
                return target
            except FileExistsError:
                continue
        raise FileExistsError("No free export name")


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
