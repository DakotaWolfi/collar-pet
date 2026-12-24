"""Luma: wake word, commands and answers. Needs no speech model.

luma_heard.json holds what the model on the collar really understood, for computer voices
saying the sentences, with and without noise: [expected, sentence, utterances].
"""
import json
import random
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "pi"))
import luma_talk
import luma_voice                       # before test_pi_lora, which replaces it with a mock
from test_pi_lora import load_runtime
import wolf_face

FACTS = {"mood": "idle", "reason": "quiet", "boredom": 0.1, "bond": 0.0, "days": 3, "clock": datetime(2026, 12, 27, 21, 5),
         "battery": 80, "friends": [], "fox": False, "song": ""}


def said(text, confidence=1.0):
    return [(word, confidence) for word in text.split()]


class Hearing(unittest.TestCase):
    def setUp(self):
        self.commands, self.wakes, self.log = [], [], []
        self.voice = luma_voice.LumaVoice("x", lambda c, _: self.commands.append(c),
                                          lambda: self.wakes.append(1), log=self.log.append)

    def test_recorded_sentences(self):
        woken = right = wanted = false = 0
        for expected, sentence, utterances in json.loads((HERE / "luma_heard.json").read_text()):
            wake, command = False, None
            for words in utterances:
                w, c, _ = self.voice.interpret([tuple(x) for x in words], wake)
                wake, command = wake or w, c or command
            if expected == "none":
                false += wake
                continue
            wanted += 1
            woken += wake
            goal = {"wake": None}.get(expected, expected if expected in self.voice.COMMANDS else "ask " + expected)
            right += command == goal
        print(f"Luma: woken {woken}/{wanted}, understood {right}/{wanted}, false {false}")
        self.assertGreaterEqual(woken, wanted - 6)
        self.assertGreaterEqual(right, wanted - 13)
        self.assertLessEqual(false, 1)

    def test_rules(self):
        hear = self.voice.interpret
        self.assertEqual(hear(said("luma lights off"), False)[:2], (True, "lights off"))
        self.assertEqual(hear(said("luma lights") + [("off", 0.7)], False)[:2], (True, "ask on or off"))
        self.assertEqual(hear(said("how do you feel"), False)[:2], (False, None))
        self.assertEqual(hear(said("how do you feel"), True)[:2], (False, "ask feel"))
        self.assertEqual(hear([("luma", 0.5)], False)[:2], (False, None))
        self.assertEqual(hear(said("i think luma stealth on"), False)[:2], (True, "stealth on"))
        self.assertEqual(hear(said("i think luma is nice"), False)[:2], (False, None))
        self.assertEqual(hear(said("luma the water is home"), False)[:2], (True, "ask huh"))
        self.assertEqual(hear(said("the water is home"), True)[:2], (False, "ask huh"))
        self.assertEqual(hear(said("luma"), False)[:2], (True, None))
        for text, command in (("and display test", "display test"), ("refresh the display please", "refresh display"),
                              ("view mode always on", "vu mode always"), ("vu off", "vu mode off"),
                              ("song matcher on", "song matcher on"), ("song detection off", "song matcher off"),
                              ("stealth mode", "stealth on"), ("how can i play with you", "ask play"),
                              ("good girl", "ask praise"),
                              ("dim the lights", "lights dim"), ("brighter lights please", "lights brighter"),
                              ("that song is that", "ask song"), ("song matcher out", "song matcher auto"), ("good boy", "ask boy")):
            self.assertEqual(hear(said("luma " + text), False)[:2], (True, command), text)
        self.assertEqual(hear(said("luma what song is it"), False)[1], "ask song")

    def test_window(self):
        with mock.patch.object(luma_voice.time, "monotonic") as clock:
            clock.return_value = 100
            self.voice.handle(said("status"))
            self.voice.handle(said("luma"))
            clock.return_value = 104
            self.voice.handle(said("status"))
            clock.return_value = 105
            self.voice.handle(said("status"))               # the window is used up
        self.assertEqual((self.commands, len(self.wakes)), (["status"], 1))
        self.assertEqual(len(self.log), 3)                  # talk that is not for Luma is not logged

    def test_who_is_a_good_girl_needs_no_name(self):
        hear = self.voice.interpret
        for text in ("who is a good girl", "luma who is it good wolf", "who's a good girl", "she is two who is it good girl and [unk]"):
            self.assertEqual(hear(said(text), False)[:2], (False, "ask good girl"), text)
        for text in ("good girl", "a joke girl is the two", "who is a girl", "she is a good girl", "who is here"):
            self.assertEqual(hear(said(text), False)[:2], (False, None), text)
        self.assertEqual(hear([("who", 0.5), ("is", 1), ("a", 1), ("good", 1), ("girl", 1)], False)[1], None)
        self.assertEqual(hear(said("uma tell me a joke"), False)[:2], (True, "ask joke"))
        self.assertEqual(hear(said("cable that uma"), False)[:2], (False, None))

    def test_not_understood(self):
        with mock.patch.object(luma_voice.time, "monotonic") as clock:
            for now, words in ((100, said("luma")), (102, said("how can up love you")), (104, said("[unk] on")),
                               (105, said("[unk]")), (107, said("howl")), (109, said("[unk]"))):
                clock.return_value = now
                self.voice.handle(words)
        # She asks once, listens again without the name, and does not start a conversation with noise.
        self.assertEqual(self.commands, ["ask huh|how can up love you", "ask howl"])

    def test_on_or_off(self):
        with mock.patch.object(luma_voice.time, "monotonic") as clock:
            for now, words in ((100, said("luma lights") + [("off", 0.6)]), (102, [("off", 0.6)])):
                clock.return_value = now
                self.voice.handle(words)
        self.assertEqual(self.commands, ["ask on or off", "lights off"])

    @unittest.skipIf(luma_voice.np is None, "needs numpy")
    def test_low_pass_in_chunks(self):
        np = luma_voice.np
        t = np.arange(48000) / 48000

        def level(hertz):
            voice = luma_voice.LumaVoice("x", None)
            wave = np.sin(2 * np.pi * hertz * t).astype(np.float32)
            parts = [voice._resample(wave[i:i + 1000], 48000) for i in range(0, 48000, 1000)]
            out = np.concatenate(parts)
            self.assertAlmostEqual(len(out), 16000, delta=20)
            return float(np.abs(out[100:]).max())
        self.assertGreater(level(1000), 0.95)
        self.assertLess(level(11000), 0.05)                 # was folded to 5000 Hz before


