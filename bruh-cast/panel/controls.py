"""Room controls: screens that draw a room's faders, knob and keys themselves.

The other half is `controls/`, a program that runs on the screen (an Echo Show
running TECHO5, or its Android app) and connects here, on the port a browser
does. It is let in the same way, by the code on its screen, and gets no
picture: it is told its room and how things are, and says what fingers did.
"""
from __future__ import annotations

import asyncio
import functools
import hashlib
import json
import logging
import os
import re
import secrets
import time

import aiohttp
from aiohttp import web

import store
from cameras import Watch
from charts import Charts
from house import House, HouseError
from layout import Layout
from layouts import Layouts, encoded
from line import Line
from rooms import Rooms, doing, state
from screens import WAITING_S

_LOG = logging.getLogger("cast.controls")

GAP = 0.1               # between two commands to one thing: a light takes about that long
MAX_SCREENS = 20
HANG_UP_S = 1.5         # after the controls were opened: they have the screen well within a second
IDLE = (0, 60, 120, 300, 600, 1800)
ADDON_ID = "room-controls"
MEMORY_MB = 100          # what the program holds itself to
HOST = re.compile(r"^(?:[A-Za-z0-9.-]{1,253}|\[[0-9A-Fa-f:]{2,45}\])(?::\d{1,5})?$")
PROGRAMS = os.environ.get("CAST_CONTROLS", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "controls", "dist"))
CAPABILITIES = ["commands", "screen", "panel", "settings"]


class Session:
    def __init__(self, screen: dict, ws: web.WebSocketResponse, hello: dict) -> None:
        self.screen, self.ws = screen, ws
        self.version = str(hello.get("version") or "")[:20]
        self.said: dict[str, dict] = {}         # what it was last told of each thing
        self.room: dict | None = None
        self.about: dict = {}
        self.size = tuple(int(hello.get(k) or 0) for k in ("w", "h")) if str(hello.get("w")).isdigit() else (0, 0)
        self.nudge = asyncio.Event()
        self.opened_at = 0.0                    # when they were last opened in the dashboard's place
        self.up = False                         # somebody has them open now
        self.charts: dict[str, dict] = {}       # what it was last told each chart is of
        self.cameras: Watch | None = None

    @property
    def old(self) -> bool:
        """Its program draws one layout of its own, and knows no file."""
        return self.version.startswith("0.1.")

    def behind(self, layout: Layout) -> bool:
        """Its program cannot draw all of the room's layout."""
        return self.old or layout.new and self.version.startswith("0.2.")


