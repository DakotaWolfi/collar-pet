// ============================================================================
// 90 LEDEngine
// CollarPet ESP32-S3
// ============================================================================

// ---------------- LED animation ----------------

String mood = "IDLE";
float ledPhase = 0;

// v1.1: smooth visual transitions between mood palettes/effects.
// The renderer still calculates a target frame each pass; this array is the
// actually displayed frame and eases toward that target.
uint32_t ledDisplayed[LED_COUNT] = {0};

uint8_t blendChannel(uint8_t from, uint8_t to, float alpha) {
  if (from == to) return from;

  float next = from + ((int)to - (int)from) * alpha;
  int out = (int)roundf(next);

  // Critical for very dim mood colors:
  // integer rounding must never leave a channel permanently stuck at zero.
  // If the target differs but alpha produces no integer movement, force one
  // least-significant step toward the target.
  if (out == from) out += (to > from) ? 1 : -1;

  return (uint8_t)constrain(out, 0, 255);
}

uint32_t blendColor(uint32_t from, uint32_t to, float alpha) {
  alpha = clampf(alpha, 0.0f, 1.0f);

  uint8_t fr = (from >> 16) & 0xFF;
  uint8_t fg = (from >> 8) & 0xFF;
  uint8_t fb = from & 0xFF;

  uint8_t tr = (to >> 16) & 0xFF;
  uint8_t tg = (to >> 8) & 0xFF;
  uint8_t tb = to & 0xFF;

  return pixels.Color(
    blendChannel(fr, tr, alpha),
    blendChannel(fg, tg, alpha),
    blendChannel(fb, tb, alpha)
  );
}

void showSmoothed(float alpha) {
  for (int i = 0; i < LED_COUNT; ++i) {
    uint32_t target = pixels.getPixelColor(i);
    ledDisplayed[i] = blendColor(ledDisplayed[i], target, alpha);
    pixels.setPixelColor(i, ledDisplayed[i]);
  }
  pixels.show();
}

void resetLedSmoothing() {
  for (int i = 0; i < LED_COUNT; ++i) ledDisplayed[i] = 0;
}


uint32_t colorForDevice(const RFDevice &d) {
  if (d.type == DEV_FOX) return pixels.Color(255, 55, 0);
  if (d.rssi >= -48) return pixels.Color(60, 255, 100);
  if (d.rssi >= -62) return pixels.Color(0, 190, 255);
  if (d.rssi >= -78) return pixels.Color(70, 70, 255);
  return pixels.Color(170, 35, 220);
}

// The light sensor's value, slowed down: a stage light or a hand over the sensor
// must not make the strip jump. Unknown light counts as an ordinary room.
float smoothedLux() {
  static float logLux = NAN;
  static uint32_t lastMs = 0;
  uint32_t now = millis();
  float target = log10f(isnan(lightLux) ? 200.0f : max(lightLux, 0.5f));
  if (isnan(logLux)) logLux = target;
  else logLux += (target - logLux) * (1.0f - expf(-(float)(now - lastMs) / AMBIENT_SMOOTH_MS));
  lastMs = now;
  return powf(10.0f, logLux);
}

// 0.06 in the dark up to 0.75 in bright light, without steps in between.
float ambientCurve(float lux) {
  static const float points[][2] = {{1, 0.06f}, {5, 0.10f}, {30, 0.22f}, {200, 0.45f}, {1000, AMBIENT_FULL}};
  static constexpr int COUNT = sizeof(points) / sizeof(points[0]);
  if (lux <= points[0][0]) return points[0][1];
  for (int i = 1; i < COUNT; ++i) {
    if (lux > points[i][0]) continue;
    float f = log10f(lux / points[i - 1][0]) / log10f(points[i][0] / points[i - 1][0]);
    return points[i - 1][1] + f * (points[i][1] - points[i - 1][1]);
  }
  return AMBIENT_FULL;
}

float ambientScale() {
  // The strength bends the curve: OFF ignores the room, HIGH dims more in the dark.
  static const float strength[] = {0.0f, 0.5f, 1.0f, 1.5f};
  float ambient = AMBIENT_FULL * powf(ambientCurve(smoothedLux()) / AMBIENT_FULL, strength[ambientMode]);

  // User brightness is part of the rendered light level, not a second
  // NeoPixel post-scaler. This keeps ambient-light control effective.
  return ambient * ((float)userLedPercent / 100.0f);
}


