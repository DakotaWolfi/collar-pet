#!/usr/bin/env python3
"""CollarPet PT35 LAN agent. Read-only HTTP/UDP; service control stays on SSH."""
import copy
import json
import logging
import os
from pathlib import Path
import socket
import socketserver
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG = logging.getLogger("collarpet-link")


def read_config(path="/etc/collarpet/link.conf"):
    values = {}
    try:
        for line in Path(path).read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    except FileNotFoundError:
        pass
    return values


C = read_config()
NAME = C.get("COLLARPET_NAME", "CollarPet")
HELLO_PORT = 47842
HTTP_PORT = 47843
MAIN_SERVICE = "collarpet.service"
EPAPER_IMAGE = Path("/run/collarpet/display.png")
RESCUE_SSID = "CollarPet-Service"
RESCUE_CON = C.get("RESCUE_CONNECTION_NAME", "CollarPet-Rescue")
RESCUE_PSK = C.get("RESCUE_PSK", "")
STOP = threading.Event()
CACHE_LOCK = threading.Lock()
CACHE = {}


def run(args, timeout=5):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                              env={**os.environ, "LC_ALL": "C"}, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(args, 1, "", str(exc))


def fields(line):
    """Split nmcli terse fields, preserving escaped colons and backslashes in SSIDs."""
    result, value, escaped = [], "", False
    for char in line:
        if escaped:
            value += char
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ":":
            result.append(value)
            value = ""
        else:
            value += char
    if escaped:
        value += "\\"
    return result + [value]


def devices():
    r = run(["nmcli", "-t", "-f", "DEVICE,TYPE", "device", "status"])
    if r.returncode:
        return []
    found = []
    for row in r.stdout.splitlines():
        p = fields(row)
        if len(p) == 2 and p[1] == "wifi":
            state = run(["nmcli", "-g", "GENERAL.STATE", "device", "show", p[0]])
            try:
                number = int(state.stdout.split()[0]) if state.returncode == 0 else None
            except (ValueError, IndexError):
                number = None
            found.append((p[0], number))
    return found


def wifi_state():
    devs = devices()
    iface, state = next(((i, s) for i, s in devs if s == 100), devs[0] if devs else ("", None))
    out = {"connected": state == 100, "iface": iface, "ssid": "", "ip": "", "signal": None}
    if not iface:
        return out
    r = run(["nmcli", "-g", "IP4.ADDRESS", "device", "show", iface])
    out["ip"] = r.stdout.splitlines()[0].split("/")[0] if r.returncode == 0 and r.stdout.strip() else ""
    if state == 100:
        r = run(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL", "device", "wifi", "list", "ifname", iface, "--rescan", "no"])
        for row in r.stdout.splitlines():
            p = fields(row)
            if len(p) == 3 and p[0] == "*":
                out["ssid"] = p[1]
                try:
                    out["signal"] = int(p[2])
                except ValueError:
                    pass
                break
    return out


def disconnected_iface():
    devs = devices()
    # Refuse rescue on query errors, another active Wi-Fi interface, or normal
    # authentication/DHCP in progress. Only NM's explicit DISCONNECTED qualifies.
    if not devs or any(s is None or s == 100 or 40 <= s <= 90 for _, s in devs):
        return ""
    return next((i for i, s in devs if s == 30), "")


def rescue_once():
    iface = disconnected_iface()
    if not iface or not RESCUE_PSK:
        return
    if run(["nmcli", "device", "wifi", "rescan", "ifname", iface], 8).returncode:
        return
    if STOP.wait(2):
        return
    r = run(["nmcli", "-t", "-f", "SSID", "device", "wifi", "list", "ifname", iface, "--rescan", "no"])
    if r.returncode or not any(fields(line) == [RESCUE_SSID] for line in r.stdout.splitlines()):
        return
    if disconnected_iface() != iface:
        return
    # The installer creates/verifies the saved profile and disables autoconnect.
    # Re-check immediately before activation so a recovered normal link is kept.
    if disconnected_iface() == iface:
        r = run(["nmcli", "--wait", "15", "connection", "up", "id", RESCUE_CON, "ifname", iface], 18)
        LOG.info("rescue join %s", "succeeded" if r.returncode == 0 else "failed")


def rescue_loop():
    # Give NetworkManager normal autoconnection time at boot.
    while not STOP.wait(30):
        try:
            rescue_once()
        except Exception:
            LOG.exception("rescue check failed")


def active(unit):
    return run(["systemctl", "is-active", unit], 3).stdout.strip() == "active"


def service_status():
    r = run(["systemctl", "show", MAIN_SERVICE, "-p", "LoadState", "-p", "ActiveState"], 3)
    props = dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)
    return {"name": MAIN_SERVICE, "exists": props.get("LoadState") == "loaded", "state": props.get("ActiveState", "unknown")}


