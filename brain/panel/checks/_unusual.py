"""The words of `base.unusual`: what is measured, now, and what is usual.

A card's `text` is its key and says neither the figure nor the range, because
those move every pass. What the card shows is its `headline`, written here from
the same numbers: "Freezer starts 24h reads 33, higher than usual (5 to 10)".

Two readings of one device are one card. An answer covers the readings its card
named (`findings_store.answered_items`), so one that joins later is asked about
by itself, and a card on the list keeps the text it was filed under.
"""
from __future__ import annotations

import re

import numfmt

from ._util import House

MAX_IN_HEADLINE = 3
# What a device class is called where its own words are not a household's.
KINDS = {
    "aqi": "air quality index", "data_size": "size", "data_rate": "speed",
    "carbon_dioxide": "CO\u2082", "carbon_monoxide": "carbon monoxide",
    "pm1": "PM1", "pm10": "PM10", "pm25": "PM2.5", "moisture": "moisture",
    "illuminance": "light level", "sound_pressure": "sound level",
    "signal_strength": "signal strength", "ph": "pH",
    "volatile_organic_compounds": "air chemicals",
    "volatile_organic_compounds_parts": "air chemicals",
}
# The kind a unit names by itself, for a sensor with no class.
UNIT_KINDS = {
    "\u00b0C": "temperature", "\u00b0F": "temperature", "K": "temperature",
    "W": "power", "kW": "power", "VA": "power", "V": "voltage",
    "A": "current", "mA": "current", "lx": "light level", "Hz": "frequency",
    "rpm": "speed", "dB": "sound level", "dBA": "sound level",
    **{u: "pressure" for u in ("hPa", "mbar", "Pa", "kPa", "inHg", "psi",
                               "bar")},
    **{u: "size" for u in ("B", "kB", "KB", "KiB", "MB", "MiB", "GB", "GiB",
                           "TB", "TiB")},
    **{u: "speed" for u in ("B/s", "kB/s", "KiB/s", "MB/s", "MiB/s", "kbit/s",
                            "Mbit/s", "Gbit/s")},
    **{u: "flow" for u in ("L/min", "L/h", "m\u00b3/h", "gal/min")},
}
# Other words a name may already say a kind with.
SAID_AS = {"temperature": {"temp", "thermometer"}, "light": {"illuminance", "lux", "light"},
           "humidity": {"moisture", "hygrometer"}, "co\u2082": {"co2"}, "size": {
               "used", "usage", "free", "space"}}


def _words(text) -> set[str]:
    return set(re.findall(r"[^\W_]+", str(text or "").casefold()))


def kind(house: House, eid: str, unit: str) -> str:
    """What the sensor measures in a household's words, by its class and then
    its unit, or "" when neither says."""
    attrs = (house.states.get(eid) or {}).get("attributes") or {}
    return _kind_of(str(attrs.get("device_class") or ""), unit)


def _kind_of(klass: str, unit: str) -> str:
    if klass:
        return KINDS.get(klass, klass.replace("_", " "))
    return UNIT_KINDS.get(str(unit or "").strip(), "")


def _device(house: House, eid: str) -> str:
    dev = house.device_of(eid)
    return " ".join(house.device_name(dev).split()) if dev else ""


def _own_part(house: House, eid: str) -> str:
    """The reading's name without its device's in front: "Starts 24h"."""
    return _without(house.shown_name(eid), _device(house, eid))


def _without(name: str, device: str) -> str:
    if device and name.casefold().startswith(device.casefold()):
        rest = name[len(device):]
        # A whole word of it: "Gardenia temp" is not on a "Garden".
        if not (device[-1].isalnum() and rest[:1].isalnum()):
            return rest.strip(" -:\u2013")
    return name


def measures(house: House, eid: str, unit: str) -> bool:
    """Whether anything says what this sensor measures: its class, its unit
    (any unit: "900 Bq/m\u00b3" says it), or a name that is more than its
    device's."""
    if str(unit or "").strip() or kind(house, eid, unit):
        return True
    if _device(house, eid):
        return bool(_own_part(house, eid))
    return len(_words(house.label(eid))) > 1


def _with_kind(name: str, what: str) -> str:
    """``name``, with what is measured after it where it does not say so: a
    sensor called "Backup" that reads a size is "Backup size"."""
    said = _words(name)
    wanted = _words(what)
    if not what or wanted & said or any(
            SAID_AS.get(w, set()) & said for w in wanted):
        return name
    return f"{name} {what}".strip()


def named(house: House, eid: str, unit: str) -> str:
    return _with_kind(house.shown_name(eid), kind(house, eid, unit))


def called(row: dict, alone: bool = True) -> str:
    """A reading's name off what the panel keeps of each entity (``{name,
    device_name, class, unit}``), as `named` says it, or with ``alone``
    False without its device's name."""
    name, device = str(row.get("name") or ""), str(row.get("device_name") or "")
    what = _kind_of(str(row.get("class") or ""), str(row.get("unit") or ""))
    return _with_kind(name if alone else _without(name, device), what)


