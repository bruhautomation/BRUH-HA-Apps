"""What a card's text may say about a day's weather, held to the forecast.

The rule is brAIn's (`brain/panel/day_forecast.py`), loaded from its file
because the panel is another process, and so is the forecast: the high and
low of the coming days that brAIn publishes in feed.json (``days``). Without
either, a card is written and shown as before.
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
            log.warning("no check of a day's weather: %s", exc)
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


def put_right(text: str, rows: list[dict]) -> str:
    """The text with what it says wrongly of a day said as the forecast has
    it, and every other word as it was."""
    rule = _rule()
    if not rule or not rows:
        return text
    fixed = rule.put_right(text, rows, _today())
    if fixed != text:
        log.info("a card's text gave a day's weather otherwise than the forecast: put right")
    return fixed


__all__ = ["days", "lead", "put_right"]
