"""The Print Pet as a friend: the logic, the real collarpet.py and the Bluetooth broker."""
import importlib.util
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_pi_lora import PI, load_runtime
import pet_life
import print_friend


def says(state):
    return bytes([print_friend.VERSION, print_friend.STATES.index(state)])


class Logic(unittest.TestCase):
    def setUp(self):
        self.friend = print_friend.PrintFriend(random.Random(1))

    def test_every_line_fits_the_display(self):
        pools = [print_friend.HELLO, print_friend.AGAIN] + [lines for _, lines in print_friend.CHAT] + [lines for _, lines in print_friend.REMARKS.values()]
        for line in [line for pool in pools for line in pool]:
            self.assertTrue(line.isascii())
            self.assertEqual(" ".join(pet_life.wrap(line)), line)
        moods = {mood for mood, _ in print_friend.REMARKS.values()}
        self.assertLessEqual(moods, set(print_friend.MOODS))

    def test_visit(self):
        f = self.friend
        self.assertIsNone(f.heard(says("ready"), -95, 1000))        # too far away
        self.assertIsNone(f.heard(b"\x07\x00", -40, 1001))
        self.assertIsNone(f.heard(bytes([1, 99]), -40, 1001))
        mood, _, words = f.heard(says("ready"), -60, 1020)
        self.assertEqual(mood, "social")
        self.assertIn(words, print_friend.HELLO)
        for second in range(1, 30):                                 # no chatter
            self.assertIsNone(f.heard(says("ready"), -60 - second % 9, 1020 + second))
        self.assertIsNone(f.heard(says("printing"), -60, 1050))     # too soon after the hello
        self.assertIn(f.heard(says("printing"), -60, 1085)[2], print_friend.REMARKS["printing"][1])
        self.assertIsNone(f.heard(says("printing"), -60, 1200))
        f.expire(1300)
        self.assertFalse(f.near)
        self.assertIsNone(f.heard(says("printing"), -60, 1310))     # a short walk is no new visit
        f.expire(3000)
        self.assertIn(f.heard(says("ready"), -60, 3000)[2], print_friend.AGAIN)

    def test_chats_now_and_then(self):
        f, chat = self.friend, [line for _, lines in print_friend.CHAT for line in lines]
        f.heard(says("ready"), -60, 1000)
        said = [(t, news[2]) for t in range(1001, 4600) if (news := f.heard(says("ready"), -60, t))]
        self.assertTrue(12 <= len(said) <= 24, said)
        self.assertLessEqual({words for _, words in said}, set(chat))
        self.assertGreaterEqual(min(b[0] - a[0] for a, b in zip(said, said[1:])), 150)

    def test_hungry_friend_at_once(self):
        mood, _, words = self.friend.heard(says("paper_empty"), -60, 1000)
        self.assertIn(words, print_friend.REMARKS["paper_empty"][1])

    def test_broadcast(self):
        self.assertEqual(print_friend.broadcast("happy", False), bytes([1, print_friend.MOODS.index("happy")]))
        self.assertEqual(print_friend.broadcast("happy", True), bytes([1, 0xFF]))
        self.assertEqual(print_friend.broadcast("new mood", False), bytes([1, 0]))


