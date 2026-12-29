"""What a chart on a screen is drawn from: the last day of some temperatures,
when the heating or cooling ran, and the forecast.

Home Assistant has all of it. It is asked while somebody has the controls
open, at most every five minutes, and made small here: a screen gets a few
numbers for each quarter of an hour (surface.Chart)."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timedelta, timezone

from house import HouseError
from rooms import domain

_LOG = logging.getLogger("cast.charts")

FRESH = 300
DAY, EACH = 1440, 15            # minutes, and how far apart two points are
HOURS, DAYS = 25, 6


def number(value) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if abs(out) < 1000 else None


def points(rows: list[tuple[float, float | None]]) -> list[float]:
    """What it was every quarter of an hour, as (minute, value) as it changed. Each point is the
    average of the hour around it, so a sensor that counts in whole degrees is no staircase."""
    if not any(v is not None for _, v in rows):
        return []
    each, at, i = [], next(v for _, v in rows if v is not None), 0
    for minute in range(DAY + 1):
        while i < len(rows) and rows[i][0] <= minute:
            at = at if rows[i][1] is None else rows[i][1]
            i += 1
        each.append(at)
    sums = [0.0]
    for value in each:
        sums.append(sums[-1] + value)
    out = []
    for minute in range(0, DAY + 1, EACH):
        low, high = max(minute - 2 * EACH, 0), min(minute + 2 * EACH, DAY)
        out.append(round((sums[high + 1] - sums[low]) / (high - low + 1), 1))
    out[-1] = round(each[-1], 1)
    return out


def spans(rows: list[tuple[float, bool]]) -> list[list[float]]:
    """From when to when it ran."""
    out: list[list[float]] = []
    began = None
    for minute, on in rows:
        if on and began is None:
            began = minute
        elif not on and began is not None:
            out.append([round(began, 1), round(minute, 1)])
            began = None
    if began is not None:
        out.append([round(began, 1), DAY])
    return [s for s in out if s[1] - s[0] >= 0.5][-80:]


def steps(rows: list[tuple[float, float | None]]) -> list[list[float]]:
    out: list[list[float]] = []
    for minute, value in rows:
        if value is not None and (not out or out[-1][1] != value):
            out.append([round(minute, 1), value])
    return out[-60:]


def target(row: dict) -> float | None:
    """What a thermostat is set to: where it keeps between two, the one it heats to."""
    a = row["a"]
    if row["s"] == "off":
        return None
    return number(a.get("temperature")) if a.get("temperature") is not None else number(
        a.get("target_temp_high") if a.get("hvac_action") == "cooling" else a.get("target_temp_low"))


class Charts:
    def __init__(self, line, rooms, changed) -> None:
        self.line, self.rooms, self._changed = line, rooms, changed
        self._have: dict[str, tuple[float, dict]] = {}
        self._asking: set[str] = set()

    def of(self, spec: dict) -> dict | None:
        row = self._have.get(json.dumps(spec))
        return row and row[1]

    async def refresh(self, specs: list[dict]) -> None:
        for spec in specs:
            key = json.dumps(spec)
            if key in self._asking or time.monotonic() - self._have.get(key, (float("-inf"),))[0] < FRESH:
                continue
            self._asking.add(key)
            try:
                self._have[key] = (time.monotonic(), await self._make(spec))
                for old in sorted(self._have, key=lambda k: self._have[k][0])[:-12]:
                    del self._have[old]
                self._changed(None)
            except (HouseError, asyncio.TimeoutError, KeyError, TypeError, ValueError) as err:
                _LOG.warning("No chart: %s", err or type(err).__name__)
                old = self._have.get(key, (0, {"end": 0, "rows": {}}))[1]
                self._have[key] = (time.monotonic() - FRESH + 60, old)      # again in a minute
            finally:
                self._asking.discard(key)

    async def _make(self, spec: dict) -> dict:
        now = datetime.now(timezone.utc)
        here = time.localtime()
        out: dict = {"end": here.tm_hour * 60 + here.tm_min, "half": bool(self.rooms.half(here)), "rows": {}}
        wanted = sorted({e for of in spec.get("rows", {}).values() for e in of})
        start, past = now - timedelta(minutes=DAY), {}
        for full in (True, False):          # a thermostat's temperatures are in its attributes; a sensor's would be for nothing
            ids = [e for e in wanted if (domain(e) == "climate") is full]
            if ids:
                past |= await self.line.ask(
                    "history/history_during_period", start_time=start.isoformat(), end_time=now.isoformat(), entity_ids=ids,
                    include_start_time_state=True, significant_changes_only=False, minimal_response=not full,
                    no_attributes=not full) or {}
        for key, of in spec.get("rows", {}).items():
            row: dict = {"h": []}
            for entity in of:
                rows = [((r.get("lu") or r.get("lc") or 0) - start.timestamp(), r) for r in past.get(entity, [])]
                rows = [(max(t / 60, 0), {"s": r.get("s"), "a": r.get("a") or {}}) for t, r in rows]
                if domain(entity) == "climate":
                    row["h"].append(points([(t, number(r["a"].get("current_temperature"))) for t, r in rows]))
                    row["set"] = steps([(t, target(r)) for t, r in rows])
                    row["run"] = spans([(t, r["a"].get("hvac_action") in ("heating", "preheating", "cooling")) for t, r in rows])
                else:
                    row["h"].append(points([(t, number(r["s"])) for t, r in rows]))
            out["rows"][key] = row
        if spec.get("weather"):
            hourly, daily = await asyncio.gather(*(self._forecast(e, kind) for e, kind in zip(spec["weather"], ("hourly", "daily"))))
            out |= self._weather(hourly, daily, now)
        return out

    async def _forecast(self, entity: str, kind: str) -> list[dict]:
        try:
            said = await self.line.ask("call_service", domain="weather", service="get_forecasts", service_data={"type": kind},
                                       target={"entity_id": entity}, return_response=True)
            return ((said or {}).get("response") or {}).get(entity, {}).get("forecast") or []
        except HouseError as err:
            _LOG.warning("No %s forecast from %s: %s", kind, entity, err)
            return []

    @staticmethod
    def _weather(hourly: list[dict], daily: list[dict], now: datetime) -> dict:
        def at(row: dict) -> datetime:
            when = datetime.fromisoformat(str(row["datetime"]).replace("Z", "+00:00"))
            return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).astimezone()

        hours = [(at(r), r) for r in hourly if number(r.get("temperature")) is not None]
        hours = [(t, r) for t, r in hours if t > now - timedelta(hours=1)][:HOURS]
        out: dict = {"hour": hours[0][0].hour if hours else 0, "hours": [], "days": []}
        for when, row in hours:
            sky = str(row.get("condition") or "")
            if sky == "partlycloudy" and not 6 <= when.hour < 19:
                sky = "partly-night"
            out["hours"].append({"t": number(row["temperature"]), "i": sky,
                                 "r": min(max(number(row.get("precipitation_probability")) or 0, 0), 100)})
        today = now.astimezone().date()
        for row in daily:
            when, high = at(row), number(row.get("temperature"))
            if when.date() < today or high is None or len(out["days"]) == DAYS:
                continue
            low = number(row.get("templow"))
            out["days"].append({"n": "Today" if when.date() == today else when.strftime("%a"), "h": high,
                                "l": high if low is None else low, "i": str(row.get("condition") or "")})
        return out
