# SPDX-License-Identifier: MIT
"""Compare helper imports inside the disposable Linux smoke container only."""
import os
from pathlib import Path
import resource
import runpy
import sys
import tempfile
import time

with tempfile.TemporaryDirectory() as folder:
    os.environ.update(HOME=folder, XDG_CONFIG_HOME=folder, XDG_CACHE_HOME=folder,
                      XDG_DATA_HOME=folder, TORCH_HOME=folder, HF_HOME=folder,
                      BUZZ_MODEL_ROOT=folder, QT_QPA_PLATFORM="offscreen")
    started = time.monotonic()
    seed = runpy.run_path("/opt/buzz/first-run.py")["seed"]
    from PyQt6.QtCore import QSettings

    settings = QSettings(str(Path(folder) / "warm.ini"), QSettings.Format.IniFormat)
    settings.setValue("file_transcriber/model", "existing selection")
    seed(settings)
    assert settings.value("file_transcriber/model") == "existing selection"
    assert "buzz.model_loader" not in sys.modules
    warm = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    saved = time.monotonic()
    # Reproduce the old unconditional import on the same runner.
    import buzz.model_loader

    loaded = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(f"Warm helper peak {warm} KiB in {saved - started:.3f}s. "
          f"With model loader {loaded} KiB after another {time.monotonic() - saved:.3f}s.")
