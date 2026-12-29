"""Numbers in sentences a person reads: rounded for reading, unit spaced.

A check's detail used to be an f-string with `:g` or `:.3g` and the unit
pasted straight on, which is how a card came to say "-100.233labels over
28 days … 5.39 times it": a hyphen for a minus sign, three decimals of a
count nobody measures to a thousandth, and a unit glued to its number.
`quantity` is the one implementation, so every server-composed sentence
says "−100 labels" the same way.

Rules, all of them about reading rather than precision — the store keeps
the precise number and the card is not where it is read:

* **Rounded by size.** 100 and up: whole numbers. 1 to 100: one decimal,
  dropped when it is zero. Under 1: two significant figures. A reading
  where the decimals matter (a thermometer) still has its one decimal.
* **A real minus sign** (U+2212), and a plus only when asked for.
* **The unit spaced**, except the units that are written against the
  number in ordinary prose: ``%`` and a bare ``°``.
* **Never raises.** A value that is not a number comes back as its own
  text, because a check's sentence must not take down the pass.

A leaf: the checks, the stores and the server all import it, and a module
they all import may import none of them.
"""

from __future__ import annotations

import datetime as _dt
import math
import os
import re
import time

MINUS = "−"
# Written against the number: "40%", "90°". Everything else — "°C",
# "kWh", "labels", "W" — gets a space.
_TIGHT_UNITS = ("%", "°")


def number(value, *, signed: bool = False) -> str:
    """`value` rounded for reading, with a real minus sign."""
    try:
        x = float(value)
    except (TypeError, ValueError):
        return str(value if value is not None else "")
    if math.isnan(x) or math.isinf(x):
        return str(value)
    mag = abs(x)
    if mag >= 100:
        text = f"{round(mag):,}"
    elif mag >= 1:
        text = f"{mag:.1f}"
        if text.endswith(".0"):
            text = text[:-2]
    elif mag == 0:
        text = "0"
    else:
        # Two significant figures, never scientific notation.
        digits = max(2, 1 - int(math.floor(math.log10(mag))))
        text = f"{mag:.{digits}f}".rstrip("0").rstrip(".") or "0"
    if text in ("0", "0.0"):
        return "0"
    if x < 0:
        return MINUS + text
    if signed:
        return "+" + text
    return text


def unit_text(unit) -> str:
    """The unit as it follows a number: '' / '%' / ' kWh'."""
    u = str(unit or "").strip()
    if not u:
        return ""
    if u in _TIGHT_UNITS:
        return u
    return " " + u


def quantity(value, unit="", *, signed: bool = False,
             delta: bool | None = None) -> str:
    """`value` and its unit, read the way a person writes them.

    A temperature is said in the house's own unit (`house_unit`, #1332):
    a check reads each sensor in whatever unit it reports, and a °C
    thermometer in a °F house is converted here, where every sentence a
    check writes says its figures. ``delta`` is a difference (a rise, a
    margin, a rate), converted without the offset; a signed figure is one
    unless the caller says otherwise."""
    value, unit = in_house_unit(value, unit,
                                delta=signed if delta is None else delta)
    value, unit = _in_gb(value, unit)
    return number(value, signed=signed) + unit_text(unit)


# How many of each make one GB, by the unit's own arithmetic. "GB" is what
# `size` calls it too.
_PER_GB = {"KiB": 1024 ** 2, "MiB": 1024, "kB": 10 ** 6, "KB": 10 ** 6,
           "MB": 1000}


def _in_gb(value, unit) -> tuple:
    """A size of a GB or more in GB: "24,000 MiB" is a sum the reader has to
    do. The unit is matched whole, so a rate ("MiB/s") is left alone."""
    per = _PER_GB.get(str(unit or "").strip())
    try:
        x = float(value) / per if per else 0.0
    except (TypeError, ValueError):
        return value, unit
    return (x, "GB") if abs(x) >= 1 else (value, unit)


def one_unit(values, unit) -> tuple[list, str]:
    """``values`` of one sentence in one unit: all of them in GB when any is
    said in GB, so a range is never "900 MiB to 1.2 GB"."""
    unit = str(unit or "")
    per = _PER_GB.get(unit.strip())
    if not any(_in_gb(v, unit)[1] != unit for v in values):
        return list(values), unit
    return [float(v) / per for v in values], "GB"


