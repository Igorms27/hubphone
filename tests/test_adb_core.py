import io
import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import adb_core  # noqa: E402


class ConfigTests(unittest.TestCase):
    def test_defaults_have_no_personal_secrets(self):
        self.assertEqual(adb_core.DEFAULT_CONFIG["pin"], "")
        self.assertEqual(adb_core.DEFAULT_CONFIG["wifiIp"], "")
        self.assertEqual(adb_core.DEFAULT_CONFIG["wifiPort"], 5555)

        example_path = os.path.join(ROOT, "config.example.json")
        example = adb_core.load_config(example_path)
        self.assertEqual(example["pin"], "")
        self.assertEqual(example["wifiIp"], "")
        self.assertEqual(example["wifiPort"], 5555)

    def test_load_config_missing_and_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "missing.json")
            self.assertEqual(adb_core.load_config(missing), adb_core.DEFAULT_CONFIG)

            corrupt = os.path.join(tmp, "corrupt.json")
            with open(corrupt, "w", encoding="utf-8") as f:
                f.write("{invalid json")
            self.assertEqual(adb_core.load_config(corrupt), adb_core.DEFAULT_CONFIG)

    def test_load_config_utf8_bom_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            payload = {
                "pin": " 4321 ",
                "wifiIp": "10.0.0.15",
                "wifiPort": 99999,
                "enableAudio": False,
                "fps120": True,
                "videoCodec": "h264",
            }
            with open(cfg_path, "wb") as f:
                f.write(b"\xef\xbb\xbf" + json.dumps(payload).encode("utf-8"))

            loaded = adb_core.load_config(cfg_path)
            self.assertEqual(loaded["pin"], "4321")
            self.assertEqual(loaded["wifiIp"], "10.0.0.15")
            self.assertEqual(loaded["wifiPort"], 5555)
            self.assertFalse(loaded["enableAudio"])
            self.assertTrue(loaded["fps120"])
            self.assertEqual(loaded["videoCodec"], "h264")
            self.assertTrue(loaded["turnScreenOff"])

    def test_save_config_sets_restrictive_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            cfg = dict(adb_core.DEFAULT_CONFIG)
            cfg["pin"] = "9876"
            cfg["wifiIp"] = "10.0.0.20"
            self.assertTrue(adb_core.save_config(cfg, path=cfg_path))
            mode = stat.S_IMODE(os.stat(cfg_path).st_mode)
            self.assertEqual(mode, 0o600)
            reloaded = adb_core.load_config(cfg_path)
            self.assertEqual(reloaded["pin"], "9876")
            self.assertEqual(reloaded["wifiIp"], "10.0.0.20")


class ParsingTests(unittest.TestCase):
    def test_parse_adb_devices_all_states(self):
        sample = """
        * daemon not running; starting now at tcp:5037
        * daemon started successfully
        List of devices attached
        R5CX412345A            device usb:1-2 product:a55xnsxx model:SM_A556E device:a55x transport_id:1
        10.0.0.42:5555         device product:a55xnsxx model:SM_A556E device:a55x transport_id:2
        adb-R5CX4-xyz._adb-tls-connect._tcp device product:a55x model:SM_A556E transport_id:3
        R5CX999999B            unauthorized usb:1-3 transport_id:4
        10.0.0.99:5555         offline transport_id:5
        """
        parsed = adb_core.parse_adb_devices(sample)
        self.assertEqual(parsed["usb"], ["R5CX412345A"])
        self.assertEqual(
            parsed["wifi"],
            ["10.0.0.42:5555", "adb-R5CX4-xyz._adb-tls-connect._tcp"],
        )
        self.assertEqual(parsed["unauthorized"], ["R5CX999999B"])
        self.assertEqual(parsed["offline"], ["10.0.0.99:5555"])
        self.assertEqual(parsed["models"]["R5CX412345A"], "SM_A556E")

    def test_parse_battery_info(self):
        out = """
        Current Battery Service state:
          AC powered: false
          USB powered: true
          Wireless powered: false
          status: 2
          level: 84
        """
        self.assertEqual(adb_core.parse_battery_info(out), ("84", True))
        self.assertEqual(adb_core.parse_battery_info("level: 41\nstatus: 3\n"), ("41", False))
        self.assertEqual(adb_core.parse_battery_info(""), ("?", False))

    def test_parse_screen_size(self):
        self.assertEqual(
            adb_core.parse_screen_size("Physical size: 1080x2340\nOverride size: 1440x3120\n"),
            (1440, 3120),
        )
        self.assertEqual(adb_core.parse_screen_size("Physical size: 1080x2400\n"), (1080, 2400))
        self.assertEqual(adb_core.parse_screen_size("invalid"), (1080, 2340))

    def test_format_device_name(self):
        self.assertEqual(adb_core.format_device_name("Galaxy A55 do Igor", "samsung", "SM-A556E"), "Galaxy A55 do Igor")
        self.assertEqual(adb_core.format_device_name("null", "samsung", "SM-A556E"), "Samsung SM-A556E")
        self.assertEqual(adb_core.format_device_name("", "Google", "Google Pixel 8"), "Google Pixel 8")
        self.assertEqual(adb_core.format_device_name("", "", ""), "Dispositivo Android")

    def test_escape_android_input_text(self):
        escaped = adb_core.escape_android_input_text("ab 12$c'd")
        self.assertIn("ab%s12$c", escaped)
        self.assertTrue(escaped.startswith("'"))


