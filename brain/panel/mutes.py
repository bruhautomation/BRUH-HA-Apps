"""What a mute has done since it was given: who gave it, when, why, and how
many reports it has kept off the list.

`settings_store.muted_sources` is the list of rules nobody wants to hear
from, and `triage.gate` drops their rows at the door. That left a mute with
no date and no count, so one pressed in a bad week went on hiding real
reports for months and nothing on any screen said so. This is the record
beside that list, never in place of it: the setting decides what is muted,
and a rule with no record here is muted all the same.

A report still standing is dropped again on every pass, so a report counts
once while it stands and once more when it comes back after a gap
(`NEW_AGAIN_S`), never once a pass.

And one question. A mute given long ago (`LONG_DAYS`) that is still hiding
reports is asked about once, by `server._mute_offer_pass`: raise them
again, or go on ignoring them. Never one that came with a reason, which is
the answer already, and never twice.

Nothing here raises: a record that cannot be read or written loses a count,
and must never lose a report or stop a pass.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from pathlib import Path

import atomic_write
import note_author
import numfmt
import textclip

log = logging.getLogger("brain.mutes")

STORE = Path(os.environ.get("BRAIN_MUTES", "/data/mutes.json"))
LONG_DAYS = 60
# A mute from before brAIn kept dates: how old it really is nobody can say,
# so it is asked about once it has been seen hiding reports this long.
UNDATED_DAYS = 14
# A report not seen for this long and then seen again came back. Past a week,
# so a card refreshed weekly does not count its one report every time.
NEW_AGAIN_S = 8 * 86400
# "Is hiding reports" is now, not once: the last one held is this recent.
STILL_HOLDING_S = NEW_AGAIN_S
MAX_KEYS = 200
MAX_LIFTED = 20
MAX_WHY = 400
MAX_LAST = 160
ASK_PREFIX = "Raise "

_LOCK = threading.Lock()


def _read() -> dict:
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    return {part: {str(k): v for k, v in (data.get(part) or {}).items()
                   if isinstance(v, dict)}
            if isinstance(data.get(part), dict) else {}
            for part in ("muted", "lifted")}


def _write(data: dict) -> None:
    if not STORE.parent.is_dir():
        return
    try:
        atomic_write.write_json(STORE, data)
    except OSError as exc:
        log.info("could not write what the muted rules held: %s", exc)


def _trim(aside: dict) -> None:
    for old in list(aside)[:-MAX_LIFTED]:
        del aside[old]


def _fresh(now: float, **fields) -> dict:
    return {"at": int(now), "by": "", "why": "", "asked_by_brain": False,
            "why_by": "", "undated": False, "held": 0, "last_held": 0, "last": "",
            "keys": {}, **fields}


def given(source: str, *, by: str = "", why: str = "", why_by: str = "",
          asked_by_brain: bool = False, now: float | None = None) -> None:
    """A rule was muted now: by whom, the reason given with it, and who
    worded that (`note_author`)."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        data = _read()
        data["muted"][source] = _fresh(
            now, by=str(by or "")[:60], asked_by_brain=bool(asked_by_brain),
            why=textclip.clip(" ".join(str(why or "").split()), MAX_WHY),
            why_by=why_by if why else "")
        data["lifted"].pop(source, None)
        _write(data)


def lifted(source: str) -> int:
    """A rule may be raised again. Its record is kept for the Undo. Returns
    the `ts` of the question asked about it, which is moot now, or 0."""
    with _LOCK:
        data = _read()
        rec = data["muted"].pop(source, None)
        if rec is None:
            return 0
        data["lifted"].pop(source, None)
        data["lifted"][source] = rec
        _trim(data["lifted"])
        _write(data)
        return int((rec.get("asked") or {}).get("ts") or 0)


def put_back(source: str) -> None:
    """Undo of `lifted`: the mute is the one it was, with its own date."""
    with _LOCK:
        data = _read()
        rec = data["lifted"].pop(source, None)
        if rec is not None:
            data["muted"][source] = rec
            _write(data)


def records(sources, now: float | None = None,
            dates: dict | None = None) -> dict[str, dict]:
    """The record of every muted rule. One muted before brAIn kept records
    starts one now, dated by ``dates`` (`{source: when its Yes was pressed}`)
    where that is known. One no longer listed is set aside with the lifted
    ones and taken up again if the list has it back: a settings file that
    could not be read once must not cost every mute its date."""
    now = time.time() if now is None else float(now)
    sources = [str(s) for s in sources or ()]
    with _LOCK:
        data = _read()
        old, aside = data["muted"], data["lifted"]
        out = {}
        for source in sources:
            rec = (old.get(source) or aside.pop(source, None)
                   or _fresh(now, undated=True))
            at = int((dates or {}).get(source) or 0)
            if at and rec.get("undated"):
                rec = {**rec, "at": at, "asked_by_brain": True,
                       "undated": False}
            out[source] = rec
        if out != old:
            data["muted"] = out
            aside.update({s: r for s, r in old.items() if s not in out})
            _trim(aside)
            _write(data)
        return out


