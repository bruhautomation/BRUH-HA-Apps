"""Activity: what changed, and what changed it."""
from __future__ import annotations

import asyncio
import datetime as dt
import logging
import time

from aiohttp import web

import actions
import asleep
import baselines
import closures
import engine
import episodes
import findings_store
import last_night
import media_rows
import numfmt
import rhythm
import run_queue

import areas.diagnostics as diagnostics_area
import areas.look_context as look_context_area
import areas.proposing as proposing_area
import areas.stop_watching as stop_watching_area
from areas.options import eff_model
from areas.common import _DOOR_PAIRS, _NAMES, _claude, _device_class

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# Activity — what changed, and what changed it
# ---------------------------------------------------------------------------

# How LONG a window may be, which is not how far back it may reach. A
# logbook fetch is unfiltered — a week of a busy house is tens of
# megabytes of JSON through a Pi — so the window stays short and `end` is
# what reaches back, which is also how the tab pages a day at a time.
ACTIVITY_MAX_HOURS = 48
ACTIVITY_DEFAULT_HOURS = 24
# How long the page waits for what the window opened on.
WINDOW_OPENED_S = 15


def _activity_window(request: web.Request) -> tuple[float, float]:
    """The window a request asked for, as (start, end) epoch seconds.

    ``end`` lets the tab page backwards through days without the client
    and the server disagreeing about where a day begins — the browser
    knows the viewer's timezone and the panel does not.
    """
    now = time.time()
    try:
        hours = float(request.query.get("hours") or ACTIVITY_DEFAULT_HOURS)
    except ValueError:
        hours = ACTIVITY_DEFAULT_HOURS
    hours = max(1.0, min(ACTIVITY_MAX_HOURS, hours))
    try:
        end = float(request.query.get("end") or now)
    except ValueError:
        end = now
    end = min(end, now)
    return end - hours * 3600, end


async def _activity(start: float, end: float, entity_id: str = "") -> dict:
    import aiohttp
    async with aiohttp.ClientSession() as session:
        return await actions.collect(session, start, end, entity_id)


