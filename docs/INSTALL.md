# Installation

## Prerequisites

- Raspberry Pi OS Bookworm (Debian 12), `aarch64`
- Docker Engine and the Compose plugin
- Python 3.9+ (`python3 --version`)
- systemd
- `openssl`
- `ntfs-3g` (for `ntfsfix`, only if you want NTFS repair)

```bash
sudo apt-get update
sudo apt-get install -y python3 openssl ntfs-3g
docker compose version
```

## Install on the Pi

```bash
git clone https://github.com/NMNeto/rasphub.git
cd rasphub
sudo ./install.sh --with-updates
sudo rasphub-senha
```

The installer:

- creates `/opt/rasphub`, `/data/rasphub`, `/etc/rasphub` and `/var/lib/rasphub`;
- installs the portal assets in `/data/rasphub/web`;
- generates a random API token in `/etc/rasphub/token` (0600);
- creates an empty `/etc/rasphub/htpasswd` (0640, group 101 for nginx);
- renders `/etc/rasphub/nginx.conf` from the template;
- installs and starts `rasphub-painel.service`;
- installs and starts the `rasphub-portal` nginx container (host network);
- with `--with-updates`, installs the daily update timer.

At the end it prints the portal and panel URLs.

## Configure before installing

```bash
cp config/rasphub.example.json config/rasphub.json
cp config/services.example.json config/services.json
$EDITOR config/rasphub.json config/services.json
sudo ./install.sh --config config/rasphub.json --services config/services.json --with-updates
```

The installer only copies these files if the destination does not exist. To
change them after installation, edit `/etc/rasphub/config.json` and/or
`/data/rasphub/web/services.json` and re-run `sudo ./install.sh`. The installer
keeps the existing files, re-renders nginx and recreates the container.

## Port 80 and Pi-hole

If port 80 is already used (usually by Pi-hole), the installer refuses to
continue. Either:

- move Pi-hole's web UI to 8089 — see [PIHOLE.md](PIHOLE.md); or
- install RaspHub on another port:

  ```bash
  sudo ./install.sh --portal-port 8088
  ```

  Portal: `http://<host>:8088/` · Panel: `http://<host>:8088/painel/`

## Set the panel password

```bash
sudo rasphub-senha           # user "admin"
sudo rasphub-senha joao      # additional user
```

The password is hashed with SHA-512 crypt. No default password exists; until you
run this command the panel returns 401 for every request.

## Verify

```bash
# Portal (200)
curl -s -o /dev/null -w '%{http_code}\n' http://localhost/

# Panel (401 without credentials, 200 with)
curl -s -o /dev/null -w '%{http_code}\n' http://localhost/painel/

# Public reboot state
curl -s http://localhost/reboot-pending.json

# Services and logs
systemctl status rasphub-painel --no-pager
docker ps --filter name=rasphub-portal
docker logs --tail 50 rasphub-portal
```

## Upgrade

```bash
cd rasphub
git pull
sudo ./install.sh --with-updates
```

The installer preserves `/etc/rasphub/config.json`,
`/data/rasphub/web/services.json`, the token and the password file.

## Migrating from a previous portal installation

If an older container called `portal` is still listening on port 80:

1. Back up its files and compose stack.
2. Stop/remove it so port 80 is free:
   ```bash
   docker rm -f portal
   ```
3. Stop the old API service if it exists and binds port 8790:
   ```bash
   sudo systemctl disable --now rasp-painel.service 2>/dev/null || true
   ```
4. Copy your custom service list into `config/services.json` and run the
   installer.

RaspHub does not modify Pi-hole, Immich, Plex or other stacks.

## Uninstall

```bash
sudo ./uninstall.sh            # keep /etc/rasphub and /data/rasphub
sudo ./uninstall.sh --purge    # remove them too
```

## Troubleshooting

- `Port 80 is already in use`: see above.
- `Docker Compose plugin is required`: install `docker-compose-plugin`.
- Panel 502: `systemctl status rasphub-painel`; the API should listen on
  `127.0.0.1:8790`.
- Panel 401: run `sudo rasphub-senha`; check permissions on
  `/etc/rasphub/htpasswd`.
- Empty portal: check `/data/rasphub/web/services.json` is valid JSON and
  `/reboot-pending.json` is reachable.
