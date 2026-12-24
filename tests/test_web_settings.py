# SPDX-License-Identifier: MIT
from pathlib import Path
import runpy
import unittest

settings = runpy.run_path(str(Path(__file__).resolve().parents[1] /
                              "rootfs/opt/buzz/web_settings.py"))["settings"]


class ListenerTests(unittest.TestCase):
    def test_modes(self):
        for env, expected in [
            ({}, "110"), ({"BUZZ_MICROPHONE": "https"}, "101"),
            ({"BUZZ_MICROPHONE": "proxy"}, "100"),
            ({"BUZZ_MICROPHONE": "off", "WEB_MICROPHONE": "1"}, "000"),
            ({"BUZZ_MICROPHONE": "oops"}, "000"),
            ({"BUZZ_MICROPHONE": "off", "BUZZ_WEB_MODE": "dual"}, "010"),
            ({"BUZZ_MICROPHONE": "off", "BUZZ_WEB_MODE": "secure"}, "001"),
            ({"BUZZ_WEB_MODE": "proxy", "SECURE_CONNECTION": "1"}, "101"),
        ]:
            values = settings(env)
            keys = ["WEB_MICROPHONE", "BUZZ_DUAL_WEB", "SECURE_CONNECTION"]
            self.assertEqual("".join(values[key] for key in keys), expected, env)

    def test_authenticated_desktop_must_be_secure(self):
        for mode in ("auto", "dual", "proxy", "secure"):
            env = settings({"WEB_AUTHENTICATION": "1", "BUZZ_WEB_MODE": mode,
                            "WEB_AUTHENTICATION_ALLOW_INSECURE": "1"})
            self.assertEqual(env["BUZZ_DUAL_WEB"], "0")
            self.assertEqual(env["SECURE_CONNECTION"], "1")
            self.assertEqual(env["WEB_AUTHENTICATION_ALLOW_INSECURE"], "0")

    def test_invalid_network_flags_stop_startup(self):
        for key in ("BUZZ_WEB_MODE", "WEB_AUTHENTICATION", "SECURE_CONNECTION"):
            with self.assertRaises(ValueError):
                settings({key: "oops"})
