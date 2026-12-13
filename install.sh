#!/usr/bin/env bash
# RaspHub installer. Run from the repository root:
#   sudo ./install.sh [--portal-port 80] [--with-updates] [--dry-run]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR=/opt/rasphub
DATA_DIR=/data/rasphub
WEB_DIR="$DATA_DIR/web"
CONF_DIR=/etc/rasphub
STATE_DIR=/var/lib/rasphub
PORTAL_PORT=80
CONFIG_SRC="$SCRIPT_DIR/config/rasphub.example.json"
SERVICES_SRC="$SCRIPT_DIR/config/services.example.json"
WITH_UPDATES=0
DRY_RUN=0

usage() {
  cat <<'EOF'
Usage: sudo ./install.sh [options]

  --portal-port N   Port for the portal (default: 80)
  --config PATH     Config JSON to install if absent (default: config/rasphub.example.json)
  --services PATH   Services JSON to install if absent (default: config/services.example.json)
  --with-updates    Install the optional daily update timer (reboot stays disabled)
  --dry-run         Show actions without changing anything
  -h, --help        Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --portal-port) PORTAL_PORT="${2:?missing value}"; shift 2 ;;
    --config) CONFIG_SRC="${2:?missing value}"; shift 2 ;;
    --services) SERVICES_SRC="${2:?missing value}"; shift 2 ;;
    --with-updates) WITH_UPDATES=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage; exit 2 ;;
  esac
done

if [[ ! "$PORTAL_PORT" =~ ^[0-9]+$ ]] || (( PORTAL_PORT < 1 || PORTAL_PORT > 65535 )); then
  echo "Invalid port: $PORTAL_PORT" >&2
  exit 2
fi

if [[ "$DRY_RUN" -eq 0 && "$(id -u)" -ne 0 ]]; then
  echo "Run as root: sudo $0" >&2
  exit 1
fi

for cmd in docker python3 openssl systemctl; do
  command -v "$cmd" >/dev/null 2>&1 || { echo "Missing dependency: $cmd" >&2; exit 1; }
done
docker compose version >/dev/null 2>&1 || { echo "Docker Compose plugin is required." >&2; exit 1; }
docker info >/dev/null 2>&1 || { echo "Docker daemon is not reachable." >&2; exit 1; }

[[ -f "$CONFIG_SRC" ]] || { echo "Config not found: $CONFIG_SRC" >&2; exit 1; }
[[ -f "$SERVICES_SRC" ]] || { echo "Services file not found: $SERVICES_SRC" >&2; exit 1; }
python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$CONFIG_SRC"
python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$SERVICES_SRC"

say() { echo "[rasphub] $*"; }
run() { if [[ "$DRY_RUN" -eq 1 ]]; then say "[dry-run] $*"; else "$@"; fi; }
make_dir() { run install -d -m 755 "$1"; }
put_file() { # src dst mode
  if [[ "$DRY_RUN" -eq 1 ]]; then
    say "[dry-run] install -m $3 $1 $2"
  else
    install -D -m "$3" "$1" "$2"
  fi
}

# Port check (allow a previous rasphub-portal)
if command -v ss >/dev/null 2>&1 && ss -ltnH "sport = :$PORTAL_PORT" 2>/dev/null | grep -q .; then
  if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'rasphub-portal'; then
    say "Port $PORTAL_PORT is held by rasphub-portal (will be recreated)."
  elif [[ "$DRY_RUN" -eq 1 ]]; then
    say "WARNING: port $PORTAL_PORT is already in use."
  else
    cat >&2 <<EOF
Port $PORTAL_PORT is already in use.
Move Pi-hole's web UI to another port (see docs/PIHOLE.md) or use --portal-port.
EOF
    exit 1
  fi
fi

say "Creating directories"
for d in "$APP_DIR" "$DATA_DIR" "$WEB_DIR" "$CONF_DIR" "$STATE_DIR"; do
  make_dir "$d"
done

say "Installing web assets"
put_file "$SCRIPT_DIR/web/index.html" "$WEB_DIR/index.html" 644
if [[ "$DRY_RUN" -eq 1 ]]; then
  say "[dry-run] copy web/painel/"
else
  install -d -m 755 "$WEB_DIR/painel"
  cp -a "$SCRIPT_DIR/web/painel/." "$WEB_DIR/painel/"
fi
for f in icon-192.png icon-512.png apple-touch-icon.png favicon-32.png favicon-16.png favicon.ico manifest.json manifest-painel.json; do
  put_file "$SCRIPT_DIR/web/$f" "$WEB_DIR/$f" 644
done

say "Installing configuration"
if [[ -f "$CONF_DIR/config.json" ]]; then
  say "Keeping existing $CONF_DIR/config.json"
