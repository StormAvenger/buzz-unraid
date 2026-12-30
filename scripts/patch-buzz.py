#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Small, fail-closed compatibility changes to Buzz and its pinned decoder."""
import argparse
from pathlib import Path

PATCHES = (
    (
        "buzz/transcriber/recording_transcriber.py",
        "        model = self._load_model()",
        """        try:
            model = self._load_model()
        except Exception:
            self.is_running = False
            self.error.emit(_("Could not load the recording model. Try a smaller model, free GPU memory or use CPU mode."))
            return""",
    ),
    (
        "buzz/transcriber/whisper_file_transcriber.py",
        'compute_type = "int8" if device == "cpu" else "int8_float16"',
        # Explicit FP16 fails on Pascal; let CT2 choose from the supported types.
        'compute_type = "int8" if device == "cpu" else ('
        '"int8_float16" if "int8_float16" in '
        '__import__("ctranslate2").get_supported_compute_types("cuda") '
        'else "int8_float32")',
    ),
    (
        "buzz/transcriber/recording_transcriber.py",
        'compute_type = "int8" if device == "cpu" else "int8_float16"',
        'compute_type = "int8" if device == "cpu" else ('
        '"int8_float16" if "int8_float16" in '
        '__import__("ctranslate2").get_supported_compute_types("cuda") '
        'else "int8_float32")',
    ),
    (
        "buzz/transcriber/recording_transcriber.py",
        '"--host", "0.0.0.0",',
        '"--host", "127.0.0.1",',
    ),
    (
        "buzz/plugins/manager.py",
        "                    self._install_deps_if_needed(plugin)",
        "                    if self.enabled.get(plugin.metadata.id, False):\n"
        "                        self._install_deps_if_needed(plugin)",
    ),
    (
        "buzz/pip_utils.py",
        "    if not packages:\n        return\n\n    cmd = get_pip_cmd()",
        "    if not packages:\n        return\n\n"
        "    if os.getenv(\"BUZZ_CONTAINER_ALLOW_PACKAGE_INSTALLS\", \"false\") != \"true\":\n"
        "        raise RuntimeError(\"This container manages packages at build time. \"\n"
        "                           \"Add the plugin dependencies to the image and rebuild.\")\n\n"
        "    cmd = get_pip_cmd()",
    ),
    (
        "faster_whisper/audio.py",
        'av.open(input_file, mode="r", metadata_errors="ignore")',
        # PyAV 19 removed this keyword; metadata handling is now internal.
        'av.open(input_file, mode="r")',
    ),
    (
        "buzz/widgets/application.py",
        "        self.settings = Settings()",
        # Load the persisted model types before Qt reads Python-valued settings.
        "        from buzz_preferences import seed\n"
        "        self.settings = Settings()\n"
        "        seed(self.settings.settings)",
    ),
    (
        "buzz/widgets/application.py",
        "        self.window = MainWindow(transcription_service)",
        "        self.window = MainWindow(transcription_service)\n\n"
        "        from PyQt6.QtGui import QKeySequence, QShortcut\n"
        "        self._container_home_shortcut = QShortcut(\n"
        "            QKeySequence(\"Ctrl+Alt+Home\"), self.window)\n"
        "        self._container_home_shortcut.setContext(\n"
        "            Qt.ShortcutContext.ApplicationShortcut)\n"
        "        self._container_home_shortcut.activated.connect(\n"
        "            self.return_to_main_window)\n"
        "        self._container_upload_shortcut = QShortcut(\n"
        "            QKeySequence('Ctrl+Alt+U'), self.window)\n"
        "        self._container_upload_shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)\n"
        "        self._container_upload_shortcut.activated.connect(self.window.review_uploads)\n\n"
        "        if os.getenv(\"BUZZ_CONTAINER_READINESS\") == \"1\":\n"
        "            from buzz_observability import install_readiness\n"
        "            install_readiness(self, self.window)",
    ),
    (
        "buzz/widgets/application.py",
        "    def show_main_window(self):",
        "    def return_to_main_window(self):\n"
        "        from buzz.widgets.recording_transcriber_widget import RecordingTranscriberWidget\n"
        "        # Use the recording window's normal stop/cleanup path. File jobs\n"
        "        # and the main application's database remain in the same process.\n"
        "        for window in self.topLevelWidgets():\n"
        "            if isinstance(window, RecordingTranscriberWidget) and window.isVisible():\n"
        "                window.close()\n"
        "        self.window.show()\n"
        "        self.window.raise_()\n"
        "        self.window.activateWindow()\n\n"
        "    def show_main_window(self):",
    ),
    (
        "buzz/widgets/main_window.py",
        '        self.setWindowTitle(APP_NAME)',
        '        from buzz_jobs import Jobs\n        self.container_jobs = Jobs()\n        self.setWindowTitle(APP_NAME)',
    ),
    (
        "buzz/widgets/main_window.py",
        '        self.transcriber_worker.add_task(task)',
        '        self.container_jobs.queue(task.uid)\n        self.transcriber_worker.add_task(task)',
    ),
    (
        "buzz/widgets/main_window.py",
        '        self.transcription_service.update_transcription_as_started(task.uid)',
        "        self.container_jobs.update(task.uid, 'starting')\n        self.transcription_service.update_transcription_as_started(task.uid)",
    ),
    (
        "buzz/widgets/main_window.py",
        '        self.transcription_service.update_transcription_progress(task.uid, progress)',
        "        self.container_jobs.update(task.uid, 'transcribing', progress)\n        self.transcription_service.update_transcription_progress(task.uid, progress)",
    ),
    (
        "buzz/widgets/main_window.py",
        '        # TODO: Save download progress in the database\n        pass',
        "        self.container_jobs.update(task.uid, 'downloading', fraction_downloaded)",
    ),
    (
        "buzz/widgets/main_window.py",
        '        # Handle skipped tasks (e.g. plugin detected file already transcribed)',
        "        if getattr(task, 'container_export_failed', False):\n            self.container_jobs.export_warning(task.uid)\n            self.statusBar().showMessage('Export failed. Check free space and save again from history.', 30000)\n        self.container_jobs.end(task.uid, 'skipped' if task.status == FileTranscriptionTask.Status.SKIPPED else 'finished')",
    ),
    (
        "buzz/widgets/main_window.py",
        '        self.transcription_service.update_transcription_as_failed(task.uid, error)',
        "        self.container_jobs.end(task.uid, 'failed')\n        self.transcription_service.update_transcription_as_failed(task.uid, error)",
    ),
    (
        "buzz/widgets/main_window.py",
        '            self.transcriber_worker.cancel_task(transcription_id)',
        "            self.container_jobs.end(transcription_id, 'cancelled')\n            self.transcriber_worker.cancel_task(transcription_id)",
    ),
    (
        "buzz/widgets/main_window.py",
        '    def on_new_transcription_action_triggered(self):',
        '    def review_uploads(self):\n        if QApplication.activeModalWidget() is not None:\n            return\n        files, _filter = QFileDialog.getOpenFileNames(\n            self, _("Choose completed uploads"), "/uploads", SUPPORTED_AUDIO_FORMATS)\n        if files:\n            self.open_file_transcriber_widget(files)\n\n    def on_new_transcription_action_triggered(self):',
    ),
    (
        "buzz/transcriber/whisper_cpp.py",
        "print(f\"Running Whisper CLI: {' '.join(cmd)}\")",
        "logging.debug(\"Running Whisper CLI\")",
    ),
    (
        "buzz/transcriber/whisper_cpp.py",
        "print(f\"Running Whisper CLI language detection: {' '.join(cmd)}\")",
        "logging.debug(\"Detecting language\")",
    ),
    (
        "buzz/transcriber/whisper_cpp.py",
        "logging.info(f\"Converting {file_path} to WAV format\")",
        "logging.info(\"Converting audio to WAV format\")",
    ),
    (
        "buzz/transcriber/whisper_cpp.py",
        "logging.info(f\"Converting {file_path} to WAV format for language detection\")",
        "logging.info(\"Preparing audio for language detection\")",
    ),
    (
        "buzz/transcriber/whisper_cpp.py",
        "print(f\"Failed to remove JSON output file {json_output_path}: {e}\")",
        "logging.warning(\"Temporary output cleanup failed\")",
    ),
    (
        "buzz/widgets/main_window.py",
        "logging.debug(f\"Updating transcription file path: {task.file_path}\")",
        "logging.debug(\"Updating transcription file path\")",
    ),
    (
        "buzz/transcriber/file_transcriber.py",
        "logging.debug(f\"Downloading audio file from URL: {self.transcription_task.url}\")",
        "logging.debug(\"Downloading audio\")",
    ),
    (
        "buzz/transcriber/file_transcriber.py",
        "logging.debug(f\"Downloaded audio to file: {self.transcription_task.file_path}\")",
        "logging.debug(\"Audio download complete\")",
    ),
    (
        "buzz/transcriber/file_transcriber.py",
        "logging.debug(f\"Error extracting video info: {exc}\")",
        "logging.debug(\"Video metadata unavailable\")",
    ),
    (
        "buzz/transcriber/file_transcriber.py",
        "logging.debug(f\"Error downloading audio: {exc.msg}\")",
        "logging.debug(\"Audio download failed\")",
    ),
    (
        "buzz/transcriber/file_transcriber.py",
        "logging.warning(f\"Error processing downloaded audio. Error: {result.stderr.decode()}\")",
        "logging.warning(\"Audio conversion failed\")",
    ),
    (
        "buzz/transcriber/recording_transcriber.py",
        "logging.debug(f\"Starting Whisper server with command: {' '.join(cmd)}\")",
        "logging.debug(\"Starting local Whisper server\")",
    ),
    (
        "buzz/transcriber/recording_transcriber.py",
        "logging.debug(f\"Model: {self.model_path}\")",
        "logging.debug(\"Local model selected\")",
    ),
    (
        "buzz/transcriber/file_transcriber.py",
        """        self.completed.emit(segments)

        for (
            output_format
        ) in self.transcription_task.file_transcription_options.output_formats:
            default_path = get_output_file_path(
                file_path=self.transcription_task.file_path,
                output_format=output_format,
                language=self.transcription_task.transcription_options.language,
                output_directory=self.transcription_task.output_directory,
                model=self.transcription_task.transcription_options.model,
                task=self.transcription_task.transcription_options.task,
            )

            write_output(
                path=default_path, segments=segments, output_format=output_format
            )

        if self.transcription_task.source == FileTranscriptionTask.Source.FOLDER_WATCH:
            self._handle_folder_watch()""",
        """        from buzz_exports import export_task
        export_task(self.transcription_task, segments, get_output_file_path, write_output)
        self.completed.emit(segments)
        if (self.transcription_task.source == FileTranscriptionTask.Source.FOLDER_WATCH
                and not self.transcription_task.container_export_failed):
            self._handle_folder_watch()""",
    ),
    (
        "buzz/transcriber/file_transcriber.py",
        '    logging.debug(\n        "Writing transcription output, path = %s, output format = %s, number of segments = %s",\n        path,\n        output_format,\n        len(segments),\n    )',
        '    logging.debug("Writing transcription output")',
    ),
    (
        "buzz/transcriber/transcriber.py",
        'output_directory = output_directory or os.path.dirname(file_path)',
        'output_directory = output_directory or os.getenv("BUZZ_OUTPUT_DIRECTORY") '
        'or os.path.dirname(file_path)',
    ),
)


def patch(root: Path) -> None:
    changes = {}
    for relative, old, new in PATCHES:
        path = root / relative
        source = changes.get(path, path.read_text())
        if source.count(old) != 1:
            raise ValueError(f"Expected exactly one patch location in {relative}; review upstream changes")
        changes[path] = source.replace(old, new)
    for path, source in changes.items():
        path.write_text(source)
        print(f"Applied container compatibility change: {path.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site_packages", type=Path)
    patch(parser.parse_args().site_packages)
