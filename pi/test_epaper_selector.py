#!/usr/bin/env python3
import argparse
from PIL import Image, ImageDraw, ImageFont
from epaper_driver_select import EPD, DRIVER_NAME

p = argparse.ArgumentParser()
p.add_argument("--refresh", action="store_true", help="Actually initialize and refresh the panel")
args = p.parse_args()

epd = EPD()
print(f"[OK] selector={DRIVER_NAME} class={type(epd).__module__}.{type(epd).__name__}")
print(f"[OK] geometry={epd.width}x{epd.height}")

if not args.refresh:
    print("[SAFE] Import/constructor test only. Panel was not initialized.")
    raise SystemExit(0)

img = Image.new("1", (250, 122), 255)
d = ImageDraw.Draw(img)
font = ImageFont.load_default()
d.rectangle((0, 0, 249, 121), outline=0)
d.text((10, 10), "COLLARPET E-PAPER TEST", font=font, fill=0)
d.text((10, 32), f"Driver: {DRIVER_NAME}", font=font, fill=0)
d.text((10, 50), "SPI: /dev/spidev3.0", font=font, fill=0)
d.text((10, 72), "If you can read this:", font=font, fill=0)
d.text((10, 88), "display path works.", font=font, fill=0)

buf = epd.getbuffer(img)
try:
    epd.init()
    if hasattr(epd, "displayPartBaseImage"):
        epd.displayPartBaseImage(buf)
    else:
        epd.display(buf)
finally:
    try:
        epd.sleep()
    except Exception:
        pass

print("[OK] refresh completed")
