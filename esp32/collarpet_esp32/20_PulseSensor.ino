// ============================================================================
// 20 PulseSensor
// CollarPet ESP32-S3
// ============================================================================

// ---------------- Hot-pluggable MAX3010x pulse sensor ----------------
// The collar uses a removable 4-pin magnetic connector (VCC/GND/SDA/SCL), so
// this sensor is treated as hot-pluggable. No INT pin is required; we poll the
// FIFO. Supported: MAX30100 and MAX30102/MAX30105-compatible family.
// Raw RED/IR samples stay on the ESP. The Pi only receives compact pulse state.

enum PPGType : uint8_t {
  PPG_NONE = 0,
  PPG_MAX30100,
  PPG_MAX30102_FAMILY
};

PPGType ppgType = PPG_NONE;
bool ppgOK = false;
uint8_t ppgPartID = 0;
uint8_t ppgRevision = 0;
bool pulseContact = false;
float pulseBPM = 0.0f;
float pulseQuality = 0.0f;
uint32_t pulseIR = 0;
uint32_t pulseRed = 0;
uint32_t ppgLastProbeMs = 0;
uint8_t ppgMissCount = 0;

static constexpr uint8_t ADDR_PPG = 0x57;
static constexpr uint32_t PPG_HOTPLUG_PROBE_MS = 1000;
static constexpr uint8_t PPG_MISSES_TO_DISCONNECT = 2;
static constexpr float PULSE_SAMPLE_RATE_HZ = 100.0f;
static constexpr int PULSE_WINDOW_SAMPLES = 800;       // 8 s
static constexpr int PULSE_ESTIMATE_EVERY = 200;       // every 2 s
static constexpr int PULSE_SETTLE_SAMPLES = 300;       // 3 s after skin contact
static constexpr int PULSE_MIN_BPM = 40;
static constexpr int PULSE_MAX_BPM = 180;
// MAX30100 is 16-bit while MAX30102-family is 18-bit. These thresholds are
// intentionally conservative and are adjusted per family below.
static constexpr uint32_t PULSE_CONTACT_ON_30102 = 9000;
static constexpr uint32_t PULSE_CONTACT_OFF_30102 = 5000;
static constexpr uint32_t PULSE_CONTACT_ON_30100 = 2500;
static constexpr uint32_t PULSE_CONTACT_OFF_30100 = 1200;

float pulseBuf[PULSE_WINDOW_SAMPLES];
int pulseBufPos = 0;
int pulseBufCount = 0;
uint32_t pulseSamplesSinceEstimate = 0;
uint32_t pulseContactSamples = 0;
float pulseDC = 0.0f;
float pulseAC = 0.0f;

const char *ppgTypeName() {
  switch (ppgType) {
    case PPG_MAX30100: return "MAX30100";
    case PPG_MAX30102_FAMILY: return "MAX30102/30105";
    default: return "NONE";
  }
}

void pulseResetSignal() {
  pulseBufPos = 0;
  pulseBufCount = 0;
  pulseSamplesSinceEstimate = 0;
  pulseContactSamples = 0;
  pulseDC = 0.0f;
  pulseAC = 0.0f;
  pulseBPM = 0.0f;
  pulseQuality = 0.0f;
}

void ppgResetRuntime() {
  pulseContact = false;
  pulseIR = 0;
  pulseRed = 0;
  pulseResetSignal();
}

float pulseGetSample(int chronologicalIndex) {
  int start = (pulseBufPos - pulseBufCount + PULSE_WINDOW_SAMPLES) % PULSE_WINDOW_SAMPLES;
  return pulseBuf[(start + chronologicalIndex) % PULSE_WINDOW_SAMPLES];
}

bool ppgReadIdentity(uint8_t &part, uint8_t &rev) {
  if (!i2cProbe(ADDR_PPG)) return false;
  if (!i2cRead(ADDR_PPG, 0xFF, &part, 1)) return false;
  if (!i2cRead(ADDR_PPG, 0xFE, &rev, 1)) rev = 0;
  return true;
}