# ---------------------------------------------------------------------------
# The house's own temperature unit and date style (#1332)
# ---------------------------------------------------------------------------
#
# Home Assistant's unit system, cached by run.sh off the same /api/config
# read that gives the timezone. Absent (an older start, a test), nothing is
# converted: a figure stays in the unit it was read in, which is honest.
TEMPERATURE_UNIT_FILE = os.environ.get(
    "BRAIN_TEMPERATURE_UNIT_FILE",
    "/config/.brain/cache/ha_temperature_unit")
_UNIT_CACHE: dict = {"at": 0.0, "unit": ""}
_UNIT_TTL_S = 300.0


def temperature_unit(unit) -> str:
    """'°C' / '°F' for a temperature unit however it is spelled, else ''."""
    u = str(unit or "").strip().lower().replace(" ", "")
    if u in ("°c", "c", "℃", "celsius", "degc"):
        return "°C"
    if u in ("°f", "f", "℉", "fahrenheit", "degf"):
        return "°F"
    return ""


def house_unit() -> str:
    """The house's temperature unit, '°C' or '°F', or '' when not known."""
    now = time.monotonic()
    if _UNIT_CACHE["at"] and now - _UNIT_CACHE["at"] < _UNIT_TTL_S:
        return _UNIT_CACHE["unit"]
    try:
        with open(TEMPERATURE_UNIT_FILE, "r", encoding="utf-8") as fh:
            unit = temperature_unit(fh.read())
    except OSError:
        unit = ""
    _UNIT_CACHE.update(at=now, unit=unit)
    return unit


def in_house_unit(value, unit, *, delta: bool = False):
    """``(value, unit)`` in the house's temperature unit. Anything that is
    not a temperature, or a house whose unit is not known, comes back as
    it was; so does a value that is not a number."""
    return in_unit(value, unit, house_unit() if temperature_unit(unit) else "",
                   delta=delta)


def in_unit(value, unit, want, *, delta: bool = False):
    """``(value, unit)`` as a temperature in ``want`` ('°C' / '°F', however
    spelled). Not a temperature, an unknown ``want``, the same unit, or not
    a number: as it was."""
    have = temperature_unit(unit)
    want = temperature_unit(want) if have else ""
    if not have or not want or have == want:
        return value, unit
    try:
        x = float(value)
    except (TypeError, ValueError):
        return value, unit
    if math.isnan(x) or math.isinf(x):
        return value, unit
    if want == "°F":
        x = x * 1.8 if delta else x * 1.8 + 32.0
    else:
        x = x / 1.8 if delta else (x - 32.0) / 1.8
    return x, want


def reading(value, unit, *, house: bool = True) -> str:
    """A sensor's reading as a model is handed it (#1901): the number as
    the sensor reported it, its own unit beside it, and — for a
    temperature in a unit other than the house's — the house's figure in
    brackets, so a °F probe is never read as °C (``house=False`` leaves
    that out). A value that is not a number is its own text."""
    text = (f"{value:g}" if isinstance(value, float)
            else str(value if value is not None else "").strip())
    try:
        float(text)
    except ValueError:
        return text
    own = str(unit or "").strip()
    if not own:
        return text
    out = text + unit_text(own)
    there, said = in_house_unit(text, own) if house else (text, own)
    if said != own:
        out += f" ({temperature(there, said)})"
    return out


def as_read(value, unit) -> str:
    """A reading as a person reads it on a card: in the unit the sensor
    reports it in, and — for a temperature in a unit other than the
    house's — the house's figure beside it in brackets ("−4 °F (−20 °C)").
    Anything else is `quantity`."""
    if not temperature_unit(unit):
        return quantity(value, unit)
    there, said = in_house_unit(value, unit)
    own = number(value) + unit_text(unit)
    if said == unit:
        return own
    return f"{own} ({number(there) + unit_text(said)})"


def temperature(value, unit, *, delta: bool = False, whole: bool = False,
                signed: bool = False) -> str:
    """A temperature in the house's unit: '41 °F', '5 °C', '−3 °C'.
    ``whole`` rounds to whole degrees, which a forecast is read in."""
    value, unit = in_house_unit(value, unit, delta=delta)
    if whole:
        try:
            value = round(float(value))
        except (TypeError, ValueError):
            pass
    return number(value, signed=signed) + unit_text(unit)


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
          "Oct", "Nov", "Dec")


