"""A day in the forecast is its high and its low, each said as such.

The line at the top of the dashboard said "tomorrow stays near 30" of a day
with a high of 52. The writer had been handed "30 °F forecast (tomorrow)", a
low with nothing to say it was one, and the check on its sentence only asks
whether the number was in what it read. So what a writer is given says high
and low (`lines`), and what it wrote is checked against the same figures
(`wrong`).

The check reads numbers, not moods. A temperature is put with the day named
in front of it and held against that day's row: called the high or the low
and it is not, further out than either, or the low standing for the whole
day. A part of a day (tonight, tomorrow morning) is not the day, a day this
forecast has no row for is not judged, and where a number may be about
something else (a thermostat, a date, a share, a time) the sentence stands.

Standard library only: Morph's service, another process, loads this same
file for the text a card asks for (`brain/morph/service/dayclaims.py`).
"""
from __future__ import annotations

import datetime as dt
import re

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
KEPT_DAYS = 3
_DAY = re.compile(r"\b(today|tomorrow|" + "|".join(DAYS) + r")(?:['’]s)?\b", re.I)
# A part of a day, whose own temperature is neither of its two figures.
_PART = re.compile(r"\b(?:tonight|overnight|nights?|mornings?|evenings?|afternoons?|noon|midday|midnight"
                   r"|dawn|sunrise|sunset|dusk)\b", re.I)
_HIGH = r"(?:highs?|max(?:imum)?|peaks?)"
_LOW = r"(?:lows?|min(?:imum)?)"
# What may stand between the figure's name and the figure ("a low of about 30").
_LABEL = re.compile(rf"\b(?:(?P<high>{_HIGH})|(?P<low>{_LOW}))\b"
                    r"(?:\s+(?:of|is|at|near|around|about|will|be|just|only|in|the|to))*\W*$", re.I)
_AFTER = re.compile(rf"^\s*(?:(?P<high>{_HIGH})|(?P<low>{_LOW}))\b", re.I)
_NUM = re.compile(r"(?<![\w.:,/$€£#-])(?P<v>[-−]?\d{1,3}(?:\.\d+)?)"
                  r"(?:(?P<decade>s\b)|(?P<deg>\s?°\s?(?P<unit>[CF]\b)?|\s+degrees\b))?")
# After a bare number: another digit, a unit, a time or a word makes it no temperature.
_COUNTS = re.compile(r"^(?:[\d:%/]|[.,]\d|[-–]?\s*[A-Za-z%])")
# A word that goes on with the weather rather than counting something ("30 mph").
_GOES_ON = re.compile(rf"^\s+(?:and|but|with|to|or|overnight|{_HIGH}|{_LOW}|(?:on\s+|for\s+)?{_DAY.pattern})\b", re.I)
_CLOCK = re.compile(r"\b(?:at|by|before|after|until|from|since|[A-Z][a-z]+)\s+$")
_COMPARED = re.compile(r"^\s*(?:\w+er|more|less|above|below|up|down)\b", re.I)
_THING = re.compile(r"\b(?:the|an?|its|your|our|my|their|his|her|this|that|each|every)\b", re.I)
_CLAUSE = re.compile(r"[,;:()]|\s[–—-]\s|\b(?:and|but|while|so|then)\b", re.I)
# Prose alone: never a key and its value in an answer that is data.
_WORDS = re.compile(r"[^\W\d_]*(?:[\s,:*'’–—-]+[^\W\d_]*)*")
_SENTENCE = re.compile(r"((?<=[.!?])\s+|\n+)")
_QUOTED = re.compile(r"“[^”]*”")


def _date(text) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(text or "")[:10])
    except ValueError:
        return None


def kept(days, today: str) -> list[dict]:
    """The rows with both figures from ``today`` on: ``{date, low, high, unit}``."""
    out = []
    for row in days or []:
        if not isinstance(row, dict) or not _date(row.get("date")) or str(row["date"]) < str(today):
            continue
        try:
            low, high = float(row["low"]), float(row["high"])
        except (KeyError, TypeError, ValueError):
            continue
        out.append({"date": str(row["date"]), "low": low, "high": high,
                    "unit": "°F" if "f" in str(row.get("unit") or "").lower() else "°C"})
    return out[:KEPT_DAYS]


