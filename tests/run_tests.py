#!/usr/bin/env python3
"""All tests that need no collar hardware. Usage: python tests/run_tests.py"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
failed = []


def step(name, ok):
    print(f"[{'OK' if ok else 'FAIL'}] {name}")
    if not ok:
        failed.append(name)


copies = [ROOT / "esp32/collarpet_esp32/collarpet_lora.h", ROOT / "remote/collarpet_remote/collarpet_lora.h"]
step("both copies of collarpet_lora.h are identical",
     copies[0].read_text(encoding="utf-8") == copies[1].read_text(encoding="utf-8"))

compiler = shutil.which("g++") or shutil.which("clang++")
if compiler:
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "protocol.exe"
        built = subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-static",
                                str(ROOT / "tests/test_lora_protocol.cpp"), "-o", str(exe)]).returncode == 0
        step("LoRa protocol", built and subprocess.run([str(exe)]).returncode == 0)
        exe = Path(tmp) / "pat.exe"
        built = subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-static",
                                str(ROOT / "tests/test_pat.cpp"), "-o", str(exe)]).returncode == 0
        step("Pats", built and subprocess.run([str(exe)]).returncode == 0)
else:
    step("LoRa protocol (no C++ compiler found)", False)

# Independent of each other, so they run at the same time.
suites = {"Pi runtime": "test_pi_lora.py", "Pi song library": "test_pi_songdb.py", "Pi signs of life": "test_pi_life.py",
          "Pi e-paper": "test_pi_epaper.py", "Pi Luma": "test_pi_luma.py", "Print Pet friend": "test_pi_friend.py",
          "Pi howls": "test_pi_howl.py"}
running = {name: subprocess.Popen([sys.executable, str(ROOT / "tests" / file)], stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) for name, file in suites.items()}
for name, process in running.items():
    output = process.communicate()[0]
    sys.stdout.buffer.write(output)
    sys.stdout.flush()
    step(name, process.returncode == 0)
sys.exit(bool(failed))
