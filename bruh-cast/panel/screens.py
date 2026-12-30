"""The screens: which there are, what each shows, and who is watching.

A screen is one of two kinds. A `device` is something running TECHO5 (an
Echo Show), which draws the pictures itself and connects on its own port. A
`browser` is anything with a web browser that opened the viewer and was let
in. Both are the same from here on: a size, a page, and pictures out.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import struct
import time

from PIL import Image

import store
from chrome import Chrome, ChromeError
from house import PAGE_NAME, WEB, House, HouseError
from view import Shape, View, first_part, newest, origin

_LOG = logging.getLogger("cast.screens")

PICTURE, PROBLEM, HALF, PAGES, KEYBOARD, ALIVE = 1, 2, 3, 4, 5, 6
MAX_SCREENS = 8            # shown at once: each is a browser tab of up to a few hundred MB
MAX_KNOWN = 60
MAX_PIXELS = 4_200_000     # 2560×1600: the pictures are drawn on this machine's processor
MAX_WAITING = 10           # browsers asking to be let in
WAITING_S = 15 * 60
ALIVE_S = 5
AWAY_S = 60                # gone this long, a screen that comes back starts at its own dashboard
CONNECT_S = 20             # a device that was asked to show something connects within this
SETTINGS = {"name", "home", "kiosk", "zoom", "theme", "return_minutes"}
THEMES = ("dark", "light")
REFRESH_MIN = 30


class ScreenError(HouseError):
    """A sentence for whoever asked."""


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def clean_name(name, fallback: str = "Screen") -> str:
    return " ".join(str(name or "").split())[:40] or fallback


def sized(said: dict) -> tuple[int, int, float] | None:
    """The width, height and pixel density a screen gives, if a screen could
    have them."""
    try:
        width, height, density = int(said["w"]), int(said["h"]), float(said.get("d", 1))
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    fits = 160 <= width <= 4096 and 120 <= height <= 4096 and width * height <= MAX_PIXELS
    return (width, height, density) if fits and 0.5 <= density <= 4 else None


class Session:
    """One screen connected now. `send(kind, payload)` is its transport's."""

    def __init__(self, screen: dict, width: int, height: int, density: float, send, end, room=None) -> None:
        self.screen, self.width, self.height, self.density = screen, width, height, density
        self._send, self.end, self.room = send, end, room
        self.since = time.time()
        self.touched_at = time.monotonic()
        self.view: View | None = None
        self.ready = asyncio.Event()     # its first picture has gone out
        self.problem = ""
        self.change = asyncio.Event()    # what it shows was changed under it
        self._field: dict | None = None
        self._field_said = asyncio.Event()
        self.asked = ""                  # what a device opened with, and whether without the header
        self.kiosk = False
        self.slides = False              # it moves the page itself (slide.py)
        self.drew_at = 0.0
        self.done = asyncio.Event()

    async def send(self, kind: int, payload: bytes = b"") -> None:
        async with asyncio.timeout(10):
            await self._send(kind, payload)

    async def say(self, problem: str) -> None:
        self.problem = problem
        await self.send(PROBLEM, problem.encode())

    async def picture(self, half: bool, x: int, y: int, jpeg: bytes) -> None:
        await self.send(HALF if half else PICTURE, struct.pack(">HH", x, y) + jpeg)
        self.problem = ""
        self.drew_at = time.monotonic()
        self.ready.set()

    async def slide(self, kind: int, payload: bytes) -> None:
        await self.send(kind, payload)
        self.drew_at = time.monotonic()

    def field(self, said: dict) -> None:
        self._field = said
        self._field_said.set()

    async def alive(self) -> None:
        while True:
            await self.send(ALIVE)
            await asyncio.sleep(ALIVE_S)

    async def fields(self) -> None:
        """Only the latest word, and not often: a script on the page could
        call this in a loop."""
        while True:
            await self._field_said.wait()
            self._field_said.clear()
            await self.send(KEYBOARD, json.dumps(self._field).encode())
            await asyncio.sleep(0.1)