class ScrcpyArgsTests(unittest.TestCase):
    def test_build_scrcpy_args_dex_usb(self):
        cfg = dict(adb_core.DEFAULT_CONFIG)
        cfg.update({
            "dexResolution": "2560x1440/240",
            "videoCodec": "h265",
            "videoBitRate": "30M",
            "renderDriver": "opengl",
            "fps120": True,
            "turnScreenOff": True,
            "nativeMouse": True,
            "enableAudio": True,
        })
        args = adb_core.build_scrcpy_args(
            "/usr/bin/scrcpy",
            ["-s", "R5CX412345A"],
            "usb",
            "dex",
            cfg,
            device_name="Galaxy A55",
        )
        self.assertEqual(args[:3], ["/usr/bin/scrcpy", "-s", "R5CX412345A"])
        self.assertIn("--video-buffer=20", args)
        self.assertNotIn("--audio-buffer=80", args)
        self.assertIn("--new-display=2560x1440/240", args)
        self.assertIn("--render-driver=opengl", args)
        self.assertIn("--video-codec=h265", args)
        self.assertIn("--video-bit-rate=30M", args)
        self.assertIn("--max-fps=120", args)
        self.assertIn("--turn-screen-off", args)
        self.assertIn("--mouse=uhid", args)
        self.assertNotIn("--no-audio", args)
        self.assertIn("--window-title=Galaxy A55 (DeX)", args)

    def test_build_scrcpy_args_mirror_wifi_auto_no_audio(self):
        cfg = dict(adb_core.DEFAULT_CONFIG)
        cfg.update({
            "renderDriver": "auto",
            "videoCodec": "h264",
            "videoBitRate": "12M",
            "fps120": False,
            "turnScreenOff": False,
            "nativeMouse": False,
            "enableAudio": False,
        })
        args = adb_core.build_scrcpy_args(
            "/usr/bin/scrcpy",
            ["-s", "10.0.0.5:5555"],
            "wifi",
            "mirror",
            cfg,
            device_name="Pixel",
        )
        self.assertIn("--video-buffer=40", args)
        self.assertIn("--audio-buffer=80", args)
        self.assertFalse(any(a.startswith("--new-display") for a in args))
        self.assertFalse(any(a.startswith("--render-driver") for a in args))
        self.assertIn("--max-fps=60", args)
        self.assertNotIn("--turn-screen-off", args)
        self.assertNotIn("--mouse=uhid", args)
        self.assertIn("--no-audio", args)
        self.assertIn("--window-title=Pixel", args)


