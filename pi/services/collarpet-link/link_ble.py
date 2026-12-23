"""LAN agent requests a beacon from the broker; no direct Bluetooth access."""
import json
import logging
from pathlib import Path
import socket
import threading
import time

FLAG = Path('/etc/collarpet/ble-broker.enabled')
SOCKET = '/run/collarpet-ble/broker.sock'


def enabled():
    return FLAG.exists() or Path('/run/collarpet-ble-trial.enabled').exists()


def loop():
    while True:
        if not enabled():
            time.sleep(2)
            continue
        try:
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
                s.settimeout(40)
                s.connect(SOCKET)
                with s.makefile('rwb') as stream:
                    while enabled():
                        stream.write(b'{"id":1,"op":"beacon_acquire"}\n')
                        stream.flush()
                        result = json.loads(stream.readline())
                        if not result.get('ok'):
                            logging.warning('BLE broker beacon request: %s',result.get('error'))
                        time.sleep(5)
        except (OSError,ValueError) as exc:
            logging.warning('BLE broker unavailable: %s',exc)
            time.sleep(15)


def start():
    thread = threading.Thread(target=loop,name='ble-broker-link',daemon=True)
    thread.start()

