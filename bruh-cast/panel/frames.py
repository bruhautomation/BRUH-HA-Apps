"""What of a page changed, as pictures small enough for a small screen.

The browser hands over a whole picture of the page whenever it draws. A
screen is sent the first one whole, and after that only the parts that are
different, as JPEGs with the place each belongs. While most of the page is
moving (somebody scrolling) the parts go at half size, a quarter of the work
to decode, and the same places follow sharp once it stops.
"""
from __future__ import annotations

import io

import numpy as np
from PIL import Image

TILE = 16            # changes are found on this grid
QUALITY = 85         # text wants it high, and the pictures are small
MOVING = 0.35        # this much of the page changing at once counts as moving

Rect = tuple[int, int, int, int]     # left, top, right, bottom


def decode(png: bytes) -> np.ndarray:
    with Image.open(io.BytesIO(png)) as img:
        return np.asarray(img.convert("RGB"))


def jpeg(pixels: np.ndarray, half: bool = False) -> bytes:
    img = Image.fromarray(pixels)
    if half:
        img = img.reduce(2)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=QUALITY)
    return out.getvalue()


def fit(picture: bytes, width: int, height: int) -> bytes:
    """A JPEG at another size, quickly."""
    with Image.open(io.BytesIO(picture)) as img:
        out = io.BytesIO()
        img.resize((width, height), Image.Resampling.BILINEAR).save(out, "JPEG", quality=70)
    return out.getvalue()


def _near(a: Rect, b: Rect) -> bool:
    return (a[0] - TILE < b[2] and b[0] < a[2] + TILE
            and a[1] - TILE < b[3] and b[1] < a[3] + TILE)


def _join(a: Rect, b: Rect) -> Rect:
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def merge(rects: list[Rect], new: Rect) -> list[Rect]:
    """`new` joined to every rectangle it touches, and to what that touches."""
    while True:
        close = next((r for r in rects if _near(r, new)), None)
        if close is None:
            return [*rects, new]
        rects = [r for r in rects if r is not close]
        new = _join(close, new)


def changed(old: np.ndarray | None, new: np.ndarray) -> list[Rect]:
    """The parts of `new` that differ, as few rectangles as cover them."""
    height, width = new.shape[:2]
    if old is None or old.shape != new.shape:
        return [(0, 0, width, height)]
    differs = (old != new).any(axis=2)
    rows = np.flatnonzero(differs.any(axis=1))
    if not rows.size:
        return []
    rects: list[Rect] = []
    for top in range(int(rows[0]) // TILE * TILE, int(rows[-1]) + 1, TILE):
        cols = np.flatnonzero(differs[top:top + TILE].any(axis=0))
        if not cols.size:
            continue
        # One rectangle for each run of neighbouring tiles in this row.
        tiles = np.unique(cols // TILE)
        for run in np.split(tiles, np.flatnonzero(np.diff(tiles) > 1) + 1):
            rects = merge(rects, (int(run[0]) * TILE, top,
                                  min((int(run[-1]) + 1) * TILE, width),
                                  min(top + TILE, height)))
    return rects


def area(rects: list[Rect]) -> int:
    return sum((r[2] - r[0]) * (r[3] - r[1]) for r in rects)


def even(rect: Rect, width: int, height: int) -> Rect:
    """Grown to even edges, so a doubled picture lands where it came from."""
    return (rect[0] & ~1, rect[1] & ~1,
            min((rect[2] + 1) & ~1, width), min((rect[3] + 1) & ~1, height))


STRIP = 304          # rows of a picture sent in pieces: whole blocks of a JPEG, so no seam shows


class Differ:
    """One screen's last picture, and what it is still owed sharp."""

    def __init__(self) -> None:
        self.last: np.ndarray | None = None
        self.raw = b""
        self.owed = False        # everything, however little changed
        self.strips = False      # and in pieces, so that nothing waits behind all of it
        self.moved = 0.0         # how much of the page the last picture changed
        self.blurred: list[Rect] = []

    def take(self, png: bytes, width: int = 4096, height: int = 4096) -> list[tuple[bool, int, int, bytes]]:
        """The pictures that bring the screen up to date: (half, x, y, jpeg).
        A zoomed page can come a pixel larger than its screen; that is cut."""
        if png == self.raw:
            self.moved = 0.0
            return []
        self.raw = png
        new = decode(png)[:height, :width]
        whole = self.last is None or self.last.shape != new.shape
        whole, self.owed = whole or self.owed, False
        rects = changed(self.last, new) if not whole else \
            [(0, y, new.shape[1], min(y + STRIP, new.shape[0])) for y in range(0, new.shape[0], STRIP)] \
            if self.strips else [(0, 0, new.shape[1], new.shape[0])]
        self.strips = False
        self.last = new
        height, width = new.shape[:2]
        self.moved = area(rects) / (width * height)
        if whole:
            self.blurred = []
        elif area(rects) > MOVING * width * height:
            rects = [even(r, width, height) for r in rects]
            for r in rects:
                self.blurred = merge(self.blurred, r)
            return [(True, r[0], r[1], jpeg(new[r[1]:r[3], r[0]:r[2]], half=True)) for r in rects]
        return self._sharp(rects)

    def whole(self, strips: bool = False) -> None:
        """The screen was shown something else since: all of it is owed."""
        self.raw, self.owed, self.strips, self.blurred = b"", True, strips, []

    def sharpen(self) -> list[tuple[bool, int, int, bytes]]:
        rects, self.blurred = self.blurred, []
        return self._sharp(rects) if self.last is not None else []

    def _sharp(self, rects: list[Rect]) -> list[tuple[bool, int, int, bytes]]:
        return [(False, r[0], r[1], jpeg(self.last[r[1]:r[3], r[0]:r[2]])) for r in rects]
