"""The panel's own files and the small helpers every handler uses."""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import logging
from pathlib import Path

from aiohttp import web

import devloop.siblings
import devloop.upstream
import devloop.verify
import house_ui
import unfix

from areas.options import ADDON_VERSION, HERE, log_safe

log = logging.getLogger("brain")

# The files the panel serves as itself, held in memory once they have
# been read. They are baked into the image and cannot change under a running
# add-on, and a `read_text` in a coroutine is a disk read on the event loop —
# 300 KB of app.js on every hard refresh, on a Pi, while a checks pass is
# using the same disk. Cached against the file's own mtime and size so a
# developer editing them still sees the edit, and a miss is read off the
# loop; a hit costs a `stat`, which is the one thing here small enough to
# leave where it is.
STATIC_FILES = ("index.html", "theme.js", "style.css", "app.js", "docs.js",
                "favicon.svg", "house-layer.js")
_STATIC_CACHE: dict[str, tuple[tuple, str]] = {}


def _parts(name: str) -> list[Path]:
    """The files an asset is made of. `app.js` is `ui/*.js` in the order of
    their numbers, sent as one: they share one scope, and a page that loaded
    them one by one could run a callback before the part it calls is there."""
    return sorted((HERE / "ui").glob("*.js")) if name == "app.js" else [HERE / name]


def _read_static(name: str) -> str:
    """One panel asset, from memory if it is the same file we last read."""
    if name not in STATIC_FILES:          # never a name off the wire
        raise web.HTTPNotFound(text="no such file")
    parts = _parts(name)
    try:
        stamp = tuple((p.name, st.st_mtime_ns, st.st_size)
                      for p in parts for st in (p.stat(),))
    except OSError:
        stamp = None
    cached = _STATIC_CACHE.get(name)
    if cached is not None and stamp is not None and cached[0] == stamp:
        return cached[1]
    if not parts:
        raise FileNotFoundError(name)
    text = "".join(p.read_text(encoding="utf-8") for p in parts)
    if stamp is not None:
        _STATIC_CACHE[name] = (stamp, text)
    return text


def _warm_static() -> None:
    """Read the panel's own files once, at startup, off the loop."""
    for name in STATIC_FILES:
        try:
            _read_static(name)
        except OSError as exc:
            # A missing asset is a 404 at request time, which is a much
            # better place to notice it than a panel that will not start.
            log.warning("could not pre-read %s: %s", name, exc)


def _house_stand_ins() -> dict[int, dict]:
    """The blocks of the house layer that stand in for a report whose fix
    this brAIn has: ``{issue number: {"n", "files", "change"}}``. Blocking
    (files); never raises, because the page is served through it."""
    try:
        marked = house_ui.stands_in_for()
        shipped = devloop.upstream.shipped(marked) if marked else {}
        return {n: {"n": n, "files": marked[n],
                    "change": devloop.verify.plain_title(e)}
                for n, e in sorted(shipped.items())}
    except Exception as exc:  # noqa: BLE001
        log.warning("could not compare the house's page changes with what "
                    "is fixed: %s", exc)
        return {}


async def h_index(request: web.Request) -> web.Response:
    html = await asyncio.to_thread(_read_static, "index.html")
    html = html.replace("{{VERSION}}", ADDON_VERSION)
    # The house's own layer (`house_ui`): its facts, and house.css linked
    # after style.css. `?nohouse=1` is the safe mode and skips both.
    html = await asyncio.to_thread(
        house_ui.render, html, house_ui.wants_off(request.query),
        {n: r["files"] for n, r in (await asyncio.to_thread(_house_stand_ins)).items()})
    return await _text_response(request, "index.html", html, "text/html", {})


async def h_house_file(request: web.Request) -> web.Response:
    """`house.css` / `house.js` from /config/.brain/ui, or a 404.

    Never cached for long: the house edits these and expects a reload to
    show the edit; the page's link carries the file's stamp anyway.
    """
    name = request.match_info["name"]
    data = await asyncio.to_thread(house_ui.read, name)
    if data is None:
        raise web.HTTPNotFound(text="no such file")
    return web.Response(body=data, content_type=house_ui.CONTENT_TYPES[name],
                        charset="utf-8",
                        headers={"Cache-Control": "no-cache",
                                 "X-Content-Type-Options": "nosniff"})


def _house_outcome(body) -> dict:
    """`house_ui.outcome`, and a line in History for a file it put back."""
    path = house_ui.HOUSE_DIR / body["name"] \
        if isinstance(body, dict) and body.get("name") in house_ui.FILES else None
    was = unfix.file_time(path) if path else 0
    out = house_ui.outcome(body)
    if out.get("reverted"):
        unfix.note_taken_back(str(path), "the page did not work with it: "
                                         f"{out.get('why')}", was=was)
    return out


