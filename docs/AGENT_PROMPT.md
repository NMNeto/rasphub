# Agent prompt

Copy one of the prompts below into your AI coding agent. Replace the
placeholders. The agent must never print passwords or tokens.

Placeholders:

- `<PI_HOST>` — `rasp.local` or the LAN IP, e.g. `192.168.1.50`
- `<SSH_KEY_PATH>` — path to the private key on your computer
- `<REPO_URL>` — `https://github.com/NMNeto/rasphub.git`
- `<PANEL_USER>` — `admin` (or another panel user)

---

## A. Install directly on the Pi (recommended)

```text
Install RaspHub on my Raspberry Pi.

Target: pi@<PI_HOST>, SSH key <SSH_KEY_PATH>.
Repository: <REPO_URL>

Rules:
- Work only on the local network. Never expose the Pi to the internet.
- Never print, echo or commit passwords, tokens or SSH keys.
- Do not run docker system prune, docker volume prune, or delete media/backups.
- Ask me before rebooting the Pi.

Steps:
1. Verify access:
   ssh -i <SSH_KEY_PATH> pi@<PI_HOST> 'hostname && sudo -n true && echo OK'
2. Check the OS and dependencies:
   ssh ... 'cat /etc/os-release | head -2; docker --version; docker compose version; python3 --version; command -v ntfsfix'
3. Clone the repository on the Pi:
   ssh ... 'rm -rf /tmp/rasphub && git clone <REPO_URL> /tmp/rasphub'
4. Check port 80:
   ssh ... 'sudo ss -ltnp "sport = :80"'
   - If Pi-hole uses port 80, follow /tmp/rasphub/docs/PIHOLE.md to move its
     web UI to 8089 (edit the stack, recreate, verify), or use --portal-port 8088.
   - Do not change DNS (port 53).
5. Review /tmp/rasphub/config/rasphub.example.json and
   /tmp/rasphub/config/services.example.json. Adjust disk mounts, Pi-hole and
   service URLs. Do not add secrets to services.json.
6. Install:
   ssh ... 'cd /tmp/rasphub && sudo ./install.sh --with-updates'
7. Set the panel password interactively (the user types it; do not put it on the
   command line):
   ssh -t -i <SSH_KEY_PATH> pi@<PI_HOST> 'sudo rasphub-senha <PANEL_USER>'
8. Verify:
   - http://<PI_HOST>/ returns 200
   - http://<PI_HOST>/painel/ returns 401 without credentials
   - http://<PI_HOST>/reboot-pending.json returns JSON
   - systemctl status rasphub-painel
   - docker ps --filter name=rasphub-portal
9. Report the URLs and the next steps. Do not report the token or password.
```

---

## B. Clone on this computer, copy to the Pi, install

```text
Install RaspHub on my Raspberry Pi from this computer.

Target: pi@<PI_HOST>, SSH key <SSH_KEY_PATH>.
Repository: <REPO_URL>

Rules:
- LAN only. Never expose the Pi to the internet.
- Never print or commit passwords, tokens or SSH keys.
- Do not run docker system prune or delete media/backups.
- Ask me before rebooting the Pi.

Steps:
1. Verify SSH and sudo:
   ssh -i <SSH_KEY_PATH> pi@<PI_HOST> 'hostname && sudo -n true && echo OK'
2. Clone locally:
   rm -rf /tmp/rasphub && git clone <REPO_URL> /tmp/rasphub
3. Optionally edit /tmp/rasphub/config/*.example.json for my disks/services.
4. Copy the project to the Pi:
   scp -r -i <SSH_KEY_PATH> /tmp/rasphub pi@<PI_HOST>:/tmp/rasphub
5. Check port 80 on the Pi:
   ssh ... 'sudo ss -ltnp "sport = :80"'
   - If Pi-hole uses 80, follow docs/PIHOLE.md or use --portal-port 8088.
6. Install:
   ssh ... 'cd /tmp/rasphub && sudo ./install.sh --with-updates'
7. Set the panel password interactively:
   ssh -t -i <SSH_KEY_PATH> pi@<PI_HOST> 'sudo rasphub-senha <PANEL_USER>'
8. Verify the portal (200), panel (401 without credentials), and
   /reboot-pending.json. Report the URLs, not the secrets.
```

---

## C. Migration note (existing portal)

If the Pi already has an older `portal` container on port 80, add this before
step 6:

```text
- Back up the existing portal files and compose stack.
- Stop the old container: docker rm -f portal
- Stop any old API service on port 8790:
  systemctl disable --now rasp-painel.service 2>/dev/null || true
```

Do not delete `/data/portal`, `/etc/rasp-painel` or media/backup volumes until
the new installation is verified. Pi-hole and Immich are external stacks and
must not be touched.
