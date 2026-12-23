#!/usr/bin/env python3
"""BRUH Books with a shelf of made-up books, for the docs' pictures.

    python3 tests/manual/books_demo.py /tmp/books-demo [port]

Draws a bedtime picture book, makes a read-aloud video and a PDF of it, writes
a short novel, and starts the real panel on 127.0.0.1 with all of them on the
shelf. Needs what the panel needs: ffmpeg, poppler-utils, Pillow, numpy.
"""
from __future__ import annotations

import math
import os
import random
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[2]
W, H = 1600, 1200

DUSK = ((18, 22, 58), (92, 74, 128), (52, 50, 98), (34, 36, 74), (22, 25, 52))
SNOW = ((40, 66, 104), (168, 190, 214), (122, 150, 184), (188, 208, 226), (226, 236, 244))
MEADOW = ((44, 38, 84), (240, 150, 110), (150, 92, 110), (92, 74, 96), (50, 48, 72))

LANTERN = [
    ("The Fox Who Carried the Moon", None),
    ("One evening the moon slid off the edge of the sky.", 0.72),
    ("It landed in the long grass, no bigger than a lantern.", 0.55),
    ("“You are lost,” said the fox. “So am I. Let us walk.”", 0.42),
    ("They climbed the last hill, and the fox lifted it high.", 0.24),
    ("“Good night,” said the moon. And it was.", 0.12),
]
FIRST_SNOW = [
    ("The Fox and the First Snow", None),
    ("In the morning the whole hill had gone quiet.", 0.60),
    ("“Who painted it?” said the fox. Nobody said.", 0.45),
    ("So the fox walked, and signed it with four small feet.", 0.30),
]
WAY_HOME = [
    ("The Fox Who Knew the Way", None),
    ("“Which way is home?” asked the smallest star.", 0.66),
    ("“Down the hill,” said the fox, “and stop when it is warm.”", 0.48),
    ("And it was warm, so they stopped.", 0.34),
]
BOATS = [
    ("The Boat That Found the Morning", None),
    ("The little boat went out before the sun did.", 1),
    ("“Morning,” it called, “are you there?”", 1),
    ("And over the edge of the sea, it was.", 1),
]
WHALE = [
    ("Whale Counts to Ten", None),
    ("One little boat on the big blue sea.", 1),
    ("Two little boats, and room for three.", 2),
    ("Three little boats, sailing home with me.", 3),
]

NOVEL = """---
title: The Lighthouse Year
author: Made with Claude
---

# The Lighthouse Year

## The Keeper's Coat

It was the last night of the year, and the snow had not stopped. Wren stood at the
bottom of the stairs with her grandfather's coat over her arm and counted the steps
the way he had taught her, out loud, so the tower would know she was coming.

There were a hundred and nine. At sixty the wind found the little window and came in
with a handful of snow. At ninety she could hear the lamp turning, slow and even, like
somebody breathing in the next room.

"You kept it lit," said her grandfather, who was not supposed to be out of bed.

"You kept it lit," said Wren. "I only watched."

## What the Sea Sent Back

In the morning there was a bottle on the shingle, and in the bottle there was a map of
an island that nobody had ever drawn.
"""


def font(size: int, bold: bool = False):
    for name in (("DejaVuSerif-Bold.ttf",) if bold else ()) + ("DejaVuSerif.ttf",):
        for folder in ("/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu"):
            if os.path.exists(f"{folder}/{name}"):
                return ImageFont.truetype(f"{folder}/{name}", size)
    return ImageFont.load_default(size)


def sky(top, bottom) -> Image.Image:
    column = Image.new("RGB", (1, H))
    for y in range(H):
        t = y / H
        column.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    return column.resize((W, H))


def glow(im, x, y, r, colour, spread=3.2):
    light = Image.new("RGB", im.size)
    ImageDraw.Draw(light).ellipse((x - r * spread / 2, y - r * spread / 2,
                                   x + r * spread / 2, y + r * spread / 2), fill=colour)
    light = light.filter(ImageFilter.GaussianBlur(r * 0.8))
    from PIL import ImageChops
    im.paste(ImageChops.screen(im, light))
    ImageDraw.Draw(im).ellipse((x - r, y - r, x + r, y + r), fill=(255, 244, 214))


def hills(d, base, colour, phase, height):
    points = [(x, base - height * math.sin(x / 310 + phase) - height * 0.4 * math.sin(x / 127 + phase * 2))
              for x in range(0, W + 20, 20)]
    d.polygon([(0, H), *points, (W, H)], fill=colour)


def fox(d, x, y, s):
    red, cream, dark = (214, 106, 58), (250, 232, 208), (74, 42, 40)
    d.ellipse((x - 150 * s, y - 60 * s, x + 60 * s, y + 80 * s), fill=red)
    d.pieslice((x - 330 * s, y - 120 * s, x - 90 * s, y + 90 * s), 60, 250, fill=red)
    d.ellipse((x - 330 * s, y - 80 * s, x - 270 * s, y - 10 * s), fill=cream)
    for leg in (-110, -70, 0, 34):
        d.rounded_rectangle((x + leg * s, y + 40 * s, x + (leg + 26) * s, y + 130 * s), 12 * s, fill=dark)
    for ear in (30, 104):
        d.polygon([(x + ear * s, y - 90 * s), (x + (ear + 24) * s, y - 160 * s),
                   (x + (ear + 52) * s, y - 84 * s)], fill=red)
    d.polygon([(x + 16 * s, y - 80 * s), (x + 170 * s, y - 80 * s), (x + 92 * s, y + 40 * s)], fill=red)
    d.polygon([(x + 40 * s, y - 30 * s), (x + 146 * s, y - 30 * s), (x + 92 * s, y + 40 * s)], fill=cream)
    d.ellipse((x + 82 * s, y + 26 * s, x + 104 * s, y + 46 * s), fill=dark)
    for eye in (56, 114):
        d.ellipse((x + eye * s, y - 52 * s, x + (eye + 14) * s, y - 36 * s), fill=dark)


