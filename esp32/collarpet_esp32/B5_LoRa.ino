// ============================================================================
// B5 LoRa node (HT-RA62 / SX1262)
//
// The collar is the permanent master of the remote network. Remotes connect to
// it directly, so no remote has to act as a Bluetooth bridge any more.
//
//   remote  -- LoRa -->  this tab  -- LORA_CMD -->   Pi
//   remote  <- LoRa --   this tab  <- LORA_PET --    Pi
//
// All transmissions are non-blocking: a 0.6 s state packet must not freeze the
// LEDs or overflow the Pi UART. Packet formats: docs/REMOTE_NETWORK.md.
// ============================================================================

static constexpr uint32_t LORA_BEACON_MS = 30000;
static constexpr uint32_t LORA_BEACON_MIN_GAP_MS = 1500;
static constexpr uint32_t LORA_STATE_MIN_GAP_MS = 5000;
static constexpr uint32_t LORA_STATE_REFRESH_MS = 45000;
static constexpr uint32_t LORA_REMOTE_STALE_MS = 120000;
static constexpr uint32_t LORA_STATUS_MS = 5000;
static constexpr uint32_t LORA_RETRY_MS = 30000;
static constexpr uint32_t LORA_RETRY_SLOW_MS = 300000;
static constexpr uint8_t LORA_MAX_BUSY_DEFERS = 12;

SPIClass loraSPI(FSPI);
SX1262 radio = new Module(PIN_LORA_NSS, PIN_LORA_DIO1, PIN_LORA_RST, PIN_LORA_BUSY,
                          loraSPI, SPISettings(2000000, MSBFIRST, SPI_MODE0));

volatile bool loraIrq = false;
bool loraOK = false;
int16_t loraError = 0;
uint8_t loraFailedStarts = 0;
uint32_t loraLastStartMs = 0;

bool loraTxActive = false;
uint32_t loraTxStartMs = 0;
uint32_t loraTxTimeoutMs = 0;
uint32_t loraNextTxMs = 0;
uint8_t loraBusyDefers = 0;

char collarId[cplora::ID_SIZE] = {0};
char loraNonce[cplora::NONCE_SIZE] = {0};
cplora::ReplayGuard loraReplay;
cplora::AirtimeBudget loraAirtime;

// Urgent packets: acknowledgements and shutdown notices.
static constexpr uint8_t LORA_QUEUE_LEN = 6;
char loraQueue[LORA_QUEUE_LEN][cplora::MAX_PACKET + 1];
uint8_t loraQueueHead = 0;
uint8_t loraQueueCount = 0;

bool loraBeaconDue = true;
bool loraDiagDue = false;
uint32_t loraLastBeaconMs = 0;
uint32_t loraBeaconWaitMs = LORA_BEACON_MS;
uint32_t loraLastStateMs = 0;
String loraPetState;      // CP2|PET fields from the Pi
String loraLastState;     // what the remotes were last told
String loraPiDiag = "?,0,0";  // <version>,<BLE density>,<EF devices>

struct LoRaRemote {
  char id[cplora::ID_SIZE] = {0};
  uint32_t lastSeenMs = 0;
  int16_t rssi = -127;
  bool off = false;  // it said goodbye before it was switched off
};
LoRaRemote loraRemotes[8];

void IRAM_ATTR onLoRaIrq() {
  loraIrq = true;
}

// Call before any ADC use: the entropy source borrows the ADC.
void loraMakeIdentity() {
  uint64_t mac = ESP.getEfuseMac();
  snprintf(collarId, sizeof(collarId), "%04X%08lX",
           (unsigned int)(uint16_t)(mac >> 32), (unsigned long)(uint32_t)mac);
  bootloader_random_enable();
  snprintf(loraNonce, sizeof(loraNonce), "%08lx", (unsigned long)esp_random());
  bootloader_random_disable();
}