class ConnectionAndActionsTests(unittest.TestCase):
    def test_get_connection_info_usb_updates_wifi_ip(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            cfg = dict(adb_core.DEFAULT_CONFIG)

            def fake_adb(*args, **_kwargs):
                if args[:2] == ("devices", "-l"):
                    return "List of devices attached\nUSB123\tdevice usb:1-1 model:SM_A556E\n"
                if args[:4] == ("-s", "USB123", "shell", "ip -f inet addr show wlan0 2>/dev/null"):
                    return "    inet 10.0.0.55/24 brd 10.0.0.255 scope global wlan0\n"
                if args[:4] == ("-s", "USB123", "shell", "dumpsys"):
                    return "  level: 91\n  AC powered: false\n"
                if args[:3] == ("-s", "USB123", "shell"):
                    return "null\n__GH_SEP__\nsamsung\n__GH_SEP__\nSM-A556E\n"
                return ""

            with mock.patch.object(adb_core, "adb", side_effect=fake_adb), \
                 mock.patch.object(adb_core, "scrcpy_running", return_value=False):
                info = adb_core.get_connection_info(cfg, adb_bin="/usr/bin/adb", cache_dir=tmp, config_path=cfg_path)

            self.assertEqual(info["state"], "connected")
            self.assertEqual(info["conn_type"], "usb")
            self.assertEqual(info["target"], ["-s", "USB123"])
            self.assertEqual(info["battery"], "91")
            self.assertFalse(info["charging"])
            self.assertEqual(info["device_name"], "Samsung SM-A556E")
            self.assertEqual(cfg["wifiIp"], "10.0.0.55")
            self.assertTrue(os.path.exists(cfg_path))

    def test_get_connection_info_unauthorized(self):
        cfg = dict(adb_core.DEFAULT_CONFIG)
        cfg["wifiIp"] = "10.0.0.55"
        calls = []

        def fake_adb(*args, **_kwargs):
            calls.append(args)
            return "List of devices attached\nUSB123\tunauthorized usb:1-1\n"

        with mock.patch.object(adb_core, "adb", side_effect=fake_adb), \
             mock.patch.object(adb_core, "scrcpy_running", return_value=False):
            info = adb_core.get_connection_info(cfg, adb_bin="/usr/bin/adb")

        self.assertEqual(info["state"], "unauthorized")
        self.assertEqual(info["target"], [])
        self.assertEqual(len(calls), 1)

    def test_get_connection_info_autoconnect_wifi(self):
        cfg = dict(adb_core.DEFAULT_CONFIG)
        cfg["wifiIp"] = "10.0.0.77"
        calls = []

        def fake_adb(*args, **_kwargs):
            calls.append(args)
            if args[:2] == ("devices", "-l"):
                if ("connect", "10.0.0.77:5555") in calls:
                    return "List of devices attached\n10.0.0.77:5555\tdevice\n"
                return "List of devices attached\n10.0.0.77:5555\toffline\n"
            if args[:4] == ("-s", "10.0.0.77:5555", "shell", "dumpsys"):
                return "level: 65\nUSB powered: true\n"
            if args[:3] == ("-s", "10.0.0.77:5555", "shell"):
                return "Meu Galaxy\n__GH_SEP__\nsamsung\n__GH_SEP__\nSM-A556E\n"
            return ""

        with mock.patch.object(adb_core, "adb", side_effect=fake_adb), \
             mock.patch.object(adb_core, "scrcpy_running", return_value=True):
            info = adb_core.get_connection_info(cfg, adb_bin="/usr/bin/adb")

        self.assertIn(("disconnect", "10.0.0.77:5555"), calls)
        self.assertIn(("connect", "10.0.0.77:5555"), calls)
        self.assertEqual(info["state"], "connected")
        self.assertEqual(info["conn_type"], "wifi")
        self.assertEqual(info["device_name"], "Meu Galaxy")
        self.assertEqual(info["battery"], "65")
        self.assertTrue(info["charging"])
        self.assertTrue(info["running"])

    def test_unlock_device_with_and_without_pin(self):
        calls = []

        def fake_adb(*args, **_kwargs):
            calls.append(args)
            if args[-2:] == ("dumpsys", "window"):
                return "isKeyguardShowing=true"
            if args[-2:] == ("wm", "size"):
                return "Physical size: 1000x2000"
            return ""

        with mock.patch.object(adb_core, "adb", side_effect=fake_adb), \
             mock.patch.object(adb_core.time, "sleep"):
            adb_core.unlock_device(["-s", "SER"], pin="1234", adb_bin="/usr/bin/adb")

        self.assertIn(("-s", "SER", "shell", "input", "swipe", "500", "1560", "500", "500", "150"), calls)
        self.assertTrue(any(c[4:6] == ("text", "1234") or (len(c) > 5 and c[4] == "text") for c in calls))

        calls.clear()
        with mock.patch.object(adb_core, "adb", side_effect=fake_adb), \
             mock.patch.object(adb_core.time, "sleep"):
            adb_core.unlock_device(["-s", "SER"], pin="", adb_bin="/usr/bin/adb")
        self.assertFalse(any(len(c) > 4 and c[4] == "text" for c in calls))

    def test_enable_wifi_via_usb_and_pair_wifi_device(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            cfg = dict(adb_core.DEFAULT_CONFIG)

            def fake_adb(*args, **_kwargs):
                if args[:2] == ("devices", "-l"):
                    return "List of devices attached\nUSB1\tdevice\n"
                if args[:4] == ("-s", "USB1", "shell", "ip -f inet addr show wlan0 2>/dev/null"):
                    return "inet 10.20.30.40/24"
                if args[:2] == ("connect", "10.20.30.40:5555"):
                    return "connected to 10.20.30.40:5555"
                if args[:3] == ("pair", "10.20.30.40:37000", "123456"):
                    return "Successfully paired to 10.20.30.40:37000"
                if args[:2] == ("connect", "10.20.30.40:41234"):
                    return "connected to 10.20.30.40:41234"
                return ""

            with mock.patch.object(adb_core, "adb", side_effect=fake_adb), \
                 mock.patch.object(adb_core.time, "sleep"):
                kind, _ = adb_core.enable_wifi_via_usb(cfg, adb_bin="/usr/bin/adb", config_path=cfg_path)
                self.assertEqual(kind, "ok")
                self.assertEqual(cfg["wifiIp"], "10.20.30.40")

                ok, msg = adb_core.pair_wifi_device(
                    cfg,
                    "10.20.30.40:37000",
                    "123456",
                    connect_addr="10.20.30.40:41234",
                    adb_bin="/usr/bin/adb",
                    config_path=cfg_path,
                )
                self.assertTrue(ok, msg)
                self.assertEqual(cfg["wifiPort"], 41234)

                ok_bad, _ = adb_core.pair_wifi_device(cfg, "invalid", "123456", adb_bin="/usr/bin/adb")
                self.assertFalse(ok_bad)

    def test_start_scrcpy_writes_pid_and_closes_log_fd(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = dict(adb_core.DEFAULT_CONFIG)
            fake_info = {
                "state": "connected",
                "target": ["-s", "USB1"],
                "conn_type": "usb",
                "conn": "Cabo USB",
                "device_name": "Galaxy A55",
                "battery": "80",
                "charging": False,
                "running": False,
                "serial": "USB1",
            }
            fake_proc = mock.Mock()
            fake_proc.pid = 999999
            fake_proc.poll.return_value = None

            opened_files = []
            real_open = open

            def tracking_open(*args, **kwargs):
                f = real_open(*args, **kwargs)
                if str(args[0]).endswith("galaxy-hub-scrcpy.log") and "w" in str(args[1] if len(args) > 1 else kwargs.get("mode", "")):
                    opened_files.append(f)
                return f

            with mock.patch.object(adb_core, "kill_scrcpy"), \
                 mock.patch.object(adb_core, "get_connection_info", return_value=fake_info), \
                 mock.patch.object(adb_core, "unlock_device"), \
                 mock.patch.object(adb_core.time, "sleep"), \
                 mock.patch("builtins.open", side_effect=tracking_open), \
                 mock.patch.object(adb_core.subprocess, "Popen", return_value=fake_proc):
                ok, err = adb_core.start_scrcpy(
                    "dex",
                    cfg,
                    adb_bin="/usr/bin/adb",
                    scrcpy_bin="/usr/bin/scrcpy",
                    cache_dir=tmp,
                )

            self.assertTrue(ok, err)
            self.assertTrue(opened_files)
            self.assertTrue(all(f.closed for f in opened_files))
            pid_path = os.path.join(tmp, "galaxy-hub-scrcpy.pid")
            self.assertTrue(os.path.exists(pid_path))
            with open(pid_path, encoding="utf-8") as f:
                self.assertEqual(f.read().strip(), "999999")

    def test_get_linux_install_help_distros(self):
        with tempfile.TemporaryDirectory() as tmp:
            arch = os.path.join(tmp, "os-arch")
            with open(arch, "w", encoding="utf-8") as f:
                f.write("ID=arch\n")
            self.assertIn("pacman -S", adb_core.get_linux_install_help(["scrcpy"], os_release_path=arch))

            ubuntu = os.path.join(tmp, "os-ubuntu")
            with open(ubuntu, "w", encoding="utf-8") as f:
                f.write("ID=ubuntu\nID_LIKE=debian\n")
            self.assertIn("apt install", adb_core.get_linux_install_help(["adb"], os_release_path=ubuntu))

            fedora = os.path.join(tmp, "os-fedora")
            with open(fedora, "w", encoding="utf-8") as f:
                f.write("ID=fedora\n")
            self.assertIn("dnf install", adb_core.get_linux_install_help(["scrcpy"], os_release_path=fedora))


if __name__ == "__main__":
    unittest.main()
