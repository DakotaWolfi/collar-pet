// CollarPet ESP32-S3 Controller - modular firmware
/*
  ==================================

  Pinout:
    SDA          GPIO 8
    SCL          GPIO 9
    WS2812       GPIO 10
    Pi UART TX   GPIO 1 -> Pi RX
    Pi UART RX   GPIO 2 <- Pi TX
    battery      GPIO 4, GND switch GPIO 5, detect GPIO 3

    HT-RA62 LoRa (SX1262):
    MOSI         GPIO 11
    SCK          GPIO 12
    MISO         GPIO 13
    NSS          GPIO 6
    BUSY         GPIO 7
    DIO1         GPIO 43 (board label TX)
    RESET        GPIO 44 (board label RX)

    GPS is not fitted. It used GPIO 11/12 before the LoRa module.

  Board setting:
    USB CDC On Boot must be Enabled. Otherwise Serial uses GPIO 43/44.

  Libraries:
    Adafruit NeoPixel
    RadioLib

  Pi -> ESP commands:
    PING
    STEALTH 0
    STEALTH 1
    MOOD IDLE
    HAPTIC CLICK
    HAPTIC FOX
    HAPTIC PURR
    DEVICE 9EB05310 BADGE -36
    DEVICE 01000000 FOX -57
    DEVICE_LOST 9EB05310
    CLEAR_DEVICES
    VU <level0-255> <peak0-255> <music_conf0-100>
    VU_OFF
    VU_PALETTE AUTO|CLASSIC|OCEAN|SUNSET|PLASMA|MONO|FIRE|ICE|RAINBOW
    LEDAMBIENT OFF|LOW|NORMAL|HIGH     light sensor strength
    LORA_PET <CP2|PET fields>
    LORA_DIAG <version>,<BLE density>,<EF devices>
    LORA_REMOTES SHUTDOWN|REBOOT

  ESP -> Pi:
    READY <version>
    PONG
    BAT <pack-volts> <percent|-1> <present0/1> <valid0/1>
    SENS <lux> <tempC> <hPa>
    IMU <ax> <ay> <az> <gx> <gy> <gz> <motionScore> <moving>
    GPS <fix> <lat> <lon> <kmh> <sats> <hdop> <alt_m>
    PULSE <contact> <bpm> <quality> <ir> <red>
    EVENT SHAKE|FIDGET|JOLT, EVENT PAT|BOOP|SCRITCH <strength in g>
    LORA_CMD <remote> <rssi> <command>
    LORA_STATUS <ok> <remotes> <weakest rssi> <private key> <airtime left %> <radio error>
*/

#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_NeoPixel.h>
#include <SPI.h>
#include <RadioLib.h>
#include <bootloader_random.h>
#include <driver/gpio.h>
#include <esp_sleep.h>
#include "collarpet_lora.h"
#include "collarpet_pat.h"

#if !ARDUINO_USB_CDC_ON_BOOT
#error "Set Tools > USB CDC On Boot > Enabled. Otherwise Serial drives GPIO 43/44, which are LoRa DIO1 and RESET."
#endif

void sendLinkTelemetry();

// --------------------------------------------------------------------------
// Types declared early because Arduino's .ino preprocessor auto-generates
// function prototypes before later declarations.
// --------------------------------------------------------------------------

enum DeviceType : uint8_t {
  DEV_NONE,
  DEV_BADGE,
  DEV_FOX
};

enum MoodId : uint8_t {
  MOOD_IDLE,
  MOOD_SLEEP,
  MOOD_SLEEPY,
  MOOD_CURIOUS,
  MOOD_LISTENING,
  MOOD_SEARCHING,
  MOOD_HAPPY,
  MOOD_SOCIAL,
  MOOD_CONTENT,
  MOOD_ANNOYED,
  MOOD_SUSPICIOUS,
  MOOD_STARTLED,
  MOOD_OVERWHELMED,
  MOOD_CONFUSED,
  MOOD_SMUG,
  MOOD_TRACKING,
  MOOD_FOXFOUND,
  MOOD_UNKNOWN
};

enum LoRaSend : uint8_t { LORA_SENT, LORA_WAIT, LORA_NO_AIRTIME };

struct RFDevice {
  bool used = false;
  uint32_t id = 0;
  DeviceType type = DEV_NONE;
  int rssi = -100;
  uint32_t lastUpdateMs = 0;
  uint32_t birthOrder = 0;
};


static constexpr int PIN_SDA = 8;
static constexpr int PIN_SCL = 9;
static constexpr int PIN_LED = 10;
static constexpr int PIN_STATUS_LED = 48;  // onboard WS2812 on S3 SuperMini

