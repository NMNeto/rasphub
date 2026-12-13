# Security

RaspHub is a **LAN administration tool**. Read this before exposing it.

## Threat model

- The panel can reboot the host, mount/unmount disks, run `ntfsfix`, kill
  processes and restart containers. Anyone with the panel password has
  effectively root-level control.
- The API runs as root. It is bound to `127.0.0.1:8790` and is only reachable
  through the nginx container.
- nginx is the only service listening on the LAN (port 80 by default).
- The portal and `/reboot-pending.json` are public on the LAN; they contain no
  secrets and perform no privileged actions.

## Layers

1. **Network**: bind the panel to the LAN only. Prefer a VPN for remote access.
2. **Basic auth**: nginx protects `/painel/` and `/painel/api/`.
   Users are stored in `/etc/rasphub/htpasswd` (SHA-512 crypt, 0640).
3. **API token**: nginx injects `X-Painel-Token`; the API rejects requests
   without it. The token is generated at install time and is readable only by
   root.
4. **CSRF**: POSTs must include `X-Painel: 1`, a custom header that cannot be
   sent by a simple cross-site form.
5. **Allowlist**: the API exposes only specific actions; it does not run
   arbitrary commands.
6. **Protected processes**: PID 1, the API itself and configured names
   (`sshd`, `dockerd`, `pihole-FTL`, ...) cannot be killed.

## What is NOT protected

- **HTTP is not encrypted.** Basic auth credentials are base64-encoded on the
  wire. On a shared or untrusted LAN, use a VPN or a TLS reverse proxy in front
  of RaspHub.
- The public portal reveals the service list and the hostname. Do not put
  secrets in `services.json`.
- The panel's process list exposes command lines to authenticated users.
- `ntfsfix` is not a full filesystem check. Repairing a disk can interrupt
  media containers and can cause data loss on a corrupt NTFS volume. Use
  `chkdsk` on Windows for a real repair.
- A reboot pending indicator is advisory; it does not block the update timer.

## Recommendations

- Keep the Pi behind the router/NAT; never port-forward RaspHub, Portainer,
  Pi-hole or Samba.
- Use a strong, unique panel password; one user per person.
- For remote access, use WireGuard/Tailscale; alternatively terminate TLS in a
  reverse proxy on another host.
- Restrict SSH keys and keep the Pi updated.
- Back up `/etc/rasphub` (users/token/config) and your media/DB volumes.
- Review `/var/log/rasphub-auto-update.log` periodically.
- Do not enable `RASPHUB_AUTO_REBOOT=1` on a headless Pi unless you have a way
  to power-cycle it remotely; a failed boot can leave the host offline.

## Secrets checklist

The repository must never contain:

- `htpasswd` or plaintext passwords;
- the API token (`/etc/rasphub/token`);
- SSH private keys;
- `.env` files with credentials;
- personal service tokens (Plex, Immich, etc.).

`.gitignore` excludes runtime configuration. The installer generates the token
and leaves the password file empty until `rasphub-senha` is run.

## Incident response

If the panel may be compromised:

```bash
sudo systemctl stop rasphub-painel
docker stop rasphub-portal
sudo rasphub-senha admin      # replace the password
sudo sh -c 'umask 077; openssl rand -hex 32 > /etc/rasphub/token'
sudo ./install.sh             # re-renders nginx with the new token
sudo systemctl start rasphub-painel
docker start rasphub-portal
```

Then review `journalctl -u rasphub-painel`, nginx logs
(`docker logs rasphub-portal`) and the system logs.