float startupAmbientScale() {
  // Startup/wakeup should be much gentler than the normal animations.
  // If the sensor has not produced a value yet, assume a dim room.
  if (isnan(lightLux)) return 0.08f;
  if (lightLux < 2) return 0.025f;
  if (lightLux < 10) return 0.045f;
  if (lightLux < 50) return 0.070f;
  if (lightLux < 200) return 0.110f;
  if (lightLux < 1000) return 0.180f;
  if (lightLux < 5000) return 0.300f;
  return 0.450f;
}

uint32_t scaleMoodColor(uint32_t c, float s) {
  // Keep the original RGB ratio. At extremely tiny scales, lift the complete
  // color just enough that the secondary channel survives quantisation.
  // Unlike V1.8b/V1.8d this does NOT impose a large brightness floor.
  uint8_t r = (c >> 16) & 0xFF;
  uint8_t g = (c >> 8) & 0xFF;
  uint8_t b = c & 0xFF;

  uint8_t peak = max(r, max(g, b));
  if (s > 0.0f && peak > 0) {
    static constexpr float MIN_PEAK_CODE = 12.0f;
    float minScale = MIN_PEAK_CODE / (float)peak;
    if (s < minScale) s = minScale;
  }

  return pixels.Color(
    (uint8_t)clampf(roundf(r * s), 0, 255),
    (uint8_t)clampf(roundf(g * s), 0, 255),
    (uint8_t)clampf(roundf(b * s), 0, 255)
  );
}


uint32_t scaleColor(uint32_t c, float s) {
  uint8_t r = (c >> 16) & 0xFF;
  uint8_t g = (c >> 8) & 0xFF;
  uint8_t b = c & 0xFF;
  return pixels.Color(
    (uint8_t)clampf(r * s, 0, 255),
    (uint8_t)clampf(g * s, 0, 255),
    (uint8_t)clampf(b * s, 0, 255)
  );
}

void addPixelColor(int pos, uint32_t c) {
  uint32_t old = pixels.getPixelColor(pos);
  uint8_t orr = (old >> 16) & 0xFF;
  uint8_t org = (old >> 8) & 0xFF;
  uint8_t orb = old & 0xFF;
  uint8_t nr = (c >> 16) & 0xFF;
  uint8_t ng = (c >> 8) & 0xFF;
  uint8_t nb = c & 0xFF;

  pixels.setPixelColor(
    pos,
    pixels.Color(
      min(255, (int)orr + nr),
      min(255, (int)org + ng),
      min(255, (int)orb + nb)
    )
  );
}

MoodId currentMoodId() {
  String m = mood;
  m.toUpperCase();

  if (m == "IDLE") return MOOD_IDLE;
  if (m == "SLEEP") return MOOD_SLEEP;
  if (m == "SLEEPY") return MOOD_SLEEPY;
  if (m == "CURIOUS") return MOOD_CURIOUS;
  if (m == "LISTENING") return MOOD_LISTENING;
  if (m == "SEARCHING") return MOOD_SEARCHING;
  if (m == "HAPPY") return MOOD_HAPPY;
  if (m == "SOCIAL") return MOOD_SOCIAL;
  if (m == "CONTENT") return MOOD_CONTENT;
  if (m == "ANNOYED") return MOOD_ANNOYED;
  if (m == "SUSPICIOUS") return MOOD_SUSPICIOUS;
  if (m == "STARTLED") return MOOD_STARTLED;
  if (m == "OVERWHELMED") return MOOD_OVERWHELMED;
  if (m == "CONFUSED") return MOOD_CONFUSED;
  if (m == "SMUG") return MOOD_SMUG;
  if (m == "TRACKING") return MOOD_TRACKING;
  if (m == "FOXFOUND") return MOOD_FOXFOUND;
  return MOOD_UNKNOWN;
}

void fillMood(uint32_t color, float brightness, float scale) {
  uint32_t c = scaleMoodColor(color, brightness * scale);
  for (int i = 0; i < LED_COUNT; ++i) pixels.setPixelColor(i, c);
}

void renderBreath(uint32_t color, float base, float depth, float speed, float scale) {
  float b = base + depth * (0.5f + 0.5f * sinf(ledPhase * speed));
  fillMood(color, b, scale);
}

void renderTravelWave(uint32_t color, float base, float depth, float speed, float spacing, float scale) {
  for (int i = 0; i < LED_COUNT; ++i) {
    float v = base + depth * (0.5f + 0.5f * sinf(ledPhase * speed + i * spacing));
    pixels.setPixelColor(i, scaleMoodColor(color, v * scale));
  }
}