// RadioLib waits many seconds for a module that does not answer. That would
// freeze the LEDs and drop the Pi link, so check the wiring quickly first.
bool loraModuleAnswers() {
  pinMode(PIN_LORA_NSS, OUTPUT);
  digitalWrite(PIN_LORA_NSS, HIGH);
  pinMode(PIN_LORA_BUSY, INPUT_PULLUP);  // reads high when the wire is off
  pinMode(PIN_LORA_RST, OUTPUT);
  digitalWrite(PIN_LORA_RST, LOW);
  delay(2);
  digitalWrite(PIN_LORA_RST, HIGH);

  uint32_t start = millis();
  while (digitalRead(PIN_LORA_BUSY) == HIGH) {
    if (millis() - start > 100) {
      Serial.println("[LORA] BUSY never goes low: check BUSY (GPIO 7), RESET (GPIO 44), 3.3 V and GND");
      return false;
    }
    delay(1);
  }

  // After a reset the sync word registers 0x0740/0x0741 always hold 0x1424.
  uint8_t frame[6] = {0x1D, 0x07, 0x40, 0x00, 0x00, 0x00};
  loraSPI.beginTransaction(SPISettings(2000000, MSBFIRST, SPI_MODE0));
  digitalWrite(PIN_LORA_NSS, LOW);
  loraSPI.transfer(frame, sizeof(frame));
  digitalWrite(PIN_LORA_NSS, HIGH);
  loraSPI.endTransaction();
  if (frame[4] == 0x14 && frame[5] == 0x24) return true;
  Serial.printf("[LORA] SPI read %02X%02X instead of 1424: check MOSI 11, SCK 12, MISO 13, NSS 6\n",
                frame[4], frame[5]);
  return false;
}

bool loraStart() {
  loraLastStartMs = millis();
  loraTxActive = false;
  loraIrq = false;
  gpio_hold_dis((gpio_num_t)PIN_LORA_NSS);  // set by loraPowerDown()
  loraSPI.begin(PIN_LORA_SCK, PIN_LORA_MISO, PIN_LORA_MOSI, PIN_LORA_NSS);

  loraError = RADIOLIB_ERR_CHIP_NOT_FOUND;
  if (loraModuleAnswers()) {
    loraError = radio.begin(cplora::FREQ_MHZ, cplora::BW_KHZ, cplora::SF, cplora::CR,
                            RADIOLIB_SX126X_SYNC_WORD_PRIVATE, cplora::TX_DBM,
                            cplora::PREAMBLE, cplora::TCXO_V, false);
  }
  if (loraError == RADIOLIB_ERR_NONE) loraError = radio.setDio2AsRfSwitch(true);
  if (loraError == RADIOLIB_ERR_NONE) {
    radio.setDio1Action(onLoRaIrq);
    loraError = radio.startReceive();
  }

  loraOK = loraError == RADIOLIB_ERR_NONE;
  if (loraOK) {
    loraFailedStarts = 0;
    loraBeaconDue = true;
    Serial.printf("[LORA] ready %.3f MHz SF%u collar=%s key=%s\n",
                  cplora::FREQ_MHZ, cplora::SF, collarId, COLLARPET_LORA_KEY_SET ? "private" : "OPEN");
  } else {
    if (loraFailedStarts < 255) loraFailedStarts++;
    Serial.printf("[LORA] radio not started (error %d)\n", loraError);
  }
  return loraOK;
}

void loraResumeReceive() {
  loraTxActive = false;
  loraError = radio.startReceive();
  if (loraError != RADIOLIB_ERR_NONE) {
    Serial.printf("[LORA] receive restart failed: %d\n", loraError);
    loraOK = false;  // loraService() starts the radio again
  }
}

// ---------------- Known remotes ----------------

void loraSawRemote(const char *id, int16_t rssi) {
  if (!cplora::isId(id)) return;
  LoRaRemote *slot = &loraRemotes[0];
  for (LoRaRemote &r : loraRemotes) {
    if (strcmp(r.id, id) == 0) {
      slot = &r;
      break;
    }
    if (slot->id[0] && (!r.id[0] || (int32_t)(r.lastSeenMs - slot->lastSeenMs) < 0)) slot = &r;
  }
  if (strcmp(slot->id, id) != 0) {
    snprintf(slot->id, sizeof(slot->id), "%s", id);
    loraLastState = "";  // it knows nothing yet: send the state again
    Serial.printf("[LORA] remote %s joined\n", id);
  }
  slot->lastSeenMs = millis();
  slot->rssi = rssi;
  slot->off = false;
}

void loraRemoteOff(const char *id) {
  for (LoRaRemote &r : loraRemotes)
    if (strcmp(r.id, id) == 0) r.off = true;
}

