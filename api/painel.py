#!/usr/bin/env python3
"""RaspHub admin API.

Listens on loopback and requires the token injected by nginx. Only
allowlisted actions are exposed; no arbitrary command execution.
"""
import json
import os
import shutil
import signal
import socket
import socketserver
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONFIG_FILE = os.environ.get("RASPHUB_CONFIG", "/etc/rasphub/config.json")
TOKEN_FILE = os.environ.get("RASPHUB_TOKEN_FILE", "/etc/rasphub/token")
BIND = os.environ.get("RASPHUB_BIND", "127.0.0.1")
PORT = int(os.environ.get("RASPHUB_PORT", "8790"))

with open(TOKEN_FILE) as fh:
    TOKEN = fh.read().strip()

DEFAULT_DISKS = [
    {"mount": "/", "label": "Sistema", "repair": False},
    {"mount": "/mnt/usb1", "label": "Fotos", "unit": "mnt-usb1.mount", "repair": True},
    {"mount": "/mnt/usb2", "label": "Moviez", "unit": "mnt-usb2.mount", "repair": True},
]
DEFAULT_PROTECTED = [
    "systemd", "systemd-journald", "systemd-logind", "systemd-udevd",
    "sshd", "dockerd", "containerd", "containerd-shim", "dbus-daemon",
    "pihole-FTL",
]

SYSTEMCTL = "/usr/bin/systemctl"
MOUNT = "/usr/bin/mount"
IP_BIN = shutil.which("ip") or "/usr/sbin/ip"
DPKG = shutil.which("dpkg") or "/usr/bin/dpkg"

NET_LOCK = threading.Lock()
NET_STATE = {"time": 0.0, "counters": {}, "rates": {}}
VIRT_PREFIXES = ("lo", "docker", "br-", "veth", "virbr", "tun", "tap", "zt", "wg")