void renderComet(uint32_t background, uint32_t comet, float speed, int trail, float scale, int direction) {
  fillMood(background, 0.075f, scale);
  int raw = ((int)floorf(ledPhase * speed)) % LED_COUNT;
  int head = direction >= 0 ? raw : (LED_COUNT - 1 - raw);
  for (int t = 0; t < trail; ++t) {
    int pos = direction >= 0
      ? (head - t + LED_COUNT) % LED_COUNT
      : (head + t) % LED_COUNT;
    float f = (trail - t) / (float)trail;
    f *= f;
    addPixelColor(pos, scaleMoodColor(comet, f * scale));
  }
}

void renderMoodBase(float scale) {
  // v2.5: each semantic mood gets its own body-language rather than several
  // unrelated moods sharing one animation merely because their colors match.
  switch (currentMoodId()) {
    case MOOD_SLEEP:
      renderBreath(pixels.Color(6, 10, 65), 0.020f, 0.050f, 0.20f, scale);
      break;

    case MOOD_SLEEPY:
      renderTravelWave(pixels.Color(28, 20, 110), 0.025f, 0.070f, 0.18f, 0.18f, scale);
      break;

    case MOOD_CURIOUS: {
      fillMood(pixels.Color(0, 60, 95), 0.055f, scale);
      int head = ((int)floorf(ledPhase * 0.42f)) % LED_COUNT;
      for (int t = 0; t < 4; ++t) {
        int p = (head - t + LED_COUNT) % LED_COUNT;
        float f = (4 - t) / 4.0f;
        addPixelColor(p, scaleMoodColor(pixels.Color(0, 220, 255), f * f * scale));
      }
      break;
    }

    case MOOD_LISTENING: {
      fillMood(pixels.Color(0, 55, 75), 0.045f, scale);
      int half = LED_COUNT / 2;
      float pulse = 0.08f + 0.16f * (0.5f + 0.5f * sinf(ledPhase * 0.72f));
      for (int d = 0; d < 5; ++d) {
        float f = (5 - d) / 5.0f;
        int a = (half - 1 - d + LED_COUNT) % LED_COUNT;
        int b = (half + d) % LED_COUNT;
        uint32_t c = scaleMoodColor(pixels.Color(20, 210, 220), pulse * f * scale);
        addPixelColor(a, c);
        addPixelColor(b, c);
      }
      break;
    }

    case MOOD_SEARCHING: {
      fillMood(pixels.Color(0, 30, 55), 0.045f, scale);
      int sweep = ((int)floorf(ledPhase * 0.72f)) % (LED_COUNT * 2 - 2);
      int head = sweep < LED_COUNT ? sweep : (LED_COUNT * 2 - 2 - sweep);
      for (int t = 0; t < 5; ++t) {
        int p = head - t;
        if (p >= 0 && p < LED_COUNT) {
          float f = (5 - t) / 5.0f;
          addPixelColor(p, scaleMoodColor(pixels.Color(0, 160, 255), f * f * scale));
        }
      }
      break;
    }

    case MOOD_HAPPY:
      for (int i = 0; i < LED_COUNT; ++i) {
        float a = 0.5f + 0.5f * sinf(ledPhase * 0.42f + i * 0.62f);
        uint32_t c = (i % 5 == ((int)(ledPhase * 0.8f) % 5))
          ? pixels.Color(255, 210, 20)
          : pixels.Color(0, 255, 120);
        pixels.setPixelColor(i, scaleMoodColor(c, (0.08f + 0.16f * a) * scale));
      }
      break;

    case MOOD_SOCIAL:
      for (int i = 0; i < LED_COUNT; ++i) {
        bool alt = (((i + (int)floorf(ledPhase * 0.35f)) / 3) & 1) != 0;
        uint32_t c = alt ? pixels.Color(0, 230, 170) : pixels.Color(40, 130, 255);
        pixels.setPixelColor(i, scaleMoodColor(c, 0.15f * scale));
      }
      break;

    case MOOD_CONTENT:
      renderBreath(pixels.Color(40, 210, 100), 0.070f, 0.065f, 0.17f, scale);
      break;

    case MOOD_ANNOYED:
      for (int i = 0; i < LED_COUNT; ++i) {
        float bite = ((i + (int)floorf(ledPhase * 0.8f)) & 1) ? 0.08f : 0.20f;
        pixels.setPixelColor(i, scaleMoodColor(pixels.Color(245, 18, 65), bite * scale));
      }
      break;

    case MOOD_SUSPICIOUS: {
      fillMood(pixels.Color(90, 20, 0), 0.045f, scale);
      int sweep = ((int)floorf(ledPhase * 0.30f)) % (LED_COUNT * 2 - 2);
      int head = sweep < LED_COUNT ? sweep : (LED_COUNT * 2 - 2 - sweep);
      for (int t = -1; t <= 1; ++t) {
        int p = head + t;
        if (p >= 0 && p < LED_COUNT) {
          float f = t == 0 ? 1.0f : 0.35f;
          addPixelColor(p, scaleMoodColor(pixels.Color(255, 95, 0), f * 0.55f * scale));
        }
      }
      break;
    }

    case MOOD_STARTLED: {
      float spike = max(0.0f, sinf(ledPhase * 2.2f));
      spike *= spike;
      fillMood(pixels.Color(220, 245, 255), 0.07f + 0.58f * spike, scale);
      break;
    }

    case MOOD_OVERWHELMED:
      for (int i = 0; i < LED_COUNT; ++i) {
        float a = 0.5f + 0.5f * sinf(ledPhase * 1.28f + i * 1.73f);
        float b = 0.5f + 0.5f * sinf(ledPhase * 0.77f - i * 0.91f);
        uint32_t c = (i & 1) ? pixels.Color(190, 15, 255) : pixels.Color(0, 95, 255);
        pixels.setPixelColor(i, scaleMoodColor(c, (0.055f + 0.14f * a * b) * scale));
      }
      break;

    case MOOD_CONFUSED:
      for (int i = 0; i < LED_COUNT; ++i) {
        int block = ((i + (int)floorf(ledPhase * 0.26f)) / 3) & 1;
        uint32_t c = block ? pixels.Color(255, 95, 0) : pixels.Color(0, 180, 255);
        float wobble = 0.07f + 0.11f * (0.5f + 0.5f * sinf(ledPhase * 0.43f + block * 1.8f));
        pixels.setPixelColor(i, scaleMoodColor(c, wobble * scale));
      }
      break;

    case MOOD_SMUG:
      renderComet(pixels.Color(45, 0, 75), pixels.Color(195, 60, 255), 0.52f, 5, scale, 1);
      break;

    case MOOD_TRACKING:
      renderComet(pixels.Color(55, 12, 0), pixels.Color(255, 75, 0), 1.18f, 7, scale, 1);
      break;

    case MOOD_FOXFOUND: {
      fillMood(pixels.Color(70, 10, 0), 0.07f, scale);
      int half = LED_COUNT / 2;
      int p = ((int)floorf(ledPhase * 1.55f)) % half;
      int a = p;
      int b = (p + half) % LED_COUNT;
      addPixelColor(a, scaleMoodColor(pixels.Color(255, 70, 0), 0.95f * scale));
      addPixelColor(b, scaleMoodColor(pixels.Color(255, 210, 70), 0.95f * scale));
      addPixelColor((a - 1 + LED_COUNT) % LED_COUNT, scaleMoodColor(pixels.Color(255, 30, 0), 0.40f * scale));
      addPixelColor((b - 1 + LED_COUNT) % LED_COUNT, scaleMoodColor(pixels.Color(255, 100, 0), 0.40f * scale));
      break;
    }

    case MOOD_IDLE:
      renderBreath(pixels.Color(20, 60, 255), 0.055f, 0.095f, 0.28f, scale);
      break;

    case MOOD_UNKNOWN:
    default:
      renderTravelWave(pixels.Color(80, 40, 180), 0.045f, 0.075f, 0.24f, 0.31f, scale);
      break;
  }
}