class Controls:
    def __init__(self, house: House, hub, data: str) -> None:
        self.house, self.hub = house, hub
        self._path = os.path.join(data, "secrets", "controls.json")      # it holds each screen's secret's hash
        saved = store.read_json(self._path, {})
        self.known: dict[str, dict] = {s["id"]: s for s in saved.get("screens", []) if s.get("id")}
        self.rooms = Rooms(house, saved.get("rooms", {}))
        self.line = Line(house, self._changed)
        self.layouts = Layouts(house, self.rooms, self.line, data)
        self.charts = Charts(self.line, self.rooms, self._changed)
        self.live: dict[str, Session] = {}
        self._wants: dict[str, dict] = {}       # entity -> what a finger last asked of it
        self._busy: set[str] = set()
        self._tasks: set[asyncio.Task] = set()

    def save(self) -> None:
        store.write_json(self._path, {"screens": list(self.known.values()), "rooms": self.rooms.chosen})

    def _later(self, work) -> None:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # -------------------------------------------------------- letting one in

    def by_secret(self, secret: str) -> dict | None:
        digest = hashlib.sha256(secret.encode()).hexdigest()
        return next((s for s in self.known.values() if secrets.compare_digest(s["secret"], digest)), None)

    async def approve(self, code: str, name: str = "", room: str = "") -> dict | None:
        """The screen waiting with this code, when it is one of these."""
        code = re.sub(r"\D", "", str(code))
        row = self.hub.waiting.get(code)
        if not row or not row.get("controls"):
            return None
        if time.time() - row["seen"] > WAITING_S:
            raise HouseError("No screen is waiting with that code. Check the code on the screen.")
        if len(self.known) >= MAX_SCREENS:
            raise HouseError(f"There are {MAX_SCREENS} room controls already. Remove one first.")
        await self.rooms.learn(3)
        if room and room not in self.rooms.known:
            room = self.rooms.area_named(room)
            if not room:
                raise HouseError("Home Assistant has no such room.")
        device = self.house.device_named(row["name"])
        room = room or self.rooms.area_named((device or {}).get("area", ""))
        del self.hub.waiting[code]
        screen = {"id": secrets.token_hex(6), "name": " ".join(str(name or row["name"]).split())[:40],
                  "device": row["name"], "room": room, "idle": 300, "back": True, "secret": row["secret"],
                  "added": int(time.time())}
        self.known[screen["id"]] = screen
        self.save()
        _LOG.info("Room controls on %s were let in", screen["name"])
        return screen

    def find(self, sid: str) -> dict:
        if sid not in self.known:
            raise HouseError("There are no such room controls.")
        return self.known[sid]

    async def set(self, sid: str, changes: dict) -> dict:
        screen = self.find(sid)
        await self.rooms.learn()
        if "room" in changes:
            if changes["room"] not in self.rooms.known:
                raise HouseError("Home Assistant has no such room.")
            screen["room"] = changes["room"]
        if "idle" in changes:
            if changes["idle"] not in IDLE:
                raise HouseError("Pick one of the times.")
            screen["idle"] = int(changes["idle"])
        if "back" in changes:
            screen["back"] = bool(changes["back"])
        for key in ("card", "first"):
            if key in changes:
                screen[key] = bool(changes[key])
        if "name" in changes:
            screen["name"] = " ".join(str(changes["name"]).split())[:40] or screen["name"]
        self.save()
        self._rewatch()
        self._changed(None)
        return screen

    async def remove(self, sid: str) -> dict:
        screen = self.find(sid)
        del self.known[sid]
        self.save()
        if sid in self.live:
            await self.live[sid].ws.close()
        return screen

    async def choose(self, room: str, wanted) -> None:
        await self.rooms.learn(3)
        self.rooms.choose(room, wanted)
        self.save()
        self._rewatch()
        self._changed(None)

    async def describe(self) -> dict:
        if self.known:
            try:
                await self.rooms.learn()
            except HouseError:
                pass
        rows = []
        for sid, s in self.known.items():
            live = self.live.get(sid)
            rows.append({k: s[k] for k in ("id", "name", "room", "idle", "back")} | {
                "card": s.get("card", False), "first": s.get("first", False),
                "connected": bool(live), "version": live.version if live else "", "old": bool(live and self._behind(live)),
                "problem": self.layouts.problems.get(s["room"], "")})
        return {"screens": sorted(rows, key=lambda r: r["name"].lower()),
                "rooms": self.rooms.names(), "install": self.install()}

    # ---------------------------------------------------------- how it looks

    def layout(self, session: Session) -> Layout:
        """What this screen has: the room's layout, as the time of day has it."""
        area, (theme, part) = session.screen["room"], self._part()
        if session.old:
            return self.layouts.make(area, "", theme, part, True)
        made = self.layouts.of(area, theme, part)
        if made.wants:
            self._later(self._find(set(made.wants)))
        return self.layouts.make(area, "", theme, part, True) if session.behind(made) else made

    def _behind(self, session: Session) -> bool:
        """Whether its program has to be updated to show the room's own layout."""
        area = session.screen["room"]
        try:
            return session.old or bool(area) and session.behind(self.layouts.of(area, *self._part()))
        except HouseError:
            return session.old

    async def _find(self, icons: set[str]) -> None:
        try:
            await self.layouts.find(icons)
            self._changed(None)
        except HouseError as err:
            _LOG.warning("%s", err)

    def look(self) -> None:
        """Once a second: a file somebody wrote is on its screens at once."""
        if any([self.layouts.look(a) for a in {s.screen["room"] for s in self.live.values()} if a]):
            self._rewatch()
            self._changed(None)

    def _room(self, name: str) -> str:
        """A room by its id, its name, or the name of a screen in it."""
        name = str(name or "").strip()
        screens = [s for s in self.known.values() if s["room"]]
        if not name and len({s["room"] for s in screens}) == 1:
            return screens[0]["room"]
        found = name if name in self.rooms.known else self.rooms.area_named(name) or next(
            (s["room"] for s in screens if s["name"].lower() == name.lower()), "")
        if not found:
            raise HouseError("Which room? There are " + ", ".join(r["name"] for r in self.rooms.names()) + ".")
        return found

    async def design(self, data: dict) -> dict:
        """A room's layout: get it, try one, save one, change a few words of it, undo, or go back to the standard one."""
        await self.rooms.learn(3)
        area, do = self._room(data.get("room", "")), str(data.get("do") or "get")
        name, theme = self.rooms.known[area]["name"], str(data.get("look") or "") or self._part()[0]
        text = data.get("text") if isinstance(data.get("text"), str) else ""
        if do == "change":
            text, old, new = self.layouts.text(area), str(data.get("old") or ""), str(data.get("new") or "")
            if not old or text.count(old) != 1:
                raise HouseError(f"`old` is in the layout {text.count(old) if old else 0} times. It has to be there "
                                 "once, exactly as it is written.")
            text = text.replace(old, new)
        elif do in ("try", "save") and not text.strip():
            raise HouseError("Send the whole layout as `text`.")
        said = {"get": "", "try": "This is how it would look. Nothing is saved."}.get(do)
        if do in ("save", "change"):
            await self.layouts.save(area, text)
            said = f"{name}'s layout is saved" + (", and its screens show it." if any(
                s.screen["room"] == area and not self._behind(s) for s in self.live.values()) else ". No screen in it is connected.")
        elif do == "undo":
            self.layouts.undo(area)
            said = f"{name}'s layout is as it was before the last change."
        elif do == "standard":
            await self.layouts.save(area, "")
            said = f"{name} has the standard layout again. Undo brings back the one it had."
        elif said is None:
            raise HouseError("Use get, try, save, change, undo or standard.")
        if do not in ("get", "try"):
            self._rewatch()
            self._changed(None)
        part = self._part()[1]
        made = await self.layouts.tried(area, text, theme, part) if do == "try" else self.layouts.of(area, theme, part)
        if made.wants:
            await self.layouts.find(set(made.wants))
            made = self.layouts.of(area, theme, part)
        page = int(data.get("page") or 1)
        size = next((s.size for s in self.live.values() if s.screen["room"] == area and min(s.size) >= 200), (1280, 800))
        out = {"message": said, "room": area, "own": bool(self.layouts.own(area)), "undo": self.layouts.undoes(area),
               "pages": [p["name"] for p in made.room["pages"]], "problem": self.layouts.problems.get(area, ""),
               "file": self.layouts.path(area),
               "picture": encoded(await self.layouts.picture(area, made, page, size, self._now(), await self._charts(made)))}
        if do != "try":
            out["text"] = self.layouts.text(area)
        if do == "get":
            out |= {"guide": guide(), "may_use": self.rooms.allowed(area),
                    "old_program": [s.screen["name"] for s in self.live.values() if s.screen["room"] == area and self._behind(s)]}
        return out

    def install(self) -> str:
        """The address to give a device's setup page."""
        have = self.house.viewer_url and any(os.path.exists(os.path.join(PROGRAMS, f"roomcontrols-{a}")) for a in ("arm", "arm64"))
        return f"{self.house.device_url}/techo5/{ADDON_ID}.json" if have else ""

    # ----------------------------------------------------------- telling them

    def _part(self) -> tuple[str, str]:
        """The theme, and which part of the day it is."""
        at = time.localtime()
        dark = (self.line.states.get("sun.sun") or {}).get("s") == "below_horizon"
        hour = at.tm_hour
        theme = "night" if hour >= 22 or hour < 6 else "evening" if dark else "day"
        part = ("night" if hour >= 21 or hour < 5 else "morning" if hour < 11
                else "evening" if hour >= 17 or dark else "day")
        return theme, part

    def _now(self) -> dict:
        at = time.localtime()
        return {"clock": self.rooms.clock(at), "half": self.rooms.half(at), "date": self.rooms.date(at)}

    async def _charts(self, layout: Layout) -> dict:
        """What its charts are drawn from, for a picture."""
        if layout.charts and self.line.up:
            try:
                await asyncio.wait_for(self.charts.refresh(list(layout.charts.values())), 20)
            except asyncio.TimeoutError:
                pass
        return {k: data for k, spec in layout.charts.items() if (data := self.charts.of(spec))}

    def _rewatch(self) -> None:
        wanted = {"sun.sun"} if self.live else set()
        for session in self.live.values():
            try:
                wanted |= self.layout(session).watched if session.screen["room"] else set()
            except HouseError:
                continue
        self.line.watch(wanted)

    def _changed(self, _entities) -> None:
        for session in self.live.values():
            session.nudge.set()

    async def _tell(self, session: Session) -> None:
        """What is new for this screen, in one message."""
        out: dict = {}
        theme, part = self._part()
        about = {**self._now(), "idle": session.screen["idle"],
                 "card": session.screen.get("card", False), "house": self.line.up}
        try:
            layout = self.layout(session) if session.screen["room"] else None
            room = layout and layout.room
            if room and session.old:
                room = self.rooms.shown(session.screen["room"], theme, part)
        except HouseError:
            layout = room = None
        if room is None and self.rooms.known:
            about["problem"] = "Pick this screen's room in BRUH Cast."
            session.room, session.said = None, {}
        elif room != session.room:
            out["room"] = session.room = room
            session.said, session.charts = {}, {}
        out |= {k: v for k, v in about.items() if session.about.get(k) != v}
        session.about = about
        if room and self.line.up:
            fresh = {e: s for e, s in layout.states(self.line.states).items() if session.said.get(e) != s}
            if fresh:
                out["states"] = fresh
                session.said.update(fresh)
        if room and session.up and layout.charts and self.line.up:
            self._later(self.charts.refresh(list(layout.charts.values())))
        for key, spec in layout.charts.items() if room else ():
            data = self.charts.of(spec)
            if data and session.charts.get(key) is not data:
                out.setdefault("charts", {})[key] = session.charts[key] = data
        if out:
            await session.ws.send_json(out)

    async def _keep(self, session: Session) -> None:
        while True:
            session.nudge.clear()
            try:                                # a room's names and things, now and then, or as soon as they can be had
                await self.rooms.learn(600 if self.rooms.known else 5)
                self._rewatch()
            except HouseError as err:
                _LOG.warning("%s", err)
            await self._tell(session)
            try:                                # the clock, and the time of day, move by themselves
                await asyncio.wait_for(session.nudge.wait(), 60 - time.time() % 60 + 0.05)
                await asyncio.sleep(0.02)       # things that change together are told together
            except asyncio.TimeoutError:
                pass

    # ------------------------------------------------------ what a finger did

    def asked(self, session: Session, line: dict) -> None:
        """One thing a screen asks for. Its room's own things, or nothing."""
        if line.get("gone") == "voice":
            if session.screen.get("back", True):
                self._later(self._return(session))
            return
        if "up" in line:
            session.up = line["up"] is True
            session.nudge.set()
            return
        if "got" in line:
            if session.cameras:
                session.cameras.got()
            return
        entity = str(line.get("id") or "")
        if not session.screen["room"]:
            return
        layout = self.layout(session)
        if "watch" in line:
            session.cameras = session.cameras or Watch(self.house, session.ws.send_bytes)
            session.cameras.look(line["watch"], layout.cameras)
            return
        if line.get("press"):
            if entity not in layout.presses:
                raise HouseError("That is not in this room.")
            self._later(self._press(session, layout.presses[entity]))
            return
        if entity not in layout.moves:
            raise HouseError("That is not in this room.")
        want = {k: line[k] for k in ("v", "w", "lo", "hi", "to", "mode") if line.get(k) not in (None, "")}
        if entity.startswith("climate.") and len(want.keys() & {"mode", "to", "lo", "v"}) > 1:
            raise HouseError("That was not understood.")
        doing(entity, want, self.line.states.get(entity))     # refused here, before it is kept
        # Only the newest place of a finger counts, so a slow light is never behind it.
        if entity.startswith("climate."):       # a mode or its temperatures, never half of each
            self._wants[entity] = want
        else:
            self._wants.setdefault(entity, {}).update(want)
        if entity not in self._busy:
            self._busy.add(entity)
            self._later(self._drive(session, entity))

    async def _drive(self, session: Session, entity: str) -> None:
        try:
            while want := self._wants.pop(entity, None):
                began = time.monotonic()
                for action, data in doing(entity, want, self.line.states.get(entity)):
                    await self.line.call(action, entity, **data)
                await asyncio.sleep(max(0, GAP - (time.monotonic() - began)))
        except HouseError as err:
            self._wants.pop(entity, None)
            await self._sorry(session, entity, err)
        finally:
            self._busy.discard(entity)

    async def _press(self, session: Session, what: tuple) -> None:
        """What the layout says a key does; `now` is the one that changes with the day."""
        try:
            if what[0] != "now":
                await self.line.call(what[0], what[1], **what[2])
                return
            plan = self.rooms.plan(session.screen["room"])
            now = self.rooms.now(plan, self._part()[1])
            if not now:
                return
            work = [self._run(now["run"])] if now["run"] else []
            shut = {"v": 100 if now["blinds"] == "close" else 0}
            for row in plan["blinds"] if now["blinds"] else []:
                for action, data in doing(row["id"], shut, self.line.states.get(row["id"])):
                    work.append(self.line.call(action, row["id"], **data))
            for result in await asyncio.gather(*work, return_exceptions=True):
                if isinstance(result, Exception):
                    raise result
        except HouseError as err:
            await self._sorry(session, "", err)

    async def _run(self, entity: str) -> None:
        await self.line.call(f"{entity.split('.')[0]}.turn_on", entity)

    async def _sorry(self, session: Session, entity: str, err: Exception) -> None:
        """It did not happen: say so, and put the control back where it is."""
        _LOG.warning("%s: %s", session.screen["name"], err)
        out: dict = {"note": str(err)[:120]}
        if entity:
            out["states"] = {entity: state(entity, self.line.states.get(entity))}
        try:
            await session.ws.send_json(out)
        except (ConnectionError, RuntimeError):
            pass

    async def instead(self, name: str, path: str = "") -> bool:
        """A finger asked this device for its dashboard. Opens its room
        controls in that place, where somebody chose that; False if not."""
        row = self.house.device_named(name)
        for session in self.live.values():
            mine = session.screen
            if mine.get("first") and mine["room"] and (
                    mine["device"] == name or (row and self.house.device_named(mine["device"]) == row)):
                break
        else:
            return False
        if time.monotonic() - session.opened_at < 3:    # it did not take: the dashboard, then
            return False
        session.opened_at = time.monotonic()
        if not await self._return(session):
            return False
        if row:     # or the dashboard would be under them when they close, and open them again
            try:
                await self.house.device(row["node"], "dashboard_hide")
            except HouseError as err:
                _LOG.warning("%s kept its dashboard open: %s", mine["name"], err)
            self._later(self._hang_up(row["node"], path))
        return True

    async def _hang_up(self, node: str, path: str) -> None:
        """The device keeps the connection for a minute after its page went, and
        a swipe in that minute is not a new one, so nobody here would know of
        it. A view asked for and put away again makes it let go. It draws
        nothing meanwhile: by now the controls have its screen."""
        await asyncio.sleep(HANG_UP_S)
        if time.monotonic() - self.house.showed.get(node, float("-inf")) < HANG_UP_S:
            return              # somebody had it show something since
        try:
            await self.house.device(node, "dashboard_show_view", path=path.strip("/") or "lovelace/0", mode="")
            await self.house.device(node, "dashboard_hide")
        except HouseError as err:
            _LOG.warning("%s kept its connection: %s", node, err)
        finally:
            self.house.showed.pop(node, None)       # nothing was shown: the next swipe is a finger's

    async def _return(self, session: Session) -> bool:
        """Talking to a TECHO5 device takes the screen from its add-ons, and
        only somebody's asking gives it back. The device makes a button of the
        add-on's `open`; pressed now, it opens when the talking is over."""
        try:
            devices, listed = await self.house.ask({"type": "config/device_registry/list"},
                                                   {"type": "config/entity_registry/list_for_display"})
            plain = lambda s: re.sub(r"[^a-z0-9]+", "", str(s).lower())  # noqa: E731
            mine = {d["id"] for d in devices or [] if plain(session.screen["device"]) in (
                plain(d.get("name")), plain(d.get("name_by_user")))}
            for row in (listed or {}).get("entities") or []:
                if row.get("di") in mine and re.fullmatch(r"button\.\w+_room_controls_open", row.get("ei", "")):
                    await self.house.call("button", "press", {"entity_id": row["ei"]})
                    return True
            _LOG.info("%s has no button that opens its controls", session.screen["name"])
        except HouseError as err:
            _LOG.warning("%s did not open its controls: %s", session.screen["name"], err)
        return False

    # ---------------------------------------------------------- a connection

    async def serve(self, ws: web.WebSocketResponse) -> None:
        try:
            hello = json.loads((await ws.receive(timeout=10)).data)
            secret = str(hello["secret"])
        except (TypeError, ValueError, KeyError):
            return
        if not 32 <= len(secret) <= 128:
            return
        told = ""
        while not (screen := self.by_secret(secret)):
            try:
                code = self.hub.ask_in(secret, str(hello.get("name") or "Room controls"))
                self.hub.waiting[code]["controls"] = True
                said = {"code": code}
            except HouseError as err:
                said = {"problem": str(err)}
            if str(said) != told:
                told = str(said)
                await ws.send_json({**said, "house": True})
            try:                                # nothing it says means anything yet
                while (await ws.receive(timeout=2)).type == aiohttp.WSMsgType.TEXT:
                    pass
                return
            except asyncio.TimeoutError:
                continue
        session = Session(screen, ws, hello)
        if old := self.live.get(screen["id"]):
            await old.ws.close()
        self.live[screen["id"]] = session
        _LOG.info("Room controls on %s connected", screen["name"])
        keep = None
        try:
            self._rewatch()
            keep = asyncio.create_task(self._keep(session))
            keep.add_done_callback(lambda t: t.cancelled() or t.exception() and self._later(ws.close()))
            async for message in ws:
                if message.type != aiohttp.WSMsgType.TEXT:
                    continue
                try:
                    line = json.loads(message.data)
                    if isinstance(line, dict):
                        self.asked(session, line)
                except HouseError as err:
                    await self._sorry(session, "", err)
                except (ValueError, TypeError):
                    continue
        finally:
            if keep:
                keep.cancel()
            if session.cameras:
                session.cameras.close()
            if self.live.get(screen["id"]) is session:
                del self.live[screen["id"]]
                _LOG.info("Room controls on %s went away", screen["name"])
                self._rewatch()


