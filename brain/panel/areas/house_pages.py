"""House pages: the routes, the run, and the weekly look (`house_pages.py`)."""
from __future__ import annotations

import asyncio
import re
import time

from aiohttp import web

import engine
import house_pages
import areas.maintainer as maintainer_area
from areas.options import _answer
from areas.common import _claude, _json_body


async def _run_pages(now: float, snap: dict | None = None) -> None:
    """One Claude run over the pages whose sources moved, or no run."""
    status = maintainer_area.MAINT_STATE["pages"]
    snap = snap if snap is not None else await maintainer_area._book_snapshot()
    found, known = await asyncio.to_thread(house_pages.subjects, snap)
    state = await asyncio.to_thread(house_pages.load)
    ids = house_pages.due(state, found)
    if not ids:
        status["last_note"] = ("Nothing the pages are written from has changed."
                               if state["pages"] else
                               "brAIn does not know enough about any one room, "
                               "system or device yet.")
        return
    result = await _claude(
        engine.run_claude, house_pages.frame(found, ids, state), house_pages.SYSTEM,
        "", house_pages.TIMEOUT_S, 4, "maintenance", job="house_pages",
        schema=house_pages.SCHEMA)
    if not result.get("ok"):
        raise RuntimeError(str(result.get("error") or "no reply"))
    parsed = house_pages.parse(_answer(result), found, ids)
    if not parsed:
        raise RuntimeError("the reply could not be read")

    # Onto the file as it is when the run lands, so a line typed while it
    # ran is not written over.
    def store() -> None:
        fresh = house_pages.load()
        house_pages.land(fresh, found, ids, parsed, now, result.get("meta"), known)
        house_pages.save(fresh)

    await asyncio.to_thread(store)
    n = len(parsed)
    status["last_note"] = f"Wrote {n} page{'' if n == 1 else 's'}."


async def weekly(now: float, excuse: str) -> bool:
    """The weekly look: mark what has gone, and start a run if a page is
    due. Only once somebody has asked for the pages at all. A held week
    stays due, and the house is not read again while the same hold stands."""
    status = maintainer_area.MAINT_STATE["pages"]
    state = await asyncio.to_thread(house_pages.load)
    if (not state["opted_in"] or status["running"]
            or now - float(state["last_weekly"] or 0) < maintainer_area.MAINT_WEEK_S
            or (excuse and state["held"] == excuse)):
        return False
    snap = await maintainer_area._book_snapshot()
    found, known = await asyncio.to_thread(house_pages.subjects, snap)
    waiting = bool(house_pages.due(state, found))
    started = waiting and not excuse and maintainer_area._maint_start(
        "pages", lambda: _run_pages(now, snap))

    def stamp() -> None:
        fresh = house_pages.load()
        house_pages.mark_stale(fresh, known)
        fresh["held"] = excuse if waiting else ""
        if started or not waiting:
            fresh["last_weekly"] = int(now)
        house_pages.save(fresh)

    await asyncio.to_thread(stamp)
    return started


def _payload() -> dict:
    state = house_pages.load()
    return {**maintainer_area._maint_status("pages"), "pages": house_pages.shown(state),
            "opted_in": state["opted_in"], "held": state["held"],
            "last_run": (state["runs"] or [None])[-1],
            "unreadable": bool(state.get("unreadable"))}


def diagnostics() -> dict:
    """Counts and costs, never a page's words."""
    state = house_pages.load()
    lines = [ln for p in state["pages"].values() for ln in p.get("lines") or []]
    return {"opted_in": state["opted_in"], "pages": len(state["pages"]),
            "lines": len(lines), "by_person": sum(map(house_pages._kept, lines)),
            "stale": sum(bool(ln.get("stale")) for ln in lines),
            "disagreements": sum(len(p.get("conflicts") or [])
                                 for p in state["pages"].values()),
            "dismissed": len(state["dismissed"]), "runs": state["runs"]}


async def h_pages(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_payload))


async def h_pages_run(request: web.Request) -> web.Response:
    excuse = maintainer_area._maint_pressed_refusal()
    if excuse:
        raise web.HTTPBadRequest(text=excuse)

    def opt_in() -> None:
        state = house_pages.load()
        state["opted_in"] = True
        state["last_weekly"] = int(time.time())
        house_pages.save(state)

    try:
        await asyncio.to_thread(opt_in)
    except OSError as exc:
        raise web.HTTPConflict(text="brAIn could not save the house pages.") from exc
    started = maintainer_area._maint_start("pages", lambda: _run_pages(time.time()))
    return web.json_response({**await asyncio.to_thread(_payload), "started": started})


async def h_pages_change(request: web.Request) -> web.Response:
    """One change a person makes to one page: a line added, reworded or
    taken out, or a disagreement dismissed."""
    body = await _json_body(request)
    pid = str(body.get("page") or "")
    what = request.match_info["what"]
    ident = str(body.get("id") or "")
    if ident and not re.fullmatch(r"[0-9a-f]{6,40}", ident):
        raise web.HTTPNotFound(text="no such line")

    def change() -> dict:
        state = house_pages.load()
        text = str(body.get("text") or "")
        now = time.time()
        try:
            if what == "write":
                house_pages.write_line(state, pid, text, now)
            elif what == "edit":
                house_pages.change_line(state, pid, ident, text, now)
            elif what == "delete":
                house_pages.change_line(state, pid, ident, None, now)
            else:
                house_pages.dismiss(state, pid, ident)
            house_pages.save(state)
        except KeyError as exc:
            raise web.HTTPNotFound(text="That is not on the page any more.") from exc
        except ValueError as exc:
            raise web.HTTPBadRequest(text="Type the line first.") from exc
        except OSError as exc:
            raise web.HTTPConflict(text="brAIn could not save that.") from exc
        return _payload()

    return web.json_response(await asyncio.to_thread(change))


def routes(app: web.Application) -> None:
    app.router.add_get("/api/house_pages", h_pages)
    app.router.add_post("/api/house_pages/run", h_pages_run)
    app.router.add_post("/api/house_pages/{what:write|edit|delete|dismiss}", h_pages_change)
