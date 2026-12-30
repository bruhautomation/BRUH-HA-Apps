#!/usr/bin/env python3
"""BRUH Photos' panel and API.

Who may ask what is decided by who is asking:

* The page and everything under `/api/` but `/api/ha/` answers only Home
  Assistant's ingress proxy (172.30.32.2, admins) and the container itself.
  Not even a read is given to another app: what this shows is the family's
  photos and the links to their albums.
* `/api/ha/` answers whoever holds the token in
  `/config/.bruh_photos/api_token`: the `bruh_photos` integration, and so
  Home Assistant's actions. It is told counts, times, folders and settings,
  never a link, and may do what the page does.
"""
from __future__ import annotations

import asyncio
import hmac
import ipaddress
import logging
import os
import sys
import time

import aiohttp
from aiohttp import web
from aiohttp.abc import AbstractAccessLogger

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sources  # noqa: E402
import sync as sync_mod  # noqa: E402
from sources import SourceError  # noqa: E402
from sync import Albums, Refused, in_thread  # noqa: E402

PANEL_DIR = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PANEL_PORT", "8115"))
VERSION = os.environ.get("ADDON_VERSION", "dev")
DATA = os.environ.get("PHOTOS_DATA", "/data")
MEDIA = os.environ.get("PHOTOS_MEDIA", "/media")
TOKEN_FILE = os.environ.get("PHOTOS_TOKEN_FILE", "/config/.bruh_photos/api_token")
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
TICK_S = 30
THUMB_SIDE = 480

_LOG = logging.getLogger("photos")


class QuietAccessLogger(AbstractAccessLogger):
    """Refusals only: the page asks for its state every few seconds."""

    def log(self, request, response, time_taken):  # noqa: D401
        if response.status >= 400 or self.logger.isEnabledFor(logging.DEBUG):
            path = "".join(c if c.isprintable() else "?" for c in request.path)[:120]
            self.logger.log(logging.WARNING if response.status >= 400 else logging.DEBUG, "%s %s -> %s (%.0f ms)",
                            request.method, path, response.status, time_taken * 1000)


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
        sent, want = request.headers.get("Authorization", ""), _token()
        if not want or not hmac.compare_digest(sent.encode(), f"Bearer {want}".encode()):
            return web.json_response({"error": "This needs BRUH Photos' token."}, status=401)
        return await handler(request)
    try:
        peer = ipaddress.ip_address((request.remote or "").split("%")[0])
        peer = getattr(peer, "ipv4_mapped", None) or peer
    except ValueError:
        peer = None
    if peer not in INGRESS_PEERS:
        return web.json_response({"error": "Open Photos from Home Assistant's sidebar."}, status=403)
    return await handler(request)


@web.middleware
async def sentences(request: web.Request, handler):
    try:
        return await handler(request)
    except (Refused, SourceError) as err:
        return web.json_response({"error": str(err)}, status=400)


