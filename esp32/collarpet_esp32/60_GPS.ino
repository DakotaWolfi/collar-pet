// ============================================================================
// 60 GPS
// CollarPet ESP32-S3
// ============================================================================

// ---------------- GPS / NMEA ----------------

struct GPSState {
  bool fix = false;
  double lat = 0;
  double lon = 0;
  float speedKmh = 0;
  int sats = 0;
  float hdop = 99;
  float altitudeM = 0;
  uint32_t lastUpdateMs = 0;
} gps;

String gpsLine;

double nmeaCoord(const String &raw, char hemi) {
  double value = raw.toDouble();
  int deg = (int)(value / 100.0);
  double minutes = value - deg * 100.0;
  double result = deg + minutes / 60.0;
  if (hemi == 'S' || hemi == 'W') result = -result;
  return result;
}

int splitCSV(const String &line, String *parts, int maxParts) {
  int count = 0, start = 0;
  for (int i = 0; i <= (int)line.length() && count < maxParts; ++i) {
    if (i == (int)line.length() || line[i] == ',') {
      parts[count++] = line.substring(start, i);
      start = i + 1;
    }
  }
  return count;
}

void parseNMEA(const String &line) {
  String p[20];
  int n = splitCSV(line, p, 20);
  if (n < 2) return;

  if (p[0] == "$GNRMC" || p[0] == "$GPRMC") {
    if (n >= 8) {
      gps.fix = (p[2] == "A");
      if (gps.fix) {
        gps.lat = nmeaCoord(p[3], p[4].length() ? p[4][0] : 'N');
        gps.lon = nmeaCoord(p[5], p[6].length() ? p[6][0] : 'E');
        gps.speedKmh = p[7].toFloat() * 1.852f;
      }
      gps.lastUpdateMs = millis();
    }
  }

  if (p[0] == "$GNGGA" || p[0] == "$GPGGA") {
    if (n >= 10) {
      gps.fix = p[6].toInt() > 0;
      gps.sats = p[7].toInt();
      gps.hdop = p[8].toFloat();
      gps.altitudeM = p[9].toFloat();
      gps.lastUpdateMs = millis();
    }
  }
}

void serviceGPS() {
  while (GPSSerial.available()) {
    char c = (char)GPSSerial.read();
    if (c == '\n') {
      gpsLine.trim();
      if (gpsLine.length()) parseNMEA(gpsLine);
      gpsLine = "";
    } else if (c != '\r') {
      if (gpsLine.length() < 160) gpsLine += c;
      else gpsLine = "";
    }
  }
}