bool ppgBeginAuto(bool verbose = true) {
  uint8_t part = 0, rev = 0;
  if (!ppgReadIdentity(part, rev)) return false;

  PPGType detected = PPG_NONE;
  if (part == 0x11) detected = PPG_MAX30100;
  else if (part == 0x15) detected = PPG_MAX30102_FAMILY;
  else {
    // Some clone boards return odd/undocumented IDs. If 0x57 ACKs, try the
    // modern register map first, but require successful reset/config writes.
    detected = PPG_MAX30102_FAMILY;
  }

  bool ok = false;
  if (detected == PPG_MAX30102_FAMILY) {
    ok = i2cWrite8(ADDR_PPG, 0x09, 0x40); // reset
    if (ok) delay(20);
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x04, 0x00); // FIFO_WR_PTR
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x05, 0x00); // OVF_COUNTER
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x06, 0x00); // FIFO_RD_PTR
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x08, 0x1F); // rollover enabled
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x0A, 0x27); // 100 Hz, 411 us, 18-bit
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x0C, 0x24); // RED current
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x0D, 0x24); // IR current
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x09, 0x03); // RED + IR mode, awake
  } else if (detected == PPG_MAX30100) {
    ok = i2cWrite8(ADDR_PPG, 0x06, 0x40); // reset
    if (ok) delay(20);
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x02, 0x00); // FIFO_WR_PTR
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x03, 0x00); // OVF_COUNTER
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x04, 0x00); // FIFO_RD_PTR
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x07, 0x47); // hi-res, 100 Hz, 16-bit
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x09, 0x66); // ~20 mA RED + IR
    if (ok) ok &= i2cWrite8(ADDR_PPG, 0x06, 0x03); // SpO2 RED + IR mode
  }

  if (!ok) return false;

  ppgType = detected;
  ppgPartID = part;
  ppgRevision = rev;
  ppgMissCount = 0;
  ppgResetRuntime();

  if (verbose) {
    Serial.printf("[PPG] connected: %s @0x57 part=0x%02X rev=0x%02X\n", ppgTypeName(), ppgPartID, ppgRevision);
  }
  return true;
}

void ppgDisconnected() {
  if (ppgOK) Serial.printf("[PPG] disconnected: %s @0x57\n", ppgTypeName());
  ppgOK = false;
  ppgType = PPG_NONE;
  ppgPartID = 0;
  ppgRevision = 0;
  ppgMissCount = 0;
  ppgResetRuntime();
}

bool ppgReadSample(uint32_t &red, uint32_t &ir) {
  if (ppgType == PPG_MAX30102_FAMILY) {
    uint8_t wr = 0, rd = 0;
    if (!i2cRead(ADDR_PPG, 0x04, &wr, 1)) return false;
    if (!i2cRead(ADDR_PPG, 0x06, &rd, 1)) return false;
    if (wr == rd) return false;
    uint8_t d[6];
    if (!i2cRead(ADDR_PPG, 0x07, d, 6)) return false;
    red = (((uint32_t)d[0] << 16) | ((uint32_t)d[1] << 8) | d[2]) & 0x03FFFF;
    ir  = (((uint32_t)d[3] << 16) | ((uint32_t)d[4] << 8) | d[5]) & 0x03FFFF;
    return true;
  }

  if (ppgType == PPG_MAX30100) {
    uint8_t wr = 0, rd = 0;
    if (!i2cRead(ADDR_PPG, 0x02, &wr, 1)) return false;
    if (!i2cRead(ADDR_PPG, 0x04, &rd, 1)) return false;
    if (wr == rd) return false;
    uint8_t d[4];
    if (!i2cRead(ADDR_PPG, 0x05, d, 4)) return false;
    // MAX30100 FIFO order is IR then RED, 16-bit each.
    ir  = ((uint32_t)d[0] << 8) | d[1];
    red = ((uint32_t)d[2] << 8) | d[3];
    return true;
  }

  return false;
}

