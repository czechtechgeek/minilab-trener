#!/usr/bin/env python3
"""Generate the add-on icons (icon.png 128, logo.png 512).

A flat brand colour with a simple piano glyph drawn as vector shapes - no font
dependency, so it renders identically everywhere.
"""
import os

from PIL import Image, ImageDraw

OUT = os.path.join(os.path.dirname(__file__), "..", "addon")
BG = (32, 41, 78)        # deep indigo
ACCENT = (255, 199, 89)  # warm amber
WHITE = (245, 246, 250)


def draw_piano(size):
    img = Image.new("RGB", (size, size), BG)
    d = ImageDraw.Draw(img)

    # Piano body: a rounded white slab in the middle.
    m = size * 0.14
    top = size * 0.28
    bottom = size * 0.72
    d.rounded_rectangle([m, top, size - m, bottom], radius=size * 0.05, fill=WHITE)

    # Black keys: a pair and a triple, like a real keyboard segment.
    kw = (size - 2 * m) / 8.0
    for i, x in enumerate([1, 2, 4, 5, 6]):
        left = m + kw * (x + 0.62)
        d.rectangle(
            [left, top, left + kw * 0.76, top + (bottom - top) * 0.62],
            fill=BG,
        )
        del i

    # Amber "playing" dot on one key, so the icon reads as "trainer", not "piano shop".
    cx = m + kw * 3.5
    cy = bottom - (bottom - top) * 0.24
    r = (bottom - top) * 0.13
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=ACCENT)

    return img


def main():
    for name, size in (("icon.png", 128), ("logo.png", 512)):
        img = draw_piano(size)
        path = os.path.join(OUT, name)
        img.save(path, "PNG", optimize=True)
        print(f"{path}  {os.path.getsize(path)} B")


if __name__ == "__main__":
    main()
