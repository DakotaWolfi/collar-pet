# System files of the Orange Pi

Copies of the files outside the CollarPet folder, for backup and reinstalling.

| Here | On the Orange Pi |
|---|---|
| `*.service` | `/etc/systemd/system/` |
| `collarpet.logrotate` | `/etc/logrotate.d/collarpet` (owner root, mode 644) |
| `collarpet-ble/`, `collarpet-link/`, `collarpet-training/` | `/usr/local/lib/` |

`collarpet.service` uses the UART (`/dev/ttyS7`) for the ESP32. A file in `collarpet.service.d/` can override that; `usb-esp.conf` once did, and then CollarPet did not start without a USB cable.

These private files are not in the repository and must stay on the Orange Pi: `/etc/collarpet/link.conf` (rescue Wi-Fi password) and `/home/jenna/collarpet/state/rgb_collar_address` (one line, the Bluetooth address of the RGB collar panel).
