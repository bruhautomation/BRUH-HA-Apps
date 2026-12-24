"""The hypothesis queue — things brAIn believes but hasn't had confirmed.

This is the replacement for the open-ended question list. The difference
that matters is not the wording but the lifecycle: a question sat open
forever and had to be carried in every prompt so it wasn't re-asked, so
the list only ever grew. A hypothesis is a claim with an end state.

  open  ──✓──▶ confirmed   the claim becomes a plain memory line
        ──✗──▶ rejected    recorded as a dead end, never revisited
        ──⏱──▶ expired     nobody answered within the TTL, or there is
                           nothing in it a yes could file (`withdrawn`)

Only `open` is ever shown or offered — and an open guess somebody
dismissed is not shown either, until its `snoozed_until` comes round.
**A dismissed guess is still open, and it is not being ASKED.** "Not now"
on a question used to snooze it in the case feed's own sidecar until its
fourteen-day expiry, so the button that promised "brAIn brings it back
later" quietly killed it — and while it sat there it went on holding one
of the `MAX_OPEN` slots, so the gentlest press also stopped brAIn asking
anything else for up to a fortnight. So the snooze lives on the entry
itself (`snooze`): a sleeping guess does not count against the cap, and
its TTL clock runs from when it is next put in front of somebody
(`_asked_at`), which is what makes "it comes back" true rather than a
guess about which of two dates arrives first. `rejected` is the one status worth
putting back in a prompt ("you were on the wrong track here"), and it is
capped hard. Confirmed ones leave no trace here at all — their content
lives in the memory document, which is the point.

Backed by the same JSONL the `brain memory` CLI reads, so the panel and
the terminal are looking at one queue rather than two views that drift.

**Which is also why every write here takes a cross-process lock.** One
queue with three writers: this module (read the file, change one entry,
write it all back), `brain-learn.sh` appending a proposed guess with a
bare `>>`, and the terminal's `brain memory` settling one with the panel
away. `atomic_write` makes each of those writes indivisible and
does nothing whatever for the window between a read and its rename — a
guess a study session appended in that window is not corrupted, it is
*gone*, and nothing raises, because the file the panel wrote is complete
and correct and simply predates it. So every read-modify-write below is
wrapped in `atomic_write.locked(HYPOTHESES_FILE)`, and the shell writers
take the same lock through `brain-memory-lock.sh`.

`list_all` is the one that had to change shape rather than grow a lock: it
expires stale entries, so a plain *read* rewrote the file on every call —
the Findings tab asking what is open was a writer, competing with the two
that had something to say. It now checks first and only takes the lock,
re-reads and writes when something has genuinely aged out.

Deliberately stdlib-only so the tests can import it without the add-on
runtime.
"""
from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from pathlib import Path

import atomic_write
import fact_words
import textclip

MEMORY_DIR = Path(os.environ.get("BRAIN_MEMORY_DIR", "/config/.brain/memory"))
HYPOTHESES_FILE = Path(
    os.environ.get("BRAIN_HYPOTHESES_FILE", str(MEMORY_DIR / "hypotheses.jsonl")))

# A queue longer than this stops being a queue and becomes the wall of
# open questions this design exists to remove.
MAX_OPEN = int(os.environ.get("BRAIN_MAX_HYPOTHESES", "3"))
TTL_DAYS = int(os.environ.get("BRAIN_HYPOTHESIS_TTL_DAYS", "14"))
MAX_TEXT_CHARS = 400
# Why the homeowner said no. Same ceiling as a finding's correction note —
# both are one sentence of context handed to a model, not a document.
MAX_NOTE_CHARS = 400

_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\s]")


def normalize(text: str) -> str:
    """Case/punctuation-insensitive form, used to avoid re-proposing a guess
    in slightly different words."""
    text = unicodedata.normalize("NFKC", str(text or "")).lower()
    text = _PUNCT_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


# Words that name a day relative to when they were said. A guess is read
# for up to a fortnight, and "yesterday afternoon" read a week later is a
# different afternoon every morning, so they are written as the weekday
# they meant when the guess was filed (`absolute_days`). Longest first, so
# "yesterday afternoon" is taken whole before "yesterday" is.
_RELATIVE_DAYS = (
    (r"yesterday (morning|afternoon|evening|night)", -1, None),
    (r"last night", -1, "night"),
    (r"this (morning|afternoon|evening)", 0, None),
    (r"tonight", 0, "night"),
    (r"yesterday", -1, ""),
    (r"today", 0, ""),
)
_LEADING_PREP = re.compile(
    r"\b(?:since|until|till|from|by|before|after|on|of|for)\s+$", re.I)


