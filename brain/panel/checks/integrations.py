"""Integrations — what Home Assistant's own log says is going wrong.

An integration that cannot reach a device, or one that has lost its
footing after an update, rarely leaves a state that looks wrong; it logs
the same error every few seconds instead, for days, and the log is the
one place nobody reads. Core's live log (the Supervisor's `/core/logs`)
is read once a checks pass by the collector and folded here into groups
— one per logger and message, with addresses, hardware ids and numbers
folded so "timed out talking to 10.0.0.12 after 5 s" and "… 10.0.0.13
after 6 s" are one complaint — and a logger repeating an error more than
`FLOOD_MIN` times in a day is one row naming the integration and, where
the message names a device or an address the house knows, that device.

A warning is read apart from an error, under a higher bar (`WARN_MIN`) and
a cap of its own: Home Assistant says "this update is taking over 10
seconds" as a warning, again and again while it lasts, and a pass that read
only errors counted a stalled integration as nothing.

The folding (`summarise_log`) is pure and lives here so the collector and
the tests read one implementation; the check reads only its summary. What
is kept of a message is redacted through the reports' own scrub before it
is stored. brAIn's own logger is never reported here — the add-on's
faults are `health.py`'s, with the switch named (`devices.SELF_PLATFORMS`).

The two other halves of the integrations audit are older checks widened
rather than copied: `sys.entry_failed` (an entry stuck setting up for a
day) and `dev.battery_low` (a battery from any integration).
"""
from __future__ import annotations

import datetime as dt
import re

import house_words

from ._util import House, join_names, spell_integration

# A logger repeating one error more than this in the window is a flood.
FLOOD_MIN = 100
WINDOW_H = 24
# ...and only while it persists: still logged within the latest
# `PERSIST_H`, and going on for at least `FLOOD_SPAN_H` of the day read —
# more than one pass's worth. A hundred errors in the twenty minutes round
# a restart (a broker coming back, a cloud reconnecting) is a burst that
# passed, not a flood.
PERSIST_H = 2
FLOOD_SPAN_H = 6
# A warning is not a failure: it takes three times as many before it is said.
WARN_MIN = 300
# A warning repeated fewer times than this is not counted toward that bar.
WARN_LINE_MIN = 100
MAX_ROWS = 5
# How much of the log one pass reads at most.
LOG_MAX_LINES = 25000
MESSAGE_MAX = 160
GROUPS_MAX = 200
# Warnings are grouped apart from the errors, so however many kinds a house
# logs they can never use up the errors' groups. More of them are counted
# than are kept: the flood is the biggest group, not the first one met.
WARNINGS_SCANNED = 2000
WARNED_ENTITIES_MAX = 100

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
LINE_RE = re.compile(
    r"(?P<ts>\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d)(?:[.,]\d+)?"
    r"(?P<offset>Z|[+-]\d\d:?\d\d)?\s+"
    r"(?P<level>ERROR|CRITICAL|WARNING)\s+\((?P<thread>[^)]*)\)\s+"
    r"\[(?P<logger>[^\]]+)\]\s*(?P<msg>.*)")
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b")
_MAC = re.compile(r"\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b", re.I)
_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-"
                   r"[0-9a-f]{12}\b", re.I)
_HEX = re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{8,}\b", re.I)
_NUM = re.compile(r"\d+(?:\.\d+)?")


def _redact(text: str) -> str:
    try:
        import reports  # noqa: PLC0415 — the one scrub the reports use
        return reports.redact(text)
    except Exception:  # noqa: BLE001
        try:
            import journal  # noqa: PLC0415
            return journal.scrub(text)
        except Exception:  # noqa: BLE001 — nothing kept is better than a leak
            return ""


def shown(message: str) -> str:
    """What a person reads of a message: addresses and ids as words,
    numbers kept (they are usually the point)."""
    text = _UUID.sub("an id", message)
    text = _MAC.sub("a hardware address", text)
    text = _IPV4.sub("an address", text)
    text = _HEX.sub("an id", text)
    return " ".join(text.split())[:MESSAGE_MAX]


def fold(message: str) -> str:
    """The grouping key: everything that changes between repeats folded."""
    return _NUM.sub("#", shown(message).lower())


_ENTITY_ID_RE = re.compile(r"(?<![\w.])([a-z_]+\.[a-z0-9_]+)(?![\w])")


def domain_of_logger(logger: str) -> str:
    parts = str(logger or "").split(".")
    if len(parts) >= 3 and parts[0] == "homeassistant" and parts[1] == "components":
        return parts[2]
    if len(parts) >= 2 and parts[0] == "custom_components":
        return parts[1]
    return ""


