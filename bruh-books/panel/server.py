#!/usr/bin/env python3
"""BRUH Books' page and API.

One server answers two doors:

* the house's network, on the published port (http://<home assistant>:8109):
  anyone at home may look at the shelf, read, and say how far they got.
  Nothing on this door changes the library.
* Home Assistant's sidebar (ingress, which arrives from 172.30.32.2 once
  Home Assistant has checked who is asking): the same, plus `/api/manage/`:
  add a book, rename one, move it between shelves, fix a video's pages,
  remove one.

`manage_from_network` (off unless the owner turns it on) opens `/api/manage/`
to the first door too, for a house that would rather add books from any
browser than sign in to Home Assistant.

A book's own files are served from its folder and from nowhere else, by the
types the readers use; a chapter's text was cleaned when the book was made
(texts.py) and the page's Content-Security-Policy allows no script but ours.
"""
from __future__ import annotations

import asyncio
import datetime
import ipaddress
import json
import logging
import os
import re
import secrets
import shutil
import sys
import time

from aiohttp import web
from aiohttp.abc import AbstractAccessLogger

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ingest as ingest_mod  # noqa: E402
import pagebreaks  # noqa: E402
import pictureframe  # noqa: E402
from library import FAILED_DIR, ID_RE, Library  # noqa: E402

PANEL_DIR = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PANEL_PORT", "8109"))
VERSION = os.environ.get("ADDON_VERSION", "dev")
INGRESS_PEERS = {ipaddress.ip_address("172.30.32.2"), ipaddress.ip_address("127.0.0.1"),
                 ipaddress.ip_address("::1")}
STATIC = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "application/javascript"),
    "/changelog.js": ("changelog.js", "application/javascript"),
    "/CHANGELOG.md": ("../CHANGELOG.md", "text/markdown"),
    "/readers.js": ("readers.js", "application/javascript"),
    "/manage.js": ("manage.js", "application/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/icon-180.png": ("icon-180.png", "image/png"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
}
# What a reader fetches from a book's folder. Chapters go through the API.
BOOK_FILE_TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
    ".gif": "image/gif", ".mp4": "video/mp4", ".mp3": "audio/mpeg", ".m4a": "audio/mp4",
    ".aac": "audio/aac", ".ogg": "audio/ogg", ".wav": "audio/wav",
}
CHUNK_LIMIT = 16 * 1024 * 1024
UPLOAD_LIMIT = 8 * 1024 * 1024 * 1024
MAX_JOBS = 40
INBOX_EVERY_S = 15
# A file still being copied in grows; it is picked up once it has sat still.
INBOX_SETTLE_S = 12
TIDY_EVERY_S = 24 * 3600
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'; object-src 'none'; "
        "base-uri 'none'; form-action 'none'"),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

_LOG = logging.getLogger("books")


def _for_log(value, limit: int = 120) -> str:
    text = "".join(ch if ch.isprintable() else "?" for ch in str(value))
    return text if len(text) <= limit else text[:limit] + "…"


class QuietAccessLogger(AbstractAccessLogger):
    QUIET = ("/sounds/", "/api/library", "/api/health", "/api/manage/jobs", "/api/progress", "/books/",
             "/api/manage/upload")

    def log(self, request, response, time_taken):  # noqa: D401
        if (response.status < 400 and request.path.startswith(self.QUIET)
                and not self.logger.isEnabledFor(logging.DEBUG)):
            return
        level = logging.WARNING if response.status >= 400 else logging.INFO
        self.logger.log(level, "%s %s -> %s (%.0f ms)", request.method,
                        _for_log(request.path), response.status, time_taken * 1000)


def _error(message: str, status: int = 400) -> web.Response:
    return web.json_response({"error": message}, status=status)


def may_manage(request: web.Request) -> bool:
    if request.app["settings"]["manage_from_network"]:
        return True
    try:
        peer = ipaddress.ip_address((request.remote or "").split("%")[0])
    except ValueError:
        return False
    return peer in INGRESS_PEERS