VUPalette autoVUPaletteForMood() {
  switch (currentMoodId()) {
    case MOOD_SLEEP:
    case MOOD_SLEEPY:
      return VU_PALETTE_MONO;

    case MOOD_CURIOUS:
    case MOOD_LISTENING:
    case MOOD_SEARCHING:
    case MOOD_IDLE:
      return VU_PALETTE_OCEAN;

    case MOOD_HAPPY:
      return VU_PALETTE_RAINBOW;

    case MOOD_SOCIAL:
    case MOOD_CONTENT:
      return VU_PALETTE_CLASSIC;

    case MOOD_ANNOYED:
    case MOOD_FOXFOUND:
      return VU_PALETTE_FIRE;

    case MOOD_SUSPICIOUS:
    case MOOD_TRACKING:
      return VU_PALETTE_SUNSET;

    case MOOD_OVERWHELMED:
    case MOOD_CONFUSED:
    case MOOD_SMUG:
    case MOOD_STARTLED:
      return VU_PALETTE_PLASMA;

    default:
      return VU_PALETTE_CLASSIC;
  }
}

VUPalette effectiveVUPalette() {
  return vuPalette == VU_PALETTE_AUTO ? autoVUPaletteForMood() : vuPalette;
}

uint32_t vuColor(VUPalette palette, float p) {
  // Four colours per theme from the middle of the meter to its ends, blended.
  static const uint8_t STOPS[][4][3] = {
    {{0, 180, 255}, {20, 255, 100}, {255, 150, 0}, {255, 30, 20}},     // CLASSIC
    {{0, 40, 255}, {0, 140, 255}, {0, 235, 200}, {190, 245, 255}},     // OCEAN
    {{150, 20, 160}, {255, 35, 80}, {255, 100, 0}, {255, 220, 35}},    // SUNSET
    {{60, 30, 255}, {160, 25, 255}, {240, 30, 200}, {255, 90, 120}},   // PLASMA
    {{90, 90, 90}, {145, 145, 145}, {200, 200, 200}, {255, 255, 255}}, // MONO
    {{120, 8, 0}, {255, 40, 0}, {255, 130, 0}, {255, 230, 90}},        // FIRE
    {{10, 30, 160}, {40, 120, 255}, {150, 220, 255}, {255, 255, 255}}, // ICE
  };

  p = clampf(p, 0.0f, 1.0f);
  if (palette == VU_PALETTE_RAINBOW) {
    uint32_t hue = (uint32_t)(p * 45000.0f) + 65536UL - (millis() * 11UL) % 65536UL;
    return pixels.ColorHSV((uint16_t)hue, 255, 255);
  }

  int row = (int)palette - (int)VU_PALETTE_CLASSIC;
  if (row < 0 || row >= (int)(sizeof(STOPS) / sizeof(STOPS[0]))) row = 0;
  float x = p * 3.0f;
  int i = min(2, (int)x);
  float f = x - i;
  uint8_t rgb[3];
  for (int c = 0; c < 3; ++c)
    rgb[c] = (uint8_t)lroundf(STOPS[row][i][c] + (STOPS[row][i + 1][c] - STOPS[row][i][c]) * f);
  return pixels.Color(rgb[0], rgb[1], rgb[2]);
}

