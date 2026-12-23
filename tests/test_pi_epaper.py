"""Ghosting and refresh rate of the e-paper, with a simulated SSD1680 controller."""
import importlib
import random
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_pi_lora import load_runtime

BYTES = 16 * 250


class Panel:
    """What the glass shows. Quick refresh drives only pixels that differ between the memories."""
    def __init__(self):
        rng = random.Random(1)
        self.glass = bytes(rng.randrange(256) for _ in range(BYTES))
        self.memory = {0x24: self.glass, 0x26: bytes(BYTES)}
        self.resets = 0
        self.fail = False

    def refresh(self, mode):
        new, old = self.memory[0x24], self.memory[0x26]
        if mode == 0xF7:
            self.glass = new
        elif mode == 0xFF:
            self.glass = bytes((g & ~(n ^ o) | n & (n ^ o)) & 255 for g, n, o in zip(self.glass, new, old))
        else:
            raise AssertionError(hex(mode))


panel = Panel()


class ManufacturerEPD:
    """Same command sequence as waveshare_epd/epd2in13_V4.py on the collar."""
    width, height = 122, 250

    def init(self):
        self.cursor = 0
        if panel.fail:
            raise TimeoutError("BUSY")

    def send_command(self, command):
        self.command = command
        if command == 0x20:
            panel.refresh(self.mode)

    def send_data(self, data):
        if self.command == 0x22:
            self.mode = data

    def send_data2(self, data):
        assert len(data) == BYTES and self.command in (0x24, 0x26)
        panel.memory[self.command] = bytes(data)

    def SetWindow(self, *_):
        pass

    SetCursor = SetWindow

    def TurnOnDisplay(self):
        self.send_command(0x22); self.send_data(0xF7); self.send_command(0x20)

    def TurnOnDisplayPart(self):
        self.send_command(0x22); self.send_data(0xFF); self.send_command(0x20)

    def getbuffer(self, image):
        return bytearray(image.rotate(90, expand=True).convert("1").tobytes("raw"))

    def displayPartBaseImage(self, image):
        self.send_command(0x24); self.send_data2(image)
        self.send_command(0x26); self.send_data2(image)
        self.TurnOnDisplay()

    def displayPartial(self, image):
        self.send_command(0x24); self.send_data2(image)
        self.TurnOnDisplayPart()

    def sleep(self):
        pass


def wrong_pixels(buffer):
    return sum(bin(a ^ b).count("1") for a, b in zip(panel.glass, buffer))


class Epaper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.cp = load_runtime(cls.tmp.name)
        driver = types.ModuleType("waveshare_epd.epd2in13_V4")
        driver.EPD = ManufacturerEPD
        package = types.ModuleType("waveshare_epd")
        package.epd2in13_V4 = driver
        with mock.patch.dict(sys.modules, {"waveshare_epd": package, "waveshare_epd.epd2in13_V4": driver}):
            cls.EPD = importlib.import_module("epaper_driver_v4").EPD

    @classmethod
    def tearDownClass(cls):
        cls.cp.logging.shutdown()
        cls.tmp.cleanup()

    def setUp(self):
        panel.__init__()
        self.cp.EPD, self.cp.EPAPER_AVAILABLE, self.cp._epd_shown = self.EPD, True, None

    def screens(self):
        cp = self.cp
        for i, mood in enumerate(("idle", "happy", "sleep", "annoyed", "curious", "idle", "startled", "idle")):
            cp.world.mood, cp.world.thought = mood, f"thought {i}"
            yield cp.build_screen()

    def test_no_ghosts_after_many_faces(self):
        epd, old_wrong = ManufacturerEPD(), 0
        epd.init()
        for i, image in enumerate(self.screens()):
            buffer = epd.getbuffer(image)
            epd.displayPartBaseImage(buffer) if i == 0 else epd.displayPartial(buffer)
            old_wrong = max(old_wrong, wrong_pixels(buffer))
        self.setUp()
        new_wrong = 0
        for i, image in enumerate(self.screens()):
            self.assertTrue(self.cp._epaper_show(image, full=i == 0))
            new_wrong = max(new_wrong, wrong_pixels(epd.getbuffer(image)))
        print(f"wrong pixels left on the simulated panel: {old_wrong} -> {new_wrong}")
        self.assertGreater(old_wrong, 300)
        self.assertEqual(new_wrong, 0)

    def test_same_picture_is_not_sent_again(self):
        image = next(self.screens())
        self.assertTrue(self.cp._epaper_show(image, full=False))     # unknown glass: cleaned
        self.assertEqual(wrong_pixels(ManufacturerEPD().getbuffer(image)), 0)
        self.assertFalse(self.cp._epaper_show(image, full=False))
        self.assertTrue(self.cp._epaper_show(image, full=True))

    def test_after_an_error_the_panel_is_cleaned(self):
        first, second = list(self.screens())[:2]
        self.cp._epaper_show(first, full=True)
        panel.fail = True
        with self.assertRaises(TimeoutError):
            self.cp._epaper_show(second, full=False)
        panel.fail, panel.glass = False, bytes(BYTES)
        self.cp._epaper_show(second, full=False)
        self.assertEqual(wrong_pixels(ManufacturerEPD().getbuffer(second)), 0)

    def test_older_runtime_can_use_the_new_driver(self):
        epd = self.EPD()
        epd.init()
        epd.displayPartial(bytes(BYTES))
        self.assertEqual(panel.memory[0x24], bytes(BYTES))

    def test_plan(self):
        cp, plan = self.cp, self.cp.EpaperPlan()
        self.assertEqual(plan.next(0, "a", 1), "full")
        plan.done(0, "full", "a", 1)
        self.assertIsNone(plan.next(1, "a", 1))
        self.assertIsNone(plan.next(1, "b", 1))                      # too soon
        self.assertEqual(plan.next(2, "b", 1), "partial")
        self.assertIsNone(plan.next(14, "a", 2))                     # details are collected
        self.assertEqual(plan.next(15, "a", 2), "partial")
        self.assertEqual(plan.next(1, "a", 1, forced=True), "full")
        for i in range(cp.CLEAN_AFTER_PARTIALS):
            plan.done(200 + i * 30, "partial", "a", i)
        self.assertEqual(plan.next(500, "a", 99), "partial")
        self.assertEqual(plan.next(500, "b", 99), "full")            # cleaned with a new face

    def test_hidden_values_do_not_refresh(self):
        cp = self.cp
        before = cp.display_signatures()
        cp.esp.pulse.quality, cp.esp.pulse.bpm, cp.world.light_desc = 77, 99, "BRIGHT"
        cp.world.activity = "NORMAL MOTION"
        cp.world.reason = "neural 42%"
        middle = cp.display_signatures()
        cp.world.reason = "neural 84%"
        self.assertEqual(middle, cp.display_signatures())
        self.assertEqual(before[0], middle[0])


if __name__ == "__main__":
    unittest.main()
