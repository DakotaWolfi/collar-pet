"""Signs of life: pi/pet_life.py alone, and inside the real pi/collarpet.py."""
import random
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_pi_lora import load_runtime
import pet_life
import wolf_face


def load_numpy():
    try:
        import numpy
        return numpy
    except ImportError:
        return None


def life(seed=1):
    return pet_life.PetLife(random.Random(seed))


class Logic(unittest.TestCase):
    def test_every_line_fits_the_display(self):
        pools = list(pet_life.THOUGHTS.values()) + [pet_life.BORED, pet_life.NIGHT, pet_life.MORNING,
                                                  pet_life.BONDED, pet_life.PETTED]
        name = "W" * 16
        lines = [line for pool in pools for line in pool]
        lines += [f"Who is {name}?", f"{name}! I missed you!", f"Hi again, {name}!", "Day 12345 with you.",
                  "I know this one!", "99 badges near me."]
        for line in lines:
            self.assertTrue(line.isascii(), line)
            self.assertEqual(" ".join(pet_life.wrap(line)), line)

    def test_thought_changes_every_five_minutes_or_with_the_mood(self):
        pet, start, seen = life(), datetime(2026, 12, 27, 20, 0), []
        for tick in range(3000):                    # ten minutes at 5 Hz
            text = pet.think(tick * 0.2, start + timedelta(seconds=tick * 0.2), "idle")
            if not seen or seen[-1] != text:
                seen.append(text)
        self.assertEqual(len(seen), 2)
        self.assertEqual(pet.think(700, start, "idle", stealth=True), "")

    def test_greetings(self):
        pet = life()
        pet.meet("Fox", False, 0, 100)
        self.assertEqual(pet.reacting(101)[0], "curious")
        pet.meet("Wolf", False, 0, 105)             # crowd: no second greeting yet
        self.assertIn("Fox", pet.event_thought[0])
        pet.meet("Fox", True, 60, 200)              # was here a minute ago
        self.assertEqual(pet.reacting(200), (None, None))
        pet.meet("Fox", True, 3600, 300)
        self.assertEqual(pet.event_thought[0], "Hi again, Fox!")
        pet.meet("Fox", True, 90000, 400)
        self.assertEqual(pet.event_thought[0], "Fox! I missed you!")
        pet.meet("AA:BB:CC:DD:EE:FF", False, 0, 500)
        self.assertEqual(pet.event_thought[0], "Who is somebody?")
        self.assertEqual(pet.reacting(600), (None, None))

    def test_bond_grows_and_is_remembered(self):
        pet = life()
        for i in range(50):
            pet.attention(1000 + i * 0.1)           # hammering the button
        self.assertEqual(pet.attention_count, 1)
        for i in range(1, 41):
            pet.attention(1000 + i * 60)
        self.assertGreater(pet.bond, 0.6)
        other = life()
        other.load(pet.dump(), {})
        self.assertEqual(other.bond, pet.bond)

    def test_age_from_old_memory_and_broken_memory(self):
        pet = life()
        pet.load(None, {"1": {"first_seen": "2026-09-16T10:00:00"}, "2": {"first_seen": "1970-01-01T00:00:00"},
                        "3": {"first_seen": None}, "4": "x"})
        self.assertEqual(pet.days_together(datetime(2026, 9, 18).date()), 3)
        for bad in (None, [], {"born": 5, "attention_count": "x"}, {"attention_count": -4}):
            pet.load(bad, {})
            self.assertEqual((pet.bond, pet.days_together(datetime(2026, 9, 18).date())), (0.0, 1))

    def test_ears_stay_in_range_and_move_less(self):
        for mood in pet_life.EAR_STYLE | {"idle": 0, "unknown": 0}:
            pet, moves = life(), 0
            for tick in range(1200):                # ten minutes at 2 Hz
                pose = pet.next_ears(mood, tick * 0.5)
                if pose:
                    moves += 1
                    self.assertTrue(all(3 <= p <= 5 for p in pose))
            self.assertGreaterEqual(moves, 1)
            self.assertLess(moves, 900, mood)       # before: 1200


