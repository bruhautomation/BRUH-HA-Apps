"""A page as one screen sees it: opened, kept where it belongs, touched and
typed into, and drawn as pictures.

Two kinds. A `house` view is Home Assistant, signed in as the app's own user
and kept on the panels a screen may show. A `web` view is an address an
administrator listed, in a browser context with none of that sign-in, kept
on its own site.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import struct
import time
from urllib.parse import urlsplit

import chrome as chrome_mod
from chrome import ChromeError
from frames import Differ, fit
from slide import SLID, SLIDE, Slide

_LOG = logging.getLogger("cast.view")

BUSY = 0.04          # between frames of a page that is changing
IDLE = 1.0           # and of one that redraws without changing
CALM = 0.5           # and of one nobody is touching, where only something small moves
SMALL = 0.03         # that much of the page: a pulsing dot, and not a camera
LEFT_S = 4           # nobody is touching it once this long has passed
READY_S = 0.7        # a page still for this long has the rows around it sent ahead (slide.py)
SET_OFF = 24         # of the page's pixels a finger goes before the page is sure which way
SETTLE = 0.25        # after the last blurred frame, the sharp one
GLIDE_S = 0.12       # no new picture for this long, and a scroll is over
GLIDE_QUALITY = 70   # of the pictures a scroll is shown in
KEEPS_UP = 0.05      # a screen that takes longer than this for a full-size one gets them at half
AGAIN_S = 60         # and is tried with full-size ones again after this long
TOUCH_S = 10         # a page that takes no touch for this long is stuck
FIELD_KINDS = ("text", "search", "email", "url", "tel", "password", "number", "textarea")
KEYS = {"Backspace": 8, "Enter": 13, "Tab": 9, "Escape": 27, "Delete": 46,
        "ArrowLeft": 37, "ArrowUp": 38, "ArrowRight": 39, "ArrowDown": 40}
PLAIN_PATH = re.compile(r"^/[A-Za-z0-9_/-]*$")

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "page.js"), encoding="utf-8") as _fh:
    PAGE_JS = _fh.read()

BLUR = """(() => { let a = document.activeElement;
while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
if (a && a.blur) a.blur(); })()"""


def origin(url: str) -> str:
    """The way a browser writes it: lower case, and no port that goes without saying."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    host = f"[{host}]" if ":" in host else host
    port = parts.port
    if port in (None, {"http": 80, "https": 443}.get(parts.scheme)):
        return f"{parts.scheme}://{host}"
    return f"{parts.scheme}://{host}:{port}"


def first_part(path: str) -> str:
    """The panel a path belongs to; "" for one that is not plain. Nothing a
    browser might read as another path than the one checked here."""
    if not PLAIN_PATH.match(path) or "//" in path:
        return ""
    return path.strip("/").split("/")[0]


def field_said(payload: str) -> dict | None:
    """What the page said about a text field, held to what page.js sends:
    any script on the page could have said it."""
    try:
        said = json.loads(payload) if len(payload) < 4000 else None
    except ValueError:
        return None
    if not isinstance(said, dict):
        return None
    if said.get("up") is not True:
        return {"up": False}
    kind = said.get("kind") if said.get("kind") in FIELD_KINDS else "text"
    return {"up": True, "kind": kind,
            "value": "" if kind == "password" else str(said.get("value", ""))[:500],
            "label": str(said.get("label", "")).strip()[:80]}


async def newest(lines):
    """The screen's lines in order, with nothing done late: of the places a
    finger has been while the page was busy with one, only the last. A screen
    says where a finger is far oftener than a page can move, and done one by
    one the page trailed the finger by seconds."""
    waiting: list[dict] = []
    come, over = asyncio.Event(), False

    async def read() -> None:
        nonlocal over
        try:
            async for line in lines:
                if not isinstance(line, dict):
                    continue
                line["at"] = time.time()
                if line.get("t") in ("move", "slide") and waiting and waiting[-1].get("t") == line["t"]:
                    waiting[-1] = line
                else:
                    waiting.append(line)
                come.set()
        finally:
            over = True
            come.set()

    reading = asyncio.create_task(read())
    try:
        while waiting or not over:
            if waiting:
                yield waiting.pop(0)
            else:
                come.clear()
                await come.wait()
        await reading
    finally:
        reading.cancel()


