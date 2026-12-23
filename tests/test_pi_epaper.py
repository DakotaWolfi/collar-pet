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
        self.cp.EPD, self.cp.EPAPER_AVAILABLE = self.EPD, True
        self.cp.epaper.__init__(lambda: self.EPD())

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
            self.assertEqual(self.cp.epaper_show(image), "quick" if i else "full")
            new_wrong = max(new_wrong, wrong_pixels(epd.getbuffer(image)))
        print(f"wrong pixels left on the simulated panel: {old_wrong} -> {new_wrong}")
        self.assertGreater(old_wrong, 300)
        self.assertEqual(new_wrong, 0)

    def test_same_picture_is_not_sent_again(self):
        image = next(self.screens())
        self.assertEqual(self.cp.epaper_show(image), "full")          # unknown glass: cleaned
        self.assertEqual(wrong_pixels(ManufacturerEPD().getbuffer(image)), 0)
        self.assertEqual(self.cp.epaper_show(image), "")
        self.assertEqual(self.cp.epaper_show(image, clean=True), "full")

    def test_after_an_error_the_panel_is_cleaned(self):
        first, second = list(self.screens())[:2]
        self.cp.epaper_show(first)
        panel.fail = True
        with self.assertRaises(TimeoutError):
            self.cp.epaper_show(second)
        panel.fail, panel.glass = False, bytes(BYTES)
        self.assertEqual(self.cp.epaper_show(second), "full")
        self.assertEqual(wrong_pixels(ManufacturerEPD().getbuffer(second)), 0)

    def test_changed_pixels_get_exactly_one_second_push(self):
        a, b, c = list(self.screens())[:3]
        number = lambda image: int.from_bytes(ManufacturerEPD().getbuffer(image), "big")
        driven = lambda: (int.from_bytes(panel.memory[0x24], "big") ^ int.from_bytes(panel.memory[0x26], "big"))
        self.cp.epaper_show(a)
        self.cp.epaper_show(b)
        self.assertEqual(driven(), number(a) ^ number(b))
        self.cp.epaper_show(c)
        self.assertEqual(driven(), (number(a) ^ number(b)) | (number(b) ^ number(c)))
        d = c.copy()
        d.putpixel((200, 60), 0 if c.getpixel((200, 60)) else 255)
        self.cp.epaper_show(d)                                        # a and b are settled now
        self.assertEqual(driven(), (number(b) ^ number(c)) | (number(c) ^ number(d)))
        self.assertEqual(wrong_pixels(ManufacturerEPD().getbuffer(d)), 0)

    def test_cleaning_depends_on_changed_pixels(self):
        import epaper_panel
        p = epaper_panel.EpaperPanel(lambda: self.EPD())
        a, b = list(self.screens())[:2]
        p.show(a, 0)
        self.assertFalse(p.needs_cleaning(99999))                     # nothing changed: never
        now = 0
        while not p.needs_cleaning(now):
            now += 20
            p.show(b if p.quick_count % 2 == 0 else a, now)
        print(f"a new face every 20 s: cleaned after {now / 60:.0f} minutes, {p.quick_count} quick refreshes")
        self.assertGreaterEqual(now, epaper_panel.CLEAN_MIN_SECONDS)
        self.assertEqual(p.show(a, now, clean=True), "full")
        self.assertEqual((p.changed_pixels, p.fresh), (0, 0))

    def test_stress_without_full_refresh(self):
        import epaper_stress
        clock = [1000.0]
        self.cp.epaper_show(next(self.screens()))
        full = mock.patch.object(ManufacturerEPD, "displayPartBaseImage", side_effect=AssertionError("full refresh"))
        with full:
            result = epaper_stress.run(self.cp.epaper, 300, lambda size: self.cp._load_font(size, True), hold=2,
                                       clock=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s))
        print("stress:", result)
        self.assertEqual((result["pictures"], result["full_refreshes"]), (300, 0))
        final = epaper_stress.check_picture(300, 300.0, 0, lambda size: self.cp._load_font(size, True))
        self.assertEqual(wrong_pixels(ManufacturerEPD().getbuffer(final)), 0)
        self.assertEqual(self.cp.epaper.fresh, 0)
        self.assertFalse(self.cp.epaper.needs_cleaning(clock[0] + 60))      # stays to be judged

    def test_older_runtime_can_use_the_new_driver(self):
        epd = self.EPD()
        epd.init()
        epd.displayPartial(bytes(BYTES))
        self.assertEqual(panel.memory[0x24], bytes(BYTES))

    def test_plan(self):
        plan = self.cp.EpaperPlan()
        self.assertTrue(plan.due(0, ("u", "f", 1)))
        plan.done(0, ("u", "f", 1))
        self.assertFalse(plan.due(99, ("u", "f", 1)))
        for wait, changed in ((2, ("U", "f", 1)), (10, ("u", "F", 1)), (15, ("u", "f", 2))):
            self.assertFalse(plan.due(wait - 1, changed))
            self.assertTrue(plan.due(wait, changed))

    def test_hidden_values_do_not_refresh(self):
        cp = self.cp
        before = cp.display_signatures()
        cp.esp.pulse.quality, cp.esp.pulse.bpm, cp.world.light_desc = 77, 99, "BRIGHT"
        cp.world.activity = "NORMAL MOTION"
        cp.world.reason = "neural 42%"
        middle = cp.display_signatures()
        cp.world.reason = "neural 84%"
        self.assertEqual(middle, cp.display_signatures())
        self.assertEqual(before[:2], middle[:2])


if __name__ == "__main__":
    unittest.main()