def absolute_days(text: str, now: float | None = None) -> str:
    """``text`` with today / yesterday / this morning / last night / tonight
    written as the weekday they meant at ``now`` (local time).

    Whole words only, a possessive kept ("today's run" is "Wednesday's
    run"), "on" added unless a preposition already stands in front, and a
    capital kept at the start of a sentence. Anything else is untouched.
    """
    import datetime as _dt
    if not isinstance(text, str) or not text:
        return text
    when = _dt.datetime.fromtimestamp(time.time() if now is None else now)
    out = text
    for pattern, offset, part in _RELATIVE_DAYS:
        day = (when + _dt.timedelta(days=offset)).strftime("%A")
        rx = re.compile(r"\b" + pattern + r"\b('s)?", re.I)

        def swap(m, day=day, part=part):
            said = m.group(0)
            poss = m.group(m.lastindex) if m.lastindex and m.group(
                m.lastindex) == "'s" else ""
            if part is None:
                piece = m.group(1).lower()
                phrase = f"{day} {piece}"
            elif part:
                phrase = f"{day} {part}"
            else:
                phrase = day
            if poss:
                return phrase + "'s"
            before = m.string[:m.start()]
            if _LEADING_PREP.search(before):
                return phrase
            word = "on " + phrase
            if said[:1].isupper():
                word = word[:1].upper() + word[1:]
            return word
        out = rx.sub(swap, out)
    return out


def _read() -> list[dict]:
    try:
        raw = HYPOTHESES_FILE.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue  # a torn line must not take the whole queue down
        if isinstance(entry, dict) and entry.get("text"):
            out.append(entry)
    return out


def _write(entries: list[dict]) -> None:
    atomic_write.write_lines(HYPOTHESES_FILE, entries)


def _locked():
    """The queue's lock, read off the module attribute at call time — the
    tests (and the CLI) repoint HYPOTHESES_FILE, and a lock resolved at
    import would guard whatever the file was called then."""
    return atomic_write.locked(HYPOTHESES_FILE)


# `not_applicable` is Dismiss: somebody closed the question without
# answering it. It is no answer — not a fact, not a dead end, nothing about
# the subject — and all it keeps is that this guess is not floated again.
STATUSES = ("open", "confirmed", "rejected", "expired", "not_applicable")


def _status_of(entry: dict) -> str:
    """An unknown or missing status reads as `open`, which is what
    ``list_all`` has always rendered — said once so the cap and the filter
    cannot come to different conclusions about the same line."""
    st = entry.get("status")
    return st if st in STATUSES else "open"


def _unique_ts(used: set[int]) -> int:
    """A timestamp no open entry already holds.

    ts doubles as the id the panel settles by, and a study session or an
    insight run can propose several claims inside the same second. Without
    this they collide, and confirming the second one settles the first —
    i.e. the UI appears to act on the wrong row.
    """
    ts = int(time.time())
    while ts in used:
        ts += 1
    return ts


def _num(value) -> float:
    """A stamp off disk, or 0 for anything that is not one — the file is
    written by three processes and one of them is `jq`."""
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _asked_at(entry: dict) -> float:
    """When this guess was last put in front of somebody.

    Its proposal, or the moment a dismissal let it come back, whichever is
    later — so a guess dismissed on day ten is asked again with a whole
    TTL ahead of it rather than expiring while it slept.
    """
    return max(_num(entry.get("ts")), _num(entry.get("snoozed_until")))


def asleep(entry: dict, now: float | None = None) -> bool:
    """Whether a dismissal is still keeping this guess off every screen."""
    return _num(entry.get("snoozed_until")) > (time.time() if now is None
                                                else now)


def _separate(entries: list[dict]) -> bool:
    """Give every entry an id of its own. Returns True if changed.

    A study session used to file all its guesses under one ts, and an
    answer is by ts: No to the second rejected the first. The later of two
    moves forward, in file order, so every reader comes to the same ids."""
    taken = {int(_num(e.get("ts"))) for e in entries}
    seen: set[int] = set()
    changed = False
    for e in entries:
        ts = int(_num(e.get("ts")))
        if ts in seen:
            while ts in taken:
                ts += 1
            e["ts"] = ts
            taken.add(ts)
            changed = True
        seen.add(ts)
    return changed


def _unstated(entry: dict) -> bool:
    """A guess with nothing in it a yes could file (`fact_words.states`):
    one asked before every guess had to carry its statement."""
    return not fact_words.states(entry.get("text"), entry.get("fact") or "")


