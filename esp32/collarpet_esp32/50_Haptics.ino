// ============================================================================
// 50 Haptics
// CollarPet ESP32-S3
// ============================================================================

// ---------------- DRV2605 / LRA ----------------

bool drv2605OK = false;
uint32_t lastHapticMs = 0;

bool drv2605Begin() {
  if (!i2cProbe(ADDR_DRV2605)) return false;

  i2cWrite8(ADDR_DRV2605, 0x01, 0x00);
  uint8_t fb = 0;
  if (!i2cRead(ADDR_DRV2605, 0x1A, &fb, 1)) return false;
  i2cWrite8(ADDR_DRV2605, 0x1A, fb | 0x80);
  i2cWrite8(ADDR_DRV2605, 0x03, 0x06);

  for (uint8_t r = 0x04; r <= 0x0B; ++r) i2cWrite8(ADDR_DRV2605, r, 0x00);
  return true;
}

void hapticPlay(uint8_t effect1, uint8_t effect2 = 0) {
  if (!drv2605OK) return;
  if (millis() - lastHapticMs < 700) return;
  lastHapticMs = millis();

  for (uint8_t r = 0x04; r <= 0x0B; ++r) i2cWrite8(ADDR_DRV2605, r, 0x00);
  i2cWrite8(ADDR_DRV2605, 0x04, effect1);
  if (effect2) i2cWrite8(ADDR_DRV2605, 0x05, effect2);
  i2cWrite8(ADDR_DRV2605, 0x0C, 0x01);
}

// A soft purr of about half a second: short weak buzzes with pauses of 40 ms.
// The Pi repeats it as long as the scritches go on.
void hapticPurr() {
  if (!drv2605OK || stealth || millis() - lastHapticMs < 450) return;
  lastHapticMs = millis();
  static const uint8_t PURR[8] = {50, 0x80 | 4, 50, 0x80 | 4, 50, 0, 0, 0};   // 50 = buzz at 40 %
  for (uint8_t i = 0; i < 8; ++i) i2cWrite8(ADDR_DRV2605, 0x04 + i, PURR[i]);
  i2cWrite8(ADDR_DRV2605, 0x0C, 0x01);
}

void hapticStop() {
  if (drv2605OK) i2cWrite8(ADDR_DRV2605, 0x0C, 0x00);
}

void hapticAttentionBuzz(bool extraLong = false) {
  if (!drv2605OK || stealth) return;

  // DRV2605 library waveform 14 = strong buzz. Two entries make the remote
  // poke/wake unmistakable without blocking the main loop.
  hapticPlay(14, extraLong ? 14 : 0);
}

