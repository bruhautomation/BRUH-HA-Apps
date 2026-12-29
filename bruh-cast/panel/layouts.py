"""The layout files: where they are, the ones before them, and pictures.

`/config/bruh_cast/<area>.yaml` is a room's layout (layout.py says what is in
one). Anybody who can edit Home Assistant's files can write it, and a screen
shows it a second later. What it was before each change made here is kept in
`/data/layouts`, so a change can be taken back.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import time

import aiohttp

import store
from house import House, HouseError
from layout import Layout, LayoutError, read, standard, written
from rooms import Rooms

_LOG = logging.getLogger("cast.layouts")

KEPT = 30                   # versions of each room's
MOST_SENT = 200 * 1024      # a screen takes a little more in one message
HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.environ.get("CAST_LAYOUTS", "/config/bruh_cast")
DRAW = os.path.join(os.environ.get("CAST_CONTROLS", os.path.join(HERE, "..", "controls", "dist")), "drawroom")
AREA = re.compile(r"^[a-z0-9_]{1,100}$")


class Layouts:
    def __init__(self, house: House, rooms: Rooms, line, data: str) -> None:
        self.house, self.rooms, self.line = house, rooms, line
        self._kept = os.path.join(data, "layouts")
        self._icons_path = os.path.join(data, "icons.json")
        self.icons: dict[str, str] = store.read_json(self._icons_path, {})
        self._files: dict[str, tuple] = {}              # area -> when it was written and its size, its text
        self._made: dict[str, tuple[tuple, Layout]] = {}
        self.problems: dict[str, str] = {}
        self._drawing = asyncio.Semaphore(1)
        self._asking = asyncio.Lock()

    def path(self, area: str) -> str:
        if not AREA.match(area):
            raise HouseError("This room's name cannot be a file's.")
        return os.path.join(FOLDER, f"{area}.yaml")

    # ------------------------------------------------------------- the file

    def look(self, area: str) -> bool:
        """Whether the file is another one than it was."""
        try:
            at = os.stat(self.path(area))
            mark = (at.st_mtime_ns, at.st_size)
        except (OSError, HouseError):
            mark = None
        if area in self._files and self._files[area][0] == mark:
            return False
        text = ""
        if mark:
            try:
                with open(self.path(area), encoding="utf-8") as fh:
                    text = fh.read(256 * 1024)
            except (OSError, UnicodeDecodeError) as err:
                text = ""
                _LOG.warning("%s could not be read: %s", self.path(area), err)
        if area in self._files and self._files[area][1] != text:       # written elsewhere: that can be undone too
            self._keep(area, self._files[area][1])
        self._files[area] = (mark, text)
        return True

    def own(self, area: str) -> str:
        """The room's file, or nothing where nobody made one."""
        self.look(area)
        return self._files[area][1]

    def text(self, area: str) -> str:
        """The room's layout as a file, whether or not there is one."""
        return self.own(area) or (
            f"# {self.rooms.plan(area)['name']}: the standard layout. A page is 1280 wide and 800 high, on every screen.\n"
            + written(standard(self.rooms, area)))

    def _versions(self, area: str) -> list[str]:
        folder = os.path.join(self._kept, area)
        try:
            return [os.path.join(folder, n) for n in sorted(os.listdir(folder)) if n.endswith(".yaml")]
        except OSError:
            return []

    def _keep(self, area: str, text: str) -> None:
        store.write_text(os.path.join(self._kept, area, f"{time.time_ns():020d}.yaml"), text)
        for path in self._versions(area)[:-KEPT]:
            os.unlink(path)

    def undoes(self, area: str) -> int:
        return len(self._versions(area))

    def _put(self, area: str, text: str) -> None:
        if text:
            store.write_text(self.path(area), text, 0o644)
        else:
            try:
                os.unlink(self.path(area))
            except FileNotFoundError:
                pass
        self._files.pop(area, None)
        self._made.pop(area, None)

    async def save(self, area: str, text: str) -> None:
        """A new layout, or none for the standard one. The one there is now, whoever wrote it, is kept."""
        if text:
            await self.tried(area, text)
        old = self.own(area)
        if old == text:
            return
        self._keep(area, old)
        self._put(area, text)

    def undo(self, area: str) -> None:
        versions = self._versions(area)
        if not versions:
            raise HouseError("There is nothing to undo in this room.")
        with open(versions[-1], encoding="utf-8") as fh:
            text = fh.read()
        self._put(area, text)
        os.unlink(versions[-1])

    # ------------------------------------------------------------ made of it

    def make(self, area: str, text: str, theme: str, part: str, forgive: bool) -> Layout:
        data = read(text) if text else standard(self.rooms, area, part)
        now = self.rooms.now(self.rooms.plan(area), part)
        return Layout(self.rooms, area, data, theme, now, self.icons, forgive)

    def of(self, area: str, theme: str, part: str) -> Layout:
        """What a room's screens draw now. A file that cannot be read is said to be wrong, and the
        standard layout is there meanwhile: a screen is never left with nothing."""
        text = self.own(area)
        key = (self._files[area][0], self.rooms.turn, theme, part, len(self.icons))
        if area in self._made and self._made[area][0] == key:
            return self._made[area][1]
        problem = ""
        try:
            made = self.make(area, text, theme, part, True)
            problem = made.problems[0] if made.problems else ""
        except LayoutError as err:
            problem = str(err)
            made = self.make(area, "", theme, part, True)
        if problem and self.problems.get(area) != problem:
            _LOG.warning("The layout of %s: %s", area, problem)
        self.problems[area] = problem
        self._made[area] = (key, made)
        return made

    async def tried(self, area: str, text: str, theme: str = "day", part: str = "evening") -> Layout:
        """A layout that is not saved yet, or a sentence that says what is wrong with it."""
        made = self.make(area, text, theme, part, False)
        if made.wants:
            await self.find(made.wants)
            made = self.make(area, text, theme, part, False)
        if len(json.dumps(made.room)) > MOST_SENT:
            raise LayoutError("The layout is too large to send to a screen. Use fewer or shorter paths.")
        return made

    # ---------------------------------------------------------------- icons

    async def find(self, names: set[str]) -> None:
        """Icons, from Home Assistant, which serves every Material Design icon in some fifty files."""
        async with self._asking:
            names = {n for n in names if n not in self.icons}
            if not names:
                return
            base = f"{self.house.url}/static/mdi/"
            limit = aiohttp.ClientTimeout(total=15)
            try:
                async with self.house.session.get(base + "iconMetadata.json", ssl=False, timeout=limit) as resp:
                    parts = (await resp.json(content_type=None))["parts"]
                found: dict[str, str] = {}
                files: dict[str, set[str]] = {}
                for name in names:
                    plain, file = name.removeprefix("mdi:"), ""
                    for row in parts:
                        if row.get("start") and plain < row["start"]:
                            break
                        file = row["file"]
                    files.setdefault(file, set()).add(plain)
                for file, wanted in files.items():
                    async with self.house.session.get(f"{base}{file}.json", ssl=False, timeout=limit) as resp:
                        rows = await resp.json(content_type=None)
                    for plain in wanted:
                        found[f"mdi:{plain}"] = str(rows.get(plain) or "")
            except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, TypeError, ValueError) as err:
                raise HouseError("Home Assistant did not send its icons. Try again in a moment.") from err
            self.icons |= found
            store.write_json(self._icons_path, {k: v for k, v in self.icons.items() if v})

    # ------------------------------------------------------------- pictures

    async def picture(self, area: str, made: Layout, page: int = 1, size: tuple[int, int] = (1280, 800),
                      at: dict | None = None, charts: dict | None = None) -> bytes:
        """A PNG of a page, drawn by the same code as on a screen, with things as they are now."""
        if not 1 <= page <= len(made.room["pages"]):
            raise HouseError(f"There is no page {page}. There are {len(made.room['pages'])}.")
        now = {**self.rooms.things, **self.line.states}
        work = json.dumps({"w": size[0], "h": size[1], "page": page, **(at or {}), "charts": charts or {}, "room": made.room,
                           "states": made.states(now)}).encode()
        async with self._drawing:
            try:
                draw = await asyncio.create_subprocess_exec(
                    DRAW, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE, env={})
            except OSError as err:
                raise HouseError("This BRUH Cast cannot draw a picture of a layout.") from err
            try:
                out, wrong = await asyncio.wait_for(draw.communicate(work), 20)
            except asyncio.TimeoutError:
                draw.kill()
                raise HouseError("The picture took too long to draw.") from None
        if draw.returncode:
            _LOG.warning("No picture: %s", wrong.decode(errors="replace")[:300])
            raise HouseError("The picture could not be drawn.")
        return out


def encoded(png: bytes) -> str:
    return base64.b64encode(png).decode()
