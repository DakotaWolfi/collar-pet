// ============================================================================
// 40 IMU
// CollarPet ESP32-S3
// ============================================================================

// ---------------- IMU auto-detection ----------------

enum IMUType : uint8_t {
  IMU_NONE = 0,
  IMU_BMI160,
  IMU_MPU6500
};

IMUType imuType = IMU_NONE;
uint8_t imuAddr = 0;
bool imuOK = false;
float ax = 0, ay = 0, az = 1;
float gx = 0, gy = 0, gz = 0;
float motionScore = 0;
bool moving = false;

enum MotionClass : uint8_t { MOTION_NORMAL = 0, MOTION_NOTICEABLE = 1, MOTION_STRONG = 2, MOTION_SUDDEN = 3 };
MotionClass motionClass = MOTION_NORMAL;

uint32_t gestureWindowStartMs = 0;
uint32_t lastGesturePeakMs = 0;
uint32_t lastGestureEventMs = 0;
int gesturePeakCount = 0;
int gestureSignFlips = 0;
int lastDominantSign = 0;
static constexpr uint32_t GESTURE_COOLDOWN_MS = 4000;

const char *imuTypeName() {
  switch (imuType) {
    case IMU_BMI160: return "BMI160";
    case IMU_MPU6500: return "MPU6500";
    default: return "NONE";
  }
}

bool beginBMI160(uint8_t addr) {
  uint8_t id = 0;
  if (!i2cRead(addr, 0x00, &id, 1) || id != 0xD1) return false;
  if (!i2cWrite8(addr, 0x7E, 0xB6)) return false;
  delay(120);
  if (!i2cWrite8(addr, 0x7E, 0x11)) return false;
  delay(50);
  if (!i2cWrite8(addr, 0x7E, 0x15)) return false;
  delay(80);
  i2cWrite8(addr, 0x40, 0x28);
  i2cWrite8(addr, 0x41, 0x03); // +/-2 g
  i2cWrite8(addr, 0x42, 0x28);
  i2cWrite8(addr, 0x43, 0x03); // +/-250 dps
  return true;
}

// ---------------- Pats ----------------
// No interrupt pin is connected, and none is needed: the MPU6500 collects 500
// samples per second in its own 512 byte memory, which is enough for 170 ms.
// The loop fetches them in batches, so LEDs and LoRa cannot make it miss a pat.

static constexpr uint32_t KNOCK_READ_MS = 12;
static constexpr uint32_t HAPTIC_QUIET_MS = 1500;   // the collar shakes itself
cppat::Detector patDetector;
float slowX = 0, slowY = 0, slowZ = 1;              // smoothed, for the older motion code
uint32_t patLogUntilMs = 0;                         // "PATLOG <seconds>" on USB: raw samples
uint32_t knockLostCount = 0;

void knockFifoReset(uint8_t addr) {
  i2cWrite8(addr, 0x6A, 0x00);
  i2cWrite8(addr, 0x6A, 0x04);  // empty it
  i2cWrite8(addr, 0x6A, 0x40);  // and go
}

void servicePats(uint32_t now) {
  static uint32_t lastRead = 0;
  if (!imuOK || imuType != IMU_MPU6500 || now - lastRead < KNOCK_READ_MS) return;
  lastRead = now;

  uint8_t c[2];
  if (!i2cRead(imuAddr, 0x72, c, 2)) return;
  int bytes = ((c[0] & 0x1F) << 8) | c[1];
  if (bytes > 500) {             // full: the samples no longer start at byte 0
    knockFifoReset(imuAddr);
    knockLostCount++;
    if (patLogUntilMs) Serial.println("[RAW] LOST");
    return;
  }
  const bool raw = patLogUntilMs && (int32_t)(patLogUntilMs - now) > 0;
  if (!raw) patLogUntilMs = 0;
  const bool shaking = drv2605OK && lastHapticMs != 0 && now - lastHapticMs < HAPTIC_QUIET_MS;

  uint8_t d[120];
  for (int left = bytes / 6; left > 0;) {
    const int n = min(left, 20);
    if (!i2cRead(imuAddr, 0x74, d, n * 6)) { knockFifoReset(imuAddr); return; }
    left -= n;
    String line = raw ? (shaking ? "[RAW] B" : "[RAW] ") : "";
    for (int i = 0; i < n; ++i) {
      const uint8_t *p = d + i * 6;
      const int16_t rx = (int16_t)((p[0] << 8) | p[1]), ry = (int16_t)((p[2] << 8) | p[3]), rz = (int16_t)((p[4] << 8) | p[5]);
      const float x = rx / 4096.0f, y = ry / 4096.0f, z = rz / 4096.0f;
      slowX += (x - slowX) * 0.42f; slowY += (y - slowY) * 0.42f; slowZ += (z - slowZ) * 0.42f;   // 44 Hz
      if (raw) { line += rx; line += ','; line += ry; line += ','; line += rz; line += ';'; }
      const auto found = patDetector.add(x, y, z, shaking);
      if (found == cppat::Detector::NOTHING) continue;
      static const char *const NAMES[] = {"", "knock", "PAT", "BOOP", "SCRITCH"};
      const bool knock = found == cppat::Detector::KNOCK;
      Serial.printf("[PAT] %s %.2fg (last knock %dms up=%.2f side=%.2f)\n", NAMES[found],
                    knock ? patDetector.last.peak : patDetector.strength,
                    patDetector.last.ms, patDetector.last.up, patDetector.last.side);
      if (!knock) {
        PiSerial.printf("EVENT %s %.2f\n", NAMES[found], patDetector.strength);
        lastPiTxMs = now;
        lastGestureEventMs = now;   // the same movement is not a JOLT or SHAKE too
      }
    }
    if (raw) Serial.println(line);
  }
}