// One digit per numbered remote: 0 not seen since the collar started, 1 here,
// 2 lost (out of range or empty), 3 switched off. Radio is the only way to tell:
// a remote missing on Bluetooth may simply be a few metres too far away.
String loraPresence() {
  String digits;
#ifdef COLLARPET_REMOTE_IDS
  static const char *const ids[] = {COLLARPET_REMOTE_IDS};
  for (const char *id : ids) {
    char digit = '0';
    for (const LoRaRemote &r : loraRemotes) {
      if (strcmp(r.id, id) != 0) continue;
      digit = r.off ? '3' : millis() - r.lastSeenMs > LORA_REMOTE_STALE_MS ? '2' : '1';
    }
    digits += digit;
  }
#endif
  return digits;
}

int loraRemoteCount(int16_t *weakest = nullptr) {
  int count = 0;
  int16_t low = 0;
  for (const LoRaRemote &r : loraRemotes) {
    if (!r.id[0] || r.off || millis() - r.lastSeenMs > LORA_REMOTE_STALE_MS) continue;
    count++;
    if (r.rssi < low) low = r.rssi;
  }
  if (weakest) *weakest = count ? low : -127;
  return count;
}

// ---------------- Sending ----------------

void loraEnqueue(const char *packet) {
  if (loraQueueCount >= LORA_QUEUE_LEN) {
    Serial.println("[LORA] send queue full, packet dropped");
    return;
  }
  uint8_t slot = (loraQueueHead + loraQueueCount) % LORA_QUEUE_LEN;
  snprintf(loraQueue[slot], sizeof(loraQueue[slot]), "%s", packet);
  loraQueueCount++;
}

LoRaSend loraTransmit(const char *packet, uint32_t reserveMs) {
  uint32_t now = millis();

  // Listen first. Give up waiting after a while so that a permanent interferer
  // cannot silence the collar.
  if (loraBusyDefers < LORA_MAX_BUSY_DEFERS && radio.getRSSI(false) > cplora::BUSY_RSSI_DBM) {
    loraBusyDefers++;
    loraNextTxMs = now + 40 + random(120);
    return LORA_WAIT;
  }
  loraBusyDefers = 0;

  size_t len = strlen(packet);
  uint32_t airMs = radio.getTimeOnAir(len) / 1000 + 1;
  if (!loraAirtime.take(now, airMs, reserveMs)) return LORA_NO_AIRTIME;

  loraIrq = false;
  loraError = radio.startTransmit((const uint8_t *)packet, len);
  if (loraError != RADIOLIB_ERR_NONE) {
    Serial.printf("[LORA] transmit error %d\n", loraError);
    loraResumeReceive();
    return LORA_SENT;  // do not repeat a packet the radio refuses
  }
  loraTxActive = true;
  loraTxStartMs = now;
  loraTxTimeoutMs = airMs + 500;
  loraNextTxMs = now + airMs + 60;  // leave room for a remote to answer
  Serial.printf("[LORA] TX %s\n", packet);
  return LORA_SENT;
}

// For the remotes' automatic dark mode: 0 dark, 1 in between (keep), 2 bright.
int loraLightClass() {
  if (isnan(lightLux)) return 1;
  return lightLux <= 60 ? 0 : lightLux >= 120 ? 2 : 1;
}

// Shown on the remotes while Linux is away: the radio is still alive.
String loraStateWithoutPi() {
  const char *activity = "BRAIN OFFLINE";
  if (rebootMode) activity = "REBOOTING";
  else if (bootMode || wakeAnimation) activity = "WAKING UP";
  String p = rebootMode || bootMode || wakeAnimation ? "sleepy" : "confused";
  p += ",-1,";
  p += activity;
  p += ",radio only,";
  p += stealth ? "1" : "0";
  p += ",1,";
  p += String(batteryPresent ? batteryPercent : -1);
  p += ",0,0,0,0,0,0,0,0,0,,,";
  p += String(userLedPercent);
  p += ",";  // VU settings unknown
  return p;
}

// CP2|DIAG|<collar>|<version>,<BLE>,<EF>,<lux>,<temp x10>,<hPa>,<bpm>,<GPS fix>,<Pi link>
String loraDiagPacket() {
  String p = "CP2|DIAG|" + String(collarId) + "|" + loraPiDiag;
  p += "," + String(isnan(lightLux) ? -1 : (int)lroundf(lightLux));
  p += "," + String(isnan(tempC) ? -32768 : (int)lroundf(tempC * 10.0f));
  p += "," + String(isnan(pressureHpa) ? -1 : (int)lroundf(pressureHpa));
  p += "," + String(pulseContact && pulseBPM > 0 ? (int)lroundf(pulseBPM) : -1);
  p += String(gps.fix ? ",1" : ",0") + (piHandshake ? ",1" : ",0");
  return p;
}

