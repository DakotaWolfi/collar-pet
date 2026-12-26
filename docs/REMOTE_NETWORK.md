# Remote network

CollarPet uses Heltec Vision Master E213 e-paper boards as handheld remotes. The collar has its own LoRa radio, an HT-RA62 module on the ESP32-S3, so every remote talks to the collar directly.

```text
remote 1 <--+
remote 2 <--+-- LoRa --> HT-RA62 / ESP32-S3 <-- UART --> Orange Pi
remote 3 <--+
```

No remote has to act as a Bluetooth bridge. This also leaves the Orange Pi's Bluetooth adapter free for scanning and for tail/ear gear.

| Part | Code |
|---|---|
| Collar radio node | `esp32/collarpet_esp32/B5_LoRa.ino` |
| Protocol shared by collar and remotes | `collarpet_lora.h` (one identical copy in each sketch folder) |
| Orange Pi side | `pi/lora_link.py`, `pi/collarpet.py` |
| Remote firmware | `remote/collarpet_remote/collarpet_remote.ino` |

Wiring: [ESP32-S3 coprocessor](ESP32_COPROCESSOR.md#ht-ra62-lora-module).

## Roles

The collar is the permanent master. A remote that hears the collar's beacon connects to it and gives up any master role of its own, unless it is currently serving as a Bluetooth bridge.

If no collar radio is heard, the older behaviour still works: the remotes elect a master among themselves, and that remote bridges to the Orange Pi over Bluetooth.

## Who controls what

The collar has no buttons, so being master is only a technical role for it. **Every connected remote has the full menu**, including everything that used to be reserved for the master remote. There is no master remote to choose, and it does not matter which remote is closest.

| Power action | From a remote | From the PT35 |
|---|---|---|
| Shut down everything | "Shutdown all" (needs a private key) | "Shutdown collar" |
| Reboot | "Reboot all": Orange Pi and all remotes (needs a private key) | "Reboot collar": Orange Pi only |
| All other remotes, collar stays on | "Shutdown / Reboot other remotes" | "Shutdown / Reboot all remotes" |
| Only this remote | "Shutdown / Reboot this remote" | - |

Every power action asks for confirmation on the device where you start it. The PT35 talks to the Orange Pi over the network, not over LoRa, so it does not need a LoRa key or a remote. Its two remote actions appear by themselves in the installed PT35 menu once the new `collarpet.py` runs.

When the collar shuts down properly, it always switches off the remotes too, whoever asked for it. A remote that is out of range misses this and stays on.

If the Orange Pi is off, "Shutdown all" and "Reboot all" answer `PET OFFLINE`. A command that fails opens a large pop-up for 5 seconds (`PET OFFLINE`, `NO ANSWER`, `REFUSED` or `NO COLLAR`); any button closes it. The actions for the other remotes and for this remote still work.

## When the Orange Pi is off or rebooting

The radio belongs to the ESP32, so the remotes stay connected. They show `BRAIN OFFLINE`, `REBOOTING` or `WAKING UP`. FIND, haptics and stealth still work, because the ESP32 handles them itself. A stealth change made during that time is kept when the Orange Pi returns. Other commands are answered with "no brain".

## Setup

1. Set **USB CDC On Boot: Enabled** for the collar, then flash `esp32/collarpet_esp32`.
2. Copy `pi/collarpet.py`, `pi/lora_link.py`, `pi/music_feel.py`, `pi/music_detect.py`, `pi/howl_detect.py`, `pi/pet_life.py`, `pi/print_friend.py`, `pi/wolf_face.py`, `pi/epaper_panel.py`, `pi/luma_voice.py`, `pi/luma_talk.py`, `pi/epaper_stress.py`, `pi/epaper_driver_v2.py` **and** `pi/epaper_driver_v4.py` to the Orange Pi and restart the runtime.
3. Create a private key on the computer you flash from: `python tools/make_lora_key.py`
4. Flash the collar again and flash every remote with `remote/collarpet_remote`.

Remotes with firmware v4.6 do not hear the collar on its default channel, so update all of them. Once the collar has a key, it only accepts remotes with the same key.

### The private key

`make_lora_key.py` writes the same random key to `collarpet_secrets.h` in both sketch folders. Git ignores these files. Do not publish them, or firmware binaries built with them.

Without a key the network is **open**: anybody nearby with a LoRa radio can send commands, and can switch off the remotes. The collar refuses `POWER` commands, so "Shutdown all" and "Reboot all" on a remote answer `REFUSED` until you set a key.

With a key:

- commands and their acknowledgements are signed, and recorded commands cannot be replayed
- packets are **not encrypted**, so others can read the pet state and song titles
- the pet state and the "master leaving" message are not signed, so they can be faked, but they cannot control the collar

If a remote's flash is erased completely, restart the collar too. Its command counter starts over, and the collar would otherwise ignore it.

### Choosing the link

The Orange Pi reads the environment variable `COLLARPET_REMOTE_TRANSPORT`:

| Value | Meaning |
|---|---|
| `auto` (default) | LoRa while the collar's radio works, otherwise the Bluetooth bridge |
| `lora` | LoRa only |
| `ble` | Bluetooth bridge |

## Radio settings

125 kHz bandwidth, spreading factor 8, coding rate 4/7, preamble 8, TCXO 1.6 V, private sync word. All devices must use the same values, which are defined in `collarpet_lora.h`.

`COLLARPET_LORA_QUIET_CHANNEL` in that file selects the channel:

| Value | Frequency | Power | Use |
|---|---|---|---|
| `1` (default) | 869.850 MHz | 5 mW | Away from Meshtastic, so better at crowded events |
| `0` | 869.525 MHz | 25 mW | More range. This is also the default slot of Meshtastic in Europe, and the only channel that remotes with firmware v4.6 or older know |

After changing it, change the other copy of the file too, then flash the collar **and** all remotes.

Both channels are for Europe; other regions need other settings. The 5 mW band 869.7–870 MHz has no transmit time limit (ERC/REC 70-03, entry h1.8), the other one allows 10 %. The collar and the remotes stay below 10 % on both, to leave room for each other.

A full state packet takes about half a second to send. That is why the state is coarser than over Bluetooth, is sent at most every 5 seconds, and is only sent while a remote is listening.

## Packets

Fields are separated by `|`. IDs are the 12 hex digits of the chip's MAC address. `mac` is an HMAC-SHA256 shortened to 64 bits.

| Packet | Direction | Purpose |
|---|---|---|
| `CP1\|MASTER\|collar\|n\|COLLAR\|nonce\|K/O\|mac` | collar → all | Beacon every 21-30 s. The nonce is new on each boot; K = private key, O = open |
| `CP1\|QUERY\|remote` | remote → collar | Search and keep-alive |
| `CP3\|CMD\|collar\|remote\|seq\|command\|mac` | remote → collar | Signed command, up to 4 tries |
| `CP3\|ACK\|collar\|remote\|seq\|status\|mac` | collar → remote | `OK`, `NOBRAIN` or `DENIED` |
| `CP2\|PET\|collar\|fields` | collar → all | Pet state, 22 comma-separated fields. The last one has a digit per numbered remote |
| `CP2\|DIAG\|collar\|fields` | collar → all | Sensor values, sent when a remote asks |
| `CP3\|POWER\|collar\|seq\|action\|except\|mac` | collar → all | Remotes `SHUTDOWN` or `REBOOT`, except the given ID (`-` = none). Sent twice |
| `CP1\|BYE\|remote` | remote → collar | This remote is being switched off. Not signed: it only changes the display |
| `CP1\|MASTER_LEAVING\|collar` | collar → all | The collar is going to sleep |
| `CP1\|CMD\|remote\|command` | remote → collar | Old v4.6 command, open network only |

Allowed commands: `STEALTH`, `COLLAR_LED`, `FLASHBANG`, `FIND`, `PET`, `GEAR`, `EAR`, `TAIL`, `DISPLAY`, `HAPTIC`, `VU`, `POWER`. The collar itself also handles `DIAG`, `SYNC`, `REMOTES|SHUTDOWN` and `REMOTES|REBOOT`. Rescue Wi-Fi is not available over LoRa.

UART lines between ESP32 and Orange Pi are listed at the top of `collarpet_esp32.ino`.

## Troubleshooting

The collar reports on its USB serial console, and `status.json` on the Orange Pi has a `lora` section.

| Message | Meaning |
|---|---|
| `BUSY never goes low` | Check BUSY, RESET, 3.3 V and GND |
| `SPI read .... instead of 1424` | Check MOSI, SCK, MISO and NSS |
| `transmit timed out, check DIO1` | The DIO1 wire is loose |
| `command with a wrong signature ignored` | Different key, or the collar has just restarted. The remote retries by itself |
| Remote shows `NEEDS KEY` | The collar has a key and this remote does not |

A missing or loose radio does not stop the collar. It tries again every 30 seconds, and every 5 minutes after several failures.

## Tests

`python tests/run_tests.py` checks the protocol and the Orange Pi side without any hardware. It needs a C++ compiler for the protocol part.

## UI philosophy

The normal remote screen is deliberately not a diagnostics display. Current goals are a large pet portrait, short state/event text, one compact LoRa strength indicator, contextual gear indicators and warnings only when they are genuinely useful.

Setup and engineering details belong in menus rather than occupying the normal screen.

## Hardware variants

The source deliberately retains compile-time display/hardware options because not every remote is guaranteed to be the same board revision.

## Remote numbers

Each remote can show its own number on the main screen and, larger, on the shutdown screen. List the remote IDs in `collarpet_secrets.h`, which Git ignores, in **both** sketch folders. The ID is the `node=` value in the boot log, and the position in the list is the number:

```cpp
#define COLLARPET_REMOTE_IDS "AAAAAAAAAAAA", "BBBBBBBBBBBB"
```

## Which remotes are there

LoRa is always on, and every remote reports to the collar every 21 to 30 seconds. The time is random, so that two radios never keep sending at the same moment. The collar tells all remotes the result, which the "Network" menu lists:

| Menu | Meaning |
|---|---|
| here | Heard within the last 120 seconds |
| LOST | Was here, then went silent: out of range, or its battery is empty |
| switched off | Said goodbye before it was switched off |
| not seen yet | Silent since the collar started |

The main screen only shows lost ones, for example `LOST 2 4`. Bluetooth is not used for this. It reaches less far, so a remote missing there could still be perfectly fine.

## Light sensor

"LEDs Collar" → "Light sensor" sets how much the room light changes the brightness of the collar's strip: `Off` (fixed brightness), `Low`, `Normal` or `High`. The percentage above it still sets the overall level. The Orange Pi saves both. The command is `COLLAR_LED|AMBIENT|<OFF/LOW/NORMAL/HIGH>`, and the Pi passes it on as `LEDAMBIENT <mode>`.
