#!/bin/bash
# Somente para um Linux dedicado com SSH já verificado pelo operador.
set -euo pipefail
[[ $EUID == 0 ]] || { echo 'Use sudo.'; exit 1; }
mask=(getty@tty{1..6}.service autovt@.service)
conf=/etc/systemd/logind.conf.d/90-monitor-rf.conf
state=/etc/monitor-rf/hdmi-masks
case "${1:-}" in
 enable)
   systemctl is-active --quiet monitor-rf.service
   if systemctl is-active --quiet display-manager.service || systemctl is-enabled --quiet display-manager.service; then
     echo 'Escolha uma instalação minimal sem gerenciador de login gráfico.'; exit 1
   fi
   [[ ! -e "$state" && ! -e "$conf" ]] || { echo 'Já configurado ou configuração existente.'; exit 1; }
   mkdir -p /etc/systemd/logind.conf.d
   printf '[Login]\nNAutoVTs=0\nReserveVT=0\n' >"$conf"
   touch "$state"
   for unit in "${mask[@]}"; do
     if [[ $(systemctl is-enabled "$unit" 2>/dev/null || true) != masked ]]; then
       systemctl mask "$unit"
       echo "$unit" >>"$state"
     fi
   done
   systemctl enable monitor-rf-hdmi.service
   ;;
 disable)
   test -f "$state"
   systemctl disable --now monitor-rf-hdmi.service
   while read -r unit; do systemctl unmask "$unit"; done <"$state"
   rm -f "$state" "$conf"
   ;;
 *) echo 'Uso: sudo bash scripts/hdmi.sh enable|disable'; exit 2;;
esac
echo 'Configuração gravada. Reinicie em uma janela de manutenção para aplicar.'
