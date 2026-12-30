"""brAIn's own list, worked one item a night."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path

from aiohttp import web

import automation_writer
import backlog
import chat_session
import conditions
import consequence
import devloop
import devloop.upstream
import devloop_archive
import features
import findings_store
import gate
import healing
import house_rules
import interventions
import journal
import night_jobs
import personality
import playbooks
import proposals
import routines
import timed_actions

import areas.action_gate as action_gate_area
import areas.healing as healing_area
import areas.proposing as proposing_area
import areas.timed as timed_area
from areas.common import _NAMES, _json_body, _local_now

log = logging.getLogger("brain")

# -- brAIn's own list, worked one item a night (#1903; `backlog.py`) --------

OWN_WORK_STATE: dict = {"running": False, "last": None}
OWN_WORK_SOURCE = "own_work"


# Keys a script step may carry that call nothing themselves (`_own_steps`).
_OWN_QUIET_KEYS = frozenset({
    "alias", "enabled", "continue_on_error", "delay", "wait_template",
    "wait_for_trigger", "timeout", "condition", "conditions", "variables",
    "stop", "error", "response_variable", "if", "data", "target",
    "entity_id", "metadata"})
_OWN_NESTED_KEYS = ("sequence", "default", "then", "else", "parallel")
# Keys that make a step run something, so a `condition:` beside one is
# not a plain condition step.
_OWN_RUN_KEYS = frozenset(_OWN_NESTED_KEYS) | {
    "choose", "repeat", "if", "scene", "event", "action", "service",
    "sequence", "wait_for_trigger", "stop"}


def _own_steps(config) -> tuple[list[dict], bool]:
    """Every step of an automation that calls something, as the
    `call_service` the gate's own consequence reader takes, nested steps
    (`choose`, `if`, `repeat`, `sequence`, `parallel`) included — and
    whether any step was one the floors cannot read (a device action, a
    `scene:` shorthand, an event, a call with no domain). An unreadable
    step is never allowed unattended: the floors cannot say it is safe."""
    out: list[dict] = []
    unreadable = False

    def seq(node):
        if node is None:
            return
        for item in node if isinstance(node, list) else [node]:
            step(item)

    def step(node):
        nonlocal unreadable
        if not isinstance(node, dict):
            unreadable = True
            return
        call = node.get("action") or node.get("service")
        if not call and "condition" in node:
            # A condition step (`condition: state`, `and`, `template`…)
            # only reads the house; its own keys are the test's. One that
            # also carries something that could run (a nested sequence, a
            # scene, an event) is not one the floors can vouch for.
            if set(node) & _OWN_RUN_KEYS:
                unreadable = True
            return
        if call:
            call = str(call)
            if "." not in call:
                unreadable = True
                return
            domain, service = call.split(".", 1)
            data = dict(node.get("data") or {}) \
                if isinstance(node.get("data"), dict) else {}
            for key in ("target", "entity_id"):
                value = node.get(key)
                if isinstance(value, dict):
                    data.update(value)
                elif value:
                    data["entity_id"] = value
            out.append({"domain": domain, "service": service, "data": data})
            return
        if node.get("device_id") and node.get("type"):
            # The editor's own device action: `cover`'s `open` is `open_cover`.
            domain, does = str(node.get("domain")), str(node["type"])
            if domain == "cover":
                does = {"open": "open_cover", "close": "close_cover",
                        "set_position": "set_cover_position"}.get(does, does)
            out.append({"domain": domain, "service": does, "data": {
                k: v for k, v in node.items() if k not in ("domain", "type")}})
        for key in _OWN_NESTED_KEYS:
            seq(node.get(key))
        choose = node.get("choose")
        for option in choose if isinstance(choose, list) else (
                [choose] if choose else []):
            seq(option.get("sequence") if isinstance(option, dict) else option)
        if isinstance(node.get("repeat"), dict):
            seq(node["repeat"].get("sequence"))
        known = _OWN_QUIET_KEYS | set(_OWN_NESTED_KEYS) | {"choose", "repeat"}
        if set(node) - known:
            unreadable = True

    if isinstance(config, dict):
        seq(config.get("actions") if "actions" in config
            else config.get("action"))
    return out, unreadable


def _live_automation(entry_id: str) -> dict | None:
    """The entry in automations.yaml with this id, read now, parsed the way
    the checks snapshot parses it (Home Assistant's tags tolerated)."""
    from checks._util import load_yaml_file  # noqa: PLC0415

    data = load_yaml_file(os.path.join(automation_writer.CONFIG_DIR,
                                       automation_writer.AUTOMATIONS_FILE))
    found = [e for e in data or [] if isinstance(e, dict)
             and str(e.get("id") or "") == entry_id] \
        if isinstance(data, list) else []
    return found[0] if len(found) == 1 else None


def _own_rebase(row: dict) -> tuple[dict | None, str]:
    """A proposal that edits somebody's automation, made true of the entry
    as it is NOW, or `(None, why)`.

    The row's config is the whole automation as it was when offered, and
    the accept splices it over the live entry — so a hand edit since, or a
    second change brAIn applied to the same routine, would be silently
    undone. A routine addition (`adds`) is re-derived onto the live entry
    (so a second habit on the same routine still lands beside the first);
    anything else must find the entry exactly as it was built from
    (`built_from`), or nothing is written."""
    if not row.get("edits"):
        return row, ""
    live = _live_automation(str(row["edits"]))
    if live is None:
        return None, ("the automation it changes is no longer in "
                      "automations.yaml as one entry, so brAIn did not write it")
    adds = row.get("adds") if isinstance(row.get("adds"), dict) else None
    if adds:
        entity = str(adds.get("entity_id") or "")
        if routines._mentions(live, entity):
            return None, "the routine already does this"
        config = routines.with_action(live, str(adds.get("service") or ""),
                                      entity)
        if config != row.get("config"):
            row = proposals.rebase(int(row["ts"]), config) or row
            if row.get("config") != config:
                return None, "brAIn could not bring the offer up to date"
        return row, ""
    if not row.get("built_from") or \
            proposals.config_digest(live) != row["built_from"]:
        return None, ("the automation was changed after this was offered, so "
                      "brAIn did not write over it")
    return row, ""


def _press_rebase(row: dict) -> tuple[dict | None, str]:
    """`_own_rebase` for a yes somebody pressed: the same promise, that
    nothing done to the automation since the offer is written over, kept by
    making the change again on the automation as it is now where that can be
    done. Only the nightly step has to stop at any difference at all."""
    edits = str(row.get("edits") or "")
    if not edits or row.get("adds"):
        return _own_rebase(row)
    live = _live_automation(edits)
    if live is None:
        return _own_rebase(row)          # its own sentence for "gone"
    if row.get("kind") == "condition":
        config = conditions.rederived(row.get("config") or {}, live)
        if config is None:
            return None, "the automation already has this condition"
    elif row.get("source") == "playbook":
        config = playbooks.steadier(live, edits.removeprefix("brain_playbook_"))
        if config is None:
            return None, "the automation was changed after this was offered"
    elif row.get("built_from"):
        return _own_rebase(row)
    else:
        return row, ""                   # filed before that was recorded
    if config != row.get("config"):
        row = proposals.rebase(int(row["ts"]), config) or row
        if row.get("config") != config:
            return None, "brAIn could not bring the offer up to date"
    return row, ""


async def _own_work_verdict(row: dict) -> tuple[str, str, bool]:
    """May the nightly step accept this proposal on its own?

    `(verdict, why, held)`. Decided in code, never by a model, in the order
    every other path keeps: the floors (the tripwire, the protected list)
    over every step the automation would run, then the household's own
    house rules at the minute it would run them, then "Let brAIn act
    without asking" — off, it is a proposal and nothing changes. `allow`
    is the only answer that writes anything. `held` marks an answer the
    night cannot change (a house rule that says ask)."""
    config = row.get("config")
    steps, unreadable = _own_steps(config)
    if not steps:
        return "deny", "brAIn could not read what this change would do", True
    if unreadable:
        # A step the floors cannot read is never allowed unattended; the
        # household can still accept it with the press.
        return "ask", ("it has a step brAIn cannot check against your "
                       "protected list and house rules, so it waits for you"), True
    triggers = (config.get("triggers") or config.get("trigger") or []) \
        if isinstance(config, dict) else []
    triggers = triggers if isinstance(triggers, list) else [triggers]
    minutes = sorted({m for t in triggers for m in routines._times_of(t)}) \
        or [action_gate_area._local_minute()]
    rules = await asyncio.to_thread(house_rules.load)
    tool = consequence.MCP_PREFIX + "call_service"
    worst: tuple[str, str] | None = None
    for step in steps:
        try:
            view = await asyncio.wait_for(
                action_gate_area._gate_view(tool, step, False, states=False), action_gate_area.GATE_TIMEOUT_S)
        except Exception as exc:  # noqa: BLE001 — unread is never allow
            return "ask", f"could not read the house: {type(exc).__name__}", \
                False
        cons = consequence.resolve(tool, step, view)
        floor = gate.floors(cons, OWN_WORK_SOURCE, False)
        if floor:
            gate.STATE["floor"] += 1
            return "deny", floor[1], True
        for minute in minutes:
            rule = house_rules.decide(cons, rules, minute)
            if rule and (worst is None or rule[0] == "deny"):
                worst = rule
    if worst and worst[0] == "deny":
        return "deny", worst[1], True
    if not timed_area._acts_without_asking():
        return "ask", ("brAIn is set to ask first, so it waits for your yes"), False
    if worst:
        return "ask", worst[1], True
    return "allow", "brAIn is set to act without asking", False


def _chat_leftovers(now: float) -> list[dict]:
    """Chat requests left unfinished, read from the kept transcripts."""
    out = []
    base = Path(chat_session.TRANSCRIPT_DIR)
    try:
        paths = sorted(base.glob("*.json"))
    except OSError:
        return []
    for path in paths:
        try:
            if now - path.stat().st_mtime > backlog.CHAT_KEEP_S:
                continue
            data = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        sid = str(data.get("session_id") or path.stem)
        if not chat_session.safe_id(sid):
            continue
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
        fts = int(meta.get("finding_ts") or 0)

        def still_open(fts=fts) -> bool:
            row = findings_store.get(fts) if fts else None
            return bool(row) and row.get("status") == "open"

        found = backlog.unfinished(data.get("events") or [], now, still_open)
        if found:
            out.append(backlog.chat_item(sid, found))
    return out


def _backlog_listing(now: float | None = None) -> dict:
    """The list as the panel and the nightly step read it."""
    now = time.time() if now is None else now
    state = backlog.load()
    acts = timed_area._acts_without_asking()
    listed = backlog.items(
        proposals.listing(), _chat_leftovers(now), state["dropped"],
        backlog.refused_ids(state["log"]),
        () if acts else backlog.offered_ids(state["log"]))
    return {"items": listed, "state": state, "acts": acts, "now": now}


def upstream_waits(settings: dict) -> tuple[list[dict], dict[int, str]]:
    """What `backlog.upstream_counts` counts: the reports, and the release
    each fixed one waits for. For Notes and Settings › Developer alike."""
    reports = [{**e, "fp": fp} for fp, e in
               devloop.upstream.all_reports().items() if isinstance(e, dict)]
    rows = [{**e, "product": devloop.upstream.product_of(e),
             "rolling": bool((devloop.STREAMS.get(e.get("stream")) or {}).get("rolling"))}
            for e in devloop_archive.decorate(reports, settings)]
    return rows, {r["issue"]: r["fixed_in"]
                  for r in devloop.upstream.awaiting_update()}


def _waits_upstream(_now: float, _listed: list[dict]) -> dict:
    """Nothing while the Development loop is off: nobody is asked then."""
    if not devloop.enabled():
        return backlog.upstream_counts([], {})
    return backlog.upstream_counts(*upstream_waits(devloop.load_settings()))


def _waits_scheduled(now: float, listed: list[dict]) -> dict:
    working = {it.get("ts") for it in listed if it.get("workable")}
    looks = [(r, nxt[1]) for r in interventions.read()["rows"]
             if (nxt := interventions.next_look(r))]
    trials = [r for r in proposals.listing() if r.get("status") == "trialling"
              and not proposals.trial_due(r, now) and r.get("ts") not in working]
    return backlog.scheduled_rows(
        timed_actions.listing(now, _NAMES)["tasks"], looks, trials)


def _waits(now: float, listed: list[dict]) -> dict:
    """What waits somewhere else, by whom or what it waits for: read off
    the stores that hold it, for the page alone. A store that cannot be
    read is said (None), never shown as nothing waiting."""
    out = {}
    for group, read in (("upstream", _waits_upstream),
                        ("scheduled", _waits_scheduled)):
        try:
            out[group] = read(now, listed)
        except Exception as exc:  # noqa: BLE001 — the rest still shows
            log.warning("own list: %s could not be read: %s", group, exc)
            out[group] = None
    return out


def _backlog_payload() -> dict:
    got = _backlog_listing()
    nxt = backlog.next_item(got["items"])
    due, why = False, ""
    try:
        due, why = healing_area._healing_window(got["now"])
    except Exception as exc:  # noqa: BLE001 — a dev checkout has no rhythm
        why = str(exc)[:120]
    return {
        "items": got["items"],
        "next": nxt["id"] if nxt else "",
        "waits": _waits(got["now"], got["items"]),
        "done": backlog.done(got["state"]["log"], got["now"]),
        "acts": got["acts"],
        "on": features.on("learning_loop"),
        "when": "" if due else why,
        "name": personality.assistant_name(),
    }


async def run_own_work(now: float | None = None) -> dict:
    """One night's step: the next item on brAIn's own list, and only that.

    The night is marked before anything is tried, so a restart does not
    work a second item. The item is a proposal a producer composed in code;
    accepting it is `_decide_proposal`'s accept — write, reload, verify,
    settle, Undo — the press a person makes, marked `by` this step so
    History says who did it."""
    if OWN_WORK_STATE["running"]:
        return {"error": "already running"}
    OWN_WORK_STATE["running"] = True
    now = time.time() if now is None else now
    night = healing.night_key(_local_now(now))
    try:
        got = await asyncio.to_thread(_backlog_listing, now)
        await asyncio.to_thread(backlog.mark_night, night)
        item = backlog.next_item(got["items"])
        if item is None:
            out = {"night": night, "outcome": "nothing"}
            OWN_WORK_STATE["last"] = out
            return out
        row = await asyncio.to_thread(proposals.get, item["ts"])
        if row is None or row.get("status") not in proposals.OPEN_STATUSES:
            out = {"night": night, "outcome": "nothing"}
            OWN_WORK_STATE["last"] = out
            return out
        rebased, stale = await asyncio.to_thread(_own_rebase, row)
        if rebased is None:
            verdict, why, held = "ask", stale, True
        else:
            row = rebased
            verdict, why, held = await _own_work_verdict(row)
        if verdict == "allow":
            payload, code = await proposing_area._decide_proposal(
                int(row["ts"]), "accept", by=OWN_WORK_SOURCE)
            outcome = backlog.APPLIED if code == 200 else backlog.FAILED
            why = "" if code == 200 else str(payload.get("error") or "")
        elif verdict == "deny":
            outcome = backlog.REFUSED
        else:
            outcome = backlog.OFFERED
        entry = await asyncio.to_thread(backlog.record, {
            "at": time.time(), "item": item["id"], "title": item["title"],
            "source": item.get("source"), "outcome": outcome,
            "reason": why, "held": held}, night)
        journal.record(OWN_WORK_SOURCE, outcome,
                       ok=outcome in (backlog.APPLIED, backlog.OFFERED),
                       error="" if outcome == backlog.APPLIED else why,
                       extra={"item": item["id"]})
        out = {"night": night, **entry}
        OWN_WORK_STATE["last"] = out
        log.info("own list: %s — %s", outcome, item["title"])
        return out
    except Exception as exc:  # noqa: BLE001 — a bad night must not take the loop
        log.warning("own list step failed: %s", exc)
        return {"error": str(exc)[:300], "night": night}
    finally:
        OWN_WORK_STATE["running"] = False


async def _own_work_tick(now: float) -> None:
    """Once a night, in the window `healing` measured (quiet hours, else an
    hour past the settle time), while the Learning loop is on."""
    if not features.on("learning_loop"):
        return
    due, _why = healing_area._healing_window(now)
    if not due:
        return
    night = healing.night_key(_local_now(now))
    if (await asyncio.to_thread(backlog.load))["night"] != night \
            and not night_jobs.skipped("own_work", now):
        await run_own_work(now)


async def h_backlog(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_backlog_payload))


async def h_backlog_drop(request: web.Request) -> web.Response:
    """The household takes a chat request off the list."""
    body = await _json_body(request)
    if not await asyncio.to_thread(backlog.drop, str(body.get("id") or "")):
        raise web.HTTPBadRequest(text="only a chat request can be dropped")
    return web.json_response(await asyncio.to_thread(_backlog_payload))


def routes(app: web.Application) -> None:
    app.router.add_get("/api/backlog", h_backlog)
    app.router.add_post("/api/backlog/drop", h_backlog_drop)
