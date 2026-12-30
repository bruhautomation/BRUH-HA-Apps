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
reports is asked about once, by `server._mute_offer_pass`: hear about them
again, or go on ignoring them. It is about the reports standing now (`standing`,
what the rule's last run was kept from filing): it names the things that
matter, why, and what each answer does, and is written again while it waits. Nothing is asked while
everything on them is something the household silenced or that is often off.
Never one that came with a reason, which is the answer already, never twice,
and never while another such question waits.

Nothing here raises: a record that cannot be read or written loses a count,
and must never lose a report or stop a pass.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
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
# How many reports of one rule are kept whole for the question about its mute.
# A rule holding more is a flood, not a list to bring back: it is not asked
# about, because the number of cards could not be said.
MAX_STANDING = 60
MAX_LIFTED = 20
MAX_WHY = 400
# "Often off": this many times in the window it stopped answering for an hour
# or more and came back by itself. The stretch it is in now is not counted.
OFTEN_OFF_TIMES = 3
OFF_LEAST_S = 3600
OFF_WINDOW_H = 10 * 24
# How many of the things that matter a question names.
MAX_NAMED = 3
MAX_WHY_NOW = 110
# What a question quotes: the words of one earlier report, the reason given
# for it, and the room a card's detail leaves them (`findings_store.MAX_DETAIL`
# less the quotation marks and "You said").
MAX_EXAMPLE = 90
MAX_REASON = 160
MAX_ROOM = 580
# Where a mute is lifted, in the panel's own words (`today.FILTER_LABELS`).
RESTORE = "open History, choose You ignored and press Restore."
# How the question starts, and its two answers, each named by what it does
# (`answers.MUTE_ANSWERS` spells them too: that module is a leaf).
AGAIN = "Hear about "
YES, NO = "Tell me again", "Keep it quiet"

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
            "why_by": "", "undated": False, "held": 0, "last_held": 0,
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


def _standing_file() -> Path:
    return STORE.with_name("mutes-standing.json")


def _read_standing() -> dict:
    try:
        data = json.loads(_standing_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def standing(source: str) -> list[dict]:
    """The rows a muted rule's latest run was kept from filing, or [] when
    there were more than `MAX_STANDING`."""
    rows = _read_standing().get(source)
    return [r for r in rows if isinstance(r, dict)] \
        if isinstance(rows, list) else []


def _keep_standing(rows: list[dict], known: set[str]) -> None:
    """Keep these rows as what each of their rules is holding now. A file of
    its own, written only when that changed: the record beside it changes on
    every pass, and the rows are the bulk of the two."""
    if not STORE.parent.is_dir():
        return
    now: dict[str, list[dict]] = {}
    for row in rows:
        now.setdefault(str(row["source"]), []).append(
            {k: v for k, v in row.items() if not str(k).startswith("_")})
    was = _read_standing()
    new = {**{s: r for s, r in was.items() if s in known},
           **{s: r if len(r) <= MAX_STANDING else [] for s, r in now.items()}}
    # As the file would hold them, so a tuple is no change.
    if json.loads(json.dumps(new, default=str)) != was:
        try:
            atomic_write.write_text(_standing_file(),
                                    json.dumps(new, default=str))
        except OSError as exc:
            log.info("could not write what the muted rules hold: %s", exc)


def held(rows, now: float | None = None) -> None:
    """These rows of muted rules were kept off the list."""
    now = time.time() if now is None else float(now)
    rows = [r for r in rows or () if isinstance(r, dict) and r.get("source")]
    if not rows:
        return
    with _LOCK:
        data = _read()
        _keep_standing(rows, set(data["muted"]) | set(data["lifted"]))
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
            rec.pop("last", None)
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
    n = int(rec.get("held") or 0)
    count = (f"{numfmt.count(n, 'report')} held back"
             + (f" since {day}" if rec.get("undated") else "")
             + f", the latest {_when(rec['last_held'], now)}"
             if n and rec.get("last_held") else "no report held back yet")
    why = note_author.quoted(rec.get("why"), str(rec.get("why_by") or ""))
    return " \u00b7 ".join([since, count] + ([why] if why else []))


def due(rec: dict, now: float) -> bool:
    """Whether to ask, once, if a mute is still wanted: given long ago, with
    no reason, and hiding reports now. A question that closed by itself,
    because nothing it asked about was left, was never answered: it may be
    asked again once `NEW_AGAIN_S` has passed."""
    asked = rec.get("asked") or {}
    if rec.get("why") or not int(rec.get("held") or 0) or (
            asked and now - float(asked.get("over") or now) < NEW_AGAIN_S):
        return False
    days = UNDATED_DAYS if rec.get("undated") else LONG_DAYS
    return (now - float(rec.get("at") or now) >= days * 86400
            and now - float(rec.get("last_held") or 0) <= STILL_HOLDING_S)


def quoted(words, limit: int) -> str:
    """A report's own words in quotation marks, at most ``limit`` of them.
    A name it quotes itself keeps single ones, so the outer pair is whole."""
    words = textclip.clip(" ".join(str(words or "").split()).rstrip("."), limit)
    return "\u201c" + words.translate({0x201c: "\u2018", 0x201d: "\u2019"}) + "\u201d"


def reason_given(wrong: dict, limit: int) -> str:
    """The rest of a sentence saying a report was marked wrong: the reason
    that came with it, as whoever worded it, or that there was none."""
    note = textclip.clip(" ".join(str(wrong.get("note") or "").split())
                         .rstrip("."), max(20, min(limit, MAX_REASON)))
    if not note:
        return ", and no reason was given."
    by = str(wrong.get("said_by") or "")
    return (". " if by in note_author.KINDS else ": ") \
        + note_author.quoted(note, by) + "."


def often_off(series, now: float) -> bool:
    """Whether a thing's raw history (``[[stamp, state], ...]``, oldest first)
    shows it going quiet for an hour or more and coming back by itself, again
    and again: a laptop, a lamp switched off at the wall."""
    from checks._util import parse_ts  # noqa: PLC0415 — a heavy package
    times, since = 0, None
    for row in series or ():
        at = parse_ts(row[0])
        if at is None or at > now:
            continue
        if str(row[1] or "").lower() == "unavailable":
            since = at if since is None else since
        else:
            times += since is not None and at - since >= OFF_LEAST_S
            since = None
    return times >= OFTEN_OFF_TIMES


_FIGURES = re.compile(r"\d[\d.,]*\d|\d")


def _names(names: list[str], limit: int) -> str:
    shown = names[:limit]
    if len(names) > limit:
        shown.append(f"{len(names) - limit} more")
    return " and ".join([", ".join(shown[:-1]), shown[-1]]
                        if len(shown) > 1 else shown)


def things_of(card: dict) -> list[str]:
    """The entities a report is about: the ones it lists, else its own."""
    listed = [i for i in card.get("items") or () if "." in str(i)]
    return listed or [e for e in (card.get("entity_id"),) if e]


def _why_now(card: dict, eid: str) -> str:
    """What a report says is wrong with one thing on it: the figure beside it
    on a list, else the report's own sentence and the first of its account,
    where that has a figure the sentence has not."""
    if eid and len(things_of(card)) > 1:
        said = next((str(ev.get("value") or "") for ev in card.get("evidence")
                     or () if isinstance(ev, dict) and ev.get("entity") == eid), "")
        if said:
            return said
    title = str(card.get("headline") or card.get("claim") or card["text"])
    first = " ".join(str(card.get("detail") or "").split()).split(". ")[0]
    whole = f"{title.rstrip('.')} ({first.rstrip('.')})"
    figures = set(_FIGURES.findall(first))
    if (figures or not first) and figures <= set(_FIGURES.findall(title)):
        return title.rstrip(".")
    return whole if first and len(whole) <= MAX_WHY_NOW else \
        textclip.clip(title.rstrip("."), MAX_WHY_NOW)


def _fit(why: str, limit: int) -> str:
    """At most ``limit`` of a thing's own sentence: whole readings of it
    where it lists several, else cut at a word."""
    head = why[:limit]
    return why if len(why) <= limit else head[:head.rfind("; ")] \
        if "; " in head else textclip.clip(why, limit)


def question(name: str, rec: dict, now: float, cards: list[dict], *,
             called, quiet: dict[str, str] | None = None,
             wrong: dict | None = None) -> dict | None:
    """The one question about a long mute, as a findings row, or None when
    nothing on the reports it holds matters.

    ``cards`` is what a Yes would file now (`findings_store.add_many(dry=)`),
    ``called`` names an entity, and ``quiet`` is ``{entity: why}`` for the
    things nobody wants to hear about. ``wrong`` is the newest Wrong the
    household gave a report of this kind (`past_answers.newest_wrong`): what
    was said about that report, which is no reason for the mute (one with a
    reason is never asked about).
    """
    quiet = quiet or {}
    whys: dict[str, str] = {}
    aside: dict[str, str] = {}
    for card in cards:
        things = things_of(card)
        if not things:
            whys.setdefault("", _why_now(card, ""))
        loud = [eid for eid in things if eid not in quiet]
        if len(things) > 1 and loud and len({called(e) for e in things}) == 1:
            # Several readings of one thing are one thing to be told about.
            whys.setdefault(called(loud[0]), _why_now(card, ""))
            continue
        for eid in things:
            if eid in quiet:
                aside.setdefault(called(eid), quiet[eid])
            elif called(eid) not in whys:
                said = _why_now(card, eid)
                whys[called(eid)] = said if len(things) == 1 \
                    else f"{called(eid)}: {said}"
    if not whys:
        return None
    matter = [n for n in whys if n]
    one = len(cards) == 1
    then = (f"\u201c{YES}\u201d brings back {'this card' if one else f'these {len(cards)} cards'} "
            "and later reports like "
            f"{'it' if one else 'them'}. \u201c{NO}\u201d keeps them "
            "off, and brAIn will not ask again. To change it later, "
            + RESTORE)
    off = (f"Reports of \u201c{name}\u201d were turned off "
           + ("before " if rec.get("undated") else "on ")
           + numfmt.day(rec.get("at"), now=now)
           + (f" by {rec['by']}" if rec.get("by") else "") + ".")
    shown = list(whys.values())[:MAX_NAMED]
    # What the date and the two answers leave, shared out.
    limit = max(60, (MAX_ROOM - len(off) - len(then) - 80) // len(shown))
    why = ("brAIn asks because the rule is holding back "
           + ("a card" if one else f"{len(cards)} cards") + " now: "
           + "; ".join(_fit(w, limit) for w in shown)
           + (f"; and {len(whys) - MAX_NAMED} more"
              if len(whys) > MAX_NAMED else "") + ".")
    left = [a for a in aside if a not in whys]
    also = said = ""
    if left:
        also = (f"The {'card' if one else 'cards'} also "
                f"cover{'s' if one else ''} "
                + _names([f"{a} ({aside[a]})" for a in left], MAX_NAMED) + ".")
    if wrong:
        said = (f"On {numfmt.day(wrong.get('at'), now=now)}, "
                f"{quoted(wrong.get('text'), MAX_EXAMPLE)} was marked wrong")
        said += reason_given(wrong, MAX_REASON)
    parts = [off, why]
    for extra in (also, said):
        if extra and len(" ".join([*parts, extra, then])) <= MAX_ROOM:
            parts.append(extra)
    return {
        "text": f"{AGAIN}\u201c{name}\u201d again?",
        "claim": f"{AGAIN}" + (_names(matter, MAX_NAMED) if matter
                              else f"\u201c{name}\u201d") + " again?",
        "detail": " ".join([*parts, then]),
        "kind": "question", "severity": "info", "stakes": "low",
        "fixable": False, "entity_id": "", "evidence": [],
    }


def note_asked(source: str, ts: int, text: str, now: float,
               quiet: dict | None = None) -> None:
    """The question about this mute was filed, which happens once. ``quiet``
    is what it left out and why, for the same question said again later."""
    with _LOCK:
        data = _read()
        rec = data["muted"].get(source)
        if rec is None:
            return
        rec["asked"] = {"at": int(now), "ts": int(ts), "text": str(text)[:400],
                        "quiet": dict(quiet or {})}
        _write(data)


def question_over(source: str, now: float) -> None:
    """The question about this mute closed by itself, unanswered."""
    with _LOCK:
        data = _read()
        asked = (data["muted"].get(source) or {}).get("asked")
        if isinstance(asked, dict):
            asked["over"] = int(now)
            _write(data)


def asked_about(finding: dict) -> str:
    """The rule this question was about, or "" for any other row: by the
    id it was filed under, then by the text it was filed with. Never by how
    the text is worded: a Yes to a question nothing recognises lifts nothing.
    """
    ts, text = finding.get("ts"), str(finding.get("text") or "")
    data = _read()
    asked = [(source, rec["asked"]) for part in ("muted", "lifted")
             for source, rec in data[part].items()
             if isinstance(rec.get("asked"), dict)]
    return next((s for s, a in asked if ts and a.get("ts") == ts),
                next((s for s, a in asked if text and a.get("text") == text), ""))


__all__ = ["LONG_DAYS", "NEW_AGAIN_S", "RESTORE", "STILL_HOLDING_S",
           "STORE", "UNDATED_DAYS", "asked_about", "due", "given", "held",
           "lifted", "note_asked", "often_off", "put_back", "question",
           "question_over", "quoted",
           "reason_given", "records", "said",
           "standing", "things_of"]