def day(ts, tz=None, now: float | None = None) -> str:
    """The one short date a person reads: '22 Nov', with the year only
    when it is not this year ('22 Nov 2025'). In ``tz`` when given, else
    the process's local zone (run.sh sets it to the house's). English
    month names, never the reader's locale order ('Nov 22')."""
    try:
        when = float(ts)
    except (TypeError, ValueError):
        return ""
    if not when:
        return ""
    if when > 1e11:
        when /= 1000.0
    try:
        d = _dt.datetime.fromtimestamp(when, tz) if tz is not None else \
            _dt.datetime.fromtimestamp(when)
        ref = _dt.datetime.fromtimestamp(
            time.time() if now is None else now, d.tzinfo)
    except (OverflowError, OSError, ValueError):
        return ""
    said = f"{d.day} {MONTHS[d.month - 1]}"
    return said if d.year == ref.year else f"{said} {d.year}"


# An ISO date in a sentence ("2026-11-22", "2026-11-22T08:10:00Z"): a
# format, never a word. A time with it is kept as the house's clock time
# ("22 Nov 08:10"), moved into the local zone when the stamp names its own.
_ISO_DATE_RE = re.compile(
    r"(?<![\w.-])(\d{4}-\d{2}-\d{2})"
    r"(?:[T ](\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)(Z|[+-]\d{2}:?\d{2})?)?"
    r"(?![\w-])")


# ---------------------------------------------------------------------------
# The house's clock (#1589)
# ---------------------------------------------------------------------------
#
# A card said "4:19 PM" and the finding under it "since 18:46": a check
# writes its times with `%H:%M`, a model writes whatever its prompt showed
# it, and one page read in two clocks. The house's style is Core's country
# (else its zone, `brief.clock_style`), which the server knows and a leaf
# cannot read, so the server hands it in (`CLOCK_STYLE`, a callable giving
# '12h' or '24h'); with none, nothing is converted. Every shown sentence
# goes through `said_dates`, which says each clock time in that style;
# brAIn's own sentences say a moment with `moment`.
CLOCK_STYLE = None
_CLOCK_CACHE: dict = {"at": 0.0, "style": ""}


def house_clock_style() -> str:
    """'12h' or '24h' for this house, or '' when nobody said."""
    hook = CLOCK_STYLE
    if hook is None:
        return ""
    now = time.monotonic()
    if _CLOCK_CACHE["at"] and now - _CLOCK_CACHE["at"] < _UNIT_TTL_S:
        return _CLOCK_CACHE["style"]
    try:
        style = str(hook() or "")
    except Exception:  # noqa: BLE001 — no style is no conversion
        style = ""
    style = style if style in ("12h", "24h") else ""
    _CLOCK_CACHE.update(at=now, style=style)
    return style


def clock_time(hour: int, minute: int, style: str = "24h",
               finer: str = "") -> str:
    """One time of day in a clock style: '22:20' or '10:20 PM'. ``finer`` is
    what stands after the minute, as it is to be read (':07')."""
    hour, minute = int(hour) % 24, int(minute) % 60
    if style != "12h":
        return f"{hour:02d}:{minute:02d}{finer}"
    return (f"{(hour % 12) or 12}:{minute:02d}{finer} "
            f"{'AM' if hour < 12 else 'PM'}")


def house_clock(hour: int, minute: int, finer: str = "") -> str:
    """A time of day in the house's clock ('4:17 PM' or '16:17'): what a
    sentence brAIn writes says a time with, so the words stored match every
    other time on the page (#2282). The 24-hour clock where nobody said."""
    return clock_time(hour, minute, house_clock_style() or "24h", finer)


def moment(ts, tz=None, now: float | None = None, style: str | None = None) -> str:
    """A past or coming moment as a person reads it, one rule everywhere:
    the time alone today ('4:19 PM'), with its weekday within six days
    ('Mon 4:19 PM'), and with its date further off ('26 Nov 4:19 PM').
    "" for a value that is not a time."""
    try:
        when = float(ts)
    except (TypeError, ValueError):
        return ""
    if not when:
        return ""
    if when > 1e11:
        when /= 1000.0
    style = house_clock_style() if style is None else style
    try:
        d = _dt.datetime.fromtimestamp(when, tz) if tz is not None else \
            _dt.datetime.fromtimestamp(when)
        ref = _dt.datetime.fromtimestamp(
            time.time() if now is None else now, d.tzinfo)
    except (OverflowError, OSError, ValueError):
        return ""
    said = clock_time(d.hour, d.minute, style or "24h")
    days = abs((d.date() - ref.date()).days)
    if days == 0:
        return said
    if days <= 6:
        return f"{d:%a} {said}"
    return f"{day(when, tz, now=now)} {said}"


