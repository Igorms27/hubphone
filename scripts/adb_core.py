"""Núcleo de integração ADB / scrcpy independente de interface gráfica."""

import json
import os
import re
import secrets
import shlex
import shutil
import signal
import string
import subprocess
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(ROOT, "config.json")

DEFAULT_CONFIG = {
    "pin": "",
    "wifiIp": "",
    "wifiPort": 5555,
    "dexResolution": "1920x1080/192",
    "videoCodec": "h265",
    "videoBitRate": "20M",
    "renderDriver": "opengl",
    "turnScreenOff": True,
    "nativeMouse": False,
    "fps120": False,
    "enableAudio": True,
}

DEX_RESOLUTIONS = [
    ("1920x1080/192", "Full HD (1920×1080 / 192 DPI)"),
    ("2560x1440/240", "QHD (2560×1440 / 240 DPI)"),
    ("1600x900/160", "HD+ (1600×900 / 160 DPI)"),
    ("1280x720/140", "HD (1280×720 / 140 DPI)"),
]
VIDEO_CODECS = ["h265", "h264", "av1"]
VIDEO_BITRATES = ["8M", "12M", "20M", "30M"]
RENDER_DRIVERS = [
    ("opengl", "OpenGL (Recomendado)"),
    ("auto", "Automático (SDL)"),
    ("software", "Software (CPU)"),
]

_STRING_KEYS = ("pin", "wifiIp", "dexResolution", "videoCodec", "videoBitRate", "renderDriver")
_BOOL_KEYS = ("turnScreenOff", "nativeMouse", "fps120", "enableAudio")
_IPV4_PORT_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}:\d+$")
_HOST_PORT_RE = re.compile(r"^([^:\s]+):(\d{1,5})$")
_IPV4_ONLY_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


def find_adb(adb_bin=None):
    return adb_bin or shutil.which("adb")


def find_scrcpy(scrcpy_bin=None):
    return scrcpy_bin or shutil.which("scrcpy")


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
        res = subprocess.run([binary, *args], capture_output=True, text=True, timeout=timeout)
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


def _get_cache_dir(cache_dir=None):
    if cache_dir:
        return cache_dir
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return base


def _pid_file(cache_dir=None):
    return os.path.join(_get_cache_dir(cache_dir), "galaxy-hub-scrcpy.pid")


def _is_scrcpy_pid_alive(pid):
    if pid <= 0:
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
    """Verifica se há sessão do scrcpy ativa via arquivo PID ou pgrep."""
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
        return subprocess.run(["pgrep", "-x", "scrcpy"], capture_output=True).returncode == 0
    except OSError:
        return False


def kill_scrcpy(cache_dir=None):
    """Encerra instâncias ativas do scrcpy e limpa o arquivo PID."""
    pfile = _pid_file(cache_dir)
    if os.path.exists(pfile):
        try:
            with open(pfile, encoding="utf-8") as f:
                pid = int(f.read().strip())
            if _is_scrcpy_pid_alive(pid):
                os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError):
            pass
        try:
            os.unlink(pfile)
        except OSError:
            pass

    try:
        subprocess.run(["pkill", "-x", "scrcpy"], capture_output=True)
    except OSError:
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
    """Retorna mensagem de aviso caso o firewalld esteja ativo sem o serviço mdns liberado."""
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
    """Converte conexão sem fio efêmera (mDNS / porta aleatória) para TCP/IP fixo (5555)
    para que não caia quando a tela do celular apagar ou o TTL do mDNS expirar.
    """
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
    """Executa `adb pair` do QR Code e tenta conectar + fixar na porta 5555.
    Devolve dict com `paired`, `connected`, `pair_ip` e `message`.
    """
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


def complete_qr_pairing(
    cfg,
    service_name,
    password,
    pairing_addr,
    adb_bin=None,
    config_path=CONFIG_FILE,
    wait_connect_seconds=6.0,
):
    """Compatibilidade: executa `pair_qr_and_connect` e devolve `(paired, message)`."""
    info = pair_qr_and_connect(
        cfg,
        service_name,
        password,
        pairing_addr,
        adb_bin=adb_bin,
        config_path=config_path,
        wait_connect_seconds=wait_connect_seconds,
    )
    return info["paired"], info["message"]


