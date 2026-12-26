# SPDX-License-Identifier: MIT
"""Seed missing preferences and migrate the legacy container import default once."""
import os
from pathlib import Path

from PyQt6.QtCore import QSettings


def seed(settings):
    import_folder = "file-transcriber/last-import-folder"
    migration = "container/uploads-import-default-v1"
    if not settings.contains(migration):
        # Older containers seeded /input, while browser uploads land in /uploads.
        # Do this once so later folder selections, including /input, are retained.
        if settings.value(import_folder) in (None, "", "/input"):
            settings.setValue(import_folder, "/uploads")
        settings.setValue(migration, True)

    if not settings.contains(import_folder):
        settings.setValue(import_folder, "/uploads")
    if not settings.contains("file_transcriber/output_formats"):
        settings.setValue("file_transcriber/output_formats", ["txt", "srt", "vtt"])
    if not settings.contains("file_transcriber/model"):
        # Avoid importing the inference stack in the helper on warm starts.
        from buzz.model_loader import ModelType, TranscriptionModel, WhisperModelSize
        settings.setValue("file_transcriber/model", TranscriptionModel(
            model_type=(ModelType.WHISPER_CPP if os.getenv("BUZZ_VULKAN") in ("intel", "amd")
                        else ModelType.FASTER_WHISPER),
            whisper_model_size=WhisperModelSize.SMALL,
        ))
    settings.sync()
    if settings.status() != QSettings.Status.NoError:
        raise RuntimeError("Could not save Buzz preferences. Check /config permissions.")


if __name__ == "__main__":
    for directory in ("/config", "/uploads", "/output"):
        if not os.access(directory, os.W_OK | os.X_OK):
            raise SystemExit(f"{directory} is not writable. Check USER_ID/GROUP_ID and the mapped folder permissions.")
    Path(os.environ["BUZZ_MODEL_ROOT"]).mkdir(parents=True, exist_ok=True)
    seed(QSettings("Buzz", ""))
