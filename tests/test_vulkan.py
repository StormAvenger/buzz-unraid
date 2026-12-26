# SPDX-License-Identifier: MIT
from pathlib import Path
import runpy
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "rootfs/opt/buzz/launch_buzz.py"
configure = runpy.run_path(str(SCRIPT))["configure"]


class VulkanTests(unittest.TestCase):
    def test_inference_requires_backend_and_output(self):
        with patch.dict(sys.modules, {"launch_buzz": unittest.mock.Mock()}):
            verified = runpy.run_path(str(SCRIPT.with_name("vulkan-check.py")))["verified"]
        for code, audio, log, expected in (
            (0, b"speech", b"using Vulkan0 backend", True),
            (0, b"speech", b"found Vulkan0 device\nusing CPU backend", False),
            (1, b"speech", b"using Vulkan0 backend", False),
            (0, b"", b"using Vulkan0 backend", False),
        ):
            self.assertEqual(verified(subprocess.CompletedProcess([], code, audio, log)), expected)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for driver in ("intel", "radeon", "lvp"):
            (self.root / (driver + "_icd.x86_64.json")).touch()

    @patch("subprocess.check_output", return_value="deviceType = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU")
    def test_vendors(self, probe):
        for vendor, driver in (("amd", "radeon"), ("intel", "intel")):
            env = {"BUZZ_VULKAN": vendor}
            configure(env, self.root)
            self.assertEqual(env["VK_DRIVER_FILES"], str(self.root / (driver + "_icd.x86_64.json")))
            self.assertNotIn("BUZZ_FORCE_CPU", env)
        self.assertEqual(probe.call_count, 2)

    @patch("subprocess.check_output")
    def test_model_matches_first_hardware_device(self, probe):
        probe.return_value = ("GPU0:\ndeviceType = CPU\ndeviceName = software\n"
                              "GPU1:\ndeviceType = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU\n"
                              "deviceName = Intel Arc A380\ndeviceUUID = PRIVATE\n")
        self.assertEqual(configure({"BUZZ_VULKAN": "intel"}, self.root), "Intel Arc A380")

    @patch("subprocess.check_output")
    def test_defaults(self, probe):
        for env in ({}, {"BUZZ_VULKAN": "intel", "BUZZ_FORCE_CPU": "true"}):
            original = env.copy()
            configure(env, self.root)
            self.assertEqual(original, env)
        probe.assert_not_called()

    @patch("subprocess.check_output")
    def test_fallback(self, probe):
        probe.side_effect = ["deviceType = CPU", subprocess.TimeoutExpired("vulkaninfo", 15)]
        for vendor in ("intel", "amd"):
            env = {"BUZZ_VULKAN": vendor}
            configure(env, self.root)
            self.assertEqual(env["BUZZ_FORCE_CPU"], "true")