class Shape:
    """How big the picture is and how the page is laid out in it."""

    def __init__(self, width: int, height: int, zoom: float = 1.0, kiosk: bool = False,
                 theme: str = "dark", edges: bool = False) -> None:
        self.width, self.height = int(width), int(height)
        self.zoom = min(max(float(zoom), 0.5), 4.0)
        self.kiosk, self.theme = bool(kiosk), theme
        self.edges = edges       # a finger that starts at the side of the screen is the device's

    def __eq__(self, other) -> bool:
        return isinstance(other, Shape) and vars(self) == vars(other)

    __hash__ = None


class View:
    """One tab, and the loop that turns what it draws into pictures."""

    def __init__(self, tab: chrome_mod.Tab, home: str, house: dict | None) -> None:
        self.tab = tab
        self.house = house            # {"token", "panels"} for Home Assistant, None for a web page
        self.home = home              # the address it was opened at
        self.origin = origin(home)
        self.url = home
        self.shape: Shape | None = None
        self.differ = Differ()
        self.stuck = False
        self.signed_out = False
        self.on_field = None          # told of a text field: field(dict)
        self.on_slide = None          # a screen that moves the page itself: await on_slide(kind, payload)
        self._slide: Slide | None = None
        self._slides = 0
        self._from = (0.0, 0.0)        # where the finger came down
        self._pressed = False          # the page has been told of a finger that is still down
        self._ready_at = float("inf")  # when to send the rows around the page
        self._late = 0
        self._still = 0
        self._finger = False          # one is down and has moved
        self._full = False            # one part of the page fills the screen
        self._leaving = False         # the finger that is down is on the way out of that
        self._glide = False           # a finger or a wheel is moving the page
        self._acking = False          # frames are asked for as fast as they are drawn
        self._woke = time.monotonic()
        self._frame: dict | None = None
        self._drawn = asyncio.Event()
        self._poke = asyncio.Event()
        self._script = ""
        self.at = ""                  # what the screen was told to show, as the hub writes it
        self.recall = False           # told so again: it may have to be brought back
        self._put = home              # where it was before anybody touched it
        self._touched = False
        self.loaded_at = time.time()

    @classmethod
    async def open(cls, chrome, url: str, shape: Shape, house: dict | None = None) -> "View":
        tab = await chrome.open()
        view = cls(tab, url, house)
        try:
            tab.on.update({
                "Page.screencastFrame": view._on_frame,
                "Page.frameNavigated": lambda p: view._on_moved(p.get("frame", {})),
                "Page.navigatedWithinDocument": lambda p: view._on_moved({"id": p.get("frameId"), "url": p.get("url")}),
                "Fetch.requestPaused": view._on_document,
                "Runtime.bindingCalled": view._on_said,
            })
            await tab.send("Page.enable")
            await tab.send("Runtime.enable")
            await tab.send("Runtime.addBinding", {"name": "castField"})
            await tab.send("Runtime.addBinding", {"name": "castFull"})
            await tab.send("Fetch.enable", {"patterns": [{"urlPattern": "*", "resourceType": "Document"}]})
            # Every page is one somebody is looking at. A hidden page draws
            # one frame and then none.
            await tab.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
            await tab.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 1})
            await view.reshape(shape)
            out = await tab.send("Page.navigate", {"url": url}, timeout=45)
            if out.get("errorText") and out["errorText"] != "net::ERR_ABORTED":
                raise ChromeError("The page would not open.")
        except BaseException:
            await chrome.close(tab)
            raise
        return view

    # ------------------------------------------------------------ its shape

    async def reshape(self, shape: Shape) -> None:
        """Another size or another setting, with nothing loaded again."""
        old, self.shape = self.shape, shape
        if old == shape:
            return
        if old is None or (old.width, old.height, old.zoom) != (shape.width, shape.height, shape.zoom):
            zoom = shape.zoom
            await self.tab.send("Emulation.setDeviceMetricsOverride", {
                "width": -int(-shape.width // zoom), "height": -int(-shape.height // zoom),
                "deviceScaleFactor": zoom, "mobile": False})
            self.differ = Differ()
        if old is None or old.theme != shape.theme:
            # Less motion, because every step of an animation is a picture this
            # machine draws: a few pulsing dots took more than a whole core.
            await self.tab.send("Emulation.setEmulatedMedia", {"features": [
                {"name": "prefers-color-scheme", "value": shape.theme},
                {"name": "prefers-reduced-motion", "value": "reduce"}]})
        if old is None or old.kiosk != shape.kiosk:
            await self._dress()
            if old is not None and self.house:
                await self.tab.evaluate(f"window.castBare && castBare({json.dumps(shape.kiosk)})")

    async def allow(self, house: dict) -> None:
        """The panels or the sign-in changed: from the next document on."""
        if self.house and house != self.house:
            self.house = house
            await self._dress()

    async def _dress(self) -> None:
        fill = {"house": bool(self.house), "origin": self.origin, "kiosk": self.shape.kiosk,
                "edges": self.shape.edges}
        if self.house:
            fill["panels"] = sorted(self.house["panels"])
            fill["tokens"] = json.dumps({
                "access_token": self.house["token"], "token_type": "Bearer", "expires_in": 1800,
                "hassUrl": self.origin, "clientId": self.origin + "/",
                "expires": 9999999999999, "refresh_token": ""})
        source = PAGE_JS.replace('"__CAST__"', json.dumps(fill), 1)
        old = self._script
        self._script = (await self.tab.send("Page.addScriptToEvaluateOnNewDocument",
                                            {"source": source}))["identifier"]
        if old:
            await self.tab.send("Page.removeScriptToEvaluateOnNewDocument", {"identifier": old})

    # -------------------------------------------------------- where it may be

    def may(self, url: str) -> bool:
        if url in ("", "about:blank"):
            return True
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or origin(url) != self.origin:
            return False
        if not self.house:
            return True
        return parts.path == "/" or first_part(parts.path) in self.house["panels"]

    def _on_document(self, params: dict) -> None:
        """Every document is looked at before it is fetched. A frame inside
        the page may load what it likes, as frames do."""
        url = params.get("request", {}).get("url", "")
        top = params.get("frameId") == self.tab.target
        if top and self.house and urlsplit(url).path.startswith("/auth/"):
            self.signed_out = True
            self._poke.set()
        if top and not self.may(url):
            _LOG.info("A page tried to leave where it is kept; it stays")
            self.tab.chrome.soon("Fetch.failRequest", {"requestId": params["requestId"],
                                                       "errorReason": "Aborted"}, self.tab.session)
        else:
            self.tab.chrome.soon("Fetch.continueRequest", {"requestId": params["requestId"]}, self.tab.session)

    def _on_moved(self, frame: dict) -> None:
        if frame.get("parentId") or frame.get("id") != self.tab.target:
            return
        url = frame.get("url", "")
        if frame.get("unreachableUrl") or url.startswith("chrome-error:"):
            self.stuck = True          # the other end is away: opened again, with a wait between
            return
        if self.may(url):
            if url not in ("", "about:blank"):
                self.url = url
                if not self._touched:
                    self._put = url    # a redirect, or a page that moves by itself
            return
        _LOG.warning("A page got to somewhere it may not be shown; it goes back")
        self.tab.chrome.soon("Page.navigate", {"url": self.home}, self.tab.session)

    @property
    def path(self) -> str:
        return urlsplit(self.url).path or "/"

    def strayed(self) -> bool:
        """Whether it is no longer what the screen was told to show."""
        if self._touched and self.url != self._put:
            return True
        if not self.house:
            return False
        at = urlsplit(self.at).path.rstrip("/")     # /lovelace opens its first view by itself
        return self.path != at and not self.path.startswith(at + "/")

    def _placed(self) -> None:
        self._put, self._touched = self.home, False

    async def go(self, path: str) -> None:
        """Another of Home Assistant's pages: the frontend moves itself, or
        the address is loaded when it is not up yet."""
        self.home = self.origin + path
        self._placed()
        await self.unfill()           # the page moves behind what fills the screen
        try:
            moved = await self.tab.evaluate(f"!!(window.castGo && castGo({json.dumps(path)}))")
        except ChromeError:
            moved = False
        if not moved:
            await self.tab.send("Page.navigate", {"url": self.home}, timeout=45)
        self.wake()

    async def unfill(self) -> None:
        """Out of full screen, where one part of the page fills it."""
        try:
            await self.tab.evaluate("window.castUnfill && void castUnfill()", timeout=3)
        except ChromeError as err:
            _LOG.debug("Leaving full screen: %s", err)

    async def loaded(self) -> bool:
        """Whether the page has got as far as showing itself."""
        try:
            return bool(await self.tab.evaluate(
                "window.castLoaded ? castLoaded() : document.readyState === 'complete'", timeout=3))
        except ChromeError:
            return False

    async def reload(self) -> None:
        self.signed_out = False
        self._placed()
        await self.tab.send("Page.navigate", {"url": self.home}, timeout=45)
        self.wake()

    # ------------------------------------------------------------- its field

    def _on_said(self, params: dict) -> None:
        if params.get("name") == "castFull":
            self._full = bool(params.get("payload"))
        if params.get("name") == "castField" and self.on_field:
            said = field_said(str(params.get("payload", "")))
            if said:
                self.on_field(said)

    # --------------------------------------------------------------- touches

    async def touch(self, line: dict) -> None:
        """One of the screen's lines, done to the page. Two in a row it does
        not take, and the page is stuck: it is closed and opened afresh."""
        try:
            await self._touch(line)
            self._late = 0
        except ChromeError as err:
            if "did not answer" not in str(err):
                _LOG.debug("A touch was refused: %s", err)
                return
            self._late += 1
            if self._late >= 2:
                self.stuck = True
                raise
        self.wake()

    async def _touch(self, line: dict) -> None:
        kind = line.get("t")
        if kind in ("slide", "slid"):
            self.tab.steady()
            await self._slid(line, kind == "slid")
            return
        if self._slide and kind in ("tap", "down"):
            # What it touches is where the screen shows it only once the page is there too.
            self._slide.stop = True
            self._slide.news.set()
            try:
                await asyncio.wait_for(self._slide.landed.wait(), 1)
            except asyncio.TimeoutError:
                pass
        if await self._leaves(line):
            return
        self._touched = True
        if kind in ("move", "wheel") and not self._glide:
            self._glide = True          # stream() changes over
            self._drawn.set()
        if kind in ("tap", "down", "move", "up", "wheel"):
            self._finger = kind == "move" or (kind == "down" and self._finger)
            zoom = self.shape.zoom
            x = min(max(float(line.get("x", 0)), 0), self.shape.width) / zoom
            y = min(max(float(line.get("y", 0)), 0), self.shape.height) / zoom
            at = [{"x": x, "y": y}]
            if kind == "wheel":
                await self.tab.send("Input.dispatchMouseEvent", {
                    "type": "mouseWheel", "x": x, "y": y,
                    "deltaX": min(max(float(line.get("dx", 0)), -2000), 2000),
                    "deltaY": min(max(float(line.get("dy", 0)), -2000), 2000)}, timeout=TOUCH_S)
                return
            self._pressed = kind in ("down", "move")
            for step in {"tap": ("touchStart", "touchEnd"), "down": ("touchStart",),
                         "move": ("touchMove",), "up": ("touchEnd",)}[kind]:
                # When the finger was there, not when the page got to it: how
                # far a flick carries on is worked out from these.
                event = {"type": step, "touchPoints": [] if step == "touchEnd" else at,
                         **({"timestamp": line["at"]} if "at" in line else {})}
                if kind == "down":
                    self._from = (x, y)
                    await self.tab.press(event, TOUCH_S)
                    continue
                await self.tab.send("Input.dispatchTouchEvent", event, timeout=TOUCH_S)
                if kind != "move" or max(abs(x - self._from[0]), abs(y - self._from[1])) > SET_OFF:
                    self.tab.steady()
            if kind == "down" and self.on_slide:
                slide = await self._scrolls(x, y)
                await self.on_slide(SLIDE, slide.offer() if slide else b'{"id": 0}')
        elif kind == "text":
            text = str(line.get("s", ""))[:500]
            if text:
                await self.tab.send("Input.insertText", {"text": text}, timeout=TOUCH_S)
        elif kind == "key":
            await self._key(str(line.get("k", "")))

    async def _leaves(self, line: dict) -> bool:
        """Whether a touch is on the way out of full screen (page.js), which
        is Cast's to answer: the page is told nothing of it."""
        kind = line.get("t")
        if kind in ("tap", "down"):
            zoom, self._leaving = self.shape.zoom, False
            if self._full:
                try:
                    self._leaving = await self.tab.evaluate(
                        f"!!(window.castOut && castOut({float(line.get('x', 0)) / zoom!r}, "
                        f"{float(line.get('y', 0)) / zoom!r}))", timeout=3)
                except ChromeError as err:
                    _LOG.debug("Full screen was not asked about: %s", err)
            if self._leaving and kind == "down" and self.on_slide:
                await self.on_slide(SLIDE, b'{"id": 0}')
            if self._leaving and kind == "tap":
                self._leaving = False
                return True
        leaving = self._leaving and kind in ("down", "move", "up")
        if kind == "up":
            self._leaving = False
        return leaving

    async def _scrolls(self, x: float, y: float) -> Slide | None:
        """What scrolls at a place on the page, for a screen that will move
        it; nothing, for one on something that takes a drag itself."""
        try:
            found = await self.tab.evaluate(f"window.castSlide ? castSlide({x!r}, {y!r}) : null")
        except ChromeError:
            found = None
        if not isinstance(found, dict):
            return None
        slide = Slide(self._slides + 1, found, self.shape.zoom, self.shape.width, self.shape.height)
        if not slide.good:
            return None
        if found["same"] and self._slide and self._slide.same(slide):
            if abs(self._slide.at - slide.at) <= 1:       # a browser's own rounding
                self._slide.still = slide.still
                return self._slide
            slide.id = self._slide.id
            self._slide = slide
            return slide
        self._slides += 1
        self._slide = slide
        return slide

    async def _prepare(self) -> None:
        """The rows around a page that is still, sent before a finger wants them."""
        self._ready_at = float("inf")
        had = self._slide
        slide = await self._scrolls(self.shape.width / self.shape.zoom / 2, self.shape.height / self.shape.zoom / 2)
        if not slide:
            return
        if slide is not had:
            await self.on_slide(SLIDE, slide.offer(ahead=True))
        await self._film("Page.stopScreencast", {})
        if not await slide.prepare(self.tab, self.on_slide):
            self._ready_at = time.monotonic() + READY_S
        if slide.live:
            self._drawn.set()           # a finger has it already: on to moving it
            return
        self._drawn.clear()
        await self._start(self.shape.zoom != 1.0)

    async def _slid(self, line: dict, rests: bool) -> None:
        slide, number, at = self._slide, line.get("id"), line.get("y")
        if not (isinstance(number, int) and isinstance(at, int) and 0 <= number < 2 ** 32 and 0 <= at < 2 ** 31):
            return
        if not slide or number != slide.id:
            if rests and self.on_slide:       # a page that is no more: the screen is to show this one
                await self.on_slide(SLID, struct.pack(">Ii", number, at))
            return
        if not slide.live:
            self._drawn.set()              # stream() changes over
        slide.moved(at, rests)
        if self._pressed:                  # the screen has the finger now, not the page
            self._pressed = False
            await self.tab.send("Input.dispatchTouchEvent", {"type": "touchCancel", "touchPoints": []}, timeout=TOUCH_S)

    async def _key(self, key: str) -> None:
        if key == "done":
            await self.tab.evaluate(BLUR)
            return
        code = KEYS.get(key)
        if code is None:
            return
        event = {"key": key, "code": key, "windowsVirtualKeyCode": code, "nativeVirtualKeyCode": code}
        down = {**event, "type": "rawKeyDown"}
        if key == "Enter":              # the text is what submits a form
            down = {**event, "type": "keyDown", "text": "\r", "unmodifiedText": "\r"}
        await self.tab.send("Input.dispatchKeyEvent", down, timeout=TOUCH_S)
        await self.tab.send("Input.dispatchKeyEvent", {**event, "type": "keyUp"}, timeout=TOUCH_S)

    # -------------------------------------------------------------- pictures

    def wake(self) -> None:
        """Somebody touched it: the next frame is wanted now, not in a second."""
        self._still = 0
        self._woke = time.monotonic()
        self._poke.set()

    def _on_frame(self, params: dict) -> None:
        self._frame = params
        self._drawn.set()
        if self._acking:
            self.tab.chrome.soon("Page.screencastFrameAck", {"sessionId": params["sessionId"]}, self.tab.session)

    async def picture(self) -> bytes:
        """The page as it is now, a PNG as large as the screen."""
        out = await self._film("", {
            "format": "png", "optimizeForSpeed": True, "captureBeyondViewport": False})
        return base64.b64decode(out["data"])

    async def _take(self, png: bytes):
        return await asyncio.to_thread(self.differ.take, png, self.shape.width, self.shape.height)

    async def stream(self, send, room=None) -> None:
        """Pictures to `send(half, x, y, jpeg)` for as long as it is awaited.
        `room()` waits until the screen has caught up with what it was sent.

        The browser draws the next frame only after this one is acknowledged,
        so a slow screen holds frames back instead of queueing them. It hands
        frames over at the page's own size, so with zoom it only says that
        something changed and the picture is asked for."""
        self.differ = Differ()
        self._drawn.clear()
        self._still = 0
        self._glide = self._acking = False
        scaled = self.shape.zoom != 1.0
        slow_at = float("-inf")          # when full-size pictures were last too much for this screen
        for picture in await self._take(await self.picture()):     # a still page draws no frame
            await send(*picture)
        await self._start(scaled)
        self._slide = None
        self._ready_at = time.monotonic() + READY_S if self.on_slide else float("inf")
        while True:
            if not self._drawn.is_set():        # a wait of no time at all would never see it
                left = self._ready_at - time.monotonic()
                if left <= 0:
                    await self._prepare()
                    continue
                if self.differ.blurred:
                    left = min(left, SETTLE)
                try:
                    await asyncio.wait_for(self._drawn.wait(), left if left < 3600 else None)
                except asyncio.TimeoutError:
                    for picture in await asyncio.to_thread(self.differ.sharpen):
                        await send(*picture)
                    continue
            self._drawn.clear()
            slide = self._slide
            if slide and slide.live and self.on_slide:
                await self._film("Page.stopScreencast", {})
                try:
                    await slide.carry(self.tab, self.on_slide)
                    while await slide.again():
                        await slide.carry(self.tab, self.on_slide)
                except asyncio.CancelledError:
                    slide.drop(self.tab)
                    raise
                self._drawn.clear()
                self.differ.whole(strips=True)
                at = slide.at
                for picture in await self._take(await self.picture()):
                    await send(*picture)
                await self.on_slide(SLID, struct.pack(">Ii", slide.id, at))
                await self._start(scaled)
                self._ready_at = time.monotonic()
                continue
            if self._glide:
                sharp = room is not None and time.monotonic() - slow_at > AGAIN_S
                if sharp and not await self._gliding(send, room, True):
                    slow_at, sharp = time.monotonic(), False
                    self._glide = True
                if not sharp:
                    await self._gliding(send, room, False)
                self._drawn.clear()
                self.differ.whole()
                for picture in await self._take(await self.picture()):
                    await send(*picture)
                await self._start(scaled)
                continue
            frame, began = self._frame, time.monotonic()
            png = await self.picture() if scaled else base64.b64decode(frame["data"])
            pictures = await self._take(png)
            for picture in pictures:
                await send(*picture)
            self._still = 0 if pictures else min(self._still + 1, 8)
            pace = min(BUSY * 2 ** self._still, IDLE)
            self._poke.clear()
            if self.on_slide and self.differ.moved > SMALL:
                self._ready_at = time.monotonic() + READY_S
            if self.differ.moved < SMALL and began - self._woke > LEFT_S:
                pace = max(pace, CALM)
            wait = pace - (time.monotonic() - began)
            if wait > 0:
                try:
                    await asyncio.wait_for(self._poke.wait(), wait)
                except asyncio.TimeoutError:
                    pass
            await self.tab.send("Page.screencastFrameAck", {"sessionId": frame["sessionId"]})

    async def _gliding(self, send, room, sharp: bool) -> bool:
        """A page under a moving finger: the browser's own JPEGs of all of it,
        passed on as they are. Finding what changed costs more than the answer
        is worth while nearly everything does. False when full-size ones came
        too slowly: a page that keeps up with the finger matters more than one
        that is sharp."""
        by = 1 if sharp else 2
        width, height = self.shape.width // by, self.shape.height // by
        await self._film("Page.stopScreencast", {})
        self._acking = True
        self._drawn.clear()
        await self._film("Page.startScreencast", {
            "format": "jpeg", "quality": GLIDE_QUALITY, "maxWidth": width, "maxHeight": height})
        last, took, kept_up = b"", 0.0, True
        while True:
            try:
                await asyncio.wait_for(self._drawn.wait(), GLIDE_S)
            except asyncio.TimeoutError:
                if not self._finger:
                    break
                continue
            began = time.monotonic()
            if room:                    # and then the newest picture, not the next
                await room()
            self._drawn.clear()
            picture = base64.b64decode(self._frame["data"])
            if picture != last:
                last = picture
                if self.shape.zoom > by:          # the browser had fewer pixels than were asked for
                    picture = await asyncio.to_thread(fit, picture, width, height)
                await send(not sharp, 0, 0, picture)
                # Evened out over a few, so one hiccup does not blur the page.
                took += (time.monotonic() - began - took) / 8
                if sharp and took > KEEPS_UP:
                    kept_up = False
                    break
            if not self._finger and time.monotonic() - self._woke > LEFT_S:
                break
        self._glide = self._acking = False
        await self._film("Page.stopScreencast", {})
        return kept_up

    async def _start(self, scaled: bool) -> None:
        # Scaled, the frame is only a bell, so it is a tiny one.
        params = ({"format": "jpeg", "quality": 1, "maxWidth": 32, "maxHeight": 32} if scaled else
                  {"format": "png", "maxWidth": self.shape.width, "maxHeight": self.shape.height})
        await self._film("Page.startScreencast", params)

    async def _film(self, method: str, params: dict) -> dict:
        """Between two documents there is no page to film for a moment. No
        method is a picture of it."""
        for _ in range(20):
            try:
                return await (self.tab.send(method, params) if method else self.tab.shot(params))
            except ChromeError as err:
                if "Not attached" not in str(err) or self.tab.closed.is_set():
                    raise
            await asyncio.sleep(0.25)
        raise ChromeError("The page would not open.")

    # ---------------------------------------------------------- put to sleep

    async def park(self) -> bool:
        """Kept, but costing nothing: no pictures, and its scripts stopped."""
        self.on_field = self.on_slide = self._slide = None
        try:
            await self.tab.evaluate(BLUR, timeout=3)
            await self.tab.send("Page.stopScreencast")
            await self.tab.send("Page.setWebLifecycleState", {"state": "frozen"})
            return True
        except ChromeError:
            return False

    async def unpark(self) -> bool:
        try:
            await self.tab.send("Page.setWebLifecycleState", {"state": "active"})
            await self.tab.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
            return await self.tab.evaluate("document.visibilityState") == "visible"
        except ChromeError:
            return False

    async def close(self) -> None:
        await self.tab.chrome.close(self.tab)
