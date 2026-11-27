#!/usr/bin/env bash
# Cria o atalho "Galaxy Desktop Hub" no menu de aplicativos.
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS="$HOME/.local/share/applications"
mkdir -p "$APPS"

ICON_PATH="$DIR/assets/icon.png"
if [ ! -f "$ICON_PATH" ] && [ -f "$DIR/bin/scrcpy.png" ]; then
    ICON_PATH="$DIR/bin/scrcpy.png"
fi

cat > "$APPS/com.portable.GalaxyA55Hub.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Galaxy Desktop Hub
Comment=Central de Controle Portatil para Android / Samsung DeX
Exec=python3 "$DIR/scripts/galaxy_hub.py"
Path=$DIR
Icon=$ICON_PATH
Terminal=false
Categories=Utility;
StartupWMClass=com.portable.GalaxyA55Hub
DESK
chmod +x "$APPS/com.portable.GalaxyA55Hub.desktop"
echo "Atalho criado em $APPS/com.portable.GalaxyA55Hub.desktop"
