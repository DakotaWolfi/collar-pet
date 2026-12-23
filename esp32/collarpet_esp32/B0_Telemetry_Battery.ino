// ============================================================================
// B0 Telemetry Battery
// CollarPet ESP32-S3
// ============================================================================

// ---------------- Telemetry ----------------

const char *motionClassName() {
  switch (motionClass) {
    case MOTION_NOTICEABLE: return "NOTICEABLE";
    case MOTION_STRONG: return "STRONG";
    case MOTION_SUDDEN: return "SUDDEN";
    default: return "NORMAL";
  }
}

// Battery divider: pack+ -- 200k -- GPIO4 -- 100k -- GND.
// 1uF from GPIO4 to GND. Voltage-only SOC is an estimate for a 2S Li-ion pack.
static constexpr float BATTERY_DIVIDER_RATIO = (RES_Bat_V_Top + RES_Bat_V_Bottom) / RES_Bat_V_Bottom;
static constexpr float BATTERY_CALIBRATION = 1.0f; // measured pack volts / reported volts
static constexpr uint32_t BATTERY_SAMPLE_MS = 10;
static constexpr uint32_t BATTERY_REPORT_MS = 2000;
static constexpr uint8_t BATTERY_SAMPLES = 16;
static constexpr float BATTERY_MIN_VALID_V = 6.00f; // 2S pack: below 3.00 V/cell is not a valid operating pack voltage
static constexpr float BATTERY_MAX_VALID_V = 8.80f; // allows measurement tolerance above 8.40 V full charge
static constexpr uint32_t BATTERY_PRESENCE_TEST_MS = 1000;
float batteryVoltage = 0.0f;
int batteryPercent = -1;
bool batteryPresent = false;
bool batteryValid = false;
bool batterySampleReady = false;

int estimateBatteryPercent(float packV) {
  const float volts[] = {3.00f,3.30f,3.50f,3.60f,3.70f,3.80f,3.90f,4.00f,4.10f,4.20f};
  const int percent[] = {0,5,10,20,35,55,75,85,95,100};
  const float cellV = packV / 2.0f;
  if (cellV <= volts[0]) return 0;
  for (int i=1;i<10;++i) {
    if (cellV <= volts[i]) return (int)lroundf(percent[i-1]+(percent[i]-percent[i-1])*(cellV-volts[i-1])/(volts[i]-volts[i-1]));
  }
  return 100;
}

bool readBatteryPhysicalPresence() {
  // Normal state is MOSFET ON so both GND pogo pins share current.
  // Briefly open only GND pogo #2. If a battery is fitted, its two GND pads
  // remain connected together internally and BAT_DETECT is still pulled LOW
  // through GND pogo #1. With no battery, the external 100k pull-up wins.
  digitalWrite(PIN_BAT_GND_SW, LOW);
  delayMicroseconds(500);
  const bool present = (digitalRead(PIN_BAT_DETECT) == LOW);
  digitalWrite(PIN_BAT_GND_SW, HIGH);
  return present;
}

void serviceBattery(uint32_t now) {
  static uint32_t lastSample = 0;
  static uint32_t lastPresenceTest = 0;
  static uint32_t sumMv = 0;
  static uint8_t count = 0;

  if (now-lastPresenceTest >= BATTERY_PRESENCE_TEST_MS) {
    lastPresenceTest=now;
    batteryPresent=readBatteryPhysicalPresence();
  }

  if (now-lastSample < BATTERY_SAMPLE_MS) return;
  lastSample=now;
  sumMv+=analogReadMilliVolts(PIN_Bat_V);
  if (++count < BATTERY_SAMPLES) return;

  const float adcMv=sumMv/(float)BATTERY_SAMPLES;
  sumMv=0;count=0;
  const float measured=adcMv*0.001f*BATTERY_DIVIDER_RATIO*BATTERY_CALIBRATION;
  batterySampleReady=true;
  batteryVoltage=measured;

  // 'present' comes only from the physical pogo test.
  // 'valid' means the ADC reading is a plausible 2S Li-ion pack voltage.
  batteryValid = adcMv < 3000.0f && measured >= BATTERY_MIN_VALID_V && measured <= BATTERY_MAX_VALID_V;
  batteryPercent = batteryValid ? estimateBatteryPercent(measured) : -1;
}

