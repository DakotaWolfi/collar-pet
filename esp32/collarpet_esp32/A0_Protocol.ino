// ============================================================================
// A0 Protocol
// CollarPet ESP32-S3
// ============================================================================

// ---------------- Pi UART protocol ----------------

DeviceType parseDeviceType(const String &s) {
  if (s == "BADGE") return DEV_BADGE;
  if (s == "FOX" || s == "BEACON") return DEV_FOX;
  return DEV_NONE;
}

uint32_t parseHex32(String s) {
  s.trim();
  if (s.startsWith("0x") || s.startsWith("0X")) s = s.substring(2);
  return strtoul(s.c_str(), nullptr, 16);
}

void reply(const String &s) {
  piLink->println(s);
  lastPiTxMs = millis();
  if (piLink != &Serial) Serial.println("[PI TX] " + s);
}

void startFind() {
  findUntilMs = millis() + 6000;
  lastFindBuzzMs = 0;
  resetLedSmoothing();
}

// HELLO decides which wire is used. A UART wire can come loose in the potted
// collar; a USB cable between the Orange Pi and this board then takes over.
void usePiLink(Stream *source) {
  if (piLink == source) return;
  piLink = source;
  piHandshake = false;
#if ARDUINO_USB_MODE
  // As the Pi link, USB may wait a moment for space. As a console it must not.
  Serial.setTxTimeoutMs(source == &Serial ? 20 : 1);  // never 0, see setup()
#endif
  Serial.println(source == &Serial ? "[LINK] Pi is on USB now" : "[LINK] Pi is on the UART now");
}