// HT-RA62 LoRa module (SX1262)
static constexpr int PIN_LORA_MOSI = 11;
static constexpr int PIN_LORA_SCK = 12;
static constexpr int PIN_LORA_MISO = 13;
static constexpr int PIN_LORA_NSS = 6;
static constexpr int PIN_LORA_BUSY = 7;
static constexpr int PIN_LORA_DIO1 = 43;
static constexpr int PIN_LORA_RST = 44;

// No GPS is fitted. The old GPS pins (11/12) now belong to the LoRa module.
// To add one again, wire it to free pins (17/18 are only pads on the back of
// an S3 SuperMini), set them here and set ENABLE_GPS to 1.
#define ENABLE_GPS 0
static constexpr int PIN_GPS_TX = 17;
static constexpr int PIN_GPS_RX = 18;

// Written out in full: a helper function here would make Arduino insert its
// generated prototypes before the types further down are declared.
static_assert(PIN_GPS_TX > 13 && PIN_GPS_RX > 13 &&
              PIN_GPS_TX != PIN_LORA_DIO1 && PIN_GPS_RX != PIN_LORA_DIO1 &&
              PIN_GPS_TX != PIN_LORA_RST && PIN_GPS_RX != PIN_LORA_RST,
              "GPS pins collide with the LoRa module or another device (GPIO 1-13 are all in use)");

static constexpr int PIN_PI_TX = 1;   // explicit numbered GPIO for Pi UART TX
static constexpr int PIN_PI_RX = 2;   // explicit numbered GPIO for Pi UART RX
static constexpr int PIN_Bat_V = 4;   // battery divider ADC
static constexpr int PIN_BAT_GND_SW = 5; // SiS412DN gate: HIGH=second GND pogo connected, LOW=isolated for presence test
static constexpr int PIN_BAT_DETECT = 3; // second GND pogo sense; external 100k pull-up to 3V3
// Prototype bring-up note: BAT_DETECT sense-path resistor was changed from
// 10k to 270R after the 10k value failed to pull the input reliably LOW.
// A poor sensing-ground connection was also found and repaired.
static constexpr float RES_Bat_V_Top = 200000.0f;   // explicit numbered GPIO for Battery Voltage Measuring
static constexpr float RES_Bat_V_Bottom = 100000.0f;   // explicit numbered GPIO for Battery Voltage Measuring


HardwareSerial GPSSerial(1);
HardwareSerial PiSerial(2);
// The wire that answers: the UART, or USB as the emergency replacement.
Stream *piLink = &PiSerial;

static constexpr uint32_t GPS_BAUD = 9600;
static constexpr uint32_t PI_BAUD = 115200;

// One source of truth for every banner/READY/HELLO packet.
static constexpr const char *FIRMWARE_VERSION = "2.11.0";
static constexpr const char *FIRMWARE_NAME = "CollarPet ESP32-S3 Controller";

static constexpr uint8_t ADDR_DRV2605 = 0x5A;

// Runtime-selected sensor addresses. 0 means not detected.
uint8_t addrBH1750 = 0;
uint8_t addrBMP280 = 0;

static constexpr int LED_COUNT = 30;
static constexpr uint8_t LED_BRIGHTNESS = 96;  // 100% software ceiling
static constexpr int LED_MIN_PERCENT = 20;      // non-stealth output floor
static constexpr uint32_t LED_FRAME_MS = 20;

bool vuMode = false;
uint8_t vuLevel = 0;
uint8_t vuPeak = 0;
uint8_t vuMusicConfidence = 0;
uint32_t vuLastUpdateMs = 0;
static constexpr uint32_t VU_TIMEOUT_MS = 700;

enum VUPalette : uint8_t {
  VU_PALETTE_AUTO = 0,
  VU_PALETTE_CLASSIC,
  VU_PALETTE_OCEAN,
  VU_PALETTE_SUNSET,
  VU_PALETTE_PLASMA,
  VU_PALETTE_MONO,
  VU_PALETTE_FIRE,
  VU_PALETTE_ICE,
  VU_PALETTE_RAINBOW
};

VUPalette vuPalette = VU_PALETTE_AUTO;

int userLedPercent = 100;

// How much the light sensor changes the brightness of the strip (LEDAMBIENT).
enum AmbientMode : uint8_t { AMBIENT_OFF, AMBIENT_LOW, AMBIENT_NORMAL, AMBIENT_HIGH };
AmbientMode ambientMode = AMBIENT_NORMAL;
static constexpr float AMBIENT_FULL = 0.75f;         // scale in bright light, and always with OFF
static constexpr float AMBIENT_SMOOTH_MS = 1500.0f;