class Faces(unittest.TestCase):
    def test_every_mood_has_its_own_face(self):
        schema = (Path(__file__).resolve().parents[1] / "pi/brain/petmind_schema_v0_3.py").read_text(encoding="utf-8")
        names = {}
        exec(schema, names)
        for mood in names["EXPRESSIONS"] + ["sleep"]:
            self.assertIn(mood, wolf_face.FACES)
        for face in wolf_face.REASONS.values():
            self.assertIn(face, wolf_face.FACES)
        pictures = {wolf_face.render(face).tobytes() for face in wolf_face.FACES.values()}
        self.assertEqual(len(pictures), len(wolf_face.FACES))

    def test_every_variation_can_be_drawn(self):
        for mood in list(wolf_face.FACES) + ["unknown"]:
            for seed in range(12):
                image = wolf_face.render(wolf_face.face_for(mood, "", str(seed)))
                self.assertEqual((image.size, image.mode), ((102, 96), "1"))
                box = wolf_face.Image.eval(image.convert("L"), lambda p: 255 - p).getbbox()
                self.assertTrue(box[0] > 0 and box[1] > 0 and box[2] < 102 and box[3] < 96, (mood, seed, box))
                black = image.histogram()[0] / (102 * 96)
                self.assertTrue(0.15 < black < 0.45, (mood, seed, black))
        first = wolf_face.face_for("idle", "", "same thought")
        self.assertEqual(first, wolf_face.face_for("idle", "", "same thought"))     # no flicker

    def test_ears_really_move(self):
        base = wolf_face.FACES["idle"]
        up = wolf_face.render(base).crop((0, 0, 51, 30)).tobytes()
        down = wolf_face.render(wolf_face.replace(base, ear_left=25)).crop((0, 0, 51, 30)).tobytes()
        self.assertNotEqual(up, down)


