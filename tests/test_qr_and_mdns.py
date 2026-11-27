import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import adb_core  # noqa: E402
import qr_code  # noqa: E402


class QrEncoderTests(unittest.TestCase):
    def test_matrix_dimensions_and_size_limit(self):
        mat_v3 = qr_code.encode_qr("WIFI:T:ADB;S:studio-Test1234;P:Pass5678;;")
        self.assertEqual(len(mat_v3), 29)
        self.assertTrue(all(len(row) == 29 for row in mat_v3))

        mat_v4 = qr_code.encode_qr("A" * 60)
        self.assertEqual(len(mat_v4), 33)
        self.assertTrue(all(len(row) == 33 for row in mat_v4))

        with self.assertRaises(ValueError):
            qr_code.encode_qr("X" * 79)

    @unittest.skipUnless(shutil.which("zbarimg"), "zbarimg não instalado")
    def test_zbarimg_decodes_v3_and_v4_qr_codes(self):
        payloads = (
            "WIFI:T:ADB;S:studio-Test1234;P:Pass5678;;",
            "WIFI:T:ADB;S:studio-LongServiceName0123456789;P:ComplexPassword_987654321;;",
        )
        for payload in payloads:
            mat = qr_code.encode_qr(payload)
            png_bytes = qr_code.render_qr_png(mat, scale=8, border=4)
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                tmp.write(png_bytes)
                tmp_path = tmp.name
            try:
                decoded = subprocess.check_output(
                    ["zbarimg", "--raw", "-q", tmp_path],
                    text=True,
                ).rstrip("\n")
                self.assertEqual(decoded, payload)
            finally:
                os.unlink(tmp_path)