async def _body(request: web.Request) -> dict:
    try:
        data = await request.json()
    except (ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _albums(request: web.Request) -> Albums:
    return request.app["albums"]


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
    albums = _albums(request)
    try:
        disk = await in_thread(sync_mod.shutil.disk_usage, albums.media)
        free = disk.free
    except OSError:
        free = None
    return web.json_response({"version": VERSION, "now": time.time(), "free": free,
                              "albums": [albums.describe(a) for a in albums.albums.values()]})


async def check(request: web.Request) -> web.Response:
    """What is behind a link, before anything is kept."""
    albums, data = _albums(request), await _body(request)
    kind, link = sources.parse_link(data.get("link"))
    if any(a["link"] == link for a in albums.albums.values()):
        raise Refused("That album is already here.")
    found = await sources.read(albums.session, link)
    videos = sum(1 for i in found.items if i.video)
    return web.json_response({"link": link, "kind": kind, "title": found.title, "videos": videos,
                              "photos": len(found.items) - videos,
                              "folder": sync_mod.suggest_folder(found.title, albums.folders())})


async def add(request: web.Request) -> web.Response:
    albums, data = _albums(request), await _body(request)
    album = albums.add(data.get("link"), data)
    albums.start(album["id"])
    return web.json_response(albums.describe(album))


async def change(request: web.Request) -> web.Response:
    albums = _albums(request)
    album = await albums.change(request.match_info["album"], await _body(request))
    albums.start(album["id"])
    return web.json_response(albums.describe(album))


async def remove(request: web.Request) -> web.Response:
    files = request.query.get("files", "keep")
    if files not in ("keep", "remove"):
        raise Refused("Keep the photos, or remove them?")
    name = await _albums(request).remove(request.match_info["album"], files)
    return web.json_response({"name": name})


async def sync_now(request: web.Request) -> web.Response:
    return web.json_response({"started": _albums(request).start(request.match_info["album"])})


async def stop(request: web.Request) -> web.Response:
    albums = _albums(request)
    album = albums.get(request.match_info["album"])
    await albums.stop(album["id"])
    return web.json_response(albums.describe(album))


def _thumb(source: str, target: str) -> None:
    from PIL import Image, ImageOps
    with Image.open(source) as picture:
        picture.draft("RGB", (THUMB_SIDE * 2, THUMB_SIDE * 2))
        small = ImageOps.exif_transpose(picture)
        small.thumbnail((THUMB_SIDE, THUMB_SIDE))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        scratch = f"{target}.{os.getpid()}.{time.monotonic_ns()}"
        small.convert("RGB").save(scratch, "JPEG", quality=80)
        os.replace(scratch, target)


async def thumb(request: web.Request) -> web.StreamResponse:
    albums = _albums(request)
    album, name = albums.get(request.match_info["album"]), request.match_info["file"]
    # Only a name this app wrote down itself is ever opened.
    known = next((r["file"] for r in albums.items[album["id"]].values() if r["file"] == name), None)
    if known is None:
        return web.json_response({"error": "There is no such photo."}, status=404)
    source = albums.path(album["folder"], known)
    target = os.path.join(albums.data, "thumbs", album["id"], f"{known}.jpg")
    try:
        if not os.path.exists(target) or os.path.getmtime(target) < os.path.getctime(source):
            async with request.app["drawing"]:
                await in_thread(_thumb, source, target)
    except Exception as err:  # noqa: BLE001 - a picture Pillow cannot draw is a gap, not a fault
        _LOG.debug("No small picture of %s: %s", known, err)
        return web.json_response({"error": "This one cannot be shown small."}, status=404)
    return web.FileResponse(target, headers={"Cache-Control": "private, max-age=86400"})


# -- Home Assistant --------------------------------------------------------------

async def ha_summary(request: web.Request) -> web.Response:
    albums, out = _albums(request), []
    for album in albums.albums.values():
        row = albums.describe(album)
        out.append({k: row[k] for k in ("id", "name", "kind", "photo_count", "video_count", "bytes", "folder", "synced",
                                        "problem", "problem_since", "last", "next", "size", "videos", "newest",
                                        "every", "leaving")}
                   | {"syncing": bool(row["doing"]), "doing": row["doing"]})
    return web.json_response({"version": VERSION, "albums": out})


async def ha_sync(request: web.Request) -> web.Response:
    data = await _body(request)
    return web.json_response({"ok": True, "started": _albums(request).start(str(data.get("album") or ""))})


async def ha_action(request: web.Request) -> web.Response:
    """What a Home Assistant action does here, answered in a sentence."""
    albums, data = _albums(request), await _body(request)
    do = str(data.pop("do", ""))
    named = data.pop("album", None)
    if do == "add":
        kind, link = sources.parse_link(data.get("link"))
        if any(a["link"] == link for a in albums.albums.values()):
            raise Refused("That album is already here.")
        found = await sources.read(albums.session, link)
        album = albums.add(link, {"name": found.title or "Album",
                                  "folder": sync_mod.suggest_folder(found.title, albums.folders()), **data})
        albums.start(album["id"])
        videos = sum(1 for i in found.items if i.video)
        photos = len(found.items) - videos
        there = len(found.items) if album["videos"] else photos
        said = (f"{album['name']} is added. It holds {photos} photo{'s' * (photos != 1)} and "
                f"{videos} video{'s' * (videos != 1)}, and {min(album['newest'] or there, there)} of them "
                f"will be copied to media/{album['folder']}.")
        return web.json_response({"id": album["id"], "message": said})
    if do == "sync" and named is None:
        started = [a["name"] for a in list(albums.albums.values()) if albums.start(a["id"])]
        return web.json_response({"message": f"Syncing {', '.join(started)}." if started else
                                  "Every album is already syncing." if albums.albums else "There are no albums yet."})
    album = albums.find(named)
    name = album["name"]
    if do == "sync":
        said = f"Syncing {name}." if albums.start(album["id"]) else f"{name} is already syncing."
    elif do == "stop":
        running = album["id"] in albums.tasks
        await albums.stop(album["id"])
        said = f"Stopped syncing {name}." if running else f"{name} is not syncing."
    elif do == "change":
        if not data:
            raise Refused("Say what to change.")
        await albums.change(album["id"], data)
        albums.start(album["id"])
        said = f"{album['name']} is changed, and is syncing with its new settings."
    elif do == "remove":
        files = data.get("files", "keep")
        if files not in ("keep", "remove"):
            raise Refused("Keep the photos, or remove them?")
        await albums.remove(album["id"], files)
        said = (f"{name} is removed. Its photos stay in media/{album['folder']}." if files == "keep" else
                f"{name} is removed, and its photos are deleted for good in {sync_mod.TRASH_DAYS} days. Until then "
                f"they are in media/{sync_mod.HOME}/{sync_mod.TRASH}.")
    else:
        raise Refused("BRUH Photos has no such action.")
    return web.json_response({"id": album["id"], "message": said})


# -- start -----------------------------------------------------------------------

async def _clock(albums: Albums) -> None:
    tidied = 0.0
    while True:
        try:
            for album_id in albums.due(time.time()):
                albums.start(album_id)
            if time.time() - tidied > 86400:
                tidied = time.time()
                await in_thread(albums.empty_trash)
        except Exception:  # noqa: BLE001 - one bad tick must not end every later sync
            _LOG.exception("The schedule stumbled")
        await asyncio.sleep(TICK_S)


async def _running(app: web.Application):
    async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
        albums = app["albums"] = Albums(DATA, MEDIA, session)
        app["drawing"] = asyncio.Semaphore(2)
        clock = asyncio.create_task(_clock(albums))
        yield
        clock.cancel()
        await asyncio.gather(clock, return_exceptions=True)
        await albums.close()


def make_app() -> web.Application:
    app = web.Application(middlewares=[guard, sentences], client_max_size=256 * 1024)
    for path in STATIC:
        app.router.add_get(path, static)
    app.router.add_get("/api/health", health)
    app.router.add_get("/api/state", state)
    app.router.add_post("/api/check", check)
    app.router.add_post("/api/albums", add)
    app.router.add_post("/api/albums/{album}", change)
    app.router.add_delete("/api/albums/{album}", remove)
    app.router.add_post("/api/albums/{album}/sync", sync_now)
    app.router.add_post("/api/albums/{album}/stop", stop)
    app.router.add_get("/api/albums/{album}/thumb/{file}", thumb)
    app.router.add_get("/api/ha/summary", ha_summary)
    app.router.add_post("/api/ha/sync", ha_sync)
    app.router.add_post("/api/ha/action", ha_action)
    app.cleanup_ctx.append(_running)
    return app


def main() -> None:
    level = os.environ.get("PHOTOS_LOG_LEVEL", "info").upper()
    logging.basicConfig(level=logging.DEBUG if level == "TRACE" else getattr(logging, level, logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    web.run_app(make_app(), host="0.0.0.0", port=PORT, access_log_class=QuietAccessLogger, print=None)


if __name__ == "__main__":
    main()
