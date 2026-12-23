// PC test for collarpet_lora.h. Run through tests/run_tests.py.
#include "../esp32/collarpet_esp32/collarpet_lora.h"

#include <string>
#include <vector>

// Small SHA-256 for the PC only. The ESP32 uses mbedTLS.
static void sha256(const std::string &in, uint8_t out[32]) {
  static const uint32_t K[64] = {
      0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
      0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
      0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
      0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
      0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
      0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
      0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
      0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
  uint32_t h[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
  std::string m = in;
  m.push_back((char)0x80);
  while (m.size() % 64 != 56) m.push_back(0);
  uint64_t bits = (uint64_t)in.size() * 8;
  for (int i = 7; i >= 0; --i) m.push_back((char)(bits >> (i * 8)));
  auto rot = [](uint32_t x, int n) { return (x >> n) | (x << (32 - n)); };
  for (size_t o = 0; o < m.size(); o += 64) {
    uint32_t w[64];
    for (int i = 0; i < 16; ++i)
      w[i] = (uint32_t)(uint8_t)m[o+i*4] << 24 | (uint32_t)(uint8_t)m[o+i*4+1] << 16 |
             (uint32_t)(uint8_t)m[o+i*4+2] << 8 | (uint8_t)m[o+i*4+3];
    for (int i = 16; i < 64; ++i)
      w[i] = w[i-16] + (rot(w[i-15],7) ^ rot(w[i-15],18) ^ (w[i-15] >> 3)) + w[i-7] +
             (rot(w[i-2],17) ^ rot(w[i-2],19) ^ (w[i-2] >> 10));
    uint32_t v[8];
    memcpy(v, h, sizeof(v));
    for (int i = 0; i < 64; ++i) {
      uint32_t t1 = v[7] + (rot(v[4],6) ^ rot(v[4],11) ^ rot(v[4],25)) + ((v[4] & v[5]) ^ (~v[4] & v[6])) + K[i] + w[i];
      uint32_t t2 = (rot(v[0],2) ^ rot(v[0],13) ^ rot(v[0],22)) + ((v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]));
      for (int j = 7; j > 0; --j) v[j] = v[j-1];
      v[4] += t1;
      v[0] = t1 + t2;
    }
    for (int i = 0; i < 8; ++i) h[i] += v[i];
  }
  for (int i = 0; i < 32; ++i) out[i] = (uint8_t)(h[i/4] >> (24 - 8 * (i % 4)));
}

bool cpHmacSha256(const char *key, const char *msg, size_t len, uint8_t out[32]) {
  std::string k = key;
  uint8_t d[32];
  if (k.size() > 64) { sha256(k, d); k.assign((char *)d, 32); }
  k.resize(64, 0);
  std::string inner, outer;
  for (char c : k) { inner.push_back(c ^ 0x36); outer.push_back(c ^ 0x5c); }
  sha256(inner + std::string(msg, len), d);
  sha256(outer + std::string((char *)d, 32), out);
  return true;
}

using namespace cplora;
static int failures = 0;
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); failures++; } } while (0)

static const char *KEY = "test-key", *COLLAR = "AABBCCDDEEFF", *REMOTE = "0123456789AB";

