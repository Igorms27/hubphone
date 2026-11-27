#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if ! command -v adb >/dev/null 2>&1 || ! command -v scrcpy >/dev/null 2>&1; then
    echo "Faltam adb e/ou scrcpy no sistema."
    python3 -c "import sys; sys.path.insert(0, sys.argv[1]); import adb_core; print(adb_core.get_linux_install_help(['adb', 'scrcpy']))" "$DIR/scripts"
    read -rp "Pressione Enter para sair..."
    exit 1
fi

read -r WIFI_IP WIFI_PORT DEX_RES < <(
    python3 - "$DIR/config.json" <<'PY'
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), "scripts"))
import adb_core
cfg = adb_core.load_config(sys.argv[1])
print(cfg.get("wifiIp") or "-", cfg.get("wifiPort") or 5555, cfg.get("dexResolution") or "1920x1080/192")
PY
)

echo "========================================================"
echo "      DIAGNOSTICO DE CONEXAO - GALAXY DESKTOP HUB"
echo "========================================================"
echo
echo "[1/3] Verificando aparelhos conectados via ADB..."
adb devices -l
echo

if [ "$WIFI_IP" != "-" ]; then
    echo "[2/3] Tentando conectar no Wi-Fi ($WIFI_IP:$WIFI_PORT)..."
    adb connect "$WIFI_IP:$WIFI_PORT"
    adb devices -l
else
    echo "[2/3] Nenhum IP Wi-Fi configurado em config.json (pulando adb connect)."
fi

TARGET_SERIAL="$(
    adb devices -l | python3 -c "
import sys, os
sys.path.insert(0, sys.argv[1])
import adb_core
parsed = adb_core.parse_adb_devices(sys.stdin.read())
print((parsed['usb'] or parsed['wifi'] or [''])[0])
" "$DIR/scripts"
)"

echo
echo "[3/3] Abrindo o scrcpy com logs (feche a janela ou pressione Ctrl+C para sair):"
if [ -n "$TARGET_SERIAL" ]; then
    scrcpy -s "$TARGET_SERIAL" --new-display="$DEX_RES" -Vinfo
else
    scrcpy --new-display="$DEX_RES" -Vinfo
fi
read -rp "Pressione Enter para sair..."
