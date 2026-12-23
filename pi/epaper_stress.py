"""Stress test of the e-paper: another picture every second, never a full refresh.

Start it while collarpet.py is running, without root:
    echo 300 > ~/collarpet/state/epaper_stress      (seconds)
or say "Luma, display test". Afterwards a half white, half black picture stays for a minute,
because old pictures are easiest to see there. The panel is not cleaned for 15 minutes.
"""
import random
import time

from PIL import Image, ImageChops, ImageDraw

import wolf_face

W, H = 250, 122
WORDS = "AWOO fox 40C3 ghosting? wag wag pixel collar WOLF hello test sniff badge LoRa moon bork".split()


def picture(n, font, left=0):
    """Picture number n. Always the same one for the same number."""
    rng = random.Random(n)
    image = Image.new("1", (W, H), 255)
    draw = ImageDraw.Draw(image)
    kind = n % 10
    if kind in (0, 3, 6):                       # faces and large words
        name = list(wolf_face.FACES)[(n // 3) % len(wolf_face.FACES)]
        image.paste(wolf_face.render(wolf_face.FACES[name]), (4 if kind else 144, 19))
        draw.text((116 if kind else 6, 30), rng.choice(WORDS), font=font(26), fill=0)
        draw.text((116 if kind else 6, 70), name, font=font(15), fill=0)
    elif kind == 1:                             # small text everywhere
        for y in range(2, H, 13):
            draw.text((3, y), " ".join(rng.choices(WORDS, k=7)), font=font(10), fill=0)
    elif kind == 2:                             # chess board
        size = rng.choice((4, 8, 16, 30))
        for y in range(0, H, size):
            for x in range(y // size % 2 * size, W, 2 * size):
                draw.rectangle((x, y, x + size - 1, y + size - 1), fill=0)
    elif kind == 4:                             # huge number
        draw.text((20, 0), str(n), font=font(95), fill=0)
    elif kind == 5:                             # everything black
        draw.rectangle((0, 0, W, H), fill=0)
    elif kind == 7:                             # stripes
        for x in range(0, W + H, 12):
            draw.line((x, 0, x - H, H), fill=0, width=5)
    elif kind == 8:                             # circles
        for _ in range(14):
            x, y, r = rng.randrange(W), rng.randrange(H), rng.randrange(5, 40)
            draw.ellipse((x - r, y - r, x + r, y + r), fill=rng.choice((0, 1)), outline=0)
    else:                                       # everything white
        draw.text((90, 50), "white", font=font(15), fill=0)
    if n % 4 == 1:
        image = ImageChops.invert(image.convert("L")).convert("1")
        draw = ImageDraw.Draw(image)
    draw.rectangle((0, 108, 96, H), fill=255)
    draw.text((2, 109), f"{n}   {int(left)} s left", font=font(10), fill=0)
    return image


def check_picture(count, seconds, full, font):
    image = Image.new("1", (W, H), 255)
    draw = ImageDraw.Draw(image)
    draw.rectangle((W // 2, 0, W, H), fill=0)
    draw.text((4, 3), f"{count} pictures", font=font(13), fill=0)
    draw.text((4, 104), f"in {seconds:.0f} s", font=font(13), fill=0)
    draw.text((W // 2 + 6, 3), f"{full} full refreshes", font=font(12), fill=255)
    draw.text((W // 2 + 6, 104), "any ghosts?", font=font(12), fill=255)
    return image


def run(panel, seconds, font, stopped=lambda: False, interval=1.0, hold=60.0, clock=time.monotonic, sleep=time.sleep):
    """Returns what happened. Blocks; collarpet.py runs it in a thread."""
    start = clock()
    count = full = 0
    slowest = 0.0
    before = panel.changed_pixels
    while not stopped() and clock() - start < seconds:
        begin = clock()
        kind = panel.show(picture(count, font, seconds - (begin - start)), begin)
        slowest = max(slowest, clock() - begin)
        full += kind == "full"
        count += 1
        sleep(max(0.0, interval - (clock() - begin)))
    took = clock() - start
    pixels = panel.changed_pixels - before
    if not stopped():
        final = check_picture(count, took, full, font)
        full += panel.show(final, clock()) == "full"
        sleep(1.0)
        panel.settle()
        until = clock() + hold
        while clock() < until and not stopped():
            sleep(0.25)
    panel.last_clean = clock()                  # leave everything as it is, so that it can be judged
    return {"pictures": count, "seconds": round(took, 1), "full_refreshes": full,
            "slowest_refresh": round(slowest, 2), "changed_pixels": pixels, "aborted": bool(stopped())}
