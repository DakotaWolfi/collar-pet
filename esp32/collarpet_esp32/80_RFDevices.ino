// ============================================================================
// 80 RFDevices
// CollarPet ESP32-S3
// ============================================================================

// ---------------- RF device slots ----------------

static constexpr int MAX_RF_DEVICES = 12;
RFDevice rf[MAX_RF_DEVICES];
uint32_t nextBirthOrder = 1;

int findDevice(uint32_t id) {
  for (int i = 0; i < MAX_RF_DEVICES; ++i)
    if (rf[i].used && rf[i].id == id) return i;
  return -1;
}

int freeDeviceSlot() {
  for (int i = 0; i < MAX_RF_DEVICES; ++i)
    if (!rf[i].used) return i;
  return -1;
}

void upsertDevice(uint32_t id, DeviceType type, int rssi) {
  int idx = findDevice(id);
  bool genuinelyNew = false;

  if (idx < 0) {
    idx = freeDeviceSlot();
    if (idx < 0) return;

    genuinelyNew = true;
    rf[idx].used = true;
    rf[idx].id = id;
    rf[idx].type = type;
    rf[idx].birthOrder = nextBirthOrder++;
  }

  rf[idx].type = type;
  rf[idx].rssi = rssi;
  rf[idx].lastUpdateMs = millis();

  // Haptics are punctuation, not a continuous RSSI indicator.
  // Only buzz when a device gets a genuinely new persistent slot.
  // Startup suppression prevents a pocket full of already-visible badges
  // from machine-gunning the LRA when the collar boots.
  if (
    genuinelyNew &&
    !stealth &&
    !failsafe &&
    millis() >= HAPTIC_STARTUP_SUPPRESS_MS
  ) {
    if (type == DEV_BADGE) {
      hapticPlay(1);      // one short click
    }
    else if (type == DEV_FOX) {
      hapticPlay(1, 1);   // double click
    }
  }
}

void removeDevice(uint32_t id) {
  int idx = findDevice(id);
  if (idx < 0) return;

  // Do NOT immediately destroy the persistent slot.
  // Mark it invisible while retaining the identity until the normal
  // DEVICE_SLOT_GRACE_MS expiry. If BLE drops for a moment and the same
  // device returns, it keeps its slot and does not buzz again.
  uint32_t now = millis();
  rf[idx].lastUpdateMs = now - DEVICE_STALE_MS - 1;
}

void clearDevices() {
  for (auto &d : rf) d.used = false;
}

int activeDevices(int *indices, int maxCount) {
  int count = 0;
  uint32_t now = millis();

  for (int i = 0; i < MAX_RF_DEVICES; ++i) {
    if (!rf[i].used) continue;

    if (now - rf[i].lastUpdateMs > DEVICE_SLOT_GRACE_MS) {
      rf[i].used = false;
      continue;
    }

    if (now - rf[i].lastUpdateMs <= DEVICE_STALE_MS && count < maxCount)
      indices[count++] = i;
  }

  for (int a = 0; a < count; ++a) {
    for (int b = a + 1; b < count; ++b) {
      if (rf[indices[b]].birthOrder < rf[indices[a]].birthOrder) {
        int t = indices[a];
        indices[a] = indices[b];
        indices[b] = t;
      }
    }
  }

  anyRFDevice = count > 0;
  return count;
}

