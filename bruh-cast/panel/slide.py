"""A page the screen moves itself.

Sent as pictures, every step of a scroll goes to this machine and back before
it is seen, and a slow screen cannot unpack them sharp as fast as a finger
moves. A device that says `slide` in its hello moves the picture it has: it
asks what is under a finger (`offer`), says where the page is while it moves
it (`slide`) and when it rests (`slid`), and is sent the rows ahead of it.
The page here goes in front of the finger to draw them, so nobody may be
shown it until it is put where the screen is (`done`).

Rows are counted in the screen's pixels from the top of what scrolls.
"""
from __future__ import annotations

import asyncio
import base64
import json
import struct
import time

SLIDE, ROWS, SLID = 7, 8, 9
KEEP = 3             # screenfuls of rows a device keeps; it counts as `kept` does
AHEAD = 0.9          # of a screenful, on the side it is going
BEHIND = 0.35        # and on the other
STEP = 0.35          # of a screenful at a time: more takes longer to come, less costs more each
QUALITY = 80
AGAIN_S = 0.3        # a finger back on the page this soon goes on with the slide
FRESH_S = 3          # rows kept longer than this are sent again once a finger has the page


def grain(zoom: float) -> int:
    """The fewest of the page's pixels that are whole pixels on the screen; 0
    where there are none to speak of, and rows would not line up."""
    for n in range(1, 21):
        if abs(zoom * n - round(zoom * n)) < 1e-6:
            return n
    return 0


