#!/usr/bin/env python3
"""Animation of the parametric wolf for the documentation.

Usage: python tools/make_wolf_gif.py docs/images/collarpet-wolf-faces.gif
"""
import sys
from dataclasses import fields, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pi"))
from PIL import Image
from wolf_face import FACES, SIZE, render

STORY = ["idle", "listening", "curious", "startled", "suspicious", "annoyed", "petted", "content",
         "happy", "foxfound", "in love", "smug", "wink", "hearing music", "singing", "confused",
         "overwhelmed", "sleepy", "sleep"]
STEPS = 4


def between(a, b, t):
    """Numbers glide, everything else changes half way."""
    values = {}
    for f in fields(a):
        x, y = getattr(a, f.name), getattr(b, f.name)
        values[f.name] = x + (y - x) * t if isinstance(x, float) or isinstance(y, float) else (x if t < 0.5 else y)
    return replace(a, **values)


def main(target):
    frames, times = [], []
    for name, following in zip(STORY, STORY[1:] + STORY[:1]):
        for step in range(STEPS):
            image = render(between(FACES[name], FACES[following], step / STEPS))
            frames.append(image.convert("L").resize((SIZE[0] * 3, SIZE[1] * 3), Image.Resampling.NEAREST).convert("P"))
            times.append(1100 if step == 0 else 90)
    frames[0].save(target, save_all=True, append_images=frames[1:], duration=times, loop=0, optimize=True)


if __name__ == "__main__":
    main(sys.argv[1])
