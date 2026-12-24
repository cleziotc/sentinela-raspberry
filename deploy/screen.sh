#!/bin/bash
set -euo pipefail

# A GPU de renderização pode ser card0 mesmo com o HDMI em card1.
# Reavaliar a cada início do visualizador, inclusive após troca de kernel.
hdmi_card() {
  local path status card wanted=""
  if [[ $1 == /sys/class/drm && -r /etc/monitor-rf-hdmi/output ]]; then
    read -r wanted _ </etc/monitor-rf-hdmi/output
  fi
  for path in "$1"/card*-HDMI-A-*/status; do
    [[ -r $path ]] && read -r status <"$path" || continue
    [[ $status == connected ]] || continue
    card=${path%/*}
    card=${card##*/}
    [[ -z $wanted || $card == *-"$wanted" ]] || continue
    [[ $card =~ ^(card[0-9]+)-HDMI-A-[0-9]+$ ]] || continue
    printf '/dev/dri/%s\n' "${BASH_REMATCH[1]}"
    return 0
  done
  return 1
}

render_config() {
  local base=$1 card=$2
  sed '/^Section "ServerFlags"/a\    Option "AutoAddGPU" "false"' "$base" || return 1
  cat <<EOF

Section "Device"
    Identifier "SentinelaHDMI"
    Driver "modesetting"
    Option "kmsdev" "$card"
    Option "AccelMethod" "none"
EndSection

Section "Screen"
    Identifier "Painel"
    Device "SentinelaHDMI"
    DefaultDepth 24
EndSection
EOF
}

# Diagnóstico sem iniciar Xorg nem abrir outra sessão gráfica.
if [[ ${1:-} == --config ]]; then
  card=$(hdmi_card "${2:-/sys/class/drm}") || { echo 'HDMI sem monitor conectado' >&2; exit 1; }
  render_config "${3:-/etc/X11/monitor-rf.conf}" "$card"
  exit
fi

echo 'Aguardando conector HDMI ativo'
until card=$(hdmi_card /sys/class/drm) && [[ -c $card ]]; do sleep 2; done
echo "Controlador HDMI selecionado: $card"
render_config /etc/X11/monitor-rf.conf "$card" > /run/monitor-rf-x/xorg.conf

# Senha aleatória de sessão X. Somente o cliente HDMI tem cópia.
export XAUTHORITY=/run/monitor-rf-x/auth
install -d -m 0700 -o monitor-screen -g monitor-screen /run/monitor-rf-x/user
touch "$XAUTHORITY"
chmod 600 "$XAUTHORITY"
xauth -f "$XAUTHORITY" add :0 . "$(mcookie)"
chown root:monitor-screen "$XAUTHORITY"
chmod 640 "$XAUTHORITY"
exec /usr/bin/xinit /usr/bin/setpriv --reuid=monitor-screen --regid=monitor-screen --init-groups --no-new-privs \
 /usr/bin/env HOME=/run/monitor-rf-x/user XDG_RUNTIME_DIR=/run/monitor-rf-x/user WEBKIT_DISABLE_DMABUF_RENDERER=1 \
 /usr/bin/dbus-run-session /usr/bin/python3 -I /usr/local/lib/monitor-rf/hdmi_control.py view \
 -- /usr/lib/xorg/Xorg :0 vt1 -keeptty -nolisten tcp -nocursor -s 0 -dpms -auth "$XAUTHORITY" -config /run/monitor-rf-x/xorg.conf
