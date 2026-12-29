"""Readings brAIn must not quote: a device that looks dead (#1468).

A card that asks brAIn for a sentence about a room (`converse`) sends the
readings it shows as context, and brAIn wrote them back as facts: a soil
probe that had read a flat 0% for a day beside a low battery became "the
soil is bone dry, the rain should help". Soil dries over hours and a probe
that stops answering lands on its range's end and stays there, so a
reading is doubted from typed data only, never from the words around it:

* the entity is ``unavailable`` or ``unknown`` (no reading now), whatever
  kind of thing it is: a lock that does not answer is not locked;
* a probe (`is_probe`) at 0 that got there straight from 10 or more within
  15 minutes (Morph's `fellToZero`, util.js);
* a probe at an end of its range beside a battery on its device at or
  under ``BATTERY_LOW_PCT`` (brAIn's `dev.battery_low` mark) or a
  low-battery flag that is on;
* a probe that has read 0 for ``FLAT_AFTER_S``. Never one at 100: outdoor
  air holds 100% all night in the rain.

The last three are the page's own rule (util.js `probeOffline` and
`probeStuck`), so a card that asks for a probe to be checked and the
sentence brAIn writes about it never disagree: change both or neither.

Each doubted reading becomes one sentence handed to brAIn beside the card's
context, saying what was measured and that the reading is not to be given
as one. Nothing here changes what a card draws.

A state can also be old news: `settled` says which finished prints have
already been taken off, so a summary never asks for one again.
"""
from __future__ import annotations

import datetime
import re

import ha

BATTERY_LOW_PCT = 15  # brAIn's checks/devices.py BATTERY_LOW_PCT
FLAT_AFTER_S = 12 * 3600  # Morph's util.js FLAT_MS
CLIFF_FROM = 10  # Morph's util.js CLIFF_FROM
CLIFF_S = 15 * 60
HISTORY_S = 48 * 3600
# After Home Assistant starts, how long devices go on coming back, or not:
# the start itself, and util.js's COMING_BACK_MS.
STARTING_S = 10 * 60
MAX_ENTITIES = 40
STATE_CHARS = 255  # the longest state Home Assistant holds
GONE = ("unavailable", "unknown")
# What a card may be about by its name alone; by its id, anything is.
READ_DOMAINS = ("sensor", "binary_sensor", "lock")
# Their state is when they were last used, so `unknown` is "never yet".
USED_DOMAINS = ("button", "input_button", "scene", "event", "notify", "conversation", "tts", "stt", "image")
_ENTITY = re.compile(r"\b([a-z_]+\.[a-z0-9_]+)\b")
_MOISTURE = re.compile(r"\b(soil|moisture)\b", re.I)  # util.js isMoisture
_OWN_BATTERY = ("battery_level", "battery")


