#!/usr/bin/env python3
"""Creates one private LoRa key for the collar and all remotes.

Usage: python tools/make_lora_key.py
Then flash the collar and every remote again. The key files are ignored by git.
"""
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = [ROOT / "esp32/collarpet_esp32/collarpet_secrets.h",
         ROOT / "remote/collarpet_remote/collarpet_secrets.h"]

existing = [f for f in FILES if f.exists()]
if existing:
    sys.exit("A key already exists. Delete these files first if you really want a new one:\n  "
             + "\n  ".join(map(str, existing)))

text = ("// Private LoRa key. Do not commit or share.\n#pragma once\n"
        f'#define COLLARPET_LORA_KEY "{secrets.token_hex(32)}"\n')
for f in FILES:
    f.write_text(text, encoding="ascii")
    print(f"written: {f.relative_to(ROOT)}")
print("Now flash the collar and every remote.")