@web.middleware
async def guard(request: web.Request, handler):
    if request.path.startswith("/api/manage/") and not may_manage(request):
        return _error("Open BRUH Books from Home Assistant's sidebar to change the library.", 403)
    try:
        response = await handler(request)
    except web.HTTPException as exc:
        for name, value in SECURITY_HEADERS.items():
            exc.headers.setdefault(name, value)
        raise
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response


class Jobs:
    """Books being made. One at a time: a Home Assistant box is a small machine."""

    def __init__(self, library: Library):
        self.library = library
        self.jobs: dict[str, dict] = {}
        self.one_at_a_time = asyncio.Semaphore(1)
        self.tasks: set[asyncio.Task] = set()
        self.sources: set[str] = set()       # files a job is reading or will read

    def listing(self) -> list[dict]:
        return sorted(self.jobs.values(), key=lambda j: j["at"], reverse=True)

    def _new(self, name: str) -> dict:
        job = {"id": secrets.token_hex(6), "name": name, "state": "waiting",
               "message": "Waiting its turn", "at": time.time(), "book": None}
        self.jobs[job["id"]] = job
        for old in self.listing()[MAX_JOBS:]:
            if old["state"] in ("done", "failed"):
                self.jobs.pop(old["id"], None)
        return job

    def start(self, source: str, name: str, on_fail=None, on_done=None) -> dict:
        job = self._new(name)
        self.sources.add(source)

        def say(message: str) -> None:
            job["message"] = message

        async def run():
            async with self.one_at_a_time:
                job["state"] = "working"
                say("Opening")
                try:
                    book = await ingest_mod.ingest(self.library, source, name, say)
                except ingest_mod.IngestError as exc:
                    job.update(state="failed", message=str(exc))
                    _LOG.warning("Could not make a book from %s: %s", _for_log(name), exc)
                    if on_fail:
                        on_fail()
                except Exception:  # noqa: BLE001 - one bad file must not stop the rest
                    job.update(state="failed", message="Something went wrong reading this file.")
                    _LOG.exception("Making a book from %s failed", _for_log(name))
                    if on_fail:
                        on_fail()
                else:
                    job.update(state="done", message="On the shelf", book=book["id"])
                    _LOG.info("Added %s (%s)", _for_log(book["title"]), book["kind"])
                    if on_done:
                        on_done(book)
                finally:
                    # Not when the app is stopping half way (still "working"),
                    # nor when a dropped file could not be set aside: that may
                    # be the only copy, and the next start reads it again.
                    if job["state"] == "done" or (job["state"] == "failed" and not on_fail):
                        try:
                            os.unlink(source)
                        except OSError:
                            pass
                    self.sources.discard(source)

        task = asyncio.get_running_loop().create_task(run())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return job


# -- the page ----------------------------------------------------------------

async def static(request: web.Request) -> web.Response:
    name, ctype = STATIC[request.path]
    with open(os.path.join(PANEL_DIR, name), "rb") as fh:
        body = fh.read()
    if name == "index.html":
        body = body.replace(b"{{VERSION}}", VERSION.encode())
    return web.Response(body=body, content_type=ctype, headers={"Cache-Control": "no-cache"})


async def health(request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "version": VERSION})


async def library_view(request: web.Request) -> web.Response:
    library: Library = request.app["library"]
    return web.json_response({
        "rev": library.rev, "version": VERSION, "books": library.listing(),
        "progress": library.progress, "can_manage": may_manage(request),
        "month": datetime.date.today().month,
        "working": sum(1 for j in request.app["jobs"].jobs.values()
                       if j["state"] in ("waiting", "working")),
    })


def _book(request: web.Request) -> dict:
    library: Library = request.app["library"]
    book = library.books.get(request.match_info["book"])
    if not book:
        raise web.HTTPNotFound(text=json.dumps({"error": "That book is not on the shelf."}),
                               content_type="application/json")
    return book


async def book_view(request: web.Request) -> web.Response:
    book = _book(request)
    return web.json_response(dict(book, progress=request.app["library"].progress.get(book["id"])))