# A clock time in a sentence. A two-digit hour is the 24-hour clock's
# ("18:46", "07:05" — what `%H:%M` writes); "6:42 PM" is the 12-hour one.
# A one-digit hour with no AM/PM is left as written: it could be either.
_CLOCK_24_RE = re.compile(
    r"(?<![\d:.,/])([01]\d|2[0-3]):([0-5]\d)(?![\d:])"
    r"(?!\s?[AaPp]\.?[Mm]\b)")
_CLOCK_12_RE = re.compile(
    r"(?<![\d:.,/])(1[0-2]|0?[1-9]):([0-5]\d)\s?([AaPp])\.?[Mm]\.?(?![\w])")


# What says a two-digit "HH:MM" is a time of day rather than a duration, a
# ratio or a score: the word or date before it ("at", "since", "Mon",
# "22 Nov"), or nothing else in the text at all (a tile's value). The other
# end of a range ("07:00–09:30", "from 07:00 to 09:30") is one when its
# first end was. Anything else is left as written (#1589).
_MONTHS_RX = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
# A hedge between the word and the time keeps it one ("at about 01:00",
# "until roughly 22:00", #2497); a hedge alone ("about 10:30") does not.
_CLOCK_BEFORE = re.compile(
    r"(?:\b(?:at|since|until|till|by|from|before|after|around|between)"
    r"(?:\s+(?:about|around|roughly|approximately|nearly|almost"
    r"|just (?:after|before)))?"
    r"|\b(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?"
    r"|\b\d{1,2}\s+" + _MONTHS_RX + r"\.?,?"
    r"|\b" + _MONTHS_RX + r"\s+\d{1,2},?"
    r"|\b(?:today|yesterday|tomorrow|tonight),?)\s+$", re.I)
_RANGE_BEFORE = re.compile(r"\s*(?:[–—-]|\bto\b|\band\b)\s*$", re.I)
# A unit after it makes it a length of time or a ratio: "01:30 h".
_CLOCK_NOT_AFTER = re.compile(
    r"\s?(?:h|hrs?|hours?|mins?|minutes?|s|secs?|seconds?|x)\b", re.I)


def _is_clock(text: str, m: re.Match, prev_end: int | None) -> bool:
    if _CLOCK_NOT_AFTER.match(text, m.end()):
        return False
    before = text[:m.start()]
    if not before.strip() and not text[m.end():].strip():
        return True                     # the whole text is the time
    if _CLOCK_BEFORE.search(before):
        return True
    return prev_end is not None and bool(
        _RANGE_BEFORE.fullmatch(text[prev_end:m.start()]))


def _kept_stop(m: re.Match) -> str:
    """The full stop a 12-hour time's match took with it, when it was the
    sentence's: "at 4:53 PM." keeps its stop, and "4:53 p.m. and" does
    not gain one (the dot after "p.m" is the abbreviation's)."""
    said = m.group(0)
    if not said.endswith("."):
        return ""
    if not re.search(r"[AaPp]\.[Mm]", said):
        return "."
    rest = m.string[m.end():]
    return "." if not rest.strip() or re.match(r"\s+[A-Z]", rest) else ""


# What stands in curly quotes is somebody's or something's exact words, as
# `personality.speak` has it: a reply or an automation's name keeps the time
# and the date it was given.
_QUOTED_RE = re.compile("(\u201c[^\u201d]*\u201d)")


def _outside_quotes(say, text: str) -> str:
    return "".join(part if i % 2 else say(part)
                   for i, part in enumerate(_QUOTED_RE.split(text)))


