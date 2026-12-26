"""Howls, and what is no howl. Sounds are made here, no recordings needed."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pi"))
import pet_life
from howl_detect import HowlDetector

RATE, HOP = 48000, 1536


def voice(points, gain=0.1, vibrato=0.0, breath=0.05, harmonics=8, seed=1):
    """A voice along (second, Hz) points."""
    t = np.arange(int(points[-1][0] * RATE)) / RATE
    hz = np.exp(np.interp(t, [p[0] for p in points], np.log([p[1] for p in points])))
    hz = hz * 2 ** (vibrato * np.sin(2 * np.pi * 5.5 * t) / 12)
    phase = 2 * np.pi * np.cumsum(hz) / RATE
    x = sum(np.sin(k * phase) / k ** 1.3 for k in range(1, harmonics + 1))
    x = x + breath * np.random.default_rng(seed).normal(size=t.size)
    return gain * x * np.clip(np.minimum(t, t[-1] - t) / 0.08, 0, 1)


def notes(melody, length, glide=0.04, **more):
    points = []
    for i, hz in enumerate(melody):
        points += [(i * length + glide, hz), ((i + 1) * length, hz)]
    return voice([(0.0, melody[0])] + points, **more)


def quiet(seconds):
    return np.zeros(int(seconds * RATE))


def howls(*parts, noise=0.001, music=False):
    x = np.concatenate([quiet(1.0), *parts, quiet(0.5)])
    x = x + noise * np.random.default_rng(7).normal(size=x.size)
    ear, count = HowlDetector(RATE, HOP), 0
    for i in range(0, x.size - HOP + 1, HOP):
        chunk = x[i:i + HOP]
        dbfs = 20 * np.log10(max(1e-9, np.sqrt(np.mean(chunk ** 2))))
        count += ear.update(chunk, dbfs, music)
    return count


AWOO = [(0, 220), (0.6, 420), (1.8, 440), (2.6, 300)]


class Howls(unittest.TestCase):
    def test_classic(self):
        self.assertEqual(howls(voice(AWOO)), 1)

    def test_every_size_of_wolf(self):
        for factor in (0.8, 1.0, 1.5, 2.0):
            with self.subTest(factor=factor):
                self.assertEqual(howls(voice([(t, hz * factor) for t, hz in AWOO])), 1)

    def test_only_falling_or_rising(self):
        self.assertEqual(howls(voice([(0, 600), (2.2, 330)])), 1)
        self.assertEqual(howls(voice([(0, 300), (2.2, 520)])), 1)

    def test_quick_rise_and_long_hold(self):
        """How howls really sound. The first version missed them on the collar."""
        shapes = {
            "hold": [(0, 220), (0.2, 400), (2.6, 410), (3, 300)],
            "slow fall": [(0, 220), (0.2, 400), (1.8, 400), (3.2, 280)],
            "small": [(0, 330), (0.2, 400), (3, 390), (3.6, 330)],
            "wobbly": [(0, 220), (0.4, 400), (1, 360), (1.5, 410), (2.1, 370), (3, 390), (3.6, 250)],
            "shallow": [(0, 300), (0.8, 350), (2.5, 345), (3.2, 300)],
        }
        for name, points in shapes.items():
            for factor in (0.35, 0.5, 1.0, 1.6):
                with self.subTest(shape=name, factor=factor):
                    sound = voice([(t, hz * factor) for t, hz in points], gain=0.03, vibrato=0.2, breath=0.2)
                    self.assertEqual(howls(sound), 1)

    def test_vibrato(self):
        self.assertEqual(howls(voice(AWOO, vibrato=0.5)), 1)

    def test_noisy_hall(self):
        self.assertEqual(howls(voice(AWOO), noise=0.03), 1)

    def test_a_pack(self):
        self.assertEqual(howls(voice(AWOO), quiet(2.5), voice(AWOO), quiet(2.5), voice(AWOO)), 3)

    def test_during_music_only_a_long_one(self):
        short = [(0, 260), (0.4, 420), (1.7, 380)]
        self.assertEqual(howls(voice(short), music=True), 0)
        self.assertEqual(howls(voice(AWOO), music=True), 1)


class NoHowls(unittest.TestCase):
    def test_steady_tones(self):
        for hz in (200, 440, 1000):
            self.assertEqual(howls(voice([(0, hz), (4, hz)])), 0)

    def test_melody(self):
        self.assertEqual(howls(notes([262, 294, 330, 349, 392, 440, 392, 330], 0.4)), 0)
        self.assertEqual(howls(notes([262, 330, 392], 0.9)), 0)
        self.assertEqual(howls(notes([330, 392], 1.0)), 0)

    def test_noise(self):
        self.assertEqual(howls(quiet(6), noise=0.1), 0)

    def test_short_calls(self):
        self.assertEqual(howls(*[p for _ in range(6) for p in (voice([(0, 250), (0.3, 400), (0.6, 280)]), quiet(0.2))]), 0)

    def test_long_sounds_are_described_for_the_log(self):
        ear, lines = HowlDetector(RATE, HOP), []
        x = np.concatenate([quiet(1), voice([(0, 440), (2.5, 440)]), quiet(1), voice(AWOO), quiet(1)])
        for i in range(0, x.size - HOP + 1, HOP):
            chunk = x[i:i + HOP]
            ear.update(chunk, 20 * np.log10(np.sqrt(np.mean(chunk ** 2)) + 1e-9))
            lines += [ear.missed] if ear.missed else []
        self.assertEqual(len(lines), 1)         # the steady tone, not the howl
        self.assertIn("440", lines[0])

    def test_siren_that_goes_up_and_down(self):
        wail = [(i * 0.5, 600 if i % 2 else 950) for i in range(16)]
        self.assertEqual(howls(voice(wail)), 0)

    def test_quiet_howl_far_away(self):
        self.assertEqual(howls(voice(AWOO, gain=0.002)), 0)


class Answer(unittest.TestCase):
    def test_howls_back_and_knows_a_pack(self):
        life = pet_life.PetLife()
        self.assertTrue(life.howl(100.0))
        self.assertEqual(life.reacting(101.0), ("happy", "howling"))
        self.assertIn(life.event_thought[0], pet_life.HOWLS)
        self.assertFalse(life.howl(105.0))
        self.assertTrue(life.howl(120.0))
        self.assertIn(life.event_thought[0], pet_life.PACK)
        self.assertEqual(life.reacting(140.0), (None, None))

    def test_words_fit_on_the_display(self):
        for words in pet_life.HOWLS + pet_life.PACK:
            self.assertEqual(" ".join(pet_life.wrap(words)), words)


if __name__ == "__main__":
    unittest.main()