def build_scrcpy_args(scrcpy_bin, target, conn_type, mode, cfg, device_name=""):
    """Monta a linha de comando do scrcpy de acordo com conexão e preferências."""
    args = [scrcpy_bin, *target]
    if conn_type == "usb":
        args.append("--video-buffer=20")
    else:
        args.extend(["--video-buffer=40", "--audio-buffer=80"])

    if mode == "dex":
        res = (cfg.get("dexResolution") or DEFAULT_CONFIG["dexResolution"]).strip()
        args.append(f"--new-display={res}")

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

    title = (device_name or "").strip() or "Galaxy Desktop Hub"
    if mode == "dex":
        title = f"{title} (DeX)"
    args.append(f"--window-title={title}")
    return args


def start_scrcpy(mode, cfg, adb_bin=None, scrcpy_bin=None, cache_dir=None, config_path=CONFIG_FILE):
    """Inicia o scrcpy em segundo plano e retorna (ok, mensagem_erro)."""
    scrcpy_path = find_scrcpy(scrcpy_bin)
    adb_path = find_adb(adb_bin)
    if not scrcpy_path or not adb_path:
        missing = [name for name, path in (("scrcpy", scrcpy_path), ("adb", adb_path)) if not path]
        return False, get_linux_install_help(missing)

    kill_scrcpy(cache_dir=cache_dir)
    time.sleep(0.3)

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
            "Dica: conecte o cabo USB ou use 'Conectar / Parear Wi-Fi'."
        )

    unlock_device(info["target"], pin=cfg.get("pin", ""), adb_bin=adb_path)
    args = build_scrcpy_args(
        scrcpy_path,
        info["target"],
        info["conn_type"],
        mode,
        cfg,
        device_name=info.get("device_name", ""),
    )

    cdir = _get_cache_dir(cache_dir)
    os.makedirs(cdir, exist_ok=True)
    log_path = os.path.join(cdir, "galaxy-hub-scrcpy.log")

    with open(log_path, "w", encoding="utf-8") as log:
        proc = subprocess.Popen(
            args,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )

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
    return False, f"O scrcpy não conseguiu abrir.\n\nÚltimas linhas do log:\n{tail}"


def get_linux_install_help(missing_tools, os_release_path="/etc/os-release"):
    """Gera instruções de instalação para a distribuição Linux detectada."""
    missing = " e ".join(missing_tools) if missing_tools else "dependências"
    distro_tokens = set()
    try:
        with open(os_release_path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith(("ID=", "ID_LIKE=")):
                    raw = line.split("=", 1)[1].strip().strip('"').strip("'")
                    distro_tokens.update(raw.lower().split())
    except OSError:
        pass

    if "arch" in distro_tokens or "manjaro" in distro_tokens or "endeavouros" in distro_tokens:
        cmd = "sudo pacman -S scrcpy android-tools android-udev python-gobject gtk4"
    elif "ubuntu" in distro_tokens or "debian" in distro_tokens or "pop" in distro_tokens or "mint" in distro_tokens:
        cmd = "sudo apt update && sudo apt install scrcpy adb python3-gi gir1.2-gtk-4.0"
    elif "fedora" in distro_tokens or "rhel" in distro_tokens:
        cmd = (
            "sudo dnf install android-tools python3-gobject gtk4\n"
            "# scrcpy via RPM Fusion ou COPR (ex.: zeno/scrcpy)"
        )
    elif "opensuse" in distro_tokens or "suse" in distro_tokens:
        cmd = "sudo zypper install scrcpy android-tools python3-gobject gtk4"
    else:
        cmd = (
            "Arch: sudo pacman -S scrcpy android-tools android-udev python-gobject gtk4\n"
            "Ubuntu/Debian: sudo apt install scrcpy adb python3-gi gir1.2-gtk-4.0\n"
            "Fedora: sudo dnf install android-tools python3-gobject gtk4 (+ scrcpy)"
        )

    return f"Não encontrei {missing} no sistema.\n\nInstale com:\n{cmd}"