def read(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return default


def sh(cmd, timeout=20):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except Exception as exc:  # noqa: BLE001
        return 1, "", str(exc)


def load_config():
    data = {}
    try:
        with open(CONFIG_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    disks = data.get("disks")
    if not isinstance(disks, list) or not disks:
        disks = DEFAULT_DISKS
    panel = data.get("panel") if isinstance(data.get("panel"), dict) else {}
    protected = panel.get("protected_processes")
    if not isinstance(protected, list) or not protected:
        protected = DEFAULT_PROTECTED
    return {"disks": disks, "protected": protected}


CONFIG = load_config()
DISKS = [(d.get("mount"), d.get("label") or d.get("mount"))
         for d in CONFIG["disks"] if isinstance(d, dict) and d.get("mount")]
UNITS = [(d.get("unit"), d.get("mount"))
         for d in CONFIG["disks"]
         if isinstance(d, dict) and d.get("unit") and d.get("repair", True)]
REPAIR_MOUNTS = {mp for _, mp in UNITS}
PROTECTED = set(CONFIG["protected"])


def read_netdev():
    data = {}
    for line in read("/proc/net/dev").splitlines():
        if ":" not in line:
            continue
        name, rest = line.split(":", 1)
        name = name.strip()
        if not name:
            continue
        fields = rest.split()
        if len(fields) < 16:
            continue
        try:
            data[name] = (int(fields[0]), int(fields[8]))
        except ValueError:
            continue
    return data


def is_physical(name):
    return name != "lo" and not name.startswith(VIRT_PREFIXES)


def iface_details(counters):
    details = {name: {"ipv4": []} for name in counters if is_physical(name)}
    rc, out, _ = sh([IP_BIN, "-j", "-4", "addr", "show"])
    if rc == 0 and out:
        try:
            for item in json.loads(out):
                name = item.get("ifname", "")
                if name not in details:
                    continue
                details[name]["ipv4"] = [
                    a["local"] for a in item.get("addr_info", [])
                    if a.get("family") == "inet" and a.get("local")
                ]
        except (ValueError, TypeError):
            pass
    for name, item in details.items():
        item["state"] = read("/sys/class/net/%s/operstate" % name).strip() or "unknown"
        try:
            item["speed"] = int(read("/sys/class/net/%s/speed" % name).strip())
        except ValueError:
            item["speed"] = None
    return details


def net_sampler():
    prev_t = time.time()
    prev = read_netdev()
    while True:
        time.sleep(1.0)
        now = time.time()
        cur = read_netdev()
        rates = {}
        dt = now - prev_t
        if dt > 0:
            for name, (rx, tx) in cur.items():
                prx, ptx = prev.get(name, (rx, tx))
                rates[name] = (max(0, rx - prx) / dt, max(0, tx - ptx) / dt)
        with NET_LOCK:
            NET_STATE["time"] = now
            NET_STATE["counters"] = cur
            NET_STATE["rates"] = rates
        prev, prev_t = cur, now


def network_info():
    with NET_LOCK:
        counters = dict(NET_STATE["counters"])
        rates = dict(NET_STATE["rates"])
    if not counters:
        counters = read_netdev()
    details = iface_details(counters)
    out = []
    for name, (rx, tx) in counters.items():
        if not is_physical(name):
            continue
        info = details.get(name, {})
        rate = rates.get(name, (0.0, 0.0))
        out.append({
            "name": name,
            "state": info.get("state", "unknown"),
            "ipv4": info.get("ipv4", []),
            "speed": info.get("speed"),
            "rx_rate": round(rate[0], 1),
            "tx_rate": round(rate[1], 1),
            "rx_total": rx,
            "tx_total": tx,
        })
    out.sort(key=lambda x: (0 if x["state"] == "up" and x["ipv4"] else 1, x["name"]))
    return [x for x in out if x["state"] == "up" or x["ipv4"]]


def cpu_percent():
    def snap():
        parts = read("/proc/stat").splitlines()[0].split()
        vals = [int(v) for v in parts[1:]]
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
        return sum(vals), idle

    t1, i1 = snap()
    time.sleep(0.2)
    t2, i2 = snap()
    dt, di = t2 - t1, i2 - i1
    if dt <= 0:
        return 0.0
    return round(max(0.0, min(100.0, (dt - di) / dt * 100)), 1)


def memory():
    info = {}
    for line in read("/proc/meminfo").splitlines():
        if ":" in line:
            key, val = line.split(":", 1)
            info[key] = int(val.strip().split()[0]) * 1024
    total = info.get("MemTotal", 0)
    avail = info.get("MemAvailable", info.get("MemFree", 0))
    used = max(0, total - avail)
    pct = round(used / total * 100, 1) if total else 0.0
    return {"total": total, "used": used, "free": info.get("MemFree", 0),
            "available": avail, "percent": pct}


def disks():
    mounts = {}
    for line in read("/proc/mounts").splitlines():
        parts = line.split()
        if len(parts) >= 3:
            mounts[parts[1]] = parts[0]
    out = []
    for mp, label in DISKS:
        meta = next((d for d in CONFIG["disks"]
                     if isinstance(d, dict) and d.get("mount") == mp), {})
        mounted = os.path.ismount(mp)
        item = {"mount": mp, "label": label, "device": mounts.get(mp, ""),
                "mounted": mounted, "repair": bool(meta.get("repair"))}
        if mounted:
            try:
                u = shutil.disk_usage(mp)
                item.update(total=u.total, used=u.used, free=u.free,
                            percent=round(u.used / u.total * 100, 1))
            except OSError as exc:
                item["error"] = str(exc)
        out.append(item)
    return out


def processes(limit=8):
    rc, out, _ = sh(["/usr/bin/ps", "-eo",
                     "pid=,user=,pcpu=,pmem=,comm=,args=",
                     "--sort=-pcpu", "--no-headers"])
    if rc != 0:
        return []
    rows = []
    for line in out.splitlines():
        parts = line.split(None, 5)
        if len(parts) < 6:
            continue
        pid, user, pcpu, pmem, comm, args = parts
        try:
            pid = int(pid)
            pcpu = float(pcpu)
            pmem = float(pmem)
        except ValueError:
            continue
        if pid <= 1:
            continue
        if comm == "ps":
            continue
        rows.append({"pid": pid, "user": user, "cpu": pcpu, "mem": pmem,
                     "comm": comm, "cmd": args[:140]})
        if len(rows) >= limit:
            break
    return rows


def temperature():
    raw = read("/sys/class/thermal/thermal_zone0/temp").strip()
    try:
        return round(int(raw) / 1000.0, 1)
    except ValueError:
        return None


def newest_kernel():
    rc, out, _ = sh(["/bin/sh", "-c",
                     "ls -1 /boot/vmlinuz-* 2>/dev/null | "
                     "sed 's|.*/vmlinuz-||; s|+.*||' | sort -V | tail -1"])
    return out.strip() if rc == 0 else ""


def reboot_state():
    reasons = []
    if os.path.exists("/run/reboot-required"):
        reasons.append("reboot-required")
    running = os.uname().release.split("+")[0]
    newest = newest_kernel()
    if newest:
        rc, _, _ = sh([DPKG, "--compare-versions", running, "lt", newest])
        if rc == 0:
            reasons.append("kernel")
    pending = bool(reasons)
    marker = "/var/lib/rasphub/reboot-pending"
    if not pending and os.path.exists(marker):
        try:
            os.remove(marker)
        except OSError:
            pass
    return {"pending": pending, "reasons": reasons,
            "running_kernel": running, "newest_kernel": newest}


def status():
    return {
        "host": socket.gethostname(),
        "time": int(time.time()),
        "uptime": float((read("/proc/uptime").split() or ["0"])[0]),
        "cpu": {"percent": cpu_percent(),
                "cores": os.cpu_count() or 1,
                "load": [round(x, 2) for x in os.getloadavg()]},
        "mem": memory(),
        "temp": temperature(),
        "disks": disks(),
        "net": network_info(),
        "reboot": reboot_state(),
        "processes": processes(),
    }


DOCKER = shutil.which("docker") or "/usr/bin/docker"
BLKID = shutil.which("blkid") or "/usr/sbin/blkid"


def log_cmd(log, cmd, timeout=30):
    rc, out, err = sh(cmd, timeout)
    log.append("$ " + " ".join(str(c) for c in cmd))
    for chunk in (out, err):
        if chunk:
            for line in chunk.splitlines():
                log.append("  " + line)
    log.append("  [rc=%d]" % rc)
    return rc, out, err


def unit_device(unit):
    _, out, _ = sh([SYSTEMCTL, "show", unit, "-p", "What"])
    if out.startswith("What="):
        return out.split("=", 1)[1].strip()
    return ""


def fs_type(dev):
    if not dev or not os.path.exists(dev):
        return ""
    rc, out, _ = sh([BLKID, "-s", "TYPE", "-o", "value", dev])
    return out.strip() if rc == 0 else ""


def containers_using(mp):
    names = []
    rc, out, _ = sh([DOCKER, "ps", "--format", "{{.ID}} {{.Names}}"])
    if rc != 0:
        return names
    prefix = mp.rstrip("/") + "/"
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        cid, name = parts[0], parts[1]
        _, mounts, _ = sh([DOCKER, "inspect", "--format", "{{json .Mounts}}", cid])
        try:
            items = json.loads(mounts) if mounts else []
        except ValueError:
            continue
        for item in items:
            src = item.get("Source", "")
            if src == mp or src.startswith(prefix):
                names.append(name)
                break
    return names


def reconnect_disks():
    log = []
    results = []
    for unit, mp in UNITS:
        dev = unit_device(unit)
        _, out, _ = sh([SYSTEMCTL, "is-active", unit])
        active = out.strip() == "active"
        item = {"unit": unit, "mount": mp, "device": dev,
                "action": "remount" if active else "start",
                "ok": False, "active": active, "fixed": False}
        if active:
            rc, _, _ = log_cmd(log, [MOUNT, "-o", "remount", mp])
            item["ok"] = rc == 0
        else:
            log_cmd(log, [SYSTEMCTL, "reset-failed", unit])
            rc, _, _ = log_cmd(log, [SYSTEMCTL, "start", unit], 60)
            item["ok"] = rc == 0
            if not item["ok"] and fs_type(dev).lower() == "ntfs":
                log.append("# montagem falhou; tentando ntfsfix -d em %s" % dev)
                rc_fix, _, _ = log_cmd(log, ["/usr/bin/ntfsfix", "-d", dev], 300)
                item["fixed"] = rc_fix == 0
                log_cmd(log, [SYSTEMCTL, "reset-failed", unit])
                rc, _, _ = log_cmd(log, [SYSTEMCTL, "start", unit], 60)
                item["ok"] = rc == 0
                item["action"] = "start+ntfsfix"
        _, state, _ = sh([SYSTEMCTL, "is-active", unit])
        item["active"] = state.strip() == "active"
        item["ok"] = item["ok"] and item["active"]
        results.append(item)
    return results, "\n".join(log)


def repair_disk(mp):
    if mp not in REPAIR_MOUNTS:
        raise ValueError("disco invalido")
    unit = next((u for u, m in UNITS if m == mp), None)
    if not unit:
        raise ValueError("disco invalido")
    dev = unit_device(unit)
    if not dev or not os.path.exists(dev):
        raise ValueError("dispositivo ausente: %s" % (dev or "?"))
    if fs_type(dev).lower() != "ntfs":
        raise ValueError("dispositivo %s nao e NTFS" % dev)

    log = []
    stopped = []
    mounted = os.path.ismount(mp)
    if mounted:
        stopped = containers_using(mp)
        for name in stopped:
            log_cmd(log, [DOCKER, "stop", "-t", "20", name], 60)
        rc, _, _ = log_cmd(log, ["/usr/bin/umount", mp], 90)
        if rc != 0:
            for name in stopped:
                log_cmd(log, [DOCKER, "start", name], 60)
            return {"mount": mp, "device": dev, "ok": False, "mounted": os.path.ismount(mp),
                    "error": "nao foi possivel desmontar; containers reiniciados",
                    "log": "\n".join(log)}

    rc, _, _ = log_cmd(log, ["/usr/bin/ntfsfix", "-d", dev], 300)
    fixed = rc == 0
    log_cmd(log, [SYSTEMCTL, "reset-failed", unit])
    log_cmd(log, [SYSTEMCTL, "start", unit], 90)
    if not os.path.ismount(mp):
        log_cmd(log, [MOUNT, mp], 60)
    mounted_after = os.path.ismount(mp)
    for name in stopped:
        log_cmd(log, [DOCKER, "start", name], 60)
    return {"mount": mp, "device": dev, "ok": fixed and mounted_after,
            "ntfsfix_ok": fixed, "mounted": mounted_after,
            "containers_stopped": stopped, "log": "\n".join(log)}


def kill_process(pid):
    if not isinstance(pid, int) or pid <= 1:
        raise ValueError("PID invalido")
    if pid == os.getpid():
        raise ValueError("PID do painel e protegido")
    if not os.path.isdir("/proc/%d" % pid):
        raise ValueError("processo nao existe")
    comm = read("/proc/%d/comm" % pid).strip() or "?"
    if comm in PROTECTED:
        raise ValueError("processo protegido: %s" % comm)
    try:
        os.kill(pid, signal.SIGTERM)
    except PermissionError:
        raise ValueError("sem permissao para encerrar o processo")
    time.sleep(0.4)
    return {"pid": pid, "comm": comm,
            "terminated": not os.path.isdir("/proc/%d" % pid)}


def schedule_reboot():
    threading.Timer(1.0, lambda: subprocess.Popen(
        [SYSTEMCTL, "reboot"], stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)).start()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "rasp-painel"
    sys_version = ""

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args), flush=True)

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        if self.headers.get("X-Painel-Token", "") != TOKEN:
            self._json(403, {"error": "forbidden"})
            return False
        return True

    def do_GET(self):
        if not self._authorized():
            return
        if self.path == "/painel/api/status":
            try:
                self._json(200, status())
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"error": str(exc)})
            return
        if self.path == "/public/reboot-pending":
            try:
                self._json(200, reboot_state())
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"error": str(exc)})
            return
        self._json(404, {"error": "not found"})

    def do_POST(self):
        if not self._authorized():
            return
        if self.headers.get("X-Painel", "") != "1":
            self._json(403, {"error": "csrf"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            length = 0
        if length > 4096:
            self._json(413, {"error": "payload grande"})
            return
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            self._json(400, {"error": "json invalido"})
            return
        if not isinstance(data, dict):
            data = {}

        try:
            if self.path == "/painel/api/disks/reconnect":
                results, log = reconnect_disks()
                self._json(200, {"results": results, "log": log})
            elif self.path == "/painel/api/disks/repair":
                self._json(200, repair_disk(str(data.get("mount") or "")))
            elif self.path == "/painel/api/process/kill":
                self._json(200, kill_process(data.get("pid")))
            elif self.path == "/painel/api/reboot":
                schedule_reboot()
                self._json(200, {"ok": True, "message": "Reiniciando..."})
            else:
                self._json(404, {"error": "not found"})
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            self._json(500, {"error": str(exc)})


class PanelServer(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # Igual a TCPServer.server_bind, mas sem socket.getfqdn(): evita
        # atraso de reverse DNS quando o Pi-hole ainda esta subindo.
        socketserver.TCPServer.server_bind(self)
        self.server_name = self.server_address[0]
        self.server_port = self.server_address[1]


def main():
    threading.Thread(target=net_sampler, daemon=True).start()
    server = PanelServer((BIND, PORT), Handler)
    print("rasphub-api em %s:%d" % (BIND, PORT), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
