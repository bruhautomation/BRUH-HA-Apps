#!/usr/bin/env python3
"""BRUH Cast's panel, its API, and the page a browser screen opens.

Three doors, and each is a different question:

* The panel (this port, 8113) answers Home Assistant's ingress proxy
  (172.30.32.2) and loopback. A GET from the add-ons' network is answered
  too, so brAIn can photograph the page as it does every BRUH panel, but
  never a picture of a screen, the key, or a code that lets a screen in.
* `/api/ha/` on the same port answers whoever holds the token in
  `/config/.bruh_cast/api_token`: the `bruh_cast` integration.
* The viewer (8112, on the house's network) is what a tablet opens. It
  gives anybody the page and nothing else: until an administrator lets that
  browser in by the code on its screen, it is sent no picture and no touch
  of its goes anywhere.

TECHO5 screens come in by a fourth, port 9555, which is devices.py.
"""
from __future__ import annotations

import asyncio
import hmac
import ipaddress
import json
import logging
import os
import signal
import sys

import aiohttp
from aiohttp import web
from aiohttp.abc import AbstractAccessLogger

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from chrome import Chrome, ChromeError  # noqa: E402
from controls import Controls, program  # noqa: E402
from devices import Devices  # noqa: E402
from house import House, HouseError  # noqa: E402
from rooms import LIMITS, PARTS  # noqa: E402
from screens import HALF, PICTURE, Hub, ScreenError, Session, clean_name, sized  # noqa: E402

PANEL_DIR = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PANEL_PORT", "8113"))
VIEWER_PORT = int(os.environ.get("CAST_VIEWER_PORT", "8112"))
SCREEN_PORT = int(os.environ.get("CAST_SCREEN_PORT", "9555"))
AHEAD = 2            # pictures a browser may still have to draw while a page scrolls
VERSION = os.environ.get("ADDON_VERSION", "dev")
DATA = os.environ.get("CAST_DATA", "/data")
TOKEN_FILE = os.environ.get("CAST_TOKEN_FILE", "/config/.bruh_cast/api_token")
INGRESS_PEERS = {ipaddress.ip_address("172.30.32.2"), ipaddress.ip_address("127.0.0.1"),
                 ipaddress.ip_address("::1")}
