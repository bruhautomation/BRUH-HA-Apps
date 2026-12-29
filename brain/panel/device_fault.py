"""A fault a device reports about itself, kept on a card of its own.

A house check reports what it can see from outside: one sensor of a machine
has been unavailable for a day. A look reads the machine, finds that sensor
only answers while it runs, and sets the row aside, and with it went the one
report of why the machine is not running: its own error or problem entity.
When a row is set aside, or rewritten on such an entity's reading, the fault
gets a card keyed on the entity that reports it (`owed`, `case_for`). That
card ends when the entity reports no fault (`cleared`, read by
`card_ends.reached_its_end`) and on nothing that happens to the other row.

Only a fault the entity itself states counts: a `problem` binary sensor that
is on, an error or fault sensor that names one (`_WRONG`), a vacuum
or a mower in its error state. A number, a text about the last error and an
entity nobody has heard from say nothing here.
"""
from __future__ import annotations

import re

import findings_store

# The state a card's ending names for "whatever its healthy state is called".
NO_FAULT = "no_fault"
# A blip while a machine starts is not a fault to file.
SETTLED_S = 600
# A row set aside longer ago than this no longer speaks for its device.
RECENT_S = 24 * 3600

_FAULT_ID_RE = re.compile(r"(?:^|_)(?:error|fault|problem|malfunction)"
                          r"(?:_(?:code|state|status|message|reason))?(?:_\d+)?$")
_HISTORY_RE = re.compile(r"(?:^|_)(?:last|previous|total|count|counter)(?:_|$)")
_FINE = frozenset({
    "", "none", "no", "ok", "okay", "good", "normal", "clear", "cleared",
    "inactive", "off", "false", "idle", "ready", "running", "online",
    "standby", "success", "n_a", "na", "null", "empty", "healthy"})
# What an error sensor has to SAY to be believed. Its healthy text is any
# sentence a maker chose ("Nothing to report"), so a word nobody listed is not
# a fault: it files nothing, as before, and it ends no card either. Listed are
# the words that name something wrong, and a bare code (E21, err_42).
_WRONG = (r"(?:error|fault|problem|issue|fail|failed|failure|alarm|malfunction|"
          r"dry|empty|missing|low|full|stuck|jam|jammed|blocked|blockage|clogged|"
          r"trapped|leak|leaking|overheat|overheated|overheating|overload|"
          r"overloaded|broken|damaged|worn|tangled|lost|timeout|disconnected|"
          r"tilted|lifted|offline|undervoltage|overcurrent|short_circuit)s?")
_WRONG_RE = re.compile(rf"(?:^|_){_WRONG}(?=_|$)"
                       r"|(?:^|_)(?:no|not|without)_(?:water|power|connection|"
                       r"connected|responding|working|charging|installed)(?=_|$)"
                       r"|^e(?:rr?)?_?\d+$")
_DENIED_RE = re.compile(
    rf"(?:^|_)(?:no|not|without|zero|0)_(?:\w+?_)??{_WRONG}(?=_|$)")
_OVER_RE = re.compile(r"(?:^|_)(?:cleared|resolved|recovered|fixed|last|nothing)(?=_|$)")
_UNHEARD = frozenset({"unavailable", "unknown", ""})
_MACHINES = ("vacuum", "lawn_mower")


def _token(state) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(state or "").strip().lower()).strip("_")


def _wrong_word(word: str) -> bool:
    return (len(word) <= 60 and word not in _FINE
            and not _OVER_RE.search(word)
            and bool(_WRONG_RE.search(_DENIED_RE.sub("", word))))


def _fine_word(word: str) -> bool:
    return not _wrong_word(word) and (
        word in _FINE or bool(_OVER_RE.search(word) or _DENIED_RE.search(word)))


def says_fault(eid: str, state, klass: str = "") -> bool:
    """Whether this entity, reading ``state``, reports a fault of its own."""
    domain, _, name = str(eid or "").partition(".")
    word = _token(state)
    if word in _UNHEARD:
        return False
    if domain == "binary_sensor":
        return klass == "problem" and word == "on"
    if domain in _MACHINES:
        return word == "error"
    return (domain == "sensor" and bool(_FAULT_ID_RE.search(name))
            and not _HISTORY_RE.search(name) and _wrong_word(word))


def _class_of(eid: str) -> str:
    named = findings_store._names_now().get(eid)
    return str(named.get("class") or "") if isinstance(named, dict) else ""


def cleared(eid: str, live) -> bool:
    """Whether an entity that reported a fault says now that it has none.
    One that is unavailable, or says a word nobody listed, has not."""
    word = _token(live.get("state") if isinstance(live, dict) else None)
    if word in _UNHEARD:
        return False
    if eid.startswith("sensor."):
        return _fine_word(word)
    return not says_fault(eid, word, _class_of(eid))


def lasts(entry: dict) -> bool:
    """Whether a card is one of these: it stays until the entity clears, not
    until a case of its age would leave the list."""
    end = entry.get("clears_when")
    return isinstance(end, dict) and end.get("state") == NO_FAULT