async def chapter_view(request: web.Request) -> web.Response:
    book = _book(request)
    chapters = book.get("chapters") or []
    try:
        chapter = chapters[int(request.match_info["number"])]
    except (ValueError, IndexError):
        return _error("That chapter is not in this book.", 404)
    path = request.app["library"].file_in(book["id"], chapter["file"])
    if not path:
        return _error("That chapter is missing from the library folder.", 404)
    with open(path, encoding="utf-8") as fh:
        body = fh.read()
    return web.json_response({"title": chapter["title"], "html": body})


async def words_view(request: web.Request) -> web.Response:
    """Where the words are on one page of a picture book (ingest._pdf_words)."""
    book = _book(request)
    pages = book.get("pages") or []
    try:
        page = pages[int(request.match_info["number"])]
    except (ValueError, IndexError):
        return _error("That page is not in this book.", 404)
    path = request.app["library"].file_in(book["id"], page.get("words") or "")
    if not path or not path.endswith(".json"):
        return web.json_response({"words": []})
    with open(path, encoding="utf-8") as fh:
        try:
            words = json.load(fh)
        except ValueError:
            words = []
    return web.json_response({"words": words},
                             headers={"Cache-Control": "private, max-age=3600"})


async def book_file(request: web.Request) -> web.StreamResponse:
    book = _book(request)
    relative = request.match_info["path"]
    ctype = BOOK_FILE_TYPES.get(os.path.splitext(relative)[1].lower())
    path = request.app["library"].file_in(book["id"], relative) if ctype else None
    if not path:
        raise web.HTTPNotFound()
    # FileResponse answers Range requests, which is how a tablet plays and
    # seeks a video without fetching all of it.
    return web.FileResponse(path, headers={"Content-Type": ctype,
                                           "Cache-Control": "private, max-age=3600"})


async def page_turn_sound(request: web.Request) -> web.StreamResponse:
    """The page-turn sound: a house's own recording if it put one in the
    library folder, otherwise the one that ships with the app."""
    root = request.app["library"].root
    for extension, ctype in ((".mp3", "audio/mpeg"), (".wav", "audio/wav"), (".m4a", "audio/mp4")):
        path = os.path.join(root, "page-turn" + extension)
        if os.path.isfile(path) and os.path.getsize(path) <= 5 * 1024 * 1024:
            return web.FileResponse(path, headers={"Content-Type": ctype,
                                                   "Cache-Control": "private, max-age=300"})
    return web.FileResponse(os.path.join(PANEL_DIR, "page-turn.wav"),
                            headers={"Content-Type": "audio/wav",
                                     "Cache-Control": "private, max-age=300"})


async def progress_set(request: web.Request) -> web.Response:
    book = _book(request)
    try:
        data = await request.json()
    except ValueError:
        return _error("That was not JSON.")
    if not isinstance(data, dict):
        return _error("That was not a reading position.")
    library: Library = request.app["library"]
    if data.get("clear"):
        library.clear_progress(book["id"])
        return web.json_response({"ok": True})
    return web.json_response({"ok": True, "progress": library.set_progress(book["id"], data)})


# -- changing the library (ingress, or the owner's switch) ---------------------

async def jobs_view(request: web.Request) -> web.Response:
    return web.json_response({"jobs": request.app["jobs"].listing(),
                              "rev": request.app["library"].rev})