def _fig(value: float) -> str:
    return f"{value:.0f}".replace("-", "−")


def _called(date: str, today: str) -> str:
    day, now = _date(date), _date(today)
    ahead = (day - now).days if day and now else -1
    return {0: "today", 1: "tomorrow"}.get(ahead, DAYS[day.weekday()].capitalize() if day else date)


def said(row: dict, today: str) -> str:
    """One day, both figures named: "tomorrow: high 52 °F, low 30 °F"."""
    return (f"{_called(row['date'], today)}: high {_fig(row['high'])} {row['unit']}, "
            f"low {_fig(row['low'])} {row['unit']}")


def lines(days, today: str) -> list[str]:
    return [said(row, today) for row in kept(days, today)]


def _rows_by_name(days, today: str) -> dict[str, dict]:
    now = _date(today)
    out: dict[str, dict] = {}
    for row in kept(days, today) if now else []:
        ahead = (_date(row["date"]) - now).days
        if ahead < 2:
            out["today" if ahead == 0 else "tomorrow"] = row
        if 0 < ahead < 7:  # "Friday" on a Friday may be either one
            out[DAYS[_date(row["date"]).weekday()]] = row
    return out


def _temps(text: str) -> list[dict]:
    """The numbers in ``text`` that read as temperatures, in order."""
    out = []
    for m in _NUM.finditer(text):
        before, after = text[:m.start()], text[m.end():]
        sure = bool(m["deg"] or m["decade"])
        label = _LABEL.search(before) if not m["decade"] else None
        label = label or _AFTER.match(after)
        kind = "" if not label else "high" if label["high"] else "low"
        if _COMPARED.match(after) and not kind:
            continue  # "4° warmer": a difference
        if not sure and (_COUNTS.match(after) and not _GOES_ON.match(after)
                         or not kind and _CLOCK.search(before)):
            continue  # 30%, 30 mph, at 7, December 30
        v = float(m["v"].replace("−", "-"))
        out.append({"at": m.start(), "end": m.end(), "lo": v, "hi": v + 9 if m["decade"] else v,
                    "sure": sure, "unit": m["unit"] or "", "kind": kind, "words": 0})
    return out


def _about_the_day(between: str) -> bool:
    """Whether the words from the day to its number say it of the day: a few
    of them, and no thing of its own ("tomorrow the pool reaches 82°")."""
    between = re.sub(r"\bin\s+the\s+(?:(?:low|mid|high|upper)\s+)?$", " ", between)
    if not _WORDS.fullmatch(between) or _CLAUSE.search(between.strip(" ,:–—-")) or _THING.search(between):
        return False
    words = re.findall(r"[^\W\d_]+", between)
    return len(words) <= 5 and not any(w[:1].isupper() for w in words)


def _figures(day: str, row: dict) -> str:
    return f"{day}'s high is {_fig(row['high'])}° and its low {_fig(row['low'])}°"


def _judge(day: str, row: dict, temps: list[dict], loose: list[dict], today: bool) -> str:
    """``temps`` are said of the day; ``loose`` only carry a high's or a
    low's name."""
    tol = 3.0 if row["unit"] == "°F" else 1.5
    low, high = row["low"], row["high"]

    def near(t, v) -> bool:
        return t["lo"] - tol <= v <= t["hi"] + tol

    figures = _figures(day, row)
    if any(near(t, high) for t in temps + loose):
        # The high is there. Both named the wrong way round is a slip of the
        # reading as often as of the sentence, so nothing is made of it.
        return ""
    for t in temps + loose:
        if t["kind"] and not today and not near(t, high if t["kind"] == "high" else low):
            return f"it gives {day}'s {t['kind']} as {_fig(t['lo'])}°, and {figures}"
    for t in temps:
        if t["kind"]:
            continue
        if near(t, low) and high - low > 2 * tol:
            return f"it gives {day}'s low as the whole day's temperature, and {figures}"
        if t["sure"] and t["words"] <= 2 and not today and (t["hi"] < low - tol or t["lo"] > high + tol):
            return f"it says {_fig(t['lo'])}° of {day}, and {figures}"
    return ""


