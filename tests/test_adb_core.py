"""Testes unitários do núcleo HubPhone (USB, espelhamento rápido e config PIN)."""

import os
import tempfile
import unittest

from hubphone import adb_core


class TestConfig(unittest.TestCase):
    def test_default_config_only_has_pin(self):
        self.assertEqual(list(adb_core.DEFAULT_CONFIG.keys()), ["pin"])

    def test_save_and_load_pin_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            self.assertTrue(adb_core.save_config({"pin": "1234", "wifiIp": "1.2.3.4"}, path=cfg_path))
            loaded = adb_core.load_config(path=cfg_path)
            self.assertEqual(loaded, {"pin": "1234"})


class TestScrcpyArgs(unittest.TestCase):
    def test_fixed_optimal_usb_mirror_args(self):
        args = adb_core.build_scrcpy_args(
            "/usr/bin/scrcpy",
            ["-s", "ABC123"],
            device_name="Galaxy S24",
        )
        self.assertEqual(args[0], "/usr/bin/scrcpy")
        self.assertIn("--video-codec=h264", args)
        self.assertIn("--video-bit-rate=20M", args)
        self.assertIn("--max-fps=60", args)
        self.assertIn("--stay-awake", args)
        self.assertIn("--turn-screen-off", args)
        self.assertIn("--window-title=Galaxy S24", args)
        self.assertNotIn("--no-audio", args)
        self.assertNotIn("--mouse=uhid", args)
        self.assertFalse(any(a.startswith("--new-display") for a in args))


class TestBundledTools(unittest.TestCase):
    def test_ensure_bundled_tools_extracts_and_reuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "bundle")
            dst = os.path.join(tmp, "runtime")
            os.makedirs(src)
            for name in (adb_core._bin_name("scrcpy"), adb_core._bin_name("adb"), "scrcpy-server"):
                with open(os.path.join(src, name), "w", encoding="utf-8") as f:
                    f.write("dummy")
            with open(os.path.join(src, adb_core._BUNDLE_MARKER), "w", encoding="utf-8") as f:
                f.write("2.1.0-test\n")

            out = adb_core.ensure_bundled_tools(bundle_src=src, target_dir=dst)
            self.assertEqual(out, dst)
            self.assertTrue(os.path.isfile(os.path.join(dst, adb_core._bin_name("scrcpy"))))
            self.assertTrue(os.path.isfile(os.path.join(dst, adb_core._bin_name("adb"))))
            self.assertTrue(os.path.isfile(os.path.join(dst, "scrcpy-server")))


class TestParsers(unittest.TestCase):
    def test_parse_usb_devices_ignores_wifi(self):
        sample = (
            "List of devices attached\n"
            "R5CR123456A device usb:1-2 product:dm1q model:SM_S911B\n"
            "192.168.1.8:5555 device product:dm1q model:SM_S911B\n"
            "UNAUTH999 unauthorized\n"
            "OFF111 offline\n"
        )
        parsed = adb_core.parse_usb_devices(sample)
        self.assertEqual(parsed["usb"], ["R5CR123456A"])
        self.assertEqual(parsed["unauthorized"], ["UNAUTH999"])
        self.assertEqual(parsed["offline"], ["OFF111"])

    def test_parse_battery_info(self):
        level, powered = adb_core.parse_battery_info("  AC powered: true\n  level: 87\n")
        self.assertEqual(level, "87")
        self.assertTrue(powered)


if __name__ == "__main__":
    unittest.main()
