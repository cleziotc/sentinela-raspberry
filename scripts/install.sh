#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $EUID != 0 || $# != 1 || ! $1 =~ ^[A-Za-z0-9_.-]+$ ]]; then
  echo "Uso: sudo bash scripts/install.sh eth0" >&2
  exit 2
fi
[[ -d /sys/class/net/$1 && ! -d /sys/class/net/$1/wireless && $1 != lo ]] || { echo "Confira a interface Ethernet"; exit 1; }
if [[ -e /opt/monitor-rf/current || -e /etc/monitor-rf/monitor.env ]]; then
  echo 'Instalação existente. Use Atualizações e preserve seus ajustes.'; exit 1
fi
if [[ $(dpkg --print-architecture) != arm64 ]] || ! grep -aq '^Raspberry Pi 5 ' /proc/device-tree/model; then
  echo 'Este instalador requer um Raspberry Pi 5 com sistema de 64 bits.' >&2
  exit 1
fi
apt-get update
apt-get install -y --no-install-recommends python3 python3-numpy python3-scipy libmp3lame0 rtl-sdr librtlsdr0 libusb-1.0-0 usbutils udev iproute2 \
 openssl ca-certificates python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 xinit xauth xserver-xorg-core \
 x11-xserver-utils dbus-daemon fonts-dejavu-core util-linux
getent group plugdev >/dev/null || groupadd -r plugdev
for user in monitor-rf monitor-screen; do
  id "$user" >/dev/null 2>&1 || useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$user"
done
app=/opt/monitor-rf
etc=/etc/monitor-rf
data=/var/lib/monitor-rf
helpers=/usr/local/lib/monitor-rf
install -d -m 755 "$app/releases" "$helpers" /etc/X11
install -d -m 750 -g monitor-rf "$etc"
install -d -m 700 -o monitor-rf -g monitor-rf "$data"
version=$(cat VERSION)
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+(-alpha\.[0-9]+)?$ ]]
release="$app/releases/v$version"
install -d -m 755 "$release"
install -m 644 VERSION monitor.py usb_radio.py appliance.py painel.html admin.html presets.json "$release/"
python3 -I scripts/bundle.py "$release"
install -m 644 deploy/screen.{py,sh} scripts/updater.py "$helpers/"
install -m 644 deploy/monitor-rf*.{service,path} /etc/systemd/system/
install -m 644 deploy/xorg.conf /etc/X11/monitor-rf.conf
# Validar o controle de vídeo antes de marcar a instalação como concluída.
# Sem monitor conectado, o administrador poderá escolher a saída depois no painel.
bash scripts/install-hdmi.sh
if [[ ! -e "$data/local.json" ]]; then install -o monitor-rf -g monitor-rf -m 600 presets.json "$data/local.json"; fi
ipv4=$(ip -o -4 addr show dev "$1" scope global | awk 'NR==1 {split($4,b,"/");print b[1]}')
san=DNS:monitor-rf.local
[[ -z $ipv4 ]] || san="$san,IP:$ipv4"
openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj /CN=monitor-rf.local -addext "subjectAltName=$san" \
 -keyout "$etc/panel.key" -out "$etc/panel.crt" 2>/dev/null
chown root:monitor-rf "$etc/panel.key"
chmod 640 "$etc/panel.key"
umask 077
printf 'FM_ETH=%s\nFM_PASSWORD=%s\nFM_TELEGRAM=\nFM_TOKEN=\nFM_OWNER=\n' "$1" "$(openssl rand -hex 16)" >"$etc/monitor.env"
ln -s "$release" "$app/current"
install -m 644 deploy/74-sentinela.rules /etc/udev/rules.d/
udevadm control --reload-rules
udevadm trigger --action=change --subsystem-match=usb --attr-match=idVendor=0bda --attr-match=idProduct=2838
udevadm trigger --action=change --subsystem-match=usb --attr-match=idVendor=0bda --attr-match=idProduct=2832
systemctl enable --now monitor-rf.service monitor-rf-update.path
echo 'Painel HTTPS na porta 8443. Usuário fm. Leia FM_PASSWORD em /etc/monitor-rf/monitor.env via SSH.'
openssl x509 -in "$etc/panel.crt" -noout -fingerprint -sha256
echo 'No Pi OS Lite dedicado, ative a tela em Configurações → Saída HDMI.'