class Hub:
    def __init__(self, house: House, chrome: Chrome, data: str, keep_minutes: float = 10) -> None:
        self.house, self.chrome = house, chrome
        self.keep_s = keep_minutes * 60
        self._path = os.path.join(data, "screens.json")
        saved = store.read_json(self._path, {})
        self.known: dict[str, dict] = {s["id"]: s for s in saved.get("screens", []) if s.get("id")}
        self.pages: list[dict] = saved.get("pages", [])
        self._key_path = os.path.join(data, "secrets", "screens.json")
        self.key = store.read_json(self._key_path, {}).get("key", "")
        if not self.key:
            self.key = secrets.token_urlsafe(24)
            store.write_json(self._key_path, {"key": self.key})
        self.live: dict[str, Session] = {}
        self.waiting: dict[str, dict] = {}      # by code: a browser asking to be let in
        self._views: dict[str, View] = {}       # by screen: the page it has or had
        self._parked: dict[str, float] = {}     # by screen: when it was left
        self._locks: dict[str, asyncio.Lock] = {}
        self._over: dict[str, dict] = {}        # by screen: shown instead of its own dashboard
        self._soon: set[asyncio.Task] = set()

    # ------------------------------------------------------------ remembered

    def save(self) -> None:
        store.write_json(self._path, {"screens": list(self.known.values()), "pages": self.pages})

    def lock(self, sid: str) -> asyncio.Lock:
        return self._locks.setdefault(sid, asyncio.Lock())

    def find(self, name: str) -> dict:
        """A screen by its id, or by its name however it is written."""
        if name in self.known:
            return self.known[name]
        plain = " ".join(str(name).lower().split())
        exact = [s for s in self.known.values() if s["name"].lower() == plain]
        found = exact or [s for s in self.known.values() if plain and plain in s["name"].lower()]
        if len(found) == 1:
            return found[0]
        names = ", ".join(sorted(s["name"] for s in found or self.known.values()))
        if not self.known:
            raise ScreenError("No screens have been added yet.")
        raise ScreenError(f"Which screen? {'More than one fits' if found else 'There is no such screen'}: {names}.")

    def _add(self, kind: str, name: str, home: str, **more) -> dict:
        if len(self.known) >= MAX_KNOWN:
            raise ScreenError(f"There are {MAX_KNOWN} screens already. Remove one first.")
        taken = {s["name"].lower() for s in self.known.values()}
        base, number = clean_name(name), 2
        name = base
        while name.lower() in taken:
            name, number = f"{base[:36]} {number}", number + 1
        screen = {"id": secrets.token_hex(6), "kind": kind, "name": name, "home": home,
                  "kiosk": False, "zoom": 1.0, "theme": "dark", "return_minutes": 0,
                  "added": int(time.time()), **more}
        self.known[screen["id"]] = screen
        self.save()
        return screen

    async def remove(self, sid: str) -> None:
        self.find(sid)
        await self._drop(sid)
        self.known.pop(sid, None)
        self._over.pop(sid, None)
        self.save()

    async def _drop(self, sid: str) -> None:
        session = self.live.get(sid)
        if session:
            session.end()
        async with self.lock(sid):
            await self._close(sid)

    # --------------------------------------------------- what may be shown

    async def target(self, want: str) -> str:
        """`want` as a path or `web:Name`, checked. A dashboard may be asked
        for by its name, and a tab as "Dashboard / Tab"."""
        want = " ".join(str(want or "").split())
        if not want:
            raise ScreenError("Which dashboard?")
        page = self.page(want[len(WEB):] if want.lower().startswith(WEB) else want)
        if page:
            return WEB + page["name"]
        if want.lower().startswith(WEB):
            raise ScreenError(f"There is no web page called {want[len(WEB):]}.")
        path = want if want.startswith("/") else "/" + want
        path = path.rstrip("/") or "/"
        first = first_part(path)
        panels = await self.house.panels(first)
        if first in panels:
            return path
        views = await self.house.views()
        choices: dict[str, str] = {}
        for key, panel in panels.items():
            choices.setdefault(panel["title"].lower(), "/" + key)
            for view in views.get(key, []):
                choices.setdefault(f"{panel['title']} / {view['title']}".lower(), view["path"])
        for key, panel in panels.items():
            for view in views.get(key, []):
                choices.setdefault(view["title"].lower(), view["path"])
        plain = re.sub(r"\s*[/›>]\s*", " / ", want.lower())
        if plain in choices:
            return choices[plain]
        names = ", ".join(sorted(p["title"] for p in panels.values()))
        raise ScreenError(f"There is no dashboard called {want[:60]}. There is: {names}.")

    async def title(self, target: str) -> str:
        if target.startswith(WEB):
            return target[len(WEB):]
        try:
            panels, views = await self.house.panels(), await self.house.views()
        except HouseError:
            return target
        first = first_part(target)
        name = panels.get(first, {}).get("title", target)
        for view in views.get(first, []):
            if view["path"] == target:
                return f"{name} / {view['title']}"
        return name

    def page(self, name: str) -> dict | None:
        plain = str(name).strip().lower()
        return next((p for p in self.pages if p["name"].lower() == plain), None)

    async def set_page(self, name: str, url: str, refresh: int = 0) -> dict:
        name = " ".join(str(name).split())
        if not PAGE_NAME.match(name):
            raise ScreenError("A page's name is letters, digits, spaces, - and _, up to 40.")
        url = str(url).strip()
        site = origin(url) if re.match(r"^https?://[^/@\s]+(/\S*)?$", url, re.I) else ""
        if not site or not site.isascii():
            raise ScreenError("Its address has to start with http:// or https://, with no sign-in in it.")
        if site == origin(self.house.url) or (self.house.lan and site.startswith(f"http://{self.house.lan}:8123")):
            raise ScreenError("That is Home Assistant itself. Pick one of its dashboards instead.")
        refresh = int(refresh or 0)
        if refresh and refresh < REFRESH_MIN:
            raise ScreenError(f"The shortest reload is every {REFRESH_MIN} seconds.")
        page = {"name": name, "url": url, "refresh": refresh}
        old = self.page(name)
        if not old and len(self.pages) >= 50:
            raise ScreenError("There are 50 web pages already. Remove one first.")
        self.pages = [p for p in self.pages if p is not old] + [page]
        self.save()
        return page

    def remove_page(self, name: str) -> None:
        page = self.page(name)
        if not page:
            raise ScreenError(f"There is no web page called {name}.")
        self.pages.remove(page)
        self.save()

    # -------------------------------------------------- letting a browser in

    def ask_in(self, secret: str, name: str, size: str = "") -> str:
        """A browser nobody knows yet: the code to show on it."""
        now = time.time()
        for code, row in list(self.waiting.items()):
            if now - row["seen"] > WAITING_S:
                del self.waiting[code]
        digest = _hash(secret)
        for code, row in self.waiting.items():
            if hmac.compare_digest(row["secret"], digest):
                row.update(seen=now, name=clean_name(name, row["name"]))
                return code
        if len(self.waiting) >= MAX_WAITING:
            raise ScreenError("Too many screens are waiting to be let in. Open Cast in Home Assistant.")
        while (code := f"{secrets.randbelow(10 ** 6):06d}") in self.waiting:
            pass
        self.waiting[code] = {"code": code, "secret": digest, "name": clean_name(name),
                              "size": str(size)[:20], "asked": now, "seen": now}
        _LOG.info("A browser asks to be let in; its code is on its screen")
        return code

    async def approve(self, code: str, name: str = "", home: str = "") -> dict:
        code = re.sub(r"\D", "", str(code))
        row = self.waiting.get(code)
        if not row or time.time() - row["seen"] > WAITING_S:
            raise ScreenError("No screen is waiting with that code. Check the code on the screen.")
        home = await self.target(home) if home else "/lovelace"
        del self.waiting[code]
        screen = self._add("browser", name or row["name"], home, secret=row["secret"])
        _LOG.info("%s was let in", screen["name"])
        return screen

    def refuse(self, code: str) -> None:
        self.waiting.pop(re.sub(r"\D", "", str(code)), None)

    def by_secret(self, secret: str) -> dict | None:
        digest = _hash(secret)
        return next((s for s in self.known.values()
                     if s["kind"] == "browser" and hmac.compare_digest(s.get("secret", ""), digest)), None)

    def device(self, name: str) -> dict:
        """The screen for a TECHO5 device that proved it holds the key. A new
        one is added: the key was given to it by somebody here."""
        row = self.house.device_named(name)
        for screen in self.known.values():
            if screen["kind"] == "device" and (
                    screen.get("device") == name or (row and screen.get("node") == row["node"])):
                if screen.get("device") != name or (row and screen.get("node") != row["node"]):
                    screen["device"] = name
                    screen["node"] = row["node"] if row else screen.get("node", "")
                    self.save()
                return screen
        return self._add("device", row["name"] if row else name, "", device=name,
                         node=row["node"] if row else "")

    # ---------------------------------------------------------- a connection

    async def run(self, session: Session, lines, asked: str = "", kiosk: bool = False) -> None:
        """A connected screen, from its first picture until it goes.

        `lines` yields what it sends. `asked` and `kiosk` are what a TECHO5
        device opened with: its own setting, which it keeps itself."""
        screen = session.screen
        sid = screen["id"]
        while before := self.live.get(sid):   # the same screen again: the newer one has it
            before.end("elsewhere")
            await asyncio.wait_for(before.done.wait(), 20)
        if len(self.live) >= MAX_SCREENS:
            await session.say(f"BRUH Cast is showing {MAX_SCREENS} screens already.")
            return
        self.live[sid] = session
        left = self._parked.pop(sid, None)
        over = self._over.get(sid)
        if over and not over.get("until") and left and time.time() - left > AWAY_S:
            self._over.pop(sid)
        session.asked, session.kiosk = asked, kiosk
        self._heard(screen, asked)
        screen["seen"] = int(time.time())
        _LOG.info("%s connected (%d×%d)", screen["name"], session.width, session.height)
        tasks = [asyncio.create_task(c) for c in (
            session.alive(), session.fields(), self._show(session), self._listen(session, lines))]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                err = task.exception()
                if err and not isinstance(err, (ConnectionError, asyncio.TimeoutError, OSError, ChromeError,
                                                asyncio.IncompleteReadError)):
                    _LOG.error("%s: the connection ended on an error", screen["name"], exc_info=err)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if self.live.get(sid) is session:
                del self.live[sid]
                screen["seen"] = int(time.time())
                _LOG.info("%s went away", screen["name"])
                await asyncio.shield(self._park(sid))
            session.done.set()

    def _heard(self, screen: dict, asked: str) -> None:
        """What a device opened with is its own dashboard, and kept as that,
        unless it is what Cast last had it open: a device holds on to that
        page through a lost connection and never says that it is not its own.
        `opened` is that page, saved because Cast may restart in between."""
        sid, opened = screen["id"], screen.get("opened")
        if not asked:
            return
        if opened and asked == opened["target"]:
            if "until" in opened:       # still what it is to show; tick() ends it if its time is up
                self._over.setdefault(sid, opened)
            return
        if opened and self._over.get(sid) is opened and asked != screen["home"]:
            self._over.pop(sid)         # neither of the two: somebody chose it on the device
        if sid not in self._over and (opened or asked != screen["home"]):
            screen["home"] = asked
            screen.pop("opened", None)
            self.save()

    def _ended(self, screen: dict) -> None:
        """Something else is up instead, but the device was not told: it may
        still ask for the page, and is not to be shown it."""
        if "until" in screen.get("opened", {}):
            screen["opened"] = {"target": screen["opened"]["target"]}
            self.save()

    async def _own(self, screen: dict, action: str) -> None:
        """Has a device let go of the page Cast opened on it."""
        opened = screen.get("opened")
        await self.house.device(screen.get("node", ""), action)
        if opened and screen.get("opened") is opened:
            del screen["opened"]
            self.save()

    async def _listen(self, session: Session, lines) -> None:
        async for line in newest(lines):
            if line.get("t") == "size":
                if self._size(session, line):
                    self._changed(session.screen["id"])
                continue
            session.touched_at = time.monotonic()
            view = session.view
            if view and session.ready.is_set():
                try:
                    await view.touch(line)
                except (TypeError, ValueError):
                    continue

    @staticmethod
    def _size(session: Session, line: dict) -> bool:
        """A browser that was turned or resized; false when it says nothing new."""
        size = sized(line)
        if not size or size == (session.width, session.height, session.density):
            return False
        session.width, session.height, session.density = size
        return True

    def by_hand(self, screen: dict, asked: str) -> bool:
        """Whether a finger opened this device's dashboard: its usual one, and
        not because it was just asked to, from here or by an automation."""
        return (screen["id"] not in self._over and asked in ("", screen["home"] or asked)
                and time.monotonic() - self.house.showed.get(screen.get("node", ""), float("-inf")) > 30)

    def wanted(self, sid: str) -> str:
        over = self._over.get(sid)
        return over["target"] if over else self.known[sid]["home"]

    async def _show(self, session: Session) -> None:
        """Opens what the screen is to show and streams it, again and again:
        after a page got stuck, the browser died, or something else was put
        up. A failure is said on the screen and tried again."""
        sid, wait = session.screen["id"], 2.0
        while True:
            session.change.clear()
            session.ready.clear()
            try:
                async with self.lock(sid):
                    view = await self._view(session)
                session.view, view.on_field = view, session.field
                view.on_slide = session.slide if session.slides else None
                streaming = asyncio.create_task(view.stream(session.picture, session.room))
                others = [asyncio.create_task(c) for c in (
                    session.change.wait(), view.tab.closed.wait(), self._signed_out(view))]
                try:
                    await asyncio.wait([streaming, *others], return_when=asyncio.FIRST_COMPLETED)
                    if session.ready.is_set():
                        wait = 2.0
                    if streaming.done() and streaming.exception():
                        raise streaming.exception()
                finally:
                    for task in (streaming, *others):
                        task.cancel()
                    await asyncio.gather(streaming, *others, return_exceptions=True)
                if view.signed_out:
                    self.house.refused = True
                    raise HouseError("Home Assistant did not accept BRUH Cast's sign-in. A new one is on its way.")
                if session.change.is_set():
                    if not view.tab.closed.is_set():
                        await view.tab.send("Page.stopScreencast")
                    continue
                raise ChromeError("The page closed.")
            except (HouseError, ChromeError) as err:
                _LOG.warning("%s: %s", session.screen["name"], err)
                await session.say(str(err) if isinstance(err, HouseError)
                                  else "The page stopped answering. Opening it again.")
                async with self.lock(sid):
                    await self._close(sid)
                try:
                    await asyncio.wait_for(session.change.wait(), wait)
                except asyncio.TimeoutError:
                    pass
                wait = min(wait * 2, 30)

    @staticmethod
    async def _signed_out(view: View) -> None:
        while not view.signed_out and not view.stuck:
            await asyncio.sleep(0.5)

    # -------------------------------------------------------------- its page

    def _shape(self, session: Session) -> Shape:
        screen = session.screen
        return Shape(session.width, session.height, session.density * screen["zoom"],
                     screen["kiosk"] or session.kiosk, screen["theme"], screen["kind"] == "device")

    async def _view(self, session: Session) -> View:
        """The screen's page, as it should be now: the one it left, when that
        still answers, or a new one."""
        sid = session.screen["id"]
        target = self.wanted(sid) or "/lovelace"
        shape = self._shape(session)
        view = self._views.get(sid)
        house = page = None
        if target.startswith(WEB):
            page = self.page(target[len(WEB):])
            if not page:
                raise ScreenError(f"There is no web page called {target[len(WEB):]}.")
        else:
            panels = await self.house.panels(first_part(target))
            if first_part(target) not in panels:
                raise ScreenError("That page is not one a screen may show. Pick another dashboard.")
            house = {"token": self.house.token, "panels": sorted(panels)}
        url = page["url"] if page else self.house.url + target
        if view and (view.stuck or view.tab.closed.is_set() or bool(view.house) != bool(house)
                     or (page and view.home != url) or not await view.unpark()):
            await self._close(sid)
            view = None
        if view:
            if house:
                await view.allow(house)
            await view.reshape(shape)
            if view.at != target or (view.recall and view.strayed()):
                await (view.go(target) if house else view.reload())
            elif view.recall:
                await view.unfill()       # still there, so nothing is loaded again
            view.recall = False
        else:
            view = self._views[sid] = await View.open(self.chrome, url, shape, house)
        view.at = target
        return view

    async def _close(self, sid: str) -> None:
        view = self._views.pop(sid, None)
        if view:
            await view.close()

    async def _park(self, sid: str) -> None:
        async with self.lock(sid):
            if sid in self.live:
                return
            self._parked[sid] = time.time()
            view = self._views.get(sid)
            if view and (self.keep_s <= 0 or view.stuck or not await view.park()):
                await self._close(sid)

    # ------------------------------------------------------ put on a screen

    def _changed(self, sid: str) -> None:
        session = self.live.get(sid)
        if session:
            session.ready.clear()
            session.change.set()

    def _astray(self, sid: str) -> None:
        """Its page is looked at even if it is what the screen was last told:
        it may have been tapped elsewhere since, or into full screen."""
        if sid in self._views:
            self._views[sid].recall = True

    async def _seen(self, sid: str, within: float) -> bool:
        """Whether the screen is showing pictures of what it was given."""
        until = time.monotonic() + within
        while time.monotonic() < until:
            session = self.live.get(sid)
            if session and session.ready.is_set() and not session.change.is_set():
                return True
            await asyncio.sleep(0.1)
        return False

    async def _settled(self, sid: str, within: float = 6) -> None:
        """Until the page has stopped filling in, so that whoever looks next
        sees it and not what was there before."""
        until = time.monotonic() + within
        await asyncio.sleep(0.6)
        while time.monotonic() < until and (session := self.live.get(sid)):
            view = self._views.get(sid)
            if time.monotonic() - session.drew_at > 0.6 and view and await view.loaded():
                return
            await asyncio.sleep(0.15)

    async def show(self, sid: str, want: str, seconds: int = 0) -> str:
        """Put a page on a screen, for a time or until something else is."""
        screen, target = self.find(sid), await self.target(want)
        sid = screen["id"]
        seconds = min(max(int(seconds or 0), 0), 24 * 3600)
        was_live = sid in self.live
        if not was_live and not self._reachable(screen):
            raise ScreenError(self._not_there(screen))
        over = {"target": target, "until": time.time() + seconds if seconds else 0,
                "hide": not was_live and bool(seconds)}
        self._over[sid] = over
        self._astray(sid)
        if was_live:
            self._ended(screen)
            self._changed(sid)
        else:
            # The device is asked to open the page itself, so its own screen
            # wakes and knows what it is showing.
            self._parked.pop(sid, None)
            try:
                await self.house.device(screen["node"], "dashboard_show_view",
                                        path=target.lstrip("/"), mode="streamed")
            finally:                    # an error does not say that the device never heard it
                screen["opened"] = over
                self.save()
        if not await self._seen(sid, CONNECT_S):
            session = self.live.get(sid)
            if session:
                if session.problem:
                    raise ScreenError(session.problem)
                return f"{screen['name']} is still loading {await self.title(target)}."
            self._over.pop(sid, None)
            raise ScreenError(f"{screen['name']} did not open its dashboard. Check that it is on, "
                              "and that it is connected to BRUH Cast.")
        await self._settled(sid)
        name = await self.title(target)
        return f"{screen['name']} shows {name}{f' for {_time(seconds)}' if seconds else ''}."

    def _reachable(self, screen: dict) -> bool:
        return screen["kind"] == "device" and screen.get("node") in self.house.devices

    def _not_there(self, screen: dict) -> str:
        if screen["kind"] == "device":
            return f"{screen['name']} is not connected, and Home Assistant does not list it."
        where = f" Open {self.house.viewer_url} on it." if self.house.viewer_url else ""
        return f"{screen['name']} is not open right now.{where}"

    async def go_home(self, sid: str) -> str:
        screen = self.find(sid)
        sid = screen["id"]
        self._over.pop(sid, None)
        if sid not in self.live:
            raise ScreenError(self._not_there(screen))
        self._ended(screen)
        if sid in self._views:
            self._views[sid].at = ""     # wherever it was tapped to since
        if screen["kind"] == "device" and self.live[sid].asked != screen["home"] and self._reachable(screen):
            # It was asked to open something else, and would again after a
            # lost connection. This has it open its own dashboard.
            await self._own(screen, "dashboard_show")
        else:
            self._changed(sid)
        if await self._seen(sid, CONNECT_S):
            await self._settled(sid)
        return f"{screen['name']} is back on {await self.title(screen['home'] or '/lovelace')}."

    async def reload(self, sid: str) -> str:
        screen = self.find(sid)
        async with self.lock(screen["id"]):
            await self._close(screen["id"])
        self._changed(screen["id"])
        return f"{screen['name']} is loading its page again."

    async def hide(self, sid: str) -> str:
        screen = self.find(sid)
        self._over.pop(screen["id"], None)
        if screen["kind"] != "device":
            return await self.go_home(screen["id"])
        await self._own(screen, "dashboard_hide")
        return f"{screen['name']} is back on its clock."

    async def set(self, sid: str, changes: dict) -> dict:
        """A screen's settings, each checked, all or none."""
        screen = self.find(sid)
        sid, new = screen["id"], {}
        unknown = set(changes) - SETTINGS
        if unknown:
            raise ScreenError(f"A screen has no setting called {sorted(unknown)[0]}.")
        if "name" in changes:
            new["name"] = clean_name(changes["name"], screen["name"])
            if any(s["name"].lower() == new["name"].lower() and s["id"] != sid for s in self.known.values()):
                raise ScreenError(f"Another screen is called {new['name']}.")
        if "home" in changes:
            new["home"] = await self.target(changes["home"])
        if "kiosk" in changes:
            new["kiosk"] = bool(changes["kiosk"])
        if "zoom" in changes:
            new["zoom"] = round(float(changes["zoom"]), 2)
            if not 0.5 <= new["zoom"] <= 3:
                raise ScreenError("Zoom goes from 0.5 to 3.")
        if "theme" in changes:
            if changes["theme"] not in THEMES:
                raise ScreenError("The theme is dark or light.")
            new["theme"] = changes["theme"]
        if "return_minutes" in changes:
            new["return_minutes"] = min(max(int(changes["return_minutes"] or 0), 0), 24 * 60)
        moved = "home" in new and new["home"] != screen["home"]
        if moved and screen["kind"] == "device":
            if screen.get("node") not in self.house.devices:
                raise ScreenError(f"Home Assistant does not list {screen['name']}, so its dashboard cannot be changed.")
            await self.house.device(screen["node"], "dashboard_path", path=new["home"].lstrip("/"))
            screen.pop("opened", None)  # choosing one ends what the device was asked to show
        redraw = moved or any(new.get(k, screen[k]) != screen[k] for k in ("kiosk", "zoom", "theme"))
        screen.update(new)
        self.save()
        if moved:
            self._over.pop(sid, None)
        if redraw:
            self._changed(sid)
        return screen

    async def connect_device(self, node: str) -> str:
        """Point a TECHO5 device at this app, and put its dashboard on it."""
        row = self.house.devices.get(node) or self.house.device_named(node)
        if not row:
            names = ", ".join(sorted(d["name"] for d in self.house.devices.values()))
            raise ScreenError(f"Home Assistant has no such device with a screen. {f'It has: {names}.' if names else ''}".strip())
        if not self.house.screen_server:
            raise ScreenError("This app's port 9555 is not published. Turn it on under the app's "
                              "Configuration › Network.")
        await self.house.device(row["node"], "dashboard_server",
                                address=self.house.screen_server, key=self.key)
        mode = row["entities"].get("mode")
        if mode and row.get("mode") != "Streamed":
            await self.house.call("select", "select_option", {"entity_id": mode, "option": "Streamed"})
        await self.house.device(row["node"], "dashboard_show")
        until = time.monotonic() + CONNECT_S
        while time.monotonic() < until:
            for sid, session in self.live.items():
                if session.screen.get("node") == row["node"] and session.ready.is_set():
                    return f"{row['name']} is connected and shows {await self.title(self.wanted(sid))}."
            await asyncio.sleep(0.25)
        for session in self.live.values():
            if session.screen.get("node") == row["node"]:
                if session.problem:
                    raise ScreenError(session.problem)
                return f"{row['name']} is connected and its dashboard is loading."
        raise ScreenError(f"{row['name']} was given this app's address, {self.house.screen_server}, "
                          "and has not connected. Wake its screen and connect it again. If that does not help, "
                          "check that it is on the same network.")

    # ---------------------------------------------------------- looked at

    async def look(self, sid: str, wide: int = 0) -> bytes:
        """What a screen shows right now, as a JPEG."""
        screen = self.find(sid)
        view = self._views.get(screen["id"])
        if screen["id"] not in self.live or not view:
            raise ScreenError(f"{screen['name']} is not showing anything right now.")
        last = view.differ.last
        if last is None:
            raise ScreenError(f"{screen['name']} is still loading its page.")

        def draw() -> bytes:
            image = Image.fromarray(last)
            if wide and image.width > wide:
                image = image.resize((wide, max(1, round(image.height * wide / image.width))))
            out = io.BytesIO()
            image.save(out, "JPEG", quality=80)
            return out.getvalue()
        return await asyncio.to_thread(draw)

    async def describe(self) -> list[dict]:
        out = []
        for sid, screen in self.known.items():
            session, over, view = self.live.get(sid), self._over.get(sid), self._views.get(sid)
            showing = self.wanted(sid) if session else ""
            if session and view and view.house and view.path != "/":
                showing = view.path        # where it was tapped to
            row = {k: v for k, v in screen.items() if k not in ("secret", "device", "opened")}
            row.update(connected=bool(session), showing=showing,
                       showing_title=await self.title(showing) if showing else "",
                       home_title=await self.title(screen["home"]) if screen["home"] else "",
                       until=over.get("until", 0) if over and session else 0,
                       temporary=bool(over and session),
                       size=f"{session.width}×{session.height}" if session else "",
                       problem=session.problem if session else "")
            if screen["kind"] == "device":
                row["area"] = self.house.devices.get(screen.get("node"), {}).get("area", "")
            out.append(row)
        return sorted(out, key=lambda r: (not r["connected"], r["name"].lower()))

    def unconnected(self) -> list[dict]:
        """TECHO5 devices with a screen that have never shown a page from here."""
        nodes = {s.get("node") for s in self.known.values()}
        return [{k: d[k] for k in ("node", "name", "area", "online")}
                for d in self.house.devices.values() if d["node"] not in nodes]

    # ------------------------------------------------------------- the clock

    async def tick(self) -> None:
        """Once a second: what is up for a time comes down, a page listed
        with a reload is reloaded, and a page nobody came back to is closed."""
        now = time.time()
        for sid, over in list(self._over.items()):
            if over.get("until") and now >= over["until"]:
                self._over.pop(sid, None)
                self._astray(sid)
                if sid not in self.live:
                    continue
                if over.get("hide"):
                    self._later(self._own(self.known[sid], "dashboard_hide"))
                else:
                    self._changed(sid)
        for sid, session in list(self.live.items()):
            minutes = session.screen.get("return_minutes", 0)
            view = self._views.get(sid)
            if minutes and view and time.monotonic() - session.touched_at > minutes * 60:
                session.touched_at = time.monotonic()
                over = self._over.get(sid)
                strayed = view.house and first_part(view.path) and view.path != view.at
                if not (over and over.get("until")):
                    self._later(self.go_home(sid) if over or strayed else view.unfill())
            page = self.page(view.at[len(WEB):]) if view and view.at.startswith(WEB) else None
            if page and page.get("refresh"):
                if now - max(view.loaded_at, session.since) >= page["refresh"]:
                    view.loaded_at = now
                    self._later(view.reload())
        for sid, left in list(self._parked.items()):
            if now - left > self.keep_s and sid in self._views and sid not in self.live:
                async with self.lock(sid):
                    if sid not in self.live:
                        await self._close(sid)

    def _later(self, coro) -> None:
        async def run() -> None:
            try:
                await coro
            except (HouseError, ChromeError) as err:
                _LOG.warning("%s", err)
        task = asyncio.create_task(run())
        self._soon.add(task)
        task.add_done_callback(self._soon.discard)


def _time(seconds: int) -> str:
    if seconds % 60 == 0:
        minutes = seconds // 60
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    return f"{seconds} second{'s' if seconds != 1 else ''}"