void pulseEstimateBPM() {
  if (pulseBufCount < 500) {
    pulseBPM = 0.0f;
    pulseQuality = 0.0f;
    return;
  }

  const int n = pulseBufCount;
  float mean = 0.0f;
  for (int i = 0; i < n; ++i) mean += pulseGetSample(i);
  mean /= n;

  float variance = 0.0f;
  for (int i = 0; i < n; ++i) {
    float x = pulseGetSample(i) - mean;
    variance += x * x;
  }
  variance /= n;

  if (variance < 100.0f) {
    pulseBPM = 0.0f;
    pulseQuality = 0.0f;
    return;
  }

  const int minLag = (int)(PULSE_SAMPLE_RATE_HZ * 60.0f / PULSE_MAX_BPM);
  const int maxLag = (int)(PULSE_SAMPLE_RATE_HZ * 60.0f / PULSE_MIN_BPM);
  static float corr[160];
  float bestCorr = -1.0f;
  int bestLag = 0;

  for (int lag = minLag; lag <= maxLag; ++lag) {
    float sumXY = 0.0f, sumX2 = 0.0f, sumY2 = 0.0f;
    int pairs = n - lag;
    for (int i = 0; i < pairs; ++i) {
      float x = pulseGetSample(i) - mean;
      float y = pulseGetSample(i + lag) - mean;
      sumXY += x * y;
      sumX2 += x * x;
      sumY2 += y * y;
    }
    float denom = sqrtf(sumX2 * sumY2);
    float c = denom > 0.0f ? sumXY / denom : 0.0f;
    corr[lag] = c;
    if (c > bestCorr) { bestCorr = c; bestLag = lag; }
  }

  if (bestLag == 0 || bestCorr < 0.20f) {
    pulseBPM = 0.0f;
    pulseQuality = clampf(bestCorr * 100.0f, 0.0f, 30.0f);
    return;
  }

  int doubleLag = bestLag * 2;
  if (doubleLag <= maxLag && corr[doubleLag] >= bestCorr * 0.82f) {
    bestLag = doubleLag;
    bestCorr = corr[doubleLag];
  }

  float refinedLag = (float)bestLag;
  if (bestLag > minLag && bestLag < maxLag) {
    float ym1 = corr[bestLag - 1];
    float y0 = corr[bestLag];
    float yp1 = corr[bestLag + 1];
    float denom = ym1 - 2.0f * y0 + yp1;
    if (fabsf(denom) > 0.0001f) {
      float offset = 0.5f * (ym1 - yp1) / denom;
      refinedLag += clampf(offset, -0.5f, 0.5f);
    }
  }

  float estimate = 60.0f * PULSE_SAMPLE_RATE_HZ / refinedLag;
  if (estimate < PULSE_MIN_BPM || estimate > PULSE_MAX_BPM) {
    pulseBPM = 0.0f;
    pulseQuality = 0.0f;
    return;
  }

  if (pulseBPM == 0.0f) pulseBPM = estimate;
  else if (fabsf(estimate - pulseBPM) < 25.0f) pulseBPM = 0.70f * pulseBPM + 0.30f * estimate;
  else pulseBPM = 0.90f * pulseBPM + 0.10f * estimate;

  pulseQuality = clampf((bestCorr - 0.20f) / 0.65f * 100.0f, 0.0f, 100.0f);
}

void pulseProcessSample(uint32_t red, uint32_t ir) {
  pulseRed = red;
  pulseIR = ir;
  uint32_t contactOn = (ppgType == PPG_MAX30100) ? PULSE_CONTACT_ON_30100 : PULSE_CONTACT_ON_30102;
  uint32_t contactOff = (ppgType == PPG_MAX30100) ? PULSE_CONTACT_OFF_30100 : PULSE_CONTACT_OFF_30102;

  if (!pulseContact) {
    if (ir >= contactOn) {
      pulseContact = true;
      pulseResetSignal();
      pulseDC = (float)ir;
      Serial.println("[PPG] optical contact detected");
    }
    return;
  }

  if (ir <= contactOff) {
    pulseContact = false;
    pulseResetSignal();
    Serial.println("[PPG] optical contact lost");
    return;
  }

  pulseContactSamples++;
  bool settling = pulseContactSamples < PULSE_SETTLE_SAMPLES;
  float dcAlpha = settling ? 0.06f : 0.004f;
  pulseDC += dcAlpha * ((float)ir - pulseDC);
  float hp = (float)ir - pulseDC;
  pulseAC += 0.16f * (hp - pulseAC);
  if (settling) return;

  pulseBuf[pulseBufPos] = pulseAC;
  pulseBufPos = (pulseBufPos + 1) % PULSE_WINDOW_SAMPLES;
  if (pulseBufCount < PULSE_WINDOW_SAMPLES) pulseBufCount++;
  pulseSamplesSinceEstimate++;
  if (pulseSamplesSinceEstimate >= PULSE_ESTIMATE_EVERY) {
    pulseSamplesSinceEstimate = 0;
    pulseEstimateBPM();
  }
}

void servicePPG(uint32_t now) {
  // Probe at a low rate so a magnetic disconnect/reconnect is harmless.
  if (now - ppgLastProbeMs >= PPG_HOTPLUG_PROBE_MS) {
    ppgLastProbeMs = now;
    bool ack = i2cProbe(ADDR_PPG);
    if (!ppgOK) {
      if (ack && ppgBeginAuto(true)) ppgOK = true;
    } else if (!ack) {
      if (++ppgMissCount >= PPG_MISSES_TO_DISCONNECT) ppgDisconnected();
    } else {
      ppgMissCount = 0;
    }
  }

  if (!ppgOK) return;

  uint32_t red = 0, ir = 0;
  int drained = 0;
  while (drained < 32 && ppgReadSample(red, ir)) {
    pulseProcessSample(red, ir);
    drained++;
  }
}

