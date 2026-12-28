"""The garden's season, as facts brAIn remembers without being told.

BRUH Garden holds every pick, and its integration publishes the season's totals
on one sensor: the state is the season's weight and ``by_crop`` carries each
crop's weight, picks, value and last pick. Nothing put that into brAIn's
memory, so "how have the tomatoes done this year" was a question the chat
answered by going to look, and a card about the garden started from nothing.

So each checks pass reads that sensor out of the states it already fetched —
no request of its own — and keeps ONE fact per crop (`facts_store.
replace_keyed`): the figure moves with every pick, so a fact per pass would
be a pile of old totals, each still true when it was said. Every fact
expires a few days on, so a garden whose integration went away does not go
on being described as it was in August.

"I could not look" and "nothing was picked" are different answers: no
sensor, an unavailable one or one with no ``by_crop`` list leaves the facts
as they are; a list that is empty (a new season) clears them.

**And once a season, the end of it** (`season_end`, `season_card`). When
no pick has been logged for `SEASON_QUIET_DAYS` (the newest ``last_at`` on
the crop rows), brAIn writes ONE summary of the season through the
milestone cards (`milestones`' ``garden`` entry, on the Knowledge tab): the
crops that were worth the most, the pounds each crop gave per pick, and the
crops sprayed most for every pound picked. It is built here from the
sensor's own numbers rather than by a model, so the figures are the
garden's and it costs no run. Once is the milestone's settled key, whose
mark is the season's year: a restart, the next day and the next pass find
it settled, and only a later year writes another. No sensor, no crop rows
or no pick at all writes nothing.

A row's ``sprays`` (BRUH Garden 0.2.9 and later) is this season's spray
count on that crop, 0 when it was never sprayed. An older BRUH Garden sends
no ``sprays`` at all, and that is "unknown", never 0: such a crop is left
out of the sprays ranking rather than shown as never sprayed.
"""
from __future__ import annotations

import datetime as dt
import html
import math
import time

import facts_store

SOURCE = "bruh_garden"
# The attribute naming what a sensor holds, and the name the attribute and the
# facts had before BRUH Garden 0.4.0.
KIND_ATTR = "bruh_garden"
OLD_NAME = "gardenrx"
HARVEST_KIND = "harvest"
PREDICATE = "garden:"
EXPIRES_DAYS = 4
MAX_CROPS = 60
NAME_MAX = 60
_NO_READING = frozenset({"unavailable", "unknown", ""})
# How long with no pick logged before the season is taken as over.
SEASON_QUIET_DAYS = 30
# How many crops the summary names in each ranking.
SEASON_TOP = 3


def harvest_sensor(states: dict) -> tuple[str, dict] | None:
    """The harvest sensor's entity id and attributes, or None."""
    for eid, row in sorted((states or {}).items()):
        if not isinstance(row, dict):
            continue
        attrs = row.get("attributes") or {}
        if isinstance(attrs, dict) and HARVEST_KIND in (
                attrs.get(KIND_ATTR), attrs.get(OLD_NAME)):
            if str(row.get("state") or "").lower() in _NO_READING:
                return None
            return eid, attrs
    return None


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _amount(value: float) -> str:
    return f"{value:,.1f}".rstrip("0").rstrip(".") if value % 1 else f"{value:,.0f}"


def _crop_name(value) -> str:
    return " ".join(str(value or "").split())[:NAME_MAX]


def crop_fact(crop: dict, year, subject: str, now: float) -> dict | None:
    """One crop's season, as the fact the store keeps. None for a row that
    names no crop."""
    name = _crop_name(crop.get("crop"))
    if not name:
        return None
    lb = _number(crop.get("lb")) or 0.0
    count = _number(crop.get("count")) or 0.0
    picks = int(_number(crop.get("picks")) or 0)
    value = _number(crop.get("value")) or 0.0
    parts = []
    if lb > 0:
        parts.append(f"{_amount(lb)} lb")
    if count > 0:
        parts.append(f"{_amount(count)} counted")
    if not parts:
        parts.append("nothing weighed")
    what = " and ".join(parts)
    season = f"this season ({year})" if year else "this season"
    text = (f"Garden harvest {season}, {name}: {what} over {picks} "
            f"pick{'s' if picks != 1 else ''}")
    if value > 0:
        text += f", worth {value:,.2f}"
    last = str(crop.get("last_at") or "")[:10]
    if last:
        text += f", last picked {last}"
    text += " (from BRUH Garden)."
    return {"text": text, "predicate": PREDICATE + name.lower(),
            "subject": subject,
            "expires": facts_store._day(now + EXPIRES_DAYS * 86400)}