class MdnsAndQrPairingTests(unittest.TestCase):
    def test_make_qr_pairing_session_format(self):
        session = adb_core.make_qr_pairing_session()
        self.assertRegex(session["service_name"], r"^studio-[A-Za-z0-9]{8}$")
        self.assertRegex(session["password"], r"^[A-Za-z0-9]{8}$")
        expected = f"WIFI:T:ADB;S:{session['service_name']};P:{session['password']};;"
        self.assertEqual(session["payload"], expected)
        self.assertLessEqual(len(session["payload"].encode("utf-8")), 42)

    def test_parse_mdns_services_and_find_helpers(self):
        sample = """
        List of discovered mdns services
        studio-AbCd1234\t_adb-tls-pairing._tcp.\t[fe80::1%wlan0]:37123
        studio-AbCd1234\t_adb-tls-pairing._tcp\t10.0.0.23:37123
        adb-R5CX4-xyz\t_adb-tls-connect._tcp.\t10.0.0.99:40001
        adb-R5CX4-abc\t_adb-tls-connect._tcp.\t10.0.0.23:41234
        """
        services = adb_core.parse_mdns_services(sample)
        self.assertEqual(len(services), 4)
        self.assertEqual(services[0]["service_type"], "_adb-tls-pairing._tcp")
        self.assertFalse(services[0]["is_ipv4"])
        self.assertTrue(services[1]["is_ipv4"])

        with mock.patch.object(adb_core, "adb", return_value=sample):
            self.assertEqual(adb_core.find_mdns_pairing_service("studio-AbCd1234", adb_bin="/usr/bin/adb"), "10.0.0.23:37123")
            self.assertEqual(adb_core.find_mdns_pairing_service("studio-Nope", adb_bin="/usr/bin/adb"), "")
            self.assertEqual(adb_core.find_mdns_connect_service(preferred_ip="10.0.0.23", adb_bin="/usr/bin/adb"), "10.0.0.23:41234")
            self.assertEqual(adb_core.find_mdns_connect_service(preferred_ip="", adb_bin="/usr/bin/adb"), "10.0.0.99:40001")

    def test_connect_wifi_address_and_complete_qr_pairing(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            cfg = dict(adb_core.DEFAULT_CONFIG)

            ok_bad, _ = adb_core.connect_wifi_address(cfg, "not-valid", adb_bin="/usr/bin/adb", config_path=cfg_path)
            self.assertFalse(ok_bad)

            # Caso 1: já aparece conectado em `adb devices -l`
            def fake_adb_direct(*args, **_kwargs):
                if args[:3] == ("pair", "10.0.0.23:37123", "Pass5678"):
                    return "Successfully paired to 10.0.0.23:37123"
                if args[:2] == ("devices", "-l"):
                    return "List of devices attached\n10.0.0.23:41234\tdevice\n"
                return ""

            with mock.patch.object(adb_core, "adb", side_effect=fake_adb_direct):
                ok, msg = adb_core.complete_qr_pairing(
                    cfg,
                    "studio-Test1234",
                    "Pass5678",
                    "10.0.0.23:37123",
                    adb_bin="/usr/bin/adb",
                    config_path=cfg_path,
                    wait_connect_seconds=0.5,
                )
            self.assertTrue(ok, msg)
            self.assertEqual(cfg["wifiIp"], "10.0.0.23")
            self.assertEqual(cfg["wifiPort"], 41234)

            # Caso 2: conecta explicitamente via serviço mDNS _adb-tls-connect._tcp
            cfg2 = dict(adb_core.DEFAULT_CONFIG)

            def fake_adb_mdns(*args, **_kwargs):
                if args[:3] == ("pair", "10.0.0.23:37123", "Pass5678"):
                    return "Successfully paired to 10.0.0.23:37123"
                if args[:2] == ("devices", "-l"):
                    return "List of devices attached\n"
                if args[:2] == ("mdns", "services"):
                    return "adb-R5CX4\t_adb-tls-connect._tcp\t10.0.0.23:43111\n"
                if args[:2] == ("connect", "10.0.0.23:43111"):
                    return "connected to 10.0.0.23:43111"
                return ""

            with mock.patch.object(adb_core, "adb", side_effect=fake_adb_mdns):
                ok2, msg2 = adb_core.complete_qr_pairing(
                    cfg2,
                    "studio-Test1234",
                    "Pass5678",
                    "10.0.0.23:37123",
                    adb_bin="/usr/bin/adb",
                    config_path=cfg_path,
                    wait_connect_seconds=0.5,
                )
            self.assertTrue(ok2, msg2)
            self.assertIn("10.0.0.23:43111", msg2)
            self.assertEqual(cfg2["wifiIp"], "10.0.0.23")
            self.assertEqual(cfg2["wifiPort"], 43111)

    def test_get_connection_info_autoconnects_via_mdns(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            cfg = dict(adb_core.DEFAULT_CONFIG)
            cfg["wifiIp"] = "10.0.0.23"
            cfg["wifiPort"] = 5555
            connected = {"done": False}

            def fake_adb(*args, **_kwargs):
                if args[:2] == ("devices", "-l"):
                    if connected["done"]:
                        return "List of devices attached\n10.0.0.23:44999\tdevice\n"
                    return "List of devices attached\n"
                if args[:2] == ("mdns", "services"):
                    return "adb-R5CX4\t_adb-tls-connect._tcp\t10.0.0.23:44999\n"
                if args[:2] == ("connect", "10.0.0.23:44999"):
                    connected["done"] = True
                    return "connected to 10.0.0.23:44999"
                if args[:4] == ("-s", "10.0.0.23:44999", "shell", "dumpsys"):
                    return "level: 77\nAC powered: false\n"
                if args[:3] == ("-s", "10.0.0.23:44999", "shell"):
                    return "Galaxy A55\n__GH_SEP__\nsamsung\n__GH_SEP__\nSM-A556E\n"
                return ""

            with mock.patch.object(adb_core, "adb", side_effect=fake_adb), \
                 mock.patch.object(adb_core, "scrcpy_running", return_value=False):
                info = adb_core.get_connection_info(cfg, adb_bin="/usr/bin/adb", cache_dir=tmp, config_path=cfg_path)

            self.assertEqual(info["state"], "connected")
            self.assertEqual(info["conn_type"], "wifi")
            self.assertEqual(info["target"], ["-s", "10.0.0.23:44999"])
            self.assertEqual(cfg["wifiPort"], 44999)

    def test_format_wifi_conn_label_and_firewall_check(self):
        self.assertEqual(
            adb_core.format_wifi_conn_label("adb-RQCX123-abc._adb-tls-connect._tcp"),
            "Wi-Fi (Automático)",
        )
        self.assertEqual(adb_core.format_wifi_conn_label("10.0.0.5:5555"), "Wi-Fi (10.0.0.5:5555)")

        def fake_run(cmd, **_kwargs):
            res = mock.Mock(returncode=0)
            if "--state" in cmd:
                res.stdout = "running\n"
            else:
                res.stdout = "dhcpv6-client ssh\n"
            return res

        with mock.patch.object(adb_core.shutil, "which", return_value="/usr/bin/firewall-cmd"), \
             mock.patch.object(adb_core.subprocess, "run", side_effect=fake_run):
            warn = adb_core.check_linux_mdns_firewall()
        self.assertIn("firewall-cmd --add-service=mdns", warn)

        def fake_run_ok(cmd, **_kwargs):
            res = mock.Mock(returncode=0)
            res.stdout = "running\n" if "--state" in cmd else "dhcpv6-client mdns ssh\n"
            return res

        with mock.patch.object(adb_core.shutil, "which", return_value="/usr/bin/firewall-cmd"), \
             mock.patch.object(adb_core.subprocess, "run", side_effect=fake_run_ok):
            self.assertEqual(adb_core.check_linux_mdns_firewall(), "")

    def test_promote_wifi_to_tcpip_from_mdns_and_ephemeral_port(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            cfg = dict(adb_core.DEFAULT_CONFIG)
            calls = []

            def fake_adb(*args, **_kwargs):
                calls.append(args)
                if args[:4] == ("-s", "adb-RQCX._adb-tls-connect._tcp", "shell", "ip -f inet addr show wlan0 2>/dev/null"):
                    return "    inet 10.0.0.50/24 brd 10.0.0.255 scope global wlan0\n"
                if args[:4] == ("-s", "adb-RQCX._adb-tls-connect._tcp", "tcpip", "5555"):
                    return "restarting in TCP mode port: 5555\n"
                if args[:2] == ("connect", "10.0.0.50:5555"):
                    return "connected to 10.0.0.50:5555\n"
                if args[:4] == ("-s", "10.0.0.50:41234", "tcpip", "5555"):
                    return "restarting in TCP mode port: 5555\n"
                return ""

            with mock.patch.object(adb_core, "adb", side_effect=fake_adb), \
                 mock.patch.object(adb_core.time, "sleep"):
                fixed = adb_core.promote_wifi_to_tcpip(
                    cfg,
                    "adb-RQCX._adb-tls-connect._tcp",
                    adb_bin="/usr/bin/adb",
                    config_path=cfg_path,
                )
                self.assertEqual(fixed, "10.0.0.50:5555")
                self.assertEqual(cfg["wifiIp"], "10.0.0.50")
                self.assertEqual(cfg["wifiPort"], 5555)

                fixed2 = adb_core.promote_wifi_to_tcpip(
                    cfg,
                    "10.0.0.50:41234",
                    adb_bin="/usr/bin/adb",
                    config_path=cfg_path,
                )
                self.assertEqual(fixed2, "10.0.0.50:5555")
                self.assertIn(("disconnect", "10.0.0.50:41234"), calls)


if __name__ == "__main__":
    unittest.main()