void loraSendNext(uint32_t now) {
  if (loraQueueCount) {
    if (loraTransmit(loraQueue[loraQueueHead], 0) != LORA_WAIT) {
      loraQueueHead = (loraQueueHead + 1) % LORA_QUEUE_LEN;
      loraQueueCount--;
    }
    return;
  }

  if (now - loraLastBeaconMs >= loraBeaconWaitMs) loraBeaconDue = true;
  if (loraBeaconDue && (!loraLastBeaconMs || now - loraLastBeaconMs >= LORA_BEACON_MIN_GAP_MS)) {
    char packet[cplora::MAX_PACKET + 1];
    int remotes = loraRemoteCount();
    if (!cplora::buildBeacon(packet, sizeof(packet), COLLARPET_LORA_KEY, collarId,
                             remotes > 0 ? remotes : 1, loraNonce, COLLARPET_LORA_KEY_SET)) return;
    if (loraTransmit(packet, 3000) != LORA_WAIT) {
      loraBeaconDue = false;
      loraLastBeaconMs = now;
      loraBeaconWaitMs = cplora::spreadMs(LORA_BEACON_MS, esp_random());
    }
    return;
  }

  if (loraDiagDue) {
    if (loraTransmit(loraDiagPacket().c_str(), 10000) != LORA_WAIT) loraDiagDue = false;
    return;
  }

  // Nobody listening: save the airtime and the battery.
  if (!loraRemoteCount()) {
    loraLastState = "";
    return;
  }
  if (loraLastStateMs && now - loraLastStateMs < LORA_STATE_MIN_GAP_MS) return;
  String state = piHandshake && loraPetState.length() ? loraPetState : loraStateWithoutPi();
  state += "," + String(loraLightClass()) + "," + loraPresence();
  if (state == loraLastState && now - loraLastStateMs < LORA_STATE_REFRESH_MS) return;

  String packet = "CP2|PET|" + String(collarId) + "|" + state;
  LoRaSend result = loraTransmit(packet.c_str(), 15000);
  if (result == LORA_WAIT) return;
  loraLastStateMs = now;
  if (result == LORA_SENT) loraLastState = state;
}

// ---------------- Receiving ----------------

// Switches the remotes off or restarts them. `action` is SHUTDOWN or REBOOT,
// `except` the ID of a remote that stays on, "-" for none.
void loraTellRemotes(const char *action, const char *except) {
  static uint32_t seq = 0;
  char packet[cplora::MAX_PACKET + 1];
  if (!cplora::buildPower(packet, sizeof(packet), COLLARPET_LORA_KEY, loraNonce, collarId, ++seq, action, except)) return;
  loraEnqueue(packet);
  loraEnqueue(packet);  // nobody confirms this one; the number makes repeats harmless
  if (strcmp(action, "SHUTDOWN") == 0) {
    for (LoRaRemote &r : loraRemotes)
      if (r.id[0] && strcmp(r.id, except) != 0) r.off = true;  // one that missed it reports again
  }
  if (!COLLARPET_LORA_KEY_SET) {
    // For remotes with firmware v4.6. Newer ones ignore it.
    snprintf(packet, sizeof(packet), "CP1|POWER|%s|ALL|%s", collarId, action);
    loraEnqueue(packet);
  }
}

// A stealth change made while Linux was away must survive its return.
char loraOfflineStealthFrom[cplora::ID_SIZE] = {0};

void loraReportOfflineStealth() {
  if (!loraOfflineStealthFrom[0]) return;
  reply("LORA_CMD " + String(loraOfflineStealthFrom) + " 0 STEALTH|" + (stealth ? "1" : "0"));
  loraOfflineStealthFrom[0] = 0;
}

