// ============================================================================
// 30 Barometer
// CollarPet ESP32-S3
// ============================================================================

// ---------------- BMP280 ----------------

struct BMP280Cal {
  uint16_t T1;
  int16_t T2, T3;
  uint16_t P1;
  int16_t P2, P3, P4, P5, P6, P7, P8, P9;
};

BMP280Cal bmpCal{};
bool bmp280OK = false;
float tempC = NAN;
float pressureHpa = NAN;
int32_t bmpTFine = 0;

uint16_t readU16LE(uint8_t addr, uint8_t reg) {
  uint8_t d[2];
  if (!i2cRead(addr, reg, d, 2)) return 0;
  return (uint16_t)d[0] | ((uint16_t)d[1] << 8);
}

int16_t readS16LE(uint8_t addr, uint8_t reg) {
  return (int16_t)readU16LE(addr, reg);
}

bool bmp280Begin() {
  uint8_t id = 0;
  addrBMP280 = 0;
  const uint8_t candidates[] = {0x76, 0x77};
  for (uint8_t addr : candidates) {
    if (!i2cProbe(addr)) continue;
    uint8_t candidateId = 0;
    if (i2cRead(addr, 0xD0, &candidateId, 1) && candidateId == 0x58) {
      addrBMP280 = addr;
      id = candidateId;
      break;
    }
  }
  if (!addrBMP280) return false;

  bmpCal.T1 = readU16LE(addrBMP280, 0x88);
  bmpCal.T2 = readS16LE(addrBMP280, 0x8A);
  bmpCal.T3 = readS16LE(addrBMP280, 0x8C);
  bmpCal.P1 = readU16LE(addrBMP280, 0x8E);
  bmpCal.P2 = readS16LE(addrBMP280, 0x90);
  bmpCal.P3 = readS16LE(addrBMP280, 0x92);
  bmpCal.P4 = readS16LE(addrBMP280, 0x94);
  bmpCal.P5 = readS16LE(addrBMP280, 0x96);
  bmpCal.P6 = readS16LE(addrBMP280, 0x98);
  bmpCal.P7 = readS16LE(addrBMP280, 0x9A);
  bmpCal.P8 = readS16LE(addrBMP280, 0x9C);
  bmpCal.P9 = readS16LE(addrBMP280, 0x9E);

  i2cWrite8(addrBMP280, 0xF4, 0b01010111);
  i2cWrite8(addrBMP280, 0xF5, 0b10001000);
  return true;
}

bool bmp280Read(float &temperature, float &pressure) {
  uint8_t d[6];
  if (!i2cRead(addrBMP280, 0xF7, d, 6)) return false;

  int32_t adcP = ((int32_t)d[0] << 12) | ((int32_t)d[1] << 4) | (d[2] >> 4);
  int32_t adcT = ((int32_t)d[3] << 12) | ((int32_t)d[4] << 4) | (d[5] >> 4);

  int32_t var1, var2;
  var1 = ((((adcT >> 3) - ((int32_t)bmpCal.T1 << 1))) * ((int32_t)bmpCal.T2)) >> 11;
  var2 = (((((adcT >> 4) - ((int32_t)bmpCal.T1)) *
            ((adcT >> 4) - ((int32_t)bmpCal.T1))) >> 12) *
          ((int32_t)bmpCal.T3)) >> 14;

  bmpTFine = var1 + var2;
  int32_t T = (bmpTFine * 5 + 128) >> 8;
  temperature = T / 100.0f;

  int64_t pvar1 = ((int64_t)bmpTFine) - 128000;
  int64_t pvar2 = pvar1 * pvar1 * (int64_t)bmpCal.P6;
  pvar2 += ((pvar1 * (int64_t)bmpCal.P5) << 17);
  pvar2 += (((int64_t)bmpCal.P4) << 35);
  pvar1 = ((pvar1 * pvar1 * (int64_t)bmpCal.P3) >> 8) +
          ((pvar1 * (int64_t)bmpCal.P2) << 12);
  pvar1 = (((((int64_t)1) << 47) + pvar1) * (int64_t)bmpCal.P1) >> 33;

  if (pvar1 == 0) return false;

  int64_t p = 1048576 - adcP;
  p = (((p << 31) - pvar2) * 3125) / pvar1;
  pvar1 = (((int64_t)bmpCal.P9) * (p >> 13) * (p >> 13)) >> 25;
  pvar2 = (((int64_t)bmpCal.P8) * p) >> 19;
  p = ((p + pvar1 + pvar2) >> 8) + (((int64_t)bmpCal.P7) << 4);

  pressure = (p / 256.0f) / 100.0f;
  return true;
}

