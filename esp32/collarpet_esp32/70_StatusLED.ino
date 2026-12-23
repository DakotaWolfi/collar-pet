// ============================================================================
// 70 StatusLED
// CollarPet ESP32-S3
// ============================================================================

// ---------------- onboard status RGB LED ----------------

bool anyRFDevice = false;

void setStatusRGB(uint8_t r, uint8_t g, uint8_t b) {
  // Called on every loop pass: only talk to the LED when the color changes.
  static uint32_t shown = 0xFFFFFFFF;
  uint32_t wanted = statusPixel.Color(r, g, b);
  if (wanted == shown) return;
  shown = wanted;
  statusPixel.setPixelColor(0, statusPixel.Color(r, g, b));
  statusPixel.show();
}

void updateStatusLED() {
  if (stealth) {
    setStatusRGB(0, 0, 0);
    return;
  }

  if (bootMode) {
    // Amber while Linux is still going through startup.
    float p = 0.45f + 0.25f * (0.5f + 0.5f * sinf(millis() / 300.0f));
    setStatusRGB((uint8_t)(110 * p), (uint8_t)(45 * p), 0);
    return;
  }

  if (wakeAnimation) {
    // Bright cyan while the pet performs its final wake-up animation.
    setStatusRGB(0, 90, 120);
    return;
  }

  uint32_t now = millis();

  if (failsafe) {
    // A long-lived control failure: red breathing.
    float p = 0.25f + 0.35f * (0.5f + 0.5f * sinf(now / 450.0f));
    setStatusRGB((uint8_t)(180 * p), 0, 0);
    return;
  }

  if (waitingForPi || !piHandshake) {
    // ESP is healthy; Linux is simply absent/rebooting. Warm amber/cyan breath.
    float p = 0.35f + 0.30f * (0.5f + 0.5f * sinf(now / 520.0f));
    setStatusRGB((uint8_t)(70 * p), (uint8_t)(45 * p), (uint8_t)(35 * p));
    return;
  }

  // Connected + active RF devices: purple.
  if (anyRFDevice) {
    setStatusRGB(90, 0, 120);
    return;
  }

  // Connected + valid GPS fix: cyan.
  bool gpsFresh = (now - gps.lastUpdateMs) < 4000;
  if (gpsFresh && gps.fix) {
    setStatusRGB(0, 80, 100);
    return;
  }

  // Plain healthy Pi link: green.
  setStatusRGB(0, 100, 0);
}


