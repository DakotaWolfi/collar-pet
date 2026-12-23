// CollarPet LoRa protocol: shared by the collar (esp32/) and the remotes (remote/).
//
// THIS FILE EXISTS TWICE. Arduino cannot share a header between two sketch
// folders, so keep both copies identical. tests/run_tests.py fails if they differ.
//
// Everything here is plain C++ without Arduino or radio calls, so the same code
// is tested on a PC. Packet formats are documented in docs/REMOTE_NETWORK.md.
#pragma once

#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <initializer_list>

// The network key lives in collarpet_secrets.h, which git ignores.
// tools/make_lora_key.py creates it for both sketches.
#if defined(__has_include)
#if __has_include("collarpet_secrets.h")
#include "collarpet_secrets.h"
#endif
#endif

#ifdef COLLARPET_LORA_KEY
#define COLLARPET_LORA_KEY_SET 1
#else
#define COLLARPET_LORA_KEY "collarpet-open-network"
#define COLLARPET_LORA_KEY_SET 0
#endif

// HMAC-SHA256. mbedTLS on the ESP32; the PC test supplies its own.
#ifdef ARDUINO
#include <mbedtls/md.h>
inline bool cpHmacSha256(const char *key, const char *msg, size_t len, uint8_t out[32]) {
  return mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
                         (const unsigned char *)key, strlen(key),
                         (const unsigned char *)msg, len, out) == 0;
}
#else
bool cpHmacSha256(const char *key, const char *msg, size_t len, uint8_t out[32]);
#endif