const char *vuPaletteName(VUPalette p) {
  switch (p) {
    case VU_PALETTE_AUTO: return "AUTO";
    case VU_PALETTE_CLASSIC: return "CLASSIC";
    case VU_PALETTE_OCEAN: return "OCEAN";
    case VU_PALETTE_SUNSET: return "SUNSET";
    case VU_PALETTE_PLASMA: return "PLASMA";
    case VU_PALETTE_MONO: return "MONO";
    case VU_PALETTE_FIRE: return "FIRE";
    case VU_PALETTE_ICE: return "ICE";
    case VU_PALETTE_RAINBOW: return "RAINBOW";
    default: return "?";
  }
}

bool parseVUPalette(String name, VUPalette &out) {
  name.toUpperCase();
  if (name == "AUTO") out = VU_PALETTE_AUTO;
  else if (name == "CLASSIC") out = VU_PALETTE_CLASSIC;
  else if (name == "OCEAN") out = VU_PALETTE_OCEAN;
  else if (name == "SUNSET") out = VU_PALETTE_SUNSET;
  else if (name == "PLASMA") out = VU_PALETTE_PLASMA;
  else if (name == "MONO") out = VU_PALETTE_MONO;
  else if (name == "FIRE") out = VU_PALETTE_FIRE;
  else if (name == "ICE") out = VU_PALETTE_ICE;
  else if (name == "RAINBOW") out = VU_PALETTE_RAINBOW;
  else return false;
  return true;
}

