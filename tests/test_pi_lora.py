"""Runs the real pi/collarpet.py with stand-ins for its hardware libraries."""
import asyncio
import importlib
import ast
import builtins
import math
import re
import symtable
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

PI = Path(__file__).resolve().parents[1] / "pi"
sys.path.insert(0, str(PI))
import lora_link
import music_feel


def load_runtime(home):
    stubs = {"serial": mock.MagicMock(), "bleak": mock.MagicMock(),
             "luma_voice": mock.MagicMock(), "epaper_driver_select": mock.MagicMock()}
    try:
        importlib.import_module("PIL.Image")
    except ImportError:
        stubs.update({name: mock.MagicMock() for name in ("PIL", "PIL.Image")})
    source = (PI / "collarpet.py").read_text(encoding="utf-8")
    source = source.replace("/home/jenna/collarpet", Path(home).as_posix())
    module = types.ModuleType("collarpet_under_test")
    module.__file__ = str(PI / "collarpet.py")
    sys.modules[module.__name__] = module
    with mock.patch.dict(sys.modules, stubs):
        exec(compile(source, module.__file__, "exec"), module.__dict__)
    return module


class PiLoRa(unittest.IsolatedAsyncioTestCase):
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
        cp.esp.__init__()
        cp.esp.handshake = True
        cp.lora.__init__()
        cp.REMOTE_TRANSPORT = "auto"
        cp.VU_PALETTE = "AUTO"
        cp.stop_event = asyncio.Event()
        self.sent = []

        async def send(line):
            self.sent.append(line)
        cp.esp_send = send

    async def line(self, text):
        self.cp.parse_esp_line(text)
        await asyncio.sleep(0)

    async def test_commands_reach_the_runtime(self):
        await self.line("LORA_CMD 0123456789AB -71 STEALTH|1")
        self.assertTrue(self.cp.STEALTH)
        await self.line("LORA_CMD 0123456789AB -71 FIND")
        await self.line("LORA_CMD 0123456789AB -71 VU|PALETTE|PLASMA")
        self.assertEqual(self.sent, ["FIND"])
        self.assertEqual(self.cp.VU_PALETTE, "PLASMA")
        self.cp.VU_PALETTE = "AUTO"
        self.cp.load_runtime_settings()        # survives a restart
        self.assertEqual(self.cp.VU_PALETTE, "PLASMA")

    async def test_refused_commands(self):
        with mock.patch.object(self.cp, "remote_command_handler") as handler:
            for bad in ("LORA_CMD 0123456789AB -71 RESCUE", "LORA_CMD 0123456789AB -71 WIFI|RESCUE",
                        "LORA_CMD nope -71 FIND", "LORA_CMD 0123456789AB -71", "LORA_CMD 0123456789AB -71 FIND X"):
                await self.line(bad)
            handler.assert_not_called()

    async def test_pt35_controls_the_remotes(self):
        # The menu that the PT35 installer puts on the Orange Pi.
        script = (PI.parent / "pt35/Desktop/Collar_Pet/update-collarpet-live-logs.sh").read_text(encoding="utf-8")
        source = script.split("<<'CP_LOGS_RUNTIME_MENU_PY'\n", 1)[1].split("\nCP_LOGS_RUNTIME_MENU_PY\n", 1)[0]
        module = {}
        exec(source, module)
        self.cp.extend_pt35_menu(module["Menu"])
        menu = module["Menu"](self.cp.__dict__)

        schema = menu.schema()
        theme = next(i for i in schema["items"] if i["id"] == "vu.palette")
        self.assertEqual(theme["value"], "AUTO")
        menu.handle({"op": "set", "id": "vu.palette", "value": "FIRE",
                     "instance": schema["instance"], "revision": schema["revision"]})
        self.assertEqual(self.cp.VU_PALETTE, "FIRE")

        def request(confirmed):
            schema = menu.schema()
            return {"op": "set", "id": "remotes.shutdown", "instance": schema["instance"],
                    "revision": schema["revision"], "confirmed": confirmed}
        with self.assertRaises(ValueError):  # no radio
            menu.handle(request(True))
        await self.line("LORA_STATUS 1 2 -80 1 90 0")
        with self.assertRaises(ValueError):  # not confirmed
            menu.handle(request(False))
        self.assertTrue(menu.handle(request(True))["ok"])
        await asyncio.sleep(0)
        self.assertEqual(self.sent, ["LORA_REMOTES SHUTDOWN"])

    async def test_remotes_command_is_not_accepted_over_lora(self):
        await self.line("LORA_CMD 0123456789AB -71 REMOTES|SHUTDOWN")
        self.assertEqual(self.sent, [])

    async def test_absent_sensors_do_not_break_the_state(self):
        await self.line("SENS nan nan nan")
        self.assertIsNone(self.cp.esp.light_lux)
        sig = self.cp.remote_payload_signature()  # raised ValueError before
        self.assertEqual(sig[7:10], (-1, -32768, -1))

    async def test_missing_battery_is_shown(self):
        await self.line("BAT 0.412 -1 0 0")
        self.assertFalse(self.cp.esp.battery_present)
        self.assertEqual(self.cp.current_pi_battery_percent(), -1)
        await self.line("BAT 7.900 70 1 1")
        self.cp.esp.connected = True
        self.assertEqual(self.cp.current_pi_battery_percent(), 70)

    async def test_transport_choice(self):
        cp = self.cp
        self.assertTrue(cp.remote_uses_ble())  # no radio reported yet
        await self.line("LORA_STATUS 1 2 -88 1 97 0")
        self.assertFalse(cp.remote_uses_ble())
        self.assertEqual(cp.lora.remotes_online(), 2)
        cp.lora.last_update -= 60              # the ESP went quiet
        self.assertTrue(cp.remote_uses_ble())
        await self.line("LORA_STATUS 0 0 -127 1 100 -2")
        self.assertTrue(cp.remote_uses_ble())
        cp.REMOTE_TRANSPORT = "lora"
        self.assertFalse(cp.remote_uses_ble())

    async def test_light_sensor_strength(self):
        cp = self.cp
        self.addCleanup(setattr, cp, "LED_AMBIENT", cp.LED_AMBIENT)
        percent = cp.COLLAR_LED_PERCENT
        for index, name in enumerate(cp.LED_AMBIENT_MODES):
            cp.remote_command_handler("lora:AABBCCDDEEFF", f"COLLAR_LED|AMBIENT|{name}".encode())
            self.assertEqual(cp.LED_AMBIENT, name)
            self.assertEqual(cp.vu_indexes()[3], str(index))
            cp.LED_AMBIENT = "NORMAL"
            cp.load_runtime_settings()
            self.assertEqual(cp.LED_AMBIENT, name)          # survives a restart
        cp.remote_command_handler("lora:AABBCCDDEEFF", b"COLLAR_LED|AMBIENT|MAXIMUM")
        self.assertEqual(cp.LED_AMBIENT, "HIGH")
        self.assertEqual(cp.COLLAR_LED_PERCENT, percent)    # the level itself is untouched
        self.assertIsNotNone(lora_link.parse_command("LORA_CMD AABBCCDDEEFF -60 COLLAR_LED|AMBIENT|OFF"))

    async def test_state_fields(self):
        cp = self.cp
        cp.world.mood, cp.world.activity, cp.world.reason = "happy", "WALKING, fast|x", "neural 63%"
        first = lora_link.pet_fields(cp.remote_payload_signature())
        fields = first.split(",")
        self.assertEqual(len(fields), 20)      # the ESP adds the light class and the remotes
        self.assertEqual(fields[0], "happy")
        self.assertEqual(fields[2:4], ["WALKING fast x", "neural"])
        cp.world.reason = "neural 64%"         # must not cost another transmission
        self.assertEqual(first, lora_link.pet_fields(cp.remote_payload_signature()))

    async def test_worst_case_fits_the_packet(self):
        sig = ("m" * 40, 100, "9.5.5-vu-gear", 999, 99, 180, True, 99999, 999, 1100, True, True, True,
               100, "a" * 90, "t\u00e4" * 90, 100, "x" * 40, "r" * 40, 100) + (True,) * 8
        fields = lora_link.pet_fields(sig, "2283")
        fields.encode("ascii")
        self.assertLessEqual(len(fields), 200)                                   # ESP limit
        self.assertLessEqual(len(f"CP2|PET|AABBCCDDEEFF|{fields},2,11111111"), 250)       # radio limit
        self.assertLess(len(f"LORA_PET {fields}"), 260)                          # UART line limit
        self.assertLessEqual(len(lora_link.diag_fields(sig)), 40)

    async def test_status_snapshot_is_valid_json(self):
        await self.line("LORA_STATUS 1 1 -70 0 90 0")
        await self.line("SENS nan 20.1 nan")
        self.cp.write_status_snapshot()
        text = self.cp.STATUS_FILE.read_text()
        self.assertNotIn("NaN", text)
        self.assertIn('"lora"', text)

    async def test_uart_queue_keeps_only_the_newest_state(self):
        cp = load_runtime(self.tmp.name)
        for i in range(5):
            await cp.esp_send(f"LORA_PET {i}")
        self.assertEqual(cp._esp_next_tx_line(), ("LORA_PET 4", False))
        self.assertEqual(cp._esp_next_tx_line(), (None, False))
        lines = [prefix + "1" for prefix in cp.ESP_COALESCE_PREFIXES]
        for line in lines:
            await cp.esp_send(line)
        self.assertEqual([cp._esp_next_tx_line()[0] for _ in lines], lines)   # each one really leaves

    async def test_vu_themes_match_in_all_three_programs(self):
        root = PI.parent
        enum = (root / "esp32/collarpet_esp32/collarpet_esp32.ino").read_text(encoding="utf-8")
        enum = re.findall(r"VU_PALETTE_(\w+)", enum.split("enum VUPalette", 1)[1].split("}", 1)[0])
        remote = (root / "remote/collarpet_remote/collarpet_remote.ino").read_text(encoding="utf-8")
        remote = re.findall(r'"(\w+)"', remote.split("VU_PALETTES[] = {", 1)[1].split("}", 1)[0])
        self.assertEqual(list(self.cp.VU_PALETTES), enum)
        self.assertEqual(list(self.cp.VU_PALETTES), remote)

    def meter_run(self, sound, sensitivity="NORMAL", seconds=6.0):
        """Levels of the last three seconds for sound(t) in dBFS."""
        meter, out, t = self.cp.VuMeter(), [], 0.0
        while t < seconds:
            level, peak = meter.update(sound(t), t, sensitivity)
            self.assertTrue(0.0 <= level <= peak <= 1.0)
            if t > seconds - 3.0:
                out.append(level)
            t += 0.032
        return out

    async def test_vu_moves_with_the_beat_at_any_volume(self):
        for loud in (-10.0, -30.0):
            levels = self.meter_run(lambda t: loud - 9.0 * ((t * 2.0) % 1.0))   # 120 bpm
            self.assertGreater(max(levels), 0.9)
            self.assertLess(min(levels), 0.6)

    async def test_vu_is_dark_in_silence(self):
        self.assertEqual(max(self.meter_run(lambda t: -60.0)), 0.0)
        quiet = lambda t: -45.0
        self.assertGreater(max(self.meter_run(quiet, "HIGH")), max(self.meter_run(quiet, "LOW")))

    async def test_esp_restart_reconnects_at_once(self):
        cp, epoch = self.cp, self.cp.esp.link_epoch
        await self.line("READY 2.7")
        self.assertFalse(cp.esp.handshake)
        self.assertEqual(self.sent, [f"HELLO PI {cp.VERSION}"])
        await self.line("HELLO_ACK ESP 2.7")
        self.assertTrue(cp.esp.handshake)
        self.assertEqual(cp.esp.link_epoch, epoch + 1)

    async def test_everything_is_sent_again_after_a_reconnect(self):
        cp = self.cp
        cp.VU_PALETTE = "ICE"
        task = asyncio.create_task(cp.esp_state_task())
        await asyncio.sleep(0.05)
        self.assertIn("VU_PALETTE ICE", self.sent)
        self.sent.clear()
        cp.esp.link_epoch += 1                  # too short a gap to see "no handshake"
        await asyncio.sleep(0.35)
        task.cancel()
        self.assertEqual({x.split()[0] for x in self.sent}, {"VU_PALETTE", "MOOD", "STEALTH", "LEDLEVEL", "LEDAMBIENT"})

    async def test_usb_takes_over_when_the_uart_is_silent(self):
        cp = self.cp
        usb = "/dev/serial/by-id/usb-Espressif_USB_JTAG_serial_debug_unit-if00"
        with mock.patch.object(cp.glob, "glob", return_value=[]):
            self.assertEqual(cp.next_esp_port(cp.ESP_PORT), cp.ESP_PORT)
            self.assertEqual(cp.next_esp_port(usb), cp.ESP_PORT)     # cable pulled
        opened = []

        def port(name, *args, **kwargs):
            opened.append(name)
            return mock.MagicMock(in_waiting=0, is_open=True)
        cp.esp.handshake = False
        cp.esp_serial = None
        with mock.patch.object(cp.glob, "glob", return_value=[usb]), \
                mock.patch.object(cp.serial, "Serial", side_effect=port), \
                mock.patch.object(cp, "ESP_PORT_SWITCH_SECONDS", 0.1):
            task = asyncio.create_task(cp.esp_uart_task())
            while len(opened) < 3:
                await asyncio.sleep(0.02)
                cp.esp_serial = None if cp.esp_serial and cp.esp_serial.close.called else cp.esp_serial
            task.cancel()
        self.assertEqual(opened[:3], [cp.ESP_PORT, usb, cp.ESP_PORT])

    async def test_a_crashed_task_is_restarted(self):
        runs = []

        async def flaky():
            runs.append(1)
            if len(runs) == 1:
                raise ValueError("test")
        real_sleep = asyncio.sleep
        with mock.patch.object(self.cp.asyncio, "sleep", lambda s: real_sleep(0)), \
                mock.patch.object(self.cp.LOGGER, "exception"):
            await self.cp.supervised("flaky", flaky)
        self.assertEqual(len(runs), 2)

    async def test_event_log_does_not_grow_for_ever(self):
        cp = self.cp
        with mock.patch.object(cp, "EVENT_FILE_MAX_BYTES", 2000):
            for i in range(400):
                cp.log_event("test", number=i)
        files = sorted(cp.LOG_DIR.glob("events*.jsonl"))
        self.assertEqual(len(files), 4)
        self.assertLess(max(f.stat().st_size for f in files), 2200)
        self.assertIn('"number": 399', cp.EVENT_FILE.read_text())

    async def test_missing_sensors_do_not_break_the_remotes(self):
        await self.line("SENS 50.0 nan nan")        # the live remote link crashed on this
        self.assertEqual(self.cp.esp.light_lux, 50.0)
        self.assertIsNone(self.cp.esp.temp_c)
        self.assertIsNone(self.cp.esp.pressure_hpa)
        await self.line("IMU nan nan nan 0 0 0 0 0 NORMAL")
        self.assertEqual(self.cp.esp.accel_g, (0.0, 0.0, 1.0))

    async def test_private_addresses_are_not_in_the_repository(self):
        for path in list(PI.rglob("*.py")) + list(PI.rglob("*.service")):
            found = re.findall(r"\b(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b", path.read_text(encoding="utf-8"))
            self.assertEqual([x for x in found if len(set(x.split(":"))) > 1], [], path.name)

    async def test_song_matcher_mode_survives_a_restart(self):
        cp = self.cp
        cp.remote_command_handler(None, b"AUDIO|MATCHER|OFF")
        self.assertFalse(cp.audio_matcher_active())
        cp.AUDIO_MATCHER_MODE = "AUTO"
        cp.load_runtime_settings()
        self.assertEqual(cp.AUDIO_MATCHER_MODE, "OFF")
        cp.AUDIO_MATCHER_MODE = "AUTO"

    async def test_tempo_detection(self):
        envelope = [0.5 + 0.4 * math.sin(i * 2 * math.pi / 16) for i in range(93)]
        self.assertGreater(self.cp._audio_periodicity(envelope), 0.95)
        self.assertEqual(self.cp._audio_periodicity([0.5] * 93), 0.0)

    async def test_tail_active_mode_moves(self):
        cp = self.cp
        tail = cp.TailGearManager()
        tail.connected, tail.client = True, mock.MagicMock()
        sent = []

        async def write(command):
            sent.append(command)
        tail._write = write
        with mock.patch.multiple(cp, GEAR_MAIN_ENABLED=True, TAIL_ENABLED=True, TAIL_ACTIVE_MODE=True):
            await tail._active_tick()               # crashed on esp.imu before
        self.assertRegex(sent[0], r"^DSSP A\dB\dL\d+M\d+H0$")

    async def test_music_moves_the_gear(self):
        cp = self.cp
        for manager in (cp.TailGearManager(), cp.EarGearManager()):
            manager.connected, manager.client = True, mock.MagicMock()
            sent = []

            async def write(command):
                sent.append(command)
            manager._write = write
            with mock.patch.multiple(cp, GEAR_MAIN_ENABLED=True, TAIL_ENABLED=True, EARS_ENABLED=True,
                                     GEAR_VU_ACTIVE=True, audio_feel={"state": "BOUNCY", "level": 0.5}):
                await manager._music_move_tick()
            self.assertEqual(len(sent), 1)

    async def test_absent_gear_is_not_searched_all_the_time(self):
        tail = self.cp.TailGearManager()
        tail.connected, tries = False, []

        async def connect(manual=False):
            tries.append(1)
            return False
        tail.connect = connect
        for _ in range(5):
            self.assertFalse(await tail._auto_connect())
        self.assertEqual(len(tries), 1)

    async def test_gear_poses(self):
        for moves, low, high in ((music_feel.TAIL_MOVES, 1, 7), (music_feel.EAR_MOVES, 2, 5)):
            for state in moves:
                dancer, sent = music_feel.GearDancer(moves), []
                for i in range(200):                 # 20 s in steps of 0.1 s, a hit every second
                    pose = dancer.next({"state": state, "level": 0.5}, i // 10, i * 0.1)
                    if pose:
                        sent.append(i * 0.1)
                        self.assertTrue(all(low <= x <= high for x in pose))
                self.assertGreater(len(sent), 5, state)
                self.assertGreater(min(b - a for a, b in zip(sent, sent[1:])), 0.19, state)
            still = music_feel.GearDancer(moves)     # silence: go to the middle once
            poses = [still.next({"state": "ENERGETIC", "level": 0.0}, 0, i * 0.1) for i in range(50)]
            self.assertEqual([x for x in poses if x], [(4, 4)])


class SourceCheck(unittest.TestCase):
    """Finds typing mistakes in code paths that only run on the real collar."""
    source = (PI / "collarpet.py").read_text(encoding="utf-8")

    def test_no_undefined_names(self):
        table = symtable.symtable(self.source, "collarpet.py", "exec")
        known = set(table.get_identifiers()) | set(dir(builtins)) | {"__file__"}
        unknown = set()

        def walk(scope):
            for symbol in scope.get_symbols():
                if symbol.is_global():
                    if symbol.is_assigned():
                        known.add(symbol.get_name())
                    elif symbol.is_referenced():
                        unknown.add(symbol.get_name())
            for child in scope.get_children():
                walk(child)
        walk(table)
        self.assertEqual(unknown - known, set())

    def test_state_objects_have_the_fields_that_are_read(self):
        tree = ast.parse(self.source)
        classes = {c.name: c for c in tree.body if isinstance(c, ast.ClassDef)}
        objects = {n.targets[0].id: classes[n.value.func.id] for n in tree.body
                   if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
                   and isinstance(n.value.func, ast.Name) and n.value.func.id in classes}
        self.assertIn("esp", objects)
        fields = {}
        for name, cls in objects.items():
            fields[name] = {n.name for n in ast.walk(cls) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
            fields[name] |= {n.id for n in ast.walk(cls) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
            fields[name] |= {n.attr for n in ast.walk(cls) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)}
        missing = []
        for n in ast.walk(tree):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in objects:
                if isinstance(n.ctx, ast.Load) and n.attr not in fields[n.value.id]:
                    missing.append(f"line {n.lineno}: {n.value.id}.{n.attr}")
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