// Without Linux the collar can still be found, buzzed and darkened.
cplora::Status loraRunWithoutPi(const char *from, const char *command) {
  if (strcmp(command, "FIND") == 0) {
    if (stealth) return cplora::Status::DENIED;
    startFind();
    return cplora::Status::OK;
  }
  if (cplora::startsWith(command, "HAPTIC|")) {
    if (stealth) return cplora::Status::DENIED;
    hapticPlay(1, strcmp(command + 7, "DOUBLE") == 0 ? 1 : 0);
    return cplora::Status::OK;
  }
  if (cplora::startsWith(command, "STEALTH|")) {
    stealth = command[8] == '1';
    if (stealth) hapticStop();
    snprintf(loraOfflineStealthFrom, sizeof(loraOfflineStealthFrom), "%s", from);
    return cplora::Status::OK;
  }
  return cplora::Status::NO_BRAIN;
}

cplora::Status loraRunCommand(const char *from, const char *command, int16_t rssi) {
  if (strcmp(command, "DIAG") == 0) {
    loraDiagDue = true;
    return cplora::Status::OK;
  }
  if (strcmp(command, "SYNC") == 0) {  // a remote has just connected
    loraLastState = "";
    return cplora::Status::OK;
  }
  // The remotes belong to the radio network, so this works without Linux too.
  // loraHandleSignedCommand() sends it, after the acknowledgement.
  if (strcmp(command, "REMOTES|SHUTDOWN") == 0 || strcmp(command, "REMOTES|REBOOT") == 0) return cplora::Status::OK;
  if (cplora::startsWith(command, "REMOTES|")) return cplora::Status::DENIED;
  if (cplora::needsPrivateKey(command) && !COLLARPET_LORA_KEY_SET) {
    Serial.println("[LORA] power command refused: no private network key set");
    return cplora::Status::DENIED;
  }
  if (!piHandshake) return loraRunWithoutPi(from, command);

  reply("LORA_CMD " + String(from) + " " + String(rssi) + " " + command);
  return cplora::Status::OK;
}

void loraHandleSignedCommand(const char *packet, int16_t rssi) {
  cplora::Command cmd;
  if (!cplora::parseCommand(packet, COLLARPET_LORA_KEY, loraNonce, collarId, cmd)) {
    // Usually a remote that still has the nonce from before a collar restart.
    // A new beacon gives it the current one, and it retries by itself.
    Serial.println("[LORA] command with a wrong signature ignored");
    loraBeaconDue = true;
    return;
  }
  loraSawRemote(cmd.from, rssi);

  cplora::Status status = cplora::Status::OK;
  bool fresh = false;
  switch (loraReplay.check(cmd.from, cmd.seq, status)) {
    case cplora::ReplayGuard::FRESH:
      status = loraRunCommand(cmd.from, cmd.text, rssi);
      loraReplay.setStatus(cmd.from, status);
      fresh = true;
      break;
    case cplora::ReplayGuard::REPEAT:
      break;  // our ACK got lost: only answer again
    default:
      Serial.println("[LORA] old or unexpected command number ignored");
      return;
  }

  char ack[cplora::MAX_PACKET + 1];
  if (cplora::buildAck(ack, sizeof(ack), COLLARPET_LORA_KEY, loraNonce, collarId, cmd.from, cmd.seq, status))
    loraEnqueue(ack);
  if (!fresh || status != cplora::Status::OK) return;
  if (cplora::startsWith(cmd.text, "REMOTES|")) loraTellRemotes(cmd.text + 8, cmd.from);
  else if (strcmp(cmd.text, "POWER|REBOOT") == 0) loraTellRemotes("REBOOT", "-");
  // POWER|SHUTDOWN: loraPowerDown() tells them, whoever asked for it.
}

// CP1|CMD|<remote>|<command> from remotes that still run firmware v4.6.
void loraHandleOldCommand(const char *packet, int16_t rssi) {
  if (COLLARPET_LORA_KEY_SET) return;
  const char *p = packet + 8;
  char from[cplora::ID_SIZE];
  if (!cplora::nextField(p, from, sizeof(from)) || !cplora::isId(from) || !p) return;
  size_t len = strlen(p);
  if (!len || len >= cplora::MAX_COMMAND) return;
  for (size_t i = 0; i < len; ++i)
    if (p[i] < 33 || p[i] > 126) return;
  loraSawRemote(from, rssi);
  loraRunCommand(from, p, rssi);
}

