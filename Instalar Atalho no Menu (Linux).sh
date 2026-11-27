#!/usr/bin/env bash
# Cria o atalho "HubPhone" no menu de aplicativos do Linux.
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS="$HOME/.local/share/applications"
mkdir -p "$APPS"

ICON_PATH="$DIR/assets/icon.png"
if [ ! -f "$ICON_PATH" ] && [ -f "$DIR/bin/scrcpy.png" ]; then
    ICON_PATH="$DIR/bin/scrcpy.png"
fi

rm -f "$APPS/com.portable.GalaxyA55Hub.desktop"

cat > "$APPS/com.portable.HubPhone.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=HubPhone
Comment=Central de Controle Portatil para Android e Samsung DeX
Exec=python3 "$DIR/scripts/galaxy_hub.py"
Path=$DIR
Icon=$ICON_PATH
Terminal=false
Categories=Utility;
StartupWMClass=com.portable.HubPhone
DESK
chmod +x "$APPS/com.portable.HubPhone.desktop"
echo "Atalho criado em $APPS/com.portable.HubPhone.desktop"