void renderVU(float scale) {
  // Symmetric meter that grows from the middle. The Pi sends about 30 values
  // per second and handles gain, decay and peak hold; the last LED is dimmed
  // in proportion, so the bar glides instead of jumping from LED to LED.
  int half = LED_COUNT / 2;
  float lit = vuLevel / 255.0f * half;
  int peakPos = constrain((int)lroundf(vuPeak / 255.0f * (half - 1)), 0, half - 1);
  VUPalette palette = effectiveVUPalette();

  for (int d = 0; d < half; ++d) {
    uint32_t c = vuColor(palette, d / (float)(half - 1));
    float amount = clampf(lit - d, 0.0f, 1.0f);
    // scaleMoodColor() keeps the hue in the dark, where plain scaling rounds
    // most colours down to nothing.
    uint32_t shown = amount > 0.15f ? scaleMoodColor(c, 0.82f * amount * scale)
                                    : scaleColor(c, 0.025f * scale);
    pixels.setPixelColor(half - 1 - d, shown);
    pixels.setPixelColor(half + d, shown);
  }

  if (vuPeak > 12) {
    // White would disappear in the two white themes.
    bool pale = palette == VU_PALETTE_MONO || palette == VU_PALETTE_ICE;
    uint32_t marker = scaleMoodColor(pale ? pixels.Color(255, 70, 0) : pixels.Color(255, 255, 255), 0.95f * scale);
    pixels.setPixelColor(half - 1 - peakPos, marker);
    pixels.setPixelColor(half + peakPos, marker);
  }

  showSmoothed(0.6f);
}

