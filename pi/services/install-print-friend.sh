#!/bin/bash
# Installs the Bluetooth broker that also broadcasts the collar's mood for the Print Pet,
# restarts the runtime and checks it. Puts the old broker back when something is wrong.
# Usage: sudo bash install-print-friend.sh
set -euo pipefail
test "$(id -u)" = 0 || { echo "Run with sudo"; exit 1; }
NEW=$(cd "$(dirname "$0")/collarpet-ble" && pwd)
LIVE=/usr/local/lib/collarpet-ble
OLD=/usr/local/lib/collarpet-ble.before-print-friend
PY=$(sed -n 's/^ExecStart=\([^ ]*\) .*/\1/p' /etc/systemd/system/collarpet-ble-broker.service)
"$PY" -m py_compile "$NEW/broker.py" "$NEW/beacon_backend.py"
test -e "$OLD" || cp -a "$LIVE" "$OLD"

restart() {
  systemctl stop collarpet.service
  systemctl restart collarpet-ble-broker.service
  systemctl start collarpet.service
}
status() {
  "$PY" - <<'PY'
import json, socket
with socket.socket(socket.AF_UNIX) as s:
    s.settimeout(5)
    s.connect("/run/collarpet-ble/broker.sock")
    s.sendall(b'{"id":1,"op":"status"}\n')
    r = json.loads(s.makefile().readline())["result"]
print(json.dumps(r))
raise SystemExit(0 if r["scanner_running"] and r.get("friend_active") and r["beacon_active"] and not r["scan_fault"] else 1)
PY
}
install -m 0644 "$NEW/broker.py" "$NEW/beacon_backend.py" "$LIVE/"
restart
echo "Waiting for Bluetooth, up to a minute..."
for _ in $(seq 20); do
  sleep 3
  if status >/tmp/print-friend-status 2>/dev/null; then
    echo "OK: the collar scans, the PT35 beacon and the mood broadcast are on."
    exit 0
  fi
done
echo "Something is not right, putting the old broker back:"
cat /tmp/print-friend-status || true
install -m 0644 "$OLD/broker.py" "$OLD/beacon_backend.py" "$LIVE/"
restart
echo "The old broker runs again."
exit 1
