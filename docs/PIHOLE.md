# Pi-hole on port 80

Pi-hole's web UI normally publishes port 80. RaspHub's portal also wants port
80, so one of them must move. RaspHub never edits your Pi-hole stack
automatically.

The sample configuration assumes Pi-hole's web UI is on **8089** and enables
the optional `/admin` and `/api` proxy.

## 0. Check what is using port 80

```bash
sudo ss -ltnp 'sport = :80'
docker port pihole 80/tcp
```

If `docker port pihole 80/tcp` prints `0.0.0.0:8089`, it is already moved and
you can skip to step 3.

## 1. Back up the stack

If you manage Pi-hole in Portainer:

- Portainer → **Stacks** → `pihole` → **Editor**
- Copy the current compose file somewhere safe (or download it).

If you manage it with `docker compose`, find the file:

```bash
docker inspect pihole \
  --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}'
```

If that path is inside Portainer (`/data/compose/...`), the host copy is under:

```bash
sudo ls /var/lib/docker/volumes/portainer_data/_data/compose/
```

Back it up:

```bash
sudo cp -a <path>/docker-compose.yml <path>/docker-compose.yml.bak.$(date +%F)
```

## 2. Change only the host web port

In the Pi-hole service:

```yaml
ports:
  - "53:53/tcp"
  - "53:53/udp"
  - "8089:80/tcp"     # was "80:80/tcp"
  - "443:443/tcp"     # keep if you use Pi-hole HTTPS
```

Do **not** change the DNS ports (53), the container port (80, after the colon)
or the `443` mapping.

Apply:

- Portainer: **Update the stack** (recreate).
- CLI:
  ```bash
  cd <directory-with-compose>
  sudo docker compose -p pihole up -d
  ```

## 3. Verify

```bash
docker port pihole 80/tcp
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8089/admin/
```

Expected: `0.0.0.0:8089` and `302` (redirect to the login page).

## 4. Point RaspHub at it

In `/etc/rasphub/config.json`:

```json
"pihole": { "enabled": true, "web_port": 8089 }
```

Then re-render nginx and recreate the portal:

```bash
sudo ./install.sh
```

The portal now proxies:

- `http://<host>/admin` → Pi-hole UI
- `http://<host>/api` → Pi-hole API

The `services.json` sample links directly to
`http://{host}:8089/admin`, which works even if the proxy is disabled.

## If you do not want to move Pi-hole

Run RaspHub on another port:

```bash
sudo ./install.sh --portal-port 8088
```

Then:

- portal: `http://<host>:8088/`
- panel: `http://<host>:8088/painel/`
- Pi-hole stays on `http://<host>/admin`

Set `pihole.enabled` to `false` so nginx does not add a proxy that points at a
non-existent `8089`.

## Notes

- DNS on port 53 is not touched by any of this.
- Pi-hole v6 serves its web UI from FTL inside the container; the host port
  mapping is the only change needed.
- Do not expose Pi-hole's web UI or DNS to the internet.
- If you use Pi-hole HTTPS on 443, keep that mapping; RaspHub's portal is HTTP
  on 80 (or `--portal-port`).