async def _house_now() -> dict:
    """What the activity tab needs to know about the house NOW, from one
    `/states` read and one registry list.

    * ``classes`` — `{entity_id: device_class}`. A `binary_sensor` with no
      class is a door, a motion sensor, a leak detector or a plug's own
      power flag, and `episodes.subject_for` will not guess between them —
      so without this every one of them lands in *Everything else*.
    * ``live`` — `{entity_id: {state, last_changed, name}}`, so a row reading
      "since 20:36" cannot outlive the state it is about (the logbook
      drops some transitions, and that is how a thermostat unavailable
      since the morning was reported as heating for seventeen hours).
    * ``people_trackers`` — the `device_tracker` ids that may stand for a
      person: none when the house has `person.*` entities, and otherwise
      only the GPS ones, because a router's tracker for a bulb is not
      anybody.
    * ``platforms`` — `{entity_id: integration}`, which is what lets a
      collapsed burst say "from UniFi".

    Every half that fails is empty rather than an error: a tab that could
    not tell a door from a motion sensor is still a tab, and that is what
    the refusal-to-guess is for.
    """
    import aiohttp
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`
    out: dict = {"classes": {}, "live": {}, "people_trackers": None,
                 "platforms": {}, "own_names": {}, "devices": {}}
    raw = None
    regs = None
    try:
        async with aiohttp.ClientSession() as session:
            raw = await ha_data._rest_get(session, "/states", timeout=30)
            try:
                regs = await asyncio.wait_for(ha_data._ws_commands(
                    session, [{"type": "config/entity_registry/list"}]),
                    proposing_area.REGISTRY_LOOKUP_S)
            except Exception as exc:  # noqa: BLE001 — names are a nicety
                log.debug("entity registry unreadable for activity: %s", exc)
    except Exception as exc:  # noqa: BLE001
        log.warning("could not read the house for the activity tab: %s", exc)
        return out
    rows = (regs or [None])[0]
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and row.get("entity_id") and row.get("platform"):
            out["platforms"][str(row["entity_id"])] = str(row["platform"])
        # Which device each entity in use is on, so a lock's or an alarm's
        # own fault is read with it (`episodes._safety_devices`).
        if (isinstance(row, dict) and row.get("entity_id")
                and row.get("device_id") and not row.get("disabled_by")):
            out["devices"][str(row["entity_id"])] = str(row["device_id"])
        # The entity's own name under its device ("Low battery"), which a
        # `problem` sensor's row says as what happened (`said_words`).
        if (isinstance(row, dict) and row.get("entity_id")
                and row.get("has_entity_name") and row.get("original_name")):
            out["own_names"][str(row["entity_id"])] = str(row["original_name"])
    has_person = False
    gps: set[str] = set()
    for st in raw if isinstance(raw, list) else []:
        if not isinstance(st, dict):
            continue
        eid = str(st.get("entity_id") or "")
        if not eid:
            continue
        attrs = st.get("attributes") or {}
        klass = str(attrs.get("device_class") or "")
        if klass:
            out["classes"][eid] = klass
        out["live"][eid] = {
            "state": str(st.get("state") or ""),
            "last_changed": actions.parse_when(st.get("last_changed")) or 0.0,
            "name": str(attrs.get("friendly_name") or ""),
        }
        if eid.startswith("person."):
            has_person = True
        elif eid.startswith("device_tracker.") and (
                str(attrs.get("source_type") or "") == "gps"
                or out["platforms"].get(eid) == "mobile_app"):
            gps.add(eid)
    if isinstance(raw, list):
        out["people_trackers"] = set() if has_person else gps
    return out


# What the Timeline last read each entity to be, which is what one row's own
# changes are worded by when it is pressed (`h_activity_entity`).
_WORDED: dict[str, dict] = {"classes": {}, "own_names": {}}


def _ends_now(mined: dict, now: float) -> bool:
    return float(mined.get("end") or 0) >= now - 120


def _live_of(mined: dict, house: dict, now: float) -> dict | None:
    """The live states, for a window that ends now: a day paged back to last
    Tuesday is not contradicted by what the thermostat is doing this
    afternoon."""
    return house.get("live") if _ends_now(mined, now) else None


async def _as_window_opened(mined: dict, house: dict, now: float,
                            also=()) -> dict[str, str]:
    """What the devices a restart brought back read when the window opened,
    for the ones that did nothing in it before the restart: without that, a
    window open since the day before and one opened while Home Assistant was
    down are the same line in the logbook (`episodes.unknown_before`); and
    the media players that may have been on (`media_rows.unknown_before`). One
    history read, for those and the ones in ``also``, and none where there
    are none. ``{}`` when it cannot be read, and then only what reads shut
    is taken to be as it was."""
    ids = sorted({*also, *media_rows.unknown_before(
        mined.get("actions"), _players()), *await asyncio.to_thread(
        episodes.unknown_before, mined.get("actions") or [],
        house.get("classes") or {}, mined.get("lifecycle") or [],
        _live_of(mined, house, now))})
    opened = float(mined["start"])
    found = await _states_between(ids, opened, opened + 1)
    return {eid: points[0][1] for eid, points in found.items()}


async def _states_between(ids: list[str], start: float, end: float
                          ) -> dict[str, list[tuple[float, str]]]:
    """``{entity id: [(when, state)]}``, the first what it read at ``start``;
    without the ones that could not be read."""
    if not ids:
        return {}
    import aiohttp
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`
    a, b = (dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat()
            for t in (start, end))
    try:
        async with aiohttp.ClientSession() as session:
            got = await asyncio.wait_for(ha_data._ws_commands(session, [{
                "type": "history/history_during_period",
                "start_time": a, "end_time": b,
                "entity_ids": ids, "include_start_time_state": True,
                "significant_changes_only": False, "minimal_response": True,
                "no_attributes": True}]), WINDOW_OPENED_S)
    except Exception as exc:  # noqa: BLE001 — unread, see above
        log.debug("the states before the window are unreadable: %s", exc)
        return {}
    found = got[0] if got and isinstance(got[0], dict) else {}
    return {str(eid): [(float(p.get("lc") or p.get("lu") or start), str(p["s"]))
                       for p in points if isinstance(p, dict) and p.get("s")]
            for eid, points in found.items()
            if isinstance(points, list) and points
            and isinstance(points[0], dict) and points[0].get("s")}