def _num(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x and abs(x) != float("inf") else None


def _ts(v) -> float | None:
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _when(t: float, now: float) -> str:
    lt = datetime.datetime.fromtimestamp(t)
    clock = lt.strftime("%I:%M %p").lstrip("0")
    days = (datetime.date.fromtimestamp(now) - lt.date()).days
    if days <= 0:
        return clock
    if days == 1:
        return f"yesterday {clock}"
    return f"{lt.strftime('%b')} {lt.day}, {clock}"


def _fmt(x: float) -> str:
    return f"{x:g}"


def mentioned(context: str, states: dict, entities=()) -> list[str]:
    """What a card's context is about that may have to be doubted: the entity
    ids it names or sent in `entities`, and sensors and locks whose friendly
    name it carries whole. A light that answers has no reading to doubt."""
    out = [e for e in entities or () if isinstance(e, str) and e in states]
    out += [e for e in _ENTITY.findall(context or "") if e in states]
    for eid, st in states.items():
        if eid.partition(".")[0] not in READ_DOMAINS:
            continue
        name = str(((st or {}).get("attributes") or {}).get("friendly_name") or "")
        if len(name) >= 4 and name in (context or ""):
            out.append(eid)
    return [e for e in dict.fromkeys(out) if e.partition(".")[0] in READ_DOMAINS
            or (states[e] or {}).get("state") in GONE][:MAX_ENTITIES]


def battery_of(eid: str, states: dict, registry: list) -> dict | None:
    """The battery of the device an entity is on: its percentage, its
    low-battery flag, or its voltage (said, not judged: a voltage's floor
    depends on the cell). ``None`` when the device shows no battery."""
    dev = next((r.get("device_id") for r in registry if r.get("entity_id") == eid), None)
    found: dict = {}
    for r in registry if dev else ():
        other = r.get("entity_id")
        if r.get("device_id") != dev or other == eid:
            continue
        st = states.get(other) or {}
        a = st.get("attributes") or {}
        cls = a.get("device_class")
        if other.startswith("binary_sensor.") and cls == "battery":
            found["low_flag"] = st.get("state") == "on"
        elif other.startswith("sensor.") and cls == "battery" and _num(st.get("state")) is not None:
            found["pct"] = _num(st.get("state"))
        elif other.startswith("sensor.") and cls == "voltage" and _num(st.get("state")) is not None \
                and "batt" in f"{other} {a.get('friendly_name') or ''}".lower():
            found["volts"] = f"{_fmt(_num(st.get('state')))} {a.get('unit_of_measurement') or 'V'}".strip()
    own = (states.get(eid) or {}).get("attributes") or {}
    for key in _OWN_BATTERY:
        if "pct" not in found and _num(own.get(key)) is not None:
            found["pct"] = _num(own.get(key))
    return found or None


def is_probe(st: dict) -> bool:
    """A sensor of how wet something is, in percent: util.js's `isMoisture`
    or `isPercentProbe`. A print's progress or a valve at 0% is neither."""
    a = st.get("attributes") or {}
    eid, cls, unit = str(st.get("entity_id") or ""), a.get("device_class"), a.get("unit_of_measurement")
    if not eid.startswith("sensor.") or unit not in (None, "", "%"):
        return False
    return (cls == "moisture" or bool(_MOISTURE.search(f"{a.get('friendly_name') or ''} {eid.replace('_', ' ')}"))
            or cls == "humidity" and unit == "%")


def _states(rows) -> list[tuple[float, str]]:
    """History rows as Home Assistant sends them (``{s, lu}``, ``lu`` in
    seconds, or ``state``/``last_updated``) as (time, state) pairs."""
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        t = _ts(r.get("lu") if "lu" in r else r.get("last_updated") or r.get("last_changed"))
        if t is not None:
            # No state at all is an entity Home Assistant had taken away.
            out.append((t, str((r.get("s") if "s" in r else r.get("state")) or "unavailable")))
    return sorted(out)


def _series(rows) -> list[tuple[float, float | None]]:
    """The same as (time, number) pairs."""
    return [(t, _num(s)) for t, s in _states(rows)]


def booted(states: dict) -> float | None:
    """When Home Assistant last came up: the oldest time anything has, for it
    holds none from before (the integration's `_note_start`)."""
    return min((t for s in states.values() if (t := _ts((s or {}).get("last_changed"))) is not None), default=None)


def silent_words(rows, changed: float | None, start: float, now: float, boot: float | None = None) -> str:
    """Since when it has not answered, off the record: ", since 4:02 PM", or
    "" where nothing says. Never `last_changed` by itself: every start of
    Home Assistant gives a dead device a new one. ``start`` is where the
    record was read from, ``boot`` when Home Assistant came up: a silence that
    begins there was found by the start, and says nothing of when it began."""
    seen = _states(rows)
    first = None
    for t, s in reversed(seen):
        if s not in GONE:
            # Gone since the record was written: that change is the one.
            first = first or changed
            if first and boot and boot - 1 <= first <= boot + STARTING_S:
                return ""
            return f", since {_when(first, now)}" if first else ""
        first = t
    return f", since before {_when(start, now)}" if seen and seen[0][0] <= start + 60 else ""


def fell_to_end(pts: list[tuple[float, float | None]], end: float) -> float | None:
    """The reading it fell from, when it reached ``end`` straight from
    ``CLIFF_FROM`` or more away (the reading before, or any within the 15
    minutes before), else ``None``: util.js's `fellToZero`, for either end."""
    v = [p for p in pts if p[1] is not None]
    if not v or v[-1][1] != end:
        return None
    i = len(v) - 1
    while i > 0 and v[i - 1][1] == end:
        i -= 1
    if i == 0:
        return None
    t0 = v[i][0]
    for j in range(i - 1, -1, -1):
        if j < i - 1 and t0 - v[j][0] > CLIFF_S:
            break
        if abs(v[j][1] - end) >= CLIFF_FROM:
            return v[j][1]
    return None


def flat_since(pts: list[tuple[float, float | None]], value: float, changed: float | None) -> float | None:
    """When the reading last moved to ``value``: the start of the run of it
    at the end of the history (one it came back to after not answering is
    the same run), or the state's own `last_changed`."""
    since = changed
    for t, x in reversed([p for p in pts if p[1] is not None]):
        if x != value:
            break
        since = t if since is None else min(since, t)
    return since


def doubts(eids, states: dict, registry: list, history: dict, now: float) -> list[dict]:
    """``[{entity, name, said}]``: a sentence per reading that is not to be
    given as one, and why, from the typed data only."""
    out = []
    boot = booted(states)
    for eid in eids:
        st = states.get(eid)
        if not st:
            continue
        name = str((st.get("attributes") or {}).get("friendly_name") or eid)
        state = st.get("state")
        if state in GONE:
            if state == "unknown" and eid.partition(".")[0] in USED_DOMAINS:
                continue
            out.append({"entity": eid, "name": name,
                        "said": f"{name} has no reading now (Home Assistant says {state}"
                                + silent_words(history.get(eid), _ts(st.get("last_changed")), now - HISTORY_S, now, boot)
                                + ")."})
            continue
        value = _num(state)
        if value not in (0.0, 100.0) or not is_probe(st):
            continue
        pts = _series(history.get(eid))
        bat = battery_of(eid, states, registry)
        why = []
        # Only a fall to 0: soil watered from 50 to 100 in minutes is real.
        fell = fell_to_end(pts, 0.0) if value == 0 else None
        if fell is not None:
            why.append(f"it went straight to {_fmt(value)}% from {_fmt(fell)}%")
        if bat and (bat.get("low_flag") or (bat.get("pct") is not None and bat["pct"] <= BATTERY_LOW_PCT)):
            why.append("its battery is low" + (f" ({_fmt(bat['pct'])}%)" if bat.get("pct") is not None else ""))
        since = flat_since(pts, value, _ts(st.get("last_changed")))
        if value == 0 and since is not None and now - since >= FLAT_AFTER_S:
            # A run that reaches the start of the history read began earlier,
            # and with none to read, so may this one.
            whole = all(x == value for _, x in pts if x is not None)
            why.append(f"it has not moved from {_fmt(value)}% since {_when(since, now)}"
                       + (" or earlier" if whole else ""))
        if not why:
            continue
        if bat and bat.get("volts") and not any(w.startswith("its battery") for w in why):
            why.append(f"its battery reads {bat['volts']}")
        out.append({"entity": eid, "name": name,
                    "said": f"{name} reads {_fmt(value)}%, but the device looks offline: "
                            + "; ".join(why) + "."})
    return out


def door_doubts(eids, states: dict, pairs: dict) -> list[dict]:
    """``[{entity, name, said}]`` for a lock's own door sensor that reads
    open while its door's contact sensor reads closed (#1997).

    Which sensor and contact are one door is brAIn's to say
    (`closures.door_pairs`, published as feed.json's ``door_pairs``), the
    same pairs Morph's story and the Doors card read. A summary brAIn writes
    for a card that sends the lock's sensor said "still open" over a Doors
    card that read the contact and said closed. With the lock locked the
    door is shut; unlocked, the two sensors disagree and the door is never
    "open". Asked when the card's context names the sensor, the contact or
    the lock."""
    out = []
    wanted = set(eids or ())
    for sensor, pair in sorted((pairs or {}).items()):
        if not isinstance(pair, dict):
            continue
        contact, lock = str(pair.get("contact") or ""), str(pair.get("lock") or "")
        if not wanted & {sensor, contact, lock}:
            continue
        s, c, lk = states.get(sensor) or {}, states.get(contact) or {}, states.get(lock) or {}
        if s.get("state") != "on" or c.get("state") != "off":
            continue
        name = str((s.get("attributes") or {}).get("friendly_name") or sensor)
        cname = str((c.get("attributes") or {}).get("friendly_name") or contact)
        if lk.get("state") == "locked":
            said = (f"{name} (the lock's own door sensor) reads open, but {cname} on the same "
                    "door reads closed and the door is locked: the door is closed. Do not say it is open.")
        else:
            said = (f"{name} (the lock's own door sensor) reads open while {cname} on the same "
                    "door reads closed: the two sensors disagree. Say the door is unlocked, and that "
                    "its sensors disagree if it matters; never that it is open.")
        out.append({"entity": sensor, "name": name, "said": said})
    return out


def settled(states: dict, registry: list) -> list[str]:
    """A sentence per 3D printer whose last print is finished, whose plate is
    clear and which has no open print problem. Its Status keeps "finish"
    until the next print starts, so a summary read off it asks for a print
    somebody took off long ago. Said exactly where Morph's own printer tile
    says "Ready" (util.js `printerStatus`): a failed print, a problem or a
    plate nobody has seen clear is still news. Change both or neither."""
    printers: dict = {}
    for r in registry:
        if r.get("platform") == "bruh_bambu" and r.get("device_id") and r.get("translation_key"):
            printers.setdefault(r["device_id"], {})[r["translation_key"]] = r.get("entity_id")
    out = []
    for parts in printers.values():
        st, pc, problem, watch = (states.get(parts.get(k)) or {} for k in
                                  ("status", "plate_clear", "print_problem", "failure_detection"))
        # With no plate sensor, the print watch says what is on the plate.
        clear = pc.get("state") == "on" if pc else (watch.get("attributes") or {}).get("plate") == "clear"
        if st.get("state") == "finish" and clear and problem.get("state") != "on":
            name = str((st.get("attributes") or {}).get("friendly_name") or parts["status"])
            out.append(f"{name} still reads finish because it keeps that word until the next print, "
                       "but the plate is clear: nothing is waiting to be taken off.")
    return out


def lead(found: list[dict], over: list[str] | None = None) -> str:
    """The block handed to brAIn beside a card's context, or "". ``over`` is
    what `settled` answered."""
    if over:
        rest = lead(found)
        return ("Morph checked what looks finished against Home Assistant. These are already dealt with, so do "
                "not announce them or ask anybody to do them:\n" + "\n".join(f"- {s}" for s in over)
                + (f"\n\n{rest}" if rest else ""))
    if not found:
        return ""
    doors = [d for d in found if d.get("door")]
    found = [d for d in found if not d.get("door")]
    block = ("Morph checked the doors this card is about against Home Assistant:\n"
             + "\n".join(f"- {d['said']}" for d in doors)) if doors else ""
    if not found:
        return block
    return ((block + "\n\n") if block else "") + ("Morph checked the readings this card is about against Home Assistant. These come "
            "from devices that look offline or out of battery, so they are not readings: do not "
            "quote them or build advice on them. Say the device looks offline or needs a battery "
            "(or leave it out), and use the other readings:\n"
            + "\n".join(f"- {d['said']}" for d in found))


async def house() -> tuple[dict, list]:
    """``(states by entity id, entity registry)`` as Home Assistant has them
    now, in one round trip; ``({}, [])`` when it could not be asked."""
    res = await ha.ws_calls([{"type": "get_states"}, {"type": "config/entity_registry/list"}])
    if not res or res[0] is None:
        return {}, []
    return ({s.get("entity_id"): s for s in res[0] if isinstance(s, dict)},
            [r for r in res[1] or [] if isinstance(r, dict)])


def state_words(eids, states: dict) -> dict[str, str]:
    """The state each of ``eids`` has, and nothing of its attributes. One
    that is not answering keeps the word that says so; one Home Assistant
    does not have is left out."""
    return {e: str(states[e].get("state") or "")[:STATE_CHARS] for e in eids or () if e in states}


async def check(context: str, states: dict, registry: list, entities=(), now: float | None = None) -> str:
    """`lead` for what a card's context is about, from what `house` read.
    "" when Home Assistant could not be asked or nothing is in doubt."""
    import time
    now = now or time.time()
    # Said whatever the card named: a summary of the house reads the printer
    # with its own tools.
    over = settled(states, registry)
    eids = mentioned(context, states, entities)
    if not eids:
        return lead([], over)
    import paths  # noqa: PLC0415 — brAIn's feed, read when a card asks
    feed = paths.read_json(paths.BRAIN_SHARED / "morph" / "feed.json", {}) or {}
    pairs = feed.get("door_pairs") if isinstance(feed, dict) else None
    doors = [{**d, "door": True} for d in door_doubts(eids, states, pairs or {})]
    start = datetime.datetime.fromtimestamp(now - HISTORY_S, datetime.timezone.utc).isoformat()
    hist = await ha.ws_calls([{"type": "history/history_during_period", "start_time": start,
                               "entity_ids": eids, "minimal_response": True, "no_attributes": True,
                               "significant_changes_only": False}])
    history = (hist or [None])[0] or {}
    return lead(doors + doubts(eids, states, registry, history if isinstance(history, dict) else {}, now), over)


__all__ = ["check", "house", "state_words", "door_doubts", "doubts", "settled", "lead", "mentioned", "battery_of", "fell_to_end",
           "flat_since", "is_probe", "silent_words", "booted"]