HASSIO_NETWORK = ipaddress.ip_network("172.30.32.0/23")
STATIC = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "application/javascript"),
    "/controls.js": ("controls.js", "application/javascript"),
    "/changelog.js": ("changelog.js", "application/javascript"),
    "/CHANGELOG.md": ("../CHANGELOG.md", "text/markdown"),
    "/style.css": ("style.css", "text/css"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
}
VIEWER = {
    "/": ("viewer.html", "text/html"),
    "/viewer.js": ("viewer.js", "application/javascript"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
}
# The viewer's page runs its own script and nothing else, in nobody's frame.
VIEWER_HEADERS = {
    "Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
                               "img-src 'self' blob: data:; connect-src 'self' ws: wss:; frame-ancestors 'none'",
}
MAX_VIEWERS = 30          # browsers connected at once, let in or not

_LOG = logging.getLogger("cast")


class QuietAccessLogger(AbstractAccessLogger):
    QUIET = ("/api/state", "/api/health", "/api/ha/summary", "/api/screens/", "/ws", "/controls")

    def log(self, request, response, time_taken):
        if (response.status < 400 and request.path.startswith(self.QUIET)
                and not self.logger.isEnabledFor(logging.DEBUG)):
            return
        path = "".join(ch if ch.isprintable() else "?" for ch in request.path)[:120]
        why = response.get("why") if isinstance(response, web.Response) else ""
        self.logger.log(logging.WARNING if response.status >= 400 else logging.INFO,
                        "%s %s -> %s (%.0f ms)%s", request.method, path, response.status,
                        time_taken * 1000, f": {why}" if why else "")


def _token() -> str:
    try:
        with open(TOKEN_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _error(why, status: int = 400) -> web.Response:
    resp = web.json_response({"error": str(why)}, status=status)
    resp["why"] = str(why)[:300]
    return resp


@web.middleware
async def guard(request: web.Request, handler):
    path = request.path
    if path == "/api/health":
        return await handler(request)
    if path.startswith("/api/ha/"):
        sent, want = request.headers.get("Authorization", ""), _token()
        if not want or not hmac.compare_digest(sent.encode(), f"Bearer {want}".encode()):
            return _error("This needs BRUH Cast's token.", 401)
        return await _answer(request, handler)
    try:
        peer = ipaddress.ip_address((request.remote or "").split("%")[0])
    except ValueError:
        peer = None
    if peer in INGRESS_PEERS:
        return await _answer(request, handler)
    reader = (peer is not None and peer.version == 4 and peer in HASSIO_NETWORK
              and request.method in ("GET", "HEAD") and (path in STATIC or path == "/api/state"))
    if not reader:
        return _error("Open Cast from Home Assistant's sidebar.", 403)
    request["reader"] = True
    return await _answer(request, handler)


async def _answer(request: web.Request, handler):
    """A refusal is a sentence, whichever part refused."""
    try:
        return await handler(request)
    except HouseError as err:
        return _error(err)
    except (ValueError, TypeError) as err:
        _LOG.debug("Not understood: %s", err)
        return _error("That was not understood.")
    except ChromeError as err:
        _LOG.warning("%s", err)
        return _error("The page did not answer. Try again in a moment.", 503)


async def _body(request: web.Request) -> dict:
    try:
        data = await request.json()
    except (ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


class App:
    def __init__(self, session: aiohttp.ClientSession) -> None:
        self.house = House(session, DATA)
        self.chrome = Chrome(os.environ.get("CAST_USER", ""))
        self.hub = Hub(self.house, self.chrome, DATA, float(os.environ.get("CAST_KEEP_MINUTES", "10")))
        self.controls = Controls(self.house, self.hub, DATA)
        self.devices = Devices(self.hub, self.controls.instead)
        self.viewers = 0

    async def clock(self) -> None:
        while True:
            try:
                await self.house.learn()
                await self.hub.tick()
                self.controls.look()
            except (HouseError, ChromeError) as err:
                _LOG.warning("%s", err)
            except Exception:  # noqa: BLE001 - the clock must not stop for one bad second
                _LOG.exception("The clock missed a second")
            await asyncio.sleep(1)

    async def state(self, reader: bool = False) -> dict:
        problem, dashboards = "", []
        if self.house.needs_access:
            problem = "signin"
        else:
            try:
                views = await self.house.views()
                dashboards = [{**p, "path": "/" + key, "views": views.get(key, [])}
                              for key, p in (await self.house.panels()).items()]
            except HouseError as err:
                problem = str(err)
        dashboards.sort(key=lambda d: (d["kind"] not in ("lovelace", "custom"), d["title"].lower()))
        return {
            "version": VERSION, "problem": problem, "screens": await self.hub.describe(),
            "waiting": [] if reader else [
                {**{k: w[k] for k in ("code", "name", "size", "asked")}, "controls": bool(w.get("controls"))}
                for w in self.hub.waiting.values()],
            "devices": self.hub.unconnected(), "pages": self.hub.pages, "dashboards": dashboards,
            "viewer": self.house.viewer_url, "server": self.house.screen_server,
            "controls": await self.controls.describe(),
        }

    async def act(self, action: str, data: dict) -> dict:
        """Everything that changes something, for the page and the integration."""
        hub, screen = self.hub, str(data.get("screen") or "")
        if action == "show":
            said = await hub.show(screen, data.get("target", ""), int(data.get("seconds") or 0))
        elif action in ("go_home", "reload", "hide"):
            said = await getattr(hub, action)(screen)
        elif action == "set":
            changes = data.get("changes")
            if not isinstance(changes, dict) or not changes:
                raise ScreenError("Which setting?")
            row = await hub.set(screen, changes)
            said = f"{row['name']} is set."
        elif action == "remove":
            row = hub.find(screen)
            await hub.remove(row["id"])
            said = f"{row['name']} was removed."
        elif action == "approve" and (row := await self.controls.approve(
                data.get("code", ""), data.get("name", ""), data.get("room", ""))):
            said = f"{row['name']} was let in."
        elif action == "controls_set":
            changes = data.get("changes")
            if not isinstance(changes, dict) or not changes:
                raise ScreenError("Which setting?")
            row = await self.controls.set(str(data.get("id") or ""), changes)
            said = f"{row['name']} is set."
        elif action == "controls_remove":
            row = await self.controls.remove(str(data.get("id") or ""))
            said = f"{row['name']} was removed. Remove the add-on on the device too."
        elif action == "layout":
            return {"ok": True, **await self.controls.design(data)}
        elif action == "controls_room":
            await self.controls.choose(str(data.get("room") or ""), data.get("wanted"))
            said = "The room is set."
        elif action == "approve":
            row = await hub.approve(data.get("code", ""), data.get("name", ""), data.get("target", ""))
            said = f"{row['name']} was let in and is loading its dashboard."
        elif action == "refuse":
            hub.refuse(data.get("code", ""))
            said = "It was turned away."
        elif action == "connect_device":
            said = await hub.connect_device(str(data.get("device") or ""))
        elif action == "set_page":
            page = await hub.set_page(data.get("name", ""), data.get("url", ""), int(data.get("refresh") or 0))
            said = f"{page['name']} can be shown on any screen."
        elif action == "remove_page":
            hub.remove_page(str(data.get("name") or ""))
            said = f"{data.get('name')} was removed."
        else:
            raise ScreenError(f"BRUH Cast cannot do {action[:40]!r}.")
        return {"ok": True, "message": said}


# -- the panel ----------------------------------------------------------------

def _file(name: str, ctype: str, headers: dict) -> web.Response:
    with open(os.path.join(PANEL_DIR, name), "rb") as fh:
        body = fh.read().replace(b"{{VERSION}}", VERSION.encode())
    return web.Response(body=body, content_type=ctype, charset="utf-8" if ctype != "image/svg+xml" else None,
                        headers=headers)


async def static(request: web.Request) -> web.Response:
    return _file(*STATIC[request.path], {"Cache-Control": "no-cache"})


async def health(request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "version": VERSION})


async def state(request: web.Request) -> web.Response:
    return web.json_response(await request.app["cast"].state(bool(request.get("reader"))))


async def room(request: web.Request) -> web.Response:
    """What a room's controls hold, and what they could, for the page."""
    rooms = request.app["cast"].controls.rooms
    area = request.match_info["id"]
    await rooms.learn(3)
    plan = rooms.plan(area)
    now = {part: rooms.now(plan, part) or {"name": "", "run": "", "blinds": ""} for part in PARTS}
    return web.json_response({"plan": plan, "now": now, "choices": rooms.choices(area), "limits": LIMITS,
                              "chosen": area in rooms.chosen})


async def key(request: web.Request) -> web.Response:
    app: App = request.app["cast"]
    return web.json_response({"key": app.hub.key, "server": app.house.screen_server})


async def picture(request: web.Request) -> web.Response:
    app: App = request.app["cast"]
    wide = min(max(int(request.query.get("w", 0)), 0), 4096)
    try:
        body = await app.hub.look(request.query.get("screen") or request.match_info.get("id", ""), wide)
    except HouseError as err:
        return web.json_response({"error": str(err)}, status=404)
    return web.Response(body=body, content_type="image/jpeg", headers={"Cache-Control": "no-store"})


async def act(request: web.Request) -> web.Response:
    data = await _body(request)
    return web.json_response(await request.app["cast"].act(request.match_info["action"], data))


# -- the integration ----------------------------------------------------------

async def ha_summary(request: web.Request) -> web.Response:
    """The integration's poll. It says which TECHO5 devices there are, and is
    told everything the page is, and whether a sign-in is wanted."""
    app: App = request.app["cast"]
    data = await _body(request)
    if "devices" in data:
        app.house.heard(data["devices"])
    said = await app.state()
    said["needs_access"] = app.house.needs_access
    # A code is read off the screen by a person, or it proves nothing: whoever
    # reads this summary (brAIn too) learns only that a browser is asking.
    for row in said["waiting"]:
        row.pop("code", None)
    return web.json_response(said)


async def ha_access(request: web.Request) -> web.Response:
    app: App = request.app["cast"]
    token = str((await _body(request)).get("token") or "")
    if not 20 <= len(token) <= 4000:
        return _error("That is not a sign-in.")
    app.house.give_access(token)
    return web.json_response({"ok": True})


# -- the viewer ---------------------------------------------------------------

async def viewer_file(request: web.Request) -> web.Response:
    return _file(*VIEWER[request.path], VIEWER_HEADERS)


async def viewer_socket(request: web.Request) -> web.StreamResponse:
    """One browser screen. It says who it is with a secret it made up and
    keeps; until that secret is let in it only gets a code to show."""
    app: App = request.app["cast"]
    # Another site's page may not use a browser that was let in.
    if request.headers.get("Origin", "").split("://")[-1] != request.host:
        return _error("Not from here.", 403)
    if app.viewers >= MAX_VIEWERS:
        return _error("Too many screens are connected.", 503)
    ws = web.WebSocketResponse(heartbeat=20, max_msg_size=16384)
    await ws.prepare(request)
    app.viewers += 1
    try:
        await _view(app, ws)
    except (ConnectionError, asyncio.TimeoutError, OSError):
        pass
    finally:
        app.viewers -= 1
        await ws.close()
    return ws


async def _view(app: App, ws: web.WebSocketResponse) -> None:
    try:
        hello = json.loads((await ws.receive(timeout=10)).data)
    except (TypeError, ValueError):
        return
    size = sized(hello) if isinstance(hello, dict) else None
    secret = str(hello.get("secret") or "") if size else ""
    if not 32 <= len(secret) <= 128:
        return
    waited = False
    while not (screen := app.hub.by_secret(secret)):
        waited = True
        try:
            code = app.hub.ask_in(secret, clean_name(hello.get("name"), "Browser"), f"{size[0]}×{size[1]}")
            await ws.send_json({"code": code})
        except ScreenError as err:
            await ws.send_json({"problem": str(err)})
        # Nothing it sends means anything yet, except that it is still there.
        try:
            while True:
                said = await ws.receive(timeout=2)
                if said.type != aiohttp.WSMsgType.TEXT:
                    return
        except asyncio.TimeoutError:
            continue
    await ws.send_json({"in": screen["name"], "new": waited})

    sent = drew = 0
    caught_up = asyncio.Event()

    async def send(kind: int, payload: bytes) -> None:
        nonlocal sent
        sent += kind in (PICTURE, HALF)
        await ws.send_bytes(bytes([kind]) + payload)

    async def room() -> None:
        while sent - drew > AHEAD:
            caught_up.clear()
            try:
                await asyncio.wait_for(caught_up.wait(), 1)
            except asyncio.TimeoutError:
                return

    def end(why: str = "") -> None:
        async def close() -> None:
            await ws.close(code=4001 if why == "elsewhere" else 4000, message=why.encode())
        asyncio.create_task(close())

    async def lines():
        nonlocal drew
        async for message in ws:
            if message.type == aiohttp.WSMsgType.TEXT:
                try:
                    line = json.loads(message.data)
                except ValueError:
                    continue
                if isinstance(line, dict) and line.get("t") == "drew":
                    drew = min(drew + 1, sent)
                    caught_up.set()
                else:
                    yield line

    # A page open since before it said what it drew is not waited for.
    await app.hub.run(Session(screen, *size, send, end, room if hello.get("drew") else None), lines())


async def controls_socket(request: web.Request) -> web.StreamResponse:
    """A screen of room controls. It is a program and not a page, so a
    browser, which always says where its page is from, is turned away."""
    app: App = request.app["cast"]
    if "Origin" in request.headers:
        return _error("Not from a page.", 403)
    if app.viewers >= MAX_VIEWERS:
        return _error("Too many screens are connected.", 503)
    ws = web.WebSocketResponse(heartbeat=20, max_msg_size=4096)
    await ws.prepare(request)
    app.viewers += 1
    try:
        await app.controls.serve(ws)
    except (ConnectionError, asyncio.TimeoutError, OSError):
        pass
    finally:
        app.viewers -= 1
        await ws.close()
    return ws


# -- start --------------------------------------------------------------------

def make_app(cast: App | None = None) -> web.Application:
    app = web.Application(middlewares=[guard], client_max_size=256 * 1024)
    if cast:
        app["cast"] = cast
    for path in STATIC:
        app.router.add_get(path, static)
    app.router.add_get("/api/health", health)
    app.router.add_get("/api/state", state)
    app.router.add_get("/api/key", key)
    app.router.add_get("/api/screens/{id}/picture", picture)
    app.router.add_get("/api/rooms/{id}", room)
    app.router.add_post("/api/do/{action}", act)
    app.router.add_post("/api/ha/summary", ha_summary)
    app.router.add_post("/api/ha/access", ha_access)
    app.router.add_post("/api/ha/do/{action}", act)
    app.router.add_get("/api/ha/picture", picture)
    app.router.add_get("/api/ha/techo5/{name}", program)
    return app


def make_viewer(cast: App | None = None) -> web.Application:
    app = web.Application(client_max_size=1024)
    if cast:
        app["cast"] = cast
    for path in VIEWER:
        app.router.add_get(path, viewer_file)
    app.router.add_get("/ws", viewer_socket)
    app.router.add_get("/controls", controls_socket)
    app.router.add_get("/techo5/{name}", program)
    return app


async def main() -> None:
    level = os.environ.get("CAST_LOG_LEVEL", "info").upper()
    level = {"TRACE": "DEBUG", "NOTICE": "INFO", "FATAL": "CRITICAL"}.get(level, level)
    logging.basicConfig(level=getattr(logging, level, logging.INFO),
                        format="[%(asctime)s] %(levelname)s: %(message)s", datefmt="%H:%M:%S")
    async with aiohttp.ClientSession() as session:
        cast = App(session)
        await cast.house.learn()
        runners = []
        for app, port in ((make_app(cast), PORT), (make_viewer(cast), VIEWER_PORT)):
            runner = web.AppRunner(app, access_log_class=QuietAccessLogger, access_log=_LOG, shutdown_timeout=3)
            await runner.setup()
            await web.TCPSite(runner, os.environ.get("CAST_BIND", "0.0.0.0"), port).start()
            runners.append(runner)
        await cast.devices.start(os.environ.get("CAST_BIND", "0.0.0.0"), SCREEN_PORT)
        clock = asyncio.create_task(cast.clock())
        line = asyncio.create_task(cast.controls.line.run())
        _LOG.info("Ready. Screens connect to %s, and a browser opens %s",
                  cast.house.screen_server or "a port that is not published",
                  cast.house.viewer_url or "a port that is not published")
        stop = asyncio.Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            asyncio.get_running_loop().add_signal_handler(sig, stop.set)
        await stop.wait()
        clock.cancel()
        line.cancel()
        await cast.devices.stop()
        for live in list(cast.hub.live.values()):
            live.end()
        for screen in list(cast.controls.live.values()):
            await screen.ws.close()
        for runner in runners:
            await runner.cleanup()
        await cast.chrome.stop()


if __name__ == "__main__":
    asyncio.run(main())
