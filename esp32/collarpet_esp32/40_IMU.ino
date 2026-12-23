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

bool beginMPU6500(uint8_t addr) {
  uint8_t id = 0;
  if (!i2cRead(addr, 0x75, &id, 1) || id != 0x70) return false;
  if (!i2cWrite8(addr, 0x6B, 0x80)) return false; // reset
  delay(100);
  if (!i2cWrite8(addr, 0x6B, 0x01)) return false; // wake, PLL
  delay(20);
  i2cWrite8(addr, 0x1A, 0x03); // DLPF
  i2cWrite8(addr, 0x1B, 0x00); // gyro +/-250 dps
  i2cWrite8(addr, 0x1C, 0x00); // accel +/-2 g
  i2cWrite8(addr, 0x1D, 0x03); // accel DLPF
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
    ax = be16(d[0], d[1]) / 16384.0f;
    ay = be16(d[2], d[3]) / 16384.0f;
    az = be16(d[4], d[5]) / 16384.0f;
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

