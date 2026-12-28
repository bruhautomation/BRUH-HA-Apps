#!/usr/bin/env python3
"""Boxes' page and API.

Who may ask what is decided by who is asking:

* The page and its routes answer only Home Assistant's ingress proxy
  (172.30.32.2) and loopback. The port is on the apps' internal network,
  where every other app can reach it, and a household's plans and what they
  cost are its own business, so unlike some BRUH panels not even a read is
  answered there.
* `/api/ha/` answers anyone holding the token in `/config/.boxes/api_token`:
  the `boxes` integration, which is how automations, Assist and brAIn read
  and change boxes. It takes only the actions in `store.HA_ACTIONS`.
"""
from __future__ import annotations

import asyncio
import hmac
import ipaddress
import json
import logging
import os
import sys
import zlib

import aiohttp
from aiohttp import web
from aiohttp.abc import AbstractAccessLogger

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import dates  # noqa: E402
import importer  # noqa: E402
from store import HA_ACTIONS, BoxError, Store  # noqa: E402

PANEL_DIR = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PANEL_PORT", "8111"))
VERSION = os.environ.get("ADDON_VERSION", "dev")
DATA = os.environ.get("BOXES_DATA", "/data")
TOKEN_FILE = os.environ.get("BOXES_TOKEN_FILE", "/config/.boxes/api_token")
CORE = "http://supervisor/core/api"
INGRESS_PEERS = {ipaddress.ip_address("172.30.32.2"), ipaddress.ip_address("127.0.0.1"),
                 ipaddress.ip_address("::1")}
STATIC = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "application/javascript"),
    "/changelog.js": ("changelog.js", "application/javascript"),
    "/CHANGELOG.md": ("../CHANGELOG.md", "text/markdown"),
    "/style.css": ("style.css", "text/css"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
}
MAX_IMPORT = 16 * 1024 * 1024
# How often Home Assistant is asked for the time zone, currency, rooms and people.
HOUSE_EVERY_S = 1800
NAMES_TEMPLATE = ("{% set ns = namespace(out=[]) %}{% for a in areas() %}"
                  "{% set ns.out = ns.out + [area_name(a)] %}{% endfor %}"
                  "{{ {'areas': ns.out, 'persons': states.person | map(attribute='name') | list} | to_json }}")

_LOG = logging.getLogger("boxes")
STORE = web.AppKey("store", Store)
HOUSE = web.AppKey("house", dict)


def _for_log(value, limit: int = 120) -> str:
    text = "".join(ch if ch.isprintable() else "?" for ch in str(value))
    return text if len(text) <= limit else text[:limit] + "…"


class QuietAccessLogger(AbstractAccessLogger):
    """The page and the integration poll; a poll that worked is not news."""

    QUIET = ("/api/state", "/api/health", "/api/ha/summary")

    def log(self, request, response, time):
        if (response.status < 400 and request.path.startswith(self.QUIET)
                and not self.logger.isEnabledFor(logging.DEBUG)):
            return
        level = logging.WARNING if response.status >= 400 else logging.INFO
        self.logger.log(level, "%s %s -> %s (%.0f ms)", request.method,
                        _for_log(request.path), response.status, time * 1000)


def _token() -> str:
    try:
        with open(TOKEN_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _error(message: str, status: int = 400) -> web.Response:
    return web.json_response({"error": message}, status=status)


@web.middleware
async def guard(request: web.Request, handler):
    if request.path == "/api/health":
        return await handler(request)
    if request.path.startswith("/api/ha/"):
        want, sent = _token(), request.headers.get("Authorization", "")
        if not want or not hmac.compare_digest(sent.encode(), f"Bearer {want}".encode()):
            return _error("This needs Boxes' token.", 401)
    else:
        try:
            peer = ipaddress.ip_address((request.remote or "").split("%")[0])
        except ValueError:
            peer = None
        if peer not in INGRESS_PEERS:
            return _error("Open Boxes from Home Assistant's sidebar.", 403)
    try:
        return await handler(request)
    except BoxError as err:
        return _error(str(err))


async def _body(request: web.Request) -> dict:
    try:
        data = await request.json()
    except (ValueError, UnicodeDecodeError):
        raise BoxError("That request was not JSON.") from None
    if not isinstance(data, dict):
        raise BoxError("That request was not an object.")
    return data


def _who(request: web.Request) -> str:
    """The Home Assistant user, which the ingress proxy names."""
    return (request.headers.get("X-Remote-User-Display-Name")
            or request.headers.get("X-Remote-User-Name") or "You")


async def static(request: web.Request) -> web.Response:
    name, ctype = STATIC[request.path]
    with open(os.path.join(PANEL_DIR, name), "rb") as fh:
        body = fh.read()
    if name == "index.html":
        body = body.replace(b"{{VERSION}}", VERSION.encode())
    return web.Response(body=body, content_type=ctype, headers={"Cache-Control": "no-cache"})


async def health(_request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "version": VERSION})


