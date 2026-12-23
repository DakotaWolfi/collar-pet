# ESP32-S3 coprocessor

The ESP32-S3 is a deliberate part of the architecture, not a temporary substitute for Linux GPIO.

Linux handles high-level processing. The ESP32-S3 handles timing-sensitive and hardware-facing work such as LEDs, haptics, sensors, the LoRa radio and local inputs.

## Pin map

This is the wiring of the current prototype (ESP32-S3 SuperMini). The pins are defined in `esp32/collarpet_esp32/collarpet_esp32.ino`.

| GPIO | Function |
|---|---|
| 1 | UART TX → Orange Pi RX |
| 2 | UART RX ← Orange Pi TX |
| 3 | Battery detect (second GND pogo pin) |
| 4 | Battery voltage, 200 kΩ / 100 kΩ divider |
| 5 | Battery GND switch (SiS412DN gate) |
| 6 | LoRa NSS |
| 7 | LoRa BUSY |
| 8 | I2C SDA |
| 9 | I2C SCL |
| 10 | WS2812 LEDs |
| 11 | LoRa MOSI |
| 12 | LoRa SCK |
| 13 | LoRa MISO |
| 43 (board label TX) | LoRa DIO1 |
| 44 (board label RX) | LoRa RESET |
| 48 | Onboard status LED |

GPIO 1–13 are now all in use.

### HT-RA62 LoRa module

| ESP32-S3 | HT-RA62 |
|---|---|
| GPIO 11 | MOSI |
| GPIO 12 | SCK |
| GPIO 13 | MISO |
| GPIO 6 | NSS |
| GPIO 7 | BUSY |
| GPIO 43 (TX) | DIO1 |
| GPIO 44 (RX) | RESET |
| 3.3 V | VCC |
| GND | GND |

Connect an antenna before powering the module: transmitting without one can damage it.

**GPIO 43 and 44 are also the ESP32's default serial port.** Two things follow from that:

- Set **Tools → USB CDC On Boot → Enabled** in the Arduino IDE. Otherwise the serial console drives the DIO1 and RESET lines. The firmware refuses to compile with the wrong setting.
- The chip's boot ROM still prints a short message on GPIO 43 at every reset, while the radio may be driving the same wire. The firmware switches the pin to an input and resets the radio as its very first step, which keeps this short. A series resistor of about 330 Ω to 1 kΩ in the DIO1 line would limit the current as well; the potted prototype does not have one. For the PCB, use other pins.

What the radio does: [Remote network](REMOTE_NETWORK.md).

### GPS

No GPS is fitted. It used GPIO 11 and 12, which now belong to the LoRa module. The code is still there behind `ENABLE_GPS`. To add a GPS again, use free pins such as GPIO 17 and 18, which are pads on the back of the SuperMini.

### Battery detect

The resistor in the battery detect path was changed from 10 kΩ to 270 Ω, and a bad sensing-ground connection was repaired. With 10 kΩ, a fitted battery was not detected reliably.

## Pi link

The prototype uses a UART link between the Orange Pi and ESP32-S3. The Linux side serialises outgoing traffic so concurrent high-level tasks do not write over one another.

The protocol is intentionally lightweight: the ESP32 does not need the whole CollarPet state model, only hardware-oriented commands and compact telemetry messages.

### Emergency link over USB

If a UART wire comes loose, connect the Orange Pi to the USB port of the ESP32-S3. Nothing has to be flashed or configured: after about 12 seconds without an answer, the Orange Pi tries the USB port, and the ESP32 answers on whichever wire the Orange Pi says hello on. When the cable is removed, the Orange Pi goes back to the UART.

The USB cable also connects the 5 V lines of both boards. If they have separate supplies, use a cable without the 5 V wire.

## Why keep both processors?

The split provides a useful failure boundary and keeps future SBC revisions flexible. Linux-side changes do not require all real-time hardware drivers to be redesigned around a non-real-time OS.
