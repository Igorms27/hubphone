"""Testes unitários do núcleo HubPhone (adb_core e qr_code)."""

import os
import tempfile
import unittest

from hubphone import adb_core, qr_code


class TestConfig(unittest.TestCase):
    def test_default_config_has_no_dex_key(self):
        self.assertNotIn("dexResolution", adb_core.DEFAULT_CONFIG)

    def test_save_and_load_config_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            cfg = dict(adb_core.DEFAULT_CONFIG)
            cfg["wifiIp"] = "192.168.1.42"
            cfg["wifiPort"] = 5555
            cfg["fps120"] = True
            self.assertTrue(adb_core.save_config(cfg, path=cfg_path))
            loaded = adb_core.load_config(path=cfg_path)
            self.assertEqual(loaded["wifiIp"], "192.168.1.42")
            self.assertEqual(loaded["wifiPort"], 5555)
            self.assertTrue(loaded["fps120"])

    def test_invalid_port_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                f.write('{"wifiPort": 999999, "dexResolution": "1920x1080/192"}')
            loaded = adb_core.load_config(path=cfg_path)
            self.assertEqual(loaded["wifiPort"], 5555)
            self.assertNotIn("dexResolution", loaded)


class TestScrcpyArgs(unittest.TestCase):
    def test_mirror_only_no_new_display(self):
        cfg = dict(adb_core.DEFAULT_CONFIG)
        args = adb_core.build_scrcpy_args(
            "/usr/bin/scrcpy",
            ["-s", "ABC123"],
            "usb",
            cfg,
            device_name="Galaxy S24",
        )
        self.assertEqual(args[0], "/usr/bin/scrcpy")
        self.assertIn("--video-buffer=20", args)
        self.assertIn("--window-title=Galaxy S24", args)
        self.assertIn("--turn-screen-off", args)
        self.assertNotIn("--no-audio", args)
        self.assertFalse(any(a.startswith("--new-display") for a in args))

    def test_wifi_options(self):
        cfg = dict(adb_core.DEFAULT_CONFIG)
        cfg["enableAudio"] = False
        cfg["nativeMouse"] = True
        cfg["fps120"] = True
        cfg["turnScreenOff"] = False
        cfg["renderDriver"] = "auto"
        args = adb_core.build_scrcpy_args("scrcpy", ["-s", "192.168.1.8:5555"], "wifi", cfg)
        self.assertIn("--video-buffer=40", args)
        self.assertIn("--audio-buffer=80", args)
        self.assertIn("--no-audio", args)
        self.assertIn("--mouse=uhid", args)
        self.assertIn("--max-fps=120", args)
        self.assertNotIn("--turn-screen-off", args)
        self.assertFalse(any(a.startswith("--render-driver") for a in args))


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
                f.write("2.0.0-test\n")

            out = adb_core.ensure_bundled_tools(bundle_src=src, target_dir=dst)
            self.assertEqual(out, dst)
            self.assertTrue(os.path.isfile(os.path.join(dst, adb_core._bin_name("scrcpy"))))
            self.assertTrue(os.path.isfile(os.path.join(dst, adb_core._bin_name("adb"))))
            self.assertTrue(os.path.isfile(os.path.join(dst, "scrcpy-server")))


class TestParsersAndQR(unittest.TestCase):
    def test_parse_adb_devices(self):
        sample = (
            "List of devices attached\n"
            "R5CR123456A device usb:1-2 product:dm1q model:SM_S911B\n"
            "192.168.1.8:5555 device product:dm1q model:SM_S911B\n"
            "UNAUTH999 unauthorized\n"
            "OFF111 offline\n"
        )
        parsed = adb_core.parse_adb_devices(sample)
        self.assertEqual(parsed["usb"], ["R5CR123456A"])
        self.assertEqual(parsed["wifi"], ["192.168.1.8:5555"])
        self.assertEqual(parsed["unauthorized"], ["UNAUTH999"])
        self.assertEqual(parsed["offline"], ["OFF111"])

    def test_parse_battery_info(self):
        level, powered = adb_core.parse_battery_info("  AC powered: true\n  level: 87\n")
        self.assertEqual(level, "87")
        self.assertTrue(powered)

    def test_qr_encoding_and_png(self):
        session = adb_core.make_qr_pairing_session()
        mat = qr_code.encode_qr(session["payload"])
        self.assertEqual(len(mat), len(mat[0]))
        png = qr_code.render_qr_png(mat)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))


if __name__ == "__main__":
    unittest.main()
