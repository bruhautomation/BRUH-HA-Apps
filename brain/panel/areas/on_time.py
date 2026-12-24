"""Whether what brAIn does on a schedule still comes: the facts `on_time` judges."""
from __future__ import annotations

import datetime as dt
import logging

import engine
import house
import house_book
import notes_store
import on_time
import rhythm
import schedule_store
import settings_store
import sre

import areas.checks as checks_area
import areas.maintainer as maintainer_area
import areas.resident_look as resident_look_area
import areas.weekly as weekly_area
from areas.common import _notify_route

log = logging.getLogger("brain")


def _weekly(gate: str) -> dict:
    on, _day = weekly_area._weekly_enabled()
    notes = [n["at"] for n in notes_store.listing()["notes"]
             if n.get("kind") == "weekly"]
    return {"off": "its switch is off" if not on else
            "" if _notify_route().phones else "no phone is chosen for messages",
            "last": max(notes, default=0),
            # A week brAIn looked at before it kept how the look ended.
            "evidence": max([*notes, weekly_area.WEEKLY_STATE["last_checked"]])}


def _access(gate: str) -> dict:
    return {"off": "" if checks_area.eff_checks_interval_hours() > 0
            else "the house checks are switched off",
            "last": schedule_store.get(maintainer_area.ACCESS_STAMP_KEY),
            "holding": gate}


def _book(gate: str) -> dict:
    state = house_book.load()
    return {"off": "" if state.get("opted_in") else "nobody has asked for one",
            "last": (state.get("book") or {}).get("at"), "holding": gate}


def _sre(gate: str) -> dict:
    last = sre.load().get("last") or {}
    # A night the log could not be read is not a night it was checked.
    read = (last.get("available") or {}).get("log")
    # Asked once a night, so what held it then is the reason and not now's.
    held = maintainer_area.MAINT_STATE["sre"]["held"]
    return {"last": last.get("at") if read else 0, "holding": held or gate}


def _wake(gate: str, now: float) -> dict:
    said = rhythm.progress(now=now)
    days = sorted(rhythm.load().get("days") or {})
    try:
        first = dt.datetime.fromisoformat(days[0]).timestamp() if days else 0
    except ValueError:
        first = 0
    stopped = said["state"] == house.STALE
    answered = said["state"] in (house.READY, house.UNAVAILABLE)
    return {"last": now if answered else said.get("updated_at") if stopped else 0,
            "evidence": first,
            "holding": "" if answered or stopped else
            said["reason"] if days else
            "brAIn has not seen anybody do anything by hand"}


def rows(now: float) -> dict[str, dict]:
    """Every regular job's facts (`on_time.row`). One that cannot be read is
    left out: "I could not look" is not "it stopped"."""
    kept = on_time.load()
    settings = settings_store.load()
    # What stops every run brAIn starts on its own. Not signed in is the
    # verdict's own first line, and paused was somebody's choice.
    stopped = ("brAIn is not signed in to Claude" if not engine.get_auth()
               else "")
    paused = "" if settings.get("auto_enabled") else "automatic runs are paused"
    gate = "" if stopped or paused else resident_look_area._resident_gate(settings)
    away_s = max(on_time.AWAY_S,
                 2 * 3600 * checks_area.eff_checks_interval_hours())
    out = {}
    for name, read in {
            "weekly": _weekly, "access": _access, "book": _book, "sre": _sre,
            "wake": lambda gate: _wake(gate, now)}.items():
        try:
            facts = read(gate)
            if name != "wake":
                facts["off"] = facts.get("off") or stopped or (
                    paused if name != "weekly" else "")
            out[name] = on_time.row(name, kept, now, away_s=away_s, **facts)
        except Exception as exc:  # noqa: BLE001 — the others still answer
            log.debug("could not read the regular job %s: %s", name, exc)
    return out


on_time.READER = rows


def note(now: float) -> None:
    """Called by `run_checks` once a pass: since when each job has been on."""
    try:
        on_time.note(rows(now), now)
    except Exception as exc:  # noqa: BLE001 — never the pass
        log.warning("could not note the regular jobs: %s", exc)


def diagnostics(now: float) -> dict:
    """For the health verdict and Diagnostics' Regular jobs row."""
    facts = rows(now)
    return {"late": on_time.late(facts, now), "jobs": on_time.lines(facts, now)}