def words(im, text, title):
    d = ImageDraw.Draw(im)
    if title:
        f = font(104, True)
        lines, line = [], ""
        for word in text.split():
            trial = f"{line} {word}".strip()
            if d.textlength(trial, f) > W * 0.62:
                lines.append(line)
                line = word
            else:
                line = trial
        for i, part in enumerate([*lines, line]):
            d.text((W / 2, 150 + i * 128), part, font=f, fill=(255, 246, 224), anchor="mm")
        return
    f = font(56)
    d.rounded_rectangle((150, H - 190, W - 150, H - 70), 34, fill=(255, 250, 238))
    d.text((W / 2, H - 130), text, font=f, fill=(44, 38, 60), anchor="mm")


def lantern(i, text, moon, colours=DUSK):
    top, bottom, far, middle, near = colours
    rng = random.Random(4)
    im = sky(top, bottom)
    d = ImageDraw.Draw(im)
    for _ in range(130):
        x, y, r = rng.randrange(W), rng.randrange(int(H * 0.6)), rng.choice((1, 2, 2, 3))
        d.ellipse((x - r, y - r, x + r, y + r), fill=(238, 232, 255))
    hills(d, 760, far, 0.4 + i * 0.3, 70)
    if moon is None:
        glow(im, W // 2, 640, 120, (120, 100, 60))
    else:
        glow(im, int(W * (0.72 - i * 0.02)), int(H * moon), 88, (120, 100, 60))
    d = ImageDraw.Draw(im)
    hills(d, 900, middle, 1.7 + i * 0.4, 60)
    fox(d, 560 + i * 60, 850 - i * 14, 1.05)
    hills(d, 1040, near, 3.0 + i * 0.2, 34)
    if i % 2:  # a different picture each time, as in a real book: the page finder looks for that
        im = ImageOps.mirror(im)
    words(im, text, moon is None)
    return im


def whale(i, text, boats, swims=True):
    im = sky((150, 214, 236), (236, 246, 240)) if swims else sky((94, 88, 160), (255, 196, 150))
    d = ImageDraw.Draw(im)
    d.ellipse((1180, 110, 1390, 320), fill=(255, 214, 110))
    hills(d, 720, (86, 168, 204), 0.6 + i * 0.5, 26)
    if swims:
        d.pieslice((180, 560, 900, 1120), 180, 360, fill=(44, 96, 148))
        d.polygon([(860, 820), (1040, 690), (1010, 850)], fill=(44, 96, 148))
        d.ellipse((330, 720, 360, 752), fill=(250, 250, 250))
    for boat in range(boats or 1):
        x, y = (1130 + boat * 150, 640 - boat * 26) if swims else (420 + i * 190, 700)
        d.polygon([(x - 66, y), (x + 66, y), (x + 40, y + 46), (x - 40, y + 46)], fill=(196, 74, 60))
        d.polygon([(x, y - 116), (x, y - 12), (x + 62, y - 12)], fill=(255, 255, 255))
    hills(d, 880, (40, 124, 172), 2.2 + i * 0.4, 30)
    words(im, text, boats is None)
    return im


def pdf(pages, path):
    pages[0].save(path, "PDF", resolution=150, save_all=True, append_images=pages[1:])


# The page finder never makes a page shorter than eight seconds.
def video(pages, path, work, seconds=10):
    for i, page in enumerate(pages):
        page.resize((1280, 960)).save(work / f"page{i}.png")
    listing = work / "pages.txt"
    listing.write_text("".join(f"file 'page{i}.png'\nduration {seconds}\n" for i in range(len(pages)))
                       + f"file 'page{len(pages) - 1}.png'\n")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-i", str(listing),
                    "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100", "-af", "volume=0.02",
                    "-shortest", "-r", "24", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(path)], check=True)


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/books-demo")
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8109
    inbox, work = out / "library", out / "work"
    for folder in (inbox, work, out / "data"):
        folder.mkdir(parents=True, exist_ok=True)
    # A name like "Series 2 - Title" is how the app tells a series.
    for number, (pages, colours) in enumerate(((LANTERN, DUSK), (FIRST_SNOW, SNOW), (WAY_HOME, MEADOW)), 1):
        drawn = [lantern(i, *page, colours) for i, page in enumerate(pages)]
        video(drawn, inbox / f"The Lantern Fox {number} - {pages[0][0]}.mp4", work)
    pdf([whale(i, *page) for i, page in enumerate(WHALE)], inbox / "Whale Counts to Ten.pdf")
    pdf([whale(i, *page, swims=False) for i, page in enumerate(BOATS)],
        inbox / "The Boat That Found the Morning.pdf")
    (inbox / "The Lighthouse Year.md").write_text(NOVEL, encoding="utf-8")

    sys.path.insert(0, str(ROOT / "bruh-books" / "panel"))
    from aiohttp import web
    import server
    web.run_app(server.make_app(str(out / "library"), str(out / "data"), False),
                host="127.0.0.1", port=port)


if __name__ == "__main__":
    main()