def cause_of(eid: str, device_of: dict, devices: dict, live: dict,
             now: float, *, cited=None) -> str:
    """The entity on ``eid``'s device that reports a fault now and has for
    `SETTLED_S`, or "". ``cited`` keeps it to entities a run read and named.
    An error sensor says more than a problem flag, and that more than a
    machine's own state."""
    device = devices.get(device_of.get(eid) or "") or {}
    found = []
    for member in device.get("members") or ():
        other, what = str(member[0]), str(member[1] if len(member) > 1 else "")
        row = live.get(other)
        if other == eid or not isinstance(row, dict) or (
                cited is not None and other not in cited):
            continue
        klass = _class_of(other) or ("problem" if "(problem)" in what else "")
        if says_fault(other, row.get("state"), klass) and now - \
                findings_store._changed_at(row.get("last_changed")) >= SETTLED_S:
            found.append((("sensor", "binary_sensor").index(other.split(".")[0])
                          if other.split(".")[0] in ("sensor", "binary_sensor")
                          else 2, other))
    return min(found)[1] if found else ""


def owed(rows: list[dict], device_of: dict, devices: dict, live: dict,
         now: float, settled=()) -> list[tuple[dict, str]]:
    """``[(row, cause)]``: the check rows a look has just set aside, or
    rewritten on a reading of the cause, whose device reports a fault no card
    is about. Not where the household settled either of them."""
    told = {str(r.get("entity_id") or "") for r in rows
            if r.get("status") not in ("held", "ignored")}
    out: list[tuple[dict, str]] = []
    taken: set[str] = set()
    for row in rows:
        eid = str(row.get("entity_id") or "")
        said = row.get("triage") if isinstance(row.get("triage"), dict) else {}
        if (not str(row.get("source") or "").startswith("check:")
                or not device_of.get(eid) or eid in settled
                or said.get("verdict") not in ("held", "elevated")
                or said.get("by_record") or said.get("elevated_by_person")
                or now - float(said.get("at") or 0) > RECENT_S):
            continue
        if row.get("status") == "held":
            cited = None
        elif row.get("status") == "open" and row.get("investigation"):
            cited = {str(ev.get("entity") or "") for ev in
                     row.get("evidence") or [] if isinstance(ev, dict)}
        else:
            continue
        cause = cause_of(eid, device_of, devices, live, now, cited=cited)
        if cause and cause not in told | taken and cause not in settled:
            taken.add(cause)
            out.append((row, cause))
    return out


def case_for(row: dict, cause: str, device: str, name: str, live: dict) -> dict:
    """The card about ``cause``. Its words are the entity's own state; the
    step is the run's when the run rewrote the row on this reading."""
    from checks._util import state_words  # noqa: PLC0415
    state = str((live.get(cause) or {}).get("state") or "")
    said = (name if cause.startswith("binary_sensor.")
            else "" if cause.split(".")[0] in _MACHINES else state_words(state))
    if said.casefold().startswith(device.casefold() + " "):
        said = said[len(device):].strip()
    rewritten = row.get("status") == "open"
    about = str(row.get("claim") or row.get("text") or "").rstrip(".")
    claim = f"{device} reports a fault" + (f": {said}" if said else "")
    return {
        "claim": claim, "text": claim, "severity": "warning",
        "detail": (str(row.get("detail") or "") if rewritten else
                   f"\u201c{name}\u201d "
                   + ("says there is a problem" if cause.startswith("binary_")
                      else f"reads {state_words(state)}") + ". brAIn set "
                   f"aside \u201c{about}\u201d, and this is still there."),
        "kind": "problem", "fault": "state", "stakes": "medium",
        "entity_id": cause,
        "fix": (str(row.get("fix") or "") if rewritten and row.get("fix_by")
                else f"Clear the fault on the {device}, the way its own app or "
                     "display says."),
        "evidence": [{"entity": cause, "value": state_words(state), "when": ""}],
        "clears_when": {"entity_id": cause, "state": NO_FAULT}}


def keyed(case: dict, subject: str, device_of: dict, devices: dict,
          live: dict, now: float) -> dict:
    """A new case about a side effect, filed on the cause it cites: the same
    device's own fault."""
    if str(case.get("kind") or "problem") != "problem" or not subject:
        return case
    cited = {str(ev.get("entity") or "") for ev in case.get("evidence") or []
             if isinstance(ev, dict)}
    if says_fault(subject, (live.get(subject) or {}).get("state"),
                  _class_of(subject)):
        return case
    cause = cause_of(subject, device_of, devices, live, now, cited=cited)
    if not cause:
        return case
    return {**case, "entity_id": cause, "fault": "state",
            "clears_when": {"entity_id": cause, "state": NO_FAULT}}


@findings_store._mutates
def put_behind(ts: int, host: int) -> bool:
    """Hold a rewritten row behind the card its cause now has, so one fault
    is one card. It goes back to a look when that card ends
    (`card_ends._free_followers`); a row safety covers stays where it is."""
    import same_look  # noqa: PLC0415
    items = findings_store._load()
    for entry in items:
        if int(entry.get("ts") or 0) != int(ts):
            continue
        if (not findings_store.nobody_has_touched(entry)
                or same_look.floor(entry)):
            return False
        entry["status"] = "held"
        entry["triage"] = findings_store._clean_triage({
            **(entry.get("triage") or {}), "verdict": "held", "behind": host,
            "reason": "The device reports what is wrong itself, and that is "
                      "on your list."})
        findings_store._write(items)
        return True
    return False
