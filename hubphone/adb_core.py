"""Núcleo multiplataforma de integração ADB / scrcpy para espelhamento rápido."""

import json
import os
import re
import secrets
import shlex
import shutil
import signal
import stat
import string
import subprocess
import sys
import tempfile
import time

from hubphone import APP_NAME, APP_VERSION

IS_WINDOWS = sys.platform == "win32"

DEFAULT_CONFIG = {
    "pin": "",
    "wifiIp": "",
    "wifiPort": 5555,
    "videoCodec": "h265",
    "videoBitRate": "20M",
    "renderDriver": "opengl",
    "turnScreenOff": True,
    "nativeMouse": False,
    "fps120": False,
    "enableAudio": True,
}

VIDEO_CODECS = ["h265", "h264", "av1"]
VIDEO_BITRATES = ["8M", "12M", "20M", "30M"]
RENDER_DRIVERS = [
    ("opengl", "OpenGL (Recomendado)"),
    ("auto", "Automático (SDL)"),
    ("software", "Software (CPU)"),
]

_STRING_KEYS = ("pin", "wifiIp", "videoCodec", "videoBitRate", "renderDriver")
_BOOL_KEYS = ("turnScreenOff", "nativeMouse", "fps120", "enableAudio")
_IPV4_PORT_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}:\d+$")
_HOST_PORT_RE = re.compile(r"^([^:\s]+):(\d{1,5})$")
_IPV4_ONLY_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")

_BUNDLE_MARKER = ".hubphone-bundle-id"
_EXTRACTED_BIN_DIR = None


def get_config_dir():
    """Retorna o diretório padrão de configuração do usuário."""
    if IS_WINDOWS:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, APP_NAME)
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, APP_NAME.lower())


def get_data_dir():
    """Retorna o diretório persistente de dados/binários do usuário."""
    if IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, APP_NAME)
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, APP_NAME.lower())


def get_cache_dir(cache_dir=None):
    """Retorna o diretório de cache/logs temporários."""
    if cache_dir:
        return cache_dir
    if IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
        return os.path.join(base, APP_NAME, "cache")
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, APP_NAME.lower())


CONFIG_FILE = os.path.join(get_config_dir(), "config.json")