async def upload(request: web.Request) -> web.Response:
    """One piece of a file. The page sends a big file in pieces of 8 MB, in
    order, because a proxy in the way (Home Assistant's) may refuse one large
    body; the last piece starts the book being made."""
    library: Library = request.app["library"]
    name = os.path.basename(request.query.get("name", "")).strip()
    name = "".join(ch for ch in name if ch.isprintable())[:200]
    upload_id = request.query.get("id", "")
    if not re.fullmatch(r"[a-f0-9]{16}", upload_id):
        return _error("That upload has no id.")
    extension = os.path.splitext(name)[1].lower()
    if extension not in ingest_mod.ACCEPTED:
        return _error("BRUH Books can read videos, PDFs, EPUBs, comic archives and Markdown.")
    try:
        offset = int(request.query.get("offset", "0"))
        total = int(request.query.get("total", "0"))
    except ValueError:
        return _error("That upload's size is not a number.")
    if not 0 < total <= UPLOAD_LIMIT:
        return _error("That file is too large (the most is 8 GB).")
    part = os.path.join(library.root, ".incoming", f"up-{upload_id}{extension}")
    have = os.path.getsize(part) if os.path.exists(part) else 0
    if offset != have:
        # The page asks where to carry on from after a dropped connection.
        return web.json_response({"error": "Out of step.", "have": have}, status=409)
    body = await request.read()
    if not body or have + len(body) > total:
        return _error("That piece does not fit the file it belongs to.")
    free = shutil.disk_usage(library.root).free
    if free < len(body) + 256 * 1024 * 1024:
        return _error("The library's disk is nearly full.", 507)
    with open(part, "ab") as fh:
        fh.write(body)
    have += len(body)
    if have < total:
        return web.json_response({"have": have})
    job = request.app["jobs"].start(part, name)
    return web.json_response({"have": have, "job": job})


async def book_edit(request: web.Request) -> web.Response:
    book = _book(request)
    try:
        changes = await request.json()
    except ValueError:
        return _error("That was not JSON.")
    if not isinstance(changes, dict):
        return _error("Those were not details.")
    library: Library = request.app["library"]
    edited = library.edit(book["id"], changes)
    video = edited.get("video") if edited["kind"] == "video" else None
    if video and video.get("music"):
        # How loud a book's own music track plays: under the reading voice,
        # and while a page waits. Fractions of the track as it was made.
        levels = {}
        for key in ("music_under", "music_waiting"):
            try:
                value = float(changes[key])
            except (KeyError, TypeError, ValueError):
                continue
            if 0.0 <= value <= 1.0:
                levels[key] = round(max(0.02, value), 2)
        if levels:
            library.save(dict(edited, video=dict(video, **levels)))
            edited = library.books[book["id"]]
    wanted = changes.get("cover_from")
    first = (edited.get("pages") or [{}])[0].get("image") if edited["kind"] == "pages" else None
    if wanted in ingest_mod.COVER_FROM and first and wanted != edited.get("cover_from"):
        # Which part of the first page is the cover: all of it, or one half
        # when that page is the back and front covers side by side.
        path = library.file_in(book["id"], first)
        if path:
            loop = asyncio.get_running_loop()
            cover = await loop.run_in_executor(None, ingest_mod.make_cover, path,
                                               library.dir_of(book["id"]), wanted)
            library.save(dict(edited, **cover))
            edited = library.books[book["id"]]
    return web.json_response({"book": edited})


async def book_remove(request: web.Request) -> web.Response:
    book = _book(request)
    request.app["library"].remove(book["id"])
    _LOG.info("Removed %s (kept in .trash for 30 days)", _for_log(book["title"]))
    return web.json_response({"ok": True})


async def removed_view(request: web.Request) -> web.Response:
    return web.json_response({"removed": request.app["library"].removed()})


async def put_back(request: web.Request) -> web.Response:
    try:
        book = request.app["library"].put_back(request.match_info["name"])
    except (KeyError, OSError):
        return _error("That book is no longer in the library folder’s .trash.", 404)
    _LOG.info("Put %s back on the shelf", _for_log(book["title"]))
    return web.json_response({"book": book})


def _video_of(request: web.Request) -> tuple[dict, dict, str]:
    book = _book(request)
    video = book.get("video")
    path = request.app["library"].file_in(book["id"], (video or {}).get("file", ""))
    if book["kind"] != "video" or not video or not path:
        raise web.HTTPBadRequest(text=json.dumps({"error": "That book is not a video book."}),
                                 content_type="application/json")
    return book, video, path


