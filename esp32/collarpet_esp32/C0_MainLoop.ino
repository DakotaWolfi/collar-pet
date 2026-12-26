// ============================================================================
// C0 MainLoop
// CollarPet ESP32-S3
// ============================================================================

void setup() {
  // First of all: the boot ROM leaves GPIO 43 as a serial output, but it is
  // wired to the radio's DIO1 output. Hold the radio in reset until loraStart().
  pinMode(PIN_LORA_DIO1, INPUT);
  pinMode(PIN_LORA_RST, OUTPUT);
  digitalWrite(PIN_LORA_RST, LOW);

  loraMakeIdentity();  // before the first ADC use

#if ARDUINO_USB_MODE
  Serial.setRxBufferSize(1024);
  Serial.setTxBufferSize(2048);
#endif
  Serial.begin(115200);
#if ARDUINO_USB_MODE
  // Do not wait for a USB host that is not reading. It must not be 0: the core
  // counts down from this value, so 0 wraps around and waits for ever.
  Serial.setTxTimeoutMs(1);
#endif
  delay(300);

  Serial.println();
  Serial.println(String(FIRMWARE_NAME) + " v" + FIRMWARE_VERSION);

  pinMode(PIN_Bat_V, INPUT);
  pinMode(PIN_BAT_DETECT, INPUT); // external 100k to 3V3
  pinMode(PIN_BAT_GND_SW, OUTPUT);
  digitalWrite(PIN_BAT_GND_SW, HIGH);    // normal state: second GND pogo connected
  analogReadResolution(12);
  analogSetPinAttenuation(PIN_Bat_V, ADC_11db);

  Wire.begin(PIN_SDA, PIN_SCL);
  Wire.setClock(400000);

#if ENABLE_GPS
  GPSSerial.begin(GPS_BAUD, SERIAL_8N1, PIN_GPS_RX, PIN_GPS_TX);
#endif
  PiSerial.setRxBufferSize(1024);
  PiSerial.begin(PI_BAUD, SERIAL_8N1, PIN_PI_RX, PIN_PI_TX);

  pixels.begin();
  pixels.setBrightness(LED_BRIGHTNESS);
  pixels.clear();
  pixels.show();

  statusPixel.begin();
  statusPixel.setBrightness(48);
  statusPixel.clear();
  statusPixel.show();

  // Red immediately means firmware is alive but Pi link is not established yet.
  setStatusRGB(100, 0, 0);

  bh1750OK = bh1750BeginAuto();
  ppgOK = ppgBeginAuto(false);
  bmp280OK = bmp280Begin();
  imuOK = imuBeginAuto();
  drv2605OK = drv2605Begin();

  Serial.printf("BH1750 : %s%s\n", bh1750OK ? "OK @0x" : "--", bh1750OK ? String(addrBH1750, HEX).c_str() : "");
  if (ppgOK) Serial.printf("PPG     : OK %s @0x57 part=0x%02X rev=0x%02X\n", ppgTypeName(), ppgPartID, ppgRevision);
  else Serial.println("PPG     : -- (hot-plug supported)");
  Serial.printf("BMP280 : %s%s\n", bmp280OK ? "OK @0x" : "--", bmp280OK ? String(addrBMP280, HEX).c_str() : "");
  Serial.printf("IMU    : %s", imuOK ? "OK" : "--");
  if (imuOK) Serial.printf(" %s @0x%02X", imuTypeName(), imuAddr);
  Serial.println();
  Serial.printf("DRV2605: %s\n", drv2605OK ? "OK @0x5A" : "--");
  loraStart();
  Serial.printf("VU palette: %s (AUTO follows mood)\n", vuPaletteName(vuPalette));

  reply("READY " + String(FIRMWARE_VERSION));
  piHandshake = false;
  // Waiting for Linux is normal after power-up. loop() raises the red failsafe
  // when it stays away for PI_FAILSAFE_MS.
  failsafe = false;
  waitingForPi = true;
  piLinkLostSinceMs = millis();
  lastPiMessageMs = 0;
}

