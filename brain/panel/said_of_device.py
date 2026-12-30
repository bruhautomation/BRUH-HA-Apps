"""What older answers already said about a device: not in use, or broken.

An answer typed today is read once, by the interpreter, and kept as a typed
record on the thing it is about (`corrections.typed_rows`). Answers given
before that were kept as they were typed: a rule on the one check that asked,
or a plain fact, under the house when it named a device and not an entity. The
other checks never saw either.

This reads those as what they say, strictly, and writes nothing: removing the
fact in Knowledge takes its effect away. Only a sentence that opens by saying
that one named thing is not in use counts, or a reason that says of the sensor
its card was about, and of nothing else, that it is broken. "Not in use this
week", "the link in the card is broken" and "not in use by the porch
automation" are none of it. The floors are the readers' own (`House.
owner_set_aside`, `answered_off`): safety, security, food and water are never
set aside.
"""
from __future__ import annotations

import logging
import re

import corrections
import facts_store

log = logging.getLogger("brain.said_of_device")

# Who was typing: a person, on a card, in Knowledge or in a reply. What a run
# or the voice assistant wrote down is not the owner's answer.
OWNERS = frozenset({"homeowner", "person", "correction", "reply", "panel",
                    "user"})
_UNUSED = re.compile(
    r"(?P<what>.+?)\s*(?:\bis|\bare|'s|'re)\s+(?:(?:currently|just)\s+)?"
    r"(?:(?:not|no longer) in use|no longer used|not used|unused|retired|"
    r"decommissioned|not being used)(?:\s+any\s?more)?", re.I)
# Said again under a name (`fact_words.heard`).
_HEARD = re.compile(r"(?P<what>[^:“”]+): the household said “(?P<said>[^”]+)”",
                    re.I)
_THING = frozenset({"it", "this", "that", "the device", "this device"})
_SENTENCE = re.compile(r"[.,;:!()\n…—–]+\s*|\s+(?:and|but|so)\s+", re.I)
# Anything after the first clause that takes some of it back.
_BUT = re.compile(r"\b(?:but|except|unless|until|when|whenever|while|if|"
                  r"again|yet|sometimes|only|still)\b", re.I)

# ``{casefolded name: entity id}`` for every device and entity one thing
# alone is called, as the last checks pass had them (`know`).
_CALLED: dict[str, str] = {}
_ON_DEVICE: dict[str, str] = {}


def _fold(name) -> str:
    return re.sub(r"^(?:the|my|our)\s+", "",
                  " ".join(str(name or "").split()).casefold())


def know(snap: dict) -> None:
    """Keep what this pass's snapshot calls each thing."""
    held: dict[str, set[str]] = {}
    first: dict[str, str] = {}
    on: dict[str, str] = {}
    for row in snap.get("entities") or ():
        eid, dev = str(row.get("entity_id") or ""), str(row.get("device_id") or "")
        if eid and not row.get("disabled_by"):
            on[eid] = dev
            if dev:
                first[dev] = min(eid, first.get(dev, eid))
    for eid, st in (snap.get("states") or {}).items():
        name = _fold(((st or {}).get("attributes") or {}).get("friendly_name"))
        if name:
            held.setdefault(name, set()).add(eid)
    for dev in snap.get("devices") or ():
        name = _fold(dev.get("name_by_user") or dev.get("name"))
        if name and dev.get("id") in first:
            # A device and its main entity often share a name.
            held[name] = {e for e in held.get(name, ())
                          if on.get(e) != dev["id"]} | {first[dev["id"]]}
    called = {name: min(ids) for name, ids in held.items() if len(ids) == 1}
    _CALLED.clear()
    _CALLED.update(called)
    _ON_DEVICE.clear()
    _ON_DEVICE.update(on)


def _unused(text: str, subject: str) -> str:
    """The entity a stored sentence says, for good, is not in use, or ""."""
    text = " ".join(str(text or "").replace("’", "'").split())
    heard = _HEARD.match(text)
    under = _fold(heard["what"]) if heard else ""
    said = heard["said"] if heard else text
    if ("?" in said or corrections.is_report_echo(text)
            or corrections.temporary(said) or corrections.conditional(said)):
        return ""
    clauses = [c.strip() for c in _SENTENCE.split(said) if c.strip()]
    if not clauses or any(_BUT.search(c) for c in clauses[1:]):
        return ""
    hit = _UNUSED.fullmatch(clauses[0])
    if not hit:
        return ""
    what = _fold(hit["what"])
    eid = _CALLED.get(under if what in _THING else what, "")
    if facts_store.subject_kind(subject) != "entity" or subject == "house":
        return eid
    # Filed under one entity: the name has to be that one's, or its device's.
    if what in _THING:
        return subject
    same = eid == subject or eid and _ON_DEVICE.get(eid) \
        and _ON_DEVICE.get(eid) == _ON_DEVICE.get(subject)
    return subject if same else ""


def _rows(now):
    for row in facts_store.export_rows():
        if (str(row.get("source") or "") in OWNERS
                and not facts_store._expired(row, now)):  # noqa: SLF001
            yield row, str(row.get("predicate") or ""), \
                str(row.get("subject") or "house")


def retired(now: float) -> dict[str, dict]:
    """``{entity_id: {"text", "until", "id"}}``: the rule a typed "not in use"
    would be, for each older answer that says so."""
    out: dict[str, dict] = {}
    for row, predicate, subject in _rows(now):
        if predicate and not predicate.startswith(facts_store.EXCEPTION_PREFIX):
            continue
        text = str(row.get("text") or "")
        eid = _unused(text, subject)
        if eid:
            out.setdefault(eid, {"text": text[:corrections.MAX_REASON],
                                 "until": "", "id": str(row.get("id") or "")})
    return out


def broken(now: float) -> dict[str, str]:
    """``{entity_id: the owner's words}`` for each sensor whose own card was
    ended with "this sensor is broken", whichever check or look asked. The
    card's own sensor only: the rule was also written under everything else
    the card named, and says nothing about those."""
    out: dict[str, str] = {}
    try:
        for row, predicate, subject in _rows(now):
            text = str(row.get("text") or "")
            if (predicate.startswith(facts_store.EXCEPTION_PREFIX)
                    and subject.split(".", 1)[0] in ("sensor", "binary_sensor")
                    and corrections.says_sensor_broken(text, bare=False)):
                out.setdefault(subject, text)
    except Exception as exc:  # noqa: BLE001 — unread holds nothing back
        log.debug("could not read the older answers: %s", exc)
    return out