async def pages_set(request: web.Request) -> web.Response:
    book, video, _ = _video_of(request)
    try:
        data = await request.json()
        starts = [float(value) for value in data["starts"]]
    except (ValueError, KeyError, TypeError):
        return _error("Send the times the pages start at, in seconds.")
    if len(starts) > 1000:
        return _error("That is too many pages.")
    pages = pagebreaks.clean_pages(starts, video["duration"])
    # A page that begins where it did keeps the stretch it loops while it
    # waits (`hold`), if its new end still comes after it.
    for page in pages:
        for old in video["pages"]:
            hold = old.get("hold")
            if hold and abs(old["start"] - page["start"]) < 0.02 and hold[1] <= page["end"]:
                page["hold"] = hold
    changed = dict(book)
    changed["video"] = dict(video, pages=pages, pages_from="hand")
    request.app["library"].save(changed)
    return web.json_response({"book": request.app["library"].books[book["id"]]})


async def pages_redetect(request: web.Request) -> web.Response:
    book, video, path = _video_of(request)
    try:
        data = await request.json()
    except ValueError:
        data = {}
    sensitivity = data.get("sensitivity") if isinstance(data, dict) else None
    if sensitivity not in pagebreaks.SENSITIVITY:
        sensitivity = "normal"
    pages = await ingest_mod.detect_pages(path, video["duration"], sensitivity)
    # Answered, not saved: the page shows what was found and a person keeps it.
    return web.json_response({"pages": pages})


# -- the inbox: loose files in the library folder --------------------------------

def _shorter(name: str) -> str:
    """A file's name with room to put something in front of it (a name may be
    255 bytes long, and no more)."""
    stem, extension = os.path.splitext(name)
    return stem.encode()[:200].decode("utf-8", "ignore") + extension


def _tidy(library: Library, in_use: set[str]) -> None:
    """Once a day: books removed 30 days ago, and uploads nobody finished."""
    library.empty_old_trash()
    incoming = os.path.join(library.root, ".incoming")
    try:
        for entry in os.listdir(incoming):
            path = os.path.join(incoming, entry)
            if entry.startswith("up-") and path not in in_use \
                    and time.time() - os.path.getmtime(path) > TIDY_EVERY_S:
                os.unlink(path)
    except OSError:
        pass


async def watch_inbox(app: web.Application) -> None:
    library: Library = app["library"]
    jobs: Jobs = app["jobs"]
    seen: dict[str, tuple[int, float]] = {}
    stuck: set[str] = set()                  # files the log has already named
    tidied = time.time()                     # _startup has just done it
    while True:
        if time.time() - tidied > TIDY_EVERY_S:
            tidied = time.time()
            await asyncio.get_running_loop().run_in_executor(None, _tidy, library, set(jobs.sources))
        try:
            library.scan()
            library.flush_progress()
            names = os.listdir(library.root)
        except OSError:
            names = []
        for name in names:
            path = os.path.join(library.root, name)
            extension = os.path.splitext(name)[1].lower()
            if name.startswith(".") or extension not in ingest_mod.ACCEPTED \
                    or not os.path.isfile(path):
                continue
            try:
                stat = os.stat(path)
            except OSError:
                continue
            mark = (stat.st_size, stat.st_mtime)
            # A time in the future is a camera or a computer with a wrong clock.
            if seen.get(path) != mark or 0 <= time.time() - stat.st_mtime < INBOX_SETTLE_S:
                seen[path] = mark
                continue
            seen.pop(path, None)
            # Out of the inbox before it is read, so a second look cannot
            # start it twice; back out to could-not-read/ if it fails.
            holding = os.path.join(library.root, ".incoming",
                                   f"in-{secrets.token_hex(4)}-{_shorter(name)}")
            try:
                os.replace(path, holding)
            except OSError as exc:
                if path not in stuck:
                    stuck.add(path)
                    _LOG.warning("Cannot take %s out of the library folder: %s",
                                 _for_log(name), exc.strerror)
                continue

            def set_aside(holding=holding, name=name):
                failed = os.path.join(library.root, FAILED_DIR)
                target = os.path.join(failed, name)
                if os.path.exists(target):
                    target = os.path.join(failed, f"{secrets.token_hex(2)}-{_shorter(name)}")
                try:
                    os.makedirs(failed, exist_ok=True)
                    os.replace(holding, target)
                except OSError as exc:
                    _LOG.warning("Could not move %s to %s: %s", _for_log(name), FAILED_DIR,
                                 exc.strerror)

            _LOG.info("Found %s in the library folder", _for_log(name))
            jobs.start(holding, name, on_fail=set_aside)
        await asyncio.sleep(INBOX_EVERY_S)