namespace cplora {

// ---------------- Radio settings: must match on every device ----------------

// 1: 869.850 MHz with 5 mW, away from Meshtastic.
// 0: 869.525 MHz with 25 mW. More range, but this is Meshtastic's default slot
//    in Europe and very busy at hacker events. Remotes with firmware v4.6 and
//    older only know this one.
// Change it in both copies of this file, then flash the collar and all remotes.
#define COLLARPET_LORA_QUIET_CHANNEL 1

#if COLLARPET_LORA_QUIET_CHANNEL
static constexpr float FREQ_MHZ = 869.850f;  // EU band 869.70-870.00 MHz
static constexpr int8_t TX_DBM = 7;          // 5 mW e.r.p. limit
#else
static constexpr float FREQ_MHZ = 869.525f;  // EU band 869.40-869.65 MHz, 10 % duty cycle
static constexpr int8_t TX_DBM = 14;
#endif
static constexpr float BW_KHZ = 125.0f;
static constexpr uint8_t SF = 8;
static constexpr uint8_t CR = 7;
static constexpr uint16_t PREAMBLE = 8;
static constexpr float TCXO_V = 1.6f;        // proven on the remotes' HT-RA62
static constexpr float BUSY_RSSI_DBM = -90.0f;

static constexpr size_t MAX_PACKET = 250;
static constexpr size_t MAX_COMMAND = 64;
static constexpr size_t ID_SIZE = 13;        // 12 hex digits + NUL
static constexpr size_t NONCE_SIZE = 9;      // 8 hex digits + NUL
static constexpr size_t MAC_HEX = 16;        // 64-bit truncated HMAC

// ---------------- Signing ----------------

inline bool macFor(const char *key, const char *body, size_t bodyLen,
                   const char *nonce, char out[MAC_HEX + 1]) {
  char msg[MAX_PACKET + NONCE_SIZE + 2];
  size_t nonceLen = strlen(nonce);
  if (bodyLen + 1 + nonceLen >= sizeof(msg)) return false;
  memcpy(msg, body, bodyLen);
  msg[bodyLen] = '#';
  memcpy(msg + bodyLen + 1, nonce, nonceLen);

  uint8_t digest[32];
  if (!cpHmacSha256(key, msg, bodyLen + 1 + nonceLen, digest)) return false;
  for (size_t i = 0; i < MAC_HEX / 2; ++i) snprintf(out + i * 2, 3, "%02x", digest[i]);
  return true;
}

// Appends "|<mac>" to a packet.
inline bool sign(char *packet, size_t cap, const char *key, const char *nonce) {
  size_t len = strlen(packet);
  char mac[MAC_HEX + 1];
  if (len + 1 + MAC_HEX + 1 > cap || len + 1 + MAC_HEX > MAX_PACKET) return false;
  if (!macFor(key, packet, len, nonce, mac)) return false;
  packet[len] = '|';
  memcpy(packet + len + 1, mac, MAC_HEX + 1);
  return true;
}

// Checks the trailing "|<mac>" and removes it when it is right.
inline bool verifyAndStrip(char *packet, const char *key, const char *nonce) {
  char *bar = strrchr(packet, '|');
  if (!bar || strlen(bar + 1) != MAC_HEX) return false;
  char mac[MAC_HEX + 1];
  if (!macFor(key, packet, (size_t)(bar - packet), nonce, mac)) return false;
  uint8_t diff = 0;
  for (size_t i = 0; i < MAC_HEX; ++i) diff |= (uint8_t)(mac[i] ^ bar[1 + i]);
  if (diff) return false;
  *bar = '\0';
  return true;
}

// ---------------- Field helpers ----------------

inline bool startsWith(const char *s, const char *prefix) {
  return strncmp(s, prefix, strlen(prefix)) == 0;
}

// Copies the field up to the next '|' (or the end). Moves p past the '|', or to
// nullptr after the last field. Fails on an empty or oversized field.
inline bool nextField(const char *&p, char *out, size_t cap) {
  if (!p) return false;
  const char *bar = strchr(p, '|');
  size_t len = bar ? (size_t)(bar - p) : strlen(p);
  if (len == 0 || len >= cap) return false;
  memcpy(out, p, len);
  out[len] = '\0';
  p = bar ? bar + 1 : nullptr;
  return true;
}

inline bool isId(const char *s) {
  size_t n = 0;
  for (; s[n]; ++n) {
    bool hex = (s[n] >= '0' && s[n] <= '9') || (s[n] >= 'A' && s[n] <= 'F');
    if (!hex) return false;
  }
  return n == ID_SIZE - 1;
}

inline bool parseU32(const char *s, uint32_t &out) {
  if (*s < '0' || *s > '9') return false;
  char *end = nullptr;
  unsigned long long v = strtoull(s, &end, 10);
  if (*end || v > 0xFFFFFFFFull) return false;
  out = (uint32_t)v;
  return true;
}

// ---------------- Collar beacon ----------------
// CP1|MASTER|<collar>|<network size>|COLLAR|<nonce>|<K or O>|<mac>
//
// Old remotes read only the first four fields and accept the collar as their
// master. K means a private network key is set, O means open.

struct Beacon {
  char collar[ID_SIZE];
  char nonce[NONCE_SIZE];
  uint32_t networkSize;
  bool keySet;
};

inline bool buildBeacon(char *out, size_t cap, const char *key, const char *collar,
                        uint32_t networkSize, const char *nonce, bool keySet) {
  int n = snprintf(out, cap, "CP1|MASTER|%s|%lu|COLLAR|%s|%c", collar,
                   (unsigned long)networkSize, nonce, keySet ? 'K' : 'O');
  return n > 0 && (size_t)n < cap && sign(out, cap, key, nonce);
}

inline bool isCollarBeacon(const char *packet) {
  return startsWith(packet, "CP1|MASTER|") && strstr(packet, "|COLLAR|") != nullptr;
}

// signatureOk is reported separately: a remote without the key may still show
// the pet, while a remote with a key must ignore beacons that fail.
inline bool parseBeacon(const char *packet, const char *key, Beacon &out, bool &signatureOk) {
  char buf[MAX_PACKET + 1];
  if (!isCollarBeacon(packet) || strlen(packet) >= sizeof(buf)) return false;

  const char *p = packet + strlen("CP1|MASTER|");
  char size[11], tag[8], flag[2];
  if (!nextField(p, out.collar, sizeof(out.collar)) || !isId(out.collar)) return false;
  if (!nextField(p, size, sizeof(size)) || !parseU32(size, out.networkSize)) return false;
  if (!nextField(p, tag, sizeof(tag)) || strcmp(tag, "COLLAR") != 0) return false;
  if (!nextField(p, out.nonce, sizeof(out.nonce))) return false;
  if (!nextField(p, flag, sizeof(flag))) return false;
  out.keySet = flag[0] == 'K';

  strcpy(buf, packet);
  signatureOk = verifyAndStrip(buf, key, out.nonce);
  return true;
}

// ---------------- Commands and acknowledgements ----------------
// CP3|CMD|<collar>|<remote>|<seq>|<command>|<mac>
// CP3|ACK|<collar>|<remote>|<seq>|<status>|<mac>
// The nonce is mixed into the mac, so packets recorded before a collar restart
// are worthless afterwards.

struct Command {
  char from[ID_SIZE];
  uint32_t seq;
  char text[MAX_COMMAND];
};

enum class Status : uint8_t { OK, NO_BRAIN, DENIED, UNKNOWN };

inline const char *statusName(Status s) {
  switch (s) {
    case Status::OK: return "OK";
    case Status::NO_BRAIN: return "NOBRAIN";
    case Status::DENIED: return "DENIED";
    default: return "?";
  }
}

inline bool buildCommand(char *out, size_t cap, const char *key, const char *nonce,
                         const char *collar, const char *from, uint32_t seq, const char *text) {
  if (!*text || strlen(text) >= MAX_COMMAND) return false;
  int n = snprintf(out, cap, "CP3|CMD|%s|%s|%lu|%s", collar, from, (unsigned long)seq, text);
  return n > 0 && (size_t)n < cap && sign(out, cap, key, nonce);
}

// True when the packet is addressed to this collar, whatever its signature.
inline bool commandIsFor(const char *packet, const char *collar) {
  return startsWith(packet, "CP3|CMD|") && strncmp(packet + 8, collar, ID_SIZE - 1) == 0 &&
         packet[8 + ID_SIZE - 1] == '|';
}

inline bool parseCommand(const char *packet, const char *key, const char *nonce,
                         const char *collar, Command &out) {
  char buf[MAX_PACKET + 1];
  if (!commandIsFor(packet, collar) || strlen(packet) >= sizeof(buf)) return false;
  strcpy(buf, packet);
  if (!verifyAndStrip(buf, key, nonce)) return false;

  const char *p = buf + 8 + ID_SIZE;
  char seq[11];
  if (!nextField(p, out.from, sizeof(out.from)) || !isId(out.from)) return false;
  if (!nextField(p, seq, sizeof(seq)) || !parseU32(seq, out.seq) || !p) return false;
  size_t len = strlen(p);  // the command itself may contain '|'
  if (len == 0 || len >= sizeof(out.text)) return false;
  for (size_t i = 0; i < len; ++i)
    if (p[i] < 33 || p[i] > 126) return false;  // it becomes one word on a UART line
  memcpy(out.text, p, len + 1);
  return true;
}

inline bool buildAck(char *out, size_t cap, const char *key, const char *nonce,
                     const char *collar, const char *to, uint32_t seq, Status status) {
  int n = snprintf(out, cap, "CP3|ACK|%s|%s|%lu|%s", collar, to, (unsigned long)seq, statusName(status));
  return n > 0 && (size_t)n < cap && sign(out, cap, key, nonce);
}

inline bool parseAck(const char *packet, const char *key, const char *nonce,
                     const char *collar, const char *self, uint32_t &seq, Status &status) {
  char buf[MAX_PACKET + 1];
  if (!startsWith(packet, "CP3|ACK|") || strlen(packet) >= sizeof(buf)) return false;
  strcpy(buf, packet);
  if (!verifyAndStrip(buf, key, nonce)) return false;

  const char *p = buf + 8;
  char id[ID_SIZE], num[11], st[12];
  if (!nextField(p, id, sizeof(id)) || strcmp(id, collar) != 0) return false;
  if (!nextField(p, id, sizeof(id)) || strcmp(id, self) != 0) return false;
  if (!nextField(p, num, sizeof(num)) || !parseU32(num, seq)) return false;
  if (!nextField(p, st, sizeof(st))) return false;
  status = Status::UNKNOWN;
  for (Status s : {Status::OK, Status::NO_BRAIN, Status::DENIED})
    if (strcmp(st, statusName(s)) == 0) status = s;
  return true;
}

// Network-wide shutdown from the collar. The unsigned CP1|POWER form is still
// sent on open networks for old remotes.
// CP3|POWER|<collar>|<action>|<mac>
// `except` is the ID of a remote that must stay on, or "-". `seq` counts up
// within one collar boot so that a recorded packet cannot be used again.
inline bool buildPower(char *out, size_t cap, const char *key, const char *nonce,
                       const char *collar, uint32_t seq, const char *action, const char *except) {
  int n = snprintf(out, cap, "CP3|POWER|%s|%lu|%s|%s", collar, (unsigned long)seq, action, except);
  return n > 0 && (size_t)n < cap && sign(out, cap, key, nonce);
}

inline bool parsePower(const char *packet, const char *key, const char *nonce,
                       const char *collar, uint32_t &seq, char *action, size_t actionCap,
                       char *except, size_t exceptCap) {
  char buf[MAX_PACKET + 1];
  if (!startsWith(packet, "CP3|POWER|") || strlen(packet) >= sizeof(buf)) return false;
  strcpy(buf, packet);
  if (!verifyAndStrip(buf, key, nonce)) return false;
  const char *p = buf + 10;
  char id[ID_SIZE];
  char number[11];
  if (!nextField(p, id, sizeof(id)) || strcmp(id, collar) != 0 || !nextField(p, number, sizeof(number)) ||
      !nextField(p, action, actionCap) || !nextField(p, except, exceptCap)) return false;
  seq = (uint32_t)strtoul(number, nullptr, 10);
  return seq != 0;
}

// ---------------- Replay protection ----------------
// Each remote counts upwards. A repeated number is a retry after a lost ACK:
// answer it again, but do not run the command twice.

class ReplayGuard {
 public:
  enum Result : uint8_t { FRESH, REPEAT, STALE, FULL };