class Slide:
    def __init__(self, number: int, found: dict, zoom: float, width: int, height: int) -> None:
        self.id, self.zoom, self.grain = number, zoom, grain(zoom)
        left, top = self._up(max(found["x"], 0)), self._up(max(found["y"], 0))
        right = self._down(min(found["x"] + found["w"], width / zoom))
        bottom = self._down(min(found["y"] + found["h"], height / zoom))
        self.left, self.top, self.wide, self.high = left, top, right - left, bottom - top
        self.rows = round(self.high * zoom)              # in one screenful
        self.max = int(found["max"] * zoom)
        self.at = min(max(round(found["at"] * zoom), 0), self.max)      # where the screen is
        self.page = found["at"] * zoom                   # and the page here
        self.still = found["still"]
        self.lo, self.hi = self.at, self.at + self.rows
        self.clean = not self.still                      # nothing on top of the rows that are there
        self.began = self.at
        self.way = 1
        self.live = False            # a finger or a flick has it
        self.rested = False
        self.moves = 0
        self.stop = False            # a finger came while rows were got ready
        self.ready_at = 0.0
        self.news = asyncio.Event()
        self.landed = asyncio.Event()
        self.landed.set()

    @property
    def good(self) -> bool:
        return bool(self.grain) and self.max > 0 and self.wide > 40 and self.high > 80

    def _up(self, n: float) -> int:
        return int(-(-n // self.grain) * self.grain) if self.grain else 0

    def _down(self, n: float) -> int:
        return int(n // self.grain * self.grain) if self.grain else 0

    def same(self, other: "Slide") -> bool:
        """Whether this is the same page in the same place, wherever it is
        scrolled to. It then keeps its number: a finger may have taken the
        screen's a moment before the screen hears of a new one."""
        return all(getattr(self, name) == getattr(other, name)
                   for name in ("zoom", "left", "top", "wide", "high", "max"))

    def offer(self, ahead: bool = False) -> bytes:
        z = self.zoom
        still = [[int(x * z), int(y * z), -int(-w * z // 1) + 1, -int(-h * z // 1) + 1] for x, y, w, h in self.still]
        return json.dumps({"id": self.id, "x": round(self.left * z), "y": round(self.top * z),
                           "w": round(self.wide * z), "h": self.rows, "pos": self.at, "max": self.max,
                           "still": still[:64], "ahead": ahead}).encode()

    def moved(self, at: int, rests: bool) -> None:
        at = min(max(at, 0), self.max)
        if at != self.at:
            self.way = 1 if at > self.at else -1
        if not self.live and time.monotonic() - self.ready_at > FRESH_S:
            # The screen starts with the rows it has, and gets new ones over them.
            self.lo, self.hi = self.at, self.at + self.rows
        self.at, self.rested, self.live = at, rests, True
        self.moves += 1
        self.landed.clear()
        self.news.set()

    def next(self, still: bool = False) -> tuple[int, int, int] | None:
        """Where the page goes and the rows to take there; None when the
        screen has what it needs. A page that is still wants as much on both
        sides, and no more: a strip too many on one side pushes out the other."""
        rows, end = self.rows, self.max + self.rows
        short = max(self.lo - self.at, self.at + rows - self.hi, 0)
        # Always on from the rows it has: the screen takes no others. Bigger steps for one left behind.
        step = min(max(int(rows * STEP), short), rows)
        sides = [(self.way, AHEAD), (-self.way, AHEAD if still else BEHIND)]
        # Rows it is short of now come before rows it may want.
        if self.lo > self.at or self.hi < self.at + rows:
            sides.insert(0, (1 if self.hi < self.at + rows else -1, 0))
        for way, room in sides:
            if way > 0:
                want = min(self.at + rows + int(rows * room), end)
                if self.hi < want:
                    to = min(self.hi + step, want if still else end)
                    return max(to - rows, 0), self.hi, to
            else:
                want = max(self.at - int(rows * room), 0)
                if self.lo > want:
                    start = max(self.lo - step, want if still else 0)
                    return min(start, self.max), start, self.lo
        return None

    def tidy(self, wanted):
        """The rows a screen began with had something over them, so it is sent
        those too: after the first ones ahead, and while it still has them."""
        if self.clean or (wanted is not None and self.hi - self.lo <= self.rows):
            return wanted
        self.clean = True
        first, last = self.began, self.began + self.rows
        return (first, first, last) if self.lo <= first and last <= self.hi else wanted

    def kept(self, start: int, to: int) -> None:
        room, lo, hi = self.rows * KEEP, min(self.lo, start), max(self.hi, to)
        if hi - lo > room:
            if to > self.hi:
                lo = hi - room
            else:
                hi = lo + room
        self.lo, self.hi = lo, hi

    async def take(self, tab, page: int, start: int, to: int) -> tuple[int, bytes] | None:
        """The page's rows from `start` to `to`, drawn with the page at `page`."""
        z = self.zoom
        put = await tab.evaluate(f"castSlideTo({page / z!r})")
        if not isinstance(put, list):
            return None
        real, over, down = put
        self.page = real * z
        here = round(self.page)
        # From rows to the page's own pixels, outwards to ones that are whole on both.
        first = max(self._down((start - here) / z), 0)
        last = min(self._up((to - here) / z), self.high)
        if last <= first:
            return None
        shot = await tab.shot({
            "format": "jpeg", "quality": QUALITY, "optimizeForSpeed": True, "captureBeyondViewport": False,
            # A clip is counted from the corner of the document, not of what is seen of it.
            "clip": {"x": over + self.left, "y": down + self.top + first, "width": self.wide, "height": last - first, "scale": 1}})
        return here + round(first * z), here + round(last * z), base64.b64decode(shot["data"])

    async def _bring(self, tab, send, wanted) -> None:
        got = await self.take(tab, *wanted)
        if got is None:
            await asyncio.sleep(0.02)
            return
        start, to, picture = got
        await send(ROWS, struct.pack(">Ii", self.id, start) + picture)
        self.kept(start, to)

    async def done(self, tab) -> None:
        moves = self.moves
        await tab.evaluate(f"castSlideDone({self.at / self.zoom!r})")
        self.stop = False
        if self.moves != moves:
            return                  # a finger took it meanwhile
        self.live = False
        self.ready_at = time.monotonic()
        self.landed.set()

    async def again(self) -> bool:
        """Whether a finger has the page again, given a moment to: painting it
        afresh is in the way of one that scrolls on."""
        self.news.clear()
        if not self.live:
            try:
                await asyncio.wait_for(self.news.wait(), AGAIN_S)
            except asyncio.TimeoutError:
                pass
        return self.live

    async def prepare(self, tab, send) -> bool:
        """The rows around a page nobody is moving, for the finger that comes
        next. False when one came before they were all there."""
        self.landed.clear()
        try:
            while not self.stop and not self.live:
                wanted = self.next(still=True)
                wanted = self.tidy(wanted)
                if wanted is None:
                    break
                await self._bring(tab, send, wanted)
        except asyncio.CancelledError:
            self.drop(tab)
            raise
        stopped = self.stop
        if not self.live:                # else `carry` goes on from here
            await self.done(tab)
        return not stopped

    def drop(self, tab) -> None:
        """Nobody is looking any more: the page gets back what was hidden."""
        tab.chrome.soon("Runtime.evaluate", {"expression": "castSlideDone(null)"}, tab.session)

    async def carry(self, tab, send) -> None:
        """Keeps rows coming until the screen's page rests, and puts the page
        here where it rests."""
        while True:
            self.news.clear()
            wanted = self.next()
            wanted = self.tidy(wanted)
            if self.rested:
                break
            if wanted is None:
                try:
                    await asyncio.wait_for(self.news.wait(), 20)
                except asyncio.TimeoutError:
                    break                         # the finger was never lifted, or its end was lost
                continue
            await self._bring(tab, send, wanted)
        await self.done(tab)