async def rescan(request: web.Request) -> web.Response:
    request.app["library"].scan()
    return web.json_response({"rev": request.app["library"].rev})


async def _startup(app: web.Application) -> None:
    library: Library = app["library"]
    library.scan()
    library.empty_old_trash()
    # A half-made book or a half-sent upload from before a restart cannot be
    # finished. A file that was dropped in the folder can: it goes back to the
    # inbox under its own name and is read again.
    shutil.rmtree(os.path.join(library.root, ".work"), ignore_errors=True)
    os.makedirs(os.path.join(library.root, ".work"), exist_ok=True)
    incoming = os.path.join(library.root, ".incoming")
    for entry in os.listdir(incoming):
        path = os.path.join(incoming, entry)
        dropped = re.fullmatch(r"in-[a-f0-9]{8}-(.+)", entry)
        try:
            if dropped and not os.path.exists(os.path.join(library.root, dropped.group(1))):
                os.replace(path, os.path.join(library.root, dropped.group(1)))
            elif entry.startswith("up-"):
                os.unlink(path)
        except OSError:
            pass
    app["jobs"] = Jobs(library)
    # Picture books shelved before covers were cut from a spread get theirs
    # looked at once: a first page that is back and front together becomes
    # the front alone. A book that has been looked at says so (cover_from).
    loop = asyncio.get_running_loop()
    for book in list(library.books.values()):
        first = (book.get("pages") or [{}])[0].get("image") if book["kind"] == "pages" else None
        path = library.file_in(book["id"], first) if first and "cover_from" not in book else None
        if not path:
            continue
        try:
            cover = await loop.run_in_executor(None, ingest_mod.make_cover, path,
                                               library.dir_of(book["id"]), None)
            library.save(dict(book, **cover))
        except Exception:  # noqa: BLE001 - a cover is not worth failing to start over
            _LOG.warning("Could not look again at the cover of %s", _for_log(book["title"]))
    await _remake_booklets(app)
    app["inbox"] = asyncio.get_running_loop().create_task(watch_inbox(app))
    app["frames"] = asyncio.get_running_loop().create_task(_find_pictures(app))
    _LOG.info("BRUH Books %s: %d book(s) in %s", VERSION, len(library.books), library.root)


async def _remake_booklets(app: web.Application) -> None:
    """Picture books shelved before booklets were understood: a PDF laid out
    for printing and folding was shelved sheet by sheet, its pages out of
    order. Each such book is made again from the PDF kept with it, keeps its
    name and shelf, and the old one goes to the trash. Looked at once: every
    book says afterwards whether it is a booklet."""
    library: Library = app["library"]
    for book in list(library.books.values()):
        if book["kind"] != "pages" or "booklet" in book:
            continue
        original = library.file_in(book["id"], "original.pdf")
        pages = book.get("pages") or []
        wide = bool(pages) and pages[0].get("w", 0) > pages[0].get("h", 1) * 1.15
        try:
            booklet = bool(original) and await ingest_mod.is_booklet(original, len(pages), "", wide)
        except Exception:  # noqa: BLE001 - leave the book as it is
            booklet = False
        if not booklet:
            library.save(dict(book, booklet=False))
            continue
        copy = os.path.join(library.root, ".incoming", f"up-{secrets.token_hex(8)}.pdf")
        try:
            shutil.copyfile(original, copy)
        except OSError:
            continue

        def keep_details(new: dict, old: dict = book) -> None:
            library.edit(new["id"], {key: old.get(key) for key in
                                     ("title", "author", "series", "number", "shelf")})
            library.remove(old["id"])

        _LOG.info("%s is a booklet: putting its pages in reading order", _for_log(book["title"]))
        app["jobs"].start(copy, f"{book['title']}.pdf", on_done=keep_details)


