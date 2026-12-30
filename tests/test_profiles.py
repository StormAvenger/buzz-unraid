# SPDX-License-Identifier: MIT
from pathlib import Path
import runpy
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
configure = runpy.run_path(str(ROOT / "scripts/local-template.py"))["configure"]


class Profiles(unittest.TestCase):
    def test_stable_web_and_acceleration(self):
        fields = {e.get("Target"): e for e in ET.parse(ROOT / "templates/buzz.xml").findall("Config")}
        for key, value in {"5800": "8088", "5801": "8448", "BUZZ_MICROPHONE": "on",
                           "BUZZ_WEB_MODE": "auto", "BUZZ_FORCE_CPU": "false",
                           "BUZZ_VULKAN": "off"}.items():
            self.assertEqual(fields[key].text, value)
        self.assertEqual(fields["BUZZ_VULKAN"].get("Default"), "off|intel|amd")
        self.assertIn("SUP_GROUP_IDS", fields)
        self.assertIn("BUZZ_ALLOWED_HOSTS", fields)

    def test_early_access_keeps_all_stable_storage_and_ports_separate(self):
        stable = ET.parse(ROOT / "templates/buzz.xml").getroot()
        beta = ET.parse(ROOT / "scripts/early-access.xml.in").getroot()
        self.assertNotEqual(stable.findtext("Name"), beta.findtext("Name"))
        self.assertEqual(stable.findtext("Repository").split(":")[-1], "latest")
        self.assertRegex(beta.findtext("Repository"), r":\d+\.\d+\.\d+-(?:beta|rc)\.\d+$")
        self.assertFalse(beta.findtext("TemplateURL"))
        def defaults(root):
            return {e.get("Default") for e in root.findall("Config")
                    if e.get("Type") in ("Port", "Path")}
        self.assertFalse(defaults(beta) & defaults(stable))
        self.assertTrue("8089" in defaults(beta) and "8449" in defaults(beta))

    def test_packed_profiles_track_only_the_named_prerelease(self):
        bundle = runpy.run_path(str(ROOT / "scripts/ea-profiles.py"))["bundle"]
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "profiles.zip"
            for version in ("latest", "0.2.0", "beta", "0.2.0-beta.1/other"):
                with self.assertRaises(ValueError):
                    bundle(version, target)
            self.assertFalse(target.exists())
            bundle("0.5.0-rc.1", target)
            with zipfile.ZipFile(target) as data:
                self.assertIsNone(data.testzip())
                image = "ghcr.io/stormavenger/buzz-unraid:0.5.0-rc.1"
                self.assertEqual(data.read("IMAGE.txt").decode().strip(), image)
                names = [n for n in data.namelist() if n.endswith(".xml")]
                self.assertEqual(len(names), 4)
                for name in names:
                    root = ET.fromstring(data.read(name))
                    self.assertEqual(root.findtext("Repository"), image)
                    self.assertFalse(root.findtext("TemplateURL"))
                    self.assertEqual("nvidia" in name, "--runtime=nvidia" in root.findtext("ExtraParams"))
                    self.assertEqual("-https" in name, root.findtext("WebUI").startswith("https://"))

    def test_non_nvidia_profiles(self):
        for engine in ("intel", "amd", "cpu"):
            root = ET.parse(ROOT / "scripts/early-access.xml.in").getroot()
            configure(root, engine, "/dev/dri/renderD129", "108", True)
            self.assertNotIn("nvidia", root.findtext("ExtraParams"))
            self.assertEqual(root.findtext("Privileged"), "false")
            self.assertEqual(root.findtext("WebUI"), "https://[IP]:[PORT:5800]/")
            values = {c.get("Target"): c.text for c in root.findall("Config")}
            self.assertNotIn("5801", values)
            if engine == "cpu":
                self.assertEqual(values["BUZZ_FORCE_CPU"], "true")
                self.assertNotIn("--device", root.findtext("ExtraParams"))
            else:
                self.assertEqual(values["BUZZ_VULKAN"], engine)
                self.assertEqual(values["SUP_GROUP_IDS"], "108")
                self.assertIn("--device=/dev/dri/renderD129:/dev/dri/renderD129", root.findtext("ExtraParams"))

    def test_reject_invalid_device_and_group(self):
        for path, group in [("/dev/dri", "123"), ("/dev/dri/renderD128", "0"),
                            ("/dev/dri/renderD128", "1,0"), ("", "")]:
            root = ET.parse(ROOT / "scripts/early-access.xml.in").getroot()
            with self.assertRaises(ValueError):
                configure(root, "intel", path, group)