void sendBatteryTelemetry() {
  // BAT <pack-volts> <percent|-1> <present0/1> <valid0/1>
  if (!batterySampleReady) return;
  PiSerial.printf("BAT %.3f %d %d %d\n",batteryVoltage,batteryPercent,batteryPresent?1:0,batteryValid?1:0);
  lastPiTxMs=millis();
  Serial.printf("[PI TX] BAT %.3f %d %d %d\n",batteryVoltage,batteryPercent,batteryPresent?1:0,batteryValid?1:0);
}

void sendSensorTelemetry() {
  PiSerial.printf("SENS %.1f %.2f %.2f\n", lightLux, tempC, pressureHpa);
  lastPiTxMs = millis();
  Serial.printf("[PI TX] SENS %.1f %.2f %.2f\n", lightLux, tempC, pressureHpa);
}

void sendIMUTelemetry() {
  PiSerial.printf(
    "IMU %.3f %.3f %.3f %.2f %.2f %.2f %.2f %d %s\n",
    ax, ay, az, gx, gy, gz, motionScore, moving ? 1 : 0, motionClassName()
  );
  lastPiTxMs = millis();
  Serial.printf(
    "[PI TX] IMU %.3f %.3f %.3f %.2f %.2f %.2f %.2f %d %s\n",
    ax, ay, az, gx, gy, gz, motionScore, moving ? 1 : 0, motionClassName()
  );
}

void sendGPSTelemetry() {
  bool fresh = millis() - gps.lastUpdateMs < 4000;
  bool valid = fresh && gps.fix;

  PiSerial.printf(
    "GPS %d %.7f %.7f %.2f %d %.2f %.1f\n",
    valid ? 1 : 0,
    gps.lat,
    gps.lon,
    gps.speedKmh,
    gps.sats,
    gps.hdop,
    gps.altitudeM
  );
  lastPiTxMs = millis();
  Serial.printf(
    "[PI TX] GPS %d %.7f %.7f %.2f %d %.2f %.1f\n",
    valid ? 1 : 0,
    gps.lat,
    gps.lon,
    gps.speedKmh,
    gps.sats,
    gps.hdop,
    gps.altitudeM
  );
}


void sendPulseTelemetry() {
  if (!ppgOK) {
    PiSerial.println("PULSE 0 0.0 0 0 0");
    lastPiTxMs = millis();
    return;
  }

  PiSerial.printf(
    "PULSE %d %.1f %.0f %lu %lu\n",
    pulseContact ? 1 : 0,
    pulseBPM,
    pulseQuality,
    (unsigned long)pulseIR,
    (unsigned long)pulseRed
  );
  lastPiTxMs = millis();

  Serial.printf(
    "[PI TX] PULSE %d %.1f %.0f %lu %lu\n",
    pulseContact ? 1 : 0,
    pulseBPM,
    pulseQuality,
    (unsigned long)pulseIR,
    (unsigned long)pulseRed
  );
}

void sendLinkTelemetry() {
  uint32_t now = millis();

  long age = -1;
  if (lastPiMessageMs != 0) {
    age = (long)(now - lastPiMessageMs);
  }

  int active = 0;
  for (int i = 0; i < MAX_RF_DEVICES; ++i) {
    if (rf[i].used) active++;
  }

  PiSerial.printf(
    "LINK hs=%d fs=%d rx=%lu ping=%lu device=%lu age=%ld active=%d last=%s\n",
    piHandshake ? 1 : 0,
    failsafe ? 1 : 0,
    (unsigned long)piRxLineCount,
    (unsigned long)piPingCount,
    (unsigned long)piDeviceCount,
    age,
    active,
    lastPiCommand.c_str()
  );
}

