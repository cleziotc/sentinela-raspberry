#!/bin/bash
# Instala somente o controle do visualizador. Não reinicia a recepção de RF.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 ]] || { echo 'Use sudo bash scripts/install-hdmi.sh'; exit 1; }
helpers=/usr/local/lib/monitor-rf
test -f /etc/systemd/system/monitor-rf-hdmi.service
test -f "$helpers/screen.py"
test -x /usr/bin/xrandr || { echo 'Instale x11-xserver-utils antes de continuar.'; exit 1; }
getent group monitor-rf >/dev/null
install -d -m 0755 -o root -g root /etc/monitor-rf-hdmi
install -m 0644 deploy/hdmi_control.py deploy/screen.sh "$helpers/"
install -m 0644 deploy/sentinela-hdmi.socket deploy/sentinela-hdmi@.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now sentinela-hdmi.socket
echo 'Controle disponível em Configurações → Saída HDMI. Escolha o monitor e aplique.'