void renderLEDs() {
  pixels.clear();

  if (stealth) {
    pixels.show();
    resetLedSmoothing();
    return;
  }

  if ((int32_t)(findUntilMs - millis()) > 0) {
    uint32_t now = millis();
    bool bright = ((now / 180) & 1) == 0;
    uint32_t c = bright ? pixels.Color(220, 245, 255) : pixels.Color(0, 110, 255);

    for (int i = 0; i < LED_COUNT; ++i) {
      bool group = ((i / 3) & 1) == 0;
      pixels.setPixelColor(i, group == bright ? c : pixels.Color(0, 8, 20));
    }

    pixels.show();
    return;
  }

  if ((int32_t)(flashbangUntilMs - millis()) > 0 && flashbangMode != FLASHBANG_NONE) {
    uint32_t elapsed = millis() - flashbangStartMs;
    // At most three flashes per second. Faster strobes can trigger seizures in
    // people with photosensitive epilepsy.
    bool on = (elapsed % 350) < 130;

    if (flashbangMode == FLASHBANG_COLOR) {
      // v2.5 COLOR flashbang is spatially animated rather than a static
      // whole-strip color. The rainbow also advances between frames.
      for (int i = 0; i < LED_COUNT; ++i) {
        uint16_t hue = (uint16_t)((elapsed * 190UL + (uint32_t)i * (65535UL / LED_COUNT)) & 0xFFFF);
        uint32_t c = pixels.gamma32(pixels.ColorHSV(hue, 255, on ? 255 : 45));
        pixels.setPixelColor(i, c);
      }
    } else if (on) {
      for (int i = 0; i < LED_COUNT; ++i) pixels.setPixelColor(i, pixels.Color(255, 255, 255));
    }

    pixels.show();
    return;
  } else if (flashbangMode != FLASHBANG_NONE) {
    flashbangMode = FLASHBANG_NONE;
    resetLedSmoothing();
  }

  if (rebootMode) {
    float scale = max(startupAmbientScale(), 0.10f);
    int headA = ((int)floorf(ledPhase)) % LED_COUNT;
    int headB = (headA + LED_COUNT / 2) % LED_COUNT;

    for (int i = 0; i < LED_COUNT; ++i) {
      pixels.setPixelColor(i, scaleColor(pixels.Color(0, 8, 18), scale));
    }

    for (int t = 0; t < 6; ++t) {
      float f = (6.0f - t) / 6.0f;
      f *= f;
      int a = (headA - t + LED_COUNT) % LED_COUNT;
      int b = (headB - t + LED_COUNT) % LED_COUNT;
      addPixelColor(a, scaleColor(pixels.Color(0, 190, 255), f * scale));
      addPixelColor(b, scaleColor(pixels.Color(75, 40, 255), f * scale));
    }

    pixels.show();
    ledPhase += 0.34f;
    if (ledPhase >= LED_COUNT) ledPhase -= LED_COUNT;
    return;
  }

  if (bootMode) {
    float bootScale = startupAmbientScale();

    // Startup wake-up animation:
    //   - dim blue background
    //   - cyan progress fill
    //   - bright moving "scanner" head
    int filled = constrain((bootProgress * LED_COUNT) / 100, 0, LED_COUNT);
    int head = ((int)floorf(ledPhase)) % LED_COUNT;

    for (int i = 0; i < LED_COUNT; ++i) {
      if (i < filled) {
        pixels.setPixelColor(i, scaleColor(pixels.Color(0, 75, 120), bootScale));
      } else {
        pixels.setPixelColor(i, scaleColor(pixels.Color(0, 0, 5), bootScale));
      }
    }

    for (int t = 0; t < 5; ++t) {
      int p = (head - t) % LED_COUNT;
      if (p < 0) p += LED_COUNT;
      float f = (5.0f - t) / 5.0f;
      addPixelColor(p, scaleColor(pixels.Color(0, 180, 255), f * bootScale));
    }

    pixels.show();
    ledPhase += 0.28f;
    if (ledPhase >= LED_COUNT) ledPhase -= LED_COUNT;
    return;
  }

  if (wakeAnimation) {
    uint32_t elapsed = millis() - wakeAnimationStartMs;
    float wakeScale = startupAmbientScale();

    if (elapsed >= WAKE_ANIMATION_MS) {
      wakeAnimation = false;
      pixels.clear();
      pixels.show();

      if (bootFinishPending) {
        bootFinishPending = false;

        // Final physical "fully awake" acknowledgement.
        hapticPlay(1, 1);

        // Phase 2: Linux may now start the actual pet runtime.
        reply("BOOT_READY");
      }
    } else {
      // Three-part "wake up" animation:
      //
      // 0..900 ms:
      //   cyan sweep around the strip
      //
      // 900..2100 ms:
      //   two opposing bright comets
      //
      // 2100..3200 ms:
      //   whole-strip breathing/pulse which fades into normal pet mode

      pixels.clear();

      if (elapsed < 900) {
        float p = elapsed / 900.0f;
        int head = (int)(p * (LED_COUNT + 6));

        for (int t = 0; t < 7; ++t) {
          int pos = head - t;
          if (pos >= 0 && pos < LED_COUNT) {
            float f = (7.0f - t) / 7.0f;
            f *= f;
            addPixelColor(pos, scaleColor(pixels.Color(0, 180, 255), f * wakeScale));
          }
        }
      }
      else if (elapsed < 2100) {
        float p = (elapsed - 900) / 1200.0f;
        float phase = p * LED_COUNT;

        int headA = ((int)phase) % LED_COUNT;
        int headB = (LED_COUNT - 1 - headA + LED_COUNT) % LED_COUNT;

        for (int t = 0; t < 6; ++t) {
          int a = (headA - t + LED_COUNT) % LED_COUNT;
          int b = (headB + t) % LED_COUNT;

          float f = (6.0f - t) / 6.0f;
          f *= f;

          addPixelColor(a, scaleColor(pixels.Color(0, 200, 255), f * wakeScale));
          addPixelColor(b, scaleColor(pixels.Color(100, 40, 255), f * wakeScale));
        }
      }
      else {
        float p = (elapsed - 2100) / 1100.0f;
        float pulse = 0.15f + 0.55f * sinf(p * 3.1415926f);
        uint32_t c = scaleColor(pixels.Color(0, 120, 255), pulse * wakeScale);

        for (int i = 0; i < LED_COUNT; ++i) {
          pixels.setPixelColor(i, c);
        }
      }

      pixels.show();
      return;
    }
  }

  int indices[MAX_RF_DEVICES];
  int count = activeDevices(indices, MAX_RF_DEVICES);
  float scale = ambientScale();

  if (failsafe) {
    float b = 0.08f + 0.12f * (0.5f + 0.5f * sinf(ledPhase * 0.35f));
    uint32_t c = scaleColor(pixels.Color(180, 10, 0), b * scale);
    for (int i = 0; i < LED_COUNT; ++i) pixels.setPixelColor(i, c);
    pixels.show();
    ledPhase += 0.05f;
    return;
  }

  if (waitingForPi || !piHandshake) {
    // Healthy controller waiting for its Linux brain: calm dim cyan/amber,
    // deliberately distinct from the red real-failsafe indication.
    float wave = 0.5f + 0.5f * sinf(ledPhase * 0.28f);
    float b = 0.10f + 0.10f * wave;
    uint32_t c = scaleColor(pixels.Color(15, 85, 110), b * scale);
    for (int i = 0; i < LED_COUNT; ++i) pixels.setPixelColor(i, c);
    pixels.show();
    ledPhase += 0.05f;
    return;
  }

  if (vuMode) {
    if (millis() - vuLastUpdateMs <= VU_TIMEOUT_MS) {
      renderVU(scale);
      return;
    }
    // Missing VU packets should never strand the collar in VU mode.
    vuMode = false;
    vuLevel = vuPeak = vuMusicConfidence = 0;
  }

  // Mood/expression is the base layer even when no EF device is present.
  renderMoodBase(scale);

  if (count == 0) {
    // Slow morph during calm/no-RF operation.
    showSmoothed(0.14f);
    ledPhase += 0.12f;
    if (ledPhase >= LED_COUNT * 4) ledPhase -= LED_COUNT * 4;
    return;
  }

  int trailLen = 7;

  // The physical strip has 30 LEDs around the e-paper, but the RF "snake"
  // should behave like a pulse travelling along the strip, not like a comet
  // whose tail wraps instantly from LED29 back to LED0.
  //
  // Let the head travel beyond the physical end until the complete tail has
  // left the strip, then keep three additional pixel-times dark before the
  // next pulse starts. This fixes the visually-too-early repeat at the seam.
  static constexpr int RF_LOOP_GAP = 3;
  float virtualLength = (float)(LED_COUNT + trailLen + RF_LOOP_GAP);
  float spacing = virtualLength / count;

  for (int n = 0; n < count; ++n) {
    RFDevice &d = rf[indices[n]];
    float virtualHead = fmodf(n * spacing + ledPhase, virtualLength);
    int head = (int)floorf(virtualHead);
    uint32_t baseColor = colorForDevice(d);

    for (int t = 0; t < trailLen; ++t) {
      int pos = head - t;

      // No wrap here. The tail is allowed to physically leave LED29 before
      // another pulse is born at LED0.
      if (pos < 0 || pos >= LED_COUNT) continue;

      float f = (float)(trailLen - t) / trailLen;
      f = f * f * scale * 0.55f;
      addPixelColor(pos, scaleColor(baseColor, f));
    }
  }

  // Keep normal transitions soft, but let physical motion make the lighting
  // react more quickly instead of feeling sluggish.
  float morph = 0.18f;
  if (motionClass == MOTION_NOTICEABLE) morph = 0.24f;
  else if (motionClass == MOTION_STRONG) morph = 0.38f;
  else if (motionClass == MOTION_SUDDEN) morph = 0.58f;

  showSmoothed(morph);

  ledPhase += 0.26f;
  if (ledPhase >= virtualLength) ledPhase -= virtualLength;
}