def _expire(entries: list[dict], now: float | None = None) -> bool:
    """Retire anything nobody answered in time, and withdraw anything a yes
    would file as the question it is. Returns True if changed.

    ``withdrawn`` says brAIn took it back rather than nobody answering: the
    same thing may be asked again with its statement (`propose`), and an
    answer already on its way still counts (`_answerable`)."""
    cutoff = (now or time.time()) - TTL_DAYS * 86400
    changed = False
    for e in entries:
        if _status_of(e) != "open":
            continue
        if _unstated(e):
            e["withdrawn"] = True
        elif TTL_DAYS <= 0 or _asked_at(e) >= cutoff:
            continue
        e["status"] = "expired"
        changed = True
    return changed


def list_all(status: str | None = None) -> list[dict]:
    entries = _read()
    if _separate(entries) | _expire(entries):
        # Only now is this read a write. Re-read under the lock rather than
        # writing back the copy taken outside it: between the two, a study
        # session may have appended a guess this list has never seen, and
        # writing our copy would delete it.
        with _locked():
            entries = _read()
            if _separate(entries) | _expire(entries):
                _write(entries)
    out = []
    for e in entries:
        st = _status_of(e)
        if status is not None and st != status:
            continue
        out.append({
            "ts": int(e.get("ts") or 0),
            "text": textclip.clip(str(e.get("text")), MAX_TEXT_CHARS),
            "topic": str(e.get("topic") or ""),
            "status": st,
            "settled_at": int(e.get("settled_at") or 0),
            "note": textclip.clip(str(e.get("note") or ""), MAX_NOTE_CHARS),
            "snoozed_until": int(_num(e.get("snoozed_until"))),
        })
    return out


def awake(now: float | None = None) -> list[dict]:
    """The open guesses somebody is actually being asked right now.

    What every surface renders and what the cap counts: a guess somebody
    dismissed is still open — it comes back — and it is not a question
    on anybody's screen until it does.
    """
    return [e for e in list_all("open") if not asleep(e, now)]


def open_count() -> int:
    return len(awake())


def budget() -> int:
    """How many more guesses may be proposed right now.

    Counted over the AWAKE ones: a dismissed guess is not being asked, and
    a slot it held while it slept was a slot nothing else could use.
    """
    return max(0, MAX_OPEN - open_count())


# What settles a guess before anybody is asked (`known_answer`). Set by
# the panel to a callable over its facts and its names map, the way
# `findings_store.QUEUE` is: this module may not import the panel.
KNOWN_ANSWER = None
# The facts a person stands behind: a guess confirmed, a correction, a
# sentence they typed. A run's own discovery settles nothing.
SETTLING_SOURCES = frozenset({"confirmed", "correction", "person"})
# Of a guess's own words, the share a fact has to say for the fact to be
# the answer to it.
FACT_COVERAGE = 0.85
_FILLER = frozenset("""
a an the is are was were be been being do does did in on at of to for
it its this that there their they them you your we our and or so too
right really still just has have had any some
""".split())
_WHERE = re.compile(r"\b(?:in|inside|located|where)\b", re.I)


def _words(text: str) -> list[str]:
    return normalize(text).split()


def _content(text: str) -> set[str]:
    return {w for w in _words(text) if w not in _FILLER}


def _contains(words: list[str], phrase: list[str]) -> bool:
    n = len(phrase)
    return n > 0 and any(words[i:i + n] == phrase
                         for i in range(len(words) - n + 1))


def known_answer(text: str, facts, names) -> bool:
    """Whether the house already answers this guess, so nobody is asked.

    Two answers count. A fact a person stands behind (`SETTLING_SOURCES`)
    that says what the guess asks — `FACT_COVERAGE` of its own words, "not"
    or otherwise, because a no is an answer too. And the registry, for a
    guess about where something is: when the guess names a room and the
    things it names (by the words their names start with, two or more)
    are all assigned to that room, the registry has said so — the house
    book's "where is it" rule. A room the registry does NOT give them is
    still asked: a sensor can sit in one room and be named for another.
    """
    words = _words(text)
    if not words:
        return False
    asked = _content(text)
    for fact in facts or ():
        if not isinstance(fact, dict):
            continue
        if str(fact.get("source") or "") not in SETTLING_SOURCES:
            continue
        if len(asked) >= 2 and len(asked & _content(fact.get("text") or "")) \
                >= FACT_COVERAGE * len(asked):
            return True
    if not _WHERE.search(text):
        return False
    rows = [(eid, row) for eid, row in (names or {}).items()
            if isinstance(row, dict)]
    areas = sorted({str(r.get("area") or "") for _e, r in rows} - {""},
                   key=len, reverse=True)
    room = next((a for a in areas if _contains(words, _words(a))), "")
    if not room:
        return False
    room_words = set(_words(room))
    best, about = 0, []
    for eid, row in rows:
        name = _words(row.get("name") or "")
        size = 0
        for n in range(len(name), 1, -1):
            if (_contains(words, name[:n])
                    and set(name[:n]) - room_words - _FILLER):
                size = n
                break
        if size > best:
            best, about = size, [row]
        elif size and size == best:
            about.append(row)
    placed = [str(r.get("area") or "") for r in about if r.get("area")]
    return bool(placed) and all(a == room for a in placed)