async def _find_pictures(app: web.Application) -> None:
    """Video books shelved before the reader could fill the screen, or looked
    at by older rules, are looked at once, one at a time and behind any new
    book: where in each one is the painting? A book that has been looked at
    says so (video.picture), and by which rules (video.picture_rules)."""
    library: Library = app["library"]
    for book_id in [book["id"] for book in library.books.values()
                    if book["kind"] == "video"
                    and (book.get("video") or {}).get("picture_rules") != pictureframe.RULES]:
        path = library.file_in(book_id, ((library.books.get(book_id) or {}).get("video") or {}).get("file", ""))
        if not path:
            continue
        async with app["jobs"].one_at_a_time:
            picture = await ingest_mod.find_picture(path)
        book = library.books.get(book_id)       # as it is now: it took a while
        if not book or not os.path.exists(path):
            continue
        try:
            library.save(dict(book, video=dict(
                book["video"], picture=picture, picture_rules=pictureframe.RULES)))
        except OSError:
            _LOG.warning("Could not save where the picture is in %s", _for_log(book["title"]))
            continue
        _LOG.info("%s: %s", _for_log(book["title"]),
                  "the picture will fill the screen" if picture else "no frame round the picture")


async def _cleanup(app: web.Application) -> None:
    app["inbox"].cancel()
    app["frames"].cancel()
    app["library"].flush_progress()


def make_app(library_dir: str | None = None, data_dir: str | None = None,
             manage_from_network: bool | None = None) -> web.Application:
    library_dir = library_dir or os.environ.get("BOOKS_LIBRARY", "/media/bruh-books")
    data_dir = data_dir or os.environ.get("BOOKS_DATA", "/data")
    if manage_from_network is None:
        manage_from_network = os.environ.get("BOOKS_MANAGE_FROM_NETWORK", "") == "true"
    os.makedirs(library_dir, exist_ok=True)
    app = web.Application(middlewares=[guard], client_max_size=CHUNK_LIMIT)
    app["library"] = Library(library_dir, data_dir)
    app["settings"] = {"manage_from_network": bool(manage_from_network)}
    for path in STATIC:
        app.router.add_get(path, static)
    r = app.router
    book = r"{book:[a-z0-9][a-z0-9-]{0,79}}"
    assert ID_RE.pattern == "^[a-z0-9][a-z0-9-]{0,79}$"
    r.add_get("/api/health", health)
    r.add_get("/api/library", library_view)
    r.add_get(f"/api/books/{book}", book_view)
    r.add_get(f"/api/books/{book}/chapters/{{number}}", chapter_view)
    r.add_get(f"/api/books/{book}/words/{{number}}", words_view)
    r.add_get(f"/books/{book}/{{path:.+}}", book_file)
    r.add_get("/sounds/page-turn", page_turn_sound)
    r.add_post(f"/api/progress/{book}", progress_set)
    r.add_get("/api/manage/jobs", jobs_view)
    r.add_get("/api/manage/removed", removed_view)
    r.add_post(r"/api/manage/removed/{name:[a-z0-9][a-z0-9-]{0,79}\.\d{1,12}}", put_back)
    r.add_post("/api/manage/upload", upload)
    r.add_post("/api/manage/scan", rescan)
    r.add_post(f"/api/manage/books/{book}", book_edit)
    r.add_delete(f"/api/manage/books/{book}", book_remove)
    r.add_post(f"/api/manage/books/{book}/pages", pages_set)
    r.add_post(f"/api/manage/books/{book}/redetect", pages_redetect)
    app.on_startup.append(_startup)
    app.on_cleanup.append(_cleanup)
    return app


def main() -> None:
    level = os.environ.get("BOOKS_LOG_LEVEL", "info").upper()
    logging.basicConfig(level=logging.DEBUG if level == "TRACE" else getattr(logging, level, logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    web.run_app(make_app(), host="0.0.0.0", port=PORT, access_log_class=QuietAccessLogger,
                print=None)


if __name__ == "__main__":
    main()