def summarise_log(text: str, now: float, tz: dt.tzinfo | None = None,
                  hours: int = WINDOW_H) -> dict:
    """`{hours, lines, groups: [{logger, domain, message, count, first,
    last, ips}], warnings}` over the last ``hours``: ``lines`` and
    ``groups`` are the ERROR and CRITICAL lines, ``warnings`` the WARNING
    ones in the same shape, each with ``entities`` ({entity_id: {count,
    first, last}}) because a warning about a slow or stalled entity names
    it and differs in nothing else.

    Pure: a line is read off its own timestamp (local time, with its offset
    from UTC on newer versions of Home Assistant, and read in the house's
    zone without one), a line with no timestamp (a traceback's continuation)
    is skipped, and what is kept of a message is redacted before it leaves
    here.
    """
    tz = tz or dt.timezone.utc
    since = now - hours * 3600
    groups: dict[tuple, dict] = {}
    warnings: dict[tuple, dict] = {}
    lines = 0
    for raw in str(text or "").splitlines()[-LOG_MAX_LINES:]:
        line = _ANSI.sub("", raw).strip()
        m = LINE_RE.search(line)
        if not m:
            continue
        try:
            stamp = dt.datetime.fromisoformat(m.group("ts") + (m.group("offset") or ""))
        except ValueError:
            continue
        ts = (stamp if stamp.tzinfo else stamp.replace(tzinfo=tz)).timestamp()
        if ts < since or ts > now + 300:
            continue
        warning = m.group("level") == "WARNING"
        lines += not warning
        into = warnings if warning else groups
        logger = m.group("logger").strip()
        msg = m.group("msg")
        key = (logger, fold(_ENTITY_ID_RE.sub("an entity", msg)
                            if warning else msg))
        g = into.get(key)
        if g is None:
            if len(into) >= (WARNINGS_SCANNED if warning else GROUPS_MAX):
                continue
            g = into[key] = {"logger": logger,
                             "domain": domain_of_logger(logger),
                             "message": _redact(shown(msg)),
                             "count": 0, "first": ts, "last": ts,
                             "ips": []}
            if warning:
                g["entities"] = {}
        _count(g, ts)
        if warning:
            for eid in set(_ENTITY_ID_RE.findall(msg)):
                if eid not in g["entities"] and \
                        len(g["entities"]) >= WARNED_ENTITIES_MAX:
                    continue
                _count(g["entities"].setdefault(
                    eid, {"count": 0, "first": ts, "last": ts}), ts)
        for ip in _IPV4.findall(msg):
            ip = ip.split(":")[0]
            if ip not in g["ips"] and len(g["ips"]) < 5:
                g["ips"].append(ip)
    out = sorted(groups.values(), key=lambda g: -g["count"])
    warned = sorted(warnings.values(), key=lambda g: -g["count"])[:GROUPS_MAX]
    return {"hours": hours, "lines": lines, "groups": out, "warnings": warned}


def _count(row: dict, ts: float) -> None:
    row["count"] += 1
    row["first"] = min(row["first"], ts)
    row["last"] = max(row["last"], ts)


_CALLER_RE = re.compile(
    r"^homeassistant\.components\.(automation|script|scene)\.([a-z0-9_]+)$")


def _platform(house: House, eid: str) -> str:
    return str((house.registry.get(eid) or {}).get("platform") or "")


def _of_domain(house: House, dev_id: str, domain: str) -> list[str]:
    """The entities on a device that the integration ``domain`` provides."""
    return sorted(str(r["entity_id"]) for r in house.entities
                  if r.get("device_id") == dev_id and r.get("entity_id")
                  and r.get("platform") == domain)


