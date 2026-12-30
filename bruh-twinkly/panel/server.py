#!/usr/bin/env python3
"""BRUH Twinkly's panel and API.

Who may ask what is decided by who is asking:

* The page (every `/api/` route except `/api/ha/`) answers only Home
  Assistant's ingress proxy (172.30.32.2) and loopback. The port is on the
  add-ons' internal network, where every other add-on can reach it, and the
  page's routes can clear a tree's memory. A GET or HEAD from the hassio
  network (172.30.32.0/23, where the ingress proxy is) is a read and is
  answered too, so brAIn can photograph the page the way the proxy opens
  it, as it does every other BRUH panel; every write stays the proxy's.
  The one POST a reader may send is `/api/render` (`READER_POSTS`): the
  Create tab draws its preview with it, and it only draws pixels in memory
  (no device, file or stored state changes). A reader's render is bounded:
  one at a time, and the bulb count is capped (`MAX_RENDER_LEDS`).
* `/api/ha/` answers anyone holding the token in
  `/config/.bruh_twinkly/api_token`: the `bruh_twinkly` integration, which
  is how automations and brAIn drive the lights.

Writing a look into a tree takes seconds (the tree's Wi-Fi is slow), so
the page's writes are jobs: started, then asked about. The integration's
calls wait for the answer, because an automation wants to know it worked.
"""
from __future__ import annotations

import asyncio
import base64
import hmac
import ipaddress
import logging
import math
import os
import sys
import time
import uuid

from aiohttp import web
from aiohttp.abc import AbstractAccessLogger

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import captions  # noqa: E402
import compose  # noqa: E402
import discovery  # noqa: E402
import effects  # noqa: E402
import looks as looks_mod  # noqa: E402
import trees as trees_mod  # noqa: E402
from twinkly import TwinklyError  # noqa: E402

PANEL_DIR = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PANEL_PORT", "8107"))
VERSION = os.environ.get("ADDON_VERSION", "dev")
DATA = os.environ.get("TWINKLY_DATA", "/data")
TOKEN_FILE = os.environ.get("TWINKLY_TOKEN_FILE", "/config/.bruh_twinkly/api_token")
INGRESS_PEERS = {ipaddress.ip_address("172.30.32.2"), ipaddress.ip_address("127.0.0.1"),
                 ipaddress.ip_address("::1")}
# The hassio bridge: brAIn and the Supervisor. Reads only (see `guard`).
HASSIO_NETWORK = ipaddress.ip_network("172.30.32.0/23")
READ_METHODS = frozenset({"GET", "HEAD"})
# POSTs that write nothing, so a reader may send them: the editor's preview.
READER_POSTS = frozenset({"/api/render"})
MAX_RENDER_LEDS = 2000
STATIC = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "application/javascript"),
    "/changelog.js": ("changelog.js", "application/javascript"),
    "/CHANGELOG.md": ("../CHANGELOG.md", "text/markdown"),
    "/style.css": ("style.css", "text/css"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
}
MAX_JOBS = 30
# How long a preview asked for from Home Assistant (brAIn) keeps playing:
# nobody is there to ping it the way the page does.
PREVIEW_HOLD_S = 120
LOG_LINE = 500          # as much of one sentence as a log line carries
BRAIN_ASK_S = 600       # how often the Supervisor is asked whether brAIn is here
THUMB_LEDS = 90
THUMB_BUDGET = 400
THUMB_FRAMES = 120

_LOG = logging.getLogger("twinkly")


def _for_log(value, limit: int = 120) -> str:
    text = "".join(ch if ch.isprintable() else "?" for ch in str(value))
    return text if len(text) <= limit else text[:limit] + "…"


class QuietAccessLogger(AbstractAccessLogger):
    QUIET = ("/api/state", "/api/health", "/api/jobs/", "/api/ha/summary", "/api/live")

    def log(self, request, response, time_taken):  # noqa: D401
        if (response.status < 400 and request.path.startswith(self.QUIET)
                and not self.logger.isEnabledFor(logging.DEBUG)):
            return
        level = logging.WARNING if response.status >= 400 else logging.INFO
        why = response.get("why")
        self.logger.log(level, "%s %s -> %s (%.0f ms)%s", request.method,
                        _for_log(request.path), response.status, time_taken * 1000,
                        f": {_for_log(why, LOG_LINE)}" if why else "")