# -- the program, for a TECHO5 device to install -------------------------------

@functools.lru_cache
def guide() -> str:
    """How a layout is written, for whoever writes one."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "layout_guide.md"), encoding="utf-8") as fh:
        return fh.read()


def _version() -> str:
    try:
        with open(os.path.join(PROGRAMS, "VERSION"), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return "0.0.0"


def manifest(host: str) -> bytes:
    """addon.json, which tells the program where it was installed from."""
    return json.dumps({
        "id": ADDON_ID, "version": _version(), "command": ["roomcontrols"], "args": ["-cast", host],
        "ports": [], "root": False, "memory_mb": MEMORY_MB, "api": 1, "capabilities": CAPABILITIES,
        "commands": [{"name": "open"}, {"name": "close"}],
        "settings": {"fields": [{"key": "address", "label": "BRUH Cast's address, if it moved", "type": "string", "max": 200}]},
    }, indent=1).encode()


def _pin(url: str, body: bytes) -> dict:
    return {"url": url, "sha256": hashlib.sha256(body).hexdigest(), "size": len(body)}


@functools.lru_cache
def binary(arch: str) -> bytes:
    try:
        with open(os.path.join(PROGRAMS, f"roomcontrols-{arch}"), "rb") as fh:
            return fh.read()
    except OSError:
        return b""


async def program(request: web.Request) -> web.Response:
    """The entry a device's "Install your own add-on" asks for, and what it names."""
    host, name = request.host, request.match_info["name"]
    base = f"http://{host}/techo5/"
    if request.path.startswith("/api/ha/"):         # through Home Assistant: asked for there, and Cast is here
        host = request.app["cast"].house.viewer_url.removeprefix("http://")
        at = request.query.get("at", "")
        base = f"http://{at}/api/bruh_cast/techo5/" if HOST.match(at) else ""
    if not HOST.match(host) or not base:
        raise web.HTTPNotFound

    if name in ("roomcontrols-arm", "roomcontrols-arm64"):
        body = await asyncio.to_thread(binary, name.rsplit("-", 1)[1])
        if body:
            return web.Response(body=body, content_type="application/octet-stream")
    elif name == "addon.json":
        return web.Response(body=manifest(host), content_type="application/json")
    elif name == f"{ADDON_ID}.json":
        binaries = {}
        for arch in ("arm", "arm64"):
            if body := await asyncio.to_thread(binary, arch):
                binaries[arch] = _pin(f"{base}roomcontrols-{arch}", body)
        if binaries:
            entry = {
                "id": ADDON_ID, "name": "Room controls", "author": "BRUH Automation",
                "summary": "A room's lights, fan, blinds and scenes as faders, a knob and keys.",
                "repo": "https://github.com/bruhautomation/BRUH-HA-Apps", "page": "https://www.bruhautomation.com/bruh-cast/",
                "versions": [{
                    "version": _version(), "requires": ["api1", "screen1", "panel1"], "min_techo5": {"show": "v1.6.90"},
                    "binaries": binaries, "manifest": _pin(f"{base}addon.json", manifest(host)), "ports": [],
                    "root": False, "memory_mb": MEMORY_MB, "disk_mb": 12, "api": 1, "capabilities": CAPABILITIES,
                    "commands": ["open", "close"]}]}
            return web.json_response(entry)
    raise web.HTTPNotFound