async def _left_since(mined: dict, house: dict, lo: float) -> dict:
    """When what stood open or unlocked from before the window into the night
    was left so (`last_night.began`), from its history in the day before."""
    ids = await asyncio.to_thread(
        last_night.left_before, mined["actions"], house, mined.get("lifecycle"),
        mined["start"], mined["end"], lo)
    found = await _states_between(ids, lo - last_night.LEFT_S, float(mined["start"]))
    return {eid: last_night.began(points) for eid, points in found.items()}


def _players() -> dict[str, dict]:
    """Which media players are one, off the last checks pass."""
    return {e: r["player"] for e, r in _NAMES.items()
            if e.startswith(media_rows.DOMAIN) and r.get("player")}


def _group_activity(mined: dict, rows: list[dict], house: dict,
                    now: float) -> dict:
    """`episodes.group` with everything the house can tell it — one call
    shared by the tab and its paragraph, so the two cannot group the same
    window two ways."""
    return episodes.group(
        rows, house.get("classes") or {}, now,
        live=_live_of(mined, house, now), people_trackers=house.get("people_trackers"),
        platforms=house.get("platforms") or {},
        lifecycle=mined.get("lifecycle") or [],
        own_names=house.get("own_names") or {},
        devices=house.get("devices") or {},
        before=house.get("opened") or {}, start=mined.get("start"),
        players=_players())


def _night_in(mined: dict, house: dict, now: float
              ) -> tuple[float, float, list[str]] | None:
    """The latest night that is over and wholly in this window, and the
    entities it needs from `_as_window_opened`. None when the logbook does
    not hold it: it was cut short, which loses its last hours, or a day
    paged back to has nothing from before the night, which is a logbook Home
    Assistant has cleared and not a quiet house."""
    if not mined.get("available") or mined.get("capped"):
        return None
    tz, _name = baselines.house_timezone()
    rows = mined["actions"]
    night = asleep.last_night(
        rhythm.profile(), mined["start"], mined["end"], tz,
        [a for a in rows
         if str(a.get("entity_id") or "").startswith("alarm_control_panel.")])
    if not night or not (_ends_now(mined, now)
                         or any(a["ts"] < night[0] for a in rows)):
        return None
    return *night, last_night.unknown(rows, house, mined.get("lifecycle"),
                                      mined["start"], mined["end"])


def _fault_ignored() -> frozenset[str]:
    """What the household ignored a house check's card about a device fault
    of: the fault is not that night's news again (#3006). Off the ledger's
    own fields, so one put back from History counts again. That the door
    opened is no fault, and is still said."""
    return frozenset(
        str(eid) for e in findings_store.settled_listing()
        if e.get("kind") == "ignored"
        and str(e.get("source") or "").startswith(("check:dev.", "check:net."))
        for eid in (e.get("entity_id"), *(e.get("items") or ())) if eid)


def _tell_night(lo: float, hi: float, grouped: dict, mined: dict, house: dict,
                now: float, narrowed: bool) -> dict | None:
    """The night as the Timeline opens on it: the sentence, and the rows
    that began and ended in it, taken out of ``grouped``. One that is still
    going, is a safety problem or left something offline stays in the list,
    and so does every row while a filter is on."""
    tz, _name = baselines.house_timezone()
    said = last_night.night(
        mined["actions"], house, mined.get("lifecycle"),
        mined["start"], mined["end"], lo, hi, tz,
        current=_ends_now(mined, now),
        names=dict(_NAMES), pairs=dict(_DOOR_PAIRS),
        set_aside=stop_watching_area.set_aside(now),
        doubted=_fault_ignored(),
        # Already lost then: a day paged back to may be from before.
        gone={e for e, heard in look_context_area._QUIET["dropped"].items()
              if heard <= mined["start"]},
        openers=closures.opener_locks(_NAMES, closures.load()))
    rows = [] if narrowed else [
        e for e in grouped["episodes"]
        if lo <= e["started"] and e["ended"] <= hi
        and not (e.get("open") or e.get("problem") or e.get("offline"))
        and str(e.get("last")).lower() not in episodes.DROPOUT_STATES]
    if not said and not rows:
        return None
    under = {id(e) for e in rows}
    grouped["episodes"] = [e for e in grouped["episodes"] if id(e) not in under]
    today = dt.datetime.fromtimestamp(now, tz).date()
    return {"start": lo, "end": hi, "said": said,
            "label": ("Last night" if dt.datetime.fromtimestamp(hi, tz).date()
                      == today else "On the night of " + numfmt.day(lo, tz, now)),
            "count": len(rows), "sections": episodes.sections({"episodes": rows})}