def said_clocks(text, style: str | None = None) -> str:
    """``text`` with every clock time said in the house's style: a 24-hour
    "18:46" only where its context says it is a time of day (`_is_clock`),
    a "6:46 PM" always (its AM/PM says so), and a 12-hour one without a
    leading zero. A quoted one is left as it was said."""
    if not isinstance(text, str) or ":" not in text:
        return text
    if _QUOTED_RE.search(text):
        return _outside_quotes(lambda part: said_clocks(part, style), text)
    style = house_clock_style() if style is None else style
    if style == "12h":
        # A 12-hour time is said one way: "04:17 PM" and "4:17pm" are
        # "4:17 PM" (#2282). Its AM/PM is what identifies it.
        def twelve(m: re.Match) -> str:
            hour = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)
            return clock_time(hour, int(m.group(2)), "12h") + _kept_stop(m)
        text = _CLOCK_12_RE.sub(twelve, text)
        out, last, prev_end = [], 0, None
        for m in _CLOCK_24_RE.finditer(text):
            if _is_clock(text, m, prev_end):
                out += [text[last:m.start()],
                        clock_time(int(m.group(1)), int(m.group(2)), "12h")]
                last, prev_end = m.end(), m.end()
            else:
                prev_end = None
        return "".join(out) + text[last:] if out else text
    if style == "24h":
        def one(m: re.Match) -> str:
            hour = int(m.group(1)) % 12
            if m.group(3).lower() == "p":
                hour += 12
            return clock_time(hour, int(m.group(2)), "24h") + _kept_stop(m)
        return _CLOCK_12_RE.sub(one, text)
    return text


def said_dates(text, now: float | None = None) -> str:
    """``text`` with every ISO date said the one short way (`day`), and
    every clock time in the house's style (`said_clocks`), what it quotes
    left as it was said."""
    if not isinstance(text, str):
        return text
    if _QUOTED_RE.search(text):
        return _outside_quotes(lambda part: said_dates(part, now), text)
    if "-" not in text:
        return said_clocks(text)
    this_year = _dt.datetime.fromtimestamp(
        time.time() if now is None else now).year

    def one(m: re.Match) -> str:
        date, clock, zone = m.group(1), m.group(2), m.group(3)
        try:
            d = _dt.datetime.fromisoformat(
                date + (f"T{clock}" if clock else "")
                + ("+00:00" if zone == "Z" else (zone or "")))
        except ValueError:
            return m.group(0)
        if d.tzinfo is not None:
            d = d.astimezone()
        said = f"{d.day} {MONTHS[d.month - 1]}"
        if d.year != this_year:
            said += f" {d.year}"
        return f"{said} {d:%H:%M}" if clock else said

    return said_clocks(_ISO_DATE_RE.sub(one, text))


def times(value) -> str:
    """'5.4 times', '1 time'."""
    text = number(value)
    return f"{text} {'time' if text == '1' else 'times'}"


def count(n: int, one: str, many: str = "") -> str:
    """'1 hour', '2 hours': a whole count with its noun agreeing."""
    n = int(n)
    return f"{n} {one if n == 1 else (many or one + 's')}"


def size(nbytes) -> str:
    """How much disk something takes: '850 MB', '1.4 GB'."""
    mb = float(nbytes or 0) / 1024 ** 2
    if mb < 1:
        return "under 1 MB"
    if round(mb) < 1000:
        return f"{round(mb)} MB"
    return f"{number(round(mb / 1024, 1))} GB"


def span(seconds) -> str:
    """A length of time as a person says it: minutes up to two hours, whole
    hours up to two days, then days. "230 minutes" and "226 hours" are both
    arithmetic the reader has to redo."""
    try:
        sec = max(0.0, float(seconds))
    except (TypeError, ValueError):
        return "a while"
    if sec < 7200:
        return count(max(1, int(sec // 60)), "minute")
    if sec < 2 * 86400:
        return count(int(sec // 3600), "hour")
    return count(int(sec // 86400), "day")


def ago_minutes(minutes) -> str:
    """'5 minutes ago', '3 hours ago', '9 days ago' (see `span`)."""
    try:
        m = max(0, int(minutes))
    except (TypeError, ValueError):
        return "a while ago"
    return span(m * 60) + " ago"


__all__ = ["MINUS", "ago_minutes", "clock_time", "count", "day",
           "house_clock_style", "house_unit", "in_house_unit", "moment",
           "number", "quantity", "said_clocks", "said_dates", "size", "span",
           "temperature", "temperature_unit", "times", "unit_text"]