def _reason(err: Exception) -> str:
    """Why something was refused, for the log: with the lights' own reply."""
    return err.for_log() if isinstance(err, TwinklyError) else str(err)


def _token() -> str:
    try:
        with open(TOKEN_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


@web.middleware
async def guard(request: web.Request, handler):
    path = request.path
    if path == "/api/health":
        return await handler(request)
    if path.startswith("/api/ha/"):
        sent = request.headers.get("Authorization", "")
        want = _token()
        if not want or not hmac.compare_digest(sent.encode(), f"Bearer {want}".encode()):
            return web.json_response({"error": "This needs BRUH Twinkly's token."}, status=401)
        return await handler(request)
    try:
        peer = ipaddress.ip_address((request.remote or "").split("%")[0])
    except ValueError:
        peer = None
    if peer in INGRESS_PEERS:
        return await handler(request)
    reader = (peer is not None and peer.version == 4 and peer in HASSIO_NETWORK
              and (request.method in READ_METHODS
                   or (request.method == "POST" and path in READER_POSTS)))
    if not reader:
        return web.json_response({"error": "Open BRUH Twinkly from Home Assistant's sidebar."},
                                 status=403)
    request["reader"] = True
    return await handler(request)


def _error(why: str | Exception, status: int = 400, doing: str = "", **extra) -> web.Response:
    """A refusal: the sentence for who asked, and why on its line in the log."""
    resp = web.json_response({"error": str(why), **extra}, status=status)
    resp["why"] = doing + (_reason(why) if isinstance(why, Exception) else why)
    return resp


async def _body(request: web.Request) -> dict:
    try:
        data = await request.json()
    except (ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


class App:
    def __init__(self, session):
        self.session = session
        self.looks = looks_mod.Looks(os.path.join(DATA, "looks.json"))
        self.trees = trees_mod.Trees(os.path.join(DATA, "trees.json"), session, self.looks)
        self.looks.names_on_lights = self.trees.stored_names
        self.jobs: dict[str, dict] = {}
        self.thumbs: dict[str, str] = {}
        self.scan: dict = {"running": False, "found": [], "at": 0}
        self.reader_rendering = False
        self.brain = False  # whether brAIn is installed; Create says it can be asked
        self._brain_at = float("-inf")

    async def ask_for_brain(self) -> None:
        """Look for brAIn again when the last look is old. "I could not ask"
        leaves the answer there was."""
        if time.monotonic() - self._brain_at < BRAIN_ASK_S:
            return
        self._brain_at = time.monotonic()
        here = await discovery.brain_installed(self.session)
        if here is not None:
            self.brain = here

    # -- jobs --

    def job(self, kind: str, tree: trees_mod.Tree, coro_factory, look: str = "") -> dict:
        job_id = uuid.uuid4().hex[:12]
        job = {"id": job_id, "kind": kind, "tree": tree.id, "state": "running",
               "message": "Starting…", "progress": 0.0, "started": time.time()}
        self.jobs[job_id] = job
        while len(self.jobs) > MAX_JOBS:
            self.jobs.pop(next(iter(self.jobs)))

        def progress(message, fraction=None):
            job["message"] = message
            if fraction is not None:
                job["progress"] = float(fraction)

        # Nobody but the page sees how a job ended, so the log says it too.
        doing = f"{kind} {look} on {tree.name}" if look else f"{kind} on {tree.name}"

        async def run():
            try:
                job["message"] = await coro_factory(progress)
                job["state"] = "done"
                job["progress"] = 1.0
                _LOG.info("%s: %s", _for_log(doing), _for_log(job["message"], LOG_LINE))
            except (TwinklyError, ValueError) as err:
                job.update(state="failed", message=str(err))
                if isinstance(err, trees_mod.NeedsRoom):
                    job["needs_room"] = True
                _LOG.warning("%s was refused: %s", _for_log(doing), _for_log(_reason(err), LOG_LINE))
            except Exception as err:  # noqa: BLE001 - the page needs a sentence, the log the trace
                _LOG.exception("Job %s failed", kind)
                job.update(state="failed", message=f"Something went wrong: {err}")
            job["finished"] = time.time()

        asyncio.create_task(run())
        return job

    # -- looks for the page --

    def look_from(self, data) -> dict:
        """A saved look by id, or a draft sent whole from the editor."""
        if isinstance(data, str):
            found = self.looks.get(data)
            if not found:
                raise ValueError("There is no such look.")
            return found
        if isinstance(data, dict):
            if data.get("id") and set(data) <= {"id"}:
                return self.look_from(data["id"])
            look = effects.normalize(data)
            look["name"] = " ".join(str(data.get("name") or "Preview").split())[:40] or "Preview"
            look["id"] = str(data.get("id") or "")
            return look
        raise ValueError("Which look?")

    def thumb(self, look: dict) -> dict:
        key = effects.look_key(look)
        if key not in self.thumbs:
            frames, plan = effects.render(look, effects.Shape(THUMB_LEDS), THUMB_BUDGET)
            step = max(1, math.ceil(len(frames) / THUMB_FRAMES))
            self.thumbs[key] = {
                "fps": round(plan.fps / step, 3),
                "data": base64.b64encode(effects.encode_preview(frames[::step])).decode(),
            }
        return self.thumbs[key]


# -- page routes --------------------------------------------------------------

async def static(request: web.Request) -> web.Response:
    name, ctype = STATIC[request.path]
    path = os.path.join(PANEL_DIR, name)
    with open(path, "rb") as fh:
        body = fh.read()
    if name == "index.html":
        body = body.replace(b"{{VERSION}}", VERSION.encode())
    return web.Response(body=body, content_type=ctype,
                        headers={"Cache-Control": "no-cache"})


async def health(request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "version": VERSION})


async def state(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    force = request.query.get("force") == "1"
    asyncio.create_task(app.ask_for_brain())
    trees = await asyncio.gather(*(app.trees.describe(t, force) for t in app.trees.list()))
    return web.json_response({
        "version": VERSION,
        "trees": trees,
        "looks": [{**_look_row(lk), **app.looks.versions().get(str(lk["id"]), {})} for lk in app.looks.all()],
        "categories": [{"id": c, "label": label} for c, label in looks_mod.CATEGORIES]
                      + [{"id": "mine", "label": "My looks"}],
        "styles": [{"id": k, "label": v["label"], "blurb": v["blurb"], "uses": v["uses"],
                    "spatial": bool(v.get("spatial"))} for k, v in effects.STYLES.items()],
        "arrangements": [{"id": k, "label": v} for k, v in effects.ARRANGEMENTS.items()],
        "scan": app.scan,
        "brain": app.brain,
    })


def _look_row(look: dict) -> dict:
    keys = ("id", "name", "category", "blurb", "preset", *effects.DEFAULT_LOOK.keys())
    row = {k: look.get(k) for k in keys}
    if look.get("style") == compose.STYLE:
        row.update({k: look.get(k) for k in looks_mod.DESCRIBED_KEYS})
        # Its card's tag, as a built-in look's names its style.
        row["motion"] = captions.tag(look)
    return row


def _settings_of(look: dict) -> dict:
    """What a look draws, ready to start another from."""
    out = {k: look[k] for k in effects.DEFAULT_LOOK}
    if look.get("style") == compose.STYLE:
        out.update({k: look[k] for k in looks_mod.DESCRIBED_KEYS})
    return out


async def thumbs(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    out = {}
    for look in app.looks.all():
        out[look["id"]] = await asyncio.to_thread(app.thumb, look)
    return web.json_response({"leds": THUMB_LEDS, "thumbs": out,
                              "shape": effects.Shape(THUMB_LEDS).for_page()["points"]})


async def render(request: web.Request) -> web.Response:
    """The frames the editor previews: exactly what the tree would get.

    Draws in memory and changes nothing, which is why a reader from the
    hassio network may ask for it (`guard`); a reader's renders go one at a
    time, so no other add-on can keep the panel drawing without end.
    """
    app: App = request.app["twinkly"]
    if not request.get("reader"):
        return await _render(app, request)
    if app.reader_rendering:
        return _error("BRUH Twinkly is drawing a preview already. Try again in a moment.", 429)
    app.reader_rendering = True
    try:
        return await _render(app, request)
    finally:
        app.reader_rendering = False


async def _render(app: App, request: web.Request) -> web.Response:
    data = await _body(request)
    try:
        look = app.look_from(data.get("look"))
    except ValueError as err:
        return _error(err)
    tree = None
    if data.get("tree"):
        tree = app.trees.items.get(str(data["tree"]))
    if tree:
        shape = tree.shape
    else:
        try:
            leds = int(data.get("leds") or 250)
        except (TypeError, ValueError):
            return _error("leds is a number of bulbs.")
        shape = effects.Shape(max(1, min(MAX_RENDER_LEDS, leds)))
    budget = effects.DEFAULT_BUDGET
    memory = None
    if tree:
        status = await tree.status()
        memory = status.get("memory")
        budget = tree.budget(memory)
    frames, plan = await asyncio.to_thread(effects.render, look, shape, budget)
    usage = None
    if memory and trees_mod._cap(memory.get("max_capacity")):
        cost = float(tree.settings.get("frame_cost") or 1.0)
        usage = round(100.0 * plan.frames * cost / trees_mod._cap(memory["max_capacity"]), 1)
    return web.json_response({
        "fps": plan.fps, "frames": plan.frames, "leds": shape.n, "seconds": round(plan.seconds, 1),
        "note": plan.note, "usage": usage, "cycle": plan.cycle and round(plan.cycle, 2),
        "data": base64.b64encode(effects.encode_preview(frames)).decode(),
    })


async def tree_detail(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    tree = app.trees.items.get(request.match_info["tree"])
    if not tree:
        return _error("There is no such tree.", 404)
    info = await app.trees.describe(tree)
    info["shape"] = tree.shape.for_page()
    return web.json_response(info)


async def scan(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    if app.scan["running"]:
        return web.json_response(app.scan)
    app.scan = {"running": True, "found": [], "at": time.time(), "added": []}

    async def go():
        try:
            found = await discovery.sweep(app.session)
            added = []
            for item in found:
                tree_id = str(item.get("mac") or "").replace(":", "").lower()
                if tree_id and tree_id in app.trees.items:
                    tree = app.trees.items[tree_id]
                    if tree.host != item["host"]:
                        await app.trees.add(item["host"])
                    else:
                        await app.trees.reread(tree)
                    continue
                try:
                    tree = await app.trees.add(item["host"])
                    added.append(tree.name)
                except TwinklyError as err:
                    _LOG.info("Found %s but could not add it: %s", item["host"], err)
            app.scan.update(found=[f["host"] for f in found], added=added)
        except Exception:  # noqa: BLE001
            _LOG.exception("Scan failed")
        app.scan["running"] = False

    asyncio.create_task(go())
    return web.json_response(app.scan)


async def add_tree(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    data = await _body(request)
    host = str(data.get("host") or "").strip()
    if not host or len(host) > 253 or any(c in host for c in "/ @?#"):
        return _error("Type the light's IP address, like 192.168.1.42.")
    try:
        tree = await app.trees.add(host)
    except TwinklyError as err:
        return _error(f"No Twinkly answered at {host}: {err}")
    return web.json_response(await app.trees.describe(tree, True))


async def remove_tree(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    app.trees.remove(request.match_info["tree"])
    return web.json_response({"ok": True})


def _tree(request) -> trees_mod.Tree:
    app: App = request.app["twinkly"]
    tree = app.trees.items.get(request.match_info["tree"])
    if not tree:
        raise web.HTTPNotFound(text='{"error": "There is no such tree."}', content_type="application/json")
    return tree


async def tree_power(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    tree = _tree(request)
    data = await _body(request)
    job = app.job("power", tree, lambda say: app.trees.power(tree, bool(data.get("on"))))
    return web.json_response(job)


async def tree_brightness(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    tree = _tree(request)
    data = await _body(request)
    try:
        value = max(0, min(100, int(data.get("value"))))
    except (TypeError, ValueError):
        return _error("Brightness is 0 to 100.")
    try:
        message = await app.trees.set_brightness(tree, value)
    except TwinklyError as err:
        return _error(err)
    return web.json_response({"ok": True, "message": message})


async def tree_settings(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    tree = _tree(request)
    data = await _body(request)
    lineup = None
    if "lineup" in data:
        # Which looks to keep, changed one at a time from My lights. Nothing
        # is written to the lights here: the list is used the next time the
        # memory is made room in, or when the person presses Write.
        ids = data["lineup"] if isinstance(data["lineup"], list) else None
        if ids is None or not all(isinstance(x, str) for x in ids):
            return _error("lineup is a list of look ids.")
        found = [app.looks.get(x) for x in dict.fromkeys(ids)]
        if any(lk is None for lk in found):
            return _error("One of those looks no longer exists. Reload the page.")
        if len(found) > trees_mod.MAX_MOVIES:
            return _error(f"A tree keeps at most {trees_mod.MAX_MOVIES} looks.")
        lineup = [lk["id"] for lk in found]
    # Checked first, so a refused request changes nothing.
    if "manage_memory" in data:
        tree.settings["manage_memory"] = bool(data["manage_memory"])
    if lineup is not None:
        tree.settings["lineup"] = lineup
    if "name" in data:
        name = " ".join(str(data["name"] or "").split())[:40]
        if name:
            tree.given_name = name
    app.trees.save()
    return web.json_response(tree.summary())


async def tree_play(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    tree = _tree(request)
    data = await _body(request)
    if isinstance(data.get("movie"), int):
        job = app.job("play", tree, lambda say: app.trees.play_stored(tree, data["movie"]))
        return web.json_response(job)
    try:
        look = app.look_from(data.get("look"))
    except ValueError as err:
        return _error(err)
    if data.get("manage_memory"):
        tree.settings["manage_memory"] = True
        app.trees.save()
    job = app.job("play", tree, lambda say: app.trees.play(tree, look, say), look["name"])
    return web.json_response(job)


async def tree_lineup(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    tree = _tree(request)
    data = await _body(request)
    ids = [str(x) for x in (data.get("looks") or []) if isinstance(x, str)]
    job = app.job("lineup", tree, lambda say: app.trees.write_lineup(tree, ids, say))
    return web.json_response(job)


async def tree_clear(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    tree = _tree(request)
    job = app.job("clear", tree, lambda say: app.trees.clear(tree))
    return web.json_response(job)


async def tree_identify(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    tree = _tree(request)
    try:
        await app.trees.identify(tree)
    except TwinklyError as err:
        return _error(err)
    return web.json_response({"ok": True})


async def live_start(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    tree = _tree(request)
    data = await _body(request)
    try:
        look = app.look_from(data.get("look"))
        info = await app.trees.start_live(tree, look)
    except (ValueError, TwinklyError) as err:
        return _error(err)
    return web.json_response({"ok": True, **info})


async def live_ping(request: web.Request) -> web.Response:
    tree = _tree(request)
    alive = bool(tree.live and not tree.live.done)
    if alive:
        tree.live.touch()
    return web.json_response({"live": alive})


async def live_stop(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    tree = _tree(request)
    await app.trees.stop_live(tree)
    return web.json_response({"ok": True})


async def save_look(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    data = await _body(request)
    try:
        look = app.looks.save(data)
    except ValueError as err:
        return _error(err)
    _LOG.info("Saved %s.", _for_log(look["name"]))
    return web.json_response(_look_row(look))


async def delete_look(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    try:
        app.looks.delete(request.match_info["look"])
    except ValueError as err:
        return _error(err)
    return web.json_response({"ok": True})


async def job_status(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    job = app.jobs.get(request.match_info["job"])
    if not job:
        return _error("That job is gone.", 404)
    return web.json_response(job)


# -- Home Assistant -----------------------------------------------------------

async def ha_summary(request: web.Request) -> web.Response:
    app: App = request.app["twinkly"]
    trees = await asyncio.gather(*(app.trees.describe(t) for t in app.trees.list()))
    return web.json_response({
        "version": VERSION,
        "trees": [_tree_for_ha(t) for t in trees],
        "looks": [{"id": lk["id"], "name": lk["name"]} for lk in app.looks.all()],
    })


def _tree_for_ha(info: dict) -> dict:
    playing = info.get("playing") or {}
    return {
        "id": info["id"], "name": info["name"], "host": info["host"],
        "product": info.get("product"), "leds": info.get("leds"), "profile": info.get("profile"),
        "firmware": info.get("firmware"), "online": info.get("online", False),
        # Shown from an earlier answer: the lights missed the last one.
        "missed": info.get("missed", False),
        "on": info.get("online", False) and info.get("mode") not in ("off", "", None),
        "mode": info.get("mode"), "brightness": info.get("brightness"),
        "playing": playing.get("name"), "look": playing.get("look"),
        "mapped": info.get("mapped"), "error": info.get("error") or "",
    }


async def ha_action(request: web.Request) -> web.Response:
    """One action from the integration, answered with a sentence."""
    app: App = request.app["twinkly"]
    body = await _body(request)
    action = str(body.get("action") or "")
    data = body.get("data") if isinstance(body.get("data"), dict) else {}
    try:
        result = await _do(app, action, data)
    except (TwinklyError, ValueError) as err:
        doing = " ".join(str(x) for x in (action, data.get("name") or data.get("look")) if x) + ": "
        if isinstance(err, trees_mod.NeedsRoom):
            return _error(err, 409, doing, ok=False, needs_room=True)
        return _error(err, 400, doing, ok=False)
    if "message" in result:
        _LOG.info("%s: %s", action, _for_log(result["message"], LOG_LINE))
    return web.json_response({"ok": True, **result})


async def _do(app: App, action: str, data: dict) -> dict:
    trees = app.trees
    if action == "get_status":
        described = await asyncio.gather(*(trees.describe(t) for t in trees.list()))
        return {
            "trees": [_tree_for_ha(t) for t in described],
            "looks": [{"id": lk["id"], "name": lk["name"], "style": lk["style"],
                       "colors": lk["colors"], "description": lk.get("blurb", ""),
                       "built_in": lk.get("preset", False)} for lk in app.looks.all()],
            "styles": {**{k: v["blurb"] for k, v in effects.STYLES.items()},
                       compose.STYLE: "Described: an effect written as layers (see layers)."},
        }
    if action == "play_look":
        tree = trees.get(data.get("tree"))
        ref = str(data.get("look") or "")
        look = app.looks.get(ref)
        if not look:
            close = app.looks.candidates(ref)
            hint = f" Did you mean {', or '.join(close)}?" if close else ""
            raise ValueError(f"There is no look called {ref}.{hint}")
        return {"message": await trees.play(tree, look)}
    if action in ("turn_on", "turn_off"):
        tree = trees.get(data.get("tree"))
        return {"message": await trees.power(tree, action == "turn_on")}
    if action == "set_brightness":
        tree = trees.get(data.get("tree"))
        try:
            value = int(data.get("brightness"))
        except (TypeError, ValueError) as err:
            raise ValueError("brightness is 0 to 100.") from err
        if not 0 <= value <= 100:
            raise ValueError("brightness is 0 to 100.")
        return {"message": await trees.set_brightness(tree, value)}
    if action == "save_look":
        base = {}
        if data.get("based_on"):
            found = app.looks.get(str(data["based_on"]))
            if not found:
                raise ValueError(f"There is no look called {data['based_on']} to start from.")
            base = _settings_of(found)
        if data.get("look"):  # update one of a person's own looks, by id or name
            found = app.looks.get(str(data["look"]))
            if not found or found.get("preset"):
                raise ValueError("Only your own looks can be changed; leave look out to make a new one.")
            base = {**_settings_of(found), "id": found["id"], "name": found["name"]}
        merged = {**base, **{k: v for k, v in data.items()
                            if k in (*effects.DEFAULT_LOOK, *looks_mod.DESCRIBED_KEYS, "name", "blurb")
                            and v not in (None, "")}}
        if data.get("layers") and not data.get("style"):
            merged["style"] = compose.STYLE
        if "kelvin" in data and data["kelvin"] not in (None, ""):
            merged["colors"] = [effects.kelvin_to_hex(float(data["kelvin"]))]
        # Which lights first: a caller told to name them asks again, and a look
        # saved by then would be saved a second time under a new number.
        tree = trees.get(data.get("tree")) if data.get("play") else None
        try:
            saved = app.looks.save(merged)
        except compose.TooFast as err:
            calm = await asyncio.to_thread(compose.soften, merged)
            if not calm:
                raise
            # Never saved changed: the asker hears what would play and decides.
            raise ValueError(f"{err} This version would play: {calm[1]}.") from err
        out = {"look": _look_row(saved), "message": f"Saved {saved['name']}."}
        if tree:
            try:
                out["message"] += " " + await trees.play(tree, saved)
            except TwinklyError as err:
                raise type(err)(f"Saved {saved['name']}, but it is not on the lights. {err}",
                                err.reply) from err
        return out
    if action == "preview_look":
        # Shown on the lights at once over the live preview, nothing written
        # to their memory: a saved look by name, or one described whole.
        tree = trees.get(data.get("tree"))
        ref = data.get("look")
        slowed = ""
        if ref and not data.get("layers"):
            look = app.looks.get(str(ref))
            if not look:
                raise ValueError(f"There is no look called {ref}.")
        else:
            draft = {k: v for k, v in data.items()
                     if k in (*effects.DEFAULT_LOOK, *looks_mod.DESCRIBED_KEYS, "name")}
            if data.get("kelvin") not in (None, ""):
                draft["colors"] = [effects.kelvin_to_hex(float(data["kelvin"]))]
            try:
                look = app.look_from(draft)
            except compose.TooFast:
                # Nothing is kept, so the nearest calm version is shown at once.
                calm = await asyncio.to_thread(compose.soften, draft)
                if not calm:
                    raise
                look = app.look_from({**draft, **calm[0]})
                slowed = f" It was too quick to stay calm as described, so it is shown with {calm[1]}."
        try:
            hold = int(data.get("hold") or PREVIEW_HOLD_S)
        except (TypeError, ValueError) as err:
            raise ValueError(f"hold is seconds from 10 to {trees_mod.LIVE_MAX_S}.") from err
        if not 10 <= hold <= trees_mod.LIVE_MAX_S:
            raise ValueError(f"hold is seconds from 10 to {trees_mod.LIVE_MAX_S}.")
        info = await trees.start_live(tree, look, hold=hold)
        span = f"{hold} seconds" if hold < 90 else f"{round(hold / 60)} minutes"
        return {"message": f"{tree.name} is showing {look['name']} for {span}. Nothing is saved; "
                           f"it goes back to what it was playing after.{slowed}",
                "seconds": round(info["frames"] / max(1, info["fps"]), 1), **info,
                "look": _look_row(look)}
    if action == "stop_preview":
        tree = trees.get(data.get("tree"))
        await trees.stop_live(tree)
        return {"message": f"{tree.name} is back to what it was playing."}
    if action == "delete_look":
        look = app.looks.get(str(data.get("look") or ""))
        if not look:
            raise ValueError("There is no such look.")
        app.looks.delete(look["id"])
        return {"message": f"Deleted {look['name']}."}
    raise ValueError(f"Unknown action {action}.")


# -- start --------------------------------------------------------------------

async def _startup(app_web: web.Application) -> None:
    import aiohttp

    session = aiohttp.ClientSession()
    app = App(session)
    app_web["twinkly"] = app

    async def refresh_all():
        for tree in app.trees.list():
            await app.trees.reread(tree)

    asyncio.create_task(refresh_all())
    asyncio.create_task(app.ask_for_brain())


async def _cleanup(app_web: web.Application) -> None:
    app: App = app_web["twinkly"]
    for tree in app.trees.list():
        tree.stop_asking()
        if tree.live:
            await tree.live.stop(restore=True)
        tree.client.close()
    await app.session.close()


def make_app() -> web.Application:
    app_web = web.Application(middlewares=[guard], client_max_size=1024 * 1024)
    for path in STATIC:
        app_web.router.add_get(path, static)
    r = app_web.router
    r.add_get("/api/health", health)
    r.add_get("/api/state", state)
    r.add_get("/api/thumbs", thumbs)
    r.add_post("/api/render", render)
    r.add_post("/api/scan", scan)
    r.add_post("/api/trees", add_tree)
    r.add_get("/api/trees/{tree}", tree_detail)
    r.add_delete("/api/trees/{tree}", remove_tree)
    r.add_post("/api/trees/{tree}/power", tree_power)
    r.add_post("/api/trees/{tree}/brightness", tree_brightness)
    r.add_post("/api/trees/{tree}/settings", tree_settings)
    r.add_post("/api/trees/{tree}/play", tree_play)
    r.add_post("/api/trees/{tree}/lineup", tree_lineup)
    r.add_post("/api/trees/{tree}/clear", tree_clear)
    r.add_post("/api/trees/{tree}/identify", tree_identify)
    r.add_post("/api/trees/{tree}/live", live_start)
    r.add_post("/api/trees/{tree}/live/ping", live_ping)
    r.add_delete("/api/trees/{tree}/live", live_stop)
    r.add_post("/api/looks", save_look)
    r.add_delete("/api/looks/{look}", delete_look)
    r.add_get("/api/jobs/{job}", job_status)
    r.add_get("/api/ha/summary", ha_summary)
    r.add_post("/api/ha/action", ha_action)
    app_web.on_startup.append(_startup)
    app_web.on_cleanup.append(_cleanup)
    return app_web


def main() -> None:
    level = os.environ.get("TWINKLY_LOG_LEVEL", "info").upper()
    logging.basicConfig(level=logging.DEBUG if level == "TRACE" else getattr(logging, level, logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    web.run_app(make_app(), host="0.0.0.0", port=PORT, access_log_class=QuietAccessLogger,
                print=None)


if __name__ == "__main__":
    main()
