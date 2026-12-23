"""LoRa remote link, Pi side.

The ESP32 owns the radio, signatures, retries and airtime. The Pi only fills in
the pet state and runs the commands the ESP has accepted. This module has no
hardware or asyncio dependencies so it can be tested on any computer.
"""
import re
import time

STATUS_MAX_AGE = 15.0

# Commands a remote may send over LoRa. Rescue Wi-Fi stays a Bluetooth-only
# action, and the ESP already refuses POWER without a private network key.
ALLOWED = frozenset((
    "STEALTH", "COLLAR_LED", "FLASHBANG", "FIND", "PET", "GEAR", "EAR", "TAIL",
    "DISPLAY", "HAPTIC", "VU", "POWER",
))

_COMMAND = re.compile(r"LORA_CMD ([0-9A-F]{12}) (-?\d{1,3}) ([\x21-\x7e]{1,63})")


def clean(value, max_chars):
    """One line of ASCII without the protocol's separators."""
    text = "".join(ch if " " <= ch <= "~" and ch not in "|," else " " for ch in str(value))
    return " ".join(text.split())[:max_chars]


def pet_fields(sig, vu=""):
    """CP2|PET fields. Coarser than the BLE state, because every change costs
    about half a second of a shared radio channel."""
    (mood, confidence, _version, _ble, _ef, _bpm, _pulse, _lux, _temp, _pressure,
     _esp_ok, _gps, stealth, led, artist, title, song_confidence, activity, reason,
     battery, gear, tail, tail_on, ears, ears_on, tail_active, tail_song,
     ears_active) = sig

    if confidence >= 0:
        confidence = int(round(confidence / 10.0) * 10)
    if reason.startswith("neural"):
        reason = "neural"  # otherwise it carries a percentage that never settles
    if 0 <= battery <= 100:
        battery = int(round(battery / 5.0) * 5)

    flags = (gear, tail, tail_on, ears, ears_on, tail_active, tail_song, ears_active)
    return ",".join([
        clean(mood, 16), str(confidence), clean(activity, 18), clean(reason, 22),
        str(int(stealth)), "1", str(battery), str(int(song_confidence)),
        *(str(int(flag)) for flag in flags),
        clean(artist, 20), clean(title, 20), str(int(led)), clean(vu, 4),
    ])


def diag_fields(sig):
    version, ble_count, ef_count = sig[2:5]
    return f"{clean(version, 15).replace(' ', '')},{int(ble_count) // 5 * 5},{int(ef_count)}"


def parse_command(line):
    """(remote id, rssi, command) or None when it is malformed or not allowed."""
    match = _COMMAND.fullmatch(line.strip())
    if not match:
        return None
    sender, rssi, command = match.groups()
    if command.split("|", 1)[0] not in ALLOWED:
        return None
    return sender, int(rssi), command


class LoRaState:
    def __init__(self):
        self.ok = False
        self.remotes = 0
        self.weakest_rssi = None
        self.private_key = False
        self.airtime_left = None
        self.error = 0
        self.last_update = None
        self.last_command = None

    def update(self, parts):
        """Reads a split LORA_STATUS line. True when something worth logging changed."""
        if len(parts) != 7:
            return False
        try:
            ok, remotes, rssi, key, airtime, error = (int(x) for x in parts[1:])
        except ValueError:
            return False
        changed = self.last_update is None or (ok != 0, remotes) != (self.ok, self.remotes)
        self.ok = ok != 0
        self.remotes = remotes
        self.weakest_rssi = rssi if remotes else None
        self.private_key = key != 0
        self.airtime_left = airtime
        self.error = error
        self.last_update = time.monotonic()
        return changed

    def radio_alive(self):
        return (self.ok and self.last_update is not None
                and time.monotonic() - self.last_update < STATUS_MAX_AGE)

    def remotes_online(self):
        return self.remotes if self.radio_alive() else 0

    def describe(self):
        if self.last_update is None:
            return "no radio reported by the ESP"
        if not self.radio_alive():
            return f"radio down (error {self.error})" if not self.ok else "status is stale"
        key = "private key" if self.private_key else "OPEN network"
        return (f"ok remotes={self.remotes} weakest={self.weakest_rssi}dBm "
                f"airtime={self.airtime_left}% {key}")

    def snapshot(self):
        return {
            "radio_ok": self.radio_alive(),
            "remotes": self.remotes_online(),
            "weakest_rssi": self.weakest_rssi,
            "private_key": self.private_key,
            "airtime_left_percent": self.airtime_left,
            "error": self.error or None,
        }
