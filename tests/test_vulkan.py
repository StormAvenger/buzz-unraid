# SPDX-License-Identifier: MIT
from pathlib import Path
import runpy
import subprocess
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "rootfs/opt/buzz/vulkan-check.py"


class VulkanTests(unittest.TestCase):
    def test_inference_requires_backend_and_output(self):
        verified = runpy.run_path(str(SCRIPT))["verified"]
        for code, audio, log, expected in (
            (0, b"speech", b"using Vulkan0 backend", True),
            (0, b"speech", b"found Vulkan0 device\nusing CPU backend", False),
            (1, b"speech", b"using Vulkan0 backend", False),
            (0, b"", b"using Vulkan0 backend", False),
        ):
            self.assertEqual(verified(subprocess.CompletedProcess([], code, audio, log)), expected)
