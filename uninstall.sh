#!/usr/bin/env bash
# RaspHub uninstaller.
#   sudo ./uninstall.sh          keep /etc/rasphub and /data/rasphub
#   sudo ./uninstall.sh --purge  remove config, web files and state too
set -euo pipefail

PURGE=0
[[ "${1:-}" == "--purge" ]] && PURGE=1

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run as root: sudo $0" >&2
  exit 1
fi

echo "[rasphub] stopping container"
docker compose -f /data/rasphub/compose.yaml down >/dev/null 2>&1 || true
docker rm -f rasphub-portal >/dev/null 2>&1 || true

echo "[rasphub] disabling services"
systemctl disable --now rasphub-painel.service >/dev/null 2>&1 || true
systemctl disable --now rasphub-auto-update.timer >/dev/null 2>&1 || true
rm -f /etc/systemd/system/rasphub-painel.service \
      /etc/systemd/system/rasphub-auto-update.service \
      /etc/systemd/system/rasphub-auto-update.timer
systemctl daemon-reload

echo "[rasphub] removing application and helpers"
rm -rf /opt/rasphub
rm -f /usr/local/sbin/rasphub-senha /usr/local/sbin/rasphub-auto-update

if [[ "$PURGE" -eq 1 ]]; then
  echo "[rasphub] purging configuration and data"
  rm -rf /etc/rasphub /data/rasphub /var/lib/rasphub
  rm -f /etc/logrotate.d/rasphub-auto-update /var/log/rasphub-auto-update.log
  echo "[rasphub] purged."
else
  echo "[rasphub] kept /etc/rasphub and /data/rasphub (use --purge to remove)."
fi

echo "[rasphub] uninstalled."