def _device_named(house: House, group: dict) -> tuple[str, str]:
    """(device name, entity to file under) the message points at (#434).

    Resolved from the line itself, and only to something of the
    integration that logged it: the automation or script its own logger
    names; an entity id the message writes out that the integration
    provides; a device at an address the message names, or whose name it
    says, that carries one of that integration's entities. A word match
    against another integration's device is never used, and when nothing
    resolves the row is about the integration and no entity."""
    logger = str(group.get("logger") or "")
    domain = str(group.get("domain") or domain_of_logger(logger))
    m = _CALLER_RE.match(logger)
    if m:
        caller = f"{m.group(1)}.{m.group(2)}"
        if caller in house.states or caller in house.registry:
            return house.label(caller), caller
    message = str(group.get("message") or "")
    for eid in sorted(set(_ENTITY_ID_RE.findall(message))):
        if (eid in house.states or eid in house.registry) and domain \
                and _platform(house, eid) == domain:
            dev = house.device_of(eid)
            return (house.device_name(dev) if dev else house.label(eid)), eid
    if not domain:
        return "", ""
    for ip in group.get("ips") or ():
        for eid, st in sorted(house.states.items()):
            attrs = st.get("attributes") or {}
            if ip not in (str(attrs.get("ip") or ""),
                          str(attrs.get("ip_address") or ""),
                          str(attrs.get("host") or "")):
                continue
            dev = house.device_of(eid)
            dev_id = str((house.registry.get(eid) or {}).get("device_id") or "")
            if _platform(house, eid) != domain:
                own = _of_domain(house, dev_id, domain) if dev_id else []
                if not own:
                    # An address another integration's device answers on:
                    # not this integration's line about it.
                    continue
                # Found through another integration's entity on the same
                # device (a router's tracker reports the address): the row
                # is filed under the logging integration's own entity.
                eid = own[0]
            return (house.device_name(dev) if dev else house.label(eid)), eid
    low = " " + message.lower() + " "
    for dev_id, dev in sorted(house.devices.items()):
        name = house.device_name(dev)
        if len(name) < 4 or not re.search(
                r"(?<![\w])" + re.escape(name.lower()) + r"(?![\w])", low):
            continue
        own = _of_domain(house, dev_id, domain)
        if own:
            return name, own[0]
    return "", ""


def _integration_name(snap: dict, domain: str, logger: str) -> str:
    entries = [e for e in snap.get("config_entries") or []
               if isinstance(e, dict) and e.get("domain") == domain
               and e.get("title")]
    if len(entries) == 1:
        return str(entries[0]["title"])
    if domain:
        return spell_integration(domain)
    return f"The {logger.split('.')[0]} library"


def _flood_said(house, device: str, entity: str, who: str = "") -> str:
    """The state of the thing a flood's line names, as brAIn read it, or
    why there is nothing to do yet when it names nothing (#1318): a
    sentence for the detail. A reading is not a step, and filed as the fix
    it gave the reader nothing to do (#2325)."""
    if not device or not entity:
        return ("Nothing to do in the house yet, because the lines name no "
                "device or address brAIn knows: the trouble is inside "
                f"{who or 'what logs them'} or the service it talks to, "
                "and brAIn says so again if it is still logging it.")
    state = str((house.states.get(entity) or {}).get("state") or "")
    if state in ("unavailable", "unknown", ""):
        return (f"Every one of these lines names {device}, and it reads "
                "unavailable now: the trouble is at that device.")
    return (f"Every one of these lines names {device}, which reads "
            f"“{state}” now, so it is still answering.")


def passing(group: dict, now: float) -> str:
    """Why a flooding group is a burst that passed, or "" when it persists.

    A group with no `first` or `last` (a summary from before they were
    kept) cannot be judged, and "could not tell" files as it always did."""
    last, first = group.get("last"), group.get("first")
    if not isinstance(last, (int, float)):
        return ""
    if now - float(last) > PERSIST_H * 3600:
        return (f"it stopped: nothing logged in the last {PERSIST_H} hours, "
                "so it was a burst that passed")
    if isinstance(first, (int, float)) and \
            float(last) - float(first) < FLOOD_SPAN_H * 3600:
        return (f"it has gone on for under {FLOOD_SPAN_H} hours; a burst "
                "round a restart passes, and brAIn files it only if it is "
                "still going in a later pass")
    return ""