class Answers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.cp = load_runtime(Path(cls.home.name))

    @classmethod
    def tearDownClass(cls):
        cls.home.cleanup()

    def all_answers(self):
        for question in [*luma_talk.QUESTIONS, "status", "huh", "on or off"]:
            for facts in ({}, {"battery": -1}, {"battery": 5}, {"boredom": 1.0}, {"bond": 0.9}, {"reason": "being petted"},
                          {"friends": ["W" * 16]}, {"friends": ["W" * 16, "b"]}, {"fox": True},
                          {"song": "W" * 23 + " by " + "W" * 21}, *({"mood": m} for m in luma_talk.FEEL)):
                for seed in range(8):
                    yield question, luma_talk.answer(question, {**FACTS, **facts}, random.Random(seed))

    def test_answers_fit_the_bubble(self):
        cp = self.cp
        seen = set()
        for question, (face, text) in self.all_answers():
            self.assertIn(face, wolf_face.FACES, question)
            self.assertTrue(text.isascii(), text)
            if text in seen:
                continue
            seen.add(text)
            image = cp.Image.new("1", (250, 122), 255)
            font, rows = cp.draw_answer(image, text)
            draw = cp.ImageDraw.Draw(image)
            self.assertLessEqual(max(draw.textlength(r, font=font) for r in rows), 118, text)
            self.assertLessEqual(len(rows) * (font.size + 3), 90, text)
        self.assertGreater(len(seen), 60)

    def test_every_joke_before_a_repeat(self):
        luma_talk.told.clear()
        rng, count = random.Random(4), len(luma_talk.JOKES)
        jokes = [luma_talk.answer("joke", FACTS, rng)[1] for _ in range(3 * count)]
        for start in (0, count, 2 * count):
            self.assertEqual(set(jokes[start:start + count]), set(luma_talk.JOKES))

    def test_every_joke_fits(self):
        for joke in luma_talk.JOKES:
            image = self.cp.Image.new("1", (250, 122), 255)
            font, rows = self.cp.draw_answer(image, joke)
            self.assertGreaterEqual(font.size, 11, joke)            # still readable
            self.assertEqual(" ".join(rows), joke)

    def test_inside_the_runtime(self):
        cp = self.cp
        with mock.patch.object(cp.asyncio, "create_task"), mock.patch.object(cp, "esp_send", mock.MagicMock()), \
                mock.patch.object(cp, "log_event"), mock.patch.object(cp, "save_runtime_settings"), \
                mock.patch.object(cp, "save_luma_settings"):
            before = cp.display_signatures()
            cp.dispatch_luma_command("ask feel", 0.9)
            self.assertIn("feel", cp.luma_answer[1])
            self.assertTrue(cp.epaper_soon.is_set())
            self.assertNotEqual(before[0], cp.display_signatures()[0])
            self.assertEqual(cp.build_screen().size, (250, 122))
            petted = cp.mind.life.attention_count
            cp.dispatch_luma_command("ask praise", 0.9)
            self.assertEqual(cp.mind.life.attention_count, petted + 1)
            self.assertEqual(cp.mind.life.reacting(cp.time.monotonic()), ("happy", "talking"))
            with mock.patch.object(cp, "GEAR_MAIN_ENABLED", False), mock.patch.object(cp.gear_manager, "submit"):
                cp.dispatch_luma_command("tail happy", 0.9)
                self.assertIn("switched off", cp.luma_answer[1])
            cp.dispatch_luma_command("ask huh|how can up love you " + "W" * 40, 0.9)
            self.assertEqual(cp.luma_heard[:20], "how can up love you ")
            cp.build_screen()
            cp.STEALTH = True
            cp.dispatch_luma_command("stealth off", 0.9)
            self.assertTrue(cp.STEALTH)                             # only by remote
            cp.STEALTH = False
            for command, setting, value in (("vu mode always", "VU_MODE", "ALWAYS"), ("vu mode auto", "VU_MODE", "AUTO"),
                                            ("song matcher off", "AUDIO_MATCHER_MODE", "OFF"),
                                            ("song matcher auto", "AUDIO_MATCHER_MODE", "AUTO")):
                cp.dispatch_luma_command(command, 0.9)
                self.assertEqual(getattr(cp, setting), value)
            cp.COLLAR_LED_PERCENT = 100
            for command, level in (("lights dim", 50), ("lights dim", 25), ("lights brighter", 50), ("lights full", 100),
                                   ("lights off", 0), ("lights dim", 0), ("lights on", 100)):
                cp.dispatch_luma_command(command, 0.9)
                self.assertEqual(cp.COLLAR_LED_PERCENT, level, command)
            cp.dispatch_luma_command("refresh display", 0.9)
            self.assertTrue(cp.force_epaper_refresh.is_set())
            cp.force_epaper_refresh.clear()
            cp.dispatch_luma_command("status", 0.9)
            self.assertFalse(cp.force_epaper_refresh.is_set())      # no flashing any more
            for command in luma_voice.LumaVoice.COMMANDS:
                with mock.patch.object(cp.gear_manager, "submit"), mock.patch.object(cp.ear_manager, "submit"):
                    cp.dispatch_luma_command(command, 0.9)
            cp.STEALTH = False
            self.assertEqual(cp.epaper_stress_wanted(), 300)
            self.assertEqual(cp.epaper_stress_wanted(), 0)


if __name__ == "__main__":
    unittest.main()