void loraReceive() {
  uint8_t buf[256];
  size_t len = radio.getPacketLength();
  if (len > 255) len = 255;
  int16_t rc = radio.readData(buf, len);
  int16_t rssi = (int16_t)radio.getRSSI();
  loraResumeReceive();
  if (rc != RADIOLIB_ERR_NONE || len == 0) return;
  buf[len] = 0;

  const char *packet = (const char *)buf;
  if (strlen(packet) != len || !cplora::startsWith(packet, "CP")) return;

  if (cplora::startsWith(packet, "CP3|CMD|")) {
    if (cplora::commandIsFor(packet, collarId)) loraHandleSignedCommand(packet, rssi);
  } else if (cplora::startsWith(packet, "CP1|CMD|")) {
    loraHandleOldCommand(packet, rssi);
  } else if (cplora::startsWith(packet, "CP1|QUERY|")) {
    loraSawRemote(packet + 10, rssi);
    // Remotes repeat this as a keep-alive. The regular beacon covers those that
    // already know the collar, so answer at most every 10 s.
    if (millis() - loraLastBeaconMs >= 10000) loraBeaconDue = true;
  } else if (cplora::startsWith(packet, "CP1|BYE|")) {
    loraRemoteOff(packet + 8);
  } else if (cplora::startsWith(packet, "CP1|CANDIDATE|")) {
    loraSawRemote(packet + 14, rssi);
    loraBeaconDue = true;  // stop the election, the collar is master
  } else if (cplora::startsWith(packet, "CP1|MASTER|") && !cplora::isCollarBeacon(packet)) {
    const char *p = packet + 11;
    char from[cplora::ID_SIZE];
    if (cplora::nextField(p, from, sizeof(from))) loraSawRemote(from, rssi);
    loraBeaconDue = true;  // a remote believes it is master: tell it to yield
  }
}

// ---------------- Pi link ----------------

void loraSetPetState(const String &fields) {
  if (fields.length() <= 200) loraPetState = fields;
}

void loraSetPiDiag(const String &fields) {
  if (fields.length() <= 40) loraPiDiag = fields;
}

// LORA_STATUS <ok> <remotes> <weakest rssi> <private key> <airtime left %> <radio error>
void loraReportStatus() {
  int16_t weakest;
  int remotes = loraRemoteCount(&weakest);
  uint32_t left = loraAirtime.level(millis()) * 100 / cplora::AirtimeBudget::CAPACITY_MS;
  reply("LORA_STATUS " + String(loraOK ? 1 : 0) + " " + String(remotes) + " " + String(weakest) + " " +
        String(COLLARPET_LORA_KEY_SET) + " " + String(left) + " " + String(loraError));
}

// ---------------- Service ----------------

void loraService() {
  static uint32_t lastStatusMs = 0;
  uint32_t now = millis();

  if (now - lastStatusMs >= LORA_STATUS_MS) {
    lastStatusMs = now;
    loraReportStatus();
  }

  if (!loraOK) {
    // Survive a loose wire, but do not keep stalling the LEDs over a missing radio.
    uint32_t wait = loraFailedStarts < 5 ? LORA_RETRY_MS : LORA_RETRY_SLOW_MS;
    if (now - loraLastStartMs >= wait) loraStart();
    return;
  }

  if (loraIrq) {
    loraIrq = false;
    if (loraTxActive) {
      radio.finishTransmit();
      loraResumeReceive();
    } else {
      loraReceive();
    }
  } else if (loraTxActive && now - loraTxStartMs > loraTxTimeoutMs) {
    Serial.println("[LORA] transmit timed out, check DIO1 (GPIO 43)");
    radio.finishTransmit();
    loraResumeReceive();
  }

  if (loraOK && !loraTxActive && (int32_t)(now - loraNextTxMs) >= 0) loraSendNext(now);
}

// Every orderly shutdown ends here, whether it came from a remote, the PT35 or
// the voice control. Switch the remotes off as well, say goodbye, then put the radio to sleep and keep NSS high: a floating chip
// select would wake it again while the ESP32 sleeps.
void loraPowerDown() {
  if (!loraOK) return;
  char packet[48];
  snprintf(packet, sizeof(packet), "CP1|MASTER_LEAVING|%s", collarId);
  loraTellRemotes("SHUTDOWN", "-");
  loraEnqueue(packet);
  uint32_t start = millis();
  while (loraOK && (loraQueueCount || loraTxActive) && millis() - start < 4000) {
    loraService();
    delay(2);
  }
  radio.sleep();
  digitalWrite(PIN_LORA_NSS, HIGH);
  gpio_hold_en((gpio_num_t)PIN_LORA_NSS);
}