def log_flood(snap: dict, now: float) -> list[dict]:
    from .devices import SELF_PLATFORMS  # noqa: PLC0415
    house = House(snap)
    summary = snap.get("core_log") or {}
    hours = int(summary.get("hours") or WINDOW_H)
    by_logger: dict[str, list[dict]] = {}
    for g in summary.get("groups") or ():
        if not isinstance(g, dict) or int(g.get("count") or 0) <= FLOOD_MIN:
            continue
        logger = str(g.get("logger") or "")
        domain = str(g.get("domain") or domain_of_logger(logger))
        if domain in SELF_PLATFORMS or logger.split(".")[0] in SELF_PLATFORMS:
            continue
        by_logger.setdefault(logger, []).append(g)
    rows = []
    for logger, groups in by_logger.items():
        groups.sort(key=lambda g: -int(g.get("count") or 0))
        top = groups[0]
        domain = str(top.get("domain") or domain_of_logger(logger))
        who = _integration_name(snap, domain, logger)
        device, entity = _device_named(house, top)
        why = passing(top, now)
        if why:
            house.gave_up("integ.log_flood", [{
                "entity_id": entity,
                "text": f"{who} logged the same error "
                        f"{int(top.get('count') or 0)} times"}],
                why, kind="transient")
            continue
        if entity and not house.should_report(entity, "integ.log_flood"):
            continue
        # What the error means, never the line: a status code, JSON or a
        # URL pasted in is the integration developer's text, not the
        # homeowner's (`house_words.log_meaning`).
        # An error none of the meanings reads is said as what is known —
        # who, how often, over what window — and nothing more (#725).
        meaning = house_words.known_log_meaning(top.get("message") or "")
        detail = (f"{who} logged the same error {int(top['count'])} times "
                  f"in the last {hours} hours"
                  + (f": {meaning}." if meaning else "."))
        if device:
            detail += f" It is about {device}."
        if len(groups) > 1:
            detail += (f" {len(groups) - 1} other error"
                       + ("s" if len(groups) > 2 else "")
                       + " from it repeat as often.")
        # What brAIn read about what the line names, or why there is
        # nothing to do yet: a stock "read the log, reload it" sent people
        # to the log brAIn had already read, and the reading is no step.
        detail += " " + _flood_said(house, device, entity, who)
        rows.append({
            "text": (f"{spell_integration(domain) if domain else who} is "
                     "logging the same error over and over"),
            "detail": detail,
            "fix": "",
            "severity": "warning",
            "fixable": False,
            "entity_id": entity,
            # A line that names nothing of the integration's is about the
            # integration as a whole (#440): one card with every other
            # check's row about it.
            **({} if entity else {"integration": domain} if domain else {}),
            "_count": int(top["count"]),
        })
    rows.sort(key=lambda r: -r["_count"])
    for r in rows:
        r.pop("_count", None)
    if len(rows) > MAX_ROWS:
        house.gave_up("integ.log_flood", rows[MAX_ROWS:],
                      "more flooding loggers than one card each can say")
        rows = rows[:MAX_ROWS]
    return rows


# Core's own words for an update that takes too long, which it logs as a
# warning ("Update of … is taking over 10 seconds", "Updating … took longer
# than the scheduled update interval").
_SLOW_RE = re.compile(r"\btaking (?:over|longer)\b|\btook longer than\b", re.I)


def _warned(house: House, group: dict) -> list[dict]:
    """The shares of one warning, each under the integration it is about:
    ``[{domain, count, first, last, entities, message, logger, ips}]``.

    An integration's own logger names it. Core's entity code logs about
    everybody's entities under its own name (`homeassistant.helpers.entity`,
    `homeassistant.components.sensor`), so there the integration is the one
    the registry says provides the entity the line names, or the one whose
    name the line gives ("Updating demo_printer sensor took longer…"). Any
    other helper's line names what was READ (a template's entity, a
    service's target), which is not what is at fault, so it is nobody's."""
    logger = str(group.get("logger") or "")
    domain = str(group.get("domain") or domain_of_logger(logger))
    entities = {e: c for e, c in (group.get("entities") or {}).items()
                if e in house.registry and isinstance(c, dict)}
    platforms = {str(r.get("platform") or "") for r in house.entities} - {""}
    whole = {**group, "domain": domain, "entities": entities}
    shared = not domain or (
        domain not in platforms
        and any(e.startswith(domain + ".") for e in house.registry))
    if not shared:
        whole["entities"] = {e: c for e, c in entities.items()
                             if _platform(house, e) == domain}
        return [whole]
    if not domain and not logger.startswith("homeassistant."):
        return [whole]              # a library, named as itself
    if not domain and not logger.startswith("homeassistant.helpers.entity"):
        return []
    shares: dict[str, dict] = {}
    for eid, seen in entities.items():
        owner = _platform(house, eid)
        if not owner:
            continue
        # The kept line is the first one logged, which may name another
        # integration's entity: each share says its own.
        s = shares.setdefault(owner, {
            **whole, "domain": owner, "count": 0, "first": seen["first"],
            "last": seen["last"], "entities": {},
            "message": _ENTITY_ID_RE.sub(eid, str(group.get("message") or ""))})
        s["count"] += int(seen["count"])
        s["first"] = min(s["first"], seen["first"])
        s["last"] = max(s["last"], seen["last"])
        s["entities"][eid] = seen
    if shares:
        return list(shares.values())
    named = platforms & set(re.findall(r"[a-z0-9_]+", str(
        group.get("message") or "").lower()))
    return [{**whole, "domain": named.pop()}] if len(named) == 1 else []