async def h_activity(request: web.Request) -> web.Response:
    """A window of the house's own history, as what HAPPENED in it.

    This used to answer with the mined rows themselves — one per state
    change, newest first — which is Home Assistant's own logbook with a
    cause column added, and on a real house it is hundreds of rows an hour
    of a sensor reporting a number. `episodes.group` is what turns that into
    the things a person would say happened, in sections they would look for.

    Fetched per request and never cached: this is a question somebody is
    asking now, the answer changes every few seconds, and a cache would be a
    second copy of the logbook to keep true.
    """
    start, end = _activity_window(request)
    try:
        mined = await _activity(start, end)
    except Exception as exc:  # noqa: BLE001 — a failed look is an answer
        log.warning("activity fetch failed: %s", exc)
        return web.json_response({"available": False, "error": str(exc)[:200],
                                  "sections": [], "away": [], "counts": {},
                                  "dropped": 0, "changes": 0, "episodes": 0,
                                  "start": start, "end": end})
    house = await _house_now() if mined.get("available") else {}
    if house.get("live"):
        _WORDED.update(classes=house["classes"], own_names=house["own_names"])
    now = time.time()
    try:
        night = await asyncio.to_thread(_night_in, mined, house, now)
    except Exception as exc:  # noqa: BLE001 — a sentence, never the tab
        log.warning("last night could not be read: %s", exc)
        night = None
    house["opened"] = await _as_window_opened(
        mined, house, now, night[2] if night else ())
    if night:
        try:
            house["left"] = await _left_since(mined, house, night[0])
        except Exception as exc:  # noqa: BLE001 — a sentence, never the tab
            log.warning("when a door was left open could not be read: %s", exc)

    def shape() -> dict:
        # Grouped over every change, and narrowed by cause afterwards with
        # the other filters (`_activity_narrow`), so the cause picker can be
        # counted the way the room and kind pickers are.
        grouped = _group_activity(mined, mined["actions"], house, now)
        # On the row it happened in, never in a block above the list: a
        # count of "somebody put things back 4×" is not something anybody
        # can act on, where *this* row being the one they undid is.
        episodes.mark_overrides(grouped, mined.get("overrides") or [])
        # When the house was empty is read over the whole window, before
        # any room or name narrows it: a span is about people, and a
        # filter on the lounge must not invent one.
        away = episodes.away_spans(grouped, now)
        areas, kinds, causes = _activity_narrow(grouped, request.query)
        # What the window adds up to, before the night's rows leave the list.
        changes = sum(e["count"] for e in grouped["episodes"])
        happened = len(grouped["episodes"])
        told = None
        try:
            told = night and _tell_night(
                *night[:2], grouped, mined, house, now,
                any(request.query.get(k) for k in ("area", "kind", "cause", "q")))
        except Exception as exc:  # noqa: BLE001 — a sentence, never the tab
            log.warning("last night could not be said: %s", exc)
        return {
            "available": True,
            "error": "",
            "start": mined["start"],
            "end": mined["end"],
            # The window that was actually used, not the one asked for: a
            # request for a week gets two days, and a caller echoing its
            # own argument would report a window it never had.
            "hours": diagnostics_area._window_hours(mined["start"], mined["end"]),
            # The night in a sentence with its rows, or None.
            "night": told,
            "sections": episodes.sections(grouped),
            # When the house was empty — the one thing here Home Assistant
            # holds every fact for and has never said.
            "away": away,
            # Every room, kind and cause this window holds something in,
            # with how many — each counted under the OTHER filters in
            # force, never its own, so a picker never offers only what is
            # already on screen and never offers what would empty it.
            "areas": areas,
            "kinds": kinds,
            "cause_facets": causes,
            "counts": mined["counts"],
            "causes": list(actions.CAUSES),
            "capped": mined.get("capped", False),
            # What was NOT shown, and why. A list that quietly drops nine
            # tenths of its input is the thing this replaced.
            "dropped": grouped["dropped"],
            "changes": changes,
            "episodes": happened,
            **_activity_rows(mined, request.query),
        }

    return web.json_response(await asyncio.to_thread(shape))