def get_resource_path(*parts):
    """Resolve caminho de assets tanto em execução normal quanto empacotado (PyInstaller)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base = sys._MEIPASS
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def _bin_name(name):
    return f"{name}.exe" if IS_WINDOWS else name


def _subprocess_kwargs():
    """Evita abrir janelas de console (CMD) no Windows."""
    if IS_WINDOWS:
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def _read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _ensure_executable(path):
    if IS_WINDOWS or not os.path.isfile(path):
        return
    try:
        mode = os.stat(path).st_mode
        os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError:
        pass


def ensure_bundled_tools(bundle_src=None, target_dir=None):
    """Extrai ferramentas embutidas (scrcpy/adb/libs) para um diretório persistente.

    Mantém tudo 100% offline e evita travar a pasta temporária do PyInstaller
    enquanto o daemon do ADB ou o scrcpy permanecem em execução.
    """
    global _EXTRACTED_BIN_DIR

    if bundle_src is None and target_dir is None and _EXTRACTED_BIN_DIR and os.path.isdir(_EXTRACTED_BIN_DIR):
        return _EXTRACTED_BIN_DIR

    if bundle_src is None:
        if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
            cand = os.path.join(sys._MEIPASS, "bin")
            if os.path.isdir(cand):
                bundle_src = cand
        else:
            repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            plat = "windows" if IS_WINDOWS else "linux"
            for cand in (
                os.path.join(repo_root, "vendor", plat),
                os.path.join(repo_root, "bin"),
            ):
                if os.path.isfile(os.path.join(cand, _bin_name("scrcpy"))):
                    bundle_src = cand
                    break

    if not bundle_src or not os.path.isdir(bundle_src):
        return None

    # Em modo desenvolvimento (não frozen), usa direto a pasta local sem copiar
    if target_dir is None and not getattr(sys, "frozen", False):
        _EXTRACTED_BIN_DIR = bundle_src
        return bundle_src

    dest = target_dir or os.path.join(get_data_dir(), "bin")
    src_marker = _read_text(os.path.join(bundle_src, _BUNDLE_MARKER)) or APP_VERSION
    dst_marker = _read_text(os.path.join(dest, _BUNDLE_MARKER))

    scrcpy_dst = os.path.join(dest, _bin_name("scrcpy"))
    adb_dst = os.path.join(dest, _bin_name("adb"))
    needs_sync = (
        src_marker != dst_marker
        or not os.path.isfile(scrcpy_dst)
        or not os.path.isfile(adb_dst)
    )

    if needs_sync:
        os.makedirs(dest, exist_ok=True)
        for entry in os.listdir(bundle_src):
            src_path = os.path.join(bundle_src, entry)
            dst_path = os.path.join(dest, entry)
            try:
                if os.path.isdir(src_path):
                    shutil.copytree(src_path, dst_path, dirs_exist_ok=True)
                else:
                    shutil.copy2(src_path, dst_path)
            except OSError:
                # Se adb.exe estiver em uso, mantém a versão existente
                if not os.path.exists(dst_path):
                    raise

        for exe_name in ("adb", "scrcpy"):
            _ensure_executable(os.path.join(dest, _bin_name(exe_name)))

        try:
            with open(os.path.join(dest, _BUNDLE_MARKER), "w", encoding="utf-8") as f:
                f.write(src_marker + "\n")
        except OSError:
            pass

    if target_dir is None:
        _EXTRACTED_BIN_DIR = dest
    return dest


def find_adb(adb_bin=None):
    """Localiza o binário do ADB priorizando o embutido offline."""
    if adb_bin:
        return adb_bin
    bdir = ensure_bundled_tools()
    if bdir:
        cand = os.path.join(bdir, _bin_name("adb"))
        if os.path.isfile(cand):
            return cand
    return shutil.which("adb")


def find_scrcpy(scrcpy_bin=None):
    """Localiza o binário do scrcpy priorizando o embutido offline."""
    if scrcpy_bin:
        return scrcpy_bin
    bdir = ensure_bundled_tools()
    if bdir:
        cand = os.path.join(bdir, _bin_name("scrcpy"))
        if os.path.isfile(cand):
            return cand
    return shutil.which("scrcpy")


def find_scrcpy_server(scrcpy_bin=None):
    """Localiza o arquivo `scrcpy-server` compatível com o binário em uso."""
    if scrcpy_bin:
        sibling = os.path.join(os.path.dirname(os.path.abspath(scrcpy_bin)), "scrcpy-server")
        if os.path.isfile(sibling):
            return sibling
    bdir = ensure_bundled_tools()
    if bdir:
        cand = os.path.join(bdir, "scrcpy-server")
        if os.path.isfile(cand):
            return cand
    return None


def _tool_env(adb_path=None, scrcpy_path=None):
    """Prepara variáveis de ambiente para que o scrcpy use o server e ADB embutidos."""
    env = os.environ.copy()
    if adb_path:
        env["ADB"] = adb_path
    server = find_scrcpy_server(scrcpy_path)
    if server:
        env["SCRCPY_SERVER_PATH"] = server
    if not IS_WINDOWS and scrcpy_path:
        bdir = os.path.dirname(os.path.abspath(scrcpy_path))
        has_so = any(name.endswith(".so") or ".so." in name for name in os.listdir(bdir)) if os.path.isdir(bdir) else False
        if has_so:
            prev = env.get("LD_LIBRARY_PATH", "")
            env["LD_LIBRARY_PATH"] = f"{bdir}:{prev}" if prev else bdir
    return env


def _validate_port(value, fallback=5555):
    try:
        port = int(value)
    except (TypeError, ValueError):
        return fallback
    return port if 1 <= port <= 65535 else fallback


def load_config(path=CONFIG_FILE):
    """Carrega e valida config.json sobre DEFAULT_CONFIG sem lançar exceção."""
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return cfg

    if not isinstance(data, dict):
        return cfg

    for key in _STRING_KEYS:
        if key in data and data[key] is not None and not isinstance(data[key], bool):
            val = str(data[key]).strip()
            if val or key in ("pin", "wifiIp"):
                cfg[key] = val

    if "wifiPort" in data:
        cfg["wifiPort"] = _validate_port(data["wifiPort"], DEFAULT_CONFIG["wifiPort"])

    for key in _BOOL_KEYS:
        if key in data and isinstance(data[key], bool):
            cfg[key] = data[key]

    return cfg


def save_config(cfg, path=CONFIG_FILE):
    """Salva configurações com permissão restrita (0600) quando suportado."""
    parent = os.path.dirname(os.path.abspath(path))
    tmp_path = None
    try:
        os.makedirs(parent, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix=".config.", suffix=".tmp", dir=parent)
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=4, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp_path, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return True
    except OSError:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        return False


def wifi_target(cfg):
    ip = (cfg.get("wifiIp") or "").strip()
    if not ip:
        return ""
    port = _validate_port(cfg.get("wifiPort"), 5555)
    return f"{ip}:{port}"


def adb(*args, adb_bin=None, timeout=8):
    """Executa o adb e devolve stdout + stderr em texto. Nunca lança exceção."""
    binary = find_adb(adb_bin)
    if not binary:
        return ""
    try:
        res = subprocess.run(
            [binary, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            **_subprocess_kwargs(),
        )
        return (res.stdout or "") + (res.stderr or "")
    except (OSError, subprocess.TimeoutExpired):
        return ""


def is_wifi_serial(serial):
    """Identifica conexões Wi-Fi (IPv4:porta ou mDNS Android 11+)."""
    if not serial:
        return False
    if _IPV4_PORT_RE.match(serial):
        return True
    return "_adb-tls-connect._tcp" in serial or "_adb._tcp" in serial


def parse_adb_devices(output):
    """Analisa a saída de `adb devices -l` em categorias distintas."""
    result = {
        "usb": [],
        "wifi": [],
        "unauthorized": [],
        "offline": [],
        "models": {},
    }
    if not output:
        return result

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("*") or line.lower().startswith("list of devices"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]

        for token in parts[2:]:
            if token.startswith("model:"):
                model_val = token.split(":", 1)[1].strip()
                if model_val:
                    result["models"][serial] = model_val
                break

        if state == "device":
            if is_wifi_serial(serial):
                result["wifi"].append(serial)
            else:
                result["usb"].append(serial)
        elif state == "unauthorized":
            result["unauthorized"].append(serial)
        elif state == "offline":
            result["offline"].append(serial)

    return result


def parse_battery_info(dumpsys_output):
    """Extrai nível da bateria e estado de carregamento de `dumpsys battery`."""
    if not dumpsys_output:
        return "?", False

    level = "?"
    m_level = re.search(r"\blevel:\s*(\d+)", dumpsys_output, re.IGNORECASE)
    if m_level:
        level = m_level.group(1)

    powered = bool(
        re.search(r"\b(?:AC|USB|Wireless|Dock)\s+powered:\s*true\b", dumpsys_output, re.IGNORECASE)
        or re.search(r"\bstatus:\s*2\b", dumpsys_output, re.IGNORECASE)
    )
    return level, powered


def parse_screen_size(wm_size_output):
    """Extrai resolução (largura, altura) de `wm size`, com fallback seguro."""
    if wm_size_output:
        for pattern in (r"Override size:\s*(\d+)x(\d+)", r"Physical size:\s*(\d+)x(\d+)"):
            m = re.search(pattern, wm_size_output, re.IGNORECASE)
            if m:
                w, h = int(m.group(1)), int(m.group(2))
                if w > 0 and h > 0:
                    return w, h
    return 1080, 2340


def format_device_name(device_name, manufacturer, model):
    """Formata um nome legível para o aparelho conectado."""
    def _clean(val):
        text = (val or "").strip()
        return "" if text.lower() == "null" else text

    dev = _clean(device_name)
    if dev:
        return dev

    mfg = _clean(manufacturer)
    mdl = _clean(model).replace("_", " ")

    if mfg and mdl:
        if mdl.lower().startswith(mfg.lower()):
            return mdl
        mfg_fmt = mfg.capitalize() if mfg.islower() else mfg
        return f"{mfg_fmt} {mdl}"
    if mdl:
        return mdl
    if mfg:
        return mfg.capitalize() if mfg.islower() else mfg
    return "Dispositivo Android"


def get_device_name(target, adb_bin=None, fallback_model=""):
    """Consulta o nome amigável e modelo do aparelho em uma única chamada ADB."""
    if not target:
        return "Dispositivo Android"
    cmd = (
        "settings get global device_name 2>/dev/null; "
        "echo __GH_SEP__; "
        "getprop ro.product.manufacturer 2>/dev/null; "
        "echo __GH_SEP__; "
        "getprop ro.product.model 2>/dev/null"
    )
    out = adb(*target, "shell", cmd, adb_bin=adb_bin)
    parts = out.split("__GH_SEP__")
    if len(parts) >= 3:
        return format_device_name(parts[0], parts[1], parts[2])
    return format_device_name("", "", fallback_model)


def refresh_wifi_ip_from_usb(cfg, usb_serial, adb_bin=None, config_path=CONFIG_FILE):
    """Descobre o IP Wi-Fi atual pelo cabo USB e salva somente se houver mudança."""
    if not usb_serial:
        return ""
    out = adb("-s", usb_serial, "shell", "ip -f inet addr show wlan0 2>/dev/null", adb_bin=adb_bin)
    m = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", out)
    if not m:
        return ""
    ip = m.group(1)
    if cfg.get("wifiIp") != ip:
        cfg["wifiIp"] = ip
        save_config(cfg, path=config_path)
    return ip


def _pid_file(cache_dir=None):
    return os.path.join(get_cache_dir(cache_dir), "hubphone-scrcpy.pid")


def _is_scrcpy_pid_alive(pid):
    if pid <= 0:
        return False
    if IS_WINDOWS:
        try:
            res = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=4,
                **_subprocess_kwargs(),
            )
            return "scrcpy.exe" in (res.stdout or "").lower()
        except (OSError, subprocess.TimeoutExpired):
            return False

    comm_path = f"/proc/{pid}/comm"
    if os.path.exists(comm_path):
        try:
            with open(comm_path, encoding="utf-8", errors="ignore") as f:
                return f.read().strip().startswith("scrcpy")
        except OSError:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def scrcpy_running(cache_dir=None):
    """Verifica se há sessão do scrcpy ativa no Windows ou Linux."""
    pfile = _pid_file(cache_dir)
    if os.path.exists(pfile):
        try:
            with open(pfile, encoding="utf-8") as f:
                pid = int(f.read().strip())
            if _is_scrcpy_pid_alive(pid):
                return True
        except (OSError, ValueError):
            pass
        try:
            os.unlink(pfile)
        except OSError:
            pass

    try:
        if IS_WINDOWS:
            res = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq scrcpy.exe", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=4,
                **_subprocess_kwargs(),
            )
            return "scrcpy.exe" in (res.stdout or "").lower()
        return subprocess.run(["pgrep", "-x", "scrcpy"], capture_output=True).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def kill_scrcpy(cache_dir=None):
    """Encerra instâncias ativas do scrcpy e limpa o arquivo PID."""
    pfile = _pid_file(cache_dir)
    if os.path.exists(pfile):
        try:
            with open(pfile, encoding="utf-8") as f:
                pid = int(f.read().strip())
            if _is_scrcpy_pid_alive(pid):
                if IS_WINDOWS:
                    subprocess.run(
                        ["taskkill", "/F", "/PID", str(pid)],
                        capture_output=True,
                        timeout=4,
                        **_subprocess_kwargs(),
                    )
                else:
                    os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        try:
            os.unlink(pfile)
        except OSError:
            pass

    try:
        if IS_WINDOWS:
            subprocess.run(
                ["taskkill", "/F", "/IM", "scrcpy.exe"],
                capture_output=True,
                timeout=4,
                **_subprocess_kwargs(),
            )
        else:
            subprocess.run(["pkill", "-x", "scrcpy"], capture_output=True)
    except (OSError, subprocess.TimeoutExpired):
        pass


def make_qr_pairing_session():
    """Gera sessão temporária de pareamento ADB por QR Code (Android 11+)."""
    alphabet = string.ascii_letters + string.digits
    service_name = "studio-" + "".join(secrets.choice(alphabet) for _ in range(8))
    password = "".join(secrets.choice(alphabet) for _ in range(8))
    payload = f"WIFI:T:ADB;S:{service_name};P:{password};;"
    return {"service_name": service_name, "password": password, "payload": payload}


def mdns_available(adb_bin=None):
    """Verifica se o daemon mDNS do ADB está ativo no computador."""
    out = adb("mdns", "check", adb_bin=adb_bin, timeout=4)
    return "mdns daemon version" in out.lower()


def parse_mdns_services(output):
    """Analisa a saída de `adb mdns services`."""
    services = []
    if not output:
        return services
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.lower().startswith("list of discovered"):
            continue
        parts = line.split()
        if len(parts) < 3:
            continue
        name = parts[0]
        service_type = parts[1].rstrip(".")
        address = parts[2]
        services.append({
            "name": name,
            "service_type": service_type,
            "address": address,
            "is_ipv4": bool(_IPV4_PORT_RE.match(address)),
        })
    return services


def list_mdns_services(adb_bin=None):
    """Lista serviços ADB descobertos na rede local via mDNS."""
    return parse_mdns_services(adb("mdns", "services", adb_bin=adb_bin, timeout=4))


def find_mdns_pairing_service(service_name, adb_bin=None):
    """Localiza endereço IP:porta de pareamento mDNS correspondente ao QR Code."""
    matches = [
        svc
        for svc in list_mdns_services(adb_bin=adb_bin)
        if svc["name"] == service_name and svc["service_type"] == "_adb-tls-pairing._tcp"
    ]
    if not matches:
        return ""
    for svc in matches:
        if svc["is_ipv4"]:
            return svc["address"]
    return matches[0]["address"]


def find_mdns_connect_service(preferred_ip="", adb_bin=None):
    """Localiza serviço `_adb-tls-connect._tcp` na rede, priorizando IPv4 e IP preferido."""
    matches = [
        svc
        for svc in list_mdns_services(adb_bin=adb_bin)
        if svc["service_type"] == "_adb-tls-connect._tcp"
    ]
    if not matches:
        return ""
    if preferred_ip:
        prefix = f"{preferred_ip}:"
        for svc in matches:
            if svc["is_ipv4"] and svc["address"].startswith(prefix):
                return svc["address"]
    for svc in matches:
        if svc["is_ipv4"]:
            return svc["address"]
    return matches[0]["address"]


def _save_ipv4_target(cfg, addr, config_path=CONFIG_FILE):
    m = _HOST_PORT_RE.match((addr or "").strip())
    if not m:
        return
    host, port_str = m.group(1), m.group(2)
    if _IPV4_ONLY_RE.match(host):
        port_val = _validate_port(port_str, cfg.get("wifiPort", 5555))
        if cfg.get("wifiIp") != host or cfg.get("wifiPort") != port_val:
            cfg["wifiIp"] = host
            cfg["wifiPort"] = port_val
            save_config(cfg, path=config_path)


FIREWALLD_MDNS_CMD = "sudo firewall-cmd --add-service=mdns --permanent && sudo firewall-cmd --reload"


def check_linux_mdns_firewall():
    """Retorna mensagem de aviso caso o firewalld (Linux) esteja bloqueando mDNS."""
    if IS_WINDOWS:
        return ""
    fw_cmd = shutil.which("firewall-cmd")
    if not fw_cmd:
        return ""
    try:
        state_res = subprocess.run([fw_cmd, "--state"], capture_output=True, text=True, timeout=2)
        if state_res.returncode != 0 or state_res.stdout.strip().lower() != "running":
            return ""
        svc_res = subprocess.run([fw_cmd, "--list-services"], capture_output=True, text=True, timeout=2)
        if svc_res.returncode == 0 and "mdns" not in svc_res.stdout.split():
            return (
                "O firewalld está bloqueando mDNS (UDP 5353). "
                "Para o QR Code funcionar, execute no terminal:\n"
                f"{FIREWALLD_MDNS_CMD}"
            )
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""


def format_wifi_conn_label(serial):
    """Formata o rótulo da conexão Wi-Fi de forma limpa para a interface."""
    if not serial:
        return "Wi-Fi"
    if "_adb-tls-connect._tcp" in serial or "_adb._tcp" in serial:
        return "Wi-Fi (Automático)"
    return f"Wi-Fi ({serial})"


def promote_wifi_to_tcpip(cfg, serial, adb_bin=None, config_path=CONFIG_FILE, tcp_port=5555):
    """Promove conexão sem fio efêmera (mDNS / porta aleatória) para TCP/IP fixo (5555)."""
    if not serial:
        return serial

    ip = ""
    m_v4 = _HOST_PORT_RE.match(serial.strip())
    if m_v4 and _IPV4_ONLY_RE.match(m_v4.group(1)):
        ip = m_v4.group(1)
        if int(m_v4.group(2)) == tcp_port:
            _save_ipv4_target(cfg, serial, config_path=config_path)
            return serial
    else:
        out = adb("-s", serial, "shell", "ip -f inet addr show wlan0 2>/dev/null", adb_bin=adb_bin)
        m_ip = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", out)
        ip = m_ip.group(1) if m_ip else (cfg.get("wifiIp") or "").strip()

    if not _IPV4_ONLY_RE.match(ip):
        return serial

    fixed_target = f"{ip}:{tcp_port}"
    tcp_out = adb("-s", serial, "tcpip", str(tcp_port), adb_bin=adb_bin, timeout=6)
    if "restarting" not in tcp_out.lower():
        return serial
    time.sleep(0.8)

    conn_out = adb("connect", fixed_target, adb_bin=adb_bin, timeout=6)
    if "connected to" in conn_out.lower():
        if m_v4 and serial != fixed_target:
            adb("disconnect", serial, adb_bin=adb_bin, timeout=3)
        _save_ipv4_target(cfg, fixed_target, config_path=config_path)
        return fixed_target

    return serial


def get_connection_info(cfg, adb_bin=None, cache_dir=None, config_path=CONFIG_FILE):
    """Inspeciona o estado atual de conexão USB/Wi-Fi, bateria e modelo."""
    parsed = parse_adb_devices(adb("devices", "-l", adb_bin=adb_bin))
    usb = parsed["usb"]
    wifi = parsed["wifi"]
    unauthorized = parsed["unauthorized"]
    offline = parsed["offline"]

    mdns_addr = ""
    if not usb and not wifi and not unauthorized:
        mdns_addr = find_mdns_connect_service(preferred_ip=cfg.get("wifiIp", ""), adb_bin=adb_bin)
        if mdns_addr:
            conn_out = adb("connect", mdns_addr, adb_bin=adb_bin, timeout=5)
            if "connected to" in conn_out.lower():
                _save_ipv4_target(cfg, mdns_addr, config_path=config_path)
            parsed = parse_adb_devices(adb("devices", "-l", adb_bin=adb_bin))
            usb = parsed["usb"]
            wifi = parsed["wifi"]
            unauthorized = parsed["unauthorized"]
            offline = parsed["offline"]

    if not usb and not wifi and not unauthorized:
        w_target = wifi_target(cfg)
        if w_target and w_target != mdns_addr:
            if w_target in offline:
                adb("disconnect", w_target, adb_bin=adb_bin, timeout=4)
            adb("connect", w_target, adb_bin=adb_bin, timeout=5)
            parsed = parse_adb_devices(adb("devices", "-l", adb_bin=adb_bin))
            usb = parsed["usb"]
            wifi = parsed["wifi"]
            unauthorized = parsed["unauthorized"]
            offline = parsed["offline"]

    state = "disconnected"
    target = []
    conn_type = "none"
    conn = "Desconectado"
    serial = ""

    if usb:
        serial = usb[0]
        refresh_wifi_ip_from_usb(cfg, serial, adb_bin=adb_bin, config_path=config_path)
        state = "connected"
        target = ["-s", serial]
        conn_type = "usb"
        conn = "Cabo USB (Zero Latência)"
    elif wifi:
        fixed_candidates = [s for s in wifi if s.endswith(":5555")]
        serial = fixed_candidates[0] if fixed_candidates else wifi[0]
        serial = promote_wifi_to_tcpip(cfg, serial, adb_bin=adb_bin, config_path=config_path)
        state = "connected"
        target = ["-s", serial]
        conn_type = "wifi"
        conn = format_wifi_conn_label(serial)
    elif unauthorized:
        serial = unauthorized[0]
        state = "unauthorized"
        conn = "Aguardando autorização USB"
    elif offline:
        serial = offline[0]
        state = "offline"
        conn = "Dispositivo offline"

    battery, charging = "?", False
    device_name = "Dispositivo Android"
    if state == "connected":
        battery, charging = parse_battery_info(adb(*target, "shell", "dumpsys", "battery", adb_bin=adb_bin))
        device_name = get_device_name(target, adb_bin=adb_bin, fallback_model=parsed["models"].get(serial, ""))

    return {
        "state": state,
        "target": target,
        "conn_type": conn_type,
        "conn": conn,
        "device_name": device_name,
        "battery": battery,
        "charging": charging,
        "running": scrcpy_running(cache_dir=cache_dir),
        "serial": serial,
    }


def escape_android_input_text(text):
    """Escapa texto para envio seguro ao `adb shell input text`."""
    return shlex.quote(text.replace(" ", "%s"))


def unlock_device(target, pin="", force=False, adb_bin=None):
    """Acorda a tela, desliza proporcionalmente à resolução e envia o PIN se configurado."""
    if not target:
        return False

    adb(*target, "shell", "input", "keyevent", "224", adb_bin=adb_bin)
    win = adb(*target, "shell", "dumpsys", "window", adb_bin=adb_bin)
    trust = adb(*target, "shell", "dumpsys", "trust", adb_bin=adb_bin)
    locked = force or "isKeyguardShowing=true" in win or "deviceLocked=1" in trust

    if locked:
        w, h = parse_screen_size(adb(*target, "shell", "wm", "size", adb_bin=adb_bin))
        x = w // 2
        y_start = int(h * 0.78)
        y_end = int(h * 0.25)
        adb(*target, "shell", "input", "keyevent", "82", adb_bin=adb_bin)
        adb(*target, "shell", "input", "swipe", str(x), str(y_start), str(x), str(y_end), "150", adb_bin=adb_bin)
        if pin:
            time.sleep(0.4)
            adb(*target, "shell", "input", "text", escape_android_input_text(pin), adb_bin=adb_bin)
            adb(*target, "shell", "input", "keyevent", "66", adb_bin=adb_bin)
            time.sleep(0.5)
    return True


def enable_wifi_via_usb(cfg, adb_bin=None, config_path=CONFIG_FILE):
    """Ativa a porta TCP/IP do ADB pelo cabo USB e conecta via Wi-Fi."""
    parsed = parse_adb_devices(adb("devices", "-l", adb_bin=adb_bin))
    if not parsed["usb"]:
        return "nousb", "Nenhum aparelho detectado via cabo USB."

    usb_serial = parsed["usb"][0]
    port = _validate_port(cfg.get("wifiPort"), 5555)
    adb("-s", usb_serial, "tcpip", str(port), adb_bin=adb_bin)
    time.sleep(0.8)

    ip = refresh_wifi_ip_from_usb(cfg, usb_serial, adb_bin=adb_bin, config_path=config_path)
    if not ip:
        return "noip", "Não foi possível obter o IP Wi-Fi do celular. Verifique se o Wi-Fi está ligado."

    res = adb("connect", f"{ip}:{port}", adb_bin=adb_bin, timeout=8).strip()
    if "connected to" in res.lower():
        return "ok", res
    return "fail", res or "Sem resposta do aparelho ao conectar via Wi-Fi."


def connect_wifi_address(cfg, connect_addr, adb_bin=None, config_path=CONFIG_FILE):
    """Conecta diretamente em um endereço IP:Porta e promove para TCP/IP fixo quando possível."""
    addr = (connect_addr or "").strip()
    m_conn = _HOST_PORT_RE.match(addr)
    if not m_conn or not (1 <= int(m_conn.group(2)) <= 65535):
        return False, "Endereço de conexão inválido. Use o formato IP:Porta (ex.: 192.168.1.50:41234)."

    conn_res = adb("connect", addr, adb_bin=adb_bin, timeout=8).strip()
    if "connected to" in conn_res.lower():
        _save_ipv4_target(cfg, addr, config_path=config_path)
        final_target = promote_wifi_to_tcpip(cfg, addr, adb_bin=adb_bin, config_path=config_path)
        return True, f"Conectado em {final_target}"
    return False, conn_res or f"Falha ao conectar em {addr}."


def pair_wifi_device(cfg, pair_addr, pair_code, connect_addr="", adb_bin=None, config_path=CONFIG_FILE):
    """Pareia e opcionalmente conecta via Depuração por Wi-Fi (Android 11+, sem cabo)."""
    pair_addr = (pair_addr or "").strip()
    pair_code = (pair_code or "").strip()
    connect_addr = (connect_addr or "").strip()

    m_pair = _HOST_PORT_RE.match(pair_addr)
    if not m_pair or not (1 <= int(m_pair.group(2)) <= 65535):
        return False, "Endereço de pareamento inválido. Use o formato IP:Porta (ex.: 192.168.1.50:37123)."

    if not pair_code.isdigit() or len(pair_code) < 4:
        return False, "Código de pareamento inválido. Informe os dígitos exibidos no celular."

    if connect_addr:
        m_conn = _HOST_PORT_RE.match(connect_addr)
        if not m_conn or not (1 <= int(m_conn.group(2)) <= 65535):
            return False, "Endereço de conexão inválido. Use o formato IP:Porta (ex.: 192.168.1.50:41234)."

    res = adb("pair", pair_addr, pair_code, adb_bin=adb_bin, timeout=15).strip()
    if "successfully paired" not in res.lower() and "paired to" not in res.lower():
        return False, res or "Falha ao parear com o aparelho. Verifique IP, porta e código."

    if connect_addr:
        ok_conn, conn_res = connect_wifi_address(cfg, connect_addr, adb_bin=adb_bin, config_path=config_path)
        if not ok_conn:
            return False, f"Pareado com sucesso, mas falhou ao conectar em {connect_addr}: {conn_res}"
        return True, f"{res}\n{conn_res}".strip()

    return True, res


def pair_qr_and_connect(
    cfg,
    service_name,
    password,
    pairing_addr,
    adb_bin=None,
    config_path=CONFIG_FILE,
    wait_connect_seconds=4.5,
):
    """Executa `adb pair` do QR Code e tenta conectar + fixar na porta 5555."""
    del service_name
    res = adb("pair", pairing_addr, password, adb_bin=adb_bin, timeout=15).strip()
    if "successfully paired" not in res.lower() and "paired to" not in res.lower():
        return {
            "paired": False,
            "connected": False,
            "pair_ip": "",
            "message": res or "Falha ao parear via QR Code.",
        }

    pair_ip = ""
    m_pair = _HOST_PORT_RE.match((pairing_addr or "").strip())
    if m_pair and _IPV4_ONLY_RE.match(m_pair.group(1)):
        pair_ip = m_pair.group(1)
        if cfg.get("wifiIp") != pair_ip:
            cfg["wifiIp"] = pair_ip
            save_config(cfg, path=config_path)

    deadline = time.monotonic() + max(0.0, float(wait_connect_seconds))
    while True:
        parsed = parse_adb_devices(adb("devices", "-l", adb_bin=adb_bin))
        if parsed["wifi"]:
            final_serial = promote_wifi_to_tcpip(cfg, parsed["wifi"][0], adb_bin=adb_bin, config_path=config_path)
            _save_ipv4_target(cfg, final_serial, config_path=config_path)
            return {
                "paired": True,
                "connected": True,
                "pair_ip": pair_ip,
                "message": f"Pareado e conectado via Wi-Fi ({final_serial})!",
            }

        conn_addr = find_mdns_connect_service(preferred_ip=pair_ip, adb_bin=adb_bin)
        if conn_addr:
            ok_conn, _ = connect_wifi_address(cfg, conn_addr, adb_bin=adb_bin, config_path=config_path)
            if ok_conn:
                target_lbl = wifi_target(cfg) or conn_addr
                return {
                    "paired": True,
                    "connected": True,
                    "pair_ip": pair_ip,
                    "message": f"Pareado e conectado em {target_lbl}!",
                }

        if time.monotonic() >= deadline:
            break
        time.sleep(0.6)

    return {
        "paired": True,
        "connected": False,
        "pair_ip": pair_ip,
        "message": (
            "Pareado com sucesso! Para concluir a conexão, desligue e ligue a chave "
            "'Depuração por Wi-Fi' no celular (ou informe a porta exibida na tela)."
        ),
    }


def build_scrcpy_args(scrcpy_bin, target, conn_type, cfg, device_name=""):
    """Monta a linha de comando do scrcpy exclusivamente para espelhamento rápido."""
    args = [scrcpy_bin, *target]
    if conn_type == "usb":
        args.append("--video-buffer=20")
    else:
        args.extend(["--video-buffer=40", "--audio-buffer=80"])

    render_driver = (cfg.get("renderDriver") or DEFAULT_CONFIG["renderDriver"]).strip()
    if render_driver and render_driver != "auto":
        args.append(f"--render-driver={render_driver}")

    codec = (cfg.get("videoCodec") or DEFAULT_CONFIG["videoCodec"]).strip()
    bitrate = (cfg.get("videoBitRate") or DEFAULT_CONFIG["videoBitRate"]).strip()
    args.extend([
        f"--video-codec={codec}",
        f"--video-bit-rate={bitrate}",
        "--stay-awake",
        "--max-fps=120" if cfg.get("fps120") else "--max-fps=60",
    ])

    if cfg.get("turnScreenOff", True):
        args.append("--turn-screen-off")
    if cfg.get("nativeMouse"):
        args.append("--mouse=uhid")
    if not cfg.get("enableAudio", True):
        args.append("--no-audio")

    title = (device_name or "").strip() or APP_NAME
    args.append(f"--window-title={title}")
    return args


def start_scrcpy(cfg, adb_bin=None, scrcpy_bin=None, cache_dir=None, config_path=CONFIG_FILE):
    """Inicia o espelhamento via scrcpy em segundo plano e retorna (ok, mensagem_erro)."""
    scrcpy_path = find_scrcpy(scrcpy_bin)
    adb_path = find_adb(adb_bin)
    if not scrcpy_path or not adb_path:
        missing = " e ".join(n for n, p in (("scrcpy", scrcpy_path), ("adb", adb_path)) if not p)
        return False, f"Não foi possível localizar {missing}. Reinstale ou baixe o executável completo do HubPhone."

    kill_scrcpy(cache_dir=cache_dir)
    time.sleep(0.25)

    info = get_connection_info(cfg, adb_bin=adb_path, cache_dir=cache_dir, config_path=config_path)
    if info["state"] == "unauthorized":
        return False, (
            "Dispositivo detectado, mas aguardando autorização.\n\n"
            "Desbloqueie o celular e toque em 'Permitir depuração USB'."
        )
    if info["state"] == "offline":
        return False, (
            "Dispositivo aparece como offline no ADB.\n\n"
            "Reconecte o cabo USB ou ative novamente a Depuração USB."
        )
    if not info["target"]:
        return False, (
            "Nenhum dispositivo Android detectado por cabo ou Wi-Fi.\n\n"
            "Dica: conecte o cabo USB ou clique em 'Parear Wi-Fi'."
        )

    unlock_device(info["target"], pin=cfg.get("pin", ""), adb_bin=adb_path)
    args = build_scrcpy_args(
        scrcpy_path,
        info["target"],
        info["conn_type"],
        cfg,
        device_name=info.get("device_name", ""),
    )

    cdir = get_cache_dir(cache_dir)
    os.makedirs(cdir, exist_ok=True)
    log_path = os.path.join(cdir, "hubphone-scrcpy.log")

    popen_kwargs = {
        "stdout": None,
        "stderr": subprocess.STDOUT,
        "stdin": subprocess.DEVNULL,
        "env": _tool_env(adb_path=adb_path, scrcpy_path=scrcpy_path),
    }
    if IS_WINDOWS:
        popen_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True

    with open(log_path, "w", encoding="utf-8") as log:
        popen_kwargs["stdout"] = log
        proc = subprocess.Popen(args, **popen_kwargs)

    for _ in range(15):
        if proc.poll() is not None:
            break
        time.sleep(0.1)

    if proc.poll() is None:
        try:
            with open(_pid_file(cdir), "w", encoding="utf-8") as f:
                f.write(str(proc.pid))
        except OSError:
            pass
        return True, ""

    try:
        with open(log_path, encoding="utf-8", errors="replace") as f:
            tail = "".join(f.readlines()[-12:])
    except OSError:
        tail = ""
    return False, f"O scrcpy não conseguiu iniciar.\n\nÚltimas linhas do log:\n{tail}"
