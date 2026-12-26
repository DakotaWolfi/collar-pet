// Pats without a collar. With a file name it replays a recording ("x,y,z" in 1/4096 g, "B" = buzzer).
#include <cstdio>
#include <functional>
#include <cstdlib>
#include "../esp32/collarpet_esp32/collarpet_pat.h"
using cppat::Detector;
static const float PI2 = 6.2831853f;

struct Count { int knocks = 0, pats = 0, boops = 0, scritches = 0; };
struct Way { float x, y, z; };
// The collar as it is worn: up is mostly -X, the display looks forward, Y is left and right.
static const Way UP{-0.95f, 0.0f, 0.31f}, FRONT{0.31f, 0.0f, 0.95f}, SIDE{0.0f, 1.0f, 0.0f};

static Count play(float seconds, const std::function<float(float)> &push, bool buzz = false, Way w = UP) {
  Detector d; Count c; unsigned seed = 1;
  for (int i = 0; i < seconds * cppat::RATE_HZ; ++i) {
    const float t = i / cppat::RATE_HZ;
    seed = seed * 1103515245u + 12345u;
    const float noise = (((seed >> 16) & 1023) / 1023.0f - 0.5f) * 0.02f, p = push(t);
    const auto r = d.add(UP.x + noise + w.x * p, UP.y - noise + w.y * p, UP.z + noise + w.z * p, buzz);
    if (r == Detector::KNOCK || r == Detector::PAT) c.knocks++;
    if (r == Detector::BOOP) c.boops++;
    if (r == Detector::SCRITCH) c.scritches++;
    if (r == Detector::PAT) c.pats++;
  }
  return c;
}
// A knock that rings out a little.
static float knock(float t, float at, float g, float length = 0.012f) {
  t -= at;
  return t < 0 ? 0 : g * expf(-t / length) * cosf(PI2 * 28.0f * t);
}

int main(int argc, char **argv) {
  if (argc > 1) {
    FILE *f = fopen(argv[1], "r"); if (!f) return 2;
    Detector d; char line[128]; long i = 0; int pats = 0;
    while (fgets(line, sizeof line, f)) {
      float x, y, z; char flag = ' ';
      if (sscanf(line, "%f,%f,%f %c", &x, &y, &z, &flag) < 3) continue;
      const auto r = d.add(x / 4096, y / 4096, z / 4096, flag == 'B'); ++i;
      static const char *names[] = {"", "knock", "PAT", "BOOP", "SCRITCH"};
      if (r != Detector::NOTHING) printf("%7.2fs %-7s %.2fg %dms up=%.2f side=%.2f\n", i / cppat::RATE_HZ, names[r], r == Detector::KNOCK ? d.last.peak : d.strength, d.last.ms, d.last.up, d.last.side);
      pats += r == Detector::PAT;
    }
    printf("%.1fs, pats=%d\n", i / cppat::RATE_HZ, pats); fclose(f); return 0;
  }
  int failed = 0;
  auto check = [&](const char *name, bool ok, Count c) { if (!ok) { failed++; } printf("%s %s (knocks %d, pats %d, boops %d, scritches %d)\n", ok ? "ok  " : "FAIL", name, c.knocks, c.pats, c.boops, c.scritches); };
  Count c;
  c = play(6, [](float) { return 0.0f; }); check("lying still", c.knocks == 0, c);
  c = play(6, [](float t) { return knock(t, 3, 0.8f); }); check("one knock is no pat", c.knocks == 1 && c.pats == 0, c);
  c = play(6, [](float t) { return knock(t, 3, 0.6f) + knock(t, 3.3f, 0.5f); }); check("pat pat", c.pats == 1, c);
  c = play(6, [](float t) { return knock(t, 3, 0.7f) + knock(t, 3.25f, 0.7f) + knock(t, 3.5f, 0.7f); }); check("three soft ones are one pat", c.pats == 1, c);
  c = play(9, [](float t) { float s = 0; for (int i = 0; i < 25; i++) s += knock(t, 2 + i * 0.2f, 3.0f); return s; }); check("five seconds of petting", c.pats >= 6 && c.pats <= 9, c);
  // Dakota pats in groups of four, 1.3 s apart. The first version noticed only the first group.
  c = play(9, [](float t) { float s = 0; for (int g = 0; g < 4; g++) for (int i = 0; i < 4; i++) s += knock(t, 2 + g * 1.7f + i * 0.2f, 3.0f); return s; }); check("four groups", c.pats == 4, c);
  c = play(9, [](float t) { return knock(t, 3, 0.8f) + knock(t, 3.3f, 0.8f) + knock(t, 7, 0.8f) + knock(t, 7.3f, 0.8f); }); check("twice", c.pats == 2, c);
  c = play(6, [](float t) { return knock(t, 3, 0.8f) + knock(t, 5, 0.8f); }); check("two far apart", c.pats == 0, c);
  c = play(6, [](float t) { return knock(t, 3, 0.8f) + knock(t, 3.3f, 0.8f); }, true); check("buzzer", c.knocks == 0, c);
  c = play(10, [](float t) { return 0.35f * sinf(PI2 * 1.9f * t) + 0.15f * sinf(PI2 * 3.8f * t); }); check("walking", c.pats == 0, c);
  c = play(10, [](float t) { return 1.2f * sinf(PI2 * 2.8f * t); }); check("jumping", c.pats == 0, c);
  c = play(6, [](float t) { return knock(t, 3, 1.8f); }, false, FRONT); check("boop", c.boops == 1 && c.pats == 0, c);
  c = play(8, [](float t) { return knock(t, 3, 1.8f) + knock(t, 5, 1.8f); }, false, FRONT); check("two boops", c.boops == 2 && c.pats == 0, c);
  c = play(6, [](float t) { return knock(t, 3, 0.5f); }, false, FRONT); check("a light bump is no boop", c.boops == 0, c);
  c = play(6, [](float t) { return knock(t, 3, 3.0f) + knock(t, 3.3f, 3.0f); }); check("pats are no boops", c.pats == 1 && c.boops == 0, c);
  auto rub = [](float hz, float g) { return [=](float t) { return t > 2 && t < 5 ? g * sinf(PI2 * hz * t) : 0.0f; }; };
  c = play(7, rub(4, 1.0f), false, SIDE); check("scritch", c.scritches >= 3 && c.scritches <= 5 && !c.pats && !c.boops, c);
  auto purr = [=](float t) { return rub(4, 1.0f)(t) + 0.8f * sinf(PI2 * 180.0f * t); };
  c = play(7, purr, true, SIDE); check("scritch while it purrs", c.scritches >= 3 && c.scritches <= 5 && !c.pats && !c.boops, c);
  c = play(7, [](float t) { return 1.5f * sinf(PI2 * 180.0f * t); }, true, SIDE); check("the purr alone is nothing", !c.scritches && !c.knocks && !c.boops, c);
  c = play(7, rub(1, 0.6f), false, SIDE); check("swaying is no scritch", c.scritches == 0 && !c.boops, c);
  c = play(7, rub(4, 1.0f)); check("shaking up and down is no scritch", c.scritches == 0, c);
  return failed != 0;
}