def cpu_temp():
    preferred, other = [], []
    for zone in Path("/sys/class/thermal").glob("thermal_zone*"):
        try:
            v = float((zone / "temp").read_text()) / 1000.0
            kind = (zone / "type").read_text().lower()
            if -20 < v < 150:
                (preferred if any(x in kind for x in ("cpu", "soc", "package")) else other).append(v)
        except (OSError, ValueError):
            pass
    return max(preferred or other) if preferred or other else None


class CPUUsage:
    def __init__(self):
        self.previous = None

    def sample(self):
        try:
            # guest ticks are already counted in user/nice: use first 8 fields.
            ticks = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
            total, idle = sum(ticks), ticks[3] + ticks[4]
            before, self.previous = self.previous, (total, idle)
            if before is None or total <= before[0]:
                return None
            return round(max(0, min(100, 100 * (1 - (idle - before[1]) / (total - before[0])))), 1)
        except (OSError, ValueError, IndexError):
            return None


CPU = CPUUsage()


def ram_used():
    try:
        d = {k: int(v.split()[0]) for k, v in (line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())}
        return round(100 * (d["MemTotal"] - d["MemAvailable"]) / d["MemTotal"], 1)
    except (OSError, ValueError, KeyError, ZeroDivisionError):
        return None


def uptime():
    try:
        return int(float(Path("/proc/uptime").read_text().split()[0]))
    except (OSError, ValueError, IndexError):
        return None


def collect_status():
    w = wifi_state()
    return {"protocol": 4, "name": NAME, "hostname": socket.gethostname(),
            "wifi_connected": w["connected"], "ssid": w["ssid"], "ip": w["ip"],
            "wifi_signal": w["signal"], "ssh_enabled": active("ssh.service") or active("sshd.service"),
            "ssh_port": 22, "cpu_temp": cpu_temp(), "cpu_load": CPU.sample(),
            "ram_used": ram_used(), "uptime": uptime(), "main_service": service_status(),
            "epaper_available": EPAPER_IMAGE.is_file(), "http_port": HTTP_PORT}


def update_cache():
    result = collect_status()
    with CACHE_LOCK:
        CACHE.clear()
        CACHE.update(result)


def status(peer=None):
    with CACHE_LOCK:
        result = copy.deepcopy(CACHE)
    result["epaper_available"] = EPAPER_IMAGE.is_file()
    result["uptime"] = uptime()
    if peer:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.connect((peer, 9))  # routing lookup; sends no packet
                result["ip"] = probe.getsockname()[0]
        except OSError:
            pass
    return result


def telemetry_loop():
    while not STOP.wait(2):
        try:
            update_cache()
        except Exception:
            LOG.exception("telemetry update failed")


class Discovery(socketserver.BaseRequestHandler):
    def handle(self):
        data, sock = self.request
        if data.strip() in (b"COLLARPET_HELLO", b"COLLARPET_HELLO v4"):
            sock.sendto(json.dumps(status(self.client_address[0]), allow_nan=False).encode(), self.client_address)


class HTTP(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/status", "/status.json"):
            body = json.dumps(status(self.client_address[0]), allow_nan=False).encode()
            kind = "application/json"
        elif path == "/display.png":
            try:
                body = EPAPER_IMAGE.read_bytes()
            except OSError:
                self.send_error(404, "No exported e-paper image yet")
                return
            kind = "image/png"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    # COLLARPET_SHARED_BLE_LINK_V1
    import link_ble
    link_ble.start()
    logging.basicConfig(level=logging.INFO)
    # Bind both sockets in the main thread: a conflict must fail the service.
    with socketserver.UDPServer(("0.0.0.0", HELLO_PORT), Discovery) as udp, ThreadingHTTPServer(("0.0.0.0", HTTP_PORT), HTTP) as http:
        update_cache()
        for fn in (telemetry_loop, rescue_loop, udp.serve_forever):
            threading.Thread(target=fn, daemon=True).start()
        LOG.info("UDP %d; HTTP %d; framebuffer %s", HELLO_PORT, HTTP_PORT, EPAPER_IMAGE)
        http.serve_forever()


if __name__ == "__main__":
    main()