else
  put_file "$CONFIG_SRC" "$CONF_DIR/config.json" 644
fi
if [[ -f "$WEB_DIR/services.json" ]]; then
  say "Keeping existing $WEB_DIR/services.json"
else
  put_file "$SERVICES_SRC" "$WEB_DIR/services.json" 644
fi

say "Generating API token"
if [[ -s "$CONF_DIR/token" ]]; then
  say "Keeping existing token"
elif [[ "$DRY_RUN" -eq 1 ]]; then
  say "[dry-run] generate random token"
else
  umask 077
  openssl rand -hex 32 > "$CONF_DIR/token"
  chmod 600 "$CONF_DIR/token"
  umask 022
fi

say "Preparing panel password file"
if [[ -f "$CONF_DIR/htpasswd" ]]; then
  say "Keeping existing htpasswd"
elif [[ "$DRY_RUN" -eq 1 ]]; then
  say "[dry-run] create empty htpasswd"
else
  install -m 640 /dev/null "$CONF_DIR/htpasswd"
  chown root:101 "$CONF_DIR/htpasswd" 2>/dev/null || true
fi

say "Installing backend and helpers"
put_file "$SCRIPT_DIR/api/painel.py" "$APP_DIR/painel.py" 755
put_file "$SCRIPT_DIR/scripts/render-nginx.py" "$APP_DIR/render-nginx.py" 755
put_file "$SCRIPT_DIR/scripts/rasphub-senha" /usr/local/sbin/rasphub-senha 755

say "Rendering nginx configuration"
if [[ "$DRY_RUN" -eq 1 ]]; then
  say "[dry-run] render $CONF_DIR/nginx.conf"
else
  python3 "$APP_DIR/render-nginx.py" \
    "$CONF_DIR/config.json" \
    "$SCRIPT_DIR/web/nginx.conf.template" \
    "$CONF_DIR/token" \
    "$CONF_DIR/nginx.conf" \
    "$PORTAL_PORT"
fi

say "Installing systemd units"
put_file "$SCRIPT_DIR/systemd/rasphub-painel.service" /etc/systemd/system/rasphub-painel.service 644

if [[ "$WITH_UPDATES" -eq 1 ]]; then
  put_file "$SCRIPT_DIR/scripts/rasphub-auto-update" /usr/local/sbin/rasphub-auto-update 755
  put_file "$SCRIPT_DIR/systemd/rasphub-auto-update.service" /etc/systemd/system/rasphub-auto-update.service 644
  put_file "$SCRIPT_DIR/systemd/rasphub-auto-update.timer" /etc/systemd/system/rasphub-auto-update.timer 644
  put_file "$SCRIPT_DIR/systemd/rasphub-auto-update.logrotate" /etc/logrotate.d/rasphub-auto-update 644
  if [[ "$DRY_RUN" -eq 0 ]]; then
    touch /var/log/rasphub-auto-update.log
    chown root:adm /var/log/rasphub-auto-update.log 2>/dev/null || true
    chmod 640 /var/log/rasphub-auto-update.log
  fi
fi

say "Installing compose file"
put_file "$SCRIPT_DIR/docker/compose.yaml" "$DATA_DIR/compose.yaml" 644

if [[ "$DRY_RUN" -eq 1 ]]; then
  say "[dry-run] systemctl daemon-reload"
  say "[dry-run] systemctl enable/restart rasphub-painel.service"
  [[ "$WITH_UPDATES" -eq 1 ]] && say "[dry-run] systemctl enable --now rasphub-auto-update.timer"
  say "[dry-run] docker compose up -d"
  say "[dry-run] nginx -t && nginx -s reload"
  say "Dry run complete."
  exit 0
fi

chown root:101 "$CONF_DIR/htpasswd" 2>/dev/null || true
chmod 640 "$CONF_DIR/htpasswd"

systemctl daemon-reload
systemctl enable rasphub-painel.service
systemctl restart rasphub-painel.service
if [[ "$WITH_UPDATES" -eq 1 ]]; then
  systemctl enable --now rasphub-auto-update.timer
  systemctl restart rasphub-auto-update.timer
fi

say "Starting portal container"
docker compose -f "$DATA_DIR/compose.yaml" up -d
sleep 2
docker exec rasphub-portal nginx -t
docker exec rasphub-portal nginx -s reload

if [[ "$PORTAL_PORT" -eq 80 ]]; then
  BASE="http://$(hostname).local"
else
  BASE="http://$(hostname).local:$PORTAL_PORT"
fi

cat <<EOF

RaspHub installed.

  Portal: $BASE/
  Panel:  $BASE/painel/

Next step: set the panel password with
  sudo rasphub-senha

Then open the panel and log in. The API listens only on 127.0.0.1.
EOF
