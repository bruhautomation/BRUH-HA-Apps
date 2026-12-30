"""Why brAIn said nothing — one line for every time it decided not to.

Every surface brAIn has reports what it DID: a card, a finding, a
notification, a proposal. None of them can answer the question people
actually ask when something went wrong in silence — *"why didn't you tell
me the garage was open?"* — because the decisions that produced the
silence left nothing behind. A check that gave up because a dozen sensors
looked frozen at once, a report deduped against an answer given in March,
a rule somebody corrected, a producer somebody muted, a message held for
quiet hours, a batch the usage budget would not pay for, a first look
that let a signal go: each was a deliberate choice, made for a reason the
code knew at the time and threw away.

This is where the reason goes. One JSON line per suppression, written by
the code that made it, read back by `GET /api/why` and the
`explain_decision` tool. Four rules.

**The vocabulary is closed** (:data:`KINDS`). A reader keys on it, the
panel words it, and a free-text kind is a second policy nobody can see.

**Nothing here decides anything.** Every writer has already made its
choice; this records it. A trail that also suppressed things would be a
rule hidden inside an audit log.

**"I have no record of seeing it" is an answer, and a different one from
"I decided not to".** :func:`for_subject` returning nothing is the first;
a row is the second, with its reason. The explain path is told which it
has, and a reader of an unreadable file is told that too (`readable`),
because "I could not look" is never "nothing there".

**It is a trail, not a log of every tick.** A paused house holds the same
batch every minute and a muted producer drops the same row every pass, so
an identical `(kind, subject, check, cause)` inside :data:`MERGE_S` is
the same decision and is written once: the row says when brAIn FIRST made
it, which is the instant a person is asking about. A standing decision
(:data:`FOLD_KINDS`) made again past that window folds into its row —
``count``, ``last_seen`` and the reason as it reads now — rather than being
a new line every pass. The cause is the reason less its running figures
(:func:`_cause`): "offline for 5 days" is the decision "offline for 4 days"
was. The
file is capped by line count the way the run journal is, rewritten only well
past the cap, and the newest `KEPT_PER_KIND` of every kind outlive the cap:
the looks alone write more in a week than everything a person answered in a
year, and "you asked brAIn to stop raising these" must still be there.

It never creates its own directory — `/data` exists in the add-on, and a
dev checkout or a test that did not point it somewhere has nowhere it
should be writing (`facts_store.writable`'s rule) — and it never raises:
every caller is in the middle of deciding something else.

Stdlib only, plus `atomic_write`.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time

import atomic_write
import triage

log = logging.getLogger("brain.decisions")

TRAIL_FILE = os.environ.get("BRAIN_DECISIONS_FILE", "/data/decisions.jsonl")
MAX_LINES = 2000
KEPT_PER_KIND = 150
# The same decision about the same thing inside this window is one row.
MERGE_S = 3600
MAX_REASON = 300
MAX_SUBJECT = 255
MAX_ENTITIES = 12

# What each kind of silence is, in the words a person reads. The keys are
# the vocabulary; `explain` and the panel render the values.
KINDS = {
    "cap": "a check gave up: too many at once to mean anything",
    "drift": "the reading was in line with the season or the weather "
             "moving, not one device",
    "claimed": "another of brAIn's checks reports it, with the better fix",
    "explained": "something in the house accounts for it",
    "dedupe": "it had already been answered",
    "exception": "you said this is not a problem here",
    "mute": "you asked brAIn to stop raising these",
    "shadow": "the rule that found it is still on trial",
    "no_target": "no notification service is set",
    "notify_quiet": "below your notification floor, so it went to the list "
                    "only",
    "quiet_hold": "held until the morning",
    # The dispatcher's two ways of not sending now (`dispatch.py`), each with
    # the reason it gave.
    "dispatch_list": "brAIn judged it could wait on the list without a "
                     "message",
    "dispatch_hold": "brAIn held the message for a better time",
    "hold_over": "a held message was not needed any more when it came due",
    "said_before": "a phone was already told about this in the last week, "
                   "and nothing about it is worse",
    "gate_hold": "brAIn was not allowed to spend a run on it then",
    "look_ignore": "brAIn looked and let it go",
    "look_watch": "brAIn looked and decided to watch it",
    # An answer code did not take: its length of time is not the measured one
    # (`began`), or it said nothing about the device (`rule_record`).
    "look_refused": "brAIn looked, and what it wrote was not used",
    # A report filed again with the states of the look that answered it
    # (`same_look`), so no second look was spent on it.
    "look_same": "brAIn had already looked at this, and nothing about it "
                 "has changed since",
    "look_normal": "brAIn has looked at this before and found it normal, and "
                   "this is no more than it saw then",
    # A live reading let go before any look (#2043): inside the entity's
    # own usual range, or no further out than moves earlier looks let go.
    "usual": "when brAIn compared it, the reading was close enough to its "
             "usual",
    "dismissed": "brAIn's earlier looks let a move this far go, more "
                 "than once",
    # A probe cycling around the limit its automation switches a plug at
    # (`server._controlled_hold`).
    "controlled": "an automation is holding this reading near its limit",
    "held": "looked at, and held back from the list",
    # A row from a rule the household has mostly marked Wrong, held with
    # that record as its reason when no look kept it (`rule_record.holds`).
    "record": "you marked most of this rule's reports wrong, so brAIn held "
              "this one back until it gets worse or names something new",
    # A check whose own record stands it down (`House.stand_down`): the
    # reason carries the count of Wrongs that did it.
    "stand_down": "you marked this rule's recent reports wrong and agreed "
                  "with none, so brAIn raises it less",
    # "Don't remind me" on a check's card: held until its report changes.
    "hold": "you asked not to be reminded, so brAIn holds it until "
            "something about it changes",
    # The other end of such an answer: what kept the thing quiet is over.
    "answer_over": "an answer of yours that kept this quiet came to an end",
    # A log error that has stopped, or whose integration is working now: a
    # reconnect around a restart is not a problem to file.
    "transient": "a passing error: what it was about is working now",
    # What brAIn did to its own To Do items, each with an Undo there.
    "chore_joined": "two To Do items about one device were made one",
    "chore_closed": "brAIn closed a To Do item nobody had to do any more",
    # Not a silence about something wrong — the answer to "did you look at
    # X": every check in that part of Home Assistant looked and found
    # nothing. One row per area per day (the date is in the reason).
    "checked": "brAIn looked and found nothing wrong",
    # The opposite answer to the same question: some or all of the checks
    # in that part of Home Assistant could not look (a read failed), so
    # "nothing wrong" would be a claim nobody made.
    "unchecked": "brAIn could not check this properly: a read it needed "
                 "failed",
}

LOOK_KINDS = frozenset({"look_ignore", "look_watch"})

# The decisions that are STANDING answers rather than events: a re-report
# the settled ledger swallowed, a rule somebody corrected, a muted
# producer, a rule on trial, a check that gave up or explained a reading.
# Each checks pass makes the same one again about the same row — ten
# lines a day saying "you said you had fixed it" about one finding, which
# is a trail nobody can read past the first screen. So an identical one past `MERGE_S` FOLDS into the row
# already there: `count` goes up and `last_seen` moves, while `ts` stays the
# first time, which is still the instant a person asks about. A hold, a
# look's verdict or a notification decision is an event at a time and is
# written again past the window, as before.
FOLD_KINDS = frozenset({"dedupe", "exception", "mute", "shadow", "cap",
                        "hold", "stand_down", "answer_over",
                        "drift", "claimed", "explained", "checked",
                        "unchecked", "transient", "usual", "dismissed",
                        "controlled", "look_same", "look_normal"})

# A reason names what decided it, with the figures of that moment in it: a day
# count, a reading, a tally. Each made one unchanged decision a new row every
# time it moved. Only a number in a shape known to run is one: a length of time
# (one figure whatever its unit, so "47 hours" and "2 days" are the same), a
# clock time, a number with a unit, what something "reads", "6 of 9", and a
# count where a sentence puts one ("marked 3 reports", "the last 4 nights").
# Any other is part of the cause ("garage door 2", "zone 3", "error 401"), and
# so are a date and whatever stands in quotes.
_FIGURE_RE = re.compile(
    r"(?P<keep>\u201c[^\u201d]*\u201d|\"[^\"]*\""
    r"|\b\d{4}-\d\d-\d\d\b"
    r"|\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b"
    r"(?: \d{4}\b)?)"
    r"|(?<![\w.:,-])(?:"
    r"(?P<read>[Rr]eads?|[Rr]eading|a usual|(?:is|was|now) at) (?=[-\u2212+]?\d)"
    r"[-\u2212+]?\d+(?:[.,]\d+)?(?: ?(?:%|\u00b0[CFK]?))?(?![\w:]|\.\d)"
    r"|[-\u2212+]?\d+(?:[.,]\d+)?(?:"
    r" (?:second|minute|hour|day|night|week|month|time|spread)s?\b| ?(?:am|pm)\b"
    r"| ?%| ?\u00b0[CFK]?\b| ?(?:kWh|Wh|kW|mW|W|kV|mV|V|mA|A|Hz|kHz|MHz|ppm|ppb"
    r"|lx|lm|hPa|mbar|kPa|Pa|psi|dBm?|kB|MB|GB|TB|Mbit/s|Mbps|kbps|mm|cm|km|kg"
    r"|ml|mL|km/h|mph|m/s|degrees)(?![\w/]))"
    r"|\d{1,2}:\d\d(?::\d\d)?(?: ?[ap]m\b)?"
    r"|(?P<of>\d+ of (?:\d+\b|(?=(?:this|these|its|their|the last)\b)))"
    r"|(?P<pre>(?i:the|the last|last|past|these|those|its|marked|answered|has|have"
    r"|had|found|with|for|about|only|over|under|all|and|another|more than"
    r"|at least|up to|[a-z]+['\u2019]s) )?"
    r"(?P<n>\d+) (?!(?:second|minute|hour|day|night|week|month|time)s?\b)"
    r"(?P<noun>[a-z]{3,}))")
# The words that agree with a count.
_AGREES = {"are": "is", "were": "was", "have": "has", "ones": "one"}


def _cause(reason: str) -> str:
    """``reason`` with every running figure as one mark, and the words that
    agree with a count in one form: what the decision was made on."""
    found = False
    reason = str(reason or "")

    def one(m: re.Match) -> str:
        nonlocal found
        if m["keep"] is not None:
            return m[0]
        if m["n"]:
            # A count agrees with its noun, and opens the sentence or a clause
            # or follows a word that takes one: "door 1 open" does neither.
            noun, before = m["noun"], reason[:m.start()].rstrip()
            if (noun.endswith("s") == (m["n"] == "1")
                    or noun.startswith("error")
                    or not (m["pre"] or not before or before[-1] in ".,;:(\u2014")):
                return m[0]
            found = True
            return f"{m['pre'] or ''}# {noun.rstrip('s')}"
        found = True
        return f"{m['read']} #" if m["read"] else "# of " if m["of"] else "#"
    out = _FIGURE_RE.sub(one, reason)
    return " ".join(_AGREES.get(w, w) for w in out.split()) if found else out


_LOCK = threading.Lock()
# `(kind, subject, check, cause)` -> when it was last written, and the reason
# it was written with. In memory: a restart writes the decision once more,
# which is one line and the honest answer to "it was still being made after
# the restart".
_RECENT: dict[tuple, tuple[float, str]] = {}
_RECENT_MAX = 4000
# How many lines the last compaction left: with every kind at its floor that
# is past MAX_LINES, and measured from there one append is still an append.
_COMPACTED = [0]


def _parent_exists() -> bool:
    parent = os.path.dirname(TRAIL_FILE) or "."
    return os.path.isdir(parent)


def _clean(row: dict, now: float) -> dict | None:
    kind = str(row.get("kind") or "")
    if kind not in KINDS:
        return None
    subject = str(row.get("subject") or "").strip()[:MAX_SUBJECT]
    entities = []
    for eid in row.get("entities") or ():
        eid = str(eid or "").strip()[:MAX_SUBJECT]
        if eid and eid not in entities and len(entities) < MAX_ENTITIES:
            entities.append(eid)
    if subject and subject not in entities and "." in subject:
        entities.insert(0, subject)
        entities = entities[:MAX_ENTITIES]
    out = {
        "ts": int(row.get("ts") or now),
        "kind": kind,
        "subject": subject,
        "check": str(row.get("check") or "").strip()[:96],
        "reason": " ".join(str(row.get("reason") or "").split())[:MAX_REASON],
    }
    if entities:
        out["entities"] = entities
    text = " ".join(str(row.get("text") or "").split())[:MAX_REASON]
    if text:
        out["text"] = text
    source = str(row.get("source") or "").strip()[:64]
    if source:
        out["source"] = source
    # The checks a "checked" row covers, so asking about one of them by id
    # finds the area's row.
    checks = [str(c).strip()[:96] for c in row.get("checks") or () if c][:40]
    if checks:
        out["checks"] = checks
    return out


def note_many(rows, now: float | None = None) -> int:
    """Append a batch of decisions. Returns how many lines were written.

    Never raises. A row with a kind outside :data:`KINDS` is dropped —
    an unknown word is a reader that cannot say what happened — and an
    identical decision written inside :data:`MERGE_S` is not written again.
    """
    now = time.time() if now is None else float(now)
    try:
        cleaned = [c for c in (_clean(r, now) for r in rows or ()
                               if isinstance(r, dict)) if c]
    except Exception as exc:  # noqa: BLE001 — accounting never fails a caller
        log.debug("could not read the decisions handed over: %s", exc)
        return 0
    if not cleaned or not _parent_exists():
        return 0
    fresh = []
    with _LOCK:
        for row in cleaned:
            key = _key(row)
            last, said = _RECENT.get(key) or (None, "")
            # A standing one whose figures moved brings its row up to date.
            if last is not None and now - last < MERGE_S and (
                    said == row["reason"] or row["kind"] not in FOLD_KINDS):
                continue
            _RECENT[key] = (now, row["reason"])
            fresh.append(row)
        if len(_RECENT) > _RECENT_MAX:
            for key in sorted(_RECENT, key=_RECENT.get)[:len(_RECENT) // 4]:
                del _RECENT[key]
        if not fresh:
            return 0
        try:
            if _fold(fresh, now):
                return len(fresh)
            with open(TRAIL_FILE, "a", encoding="utf-8") as fh:
                for row in fresh:
                    fh.write(json.dumps(row, separators=(",", ":")) + "\n")
            if _count_lines() > max(MAX_LINES, _COMPACTED[0]) + MAX_LINES // 4:
                _rewrite(_capped(_read_all()))
        except OSError as exc:
            log.debug("could not write the decision trail: %s", exc)
            return 0
    return len(fresh)


def _key(row: dict) -> tuple:
    """What makes two rows one decision. A look's own words are its verdict,
    so they are compared as written."""
    reason = row.get("reason") or ""
    return (row.get("kind"), row.get("subject") or "", row.get("check") or "",
            reason if row.get("kind") in LOOK_KINDS else _cause(reason))


def _capped(rows: list[dict]) -> list[dict]:
    """The newest `KEPT_PER_KIND` of each kind, and the newest of the rest
    up to `MAX_LINES`, in the order they were written. Newest by when a
    decision was last made: one still being made today is not an old one."""
    if len(rows) <= MAX_LINES:
        return rows
    newest = sorted(range(len(rows)), key=lambda i: (_seen(rows[i]), i),
                    reverse=True)
    counts: dict[str, int] = {}
    keep, others = [], []
    for i in newest:
        kind = rows[i]["kind"]
        counts[kind] = counts.get(kind, 0) + 1
        (keep if counts[kind] <= KEPT_PER_KIND else others).append(i)
    keep += others[:max(0, MAX_LINES - len(keep))]
    return [rows[i] for i in sorted(keep)]


def _rewrite(rows: list[dict]) -> None:
    _COMPACTED[0] = len(rows)
    atomic_write.write_text(
        TRAIL_FILE, "".join(json.dumps(r, separators=(",", ":")) + "\n"
                            for r in rows))


def _fold(fresh: list[dict], now: float) -> bool:
    """Fold standing decisions into the rows already on disk; append the
    rest. True when the file was rewritten (and `fresh` is all recorded),
    False when there was nothing to fold and the caller appends. Read off
    the file rather than memory, so a restart folds too."""
    if not any(r["kind"] in FOLD_KINDS for r in fresh):
        return False
    if not os.path.exists(TRAIL_FILE):
        return False
    rows: list[dict] = []
    where: dict[tuple, dict] = {}
    folded = False
    # The rows on disk first, so ones written while a moving figure made each
    # a new row become one too.
    for row in [*_read_all(), *({**r, "last_seen": int(now)} for r in fresh)]:
        old = where.get(_key(row)) if row["kind"] in FOLD_KINDS else None
        if old is None:
            if row["ts"] == row.get("last_seen"):
                del row["last_seen"]
            rows.append(row)
            if row["kind"] in FOLD_KINDS:
                where[_key(row)] = row
            continue
        old["count"] = int(old.get("count") or 1) + int(row.get("count") or 1)
        old["last_seen"] = _seen(row)
        old["reason"] = row["reason"]
        if row.get("text"):
            old["text"] = row["text"]
        folded = True
    if not folded:
        return False
    _rewrite(_capped(rows))
    return True


def _seen(row: dict) -> int:
    """When a decision was last made: a folded row's `last_seen`, else its
    one time."""
    return int(row.get("last_seen") or row.get("ts") or 0)


def note(kind: str, subject: str = "", reason: str = "", *, check: str = "",
         text: str = "", source: str = "", entities=(),
         now: float | None = None) -> int:
    """One decision. The single-row form of :func:`note_many`."""
    return note_many([{"kind": kind, "subject": subject, "reason": reason,
                       "check": check, "text": text, "source": source,
                       "entities": list(entities or ())}], now)


def _count_lines() -> int:
    try:
        with open(TRAIL_FILE, "rb") as fh:
            return sum(1 for _ in fh)
    except OSError:
        return 0


def _read_all() -> list[dict]:
    out: list[dict] = []
    with open(TRAIL_FILE, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("kind") in KINDS:
                out.append(row)
    return out


def read() -> tuple[list[dict], bool]:
    """Every row, oldest first, and whether the file could be read.

    A file that does not exist yet is readable and empty — nothing has
    been withheld — while one that cannot be opened is not, and the two
    must not reach a person as the same sentence.
    """
    if not os.path.exists(TRAIL_FILE):
        return [], True
    try:
        return _read_all(), True
    except OSError as exc:
        log.debug("could not read the decision trail: %s", exc)
        return [], False


def _about(row: dict, subject: str) -> bool:
    if row.get("subject") == subject or row.get("check") == subject:
        return True
    return (subject in (row.get("entities") or ())
            or subject in (row.get("checks") or ()))


def _ids(row: dict) -> list[str]:
    return list(row.get("entities") or [row.get("subject") or ""])


def _device_of(row: dict, names: dict) -> str:
    """The one device a row is about, or "" for none, several or unknown."""
    ids = _ids(row)
    if row.get("subject") and row["subject"] not in ids:
        return ""
    devices = {str((names.get(e) or {}).get("device") or "") for e in ids}
    return devices.pop() if len(devices) == 1 else ""


def by_device(rows: list[dict], names: dict) -> list[dict]:
    """``rows``, newest first, with one device's entities that one check held
    for one reason as ONE row — for a reader who asked about no entity, whose
    list a device publishing twenty would otherwise fill. Nothing on disk
    changes, and a row alone in its group is handed back as it is.

    ``names`` is what the last checks pass saw, ``{entity_id: {"device",
    "device_name"}}``; a row whose entity has no device there stays alone.
    Two events (a kind outside `FOLD_KINDS`) are one only inside `MERGE_S`,
    as they are on disk.
    """
    out: list = []
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        device = _device_of(row, names)
        if not device:
            out.append([row])
            continue
        key = (row["kind"], row.get("check"), row.get("reason"), device)
        group = groups.get(key)
        if group is None or (row["kind"] not in FOLD_KINDS and
                             _seen(group[0]) - _seen(row) >= MERGE_S):
            group = groups[key] = []
            out.append(group)
        group.append(row)
    return [g[0] if len(g) == 1 else _one_row(g, names) for g in out]


def _one_row(group: list[dict], names: dict) -> dict:
    """A group of `by_device` as one row, in its newest row's place: `ts` is
    when the newest of its entities was first held, `since` when the oldest
    was (where that is another time), `last_seen` the latest of them all."""
    ids = list(dict.fromkeys(e for r in group for e in _ids(r)))
    first = [int(r.get("ts") or 0) for r in group]
    row = {**{k: group[0].get(k) or "" for k in ("kind", "check", "reason")},
           "ts": max(first), "last_seen": max(_seen(r) for r in group)}
    if min(first) < max(first):
        row["since"] = min(first)
    if len(ids) == 1:
        row["subject"] = ids[0]
    else:
        row.update(subject="", entity_count=len(ids),
                   entities=ids[:MAX_ENTITIES],
                   device=next((n for n in ((names.get(e) or {}).get(
                       "device_name") for e in ids) if n), ""))
    # What each of them was about, as many as fit whole.
    text = ""
    for said in dict.fromkeys(r.get("text") for r in group if r.get("text")):
        longer = f"{text}; {said}" if text else said
        if len(longer) > MAX_REASON:
            break
        text = longer
    if text:
        row["text"] = text
    return row


def for_subject(subject: str, *, since: float = 0.0, limit: int = 20,
                rows: list[dict] | None = None,
                names: dict | None = None) -> dict:
    """What brAIn decided about one entity (or one check), newest first,
    with the newest of every kind in it however many looks came since.
    ``names`` is given for a check only, and folds its rows (`by_device`):
    who asks about one entity gets that entity's own row.

    ``{"subject", "readable", "rows", "kinds"}``. No rows on a readable
    trail is "no record of a decision", which is not "brAIn decided to
    say nothing" — the caller says which.
    """
    subject = str(subject or "").strip()
    readable = True
    if rows is None:
        rows, readable = read()
    hits = [dict(r) for r in rows
            if _about(r, subject) and _seen(r) >= since]
    hits.sort(key=_seen, reverse=True)
    if names:
        hits = by_device(hits, names)
    newest: dict[str, dict] = {}
    for row in hits:
        newest.setdefault(row["kind"], row)
    first = list(newest.values())
    hits = (first + [r for r in hits if newest[r["kind"]] is not r]
            )[:max(1, int(limit or 20))]
    hits.sort(key=_seen, reverse=True)
    for row in hits:
        row["meaning"] = KINDS.get(row["kind"], "")
    return {"subject": subject, "readable": readable, "rows": hits,
            "kinds": sorted({r["kind"] for r in hits})}


def summary(now: float | None = None, window_s: float = 86400.0) -> dict:
    """What `/api/diagnostics` carries: a count per kind over the last day,
    the newest stamp, and whether the file could be read at all."""
    now = time.time() if now is None else float(now)
    rows, readable = read()
    recent = [r for r in rows if _seen(r) >= now - window_s]
    counts: dict[str, int] = {}
    for row in recent:
        counts[row["kind"]] = counts.get(row["kind"], 0) + 1
    return {"readable": readable, "rows": len(rows),
            "last": max((_seen(r) for r in rows), default=0),
            "day": counts, "writable": _parent_exists()}


def _check_of(row: dict) -> str:
    source = str(row.get("source") or "")
    return source[len("check:"):] if source.startswith("check:") else source


def rows_for(findings, kind: str, reason: str) -> list[dict]:
    """One decision per finding, for a writer that withheld a batch.

    The subject is the row's entity where it has one; a row about nothing
    in particular (a system check, a digest) keeps its producer as the
    `check`, which is what "why does this rule never say anything" reads.
    """
    out = []
    for row in findings or ():
        if not isinstance(row, dict):
            continue
        out.append({"kind": kind, "subject": str(row.get("entity_id") or ""),
                    "check": _check_of(row), "reason": reason,
                    "text": str(row.get("text") or row.get("claim") or "")})
    return out


# What a settled-ledger kind means, for a re-report the ledger swallowed.
_SETTLED_WORDS = {
    "ignored": "you marked it Not a problem",
    "fixed": "you said you had fixed it",
    "accepted": "it is on your to-do list",
    "not_applicable": "you dismissed the question",
}


def pass_rows(result: dict, *, created_keys, settled: dict, muted,
              normalize) -> list[dict]:
    """Every decision a checks pass made that nothing else records.

    Three kinds, each read off what the pass already holds: what a check
    withheld itself (`run_all`'s ``withheld`` — a correction, a cap), a
    muted producer's rows (`triage.gate` drops them at the door), and a
    re-report the settled ledger swallowed (`add_many` drops it silently).
    A row already open on the list is not here: it was reported, and the
    list is where it is. Pure over what it is handed, so a test can drive
    it without a store.
    """
    muted = set(muted or ())
    # A rule somebody muted reports nothing whether or not it also found too
    # many at once: the mute is why, however many there were.
    out = [{**r, "kind": "mute", "reason": KINDS["mute"]}
           if r.get("kind") == "cap" and f"check:{r.get('check')}" in muted
           else dict(r) for r in (result.get("withheld") or ())
           if isinstance(r, dict)]
    created_keys = set(created_keys or ())
    for row in result.get("findings") or ():
        if not isinstance(row, dict):
            continue
        source = str(row.get("source") or "")
        key = normalize(str(row.get("text") or ""))
        if source in muted and row.get("_past_mute") is not True \
                and triage.held_by_mute(row):
            out.extend(rows_for([row], "mute", KINDS["mute"]))
        elif key not in created_keys and key in settled:
            out.extend(rows_for([row], "dedupe", _SETTLED_WORDS.get(
                settled[key], "it had already been answered")))
    out.extend(rows_for(result.get("shadow") or (), "shadow",
                        "this rule is still on trial and reaches nobody"))
    return out


def clear_memory() -> None:
    """Forget which decisions were written recently — for tests."""
    with _LOCK:
        _RECENT.clear()


__all__ = ["FOLD_KINDS", "KINDS", "MAX_LINES", "MERGE_S", "TRAIL_FILE", "by_device",
           "clear_memory", "for_subject", "note", "note_many", "pass_rows", "read",
           "rows_for", "summary"]