void bh1750PowerDown() {
  // BH1750 command 0x00 = power down (no register address).
  Wire.beginTransmission(addrBH1750);
  Wire.write(0x00);
  Wire.endTransmission();
}

void prepareControllerPowerDown() {
  // Visible outputs first.
  pixels.clear();
  pixels.show();
  statusPixel.clear();
  statusPixel.show();

  hapticStop();

  // Put only detected I2C devices into their documented low-power states.
  if (bh1750OK && addrBH1750) bh1750PowerDown();

  // MAX30102 MODE_CONFIG bit 7 = shutdown.
  if (ppgOK) {
    if (ppgType == PPG_MAX30102_FAMILY) i2cWrite8(ADDR_PPG, 0x09, 0x80);
    else if (ppgType == PPG_MAX30100) i2cWrite8(ADDR_PPG, 0x06, 0x83);
  }

  // BMP280 ctrl_meas mode[1:0] = 00 => sleep.
  if (bmp280OK && addrBMP280) i2cWrite8(addrBMP280, 0xF4, 0b01010100);

  if (imuOK && imuAddr) {
    if (imuType == IMU_BMI160) {
      i2cWrite8(imuAddr, 0x7E, 0x10); // accelerometer suspend
      delay(5);
      i2cWrite8(imuAddr, 0x7E, 0x14); // gyroscope suspend
      delay(5);
    } else if (imuType == IMU_MPU6500) {
      i2cWrite8(imuAddr, 0x6B, 0x40); // SLEEP bit
    }
  }

  // DRV2605 MODE standby bit.
  if (drv2605OK) i2cWrite8(ADDR_DRV2605, 0x01, 0x40);

  // Note: the NEO-M8N is still electrically powered because this hardware
  // has no GPS power-enable GPIO. The ESP UART is stopped, but fully cutting
  // GNSS consumption needs either its backup/power-save protocol or a load
  // switch in hardware.
}

void controllerDeepSleep() {
  prepareControllerPowerDown();

  reply("STATUS POWERDOWN");
  piLink->flush();
  Serial.flush();
  loraPowerDown();
  delay(120);

  // No wake source on purpose: shutdown means shutdown. Reset or a real
  // power-cycle wakes the controller.
  esp_deep_sleep_start();

  while (true) delay(1000);
}