ACTIVITY_ROWS_DEFAULT = 200
ACTIVITY_ROWS_MAX = 1000


def _activity_rows(mined: dict, query) -> dict:
    """The mined change rows, for a caller that asks for them by `limit`.

    The MCP `get_activity` tool reads `total` and `actions` off this route
    and always sends `limit`; the Timeline never does, and reads episodes.
    So a request carrying `limit` gets the rows — newest first, narrowed by
    `cause`, capped at `ACTIVITY_ROWS_MAX` — and one without gets none, as
    before (a page of rows nobody draws is a page the tab does not need).
    """
    if "limit" not in query:
        return {}
    try:
        limit = int(query.get("limit") or ACTIVITY_ROWS_DEFAULT)
    except (TypeError, ValueError):
        limit = ACTIVITY_ROWS_DEFAULT
    limit = max(1, min(ACTIVITY_ROWS_MAX, limit))
    cause = str(query.get("cause") or "").strip()[:40]
    rows = [r for r in (mined.get("actions") or []) if isinstance(r, dict)]
    if cause in actions.CAUSES:
        rows = [r for r in rows if r.get("cause") == cause]
    rows.sort(key=lambda r: float(r.get("ts") or 0), reverse=True)
    return {"total": len(rows),
            "actions": [{k: v for k, v in r.items() if k != "run"}
                        for r in rows[:limit]],
            "overrides": [actions.as_one(undo) for undo in
                          actions.occasions(mined.get("overrides"))]}


def _activity_narrow(grouped: dict, query) -> tuple[list[dict], list[dict], list[dict]]:
    """Stamp each episode with its room and narrow the window to a room, a
    kind of thing, a cause and words, in place — before `episodes.sections`
    caps each block, or a filter would search only the rows that survived
    the cap.

    The room is off the last checks pass's registry (`_NAMES`), never a
    fetch of its own; an entity nobody has put in a room is in none, and the
    filter for "No room" is how somebody finds what needs one.

    Returns the room, kind and cause facets, each **counted under every
    OTHER filter in force and never its own** — ordinary faceted search.
    Pick the kitchen and the kind pills count what is in the kitchen, and a
    kind the kitchen holds nothing of drops out, while the room picker still
    lists every room (counted under the kind and the words), so picking one
    never shrinks the list of others. A cause matches an episode when any
    change in it had that cause.
    """
    area = str(query.get("area") or "").strip()[:120]
    kind = str(query.get("kind") or "").strip()[:40]
    cause = str(query.get("cause") or "").strip()[:40]
    if cause not in actions.CAUSES:
        cause = ""
    words = [w for w in str(query.get("q") or "").lower().split() if w][:8]
    eps = grouped.get("episodes") or []
    def area_of(eid: str) -> str:
        row = _NAMES.get(eid or "") or {}
        return str(row.get("area") or "") if isinstance(row, dict) else ""

    for ep in eps:
        ep["area"] = area_of(ep.get("entity_id") or "")
        if ep.get("kind") == "together" or ep.get("reconnect"):
            # Covers moved at once, or that lost connection: their room when they share one.
            rooms = {area_of(e) for e in ep.get("entities") or []}
            ep["area"] = rooms.pop() if len(rooms) == 1 else ""

    def causes_of(ep: dict) -> set[str]:
        got = {c for c, n in (ep.get("causes") or {}).items() if n}
        if ep.get("cause"):
            got.add(str(ep["cause"]))
        return got or {"unattributed"}

    def passes(ep: dict, skip: str = "") -> bool:
        if skip != "area" and area and (ep["area"] or "-") != area:
            return False
        if skip != "kind" and kind and ep.get("subject") != kind:
            return False
        if skip != "cause" and cause and cause not in causes_of(ep):
            return False
        if words:
            hay = " ".join([str(ep.get("name") or ""), str(ep.get("entity_id") or ""),
                            ep["area"], *map(str, ep.get("names") or []),
                            *map(str, ep.get("entities") or [])]).lower()
            if not all(w in hay for w in words):
                return False
        return True

    area_counts: dict[str, int] = {}
    kind_counts: dict[str, int] = {}
    cause_counts: dict[str, int] = {}
    for ep in eps:
        if passes(ep, "area"):
            key = ep["area"] or "-"
            area_counts[key] = area_counts.get(key, 0) + 1
        if passes(ep, "kind"):
            subj = ep.get("subject") or ""
            kind_counts[subj] = kind_counts.get(subj, 0) + 1
        if passes(ep, "cause"):
            for c in causes_of(ep):
                cause_counts[c] = cause_counts.get(c, 0) + 1

    if area or kind or cause or words:
        grouped["episodes"] = [e for e in eps if passes(e)]
    areas = [{"id": k, "label": "No room" if k == "-" else k, "count": n}
             for k, n in sorted(area_counts.items(),
                                key=lambda kv: (kv[0] == "-", kv[0].lower()))]
    kinds = [{"id": spec["id"], "label": spec["label"],
              "count": kind_counts[spec["id"]]}
             for spec in episodes.SUBJECTS if kind_counts.get(spec["id"])]
    causes = [{"id": c, "count": cause_counts[c]}
              for c in actions.CAUSES if cause_counts.get(c)]
    return areas, kinds, causes