def wrong(text: str, days, today: str) -> str:
    """Why ``text`` does not say a day's weather as the forecast has it, or
    ""."""
    return _wrong(text, days, today)[0]


def put_right(text: str, days, today: str) -> str:
    """``text`` with each clause `wrong` names said as the forecast has it
    ("tomorrow's high is 52° and its low 30°"); every other word, the reason
    or advice in the same sentence included, stays as written."""
    out = []
    for part in _SENTENCE.split(str(text or "")):
        figures = _wrong(part, days, today)[1]
        if figures:
            bits, at = [], 0
            for cut in [*_CLAUSE.finditer(part), None]:
                bits += [part[at:cut.start() if cut else len(part)], cut[0] if cut else ""]
                at = cut.end() if cut else at
            own = [i for i in range(0, len(bits), 2) if _wrong(bits[i], days, today)[1]]
            for i in own:
                bits[i] = _in_place(bits[i], _wrong(bits[i], days, today)[1])
            part = "".join(bits) if own else _in_place(part, figures)
        out.append(part)
    return "".join(out)


def _in_place(clause: str, figures: str) -> str:
    body = clause.strip()
    lead, tail = clause[:len(clause) - len(clause.lstrip())], clause[len(clause.rstrip()):]
    end = body[-1:] if body[-1:] in ".!?" else ""
    return lead + (figures[:1].upper() + figures[1:] if body[:1].isupper() else figures) + end + tail


def _wrong(text: str, days, today: str) -> tuple[str, str]:
    """(why, the day's figures in words) for the first claim that is wrong."""
    rows = _rows_by_name(days, today)
    if not rows:
        return "", ""
    for sentence in _SENTENCE.split(_QUOTED.sub(" ", str(text or "")))[::2]:
        named = list(_DAY.finditer(sentence))
        temps = _temps(sentence)
        for i, m in enumerate(named):
            day = m[1].lower()
            row = rows.get(day)
            stop = named[i + 1].start() if i + 1 < len(named) else len(sentence)
            part = sentence[m.end():stop]
            if not row or re.search(r"\blast\s+$", sentence[:m.start()], re.I):
                continue
            here = [t for t in temps if m.end() <= t["at"] < stop
                    and not (t["unit"] and t["unit"] != row["unit"][1:])]
            # The part of the day it is about, if it names one before the number.
            here = [t for t in here if not _PART.search(sentence[m.end():t["at"]])
                    and not _PART.match(sentence[t["end"]:].lstrip())]
            about = [{**t, "words": len(sentence[m.end():t["at"]].split())} for t in here
                     if _about_the_day(sentence[m.end():t["at"]])]
            told = {t["at"] for t in about}
            loose = [t for t in here if t["at"] not in told and t["kind"]
                     and not _CLAUSE.search(part[:t["at"] - m.end()].strip(" ,:–—-"))]
            if any(t["lo"] - 3 <= row["high"] <= t["hi"] + 3 for t in here):
                continue
            if not here and i == 0:
                # "Expect 30° tomorrow": the number stands right before the day.
                lead = _CLAUSE.split(sentence[:m.start()])[-1]
                lead_at = m.start() - len(lead)
                about = [t for t in temps if lead_at <= t["at"] and t["end"] <= m.start()
                         and not sentence[t["end"]:m.start()].strip().replace("on", "").replace("for", "")
                         and not _PART.search(sentence[lead_at:stop]) and not _THING.search(lead)][-1:]
                about = [{**t, "sure": False} for t in about]
            name = day if day in ("today", "tomorrow") else day.capitalize()
            why = _judge(name, row, about, loose, day == "today")
            if why:
                return why, _figures(name, row)
    return "", ""


__all__ = ["kept", "lines", "put_right", "said", "wrong"]