def _warning_said(house: House, top: dict) -> str:
    """What the repeated line means, where that is known. The line itself is
    in the row's Details."""
    message = str(top.get("message") or "")
    if _SLOW_RE.search(message):
        return "its updates are taking longer than they should"
    return house_words.known_log_meaning(message)


def log_warnings(snap: dict, now: float) -> list[dict]:
    """An integration repeating a warning all day: one row per integration.

    `log_flood`'s shape under a higher bar. The errors are its rows and are
    never counted here."""
    from .devices import SELF_PLATFORMS  # noqa: PLC0415
    house = House(snap)
    summary = snap.get("core_log") or {}
    hours = int(summary.get("hours") or WINDOW_H)
    owners: dict[str, list[dict]] = {}
    unplaced = 0
    for g in summary.get("warnings") or ():
        if not isinstance(g, dict) or \
                int(g.get("count") or 0) <= WARN_LINE_MIN:
            continue
        shares = _warned(house, g)
        unplaced += 0 if shares else int(g["count"])
        for share in shares:
            domain, logger = share["domain"], str(share.get("logger") or "")
            if domain in SELF_PLATFORMS or \
                    logger.split(".")[0] in SELF_PLATFORMS:
                continue
            owners.setdefault(domain or logger.split(".")[0], []).append(share)
    if unplaced > WARN_MIN:
        house.gave_up("integ.log_warnings", [{
            "entity_id": "",
            "text": f"Home Assistant logged {unplaced} repeated warnings"}],
            "the lines name no integration brAIn can tell", kind="explained")
    rows = []
    for owner, shares in owners.items():
        shares.sort(key=lambda g: -int(g["count"]))
        top, total = shares[0], sum(int(g["count"]) for g in shares)
        if total <= WARN_MIN:
            continue
        domain = str(top.get("domain") or "")
        who = _integration_name(snap, domain, str(top.get("logger") or ""))
        about: dict[str, int] = {}
        for share in shares:
            for eid, seen in share["entities"].items():
                about[eid] = about.get(eid, 0) + int(seen["count"])
        named = sorted(about, key=lambda e: (-about[e], e))
        entity = named[0] if len(named) == 1 else ""
        device = ""
        if not named:
            device, entity = _device_named(house, top)
        why = passing({"first": min(g["first"] for g in shares),
                       "last": max(g["last"] for g in shares)}, now)
        if why:
            house.gave_up("integ.log_warnings", [{
                "entity_id": entity,
                "text": f"{who} logged {total} warnings"}],
                why, kind="transient")
            continue
        if entity and not house.should_report(entity, "integ.log_warnings"):
            continue
        meaning = _warning_said(house, top)
        detail = (f"{who} logged the same warning {total} times in the last "
                  f"{hours} hours" if len(shares) == 1 else
                  f"{who} logged {total} warnings in the last {hours} hours, "
                  f"the same {len(shares)} lines over and over")
        detail += f": {meaning}." if meaning else "."
        if named:
            detail += (" They are about "
                       + join_names([house.label(e) for e in named], limit=4)
                       + ".")
        elif device:
            detail += f" They are about {device}."
        detail += (" A warning is not a failure, so nothing may be broken "
                   "yet; brAIn stops saying this when it stops logging it.")
        rows.append({
            "text": (f"{spell_integration(domain) if domain else who} is "
                     "logging the same warning over and over"),
            "detail": detail,
            "fix": "",
            "severity": "info",
            "fixable": False,
            "entity_id": entity,
            # The line as it stands, addresses and ids already taken out.
            "technical": [f"The line: {top.get('message')}"[:180]],
            **({} if entity else {"integration": domain} if domain else {}),
            "_count": total,
        })
    rows.sort(key=lambda r: -r["_count"])
    for r in rows:
        r.pop("_count", None)
    if len(rows) > MAX_ROWS:
        house.gave_up("integ.log_warnings", rows[MAX_ROWS:],
                      "more integrations repeating a warning than one card "
                      "each can say")
        rows = rows[:MAX_ROWS]
    return rows


INTEGRATIONS = "Integrations"

CHECKS = [
    {"id": "integ.log_flood", "area": "integrations", "title": "Integrations repeating an error",
     "source_title": INTEGRATIONS, "needs": ("core_log",), "run": log_flood},
    {"id": "integ.log_warnings", "area": "integrations", "title": "Integrations repeating a warning",
     "source_title": INTEGRATIONS, "needs": ("core_log", "registry"), "run": log_warnings},
]