async def state(request: web.Request) -> web.Response:
    """Everything the page draws, or only `unchanged` when the page already
    has it: `seen` is the revision, the day and the house it last drew."""
    store = request.app[STORE]
    house = request.app[HOUSE]
    seen = (f"{store.rev()}.{dates.today().isoformat()}."
            f"{zlib.crc32(json.dumps(house, sort_keys=True).encode())}")
    if request.query.get("seen") == seen:
        return web.json_response({"unchanged": True})
    data = await asyncio.to_thread(store.state)
    return web.json_response({**data, "seen": seen, "house": house,
                              "version": VERSION})


async def act(request: web.Request) -> web.Response:
    data = await _body(request)
    action = str(data.pop("action", ""))
    if action == "import":
        raise BoxError("A file is imported through /api/import.")
    result = await asyncio.to_thread(request.app[STORE].act, action, data, _who(request))
    return web.json_response(result)


async def import_file(request: web.Request) -> web.Response:
    """A file's text. Without `go` this only says what is in it."""
    data = await _body(request)
    store = request.app[STORE]
    parsed = await asyncio.to_thread(importer.read, str(data.get("text") or ""))
    if not data.get("go"):
        here = {b["id"] for b in store.boxes()}
        return web.json_response(importer.preview(parsed, here))
    result = await asyncio.to_thread(
        store.act, "import", {**parsed, "replace": bool(data.get("replace"))}, _who(request))
    return web.json_response(result)


async def export_file(request: web.Request) -> web.Response:
    kind = "csv" if request.query.get("format") == "csv" else "json"
    data = await asyncio.to_thread(request.app[STORE].state)
    text = importer.to_csv(data) if kind == "csv" else importer.to_json(data)
    name = f"boxes-{dates.today().isoformat()}.{kind}"
    return web.Response(text=text, content_type="text/csv" if kind == "csv" else "application/json",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})


async def ha_summary(request: web.Request) -> web.Response:
    data = await asyncio.to_thread(request.app[STORE].summary)
    return web.json_response({**data, "version": VERSION,
                              "currency": request.app[HOUSE].get("currency")})


async def ha_act(request: web.Request) -> web.Response:
    data = await _body(request)
    action = str(data.get("action") or "")
    if action not in HA_ACTIONS:
        raise BoxError(f"Boxes does not take “{_for_log(action, 40)}” from Home Assistant.")
    who = _for_log(data.get("who") or "Home Assistant", 60)
    result = await asyncio.to_thread(request.app[STORE].act, action, data.get("data"), who)
    return web.json_response(result)


# -- what Home Assistant knows about the house -------------------------------

async def _ask_house(session: aiohttp.ClientSession, house: dict) -> None:
    headers = {"Authorization": f"Bearer {os.environ.get('SUPERVISOR_TOKEN', '')}"}
    async with session.get(f"{CORE}/config", headers=headers) as answer:
        answer.raise_for_status()
        config = await answer.json()
    if config.get("time_zone"):
        dates.set_zone(config["time_zone"])
    house["currency"] = config.get("currency") or "USD"
    async with session.post(f"{CORE}/template", headers=headers,
                            json={"template": NAMES_TEMPLATE}) as answer:
        answer.raise_for_status()
        names = json.loads(await answer.text())
    house["areas"] = sorted(names["areas"], key=str.lower)
    house["persons"] = sorted(names["persons"], key=str.lower)


async def house_loop(app: web.Application):
    """Ask at once and then now and then. Core may still be starting, so a
    first failure is tried again soon rather than in half an hour."""
    async def run():
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            known = False
            while True:
                try:
                    await _ask_house(session, app[HOUSE])
                    known = True
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
                    _LOG.debug("Home Assistant did not answer: %s", err)
                await asyncio.sleep(HOUSE_EVERY_S if known else 30)

    task = asyncio.create_task(run()) if os.environ.get("SUPERVISOR_TOKEN") else None
    yield
    if task:
        task.cancel()
    app[STORE].close()


def make_app(store: Store) -> web.Application:
    app = web.Application(middlewares=[guard], client_max_size=MAX_IMPORT)
    app[STORE] = store
    # No currency until Home Assistant has said which: its own card and sensor know it.
    app[HOUSE] = {"currency": None, "areas": [], "persons": []}
    for path in STATIC:
        app.router.add_get(path, static)
    app.router.add_get("/api/health", health)
    app.router.add_get("/api/state", state)
    app.router.add_post("/api/act", act)
    app.router.add_post("/api/import", import_file)
    app.router.add_get("/api/export", export_file)
    app.router.add_get("/api/ha/summary", ha_summary)
    app.router.add_post("/api/ha/act", ha_act)
    app.cleanup_ctx.append(house_loop)
    return app


def main() -> None:
    level = {"trace": "DEBUG", "notice": "INFO", "fatal": "CRITICAL"}.get(
        os.environ.get("BOXES_LOG_LEVEL", "info").lower(),
        os.environ.get("BOXES_LOG_LEVEL", "info").upper())
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if os.environ.get("TZ"):
        dates.set_zone(os.environ["TZ"])
    os.makedirs(DATA, exist_ok=True)
    store = Store(os.path.join(DATA, "boxes.db"))
    _LOG.info("Boxes %s: %d boxes, listening on port %d", VERSION, len(store.boxes()), PORT)
    web.run_app(make_app(store), host="0.0.0.0", port=PORT, print=None,
                access_log_class=QuietAccessLogger)


if __name__ == "__main__":
    main()