void loop() {
  static uint32_t lastLED = 0;
  static uint32_t lastFastSensor = 0;
  static uint32_t lastSlowSensor = 0;
  static uint32_t lastIMUTelemetry = 0;
  static uint32_t lastSensTelemetry = 0;
#if ENABLE_GPS
  static uint32_t lastGPSReport = 0;
#endif
  static uint32_t lastPulseReport = 0;
  static uint32_t lastLinkReport = 0;
  static uint32_t lastBatteryReport = 0;
  static uint32_t lastSensorProbe = 0;

  // Service inputs first. These handlers can update timestamps such as
  // lastPiMessageMs. Taking 'now' before them could make now < lastPiMessageMs;
  // unsigned subtraction would then wrap and instantly trip the watchdog.
  servicePiUART();
#if ENABLE_GPS
  serviceGPS();
#endif
  loraService();

  uint32_t now = millis();
  servicePPG(now);
  servicePats(now);
  serviceBattery(now);
  if (now-lastBatteryReport >= BATTERY_REPORT_MS) {
    lastBatteryReport=now;sendBatteryTelemetry();
  }

  if ((int32_t)(findUntilMs - now) > 0 && !stealth) {
    if (lastFindBuzzMs == 0 || now - lastFindBuzzMs >= 1100) {
      lastFindBuzzMs = now;
      hapticPlay(14);
    }
  }

  // While disconnected, announce ourselves periodically so either side can
  // recover even if one board boots much later than the other.
  if (!piHandshake && now - lastHelloTxMs >= HELLO_INTERVAL_MS) {
    lastHelloTxMs = now;
    reply("HELLO ESP " + String(FIRMWARE_VERSION));
  }

  uint32_t piWaitingTimeout = (bootMode || bootFinishPending) ? PI_BOOT_FAILSAFE_MS : PI_WAITING_MS;

  // Stage 1: normal link went quiet. Do this transition once and wait patiently.
  if (!rebootMode && piHandshake && now - lastPiMessageMs > piWaitingTimeout) {
    piHandshake = false;
    waitingForPi = true;
    failsafe = false;
    piLinkLostSinceMs = now;
    bootMode = false;
    bootFinishPending = false;
    wakeAnimation = false;
    hapticStop();
    clearDevices();
    reply("STATUS WAITING 1");
    Serial.println("[LINK] Pi quiet; entering WAITING_FOR_PI");
  }

  // Stage 2: Linux has stayed absent for a full minute. This is now a genuine
  // failsafe condition, but HELLO messages continue so recovery is automatic.
  if (!rebootMode && !piHandshake && waitingForPi && piLinkLostSinceMs != 0 &&
      now - piLinkLostSinceMs > PI_FAILSAFE_MS) {
    waitingForPi = false;
    failsafe = true;
    reply("STATUS FAILSAFE 1");
    Serial.println("[FAILSAFE] Pi absent for 60 s");
  }

  if (now - lastFastSensor >= SENSOR_FAST_MS) {
    lastFastSensor = now;
    if (imuOK && !imuRead()) {
      Serial.printf("[I2C] IMU %s @0x%02X stopped responding\n", imuTypeName(), imuAddr);
      imuOK = false;
      // Do not report the last movement for ever.
      gx = gy = gz = motionScore = 0;
      moving = false;
      motionClass = MOTION_NORMAL;
    }
  }

  if (now - lastSlowSensor >= SENSOR_SLOW_MS) {
    lastSlowSensor = now;

    if (bh1750OK && !bh1750Read(lightLux)) {
      bh1750OK = false;
      lightLux = NAN;
    }
    if (bmp280OK && !bmp280Read(tempC, pressureHpa)) {
      bmp280OK = false;
      tempC = pressureHpa = NAN;
    }
  }

  // One bad I2C read used to disable a sensor until the next reboot. Look for
  // missing ones again, so a loose wire costs seconds instead.
  if (now - lastSensorProbe >= SENSOR_REPROBE_MS) {
    lastSensorProbe = now;
    if (!bh1750OK) bh1750OK = bh1750BeginAuto();
    if (!bmp280OK) bmp280OK = bmp280Begin();
    if (!imuOK) imuOK = imuBeginAuto();
    if (!drv2605OK) drv2605OK = drv2605Begin();
  }

  if (now - lastLED >= LED_FRAME_MS) {
    lastLED = now;
    renderLEDs();
  }

  if (now - lastIMUTelemetry >= TELEMETRY_IMU_MS) {
    lastIMUTelemetry = now;
    sendIMUTelemetry();
  }

  if (now - lastSensTelemetry >= TELEMETRY_SENS_MS) {
    lastSensTelemetry = now;
    sendSensorTelemetry();
  }

#if ENABLE_GPS
  if (now - lastGPSReport >= GPS_REPORT_MS) {
    lastGPSReport = now;
    sendGPSTelemetry();
  }
#endif

  if (now - lastPulseReport >= PULSE_REPORT_MS) {
    lastPulseReport = now;
    sendPulseTelemetry();
  }

  if (now - lastLinkReport >= 1000) {
    lastLinkReport = now;
    sendLinkTelemetry();
  }

  updateStatusLED();

  delay(1);
}