async def h_house_outcome(request: web.Request) -> web.Response:
    """POST {name, v, outcome: confirm|revert, why}: the page's verdict on a
    house.css/house.js version it has not seen work before. A revert puts
    the last good copy back (or takes the file away) without anybody
    pressing anything — the automatic undo of `house_ui`."""
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        raise web.HTTPBadRequest(text="send a JSON object")
    try:
        out = await asyncio.to_thread(_house_outcome, body)
    except ValueError:
        raise web.HTTPBadRequest(
            text="send {name: house.css|house.js, v: the version the page "
                 "loaded, outcome: confirm|revert, why}")
    if out.get("reverted"):
        # `outcome` refused any other name, so this is one of two constants.
        name = "house.js" if body.get("name") == "house.js" else "house.css"
        log.warning("the page took back %s: %s (%s)", name,
                    log_safe(out.get("why")), log_safe(out.get("restored")))
    return web.json_response(out)


# The panel's own files, gzipped for a client that accepts it (#1684): about
# app.js, style.css and the page, whole, on every cold load, which a
# phone over remote access pulled uncompressed. Compressed once per version of the
# file (the cache below is keyed on the text itself, so an edit is a new
# entry) and off the loop; stdlib only. A client that does not say gzip
# gets the bytes as they are, and every answer says `Vary: Accept-Encoding`
# so nothing in between hands one client's answer to the other.
GZIP_MIN_BYTES = 1024
GZIP_LEVEL = 6
_GZIP_CACHE: dict[str, tuple[str, bytes]] = {}


def _accepts_gzip(request: web.Request) -> bool:
    """Whether the request's Accept-Encoding takes gzip (a ``q=0`` refuses
    it). Never raises."""
    try:
        header = str(request.headers.get("Accept-Encoding") or "")
        for part in header.split(","):
            token, _sep, params = part.strip().partition(";")
            if token.strip().lower() not in ("gzip", "*"):
                continue
            q = params.strip().lower()
            if q.startswith("q="):
                try:
                    return float(q[2:]) > 0
                except ValueError:
                    return False
            return True
    except Exception:  # noqa: BLE001 — unreadable is "send it plain"
        return False
    return False


def _gzipped(key: str, text: str) -> bytes:
    """``text`` gzipped, from memory when this exact text was compressed
    last time under ``key``."""
    digest = hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()
    cached = _GZIP_CACHE.get(key)
    if cached is not None and cached[0] == digest:
        return cached[1]
    body = gzip.compress(text.encode("utf-8"), compresslevel=GZIP_LEVEL, mtime=0)
    _GZIP_CACHE[key] = (digest, body)
    return body


async def _text_response(request: web.Request, key: str, text: str,
                         ctype: str, headers: dict) -> web.Response:
    """A text answer, gzipped when the client takes it. A compression that
    fails sends the text plain."""
    headers = {**headers, "Vary": "Accept-Encoding"}
    if len(text) >= GZIP_MIN_BYTES and _accepts_gzip(request):
        try:
            body = await asyncio.to_thread(_gzipped, key, text)
        except Exception as exc:  # noqa: BLE001 — plain is still an answer
            log.debug("could not gzip %s: %s", key, exc)
        else:
            return web.Response(body=body, content_type=ctype, charset="utf-8",
                                headers={**headers, "Content-Encoding": "gzip"})
    return web.Response(text=text, content_type=ctype, headers=headers)


def _static(name: str, ctype: str):
    async def handler(request: web.Request) -> web.Response:
        text = await asyncio.to_thread(_read_static, name)
        return await _text_response(
            request, name, text, ctype,
            {"Cache-Control": "public, max-age=86400"})
    return handler


def routes(app: web.Application) -> None:
    app.router.add_get("/", h_index)
    app.router.add_get("/theme.js", _static("theme.js", "application/javascript"))
    app.router.add_get("/style.css", _static("style.css", "text/css"))
    app.router.add_get("/app.js", _static("app.js", "application/javascript"))
    app.router.add_get("/docs.js", _static("docs.js", "application/javascript"))
    app.router.add_get("/favicon.svg", _static("favicon.svg", "image/svg+xml"))
    app.router.add_get("/house-layer.js",
                       _static("house-layer.js", "application/javascript"))
    app.router.add_get("/{name:house\\.(?:css|js)}", h_house_file)
    app.router.add_post("/api/house/outcome", h_house_outcome)
