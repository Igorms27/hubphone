"""Núcleo multiplataforma de integração ADB / scrcpy (USB, espelhamento rápido)."""

import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

from hubphone import APP_NAME, APP_VERSION

IS_WINDOWS = sys.platform == "win32"

DEFAULT_CONFIG = {
    "pin": "",
}

# Configuração fixa otimizada para espelhamento USB:
# H.264 20 Mbps @ 60 FPS com latência mínima, áudio ativo e tela física apagada.
FIXED_VIDEO_CODEC = "h264"
FIXED_VIDEO_BITRATE = "20M"
FIXED_MAX_FPS = 60

_IPV4_PORT_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}:\d+$")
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
    """Extrai ferramentas embutidas (scrcpy/adb/libs) para um diretório persistente."""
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


def load_config(path=CONFIG_FILE):
    """Carrega config.json (somente PIN) sem lançar exceção."""
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return cfg

    if isinstance(data, dict) and data.get("pin") is not None and not isinstance(data.get("pin"), bool):
        cfg["pin"] = str(data["pin"]).strip()

    return cfg


def save_config(cfg, path=CONFIG_FILE):
    """Salva o PIN com permissão restrita (0600) quando suportado."""
    payload = {"pin": str(cfg.get("pin") or "").strip()}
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
            json.dump(payload, f, indent=4, ensure_ascii=False)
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


def adb(*args, adb_bin=None, timeout=6):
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


def _is_network_serial(serial):
    if not serial:
        return False
    if _IPV4_PORT_RE.match(serial):
        return True
    return "_adb-tls-connect._tcp" in serial or "_adb._tcp" in serial


def parse_usb_devices(output):
    """Analisa a saída de `adb devices -l` considerando apenas dispositivos USB."""
    result = {
        "usb": [],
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
        if _is_network_serial(serial):
            continue

        for token in parts[2:]:
            if token.startswith("model:"):
                model_val = token.split(":", 1)[1].strip()
                if model_val:
                    result["models"][serial] = model_val
                break

        if state == "device":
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


def get_connection_info(adb_bin=None, cache_dir=None, cached_device_names=None):
    """Inspeciona o estado atual de conexão USB, bateria e modelo."""
    parsed = parse_usb_devices(adb("devices", "-l", adb_bin=adb_bin))
    usb = parsed["usb"]
    unauthorized = parsed["unauthorized"]
    offline = parsed["offline"]

    state = "disconnected"
    target = []
    serial = ""

    if usb:
        serial = usb[0]
        state = "connected"
        target = ["-s", serial]
    elif unauthorized:
        serial = unauthorized[0]
        state = "unauthorized"
    elif offline:
        serial = offline[0]
        state = "offline"

    battery, charging = "?", False
    device_name = APP_NAME
    if state == "connected":
        battery, charging = parse_battery_info(adb(*target, "shell", "dumpsys", "battery", adb_bin=adb_bin))
        if cached_device_names is not None and serial in cached_device_names:
            device_name = cached_device_names[serial]
        else:
            device_name = get_device_name(target, adb_bin=adb_bin, fallback_model=parsed["models"].get(serial, ""))
            if cached_device_names is not None and serial:
                cached_device_names[serial] = device_name

    return {
        "state": state,
        "target": target,
        "device_name": device_name,
        "battery": battery,
        "charging": charging,
        "running": scrcpy_running(cache_dir=cache_dir),
        "serial": serial,
    }


def escape_android_input_text(text):
    """Escapa texto para envio seguro ao `adb shell input text`."""
    return shlex.quote(text.replace(" ", "%s"))


def unlock_device(target, pin="", adb_bin=None):
    """Acorda a tela, desliza proporcionalmente à resolução e envia o PIN se configurado."""
    if not target:
        return False

    adb(*target, "shell", "input", "keyevent", "224", adb_bin=adb_bin)
    win = adb(*target, "shell", "dumpsys", "window", adb_bin=adb_bin)
    trust = adb(*target, "shell", "dumpsys", "trust", adb_bin=adb_bin)
    locked = "isKeyguardShowing=true" in win or "deviceLocked=1" in trust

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


def build_scrcpy_args(scrcpy_bin, target, device_name=""):
    """Monta a linha de comando fixa e otimizada do scrcpy para espelhamento USB."""
    title = (device_name or "").strip() or APP_NAME
    return [
        scrcpy_bin,
        *target,
        f"--video-codec={FIXED_VIDEO_CODEC}",
        f"--video-bit-rate={FIXED_VIDEO_BITRATE}",
        f"--max-fps={FIXED_MAX_FPS}",
        "--stay-awake",
        "--turn-screen-off",
        f"--window-title={title}",
    ]


def start_scrcpy(cfg, adb_bin=None, scrcpy_bin=None, cache_dir=None):
    """Desbloqueia (se tiver PIN) e inicia o espelhamento USB em segundo plano."""
    scrcpy_path = find_scrcpy(scrcpy_bin)
    adb_path = find_adb(adb_bin)
    if not scrcpy_path or not adb_path:
        missing = " e ".join(n for n, p in (("scrcpy", scrcpy_path), ("adb", adb_path)) if not p)
        return False, f"Não foi possível localizar {missing}. Baixe o executável completo do HubPhone."

    kill_scrcpy(cache_dir=cache_dir)
    time.sleep(0.2)

    info = get_connection_info(adb_bin=adb_path, cache_dir=cache_dir)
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
        return False, "Nenhum celular detectado via cabo USB. Conecte o cabo e tente novamente."

    unlock_device(info["target"], pin=cfg.get("pin", ""), adb_bin=adb_path)
    args = build_scrcpy_args(scrcpy_path, info["target"], device_name=info.get("device_name", ""))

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
