# RaspHub

<p align="center">
  <img src="web/icon-192.png" width="112" alt="RaspHub icon">
</p>

A lightweight **home-server portal and admin panel** for a Raspberry Pi.
It gives you one page with links to every service running on the machine, plus a
password-protected panel for day-to-day host administration:

- live CPU, RAM, temperature and uptime gauges (with uptime animation);
- network receive/transmit rates;
- disk usage, disk reconnection and NTFS dirty-flag repair;
- top CPU processes with a kill button;
- server reboot with a typed confirmation;
- a red "reboot pending" state on the portal when the host needs a restart;
- optional daily full system update with automatic reboot **disabled** by default.

It is designed for a LAN-only Raspberry Pi (Pi-hole, Plex, Immich, *arr apps,
Portainer, Samba, CUPS, etc.), not for exposure to the internet.

License: MIT · Platform: Raspberry Pi OS / Debian 12 aarch64 · Docker + systemd

---

## Features

| Area | What it does |
|---|---|
| Portal | Configurable service cards from `services.json`, search filter, PWA icons/manifest |
| Panel | Basic-auth protected UI at `/painel/` |
| System | CPU, RAM, temperature, uptime rings; network RX/TX rates and totals |
| Disks | Usage for configured mounts; remount/start systemd mount units; `ntfsfix -d` repair |
| Processes | Top 8 by CPU, with SIGTERM button and protected-process list |
| Power | Reboot with a typed `REINICIAR` confirmation |
| Reboot state | `/reboot-pending.json` (public, read-only) turns the Portal card red |
| Updates | Optional systemd timer: daily `apt full-upgrade`, no automatic reboot |
| Security | API bound to `127.0.0.1`, token between nginx and API, no secrets in the repo |

---

## Architecture

```
Browser (LAN)
   │
   ▼
nginx:alpine container, host network, port 80
   ├── /                 → static portal (web/)
   ├── /painel/          → static admin UI (basic auth)
   ├── /painel/api/      → proxy → 127.0.0.1:8790 (basic auth + token)
   ├── /reboot-pending.json → proxy → 127.0.0.1:8790 (public, state only)
   └── /admin, /api      → optional Pi-hole proxy (127.0.0.1:8089)
                              │
                              ▼
                    rasphub-painel.service
                    Python 3 API (root, loopback only)
                    allowlisted host actions
```

The API is root because it needs to reboot, mount/unmount disks and signal
processes. It is **not** reachable from the LAN: nginx is the only exposed
service, and the API additionally requires a random token injected by nginx.

---

## Requirements

- Raspberry Pi OS Bookworm / Debian 12, `aarch64`
- Docker Engine + Compose plugin
- Python 3.9+ (3.11 recommended)
- systemd
- `openssl`, `ntfsfix` (package `ntfs-3g`) if you want NTFS repair
- Port 80 free, or a different port via `--portal-port`

---

## Quick start

On the Raspberry Pi:

```bash
git clone https://github.com/NMNeto/rasphub.git
cd rasphub

# Optional: review the sample configuration first
cp config/rasphub.example.json config/rasphub.json
cp config/services.example.json config/services.json
$EDITOR config/rasphub.json config/services.json

sudo ./install.sh --config config/rasphub.json --services config/services.json --with-updates
sudo rasphub-senha
```

Then open:

- Portal: `http://<pi-hostname>.local/`
- Panel: `http://<pi-hostname>.local/painel/`

If you do not copy the samples, the installer uses the `*.example.json` files
and installs them as `/etc/rasphub/config.json` and
`/data/rasphub/web/services.json`.

### From another computer

```bash
git clone https://github.com/NMNeto/rasphub.git
scp -r rasphub pi@rasp.local:/tmp/rasphub
ssh pi@rasp.local 'cd /tmp/rasphub && sudo ./install.sh --with-updates'
```

### Re-running the installer

The installer is idempotent. It keeps existing
`/etc/rasphub/config.json`, `/data/rasphub/web/services.json`, the API token and
the password file. It re-renders nginx and recreates the portal container.

