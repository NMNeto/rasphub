# Configuration

RaspHub uses two JSON files. Both are validated by the installer and can be
edited without touching Python or HTML (except HTML/CSS customization).

## Host configuration

Installed at `/etc/rasphub/config.json`; template at
`config/rasphub.example.json`.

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
      "systemd", "systemd-journald", "systemd-logind", "systemd-udevd",
      "sshd", "dockerd", "containerd", "containerd-shim", "dbus-daemon",
      "pihole-FTL"
    ]
  }
}
```

### `portal.port`

Listen port for nginx. `--portal-port` on the installer overrides it. If you
change it, re-run the installer so nginx.conf is rendered again.

### `pihole`

- `enabled: true` adds `/admin` and `/api` proxies to
  `http://127.0.0.1:<web_port>`.
- `web_port` must be where Pi-hole's web UI is published on the host (normally
  8089 after following `docs/PIHOLE.md`).
- Set `enabled: false` if you do not run Pi-hole or do not want the proxy. The
  `services.json` card can still link directly to
  `http://{host}:8089/admin`.

### `disks`

One entry per filesystem shown in the panel.

| Field | Required | Meaning |
|---|---|---|
| `mount` | yes | Mountpoint, e.g. `/mnt/usb1` |
| `label` | no | Display name (defaults to the mountpoint) |
| `unit` | no | systemd mount unit for reconnect/repair, e.g. `mnt-usb1.mount` |
| `repair` | no | Show the NTFS repair button and include the disk in reconnect |

Notes:

- Include `/` with `repair: false` to show root usage.
- Reconnect only iterates entries with a `unit`.
- NTFS repair is only offered for entries with `repair: true`.
- `ntfsfix` needs the filesystem unmounted. The repair action stops containers
  whose mounts are under the mountpoint, unmounts, repairs, remounts and starts
  the containers again.

### `panel.protected_processes`

Process names (`comm`, max 15 chars) that the kill button refuses to signal.
PID 1 and the API process are always protected. Add `sshd`, `dockerd`,
`pihole-FTL`, etc. A user with panel access can still kill any other process,
so treat panel credentials as root credentials.

## Services configuration

Installed at `/data/rasphub/web/services.json`; template at
`config/services.example.json`. It is public (the browser fetches it).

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
        }
      ]
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `title` | Page title and header |
| `subtitle` | Header subtitle |
| `footer` | Footer text |
| `groups[].name` | Section heading |
| `items[].name` | Card title |
| `items[].desc` | Card subtitle and search text |
| `items[].url` | Link; `{host}` is replaced by the browser hostname |
| `items[].icon` | Emoji or short text placed in the icon square |
| `items[].color` | Accent color (CSS color) |
| `items[].primary` | Highlighted card style |
| `items[].internal` | Open in the same tab (for `/painel/`) |
| `items[].id` | Use `painel` on the panel card so it can turn red when a reboot is pending |

The browser replaces every `{host}` with `location.hostname`, so the same file
works through `rasp.local` or `192.168.1.50`. Example:

```json
{ "name": "Portainer", "desc": "Docker · :9443", "url": "https://{host}:9443/" }
```

Disks and services are independent: the portal can link to any URL; the panel
only manages the mounts listed in `config.json`.

## Applying changes

- **Services**: edit `/data/rasphub/web/services.json` and reload the page.
- **Host config**: edit `/etc/rasphub/config.json` and either
  `sudo systemctl restart rasphub-painel` (disks/protected processes only) or
  `sudo ./install.sh` (also re-renders nginx for `portal.port`/`pihole`).
- **Passwords**: `sudo rasphub-senha [user]`.

## Reboot-pending state

The API computes the state from:

- `/run/reboot-required` (created by package updates); and
- the newest `/boot/vmlinuz-*` version compared with `uname -r`.

It is exposed publicly at `/reboot-pending.json`:

```json
{ "pending": true, "reasons": ["kernel"], "running_kernel": "6.1.21", "newest_kernel": "6.6.31" }
```

The portal polls it every 60 seconds and turns the Panel card red. The panel
shows a badge and pulses the reboot button. The daily update script also writes
`/var/lib/rasphub/reboot-pending`, which the API removes when the state clears.
