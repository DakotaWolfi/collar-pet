// ============================================================================
// Pats, boops and scritches from the acceleration, without any Arduino code, so
// that tests/test_pat.cpp can run it on a PC with recordings from the collar.
//
//   pat      knocks from above, along gravity, two or more
//   boop     one knock on the display
//   scritch  shaking to the left and right, about four times per second
//
// "Up" comes from gravity and works at any tilt. Left and right is the Y axis of
// the sensor, which is fixed by the way it is glued into the collar.
// ============================================================================
#pragma once
#include <math.h>
#include <stdint.h>

namespace cppat {

static constexpr float RATE_HZ = 500.0f;

struct Knock {
  float peak = 0;   // g, without gravity
  float calm = 0;   // average movement just before
  int ms = 0;       // how long it stayed above a third of the peak
  float up = 0;     // share of the movement along gravity
  float side = 0;   // share of the movement to the left and right
};

class Detector {
 public:
  float startG = 0.40f;      // a knock begins here. Real pats on the collar had 1.4 to 9 g
  float aboveCalm = 3.0f;    // and stands out from the movement before it
  int longestMs = 70;        // steps and jumps push for longer
  int gapMinMs = 90;
  int gapMaxMs = 900;        // pat, pat
  int repeatMs = 600;        // as long as the petting goes on, it is reported again
  float patUp = 0.65f;       // recorded: pats 0.8 and more, boops 0.55 and less
  float boopUp = 0.58f;
  float boopSide = 0.60f;
  float boopG = 0.90f;       // recorded boops: 1.1 to 4 g
  int boopWaitMs = 250;      // it could be the beginning of something else
  float swingG = 0.30f;      // scritches: 0.5 to 1.9 g
  int swingMinMs = 60, swingMaxMs = 300;
  int swings = 5;

  Knock last;                // the knock that was just finished
  float strength = 0;        // of the last result
  int count = 0;             // knocks from above in this group

  enum Result : uint8_t { NOTHING, KNOCK, PAT, BOOP, SCRITCH };

  // One sample in g. `ignore` while the collar shakes itself with the buzzer: no
  // knocks then. Scritches still count, they are fifty times slower than a buzz.
  Result add(float x, float y, float z, bool ignore = false) {
    if (!ready_) { gx_ = x; gy_ = y; gz_ = z; ready_ = true; }
    const float slow = 1.0f / (0.4f * RATE_HZ);
    if (!active_) { ux_ = gx_; uy_ = gy_; uz_ = gz_; }
    gx_ += (x - gx_) * slow; gy_ += (y - gy_) * slow; gz_ += (z - gz_) * slow;
    const float dx = x - gx_, dy = y - gy_, dz = z - gz_;
    const float move = sqrtf(dx * dx + dy * dy + dz * dz);
    tick(sinceKnock_); tick(sincePat_); tick(sinceScritch_); tick(sinceSwing_); tick(boopAge_);
    if (scritch(dx, dy, dz)) {
      count = 0; boopG_ = 0;
      if (ms(sinceScritch_) >= repeatMs) { sinceScritch_ = 0; strength = swingPeak_; active_ = false; return SCRITCH; }
    }
    if (ignore) { active_ = false; count = 0; calm_ = 1.0f; boopG_ = 0; return NOTHING; }
    if (count && ms(sinceKnock_) > gapMaxMs) count = 0;

    if (boopG_ > 0 && ms(boopAge_) >= boopWaitMs) {
      const bool other = swingCount_ >= 3;
      strength = boopG_; boopG_ = 0;
      if (!other) return BOOP;
    }

    if (!active_) {
      if (move >= startG && move >= aboveCalm * calm_ && ms(sinceKnock_) >= gapMinMs) {
        active_ = true; age_ = 0; loud_ = 0; last = Knock(); last.calm = calm_; all_ = up_ = side_ = 0;
      } else {
        calm_ += (move - calm_) * (1.0f / (0.12f * RATE_HZ));
        return NOTHING;
      }
    }
    if (move > last.peak) last.peak = move;
    age_++;
    if (move > last.peak / 3.0f) loud_ = age_;
    const float along = dx * ux_ + dy * uy_ + dz * uz_;
    all_ += move * move; side_ += dy * dy;
    up_ += along * along / (ux_ * ux_ + uy_ * uy_ + uz_ * uz_ + 1e-6f);
    if (ms(age_) < longestMs + 30) return NOTHING;

    active_ = false;
    last.ms = ms(loud_);
    last.up = up_ / all_;
    last.side = side_ / all_;
    calm_ = last.calm > move ? last.calm : move;
    if (last.ms > longestMs) return NOTHING;      // a push, not a knock
    sinceKnock_ = 0;
    if (last.up >= patUp) {
      boopG_ = 0;
      count++;
      if (count >= 2 && ms(sincePat_) >= repeatMs) { sincePat_ = 0; strength = last.peak; return PAT; }
    } else if (last.up <= boopUp && last.side <= boopSide && last.peak >= boopG && count == 0 &&
               swingCount_ < 3 && ms(sinceScritch_) > gapMaxMs) {
      boopG_ = last.peak; boopAge_ = 0;
    }
    return KNOCK;
  }

 private:
  static int ms(int samples) { return (int)(samples * 1000.0f / RATE_HZ); }
  static void tick(int &counter) { if (counter < 1000000) counter++; }

  // Counts swings to alternating sides. True while there are enough of them.
  bool scritch(float dx, float dy, float dz) {
    const float smooth = 1.0f / (0.012f * RATE_HZ);
    sx_ += (dx - sx_) * smooth; sy_ += (dy - sy_) * smooth; sz_ += (dz - sz_) * smooth;
    const float window = 1.0f / (0.3f * RATE_HZ);
    ey_ += (sy_ * sy_ - ey_) * window;
    eo_ += (sx_ * sx_ + sz_ * sz_ - eo_) * window;
    if (ms(sinceSwing_) > swingMaxMs) { swingCount_ = 0; swingPeak_ = 0; }
    const int way = sy_ > swingG ? 1 : sy_ < -swingG ? -1 : 0;
    if (fabsf(sy_) > swingPeak_) swingPeak_ = fabsf(sy_);
    if (way && way != way_) {
      if (ms(sinceSwing_) >= swingMinMs && ms(sinceSwing_) <= swingMaxMs) swingCount_++;
      else swingCount_ = 1;
      way_ = way; sinceSwing_ = 0;
    }
    return swingCount_ >= swings && ey_ > 1.5f * eo_;
  }

  bool ready_ = false, active_ = false;
  float gx_ = 0, gy_ = 0, gz_ = 1, ux_ = 0, uy_ = 0, uz_ = 1, calm_ = 1.0f;
  float all_ = 0, up_ = 0, side_ = 0, boopG_ = 0, sx_ = 0, sy_ = 0, sz_ = 0, ey_ = 0, eo_ = 0, swingPeak_ = 0;
  int age_ = 0, loud_ = 0, sinceKnock_ = 1000000, sincePat_ = 1000000, sinceScritch_ = 1000000;
  int sinceSwing_ = 1000000, swingCount_ = 0, way_ = 0, boopAge_ = 0;
};

}  // namespace cppat