```bash
sudo ./install.sh             # apply config/nginx changes
```

---

## Configuration

Two JSON files drive the installation.

### `config/rasphub.example.json`

Installed as `/etc/rasphub/config.json`.

```json
{
  "portal": { "port": 80 },
  "pihole": { "enabled": true, "web_port": 8089 },
  "disks": [
    { "mount": "/", "label": "Sistema", "repair": false },
    { "mount": "/mnt/usb1", "label": "Fotos", "unit": "mnt-usb1.mount", "repair": true },
    { "mount": "/mnt/usb2", "label": "Moviez", "unit": "mnt-usb2.mount", "repair": true }
  ],
  "panel": {
    "protected_processes": [
      "systemd", "sshd", "dockerd", "containerd", "dbus-daemon", "pihole-FTL"
    ]
  }
}
```

| Key | Meaning |
|---|---|
| `portal.port` | nginx listen port (overridden by `--portal-port`) |
| `pihole.enabled` | Add `/admin` and `/api` proxies to Pi-hole |
| `pihole.web_port` | Host port where Pi-hole's web UI listens (default 8089) |
| `disks[].mount` | Mountpoint shown in the panel |
| `disks[].label` | Display name |
| `disks[].unit` | systemd mount unit used by "Reconnect disks" |
| `disks[].repair` | Show the "Corrigir NTFS" button for this disk |
| `panel.protected_processes` | Process names the kill button refuses to terminate |

After editing, re-run `sudo ./install.sh` (it keeps the file and re-renders
nginx). The API reads the config on start; `systemctl restart rasphub-painel`
is enough for disk/protected-process changes.

### `config/services.example.json`

Installed as `/data/rasphub/web/services.json`.

```json
{
  "title": "RaspHub",
  "subtitle": "Home server",
  "footer": "Portal served by nginx · LAN only",
  "groups": [
    {
      "name": "Administration",
      "items": [
        {
          "id": "painel",
          "name": "Panel",
          "desc": "Restricted area · /painel",
          "url": "/painel/",
          "icon": "🔐",
          "color": "#8b5cf6",
          "primary": true,
          "internal": true
        },
        {
          "name": "Portainer",
          "desc": "Manage Docker · :9443",
          "url": "https://{host}:9443/",
          "icon": "🐳",
          "color": "#13bef9"
        }
      ]
    }
  ]
}
```

- `{host}` is replaced by the hostname used to open the portal (mDNS name or IP).
- `internal: true` keeps the link in the same tab (used by `/painel/`).
- `id: "painel"` is what allows the portal to turn the Panel card red when a
  reboot is pending.
- The file is public and read by the browser; do not put secrets in it.

To apply service changes, edit
`/data/rasphub/web/services.json` and reload the page. No container restart is
needed.

---

## Pi-hole on port 80

If Pi-hole occupies port 80, nginx cannot start. The installer detects this and
stops with instructions. Two options:

1. Move Pi-hole's web UI to port 8089 (recommended; the sample config expects
   this). See [docs/PIHOLE.md](docs/PIHOLE.md).
2. Run RaspHub on another port:
   ```bash
   sudo ./install.sh --portal-port 8088
   ```
   Then the portal is `http://<host>:8088/` and the panel
   `http://<host>:8088/painel/`.

With `pihole.enabled: true`, the portal also proxies `/admin` and `/api` to
Pi-hole, so `http://<host>/admin` works on port 80. The sample services file
links directly to `:8089/admin`, which works independently of the proxy.

---

## Panel

`/painel/` is protected by nginx basic auth. Set or change users with:

```bash
sudo rasphub-senha            # user "admin"
sudo rasphub-senha joao       # another user
sudo rasphub-senha admin      # replace admin's password
```

The password file is `/etc/rasphub/htpasswd` (SHA-512 crypt, 0640 root:101).

### Disk repair behavior

- **Reconnect disks**: remounts active units without unmounting; starts units
  that are inactive. If an unmounted NTFS volume fails to start, it runs
  `ntfsfix -d` and retries automatically.
