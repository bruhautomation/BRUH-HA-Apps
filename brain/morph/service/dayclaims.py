"""The forecast a card's writer is handed: each coming day's high and low.

What the writer answers is never changed: it is the person's answer. How a day
is said is brAIn's (`brain/panel/day_forecast.py`), loaded from its file
because the panel is another process, and so is the forecast: the high and
low of the coming days that brAIn publishes in feed.json (``days``). Without
either, the writer is handed no forecast.
"""
from __future__ import annotations

import datetime
import importlib.util
import logging
from pathlib import Path

import paths

log = logging.getLogger("morph.dayclaims")
# /opt/panel beside /opt/morph in the image, brain/panel in the repository.
RULE = Path(__file__).resolve().parents[2] / "panel" / "day_forecast.py"
_LOADED: list = []


def _rule():
    if not _LOADED:
        try:
            spec = importlib.util.spec_from_file_location("morph_day_forecast", RULE)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _LOADED.append(mod)
        except (OSError, AttributeError, ImportError, SyntaxError) as exc:
            log.warning("no forecast for a card's writer: %s", exc)
            _LOADED.append(None)
    return _LOADED[0]


def days() -> list[dict]:
    feed = paths.read_json(paths.BRAIN_SHARED / "morph" / "feed.json", {}) or {}
    rows = feed.get("days") if isinstance(feed, dict) else None
    return rows if isinstance(rows, list) else []


def _today() -> str:
    return datetime.date.today().isoformat()


def lead(rows: list[dict]) -> str:
    """The forecast as the writer is handed it, or ""."""
    rule = _rule()
    said = rule.lines(rows, _today()) if rule else []
    if not said:
        return ""
    return ("The forecast, if you write about the weather to come:\n"
            + "".join(f"- {line}\n" for line in said)
            + "A day is its high and its low, each called that. Never give one of them as the "
              "temperature of the day; a low is what a night drops to.")


__all__ = ["days", "lead"]