enum FlashbangMode : uint8_t {
  FLASHBANG_NONE = 0,
  FLASHBANG_WHITE = 1,
  FLASHBANG_COLOR = 2
};

FlashbangMode flashbangMode = FLASHBANG_NONE;
uint32_t flashbangStartMs = 0;
uint32_t flashbangUntilMs = 0;

// Explicit "find collar" mode from the remote. This is intentionally obvious
// and short-lived: alternating cyan/white light plus repeated strong buzzes.
uint32_t findUntilMs = 0;
uint32_t lastFindBuzzMs = 0;

Adafruit_NeoPixel pixels(LED_COUNT, PIN_LED, NEO_GRB + NEO_KHZ800);
Adafruit_NeoPixel statusPixel(1, PIN_STATUS_LED, NEO_GRB + NEO_KHZ800);

static constexpr uint32_t SENSOR_FAST_MS = 50;
static constexpr uint32_t SENSOR_SLOW_MS = 1000;
static constexpr uint32_t SENSOR_REPROBE_MS = 10000;
static constexpr uint32_t TELEMETRY_IMU_MS = 200;
static constexpr uint32_t TELEMETRY_SENS_MS = 1000;
static constexpr uint32_t GPS_REPORT_MS = 1000;
static constexpr uint32_t PULSE_REPORT_MS = 1000;
static constexpr uint32_t PI_WAITING_MS = 5000;       // link quiet -> patiently wait for Linux
static constexpr uint32_t PI_FAILSAFE_MS = 60000;      // only call it a real failure after 60 s
// E-paper refreshes and network/NTP checks can block the Linux startup
// sequence for several seconds. While BOOT mode is explicitly active,
// allow a much longer heartbeat gap. Normal pet operation remains strict.
static constexpr uint32_t PI_BOOT_FAILSAFE_MS = 30000;
static constexpr uint32_t HELLO_INTERVAL_MS = 1000;
static constexpr uint32_t DEVICE_STALE_MS = 12000;
static constexpr uint32_t DEVICE_SLOT_GRACE_MS = 30000;
static constexpr uint32_t HAPTIC_STARTUP_SUPPRESS_MS = 10000;


// --------------------------------------------------------------------------
// Shared runtime state
// Declared early because status/debug helpers reference these variables.
// --------------------------------------------------------------------------

bool stealth = false;
bool failsafe = false;
bool waitingForPi = true;   // power-up starts in "brain not here yet", not panic/failsafe
bool piHandshake = false;
uint32_t lastPiMessageMs = 0;
uint32_t piLinkLostSinceMs = 0;
uint32_t lastHelloTxMs = 0;

// Startup / wake animation state.
// Declared here so every helper below can see it.
bool bootMode = false;
int bootProgress = 0;

bool wakeAnimation = false;
uint32_t wakeAnimationStartMs = 0;
static constexpr uint32_t WAKE_ANIMATION_MS = 3200;

// Explicit Linux reboot state.
bool rebootMode = false;
uint32_t rebootModeStartMs = 0;

// Two-phase startup handoff:
// BOOT FINISH -> immediate BOOT_ACK FINISH
// animation completes -> BOOT_READY
bool bootFinishPending = false;
uint32_t piRxLineCount = 0;
uint32_t piPingCount = 0;
uint32_t piDeviceCount = 0;
String lastPiCommand = "NONE";

// UART diagnostics must be declared before sensor/gesture helpers,
// because those helpers can emit EVENT messages to the Pi.
uint32_t lastPiRxMs = 0;
uint32_t lastPiTxMs = 0;

// 50_Haptics.ino, needed earlier by the pats in 40_IMU.ino
extern bool drv2605OK;
extern uint32_t lastHapticMs;


static inline float clampf(float v, float lo, float hi) {
  if (v < lo) return lo;
  if (v > hi) return hi;
  return v;
}

bool i2cRead(uint8_t addr, uint8_t reg, uint8_t *buf, size_t n) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;

  size_t got = Wire.requestFrom((int)addr, (int)n);
  if (got != n) return false;

  for (size_t i = 0; i < n; ++i) buf[i] = Wire.read();
  return true;
}

bool i2cWrite8(uint8_t addr, uint8_t reg, uint8_t value) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

bool i2cProbe(uint8_t addr) {
  Wire.beginTransmission(addr);
  return Wire.endTransmission() == 0;
}

int16_t s16le(uint8_t lo, uint8_t hi) {
  return (int16_t)((uint16_t)lo | ((uint16_t)hi << 8));
}