void processPiCommand(String line, Stream *source) {
  line.trim();
  if (!line.length()) return;

  if (source == &Serial && line.startsWith("PATLOG")) {   // for tuning, see 40_IMU.ino
    patLogUntilMs = millis() + constrain(line.substring(6).toInt(), 0, 600) * 1000UL;
    return;
  }
  if (line.startsWith("HELLO PI")) usePiLink(source);
  if (source != piLink) return;

  lastPiRxMs = millis();
  piRxLineCount++;
  if (piLink != &Serial && !line.startsWith("VU ")) Serial.println("[PI RX] " + line);

  String tok[8];
  int n = 0, start = 0;

  for (int i = 0; i <= (int)line.length() && n < 8; ++i) {
    if (i == (int)line.length() || line[i] == ' ') {
      if (i > start) tok[n++] = line.substring(start, i);
      start = i + 1;
    }
  }

  if (n == 0) return;

  lastPiCommand = tok[0];

  if (tok[0] == "HELLO" && n >= 2 && tok[1] == "PI") {
    bool isNew = !piHandshake;
    piHandshake = true;
    waitingForPi = false;
    failsafe = false;
    piLinkLostSinceMs = 0;
    lastPiMessageMs = millis();

    // This is the actual handshake acknowledgement.
    // The periodic "HELLO ESP" message only means "I exist".
    reply("HELLO_ACK ESP " + String(FIRMWARE_VERSION));
    reply("STATUS FAILSAFE 0");
    if (isNew) loraReportOfflineStealth();
  }
  else if (tok[0] == "PING" && n >= 2) {
    piPingCount++;
    if (piHandshake) {
      lastPiMessageMs = millis();
      reply("PONG " + tok[1]);
    }
  }
  else if (tok[0] == "PING") {
    piPingCount++;
    if (piHandshake) {
      lastPiMessageMs = millis();
      reply("PONG");
    }
  }
  else if (!piHandshake) {
    // Ignore normal control commands until a real HELLO exchange occurred.
    Serial.println("[LINK] ignoring command before handshake");
  }
  else if (tok[0] == "BOOT" && n >= 2) {
    lastPiMessageMs = millis();

    String action = tok[1];
    action.toUpperCase();

    if (action == "START") {
      rebootMode = false;
      bootMode = true;
      waitingForPi = false;
      failsafe = false;
      piLinkLostSinceMs = 0;
      wakeAnimation = false;
      bootFinishPending = false;
      bootProgress = 0;
      ledPhase = 0;
      clearDevices();
      hapticStop();

      // Physical acknowledgement that Linux has taken control.
      // Explicit startup haptics are allowed even though automatic RF
      // arrival haptics are suppressed during early boot.
      hapticPlay(1);

      reply("BOOT_ACK START");
    }
    else if (action == "STEP" && n >= 3) {
      bootMode = true;
      bootProgress = constrain(tok[2].toInt(), 0, 100);
      reply("BOOT_ACK STEP " + String(bootProgress));
    }
    else if (action == "FINISH" || action == "DONE") {
      // Phase 1: acknowledge receipt immediately.
      // Do not make Linux guess how long the animation needs.
      bootProgress = 100;
      reply(action == "FINISH" ? "BOOT_ACK FINISH" : "BOOT_ACK DONE");

      bootMode = false;
      wakeAnimation = true;
      bootFinishPending = true;
      wakeAnimationStartMs = millis();
      ledPhase = 0;
    }
  }
  else if (tok[0] == "STEALTH" && n >= 2) {
    lastPiMessageMs = millis();
    stealth = tok[1].toInt() != 0;
    if (stealth) {
      vuMode = false;
      hapticStop();
      pixels.clear();
      pixels.show();
    }
    reply(String("STATUS STEALTH ") + (stealth ? "1" : "0"));
  }
  else if (tok[0] == "LEDLEVEL" && n >= 2) {
    lastPiMessageMs = millis();

    // Outside stealth, "off" is intentionally not a valid normal brightness:
    // preserve at least a little color/body-language. Stealth remains the one
    // mode that really blacks the strip out.
    int requested = constrain(tok[1].toInt(), 0, 100);
    userLedPercent = max(LED_MIN_PERCENT, requested);

    // Keep the NeoPixel driver's global limiter fixed. userLedPercent is
    // folded into ambientScale() instead, otherwise we quantise the colors
    // twice and lose both hue and ambient response.
    pixels.setBrightness(LED_BRIGHTNESS);

    reply("STATUS LEDLEVEL " + String(userLedPercent));
  }
  else if (tok[0] == "LEDAMBIENT" && n >= 2) {
    lastPiMessageMs = millis();
    static const char *const names[] = {"OFF", "LOW", "NORMAL", "HIGH"};
    for (uint8_t i = 0; i < 4; ++i)
      if (tok[1] == names[i]) ambientMode = (AmbientMode)i;
    reply(String("STATUS LEDAMBIENT ") + names[ambientMode]);
  }
  else if (tok[0] == "POWERDOWN") {
    lastPiMessageMs = millis();
    controllerDeepSleep();
  }
  else if (tok[0] == "REBOOT_MODE" || tok[0] == "REBOOT_WAIT") {
    // Linux is intentionally rebooting. Keep the controller alive and show a
    // dedicated reboot animation until the new boot sends BOOT START.
    lastPiMessageMs = millis();
    rebootMode = true;
    rebootModeStartMs = millis();
    vuMode = false;
    piHandshake = false;
    waitingForPi = false;
    failsafe = false;
    piLinkLostSinceMs = 0;
    bootMode = false;
    bootFinishPending = false;
    wakeAnimation = false;
    hapticStop();
    clearDevices();
    ledPhase = 0;

    reply("STATUS REBOOT 1");
    reply("REBOOT_MODE_ACK");
    Serial.println("[LINK] intentional Pi reboot; REBOOT_MODE active");
  }
  else if (tok[0] == "FLASHBANG") {
    lastPiMessageMs = millis();

    if (!stealth) {
      String style = (n >= 2) ? tok[1] : "WHITE";
      style.toUpperCase();

      flashbangMode = (style == "COLOR") ? FLASHBANG_COLOR : FLASHBANG_WHITE;
      flashbangStartMs = millis();
      flashbangUntilMs = flashbangStartMs + 1450;
      resetLedSmoothing();
    }
  }
  else if (tok[0] == "FIND") {
    lastPiMessageMs = millis();

    // FIND is an explicit user-requested locate action. It intentionally
    // overrides normal mood lighting, but still does nothing during stealth.
    if (!stealth) startFind();
  }
  else if (tok[0] == "VU" && n >= 3) {
    lastPiMessageMs = millis();
    vuLevel = (uint8_t)constrain(tok[1].toInt(), 0, 255);
    vuPeak = (uint8_t)constrain(tok[2].toInt(), 0, 255);
    vuMusicConfidence = (uint8_t)constrain((n >= 4) ? tok[3].toInt() : 100, 0, 100);
    vuLastUpdateMs = millis();
    vuMode = true;
  }
  else if (tok[0] == "VU_OFF") {
    lastPiMessageMs = millis();
    vuMode = false;
    vuLevel = vuPeak = vuMusicConfidence = 0;
  }
  else if (tok[0] == "VU_PALETTE" && n >= 2) {
    lastPiMessageMs = millis();
    VUPalette requested;
    if (parseVUPalette(tok[1], requested)) {
      vuPalette = requested;
      reply("STATUS VU_PALETTE " + String(vuPaletteName(vuPalette)));
    } else {
      reply("ERROR VU_PALETTE");
    }
  }
  else if (tok[0] == "MOOD" && n >= 2) {
    lastPiMessageMs = millis();
    mood = tok[1];
    mood.toUpperCase();

    // Moods come from the running pet, so the reboot is over even if no boot
    // script sent BOOT START. Without this the reboot animation never ends and
    // the link watchdog stays off. The delay ignores Linux on its way down.
    if (rebootMode && millis() - rebootModeStartMs > 20000) rebootMode = false;
  }
  else if (tok[0] == "HAPTIC" && n >= 2) {
    lastPiMessageMs = millis();
    if (!stealth) {
      String h = tok[1];
      h.toUpperCase();
      if (h == "CLICK") hapticPlay(1);
      else if (h == "DOUBLE" || h == "FOX") hapticPlay(1, 1);
      else if (h == "ATTENTION") hapticAttentionBuzz(false);
      else if (h == "WAKE") hapticAttentionBuzz(true);
      else if (h == "PURR") hapticPurr();
      else if (h == "STOP") hapticStop();
    }
  }
  else if (tok[0] == "DEVICE" && n >= 4) {
    piDeviceCount++;
    lastPiMessageMs = millis();
    upsertDevice(parseHex32(tok[1]), parseDeviceType(tok[2]), tok[3].toInt());
  }
  else if (tok[0] == "DEVICE_LOST" && n >= 2) {
    lastPiMessageMs = millis();
    removeDevice(parseHex32(tok[1]));
  }
  else if (tok[0] == "LORA_PET" && n >= 2) {
    lastPiMessageMs = millis();
    loraSetPetState(line.substring(9));
  }
  else if (tok[0] == "LORA_DIAG" && n >= 2) {
    lastPiMessageMs = millis();
    loraSetPiDiag(line.substring(10));
  }
  else if (tok[0] == "LORA_REMOTES" && n >= 2) {
    lastPiMessageMs = millis();
    if (tok[1] == "SHUTDOWN" || tok[1] == "REBOOT") loraTellRemotes(tok[1].c_str(), "-");
  }
  else if (tok[0] == "CLEAR_DEVICES") {
    lastPiMessageMs = millis();
    clearDevices();
  }
}

void readPiLines(Stream *source, String &buffer) {
  while (source->available()) {
    char c = (char)source->read();
    if (c == '\n') {
      processPiCommand(buffer, source);
      buffer = "";
    } else if (c != '\r') {
      if (buffer.length() < 260) buffer += c;
      else buffer = "";
    }
  }
}

void servicePiUART() {
  static String uartLine, usbLine;
  readPiLines(&PiSerial, uartLine);
  readPiLines(&Serial, usbLine);
}

