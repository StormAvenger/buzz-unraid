# SPDX-License-Identifier: MIT
"""Host-side checks for compatibility changes and container readiness detection."""
import importlib.util
import io
import re
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


compat = load("compat", "scripts/patch-buzz.py")


class CompatibilityTests(unittest.TestCase):
    def fixture(self, root):
        for relative, old, _ in compat.PATCHES:
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a") as stream:
                stream.write(old + "\n")

    def test_upstream_drift_does_not_partially_patch_installation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            (root / compat.PATCHES[-1][0]).write_text("upstream changed\n")
            before = {p: p.read_bytes() for p in root.rglob("*.py")}
            with self.assertRaises(ValueError):
                compat.patch(root)
            self.assertEqual(before, {p: p.read_bytes() for p in root.rglob("*.py")})

    def test_compute_selection_for_cpu_pascal_and_modern_gpu(self):
        source = next(new for _, old, new in compat.PATCHES if old.startswith("compute_type ="))
        for device, supported, expected in [
            ("cpu", set(), "int8"),
            ("auto", {"float32", "int8_float32"}, "int8_float32"),
            ("auto", {"int8_float16", "int8_float32"}, "int8_float16"),
        ]:
            with self.subTest(device=device, supported=supported):
                fake = types.SimpleNamespace(get_supported_compute_types=lambda device: supported)
                with patch.dict("sys.modules", {"ctranslate2": fake}):
                    namespace = {"device": device}
                    exec(source, namespace)
                self.assertEqual(namespace["compute_type"], expected)

    def test_output_directory_precedence(self):
        import os
        source = compat.PATCHES[-1][2]
        for explicit, environment, expected in [
            (None, "/output", "/output"),
            ("/custom", "/output", "/custom"),
            (None, "", "/input"),
        ]:
            namespace = {"os": os, "output_directory": explicit, "file_path": "/input/test.wav"}
            with patch.dict(os.environ, {"BUZZ_OUTPUT_DIRECTORY": environment}):
                exec(source, namespace)
            self.assertEqual(namespace["output_directory"], expected)

    def test_plugin_installer_cannot_mutate_default_container(self):
        import os
        replacement = next(new for relative, _, new in compat.PATCHES if relative == "buzz/pip_utils.py")
        namespace = {"os": os, "get_pip_cmd": lambda: self.fail("Package installer was invoked")}
        exec("def install(packages):\n" + replacement + "\n    return cmd", namespace)
        with patch.dict(os.environ, {"BUZZ_CONTAINER_ALLOW_PACKAGE_INSTALLS": "false"}):
            self.assertIsNone(namespace["install"]([]))
            with self.assertRaisesRegex(RuntimeError, "build time"):
                namespace["install"](["optional-plugin-dependency"])


class UnraidTemplateTests(unittest.TestCase):
    def test_mcp_master_switch(self):
        for path in ("templates/buzz.xml", "scripts/early-access.xml.in"):
            item = ET.parse(ROOT / path).find("./Config[@Target='BUZZ_MCP_ALLOWED']")
            self.assertEqual(item.attrib["Default"], "on|off")
            self.assertEqual(item.text, "on")
    def test_safe_storage_and_web_shortcut(self):
        root = ET.parse(ROOT / "scripts/early-access.xml.in").getroot()
        self.assertEqual(root.findtext("WebUI"), "http://[IP]:[PORT:5800]/")
        self.assertEqual(root.findtext("Privileged"), "false")
        mappings = {entry.attrib["Target"]: entry.attrib for entry in root.findall("Config")}
        self.assertEqual(mappings["/input"]["Mode"], "ro")
        for target in ("/config", "/uploads", "/output"):
            self.assertEqual(mappings[target]["Mode"], "rw")
        self.assertEqual(mappings["USER_ID"]["Default"], "99")
        self.assertEqual(mappings["GROUP_ID"]["Default"], "100")
        # The browser microphone is on by default and shown on the main template page.
        microphone = mappings["BUZZ_MICROPHONE"]
        self.assertEqual(microphone["Default"].split("|"), ["on", "off"])
        self.assertEqual(microphone["Display"], "always")
        microphone_value = next(entry.text for entry in root.findall("Config")
                                if entry.attrib["Target"] == "BUZZ_MICROPHONE")
        self.assertEqual(microphone_value, "on")
        secure_port = mappings["5801"]
        self.assertEqual((secure_port["Default"], secure_port["Mode"], secure_port["Type"]), ("8449", "tcp", "Port"))


class DependencyLockTests(unittest.TestCase):
    def test_direct_wheel_urls_have_one_artifact_hash(self):
        # uv rejects multiple archive hashes on one direct URL. This can happen
        # when an index-based lock is reused while switching to a fixed wheel.
        source = (ROOT / "requirements/cu126/runtime.lock").read_text()
        blocks = re.split(r"\n(?=[A-Za-z0-9])", source)
        direct = [block for block in blocks if re.match(r"^[\w.-]+ @ https://", block)]
        self.assertGreaterEqual(len(direct), 2)
        for block in direct:
            with self.subTest(requirement=block.splitlines()[0]):
                self.assertEqual(len(re.findall(r"--hash=sha256:", block)), 1)


if __name__ == "__main__":
    unittest.main()

class RecordingFailureTests(unittest.TestCase):
    def test_model_failure_is_reported_without_escaping_worker(self):
        import runpy
        from types import SimpleNamespace
        from unittest.mock import Mock
        patches = runpy.run_path(str(ROOT / "scripts/patch-buzz.py"))["PATCHES"]
        block = next(new for _, old, new in patches if old.strip() == "model = self._load_model()")
        scope = {"_": str}
        exec("def start(self):\n" + block + "\n        return model", scope)
        worker = SimpleNamespace(is_running=True, error=Mock(), _load_model=Mock())
        worker._load_model.side_effect = RuntimeError("private input")
        self.assertIsNone(scope["start"](worker))
        self.assertFalse(worker.is_running)
        worker.error.emit.assert_called_once()
        self.assertNotIn("private input", worker.error.emit.call_args.args[0])
        worker._load_model.side_effect = None
        self.assertIs(scope["start"](worker), worker._load_model.return_value)
