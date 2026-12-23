// ============================================================================
// 10 LightSensor
// CollarPet ESP32-S3
// ============================================================================

// ---------------- BH1750 ----------------

bool bh1750OK = false;
float lightLux = NAN;

bool bh1750BeginAuto() {
  const uint8_t candidates[] = {0x23, 0x5C};
  for (uint8_t addr : candidates) {
    if (!i2cProbe(addr)) continue;
    Wire.beginTransmission(addr);
    Wire.write(0x10); // continuously high-resolution mode
    if (Wire.endTransmission() == 0) {
      addrBH1750 = addr;
      delay(180);
      return true;
    }
  }
  addrBH1750 = 0;
  return false;
}

bool bh1750Read(float &lux) {
  size_t n = Wire.requestFrom((int)addrBH1750, 2);
  if (n != 2) return false;
  uint16_t raw = ((uint16_t)Wire.read() << 8) | Wire.read();
  lux = raw / 1.2f;
  return true;
}

