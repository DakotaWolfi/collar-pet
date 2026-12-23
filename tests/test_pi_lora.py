"""Runs the real pi/collarpet.py with stand-ins for its hardware libraries."""
import asyncio
import importlib
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

PI = Path(__file__).resolve().parents[1] / "pi"
sys.path.insert(0, str(PI))
import lora_link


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
        self.assertEqual(self.sent, ["FIND", "VU_PALETTE PLASMA"])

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
        self.cp.add_remote_power_items(module["Menu"])
        menu = module["Menu"](self.cp.__dict__)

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

    async def test_state_fields(self):
        cp = self.cp
        cp.world.mood, cp.world.activity, cp.world.reason = "happy", "WALKING, fast|x", "neural 63%"
        first = lora_link.pet_fields(cp.remote_payload_signature())
        fields = first.split(",")
        self.assertEqual(len(fields), 19)      # the ESP adds the light class as the 20th
        self.assertEqual(fields[0], "happy")
        self.assertEqual(fields[2:4], ["WALKING fast x", "neural"])
        cp.world.reason = "neural 64%"         # must not cost another transmission
        self.assertEqual(first, lora_link.pet_fields(cp.remote_payload_signature()))

    async def test_worst_case_fits_the_packet(self):
        sig = ("m" * 40, 100, "9.5.5-vu-gear", 999, 99, 180, True, 99999, 999, 1100, True, True, True,
               100, "a" * 90, "t\u00e4" * 90, 100, "x" * 40, "r" * 40, 100) + (True,) * 8
        fields = lora_link.pet_fields(sig)
        fields.encode("ascii")
        self.assertLessEqual(len(fields), 200)                                   # ESP limit
        self.assertLessEqual(len(f"CP2|PET|AABBCCDDEEFF|{fields},2"), 250)       # radio limit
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


if __name__ == "__main__":
    unittest.main()
