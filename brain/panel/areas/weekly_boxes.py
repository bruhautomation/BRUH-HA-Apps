"""The weekly report's line about BRUH Boxes: what is read for `boxes_pick`.

The boxes come from the Boxes integration's own `get_boxes` action, which is
what `boxes_status` calls, and the forecast from the read that finds what is
coming up (`areas/understanding`). Nothing here fails the report: with no
Boxes, no open box or no answer there is no line.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import logging

import baselines
import boxes_pick
import ha_data
import occasions
import schedule_store

import areas.understanding as understanding_area
from areas.common import _local_now

log = logging.getLogger("brain")

# The boxes the last report named.
KEY = "weekly_boxes"
LIMIT = 200


async def _ahead(now: float, today: dt.date) -> list[dict]:
    tz, _name = baselines.house_timezone()

    def day_of(row):
        ts = (occasions._daily_ts if whole else occasions._ts)(row.get("datetime"), tz)
        return None if ts is None else dt.date.fromisoformat(occasions._date(ts, tz))

    try:
        _wid, unit, daily, hourly, *_rest = await understanding_area._occasions_fetch([], now)
    except Exception as exc:  # noqa: BLE001 — indoor work needs no forecast
        log.info("weekly report could not read the forecast: %s", exc)
        return []
    whole = bool(daily)
    return boxes_pick.days(daily or hourly, today, day_of, unit=unit)


async def _currency() -> str:
    """What Boxes shows its costs in, else Home Assistant's own currency."""
    import aiohttp

    async with aiohttp.ClientSession() as session:
        for path, read in (
                ("/states/sensor.boxes_cost_to_go",
                 lambda d: (d.get("attributes") or {}).get("unit_of_measurement")),
                ("/config", lambda d: d.get("currency"))):
            try:
                if said := read(await ha_data._rest_get(session, path)):
                    return str(said)
            except Exception:  # noqa: BLE001 — a figure without its currency
                continue
    return ""


async def line(now: float) -> tuple[str, list[str]]:
    """The line and the ids to keep once the report is out (`keep`)."""
    try:
        got = await ha_data.call_with_response(
            "boxes", "get_boxes", {"status": "open", "limit": LIMIT})
    except Exception as exc:  # noqa: BLE001 — no Boxes here is the usual case
        log.debug("weekly report read no boxes: %s", exc)
        return "", []
    boxes = got.get("boxes") or []
    if not boxes:
        return "", []
    try:
        today = _local_now(now).date()
        before = await asyncio.to_thread(schedule_store.get_record, KEY)
        return boxes_pick.line(boxes, await _ahead(now, today), today,
                               before=before.get("ids") or (),
                               currency=await _currency())
    except Exception as exc:  # noqa: BLE001 — a line, never the note
        log.warning("weekly report could not choose a box: %s", exc)
        return "", []


def keep(ids: list[str]) -> None:
    schedule_store.set_record(KEY, {"ids": ids})