  Result check(const char *from, uint32_t seq, Status &previous) {
    Slot *free = nullptr;
    for (Slot &s : slots_) {
      if (!s.id[0]) {
        if (!free) free = &s;
        continue;
      }
      if (strcmp(s.id, from) != 0) continue;
      if (seq == s.seq) {
        previous = s.status;
        return REPEAT;
      }
      if (seq < s.seq) return STALE;
      s.seq = seq;
      s.status = Status::OK;
      return FRESH;
    }
    if (!free) return FULL;  // never evict: that would reopen the replay window
    snprintf(free->id, sizeof(free->id), "%s", from);
    free->seq = seq;
    free->status = Status::OK;
    return FRESH;
  }

  void setStatus(const char *from, Status status) {
    for (Slot &s : slots_)
      if (strcmp(s.id, from) == 0) s.status = status;
  }

 private:
  struct Slot {
    char id[ID_SIZE] = {0};
    uint32_t seq = 0;
    Status status = Status::OK;
  };
  Slot slots_[16];
};

// ---------------- Timing ----------------

// Shortens a repeat time by a random 0-30 %. With identical fixed times two
// radios that once send together keep doing so, and a radio that sends is deaf.
inline uint32_t spreadMs(uint32_t ms, uint32_t randomValue) { return ms - randomValue % (ms * 3 / 10 + 1); }

// ---------------- Airtime ----------------
// 869.40-869.65 MHz allows 10 % per hour. The bucket refills at 8 % and holds
// 60 s, so the worst hour is 348 s, below the 360 s limit.

class AirtimeBudget {
 public:
  static constexpr uint32_t CAPACITY_MS = 60000;

  // reserveMs keeps airtime back for more important packets.
  bool take(uint32_t nowMs, uint32_t costMs, uint32_t reserveMs = 0) {
    refill(nowMs);
    if (level_ < (float)costMs + (float)reserveMs) return false;
    level_ -= (float)costMs;
    return true;
  }

  uint32_t level(uint32_t nowMs) {
    refill(nowMs);
    return (uint32_t)level_;
  }

 private:
  void refill(uint32_t nowMs) {
    level_ += (float)(uint32_t)(nowMs - last_) * 0.08f;
    if (level_ > (float)CAPACITY_MS) level_ = (float)CAPACITY_MS;
    last_ = nowMs;
  }
  float level_ = CAPACITY_MS;
  uint32_t last_ = 0;
};

// ---------------- Command policy ----------------

// Power commands switch off a worn device, so they need a private key.
inline bool needsPrivateKey(const char *command) { return startsWith(command, "POWER|"); }

}  // namespace cplora