def propose(text: str, topic: str = "", *, subject: str = "",
            fact: str = "") -> dict | None:
    """Queue a new guess, or return None if it is known, says nothing a yes
    could file (`fact_words.states`) or the queue is full.

    ``subject`` is what the guess is about (an entity id), and ``fact`` the
    statement to file if somebody says yes. Both optional and both for the
    same reason: a curiosity guess is "<because> — <question>?", and
    confirming it filed that whole string — a question mark and all — as a
    standing fact about the house, tagged by scanning a sentence written in
    friendly names. The because is the fact; the question was the asking.

    The known-check, the cap and the append are one decision over one read,
    taken under the lock. Asking first and appending afterwards re-reads the
    file and settles the cap against a queue two other writers are changing:
    two runs proposing at once both see two open guesses and both append,
    and a queue whose whole design is that it holds three ends up holding
    four.
    """
    stamp = time.time()
    text = textclip.clip(absolute_days(str(text or "").strip(), stamp),
                         MAX_TEXT_CHARS)
    key = normalize(text)
    if not text or not key or not fact_words.states(text, fact):
        return None
    if KNOWN_ANSWER is not None:
        try:
            if KNOWN_ANSWER(text):
                return None     # the house already answers it
        except Exception:  # noqa: BLE001 — could not tell is "ask"
            pass
    with _locked():
        entries = _read()
        _expire(entries)
        if any(normalize(e.get("text") or "") == key for e in entries
               if not e.get("withdrawn")):
            return None     # proposed before, in any status — never re-floated
        now = time.time()
        if sum(1 for e in entries if _status_of(e) == "open"
               and not asleep(e, now)) >= MAX_OPEN:
            return None
        entry = {"ts": _unique_ts({int(e.get("ts") or 0) for e in entries}),
                 "text": text, "topic": str(topic or "")[:64], "status": "open"}
        if subject:
            entry["subject"] = str(subject)[:255]
        if fact:
            entry["fact"] = textclip.clip(
                absolute_days(str(fact).strip(), stamp), MAX_TEXT_CHARS)
        entries.append(entry)
        _write(entries)
    return entry


def guesses(value, most: int = 3, chars: int = 300) -> list[dict]:
    """A run's guesses as ``{ask, fact}``: the question, and the statement a
    Yes files. A bare string (an older prompt's shape) has only the first, and
    is asked when it states the guess itself (`fact_words.states`)."""
    out: list[dict] = []
    for item in value if isinstance(value, list) else ():
        if isinstance(item, str):
            item = {"ask": item}
        if not isinstance(item, dict):
            continue
        ask, fact = (fact_words.one_line(item.get(k)
                                         if isinstance(item.get(k), str) else "")
                     for k in ("ask", "fact"))
        if ask:
            out.append({"ask": ask[:chars], "fact": fact[:chars]})
        if len(out) >= most:
            break
    return out


def _answerable(entry: dict, late: bool = False) -> bool:
    """Whether an answer to this guess is taken: it is open and says something
    a yes can file. ``late`` is an answer written down while the guess was
    being asked and read afterwards; it counts though brAIn has withdrawn the
    guess since."""
    if entry.get("withdrawn"):
        return late
    return entry.get("status") == "open" and (late or not _unstated(entry))


def _settle(ts: int, status: str, note: str = "",
            late: bool = False) -> dict | None:
    note = str(note or "").strip()[:MAX_NOTE_CHARS]
    with _locked():
        entries = _read()
        _separate(entries)
        for e in entries:
            if int(e.get("ts") or 0) == ts and _answerable(e, late):
                e["status"] = status
                e.pop("withdrawn", None)
                e["settled_at"] = int(time.time())
                if note:
                    e["note"] = note
                _write(entries)
                return {"ts": ts, "text": e["text"], "status": status,
                        "note": note, "subject": str(e.get("subject") or ""),
                        "fact": fact_words.statement(e["text"],
                                                     e.get("fact") or "")}
    return None


