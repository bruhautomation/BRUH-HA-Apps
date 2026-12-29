"""Pictures from a home's cameras, for a screen that shows one.

A screen says which of its layout's cameras it is looking at and how large.
Home Assistant is asked for a picture at a time, it is cut to size here, and
the next one is asked for when the screen has drawn the last. A picture is
kept nowhere, and nobody looking means none is asked for."""
from __future__ import annotations

import asyncio
import io
import logging
import time

import aiohttp
from PIL import Image, ImageOps

_LOG = logging.getLogger("cast.cameras")

LARGE_S, SMALL_S = 0.35, 10.0       # the least time between two pictures of one
MOST_BYTES = 12 << 20
Image.MAX_IMAGE_PIXELS = 40_000_000


def fitted(raw: bytes, size: tuple[int, int], quality: int) -> bytes:
    with Image.open(io.BytesIO(raw)) as picture:
        picture.draft("RGB", size)              # a large JPEG is read at a fraction of the work
        out = io.BytesIO()
        ImageOps.fit(picture.convert("RGB"), size, Image.Resampling.BILINEAR).save(out, "JPEG", quality=quality)
    return out.getvalue()


class Watch:
    """What one screen looks at."""

    def __init__(self, house, send) -> None:
        self.house, self._send = house, send        # send(bytes)
        self._want: dict[str, tuple[int, int, bool]] = {}
        self._sent: dict[str, float] = {}
        self._waits = 0.0                           # since when the screen draws the last large one
        self._nudge = asyncio.Event()
        self._task: asyncio.Task | None = None

    def look(self, asked, allowed: set[str]) -> None:
        """asked is {"camera.x": [w, h, 0], "camera.x+": [w, h, 1]}: + is the large one."""
        want = {}
        for name, row in list(asked.items())[:12] if isinstance(asked, dict) else []:
            if str(name).removesuffix("+") not in allowed or not isinstance(row, list) or len(row) != 3:
                continue
            if all(isinstance(v, int) and not isinstance(v, bool) for v in row) and 16 <= row[0] <= 1920 and 16 <= row[1] <= 1200:
                want[name] = (row[0], row[1], name.endswith("+"))
        for name in want.keys() - self._want.keys():
            self._sent.pop(name, None)
        self._want, self._waits = want, 0.0
        self._nudge.set()
        if want and (self._task is None or self._task.done()):
            self._task = asyncio.create_task(self._run())

    def got(self) -> None:
        self._waits = 0.0
        self._nudge.set()

    def close(self) -> None:
        self._want = {}
        if self._task:
            self._task.cancel()

    async def _run(self) -> None:
        large = asyncio.create_task(self._each(True))
        try:
            await self._each(False)
        finally:
            large.cancel()

    async def _each(self, large: bool) -> None:
        """The large one by itself, so that it never waits for the small ones."""
        while self._want:
            self._nudge.clear()
            now = time.monotonic()
            gap = LARGE_S if large else SMALL_S
            due = {n: self._sent.get(n, float("-inf")) + gap for n, row in self._want.items() if row[2] is large}
            name = min(due, key=due.get, default="")
            wait = max(due[name] - now, 0) if name else 60
            if large and self._waits:
                wait = max(wait, self._waits + 5 - now)
            if wait > 0:
                try:
                    await asyncio.wait_for(self._nudge.wait(), wait)
                except asyncio.TimeoutError:
                    pass
                continue
            row = self._want[name]
            self._sent[name] = now
            body = await self._picture(name.removesuffix("+"), row)
            if body and self._want.get(name) == row:
                if large:
                    self._waits = time.monotonic()
                try:
                    await self._send(bytes([len(name)]) + name.encode() + body)
                except (ConnectionError, RuntimeError):
                    return
            elif large and not body:
                await asyncio.sleep(2)          # it does not answer: not too often

    async def _picture(self, entity: str, row: tuple[int, int, bool]) -> bytes:
        try:
            async with self.house.session.get(
                    f"{self.house.url}/api/camera_proxy/{entity}", params={"width": row[0], "height": row[1]}, ssl=False,
                    headers={"Authorization": f"Bearer {self.house.token}"}, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                if resp.status != 200:
                    return b""
                if (resp.content_length or 0) > MOST_BYTES:
                    return b""
                raw = await resp.read()
            return await asyncio.to_thread(fitted, raw, row[:2], 74 if row[2] else 65)
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError, SyntaxError) as err:
            _LOG.info("No picture from %s: %s", entity, type(err).__name__)
            return b""