def compared(found: dict, unit: str) -> str:
    """"33, higher than usual (5 to 10)"."""
    from . import baseline  # noqa: PLC0415 — it imports this module
    usual = baseline.usual_range(found, unit)
    if usual.startswith("between "):
        usual = usual[len("between "):].replace(" and ", " to ")
    way = "higher" if found["value"] >= found["median"] else "lower"
    top = found["median"] + abs(found.get("spread") or 0.0) * \
        baseline.USUAL_BAND_SPREADS
    (value, _top), unit = numfmt.one_unit([found["value"], top], unit)
    return (f"{numfmt.quantity(value, unit)}, {way} than usual "
            f"({usual})")


def headline(house: House, eid: str, found: dict, unit: str) -> str:
    return f"{named(house, eid, unit)} reads {compared(found, unit)}"


def _lower(name: str) -> str:
    """A name inside a sentence: its capital goes, an acronym's stays."""
    return name[:1].lower() + name[1:] if name[1:2].islower() else name


def device_text(device: str) -> str:
    """The key of a card about several readings of one device."""
    return f"{device} has readings far outside their usual range"


def together(device: str, parts: list[tuple[str, str]]) -> str:
    """The headline of a card about several readings of one device."""
    shown = "; ".join(f"{_lower(name)} is {said}"
                      for name, said in parts[:MAX_IN_HEADLINE])
    more = len(parts) - MAX_IN_HEADLINE
    return f"{device}: {shown}" + (f"; and {more} more" if more > 0 else "")


def _grouped(house: House, device: str, text: str, rows: list[dict]) -> dict:
    # One past the freezing limit leads: the headline has room for three.
    rows = sorted(rows, key=lambda r: not r.get("_safety_limit"))
    lead = rows[0]
    parts = []
    for r in rows:
        eid = r["entity_id"]
        unit = str(((house.states.get(eid) or {}).get("attributes") or {})
                   .get("unit_of_measurement") or "")
        parts.append((_with_kind(_own_part(house, eid),
                                 kind(house, eid, unit)), r))
    return {
        **lead, "text": text,
        "headline": together(device, [(n, r["said"]) for n, r in parts]),
        "detail": " ".join(f"{name[:1].upper()}{name[1:]}: {r['detail']}"
                           for name, r in parts),
        "items": [r["entity_id"] for r in rows],
        "item_names": [house.label(r["entity_id"]) for r in rows],
        "evidence": [{"entity": r["entity_id"], "value": r["said"],
                      "when": ""} for r in rows],
        **({"_safety_limit": True}
           if any(r.get("_safety_limit") for r in rows) else {}),
    }


def by_device(house: House, rows: list[dict], text_of) -> list[dict]:
    """``rows`` with the readings of one device as one row, strongest first.

    A reading an answer already covers stays in the row of that answer, so it
    goes on holding, and is never folded into a card that asks. A card on the
    list keeps its text while a reading it could be about is still outside.
    ``text_of(house, entity)`` is the text of a card about one reading.
    """
    import findings_store  # noqa: PLC0415 — the package stays importable
    keyed = findings_store.normalize
    live = {keyed(t) for t in ((house.snap.get("cards") or {}).get(
        "check:base.unusual") or {}).values()}
    keys = (house.snap.get("standing") or {}).get("keys") or ()
    covered = house.snap.get("answered_items") or {}
    groups: dict[str, list[dict]] = {}
    for r in rows:
        dev = str((house.registry.get(r["entity_id"]) or {}).get("device_id")
                  or "")
        groups.setdefault(dev or r["entity_id"], []).append(r)
    out = []
    for dev, members in groups.items():
        device = _device(house, members[0]["entity_id"])
        whole = device_text(device)
        answered: dict[str, list[dict]] = {}
        rest = []
        for r in members:
            eid = r["entity_id"]
            text = next((t for t in [whole, *(
                text_of(house, e) for e in house.on_device(dev))]
                if eid in (covered.get(keyed(t)) or ())
                and keyed(t) not in live), "") if device else ""
            if text:
                answered.setdefault(text, []).append(r)
            elif keyed(r["text"]) in keys and keyed(r["text"]) not in live:
                out.append(r)
            else:
                rest.append(r)
        on_list = next((t for t in [whole, *(r["text"] for r in rest)]
                        if keyed(t) in live), "")
        if device and rest and (len(rest) > 1 or on_list == whole):
            text = on_list or whole
            answered.pop(text, None)
            out.append(_grouped(house, device, text, rest))
        else:
            out += rest
        out += [_grouped(house, device, text, some)
                for text, some in answered.items()]
    for r in out:
        r.pop("said", None)
        r["detail"] += r.pop("placed", "")
    return out