def held(rows, now: float | None = None) -> None:
    """These rows of muted rules were kept off the list."""
    now = time.time() if now is None else float(now)
    rows = [r for r in rows or () if isinstance(r, dict) and r.get("source")]
    if not rows:
        return
    with _LOCK:
        data = _read()
        for row in rows:
            rec = data["muted"].setdefault(str(row["source"]),
                                           _fresh(now, undated=True))
            said = " ".join(str(row.get("text") or row.get("claim")
                                or "").lower().split())
            key = hashlib.sha256(said.encode("utf-8", "replace")).hexdigest()[:16]
            keys = rec.get("keys") if isinstance(rec.get("keys"), dict) else {}
            if now - float(keys.pop(key, 0) or 0) > NEW_AGAIN_S:
                rec["held"] = int(rec.get("held") or 0) + 1
            keys[key] = int(now)
            rec["keys"] = dict(list(keys.items())[-MAX_KEYS:])
            rec["last_held"] = int(now)
            rec["last"] = textclip.clip(" ".join(str(
                row.get("headline") or row.get("claim") or row.get("text")
                or "").split()), MAX_LAST)
        _write(data)


def _when(ts, now: float) -> str:
    return "today" if now - float(ts) < 86400 else \
        f"{numfmt.span(now - float(ts))} ago"


def said(rec: dict, now: float | None = None) -> str:
    """One line for the screens that list a muted rule: since when, by whom,
    how many reports it has held back, and the reason given."""
    now = time.time() if now is None else float(now)
    day = numfmt.day(rec.get("at"), now=now)
    if rec.get("undated"):
        since = f"Ignored since before {day} (who did it was not kept)"
    else:
        since = f"Ignored since {day}"
        if rec.get("by"):
            since += f" by {rec['by']}"
        if rec.get("asked_by_brain"):
            since += ", with a Yes to brAIn\u2019s question"
    n = int(rec.get("held") or 0)
    count = (f"{numfmt.count(n, 'report')} held back"
             + (f" since {day}" if rec.get("undated") else "")
             + f", the latest {_when(rec['last_held'], now)}"
             if n and rec.get("last_held") else "no report held back yet")
    why = note_author.quoted(rec.get("why"), str(rec.get("why_by") or ""))
    return " \u00b7 ".join([since, count] + ([why] if why else []))


def due(rec: dict, now: float) -> bool:
    """Whether to ask, once, if a mute is still wanted: given long ago, with
    no reason, and hiding reports now."""
    if rec.get("asked") or rec.get("why") or not int(rec.get("held") or 0):
        return False
    days = UNDATED_DAYS if rec.get("undated") else LONG_DAYS
    return (now - float(rec.get("at") or now) >= days * 86400
            and now - float(rec.get("last_held") or 0) <= STILL_HOLDING_S)


def question(name: str, rec: dict, now: float) -> dict:
    """The one question about a long mute, as a findings row."""
    day = numfmt.day(rec.get("at"), now=now)
    since = f"since before {day}" if rec.get("undated") else f"since {day}"
    n = int(rec.get("held") or 0)
    return {
        "text": f"{ASK_PREFIX}\u201c{name}\u201d again?",
        "claim": (f"You have ignored \u201c{name}\u201d {since}, and brAIn has "
                  f"held back {numfmt.count(n, 'report')} from it. Raise them "
                  "again?"),
        "detail": ((f"The latest one held back, {_when(rec['last_held'], now)}: "
                    f"\u201c{str(rec['last']).rstrip('.')}\u201d. "
                    if rec.get("last") else "")
                   + "Yes lets brAIn raise this rule\u2019s reports again, "
                   "starting with what it still finds. No keeps ignoring "
                   "them, and brAIn will not ask again."),
        "kind": "question", "severity": "info", "stakes": "low",
        "fixable": False, "entity_id": "", "evidence": [],
    }


def note_asked(source: str, ts: int, text: str, now: float) -> None:
    """The question about this mute was filed, which happens once."""
    with _LOCK:
        data = _read()
        rec = data["muted"].get(source)
        if rec is None:
            return
        rec["asked"] = {"at": int(now), "ts": int(ts), "text": str(text)[:400]}
        _write(data)


def asked_about(finding: dict) -> str:
    """The rule this question was about, or "" for any other row."""
    ts, text = finding.get("ts"), str(finding.get("text") or "")
    if not text.startswith(ASK_PREFIX):
        return ""
    data = _read()
    asked = [(source, rec["asked"]) for part in ("muted", "lifted")
             for source, rec in data[part].items()
             if isinstance(rec.get("asked"), dict)]
    return next((s for s, a in asked if a.get("ts") == ts),
                next((s for s, a in asked if a.get("text") == text), ""))


__all__ = ["ASK_PREFIX", "LONG_DAYS", "NEW_AGAIN_S", "STILL_HOLDING_S",
           "STORE", "UNDATED_DAYS", "asked_about", "due", "given", "held",
           "lifted", "note_asked", "put_back", "question", "records", "said"]