def facts_from_states(states: dict, now: float | None = None) -> list[dict] | None:
    """Every crop's fact from this pass's states, or None when the garden
    could not be read (no sensor, no reading, no crop list)."""
    now = time.time() if now is None else float(now)
    found = harvest_sensor(states)
    if found is None:
        return None
    eid, attrs = found
    by_crop = attrs.get("by_crop")
    if not isinstance(by_crop, list):
        return None
    out: list[dict] = []
    seen: set[str] = set()
    for crop in by_crop[:MAX_CROPS]:
        if not isinstance(crop, dict):
            continue
        fact = crop_fact(crop, attrs.get("year"), eid, now)
        if fact and fact["predicate"] not in seen:
            seen.add(fact["predicate"])
            out.append(fact)
    return out


def sync(states: dict, now: float | None = None) -> int | None:
    """File this pass's garden facts. None when the garden could not be
    read (nothing touched); otherwise how many crops are now remembered."""
    facts = facts_from_states(states, now)
    if facts is None:
        return None
    facts_store.replace_keyed(OLD_NAME, (), ts=now)
    return facts_store.replace_keyed(SOURCE, facts, ts=now)


# ---------------------------------------------------------------------------
# The end of the season, once
# ---------------------------------------------------------------------------

def _picked_at(value) -> dt.datetime | None:
    """A row's ``last_at`` (an ISO time, or a bare date) as an aware time."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        when = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=dt.timezone.utc)


def _spray_count(crop: dict) -> int | None:
    """This season's sprays on a crop, or None when BRUH Garden did not say
    (an install older than 0.2.9 sends no ``sprays``): unknown, never 0."""
    raw = crop.get("sprays")
    if raw is None or isinstance(raw, bool):
        return None
    number = _number(raw)
    return int(number) if number is not None and number >= 0 else None


def _season_year(attrs: dict, last: dt.datetime) -> int:
    try:
        return int(str(attrs.get("year"))[:4])
    except (TypeError, ValueError):
        return last.year


def season_end(states: dict, now: float | None = None) -> dict | None:
    """The season just ended, or None.

    None when the garden could not be read, nothing was picked, no row
    says when it was last picked, or a pick was logged within
    `SEASON_QUIET_DAYS`. Otherwise ``{"year", "last_day", "crops"}``,
    each crop ``{"crop", "lb", "count", "value", "picks", "sprays"}`` with
    ``sprays`` None where it is unknown.
    """
    now = time.time() if now is None else float(now)
    found = harvest_sensor(states)
    if found is None:
        return None
    _eid, attrs = found
    by_crop = attrs.get("by_crop")
    if not isinstance(by_crop, list):
        return None
    crops: list[dict] = []
    seen: set[str] = set()
    last: dt.datetime | None = None
    for row in by_crop[:MAX_CROPS]:
        if not isinstance(row, dict):
            continue
        name = _crop_name(row.get("crop"))
        picks = int(_number(row.get("picks")) or 0)
        if not name or picks <= 0 or name.lower() in seen:
            continue
        seen.add(name.lower())
        when = _picked_at(row.get("last_at"))
        if when is not None and (last is None or when > last):
            last = when
        crops.append({"crop": name,
                      "lb": max(_number(row.get("lb")) or 0.0, 0.0),
                      "count": max(_number(row.get("count")) or 0.0, 0.0),
                      "value": max(_number(row.get("value")) or 0.0, 0.0),
                      "picks": picks, "sprays": _spray_count(row)})
    if not crops or last is None:
        return None
    if now - last.timestamp() < SEASON_QUIET_DAYS * 86400:
        return None
    return {"year": _season_year(attrs, last),
            "last_day": last.date().isoformat(), "crops": crops}


def _money(value: float) -> str:
    return f"${value:,.2f}" if round(value, 2) % 1 else f"${value:,.0f}"


def _per_pick(crop: dict) -> str:
    if crop["lb"] > 0:
        return f"{_amount(round(crop['lb'] / crop['picks'], 1))} lb a pick"
    return "not weighed"


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else \
        ", ".join(names[:-1]) + " and " + names[-1]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def season_rankings(season: dict) -> dict:
    """The three answers the summary gives, from the season's rows."""
    crops = season.get("crops") or []
    by_value = sorted((c for c in crops if c["value"] > 0),
                      key=lambda c: (-c["value"], c["crop"].lower()))
    sprayed = [c for c in crops
               if c["sprays"] is not None and c["sprays"] > 0 and c["lb"] > 0]
    by_spray = sorted(sprayed, key=lambda c: (-c["sprays"] / c["lb"],
                                              c["crop"].lower()))
    return {"by_value": by_value[:SEASON_TOP],
            "by_spray": by_spray[:SEASON_TOP],
            "never_sprayed": [c for c in crops if c["sprays"] == 0],
            "unknown_sprays": [c for c in crops if c["sprays"] is None]}


