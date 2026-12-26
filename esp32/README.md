# CollarPet ESP32-S3 coprocessor firmware

Open `collarpet_esp32/collarpet_esp32.ino` in the Arduino IDE. The other `.ino` files in the folder open as tabs.

## Build settings

- ESP32 board package 3.3.7, board "Waveshare ESP32-S3-Matrix"
- **USB CDC On Boot: Enabled.** This is required, the build stops without it
- Libraries: Adafruit NeoPixel, RadioLib 7.7.1

For signed remote commands, run `python tools/make_lora_key.py` once before flashing. See [Remote network](../docs/REMOTE_NETWORK.md).

## Files

| File | Responsibility |
|---|---|
| `collarpet_esp32.ino` | Pin map, shared state, UART protocol overview |
| `10_LightSensor.ino` | BH1750 |
| `20_PulseSensor.ino` | MAX30100/MAX30102 pulse sensor |
| `30_Barometer.ino` | BMP280 |
| `40_IMU.ino` | BMI160 / MPU6500 |
| `50_Haptics.ino` | DRV2605 and LRA |
| `60_GPS.ino` | GPS, switched off with `ENABLE_GPS 0` |
| `70_StatusLED.ino` | Onboard status LED |
| `80_RFDevices.ino` | Badge/fox device tracking |
| `90_LEDEngine.ino` | Moods, VU palettes, boot animations |
| `A0_Protocol.ino` | Commands from the Orange Pi |
| `B0_Telemetry_Battery.ino` | Telemetry and battery |
| `B5_LoRa.ino` | LoRa node for the remotes |
| `C0_MainLoop.ino` | `setup()` and `loop()` |
| `collarpet_pat.h` | Detects pats, boops and scritches, testable on a PC |
| `collarpet_lora.h` | LoRa protocol, identical to the copy in `remote/collarpet_remote/` |

Wiring: [ESP32-S3 coprocessor](../docs/ESP32_COPROCESSOR.md#pin-map).