def snooze(ts: int, until: float) -> dict | None:
    """Keep an open guess off every screen until ``until``, and no longer.

    It stays `open` — "not now" is not an answer — so it comes back by
    itself, with its TTL running from then (`_asked_at`), and while it
    sleeps it does not count against `MAX_OPEN`. Unknown ids and settled
    guesses return None: a dismissal arriving after somebody answered is
    about a question nobody is asking any more.
    """
    with _locked():
        entries = _read()
        _separate(entries)
        for e in entries:
            if int(e.get("ts") or 0) == ts and _status_of(e) == "open":
                e["snoozed_until"] = int(until)
                _write(entries)
                return {"ts": ts, "text": e["text"], "status": "open",
                        "snoozed_until": int(until)}
    return None


def confirm(ts: int, late: bool = False) -> dict | None:
    """Accept a guess. The caller queues its text as a memory fact — the
    claim is the durable part, and this record is not."""
    return _settle(ts, "confirmed", late=late)


def reject(ts: int, note: str = "", late: bool = False) -> dict | None:
    """Turn a guess down, optionally saying why.

    The reason is worth more than the rejection: "no" retires one claim,
    and the sentence explaining it is usually true of the house and rules
    out everything else built on the same mistake. It is kept on the entry
    and rendered with it in ``dead_ends``.
    """
    return _settle(ts, "rejected", note=note, late=late)


def not_applicable(ts: int) -> dict | None:
    """Close a guess somebody dismissed, recording no answer.

    Not a confirmation and not a rejection: nothing goes into memory and
    nothing into `dead_ends`, because a question nobody answered says
    nothing about whether the claim was right, or about what it was about.
    The status is what keeps this guess from being proposed again."""
    return _settle(ts, "not_applicable")


def reopen(ts: int) -> dict | None:
    """Put a settled guess back in the queue — the undo half of an answer.

    Only ever reverses a yes or a no somebody has just pressed, so it does
    not consult the cap: the claim was open a moment ago and counted against
    it then. An expired one stays expired — nobody pressed anything, and
    fourteen days is the answer.
    """
    with _locked():
        entries = _read()
        _separate(entries)
        for e in entries:
            if int(e.get("ts") or 0) == ts and e.get("status") in (
                    "confirmed", "rejected", "not_applicable"):
                e["status"] = "open"
                e.pop("settled_at", None)
                e.pop("note", None)
                # Put back in front of somebody, which is what a reopen is.
                e.pop("snoozed_until", None)
                _write(entries)
                return {"ts": ts, "text": e["text"], "status": "open"}
    return None


# How a rejected claim and the homeowner's reason are joined into one line.
# Named because ``knowledge_store.prompt_block`` renders the union of these
# and its own dismissed questions, and has to split the claim back out to
# dedupe on it — a separator written down twice is a dedupe that stops
# working the day one of them gains a comma.
DEAD_END_SEP = " — reason given: "


def dead_end_line(entry: dict) -> str:
    """One rejected claim, with the reason when one was given."""
    note = entry.get("note") or ""
    return f"{entry['text']}{DEAD_END_SEP}{note}" if note else entry["text"]


def dead_ends(limit: int = 20) -> list[str]:
    """Rejected claims, newest last — the only part of this queue worth
    putting in a prompt. A claim the homeowner explained comes with their
    explanation: the correction is the part that generalises."""
    return [dead_end_line(e) for e in list_all("rejected")[-limit:]]


def prompt_block(limit: int = MAX_OPEN * 2) -> str:
    """The guesses still waiting on the homeowner, for an insight card.

    Open guesses only, sleeping ones included — a dismissed question is
    still unanswered, and still possibly the reason for what a card is
    looking at. Labelled as unconfirmed so a run cannot read one as a
    fact; an empty queue is no block at all.
    """
    try:
        open_ = list_all("open")[-limit:]
    except Exception:  # noqa: BLE001 — a queue that will not read costs the block
        return ""
    lines = [f"- {e['text']}" for e in open_ if e.get("text")]
    if not lines:
        return ""
    return ("OPEN QUESTIONS waiting on the homeowner (unconfirmed — never state "
            "one as fact, but name it when it could explain what this card "
            "shows):\n" + "\n".join(lines))


if __name__ == "__main__":
    # The scripts, before they list, answer or count guesses with no panel to
    # ask: reading the queue retires what nobody may be asked any more.
    list_all()