- **Corrigir NTFS** (per disk): stops the Docker containers that have mounts
  under that mountpoint, unmounts the disk, runs `ntfsfix -d`, remounts it and
  starts the containers again. This can interrupt playback or transfers.
  `ntfsfix` clears the dirty flag; it is **not** a replacement for a full
  `chkdsk` on Windows.

### Reboot

The top "Ações rápidas" block contains **Reiniciar servidor**, with a
confirmation modal that requires typing `REINICIAR`. When a reboot is pending,
the block shows a red badge and the button pulses.

---

## Updates (optional)

`--with-updates` installs:

- `rasphub-auto-update.service` + `.timer`: daily `apt update` and
  `full-upgrade` at 01:00;
- `autoremove` and `autoclean`;
- reboot detection via `/run/reboot-required` and kernel comparison;
- **no automatic reboot** by default. It writes
  `/var/lib/rasphub/reboot-pending` and logs
  `REBOOT PENDING: ...` to `/var/log/rasphub-auto-update.log`.

When a reboot is pending, the portal's Panel card turns red and the panel shows
the badge/button. Reboot from the panel or with `sudo shutdown -r now`.

To enable automatic reboot (not recommended on headless Pis with USB disks),
edit `/etc/systemd/system/rasphub-auto-update.service` and set
`Environment=RASPHUB_AUTO_REBOOT=1`, then `sudo systemctl daemon-reload`.

---

## Security

- **LAN only.** Do not publish ports 80, 9443 or the panel to the internet
  without a VPN and TLS.
- Basic auth over plain HTTP protects the panel only on the local network. For
  remote access, put RaspHub behind a VPN or a TLS reverse proxy.
- The API listens on `127.0.0.1:8790`; only nginx can reach it. nginx adds a
  random `X-Painel-Token` header, and the API also requires an `X-Painel: 1`
  header on POSTs (CSRF protection).
- The API runs as root because reboot/mount/kill require it. Treat panel
  credentials as root credentials.
- No password, hash, token or SSH key is committed to this repository. The
  token is generated at install; the password is set interactively.
- The public `/reboot-pending.json` exposes only the pending flag, reasons and
  kernel versions.

See [docs/SECURITY.md](docs/SECURITY.md).

---

## Troubleshooting

| Symptom | Check |
|---|---|
| `Port 80 is already in use` | Move Pi-hole web to 8089 (docs/PIHOLE.md) or use `--portal-port` |
| Portal 404 / empty list | `/data/rasphub/web/services.json` exists and is valid JSON |
| Panel returns 401 | Run `sudo rasphub-senha`; check `/etc/rasphub/htpasswd` |
| Panel 502 | `systemctl status rasphub-painel`; check `/etc/rasphub/token` |
| `docker compose` error | Install the Compose plugin; check `docker ps` |
| Immich link down | The Immich stack is external to RaspHub; check its containers |
| Reboot not detected | `cat /run/reboot-required` and compare `uname -r` with `/boot/vmlinuz-*` |

Logs:

```bash
journalctl -u rasphub-painel -f
docker logs -f rasphub-portal
sudo tail -f /var/log/rasphub-auto-update.log
```

---

## Uninstall

```bash
sudo ./uninstall.sh          # keeps /etc/rasphub and /data/rasphub
sudo ./uninstall.sh --purge  # removes config, web files and state
```

This stops/removes the `rasphub-portal` container and the systemd units. It does
not touch Pi-hole, Immich, Plex or any other stack.

---

## Repository layout

```
rasphub/
├── install.sh / uninstall.sh
├── config/            sample configuration
├── web/               portal, panel, icons, manifests, nginx template
├── api/painel.py      root API (loopback + token)
├── scripts/           password, update, nginx renderer
├── systemd/           panel + update units
├── docker/compose.yaml
└── docs/              install, config, security, Pi-hole, agent prompt
```

---

## Agent prompt

A ready-to-paste prompt for an AI agent (clone → copy to the Pi → install →
verify) is in [docs/AGENT_PROMPT.md](docs/AGENT_PROMPT.md).

---

## License

MIT © 2026 NMNeto
