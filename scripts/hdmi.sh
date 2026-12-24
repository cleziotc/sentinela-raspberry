#!/bin/bash
# Para o Raspberry Pi OS Lite dedicado. Execute pelo SSH, pois o HDMI usa tty1.
set -euo pipefail
[[ $EUID == 0 ]] || { echo 'Use sudo.'; exit 1; }
case "${1:-}" in
 enable)
   systemctl is-active --quiet monitor-rf.service
   if systemctl is-active --quiet display-manager.service || systemctl is-enabled --quiet display-manager.service; then
     echo 'Use uma instalação Lite sem gerenciador de login gráfico.' >&2
     exit 1
   fi
   systemctl enable --now monitor-rf-hdmi.service
   echo 'Confira a tela em Configurações → Saída HDMI.'
   ;;
 disable)
   systemctl disable --now monitor-rf-hdmi.service
   # Desfaça apenas as máscaras registradas pelo script antigo da v0.1.0.
   state=/etc/monitor-rf/hdmi-masks
   if [[ -f "$state" ]]; then
     while read -r unit; do
       case "$unit" in
          getty@tty[1-6].service|autovt@.service) systemctl unmask "$unit";;
       esac
     done <"$state"
     rm -f "$state" /etc/systemd/logind.conf.d/90-monitor-rf.conf
     echo 'Configuração antiga removida. Reinicie em manutenção para restaurar os consoles.'
   fi
   ;;
 *) echo 'Uso: sudo bash scripts/hdmi.sh enable|disable'; exit 2;;
esac