class Runtime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.cp = load_runtime(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.cp.logging.shutdown()
        cls.tmp.cleanup()

    def advert(self, state="ready", rssi=-60):
        self.cp.ble_detection_callback(
            SimpleNamespace(address="AA:BB:CC:DD:EE:FF", name=None),
            SimpleNamespace(local_name=None, rssi=rssi, service_uuids=[], manufacturer_data={},
                            service_data={print_friend.PRINT_UUID: says(state)}))

    def setUp(self):
        self.cp.print_pet.__init__(random.Random(1))
        self.cp.mind.life.calm()
        self.cp.STEALTH = False

    def test_collar_says_hello(self):
        cp = self.cp
        self.advert()
        cp.update_world()
        self.assertEqual((cp.world.mood, cp.world.reason), ("social", "print pet"))
        self.assertIn(cp.mind.life.event_thought[0], print_friend.HELLO)
        self.assertFalse(cp.devices)                    # not a badge

    def test_quiet_in_stealth_and_while_petted(self):
        cp = self.cp
        cp.STEALTH = True
        self.advert()
        self.assertEqual(cp.mind.life.event_thought[0], "")
        cp.STEALTH = False
        cp.print_pet.__init__(random.Random(1))
        cp.mind.life.attention(cp.time.monotonic())
        self.advert()
        self.assertEqual(cp.mind.life.reaction[1], "being petted")

    def test_music_themes(self):
        self.assertEqual(print_friend.music("AUTO", "happy"), "music_rainbow")
        self.assertEqual(print_friend.music("CLASSIC", "happy"), "music")
        for palette in self.cp.VU_PALETTES:
            for mood in self.cp.pet_life.THOUGHTS:
                self.assertIn(print_friend.music(palette, mood), print_friend.MOODS)
        # AUTO is decided by the ESP32 for the collar itself: both must agree.
        code = (PI.parent / "esp32/collarpet_esp32/90_LEDEngine.ino").read_text(encoding="utf-8")
        code = code[code.index("autoVUPaletteForMood() {"):code.index("effectiveVUPalette() {")]
        themes, waiting = {}, []
        for kind, name in re.findall(r"(case MOOD_|return VU_PALETTE_)(\w+)", code):
            if kind.startswith("case"):
                waiting.append(name.lower())
            else:
                themes.update(dict.fromkeys(waiting, name))
                waiting = []
        self.assertEqual(themes, print_friend.AUTO_THEMES)

    def test_moods_match_the_runtime(self):
        self.assertLessEqual(set(self.cp.pet_life.THOUGHTS), set(print_friend.MOODS))


class Broker(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        spec = importlib.util.spec_from_file_location("collar_broker", PI / "services/collarpet-ble/broker.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        log = self.log = []

        class Radio:
            def __init__(self, name):
                self.name, self.active, self.fail = name, False, False

            async def start(self):
                log.append(self.name + " on")
                if self.fail:
                    raise RuntimeError("no more adverts")
                self.active = True

            async def stop(self):
                log.append(self.name + " off")
                self.active = False

            def change(self, payload):
                log.append(payload.hex())

            def close(self):
                self.active = False
        self.beacon, self.friend, self.scanner = Radio("beacon"), Radio("friend"), Radio("scan")
        self.allowed = True
        self.broker = module.Broker(lambda **_: self.scanner, None, self.beacon, lambda: self.allowed, friend=self.friend)
        self.session = mock.Mock(closed=False, client=None, address=None, connected=False)

    async def ask(self, op, **args):
        return await self.broker.request(self.session, {"op": op, **args})

    async def test_mood_is_broadcast_and_forgotten(self):
        await self.ask("scan_start")
        await self.ask("friend", data="0105")
        await self.ask("friend", data="0106")
        self.assertEqual(self.log, ["scan on", "scan off", "friend on", "scan on", "0105", "0106"])
        self.assertTrue(self.broker.status()["friend_active"])
        await self.broker.cleanup(self.session)
        self.assertIn("01ff", self.log)

    async def test_fault_stays_alone(self):
        await self.ask("scan_start")
        await self.ask("beacon_acquire")
        self.friend.fail = True
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                await self.ask("friend", data="0105")
        self.assertEqual(self.log.count("friend on"), 1)
        self.assertTrue(self.broker.scanning and self.beacon.active)
        self.assertFalse(self.broker.scan_fault or self.broker.beacon_fault)

    async def test_only_when_allowed_and_valid(self):
        for data, allowed in (("01", True), ("010203", True), ("0105", False)):
            self.allowed = allowed
            with self.assertRaises((ValueError, RuntimeError)):
                await self.ask("friend", data=data)
        self.assertNotIn("friend on", self.log)


if __name__ == "__main__":
    unittest.main()