int main() {
  // RFC 4231, test case 2: proves the PC helper, so the MACs below mean something.
  uint8_t d[32];
  cpHmacSha256("Jefe", "what do ya want for nothing?", 28, d);
  CHECK(d[0] == 0x5b && d[1] == 0xdc && d[2] == 0xc1 && d[31] == 0x43);

  char p[MAX_PACKET + 1];
  bool sig = false;

  // Beacon
  Beacon b;
  CHECK(buildBeacon(p, sizeof(p), KEY, COLLAR, 3, "00c0ffee", true));
  CHECK(isCollarBeacon(p) && parseBeacon(p, KEY, b, sig) && sig);
  CHECK(!strcmp(b.collar, COLLAR) && !strcmp(b.nonce, "00c0ffee") && b.networkSize == 3 && b.keySet);
  CHECK(parseBeacon(p, "other-key", b, sig) && !sig);
  // What firmware v4.6 reads: id up to the bar, then toInt() on the rest.
  std::string rest = std::string(p).substr(11);
  CHECK(rest.substr(0, rest.find('|')) == COLLAR && atoi(rest.c_str() + rest.find('|') + 1) == 3);
  CHECK(!isCollarBeacon("CP1|MASTER|0123456789AB|2"));

  // Command: the text itself contains bars
  Command c;
  CHECK(buildCommand(p, sizeof(p), KEY, "00c0ffee", COLLAR, REMOTE, 4097, "GEAR|TAIL|ENABLE|1"));
  std::string good = p;
  CHECK(parseCommand(p, KEY, "00c0ffee", COLLAR, c));
  CHECK(!strcmp(c.from, REMOTE) && c.seq == 4097 && !strcmp(c.text, "GEAR|TAIL|ENABLE|1"));
  CHECK(!parseCommand(p, "wrong", "00c0ffee", COLLAR, c));   // wrong key
  CHECK(!parseCommand(p, KEY, "00c0ffef", COLLAR, c));       // recorded before a restart
  CHECK(!parseCommand(p, KEY, "00c0ffee", REMOTE, c));       // another collar
  for (size_t i = 0; i < good.size(); ++i) {                 // any changed character
    std::string bad = good;
    bad[i] ^= 1;
    CHECK(!parseCommand(bad.c_str(), KEY, "00c0ffee", COLLAR, c));
  }
  for (size_t i = 0; i < good.size(); ++i)                   // any truncation
    CHECK(!parseCommand(good.substr(0, i).c_str(), KEY, "00c0ffee", COLLAR, c));
  // A valid signature must still not smuggle spaces or newlines onto the UART.
  CHECK(buildCommand(p, sizeof(p), KEY, "n", COLLAR, REMOTE, 1, "FIND\nPOWERDOWN") && !parseCommand(p, KEY, "n", COLLAR, c));
  CHECK(buildCommand(p, sizeof(p), KEY, "n", COLLAR, REMOTE, 1, "A B") && !parseCommand(p, KEY, "n", COLLAR, c));
  CHECK(!buildCommand(p, sizeof(p), KEY, "n", COLLAR, REMOTE, 1, std::string(MAX_COMMAND, 'x').c_str()));
  CHECK(buildCommand(p, sizeof(p), KEY, "00c0ffee", COLLAR, REMOTE, 0xFFFFFFFF, std::string(MAX_COMMAND - 1, 'x').c_str()));
  CHECK(parseCommand(p, KEY, "00c0ffee", COLLAR, c) && c.seq == 0xFFFFFFFF);

  // ACK
  uint32_t seq = 0;
  Status st;
  CHECK(buildAck(p, sizeof(p), KEY, "n", COLLAR, REMOTE, 9, Status::DENIED));
  CHECK(parseAck(p, KEY, "n", COLLAR, REMOTE, seq, st) && seq == 9 && st == Status::DENIED);
  CHECK(!parseAck(p, KEY, "n", COLLAR, COLLAR, seq, st));
  CHECK(!parseAck(p, KEY, "m", COLLAR, REMOTE, seq, st));

  // Shutdown and reboot of the remotes
  char action[12], except[ID_SIZE];
  CHECK(buildPower(p, sizeof(p), KEY, "n", COLLAR, 3, "SHUTDOWN", REMOTE));
  CHECK(parsePower(p, KEY, "n", COLLAR, seq, action, sizeof(action), except, sizeof(except)));
  CHECK(seq == 3 && !strcmp(action, "SHUTDOWN") && !strcmp(except, REMOTE));
  CHECK(!parsePower(p, "wrong", "n", COLLAR, seq, action, sizeof(action), except, sizeof(except)));
  CHECK(!parsePower(p, KEY, "m", COLLAR, seq, action, sizeof(action), except, sizeof(except)));
  CHECK(!parsePower(p, KEY, "n", REMOTE, seq, action, sizeof(action), except, sizeof(except)));
  CHECK(buildPower(p, sizeof(p), KEY, "n", COLLAR, 4, "REBOOT", "-"));
  CHECK(parsePower(p, KEY, "n", COLLAR, seq, action, sizeof(action), except, sizeof(except)));
  CHECK(seq == 4 && !strcmp(action, "REBOOT") && !strcmp(except, "-"));
  CHECK(needsPrivateKey("POWER|REBOOT") && !needsPrivateKey("FIND"));

  // Replay guard
  ReplayGuard g;
  st = Status::UNKNOWN;
  CHECK(g.check(REMOTE, 10, st) == ReplayGuard::FRESH);
  g.setStatus(REMOTE, Status::NO_BRAIN);
  CHECK(g.check(REMOTE, 10, st) == ReplayGuard::REPEAT && st == Status::NO_BRAIN);
  CHECK(g.check(REMOTE, 9, st) == ReplayGuard::STALE);
  CHECK(g.check(REMOTE, 11, st) == ReplayGuard::FRESH);
  for (int i = 0; i < 15; ++i) {
    char id[ID_SIZE];
    snprintf(id, sizeof(id), "%012X", i);
    CHECK(g.check(id, 1, st) == ReplayGuard::FRESH);
  }
  CHECK(g.check("FFFFFFFFFFFF", 1, st) == ReplayGuard::FULL);
  CHECK(g.check(REMOTE, 11, st) == ReplayGuard::REPEAT);

  // Airtime: send as much as allowed for 3 hours, no hour may exceed 10 %.
  for (uint32_t start : {0u, 0xFFFFFFFFu - 1800000u}) {  // also across the millis() wrap
    AirtimeBudget budget;
    budget.take(start, 0);
    std::vector<uint32_t> sent;
    for (uint32_t t = 0; t < 3 * 3600000u; t += 600)
      if (budget.take(start + t, 600)) sent.push_back(t);
    size_t tail = 0;
    uint32_t worst = 0;
    for (size_t head = 0; head < sent.size(); ++head) {
      while (sent[head] - sent[tail] >= 3600000u) tail++;
      uint32_t used = (uint32_t)(head - tail + 1) * 600;
      if (used > worst) worst = used;
    }
    printf("  worst hour of airtime: %.1f s of 360 s\n", worst / 1000.0);
    CHECK(worst <= 360000u && worst > 300000u);
  }
  // Repeat times vary between 70 and 100 %.
  uint32_t shortest = 30000, longest = 0;
  for (uint32_t r = 0; r < 20000; ++r) {
    uint32_t ms = spreadMs(30000, r);
    if (ms < shortest) shortest = ms;
    if (ms > longest) longest = ms;
  }
  CHECK(shortest == 21000 && longest == 30000);
  CHECK(spreadMs(5000, 0xFFFFFFFFu) >= 3500 && spreadMs(5000, 0xFFFFFFFFu) <= 5000);

  AirtimeBudget low;
  CHECK(low.take(0, 50000) && !low.take(0, 600, 15000) && low.take(0, 600));

  printf(failures ? "%d checks FAILED\n" : "protocol checks passed\n", failures);
  return failures != 0;
}
