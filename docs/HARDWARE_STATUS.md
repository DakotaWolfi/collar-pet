# Hardware status

CollarPet is currently between proof-of-concept hardware and a proper integrated PCB revision.

The current physical build still relies heavily on development boards, perfboard, wiring and stacked modules. It proves the architecture, but it urgently wants to become a proper PCB.

## LoRa module

**Repaired (2026-12-23):** the first HT-RA62 answered on SPI but never understood a command, although its wiring measured fine. A replacement module worked at once, so test a module before gluing it in. A loose SCL lead (GPIO 9) had also cut off the BMP280, IMU and DRV2605; all three are detected again. If the collar's radio ever fails, a remote connected over Bluetooth acts as the bridge for the others.

The collar now has an HT-RA62 (SX1262) LoRa module on the ESP32-S3. It is hand-wired, see the [pin map](ESP32_COPROCESSOR.md#pin-map). The published schematics and PCB files do not include it yet.

For the first integrated PCB:

- give LoRa DIO1 and RESET pins other than GPIO 43/44, the ESP32's boot serial port
- reserve two pins for an optional GPS
- keep the antenna away from the battery, the Orange Pi and the LED wiring
- use a locking connector for the ESP32 to Orange Pi link; on the prototype a loose cable broke it, and it is now fixed with hot glue

## Published files

The repository contains the current schematic PDF and EasyEDA source/design files that are suitable for public distribution.

## Open-hardware licensing direction

The intended hardware license is CERN Open Hardware Licence Version 2 — Strongly Reciprocal (`CERN-OHL-S-2.0`).

Third-party artwork is not part of the open-hardware source. Eurofurence 31 silkscreen artwork used on a private prototype revision is being removed from public hardware files rather than being relicensed without permission.

The goal is for the published PCB source to contain only material that can legitimately be distributed under the selected hardware license.

## Current prototype photos

These photos document the current development hardware and mechanical assembly. They show rough prototype construction, not a finished enclosure or production PCB.

Overall sensor/display board view:

![Current CollarPet sensor and display prototype](images/collarpet-sensor-board-top-overview.png)

Stacking/wiring side view:

![CollarPet prototype side stack and wiring](images/collarpet-prototype-side-stack-and-wiring.png)

SBC cooling arrangement in UV-5R style donor shell:

![Orange Pi cooling inside UV-5R style shell](images/collarpet-orange-pi-cooling-uv5r-shell.png)

Prototype parts layout:

![CollarPet prototype parts layout](images/collarpet-prototype-parts-layout.png)

Technical close-up of sensor/LED/microphone area:

![Sensor board close-up with BH1750 and microphone breakout](images/collarpet-sensor-board-nvidia-bh1750-mic-closeup.png)

Note: the visible NVIDIA package on the prototype is a salvaged physical package detail used in prototype construction context; do not treat this image alone as evidence of an onboard functional GPU.

Development bench context (prototype + PT35 + the physically separate GPU gag component):

![CollarPet bench overview with PT35 and GPU prototype gag](images/collarpet-bench-overview-pt35-gpu-prototype.png)
