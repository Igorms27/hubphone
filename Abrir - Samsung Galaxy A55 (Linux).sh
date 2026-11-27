#!/usr/bin/env bash
# Abre a Central de Controle do Galaxy Desktop Hub no Linux.
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

MISSING=()
GTK_MISSING=0
command -v scrcpy >/dev/null 2>&1 || MISSING+=("scrcpy")
command -v adb >/dev/null 2>&1 || MISSING+=("adb")
if ! python3 -c "import gi; gi.require_version('Gtk', '4.0'); from gi.repository import Gtk" >/dev/null 2>&1; then
    MISSING+=("GTK4/PyGObject")
    GTK_MISSING=1
fi

if [ "${#MISSING[@]}" -gt 0 ]; then
    python3 -c "import sys; sys.path.insert(0, sys.argv[1]); import adb_core; print(adb_core.get_linux_install_help(sys.argv[2:]))" "$DIR/scripts" "${MISSING[@]}"
    if [ "$GTK_MISSING" -eq 1 ]; then
        exit 1
    fi
fi

exec python3 "$DIR/scripts/galaxy_hub.py" "$@"