class Runtime(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.cp = load_runtime(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.cp.logging.shutdown()
        cls.tmp.cleanup()

    def setUp(self):
        cp = self.cp
        cp.STEALTH = False
        cp.LIFE_ENABLED = True
        cp.MOOD_HOLD_SECONDS = 0.0
        cp.esp.__init__()
        cp.esp.connected = cp.esp.handshake = True
        cp.esp.light_lux = 200.0
        cp.audio.__init__()
        cp.world.__init__()
        cp.devices.clear()
        cp.mind.life = life(3)
        cp.mind.gesture_pulse = cp.mind.new_device_pulse = cp.mind.boredom = 0.0
        cp.mind.curiosity, cp.mind.arousal = 0.3, 0.1
        cp.mind.last_stimulus = 0.0

    def evening(self, hours=4):
        """Counts display changes and mood changes while nothing happens."""
        cp, clock = self.cp, mock.MagicMock(wraps=datetime)
        moods, shown, refreshes, plan = [], set(), 0, cp.EpaperPlan()
        activities = random.Random(9)
        start = datetime(2026, 12, 27, 19, 0)
        for tick in range(0, int(hours * 3600), 2):
            now = 10_000.0 + tick
            clock.now.return_value = start + timedelta(seconds=tick)
            with mock.patch.object(cp.time, "monotonic", return_value=now), mock.patch.object(cp, "datetime", clock):
                cp.mind.last_update = now - 2.0 if tick else now
                if tick % 10 == 0:                      # somebody wears it
                    cp.esp.motion_class = activities.choice(("NORMAL", "NORMAL", "NOTICEABLE"))
                cp.update_world()
                signatures = cp.display_signatures()
            if plan.due(now, signatures):
                plan.done(now, signatures)
                refreshes += 1
            if not moods or moods[-1] != cp.world.mood:
                moods.append(cp.world.mood)
            shown.add(cp.world.thought)
        return moods, shown, refreshes / hours

    def test_quiet_evening(self):
        moods, shown, per_hour = self.evening()
        self.cp.LIFE_ENABLED = False
        self.cp.world.__init__()
        old_moods, _, old_per_hour = self.evening()
        print(f"quiet evening: moods {len(set(old_moods))} -> {len(set(moods))}, thoughts {len(shown)}, "
              f"display refreshes per hour {old_per_hour:.0f} -> {per_hour:.0f}")
        self.assertGreaterEqual(len(set(moods)), 3)
        self.assertGreater(len(shown), 10)
        self.assertLess(per_hour, 90)

    def test_party_in_the_dark(self):
        cp = self.cp
        cp.esp.light_lux = 1.0
        cp.update_world()
        self.assertEqual(cp.world.mood, "sleep")
        cp.audio.available = cp.audio.music = True
        cp.update_world()
        self.assertEqual(cp.world.mood, "listening")
        cp.audio.song_title, cp.audio.song_last_seen = "Song", cp.time.monotonic()
        cp.update_world()
        self.assertEqual(cp.world.mood, "happy")
        cp.STEALTH = True
        cp.update_world()
        cp.display_signatures()
        self.assertEqual((cp.world.mood, cp.world.thought), ("sleepy", ""))

    def test_petting_levels(self):
        pet = self.cp.pet_life.PetLife()
        now = 1000.0
        self.assertTrue(pet.petted(now))
        words = pet.event_thought[0]
        self.assertFalse(pet.petted(now + 1))           # the same words, only longer
        self.assertEqual(pet.event_thought[0], words)
        shown = []
        while now < 1040 and "too much petting" not in shown:
            now += 0.6
            if pet.petted(now):
                shown.append(pet.reacting(now)[1])
        self.assertEqual(shown, ["loves petting", "too much petting"])
        self.assertEqual(pet.reacting(now)[0], "overwhelmed")
        self.assertFalse(pet.petted(now + 5))           # it needs a break
        self.assertEqual(pet.reacting(now + 6)[1], "too much petting")
        self.assertTrue(pet.petted(now + 25))           # and then it wants more
        self.assertEqual(pet.reacting(now + 25), ("happy", "being petted"))
        self.assertLessEqual(pet.attention_count, 5)    # endless petting is no shortcut to the bond

    def test_boops_and_scritches(self):
        pet = self.cp.pet_life.PetLife()
        self.assertTrue(pet.booped(1000))
        self.assertEqual(pet.reacting(1001), ("startled", "booped"))
        self.assertFalse(pet.booped(1002))
        self.assertEqual(pet.attention_count, 0)
        self.assertTrue(pet.petted(1003, scritch=True))
        self.assertEqual(pet.reacting(1004), ("happy", "getting scritches"))
        shown = [pet.reacting(1100 + i)[1] for i in range(12) if pet.booped(1100 + i)]
        self.assertEqual(shown, ["booped", "too many boops"])
        self.assertTrue(pet.booped(1125))
        for words in pet_life.BOOPS + pet_life.BOOP_SPAM + pet_life.SCRITCHES + pet_life.LOVES_PETTING + pet_life.TOO_MUCH:
            self.assertEqual(" ".join(pet_life.wrap(words)), words)

    async def test_it_purrs_only_for_scritches(self):
        cp, sent = self.cp, []

        async def send(line):
            sent.append(line)
        cp.mind.life.calm()
        cp.mind.life.pet_break = 0.0
        self.addCleanup(setattr, cp, "STEALTH", cp.STEALTH)
        with mock.patch.object(cp, "esp_send", send):
            for kind, stealth in (("PAT", False), ("BOOP", False), ("SCRITCH", True), ("SCRITCH", False)):
                cp.STEALTH = stealth
                cp.feel_touch(kind, 1000.0, 1.0)
                await cp.asyncio.sleep(0)
                self.assertEqual(sent, ["HAPTIC PURR"] if (kind, stealth) == ("SCRITCH", False) else [])
            for i in range(200):
                cp.feel_touch("SCRITCH", 1001.0 + i * 0.1, 1.0)
            await cp.asyncio.sleep(0)
            self.assertLess(len(sent), 32)          # too much petting: no more purring
        cp.mind.life.pet_break = 0.0

    async def test_the_esp32_reports_touches(self):
        cp = self.cp
        for kind, reason in (("BOOP", "booped"), ("SCRITCH", "getting scritches"), ("PAT", "being petted")):
            cp.mind.life.calm()
            cp.parse_esp_line(f"EVENT {kind} 1.85")
            self.assertEqual(cp.mind.life.reacting(cp.time.monotonic())[1], reason)

    def test_a_pat_shows_the_happy_face_at_once(self):
        """The first refresh showed the old face, because the mood changed a moment later."""
        cp, faces = self.cp, []
        cp.world.mood = "suspicious"

        def show(image, clean=False):
            faces.append((cp.world.mood, cp.world.reason))
            if len(faces) == 1:
                cp.feel_touch("PAT", cp.time.monotonic(), 3.0)
            else:
                cp.stop_event.set()
            return "quick"

        async def run():
            with mock.patch.object(cp, "EPAPER_AVAILABLE", True), mock.patch.object(cp, "epaper_show", show), \
                    mock.patch.object(cp, "build_screen", lambda: None), mock.patch.object(cp, "epaper_lock", cp.asyncio.Lock()), \
                    mock.patch.object(cp, "epaper_soon", cp.asyncio.Event()), mock.patch.object(cp, "stop_event", cp.asyncio.Event()), \
                    mock.patch.object(cp, "force_epaper_refresh", cp.asyncio.Event()), \
                    mock.patch.object(cp, "epaper_terminal_lock", cp.asyncio.Event()):
                await cp.asyncio.wait_for(cp.display_task(), 5)
        started = cp.time.monotonic()
        cp.asyncio.run(run())
        self.assertEqual(faces[1], ("happy", "being petted"))
        self.assertLess(cp.time.monotonic() - started, 1.5)

    def test_the_network_keeps_its_opinion(self):
        cp = self.cp
        cp.neural.available, cp.neural.confidence = True, 0.8
        self.addCleanup(cp.neural.__init__)
        with mock.patch.object(cp, "petmind_mode", return_value="LIVE"), mock.patch.object(cp, "update_neural"):
            def mood(expression):
                cp.neural.held_expression = expression
                cp.update_world()
                return cp.world.mood, cp.world.reason
            self.assertEqual(mood("idle"), ("idle", "neural 80%"))
            cp.audio.available = cp.audio.music = True
            self.assertEqual(mood("sleepy"), ("listening", "hearing music"))
            self.assertEqual(mood("suspicious"), ("suspicious", "neural 80%"))
            cp.audio.music = False
            cp.mind.life.next_drift = 0.0
            self.assertEqual(mood("idle")[1], "daydreaming")
            self.assertEqual(mood("startled")[0], "startled")
            cp.mind.life.attention(cp.time.monotonic())
            self.assertEqual(mood("suspicious"), ("happy", "being petted"))
            cp.STEALTH = True
            self.assertEqual(mood("idle"), ("sleepy", "stealth"))
            cp.STEALTH = cp.LIFE_ENABLED = False
            self.assertEqual(mood("idle"), ("idle", "neural 80%"))

    def test_moods_do_not_flicker(self):
        cp = self.cp
        cp.MOOD_HOLD_SECONDS = 8.0
        cp.neural.available, cp.neural.confidence = True, 0.1       # hesitating network
        self.addCleanup(cp.neural.__init__)
        cp.mind.curiosity = 1.0
        cp.mind.life.next_drift = 1e9
        with mock.patch.object(cp, "petmind_mode", return_value="LIVE"), mock.patch.object(cp, "update_neural"), \
                mock.patch.object(cp.time, "monotonic") as clock:
            def mood(now, expression):
                clock.return_value = now
                cp.neural.held_expression = expression
                cp.update_world()
                return cp.world.mood
            self.assertEqual(mood(5000, "idle"), "idle")
            self.assertEqual(mood(5010, "searching"), "searching")
            self.assertEqual(mood(5012, "idle"), "searching")        # held
            self.assertEqual(mood(5013, "startled"), "startled")     # real event at once
            self.assertEqual(mood(5022, "idle"), "idle")
            cp.STEALTH = True
            self.assertEqual(mood(5023, "idle"), "sleepy")

    @unittest.skipIf(load_numpy() is None, "needs numpy")
    def test_dead_microphone_is_noticed(self):
        np, cp = load_numpy(), self.cp
        cp.mic_check.__init__()
        rng = np.random.default_rng(1)
        noise = (rng.normal(0, 1e-3, 2 * 1024) * 2 ** 31).astype("<i4").tobytes()
        zeros = bytes(len(noise))
        now = [6000.0]

        def play(chunk, seconds):
            for _ in range(int(seconds * 10)):
                now[0] += 0.1
                with mock.patch.object(cp.time, "monotonic", return_value=now[0]):
                    cp._process_audio_chunk(chunk)
        play(noise, 30)
        self.assertFalse(cp.audio.mic_silent)
        play(zeros, 5)
        self.assertFalse(cp.audio.mic_silent)                        # short gap
        play(zeros, 25)
        self.assertTrue(cp.audio.mic_silent)
        play(noise, 2)
        self.assertTrue(cp.audio.mic_silent and cp.mic_check.crackles(now[0]))
        play(noise, 40)
        self.assertFalse(cp.audio.mic_silent or cp.mic_check.crackles(now[0]))

    @unittest.skipIf(load_numpy() is None, "needs numpy")
    def test_quiet_music_is_heard_and_noise_is_not(self):
        np, cp = load_numpy(), self.cp
        n, rate = cp.AUDIO_CHUNK_FRAMES, cp.AUDIO_RATE
        rng = np.random.default_rng(3)
        clock = [7000.0]
        t = np.arange(8 * rate) / rate

        def melody():
            out = np.zeros(t.size)
            for i in range(20):                 # a note every 0.4 s
                at = int(i * 0.4 * rate)
                own = t[:int(0.4 * rate)]
                for semitone in (0, 4, 7):
                    hz = 440 * 2 ** ((rng.integers(12) + semitone) / 12)
                    out[at:at + own.size] += sum(np.sin(2 * np.pi * hz * k * own) / k for k in (1, 2, 3))
            return out

        def glide():                            # like a voice: the pitch never stands still
            phase = 2 * np.pi * np.cumsum(160 + 50 * np.sin(2 * np.pi * 1.7 * t)) / rate
            return sum(np.sin(k * phase) / k for k in range(1, 12))

        def play(sound, dbfs, scritches=False):
            """Share of the time that counted as music."""
            if sound.any():
                sound = sound / np.sqrt(np.mean(sound ** 2)) * 10 ** (dbfs / 20)
            sound = sound + rng.normal(0, 7e-4, sound.size)
            heard = []
            for i in range(sound.size // n):
                clock[0] += n / rate
                if scritches and i % 19 == 0:       # about every 0.6 s
                    with mock.patch.object(cp, "esp_send", mock.Mock()), mock.patch.object(cp.asyncio, "create_task"), \
                            mock.patch("builtins.print"), mock.patch.object(cp, "log_event"):
                        cp.feel_touch("SCRITCH", clock[0], 0.8)
                stereo = np.zeros((n, 2))
                stereo[:, 0] = sound[i * n:(i + 1) * n]
                with mock.patch.object(cp.time, "monotonic", return_value=clock[0]), mock.patch("builtins.print"), \
                        mock.patch.object(cp, "log_event"):
                    cp._process_audio_chunk((stereo * 2 ** 31).astype("<i4").tobytes())
                    cp._update_music_state(clock[0])
                heard.append(cp.audio.music)
            return sum(heard) / len(heard)

        def fresh():
            cp.music_detector.__init__(rate, n)
            cp.audio.music = False
        self.addCleanup(cp.audio.__init__)
        self.addCleanup(fresh)
        hum = sum(np.sin(2 * np.pi * hz * t) for hz in (200, 300, 1450))
        for name, sound in (("voice", glide()), ("hum", hum), ("noise", rng.normal(0, 1, t.size))):
            for dbfs in (-30, -46):
                fresh()
                self.assertEqual(play(sound, dbfs), 0, (name, dbfs))
        for dbfs in (-30, -46):
            fresh()
            self.assertGreater(play(melody(), dbfs), 0.6, dbfs)

        song = melody()
        song[4 * rate:5 * rate] = 0             # one silent second changes nothing
        self.assertEqual(play(song, -46), 1.0)
        self.assertGreater(cp._song_audio_frames, 5.5 * rate)       # enough for the song matcher

        # Its own purr is no music, and does not hide music that is already playing.
        self.addCleanup(setattr, cp, "purr_until", cp.purr_until)
        self.addCleanup(cp.mind.life.calm)
        cp.mind.life.pet_break = 0.0
        buzz = (t % 0.6 < 0.46) * sum(np.sin(2 * np.pi * hz * t) for hz in (205, 410, 615, 820, 1025))
        fresh()
        self.assertGreater(play(buzz, -46), 0)              # that is what went wrong
        fresh()
        self.assertEqual(play(buzz, -46, scritches=True), 0)
        self.assertEqual(cp.audio.howls, 0)
        fresh()
        play(melody(), -46)
        self.assertEqual(play(melody() / 3 + buzz, -40, scritches=True), 1.0)
        clock[0] += 60

        # Somebody talks over soft music: it stays music, and the talking is noticed.
        fresh()
        play(melody(), -50)
        words = glide() * (np.sin(2 * np.pi * 0.7 * t) > -0.5)
        together = melody() / 3 + words / np.sqrt(np.mean(words ** 2)) * 10
        self.assertEqual(play(together, -32), 1.0)
        self.assertTrue(cp.music_detector.talking)
        play(np.zeros(8 * rate), 0)
        play(np.zeros(8 * rate), 0)
        self.assertFalse(cp.audio.music)

    def test_light_bar_shows_faint_music_and_not_the_voice(self):
        meter, now = self.cp.VuMeter(), 0.0

        def bars(dbfs, music, talking=False, seconds=12):
            nonlocal now
            out = []
            for i in range(int(seconds * 30)):
                now += 1 / 30
                out.append(meter.update(dbfs + 6 * (i % 15 < 4), now, "NORMAL", music, talking)[0])
            return out[-90:]
        self.assertEqual(max(bars(-58, False)), 0)          # not music: stays dark
        self.assertGreater(max(bars(-58, True)), 0.8)
        self.assertLess(max(bars(-30, True, talking=True)), 0.5)
        self.assertGreater(max(bars(-58, True, seconds=4)), 0.8)     # and the music is back

    def test_friend_returns_and_memory_file(self):
        cp = self.cp
        cp.mind.seen_devices.clear()
        cp.mind.observe_device(7, "BADGE", "Fox")
        cp.mind.seen_devices["00000007"]["last_seen"] = (datetime.now() - timedelta(days=2)).isoformat(timespec="seconds")
        cp.mind.life.last_greeting = -1e9
        cp.mind.observe_device(7, "BADGE", "Fox")
        cp.update_world()
        self.assertEqual((cp.world.mood, cp.world.reason), ("happy", "old friend"))
        cp.mind.life.attention(1e6)
        cp.mind.save()
        cp.mind.life = life()
        cp.mind.load()
        self.assertEqual(cp.mind.life.attention_count, 1)

    def test_screen_shows_the_face_and_survives_an_error(self):
        cp = self.cp
        cp.world.mood = "happy"
        happy = cp.build_screen().tobytes()
        cp.world.mood = "annoyed"
        self.assertNotEqual(happy, cp.build_screen().tobytes())
        with mock.patch.object(cp.wolf_face, "render", side_effect=RuntimeError("test")), \
                mock.patch.object(cp, "load_wolf", return_value=None) as drawing:
            self.assertEqual(cp.build_screen().size, (250, 122))
            drawing.assert_called_once_with("annoyed")

    def test_switched_off(self):
        cp = self.cp
        cp.LIFE_ENABLED = False
        cp.audio.available = cp.audio.music = True
        cp.esp.light_lux = 1.0
        cp.update_world()
        cp.display_signatures()
        self.assertEqual((cp.world.mood, cp.world.thought), ("sleep", ""))

    async def test_active_mode_rests(self):
        cp = self.cp
        cp.GEAR_MAIN_ENABLED = cp.TAIL_ENABLED = cp.EARS_ENABLED = True
        cp.TAIL_ACTIVE_MODE = cp.EARS_ACTIVE_MODE = True
        cp.GEAR_VU_ACTIVE = False
        cp.mind.life = life(5)
        for manager in (cp.gear_manager, cp.ear_manager):
            counts = []
            for enabled in (False, True):
                cp.LIFE_ENABLED, sent = enabled, []

                async def write(command):
                    sent.append(command)

                async def connected(manual=False):
                    return True
                manager._write, manager._auto_connect, manager.active_last_send = write, connected, 0.0
                for tick in range(600):         # five minutes
                    with mock.patch.object(cp.time, "monotonic", return_value=1000.0 + tick * 0.5):
                        await manager._active_tick()
                counts.append(len(sent))
                self.assertTrue(all(c.startswith("DSSP A") and c[6] in "23456" and c[8] in "23456" for c in sent))
            print(f"{type(manager).__name__}: commands in five idle minutes {counts[0]} -> {counts[1]}")
            self.assertEqual(counts[0], 600)
            self.assertTrue(5 < counts[1] < 400)


if __name__ == "__main__":
    unittest.main()