def _short_day(iso_day: str) -> str:
    try:
        day = dt.date.fromisoformat(iso_day)
    except ValueError:
        return iso_day
    return f"{day.day} {day.strftime('%b')}"


def season_card(season: dict) -> dict:
    """The end-of-season card, in plain words, from the season's own rows:
    ``{"title", "summary", "highlights", "html"}`` as `milestones.save_card`
    stores it."""
    crops = season.get("crops") or []
    ranks = season_rankings(season)
    year = season.get("year")
    lb = sum(c["lb"] for c in crops)
    picks = sum(c["picks"] for c in crops)
    value = sum(c["value"] for c in crops)
    said = [f"No pick has been logged in BRUH Garden since "
            f"{_short_day(str(season.get('last_day') or ''))}, so the {year} "
            f"season looks over: {_amount(round(lb, 1))} lb over "
            f"{_plural(picks, 'pick')} from {_plural(len(crops), 'crop')}"
            + (f", worth {_money(value)}." if value > 0 else ".")]
    if ranks["by_value"]:
        said.append("Worth the most: " + _and(
            [f"{c['crop']} ({_money(c['value'])})"
             for c in ranks["by_value"]]) + ".")
    if ranks["by_spray"]:
        said.append("Sprayed most for each pound picked: " + _and(
            [f"{c['crop']} ({_plural(c['sprays'], 'spray')} for "
             f"{_amount(round(c['lb'], 1))} lb)" for c in ranks["by_spray"]])
            + ".")
    if ranks["never_sprayed"]:
        said.append("Never sprayed: " + _and(
            [c["crop"] for c in ranks["never_sprayed"]]) + ".")
    summary = " ".join(said)
    highlights = [{"label": c["crop"], "value": _per_pick(c)}
                  for c in sorted(crops, key=lambda c: -c["lb"])[:6]]
    return {"title": f"How the {year} garden season went",
            "summary": summary, "highlights": highlights,
            "html": _season_table(crops)}


def _season_table(crops: list[dict]) -> str:
    """Every crop's figures, one row each: the part a summary of three
    cannot carry."""
    def cell(text, num=False):
        style = ' style="text-align:right;font-family:var(--font-num)"' \
            if num else ""
        return f"<td{style}>{html.escape(str(text))}</td>"

    rows = []
    for c in sorted(crops, key=lambda c: (-c["value"], -c["lb"])):
        if c["sprays"] is None:
            per_lb = "not recorded"
        elif c["lb"] > 0:
            per_lb = _amount(round(c["sprays"] / c["lb"], 2))
        else:
            per_lb = f"{c['sprays']}, not weighed"
        rows.append("<tr>" + cell(c["crop"])
                    + cell(_per_pick(c).replace(" a pick", ""), True)
                    + cell(_money(c["value"]) if c["value"] > 0 else "none",
                           True)
                    + cell(per_lb, True) + "</tr>")
    # Four columns, so the table fits a phone without scrolling sideways.
    head = "".join(
        f'<th style="text-align:{"left" if i == 0 else "right"};'
        f'font-weight:normal">{h}</th>'
        for i, h in enumerate(("Crop", "Pounds a pick", "Worth",
                               "Sprays a pound")))
    return ("<!doctype html><html><head><meta charset=\"utf-8\"></head>"
            "<body><table style=\"width:100%;border-collapse:collapse;"
            "font:16px var(--font);color:var(--ink)\">"
            f"<thead style=\"color:var(--muted)\"><tr>{head}</tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table></body></html>")


__all__ = ["facts_from_states", "harvest_sensor", "season_card",
           "season_end", "season_rankings", "sync"]