# One paragraph per window, kept against the window it is about. Pressing
# twice must not cost twice, and the answer cannot change without the
# window changing — but a window that ends "now" moves, so the key rounds
# to the minute rather than pretending an open-ended one is stable.
_ACTIVITY_SUMMARIES: dict[tuple[int, int], dict] = {}
_ACTIVITY_SUMMARY_MAX = 12


async def h_activity_summary(request: web.Request) -> web.Response:
    """What this window adds up to, in a paragraph — and it is a PRESS.

    Everything else on this tab is arithmetic over one fetch, so opening it
    is free however often somebody does. This is the part that spends, so
    it is a button rather than something that happens on arrival: a Claude
    run behind a tab that refreshes on every visit is the "refresh
    everything" control this panel deleted, with a nicer name.

    It skips the usage budget and not the credential,
    which is one promise with two halves: automatic runs pause, and asking
    by hand always runs.
    """
    if not await asyncio.to_thread(engine.get_auth):
        raise web.HTTPConflict(
            text="brAIn is not signed in, so there is nothing to ask.")
    start, end = _activity_window(request)
    key = (int(start // 60), int(end // 60))
    cached = _ACTIVITY_SUMMARIES.get(key)
    if cached:
        return web.json_response({**cached, "cached": True})
    unreadable = ("Home Assistant's logbook could not be read, so there is "
                  "nothing to summarise.")
    try:
        mined = await _activity(start, end)
    except Exception as exc:  # noqa: BLE001
        # The exception's own text goes to the LOG and not into the reply.
        # A fetch that raised and a logbook that answered `available: false`
        # are the same thing from out here — which is why they share a
        # sentence — and the half a person could act on is the same either
        # way, where the half they could not is a stack trace in a panel.
        log.warning("activity summary: the logbook could not be read: %s", exc)
        raise web.HTTPBadGateway(text=unreadable) from exc
    if not mined.get("available"):
        raise web.HTTPBadGateway(text=unreadable)
    house = await _house_now()
    now = time.time()
    house["opened"] = await _as_window_opened(mined, house, now)

    def build() -> tuple[dict, str]:
        # What is summarised is what the person is looking at, so it is
        # grouped the way the tab groups it.
        grouped = _group_activity(mined, mined["actions"], house, now)
        episodes.mark_overrides(grouped, mined.get("overrides") or [])
        payload = {
            "start": mined["start"], "end": mined["end"],
            "sections": episodes.sections(grouped),
            "away": episodes.away_spans(grouped, now),
            "dropped": grouped["dropped"],
        }
        # The house's own zone, named rather than assumed: every clock in
        # the prompt is this process's local time, and a run told which
        # zone it is reading cannot place an evening in somebody's morning.
        _tz, tz_name = baselines.house_timezone()
        return payload, episodes.summary_prompt(
            payload, tz_name, stop_watching_area.set_aside(now))

    payload, prompt = await asyncio.to_thread(build)
    if not payload["sections"]:
        raise web.HTTPConflict(
            text="Nothing happened in this window, so there is nothing to "
                 "say about it.")
    # Tool-less: the episodes in the prompt are the whole input, and a run
    # with reading tools wrote about the rows the tab leaves out on purpose.
    result = await _claude(
        engine.run_claude, prompt, episodes.SUMMARY_SYSTEM, eff_model(),
        episodes.SUMMARY_TIMEOUT_S, episodes.SUMMARY_MAX_TURNS, "activity",
        job="episode_summary", priority=run_queue.PRESS)
    text = str(result.get("text") or "").strip()
    if not result.get("ok"):
        raise web.HTTPBadGateway(
            text=str(result.get("error") or "the run did not finish")[:200])
    if len(text) < episodes.SUMMARY_MIN_CHARS:
        # `brief.py`'s floor: a four-word summary is worse than the silence
        # it replaced, and reporting one as an answer teaches somebody the
        # button does nothing.
        raise web.HTTPBadGateway(
            text="The reply was too short to be an answer. Try again.")
    answer = {"summary": text, "start": mined["start"], "end": mined["end"],
              "run_id": str((result.get("meta") or {}).get("session_id") or ""),
              "cached": False}
    _ACTIVITY_SUMMARIES[key] = answer
    while len(_ACTIVITY_SUMMARIES) > _ACTIVITY_SUMMARY_MAX:
        _ACTIVITY_SUMMARIES.pop(next(iter(_ACTIVITY_SUMMARIES)))
    return web.json_response(answer)


async def h_activity_entity(request: web.Request) -> web.Response:
    """Why one entity is the way it is: its recent changes and their causes.

    The deterministic half of "why did that happen". What is left — whether
    the automation that did it was right to — is a question for the model,
    and it answers it from this rather than from a state with no cause on
    it.
    """
    entity_id = request.match_info["entity_id"]
    # Validated at the edge, before it can reach a URL this process asks
    # Core for. An id that is not an entity id is not a house this cannot
    # read — it is a request that was never answerable.
    if not actions.is_entity_id(entity_id):
        return web.json_response(
            {"error": "not an entity id", "entity_id": entity_id[:64],
             "changes": [], "available": False}, status=400)
    start, end = _activity_window(request)
    try:
        # Filtered at the logbook rather than after it: this is a per-row
        # press on a list that may be hundreds of rows long, and re-reading
        # the whole window for one entity is the difference between a tap
        # and a wait on the hardware most of these run on.
        mined = await _activity(start, end, entity_id)
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"available": False, "error": str(exc)[:200],
                                  "entity_id": entity_id, "changes": []})
    klass = _WORDED["classes"].get(entity_id) or _device_class(entity_id)
    return web.json_response({
        "available": mined["available"],
        "error": mined.get("error") or "",
        "entity_id": entity_id,
        "start": start, "end": end,
        # The last few as Home Assistant logged them, for the
        # `explain_change` tool; the Timeline lists every one in words.
        "changes": actions.explain(mined["actions"], entity_id),
        "lines": episodes.lines(
            [a for a in mined["actions"] if a["entity_id"] == entity_id],
            entity_id, klass, _WORDED["own_names"].get(entity_id, "")),
    })


def routes(app: web.Application) -> None:
    app.router.add_get("/api/activity", h_activity)
    app.router.add_get("/api/activity/entity/{entity_id}", h_activity_entity)
    app.router.add_post("/api/activity/summary", h_activity_summary)