bool beginMPU6500(uint8_t addr) {
  uint8_t id = 0;
  if (!i2cRead(addr, 0x75, &id, 1) || id != 0x70) return false;
  if (!i2cWrite8(addr, 0x6B, 0x80)) return false; // reset
  delay(100);
  if (!i2cWrite8(addr, 0x6B, 0x01)) return false; // wake, PLL
  delay(20);
  i2cWrite8(addr, 0x1A, 0x03); // DLPF
  i2cWrite8(addr, 0x1B, 0x00); // gyro +/-250 dps
  i2cWrite8(addr, 0x1C, 0x10); // accel +/-8 g, a pat is short but strong
  i2cWrite8(addr, 0x1D, 0x01); // accel DLPF 184 Hz
  i2cWrite8(addr, 0x19, 0x01); // 1 kHz / 2 = cppat::RATE_HZ
  i2cWrite8(addr, 0x23, 0x08); // acceleration into the FIFO
  knockFifoReset(addr);
  return true;
}

bool imuBeginAuto() {
  imuType = IMU_NONE;
  imuAddr = 0;
  const uint8_t candidates[] = {0x68, 0x69};

  for (uint8_t addr : candidates) {
    if (!i2cProbe(addr)) continue;

    uint8_t id = 0;
    if (i2cRead(addr, 0x75, &id, 1) && id == 0x70 && beginMPU6500(addr)) {
      imuType = IMU_MPU6500;
      imuAddr = addr;
      return true;
    }

    if (i2cRead(addr, 0x00, &id, 1) && id == 0xD1 && beginBMI160(addr)) {
      imuType = IMU_BMI160;
      imuAddr = addr;
      return true;
    }
  }
  return false;
}

bool imuReadRaw() {
  if (imuType == IMU_BMI160) {
    uint8_t d[12];
    if (!i2cRead(imuAddr, 0x0C, d, 12)) return false;
    gx = s16le(d[0], d[1]) / 131.2f;
    gy = s16le(d[2], d[3]) / 131.2f;
    gz = s16le(d[4], d[5]) / 131.2f;
    ax = s16le(d[6], d[7]) / 16384.0f;
    ay = s16le(d[8], d[9]) / 16384.0f;
    az = s16le(d[10], d[11]) / 16384.0f;
    return true;
  }

  if (imuType == IMU_MPU6500) {
    uint8_t d[14];
    if (!i2cRead(imuAddr, 0x3B, d, 14)) return false;
    auto be16 = [](uint8_t hi, uint8_t lo) -> int16_t { return (int16_t)(((uint16_t)hi << 8) | lo); };
    // Smoothed and limited like the +/-2 g reading that the thresholds were made for.
    ax = clampf(slowX, -2.0f, 2.0f);
    ay = clampf(slowY, -2.0f, 2.0f);
    az = clampf(slowZ, -2.0f, 2.0f);
    gx = be16(d[8], d[9]) / 131.0f;
    gy = be16(d[10], d[11]) / 131.0f;
    gz = be16(d[12], d[13]) / 131.0f;
    return true;
  }

  return false;
}

bool imuRead() {
  if (!imuReadRaw()) return false;

  float amag = sqrtf(ax * ax + ay * ay + az * az);
  float gdelta = fabsf(amag - 1.0f);
  float gmag = sqrtf(gx * gx + gy * gy + gz * gz);
  float instant = max(gdelta / 0.12f, gmag / 20.0f);
  motionScore = 0.22f * instant + 0.78f * motionScore;

  if (motionScore < 2.0f) motionClass = MOTION_NORMAL;
  else if (motionScore < 4.0f) motionClass = MOTION_NOTICEABLE;
  else if (motionScore < 8.0f) motionClass = MOTION_STRONG;
  else motionClass = MOTION_SUDDEN;

  if (!moving && motionScore > 2.2f) moving = true;
  else if (moving && motionScore < 1.6f) moving = false;

  uint32_t now = millis();
  float agx = fabsf(gx), agy = fabsf(gy), agz = fabsf(gz);
  float dominant = gx;
  if (agy > agx && agy >= agz) dominant = gy;
  else if (agz > agx && agz > agy) dominant = gz;
  float dominantAbs = fabsf(dominant);

  if (gestureWindowStartMs == 0 || now - gestureWindowStartMs > 1400) {
    gestureWindowStartMs = now; gesturePeakCount = 0; gestureSignFlips = 0; lastDominantSign = 0;
  }

  if (dominantAbs > 75.0f && motionScore >= 4.0f && now - lastGesturePeakMs > 110) {
    lastGesturePeakMs = now; gesturePeakCount++;
    int sign = dominant >= 0.0f ? 1 : -1;
    if (lastDominantSign != 0 && sign != lastDominantSign) gestureSignFlips++;
    lastDominantSign = sign;
  }

  if (now - lastGestureEventMs > GESTURE_COOLDOWN_MS) {
    const char *eventName = nullptr;
    if (gesturePeakCount >= 3 && gestureSignFlips >= 2) eventName = "SHAKE";
    else if (gesturePeakCount >= 4 && motionScore >= 4.0f) eventName = "FIDGET";
    else if (motionScore >= 8.0f) eventName = "JOLT";
    if (eventName) {
      PiSerial.printf("EVENT %s\n", eventName);
      Serial.printf("[PI TX] EVENT %s\n", eventName);
      lastPiTxMs = now; lastGestureEventMs = now;
      if (eventName[0] != 'J') { gestureWindowStartMs = now; gesturePeakCount = 0; gestureSignFlips = 0; lastDominantSign = 0; }
    }
  }
  return true;
}

