"""Outcomes — what the Resident decided, and what the house did next.

Every decision the attention loop makes vanished the moment it was acted
on. A first look said `ignore` about the hall sensor at 03:10 and held the
row; an investigation rewrote a card about the garage freezer; a person
pressed Wrong on it two days later — and nothing anywhere put those three
facts side by side. So the one thing the Resident does up to two hundred
times a day was graded by nobody, and the next look about the same sensor
started from exactly the same ignorance as the first.

This module is the record and the grading, and four rules hold it.

**The log is append-only and says only what was decided.** One row per
first-look verdict and one per investigation result, written at the
moment it is made (`record_look`, `record_investigation`), with the run
id, the subject, the producer, the verdict and its sentence. Nothing in
it is an outcome — an outcome is not known yet when the row is written,
and a log that was edited afterwards would be two records of one decision
that could disagree. It never raises: accounting must not fail the run it
is accounting for, `journal.record`'s rule.

**The grading is a deterministic join, run nightly, over stores that
already exist** (`grade`). What happened next is already written down,
just in three other places: the settled ledger (`fixed`/`accepted` says
the report was real, `ignored` says it was not), the live findings store
(`triage.elevated_by_person` on a row a look held and somebody put back),
and the subject's later history (a sensor passed over on Monday that
became a confirmed case by Wednesday was *missed*). An undone fix is the
one fact no store keeps, because `unfix` puts the row back to `open` and
leaves no mark — so that one is recorded here as an event when it
happens. **No model reads a verdict to grade it**: a grade a model wrote
is a second opinion, and the whole point is the household's.

**"Nothing happened" is three different answers.** A row still on the
list is `pending`. A row that went away with nobody saying anything is
`cleared` — the check stopped reporting it, or a case aged out — and it
labels nothing. A signal the loop passed over that seventy-two hours did
not contradict `stood`, which is the weakest label there is and is kept
apart from a person agreeing, because silence is not consent: the weekly
"brAIn passed on this — right?" question is what would make it one.

**What the grading teaches reaches a prompt in two forms, and neither is
a rule.** `examples_for` puts the handful of past calls most like this
batch — same subject, then same producer, then same kind of thing — in
front of the next look, each with what the household did about it. And
the nightly `reflect` run writes *scoped judgements* into the facts store
(`judgement:<scope>:<direction>`), which ride into the same retrieval
every other fact does. A judgement can make the loop quieter about one
sensor; it can never make it quieter about a leak, because the floors in
`resident.parse_first_look` are applied after anything a model says — and
`candidates` refuses to propose a quieter judgement on any scope that has
ever carried a safety, protected or hot signal, so the floor is never the
only thing standing between a judgement and a leak.

Panel-local and stdlib plus the stores it reads, so the suite drives it
without the add-on runtime.
"""
from __future__ import annotations

import itertools
import json
import math
import operator
import os
import re
import threading
import time
from pathlib import Path

import atomic_write
import findings_store
import prompt_kit
import resident
import signals
import triage

# ---------------------------------------------------------------------------
# Where things live
# ---------------------------------------------------------------------------

VERDICTS_FILE = Path(os.environ.get("BRAIN_RESIDENT_VERDICTS_FILE",
                                    "/data/resident-verdicts.jsonl"))
# The last nightly join, so diagnostics read a file rather than re-grading
# on every request — and so the reflect run's own outcome has somewhere to
# be said.
STATE_FILE = Path(os.environ.get("BRAIN_RESIDENT_OUTCOMES_FILE",
                                 "/data/resident-outcomes.json"))

# Weeks of a busy house. The cap rewrites only when well past it, so an
# append is an append and not a rewrite of three thousand lines — the
# journal's arithmetic, for the journal's reason.
MAX_ROWS = 3000
MAX_WHY = 240
MAX_ASKED = 160
MAX_NOTE = 160

# ---------------------------------------------------------------------------
# The vocabulary
# ---------------------------------------------------------------------------

STAGES = ("look", "investigate", "undone")
# What an investigation can end as. `failed` and `refused` are recorded
# so a diagnostics reader can count them, and they grade nothing: a run
# that did not come back is not a verdict about the house.
INVESTIGATION_RESULTS = ("filed", "refined", "held", "no_claim", "withdrawn",
                         "duplicate", "moved_on", "refused", "failed")
SURFACED_RESULTS = ("filed", "refined")
DISMISSED_RESULTS = ("held", "no_claim", "withdrawn")

# What happened next. Closed, because every reader below switches on it.
OUTCOMES = ("confirmed", "wrong", "put_back", "missed", "undone", "cleared",
            "stood", "pending")
# What a verdict was, as far as grading is concerned.
#   surfaced   it put something in front of a person
#   dismissed  it decided something was not worth showing
#   sent       a look sent a live signal to an investigation (graded by it)
#   deferred   a look decided to watch a live signal
#   unjudged   nobody actually said anything (a fallback, a failed run)
CLASSES = ("surfaced", "dismissed", "sent", "deferred", "unjudged")

# The settled ledger's words, read once. `accepted` is somebody agreeing
# the report was real work, which is the scorecard's own reading.
CONFIRMED_KINDS = ("fixed", "accepted")
WRONG_KINDS = ("ignored",)

# Seventy-two hours. Long enough that a sensor passed over on a Friday
# night and confirmed on Sunday counts as missed; short enough that the
# same sensor failing for a different reason a month later does not.
MISSED_WINDOW_S = 72 * 3600
STOOD_AFTER_S = 72 * 3600
# How long after a look an investigation of the same subject is the one
# that look sent. Parked work can wait a day for the allowance.
LINK_S = 48 * 3600
# A ledger entry is about THIS verdict only if it was written after it. A
# key settled before the verdict is an older answer to an older row.
SETTLE_SLACK_S = 120
# The join's own clock: once a night, read off the state file so a restart
# does not make it twice.
JOIN_INTERVAL_S = 20 * 3600

_LOCK = threading.Lock()
_SEQ = itertools.count(1)
_ENTITYISH = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
# Kinds whose subject is not an entity even when it looks like one: a
# check row's subject is its check id where it names no entity, and
# `sys.disk` has exactly the shape of an id.
_NOT_ENTITY_KINDS = ("check", "time", "reply", "trace_error")


def _now(now: float | None) -> float:
    return time.time() if now is None else float(now)


def _rid(now: float) -> str:
    """An id for one row. Unique within the process, and orders with time."""
    return f"{int(now * 1000)}-{next(_SEQ)}"


def _entity_of(signal: dict, row: dict | None = None) -> str:
    """The entity a verdict is about, or "".

    A filed row says so itself (`entity_id`), which is the authority; a
    live signal's subject is an entity for every kind that watches one.
    """
    if isinstance(row, dict) and row.get("entity_id"):
        return str(row["entity_id"])[:255]
    subject = str((signal or {}).get("subject") or "")
    kind = str((signal or {}).get("kind") or "")
    if kind in _NOT_ENTITY_KINDS:
        return ""
    return subject if _ENTITYISH.match(subject) else ""


def _flags(signal: dict) -> list[str]:
    return [f for f in ("safety", "protected", "hot") if (signal or {}).get(f)]


# ---------------------------------------------------------------------------
# Writing the log
# ---------------------------------------------------------------------------

def _append(rows: list[dict]) -> None:
    if not rows:
        return
    text = "".join(json.dumps(r, separators=(",", ":"), ensure_ascii=False)
                   + "\n" for r in rows)
    with _LOCK:
        VERDICTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(VERDICTS_FILE, "a", encoding="utf-8") as fh:
            fh.write(text)
        if _count_lines() > MAX_ROWS + MAX_ROWS // 4:
            kept = load_rows()[-MAX_ROWS:]
            atomic_write.write_lines(VERDICTS_FILE, kept,
                                     separators=(",", ":"))


def _count_lines() -> int:
    try:
        with open(VERDICTS_FILE, "rb") as fh:
            return sum(1 for _ in fh)
    except OSError:
        return 0


# The log as last read, so a read parses only what was appended since.
# Content-addressed: the bytes already parsed must be byte-for-byte the
# start of what is read now, or everything is parsed again — a rewrite
# (the cap, a hand edit, another file at the same path) is never trusted
# by its size or its clock. `gen` changes whenever the bytes do, and is
# what `load_graded`'s own cache is keyed on.
_ROWS_LOCK = threading.Lock()
_ROWS: dict = {"data": b"", "done": 0, "rows": [], "all": [], "gen": 0}


def _parse_rows(chunk: bytes) -> list[dict]:
    """Rows out of whole lines, read the way a text-mode `readlines` reads
    them (UTF-8 with replacement, universal newlines). A chunk always ends
    on a b"\\n", which is never inside a UTF-8 sequence, so parsing the log
    in pieces gives what parsing it whole gives."""
    text = chunk.decode("utf-8", errors="replace")
    out: list[dict] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("stage") in STAGES:
            out.append(obj)
    return out


def _read_rows() -> tuple[list[dict], int]:
    """`(rows, generation)`, the rows SHARED with the cache — callers inside
    this module only, and never to be changed. Parses only the lines
    appended since the last read when the bytes before them are unchanged.
    A line still being written (no newline yet) is parsed on every read and
    never kept, so it is a row once — and only once — it is whole."""
    try:
        with open(VERDICTS_FILE, "rb") as fh:
            data = fh.read()
    except OSError:
        data = None
    with _ROWS_LOCK:
        c = _ROWS
        if data is None:
            if c["data"] or c["all"]:
                c.update(data=b"", done=0, rows=[], all=[], gen=c["gen"] + 1)
            return [], -1
        if data == c["data"]:
            return c["all"], c["gen"]
        done = c["done"]
        if done and (memoryview(data)[:done]
                     == memoryview(c["data"])[:done]):
            rows = list(c["rows"])
        else:
            done, rows = 0, []
        cut = data.rfind(b"\n") + 1
        if cut > done:
            rows.extend(_parse_rows(data[done:cut]))
            done = cut
        tail = _parse_rows(data[done:]) if len(data) > done else []
        c.update(data=data, done=done, rows=rows,
                 all=rows + tail if tail else rows, gen=c["gen"] + 1)
        return c["all"], c["gen"]


def load_rows() -> list[dict]:
    """Every row, oldest first. A torn line is skipped, never fatal, and a
    log that cannot be read is no rows — which grades nothing, the honest
    answer to "I could not look". Each row is the caller's own copy."""
    rows, _gen = _read_rows()
    return [dict(r) for r in rows]


def _rows_by_ts(stamps) -> dict[int, dict]:
    """Live findings rows, by id, from ONE read of the store."""
    want = {int(t) for t in stamps if t}
    if not want:
        return {}
    try:
        return {f["ts"]: f for f in findings_store.list_all()
                if f["ts"] in want}
    except Exception:  # noqa: BLE001 — a key we could not read is a key
        return {}      # this row goes without; the row is still written


def record_look(batch: list[dict], verdicts: dict, run_id: str = "",
                now: float | None = None) -> int:
    """One row per signal a first look judged. Returns how many were
    written; never raises.

    The key of a filed row is read here, off the store, because the
    ledger an ending writes is keyed by that row's TEXT, and by the time
    the nightly join wants it the row may be settled and gone.
    """
    try:
        now = _now(now)
        tier = resident.tier_for(resident.JOB_FIRST_LOOK)
        by_ts = _rows_by_ts(int((s or {}).get("finding_ts") or 0)
                            for s in batch or [])
        out = []
        for i, signal in enumerate(batch or [], 1):
            if not isinstance(signal, dict):
                continue
            answer = (verdicts or {}).get(i) or {
                "verdict": "watch", "why": resident.SKIPPED, "forced": True,
                "fallback": True}
            ts = int(signal.get("finding_ts") or 0)
            row = by_ts.get(ts)
            out.append({
                "id": _rid(now), "at": int(now), "stage": "look",
                "run_id": str(run_id or "")[:64], "tier": tier, "idx": i,
                "kind": str(signal.get("kind") or ""),
                "subject": str(signal.get("subject") or "")[:160],
                "entity": _entity_of(signal, row),
                "source": str(signal.get("source") or "")[:64],
                "verdict": str(answer.get("verdict") or "watch"),
                "why": str(answer.get("why") or "")[:MAX_WHY],
                "forced": bool(answer.get("forced")),
                "fallback": bool(answer.get("fallback")),
                "already": str(answer.get("already") or ""),
                "finding_ts": ts,
                "key": findings_store.normalize(row["text"]) if row else "",
                "flags": _flags(signal),
                # How far from usual the reading was, in its own spreads,
                # when the look judged it (`server._settled_moves`), so a
                # later move no further out can be let go without a look.
                "sigmas": _sigmas(signal.get("sigmas")),
                # And the state a change that is not a number moved to, so
                # the same move earlier looks let go is too.
                "to": moved_to(signal),
                # The owner's earlier Wrong answer the look rested on, by
                # the id it was handed (#2534); "" when none, or when the
                # id named no answer about this subject.
                "relied_on": str(answer.get("relied_on") or ""),
            })
        _append(out)
        return len(out)
    except Exception:  # noqa: BLE001 — never fail the look being recorded
        return 0


def _sigmas(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return round(float(value), 2) if math.isfinite(value) else None


def moved_to(signal: dict) -> str:
    """The state a state change moved its subject to, when that is not a
    number (a script that finished, a light switched on), read off the
    signal's own evidence row for its subject; "" otherwise."""
    if not isinstance(signal, dict) or signal.get("kind") != "state":
        return ""
    subject = str(signal.get("subject") or "")
    for ev in signal.get("evidence") or ():
        if isinstance(ev, dict) and ev.get("entity") == subject:
            value = str(ev.get("value") or "").strip()
            try:
                float(value)
            except ValueError:
                return value[:40]
            return ""
    return ""


def dismissed_states(rows: list[dict], subject: str, since: float) -> list[str]:
    """`dismissed_moves` for a change that is not a number: the states
    first looks let this subject move to since ``since`` without a second
    thought, counted only after the last look or investigation that kept
    it."""
    return [str(v) for v in _dismissed(rows, subject, since, "to") if v]


def dismissed_moves(rows: list[dict], subject: str, since: float) -> list[float]:
    """The moves (in the entity's own spreads) first looks let go for this
    subject since ``since``, counted only after the last look or
    investigation that kept it (#2043): a look that watched or raised it,
    or an investigation that filed about it, starts the count again. A
    look that came back unreadable is no answer either way."""
    return [s for s in (_sigmas(v) for v in _dismissed(
        rows, subject, since, "sigmas")) if s is not None]


def _dismissed(rows: list[dict], subject: str, since: float,
               field: str) -> list:
    """``field`` of each look that let this subject go since ``since``,
    after the last look or investigation that kept it."""
    out: list = []
    for row in rows or ():
        if (not isinstance(row, dict) or row.get("subject") != subject
                or float(row.get("at") or 0) < since):
            continue
        stage, verdict = row.get("stage"), row.get("verdict")
        if stage == "look" and not row.get("fallback"):
            if verdict != "ignore" or row.get("forced"):
                out = []
                continue
            if row.get(field) is not None:
                out.append(row.get(field))
        elif stage == "investigate" and verdict in SURFACED_RESULTS:
            out = []
    return out


def record_investigation(signal: dict, result: str, *, run_id: str = "",
                         now: float | None = None, why: str = "",
                         asked: str = "", refines: int = 0,
                         row: dict | None = None, case: dict | None = None,
                         escalated: bool = False) -> bool:
    """One row for what an investigation came to. Never raises.

    ``row`` is the findings row it filed, rewrote or held — its id and its
    text's key are what the join reads an ending by. ``refines`` is the
    row the signal came from; for a run that made no claim about a row it
    was sent to look at, that row is the subject of the verdict.
    """
    try:
        if result not in INVESTIGATION_RESULTS:
            return False
        now = _now(now)
        case = case or {}
        target = row if isinstance(row, dict) else None
        case_ts = int((target or {}).get("ts") or 0)
        if not target and refines:
            target = _rows_by_ts([refines]).get(int(refines))
        text = str((target or {}).get("text") or case.get("text") or "")
        try:
            confidence = (round(float(case["confidence"]), 3)
                          if case.get("confidence") is not None else None)
        except (TypeError, ValueError):
            confidence = None
        job = "synthesis" if escalated else resident.JOB_INVESTIGATE
        _append([{
            "id": _rid(now), "at": int(now), "stage": "investigate",
            "run_id": str(run_id or "")[:64],
            "tier": resident.tier_for(job),
            "kind": str((signal or {}).get("kind") or ""),
            "subject": str((signal or {}).get("subject") or "")[:160],
            "entity": _entity_of(signal, target),
            "source": str((signal or {}).get("source") or "")[:64],
            "verdict": result,
            "why": str(why or case.get("claim") or "")[:MAX_WHY],
            "asked": str(asked or "")[:MAX_ASKED],
            "finding_ts": int(refines or 0),
            "case_ts": case_ts,
            "key": findings_store.normalize(text) if text else "",
            "confidence": confidence,
            "stakes": str(case.get("stakes") or ""),
            "escalated": bool(escalated),
            "flags": _flags(signal),
        }])
        return True
    except Exception:  # noqa: BLE001
        return False


def note_undone(ts: int, text: str = "", now: float | None = None) -> bool:
    """A fix brAIn made on this row was put back. Never raises.

    The one outcome no store keeps: `unfix` sets the row back to `open`
    and the fact that a person reversed brAIn's change is otherwise gone.
    """
    try:
        now = _now(now)
        _append([{"id": _rid(now), "at": int(now), "stage": "undone",
                  "case_ts": int(ts or 0),
                  "key": findings_store.normalize(text) if text else ""}])
        return True
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------------------
# The join
# ---------------------------------------------------------------------------

def classify(row: dict) -> str:
    """Which of `CLASSES` a log row is."""
    stage = row.get("stage")
    verdict = row.get("verdict")
    if stage == "look":
        if row.get("fallback"):
            return "unjudged"
        if verdict == "ignore":
            return "dismissed"
        if int(row.get("finding_ts") or 0):
            # Every verdict but `ignore` elevates a filed row: it is on the
            # list because the look said so.
            return "surfaced"
        return "deferred" if verdict == "watch" else "sent"
    if stage == "investigate":
        if verdict in SURFACED_RESULTS:
            return "surfaced"
        if verdict in DISMISSED_RESULTS:
            return "dismissed"
    return "unjudged"


def covered(row: dict) -> bool:
    """Whether a look set this row aside as ANOTHER open card's problem.

    The look's `already` word says so; a row logged before the word was
    kept says it in its reason, which `parse_first_look` reads the same
    way. "Another card has this" is not "this is nothing": when the
    household then folds the row into that card, or confirms the card,
    the look was right (#547).
    """
    if row.get("stage") != "look":
        return False
    if "already" in row:
        return row.get("already") == "duplicate"
    return triage.says_duplicate(row.get("why"))


def _agree(klass: str, outcome: str, covered_by_card: bool = False):
    """Whether a verdict agreed with what the household did. None is "no
    label": a row nobody answered grades nothing either way.

    A row passed over as another open card's problem agrees with that
    problem being real — it was confirmed THROUGH the card it named. Only
    a person pulling the held row back out says it was its own problem.
    """
    if klass == "surfaced":
        return {"confirmed": True, "wrong": False}.get(outcome)
    if klass == "dismissed":
        if outcome == "wrong":
            return True
        if covered_by_card and outcome == "confirmed":
            return True
        if outcome in ("confirmed", "put_back", "missed"):
            return False
    return None


def _answer_for(entry: dict | None, at: int) -> tuple[str, int, str] | None:
    """The settled answer that ended a verdict made at ``at``, as
    ``(kind, ended_at, note)``, or None when the ledger holds none for it.

    The ledger keeps ONE entry per key, and an answer is not for ever: a
    right one (`fixed`/`accepted`) lapses once the problem is over
    (`findings_store._suppresses`), and when the same problem comes back
    and is answered again the new entry REPLACES the lapsed one, carrying
    `previous_at` — the stamp of the answer before it. A lapsed entry is
    still the evidence it always was. And every answer a recurrence
    replaces was a right one, because only right answers lapse — so a
    verdict made before `previous_at` was confirmed by it, whatever the
    later answer says: that answer is about a later occurrence. Reading the
    replacement alone graded a report from March by a Wrong pressed in
    July about the problem coming back, which is a recurrence and not a
    verdict on March. Only a chain of right answers can be replaced, so
    one `previous_at` is enough however many times it has come back.
    """
    if entry is None:
        return None
    ts = int(entry.get("ts") or 0)
    previous = int(entry.get("previous_at") or 0)
    if previous and at - SETTLE_SLACK_S <= previous:
        return CONFIRMED_KINDS[0], previous, ""
    if ts < at - SETTLE_SLACK_S:
        return None
    return str(entry.get("kind") or ""), ts, str(entry.get("note") or "")


def grade(rows: list[dict], findings: list[dict], settled: list[dict],
          now: float | None = None) -> list[dict]:
    """Every verdict row with what happened next. Pure over its inputs.

    Each graded row gains ``outcome`` (one of `OUTCOMES`), ``class``,
    ``agree`` (True / False / None), ``ended_at`` and ``note`` — the
    homeowner's own words where an ending carried some.
    """
    now = _now(now)
    ctx = _grade_context(rows, findings, settled)
    return [_grade_row(row, ctx, now) for row in ctx["verdicts"]]


def _grade_context(rows: list[dict], findings: list[dict],
                   settled: list[dict]) -> dict:
    """What every row's grade reads besides the row and the clock: the live
    rows, the ledger, the undos and which subjects were confirmed when.
    `grade`'s first half, kept apart so `_graded_entry` can tell whether a
    longer log changed it for the rows it has already graded."""
    live = {int(f.get("ts") or 0): f for f in findings or []
            if isinstance(f, dict)}
    by_key: dict[str, dict] = {}
    for entry in settled or []:
        if isinstance(entry, dict) and entry.get("key"):
            by_key[str(entry["key"])] = entry
    undone: dict[int, int] = {}
    undone_keys: dict[str, int] = {}
    verdicts: list[dict] = []
    for row in rows or []:
        if row.get("stage") == "undone":
            if int(row.get("case_ts") or 0):
                undone[int(row["case_ts"])] = int(row.get("at") or 0)
            if row.get("key"):
                undone_keys[str(row["key"])] = int(row.get("at") or 0)
        elif row.get("stage") in ("look", "investigate"):
            verdicts.append(row)

    # Which subjects each key is about. The ledger records no subject, so
    # it is read off what the log said about that key and off the live
    # rows that still carry their entity.
    key_subjects: dict[str, set[str]] = {}
    for row in verdicts:
        if row.get("key"):
            bag = key_subjects.setdefault(str(row["key"]), set())
            for name in (row.get("subject"), row.get("entity")):
                if name:
                    bag.add(str(name))
    for f in live.values():
        if f.get("text") and f.get("entity_id"):
            key_subjects.setdefault(findings_store.normalize(f["text"]),
                                    set()).add(str(f["entity_id"]))
    confirmed_at: dict[str, list[int]] = {}
    for key, entry in by_key.items():
        # A recurrence's `previous_at` is a right answer the replacement
        # wrote over (`_answer_for`), so it confirmed its subject too.
        stamps = [int(entry.get("previous_at") or 0)]
        if entry.get("kind") in CONFIRMED_KINDS:
            stamps.append(int(entry.get("ts") or 0))
        for subject in key_subjects.get(key, ()):
            confirmed_at.setdefault(subject, []).extend(t for t in stamps if t)
    ctx = {"live": live, "by_key": by_key, "undone": undone,
           "undone_keys": undone_keys, "confirmed_at": confirmed_at,
           "verdicts": verdicts}
    ctx["misses"] = _misses(ctx)
    return ctx


def _confirmed_after(row: dict, confirmed_at: dict[str, list[int]]) -> list[int]:
    """When the thing this verdict is about became a confirmed case, for
    every time that was within `MISSED_WINDOW_S` of the verdict."""
    at = int(row.get("at") or 0)
    names = {s for s in (row.get("subject"), row.get("entity")) if s}
    return [t for s in names for t in confirmed_at.get(s, ())
            if at < t <= at + MISSED_WINDOW_S]


def _misses(ctx: dict) -> dict[int, int]:
    """`{id(row): confirmed at}` for the verdicts that missed a confirmed
    case: ONE per thing and case, the last look that passed it over. A
    sensor that changes all day is passed over dozens of times before its
    one card is confirmed, and counted dozens of times over that card was
    a pattern all by itself. Keyed on the row object, which the caller and
    the cache both hold."""
    latest: dict[tuple[int, str], dict] = {}
    for row in ctx["verdicts"]:
        after = _confirmed_after(row, ctx["confirmed_at"])
        if not after or classify(row) != "dismissed" or covered(row) \
                or _ending(row, ctx, "dismissed")[0] not in ("pending",
                                                             "cleared"):
            continue
        name = str(row.get("entity") or row.get("subject"))
        for t in after:
            best = latest.get((t, name))
            if best is None or _at(row) >= _at(best):
                latest[(t, name)] = row
    out: dict[int, int] = {}
    for (t, _name), row in latest.items():
        out[id(row)] = min(t, out.get(id(row), t))
    return out


def _ending(row: dict, ctx: dict, klass: str) -> tuple[str, int, str]:
    """`(outcome, ended_at, note)` as far as the row's OWN history says:
    its answer, its undo, or nothing yet."""
    live, by_key = ctx["live"], ctx["by_key"]
    undone, undone_keys = ctx["undone"], ctx["undone_keys"]
    at = int(row.get("at") or 0)
    row_ts = int(row.get("case_ts") or 0) or int(row.get("finding_ts") or 0)
    key = str(row.get("key") or "")
    outcome, ended_at, note = "pending", 0, ""
    answer = _answer_for(by_key.get(key) if key else None, at)
    # A row's id is a second-resolution stamp the store mints past what
    # is LIVE, so once a row is settled and gone its id can be handed to
    # the next one. Where the verdict knows its row's text, the text is
    # what says it is the same row; the id alone is the fallback.
    current = live.get(row_ts) if row_ts else None
    if current is not None and key and findings_store.normalize(
            current.get("text") or "") != key:
        current = None
    undone_at = (undone_keys.get(key, -1) if key
                 else undone.get(row_ts, -1) if row_ts else -1)
    if undone_at >= at:
        outcome = "undone"
        ended_at = undone_at
    elif answer is not None:
        kind, ended_at, note = answer
        outcome = ("confirmed" if kind in CONFIRMED_KINDS
                   else "wrong" if kind in WRONG_KINDS
                   else "pending")
        note = note[:MAX_NOTE]
    elif current is not None:
        triaged = current.get("triage") or {}
        if klass == "dismissed" and triaged.get("elevated_by_person"):
            outcome = "put_back"
    elif row_ts:
        # Gone, with nobody saying anything: the check stopped
        # reporting it or the case aged out. Not a label.
        outcome = "cleared"
    return outcome, ended_at, note


def _grade_row(row: dict, ctx: dict, now: float) -> dict:
    """One verdict row with what happened next — `grade`'s second half."""
    klass = classify(row)
    outcome, ended_at, note = _ending(row, ctx, klass)
    by_card = klass == "dismissed" and covered(row)
    if klass == "dismissed" and outcome in ("pending", "cleared"):
        # Passed over, and nothing has contradicted it yet — unless the
        # same thing became a confirmed case inside the window. A row
        # set aside as another card's problem is not: that card being
        # confirmed is the look's own reason coming true.
        # Only the last look before the case is the miss (`_misses`); an
        # earlier one is no label at all, because the case that followed
        # says neither that it was wrong nor that it stood.
        if id(row) in ctx["misses"]:
            outcome, ended_at = "missed", ctx["misses"][id(row)]
        elif (outcome == "pending" and now - _at(row) > STOOD_AFTER_S
              and (by_card
                   or not _confirmed_after(row, ctx["confirmed_at"]))):
            outcome = "stood"
    graded = dict(row)
    graded.update({"class": klass, "outcome": outcome,
                   "agree": _agree(klass, outcome, by_card),
                   "ended_at": ended_at, "note": note})
    return graded


def items(graded: list[dict]) -> list[dict]:
    """One entry per THING judged, not per verdict about it.

    A look elevates a row and an investigation then rewrites it: that is
    one card, and counting it twice is how "4 of 4 marked wrong" becomes
    "8 of 8". The thing is the row where there is one; a live signal's
    look that SENT it to an investigation folds into that investigation.
    Each item takes its LATEST judging verdict as its own, because a
    deeper look supersedes a cheaper one about the same row.
    """
    return _items(graded, None)[0]


def _row_key(g: dict) -> str:
    """The row a verdict is about: its id AND its text's key, because the
    store hands a settled row's id to the next row it files."""
    row_ts = int(g.get("case_ts") or 0) or int(g.get("finding_ts") or 0)
    return f"row:{row_ts}:{g.get('key') or ''}" if row_ts else ""


def _at(g: dict) -> int:
    return int(g.get("at") or 0)


def _item_of(key: str, rows: list[dict]) -> dict:
    """The entry for one thing, from every verdict about it, oldest first."""
    if len(rows) == 1:
        # Most things were judged once: the same entry as below, built
        # without the folding a longer history needs.
        row = rows[0]
        item = dict(row)
        item["item"] = key
        item["entity"] = row.get("entity") or ""
        item["flags"] = sorted(set(row.get("flags") or []))
        item["history"] = [{"stage": row.get("stage"),
                            "verdict": row.get("verdict"),
                            "at": row.get("at")}]
        return item
    judging = [r for r in rows if r.get("class") in ("surfaced", "dismissed")]
    final = (judging or rows)[-1]
    item = dict(final)
    item["item"] = key
    item["entity"] = next((r.get("entity") for r in reversed(rows)
                           if r.get("entity")), "")
    item["flags"] = sorted({f for r in rows for f in (r.get("flags") or [])})
    item["history"] = [{"stage": r.get("stage"), "verdict": r.get("verdict"),
                        "at": r.get("at")} for r in rows]
    return item


_UNRESUMABLE = object()


def _resumable(fold: dict | None, graded: list[dict]) -> int:
    """How many of `graded` an earlier fold already placed, when the fold
    can carry on from where it stopped; -1 when it must start again.

    It can when `graded` is the fold's rows (the very objects) and more,
    the new rows sort after every old one (so the order the old rows were
    placed in is unchanged), and no new investigation could be claimed by
    a look an old row SENT and nothing claimed — the one way a new row
    reaches back and moves an old one."""
    if (fold is None or _UNRESUMABLE in fold["unclaimed"]
            or not _same_rows(fold["graded"], graded)):
        return -1
    done = len(fold["graded"])
    try:
        fresh = graded[done:]
        if fresh and min(_at(g) for g in fresh) < fold["max_at"]:
            return -1
        for g in fresh:
            if g.get("stage") != "investigate":
                continue
            at = _at(g)
            for sent_at in fold["unclaimed"].get(g.get("subject"), ()):
                if sent_at <= at <= sent_at + LINK_S:
                    return -1
    except (TypeError, ValueError):
        return -1
    return done


def _items(graded: list[dict], fold: dict | None
           ) -> tuple[list[dict], dict]:
    """`items`, and the state of the fold that built them.

    Given the fold of an earlier, shorter `graded` (`_graded_entry`'s rows,
    which keep their identity while the log only grows), it places only
    the new rows and builds only the things they touched — the same answer
    `items` gives from scratch, which it falls back to whenever
    `_resumable` cannot promise that. The fold holds its rows, so an
    identity is never mistaken for a row that has since gone."""
    done = _resumable(fold, graded)
    if done < 0:
        fold = {"graded": [], "groups": {}, "order": [], "claimed": set(),
                "unclaimed": {}, "max_at": 0, "invs": [], "built": {}}
        done = 0
    groups = dict(fold["groups"])
    order = list(fold["order"])
    claimed = set(fold["claimed"])
    unclaimed = {k: list(v) for k, v in fold["unclaimed"].items()}
    fresh = sorted(graded[done:], key=_at)
    investigations = fold["invs"] + [g for g in fresh
                                     if g.get("stage") == "investigate"]
    touched: set[str] = set()

    def place(key: str, row: dict) -> None:
        if key not in groups:
            groups[key] = []
            order.append(key)
        elif key not in touched:
            groups[key] = list(groups[key])  # the old fold keeps its own
        touched.add(key)
        groups[key].append(row)

    for g in fresh:
        key = _row_key(g)
        if key:
            place(key, g)
            continue
        if g.get("class") == "sent":
            at = _at(g)
            for inv in investigations:
                if (str(inv.get("id")) not in claimed
                        and inv.get("subject") == g.get("subject")
                        and at <= _at(inv) <= at + LINK_S):
                    claimed.add(str(inv.get("id")))
                    place(_row_key(inv) or f"v:{inv.get('id')}", g)
                    break
            else:
                try:
                    unclaimed.setdefault(g.get("subject"), []).append(at)
                except TypeError:
                    # A subject no dict can hold: no later fold may assume
                    # this look stays unclaimed, so none resumes this one.
                    unclaimed.setdefault(_UNRESUMABLE, []).append(at)
                place(f"v:{g.get('id')}", g)
            continue
        # An investigation with no row of its own: the look that sent it
        # was filed under this same key above, so the two fold into one.
        place(f"v:{g.get('id')}", g)

    built = dict(fold["built"])
    for key in touched:
        built[key] = _item_of(key, groups[key])
    out = [built[key] for key in order]
    return out, {"graded": graded, "groups": groups, "order": order,
                 "claimed": claimed, "unclaimed": unclaimed,
                 "max_at": max([fold["max_at"]] + [_at(g) for g in fresh]),
                 "invs": investigations, "built": built}


def _blank() -> dict:
    return {"items": 0, "surfaced": 0, "dismissed": 0, "confirmed": 0,
            "wrong": 0, "missed": 0, "passed_ok": 0, "undone": 0,
            "cleared": 0, "stood": 0, "pending": 0, "flags": [],
            "last_confirmed_at": 0, "last_wrong_at": 0,
            "last_refused_at": 0, "recent_wrong": 0, "recent_missed": 0,
            "whys": [], "notes": []}


def tallies(graded_items: list[dict],
            only: tuple[str, ...] = ("source", "entity", "kind"),
            ) -> dict[str, dict[str, dict]]:
    """Per scope — by producer, by entity, by kind — how its items went.

    ``only`` names the scopes wanted; each scope's tally is its own, so
    leaving one out changes nothing about the others (`overruled` reads
    the entity scope alone, once per look)."""
    scopes: dict[str, dict[str, dict]] = {"source": {}, "entity": {}, "kind": {}}
    # Each tally's flags as a set while counting, sorted once at the end:
    # the same sorted union, without re-sorting it once per item.
    flags: dict[int, tuple[dict, set]] = {}
    # When each Wrong on a raise and each miss ended, for `recent_*`.
    stamps: dict[int, tuple[list, list]] = {}
    for it in graded_items:
        klass, outcome = it.get("class"), it.get("outcome")
        for scope in only:
            name = it.get(scope)
            if not name:
                continue
            table = scopes[scope]
            t = table.get(str(name))
            if t is None:
                t = table[str(name)] = _blank()
                flags[id(t)] = (t, set())
                stamps[id(t)] = ([], [])
            t["items"] += 1
            ended = int(it.get("ended_at") or 0)
            if outcome == "wrong":
                # "Not a problem", said of a row that was shown or of one
                # that was held: either way the latest word on it.
                t["last_refused_at"] = max(t["last_refused_at"], ended)
            if klass == "surfaced":
                t["surfaced"] += 1
                if outcome in ("confirmed", "wrong"):
                    t[outcome] += 1
                    stamp = f"last_{outcome}_at"
                    t[stamp] = max(t[stamp], ended)
                    if outcome == "wrong":
                        stamps[id(t)][0].append(ended)
            elif klass == "dismissed":
                t["dismissed"] += 1
                if it.get("agree") is False:
                    t["missed"] += 1
                    stamps[id(t)][1].append(ended)
                    # Something passed over turned out to matter, which is
                    # a confirmation of the scope as much as a Done is.
                    t["last_confirmed_at"] = max(t["last_confirmed_at"], ended)
                elif it.get("agree") is True:
                    t["passed_ok"] += 1
            if outcome in ("undone", "cleared", "stood", "pending"):
                t[outcome] += 1
            flags[id(t)][1].update(it.get("flags") or [])
            # The NEWEST few: items arrive oldest first, and what the
            # household said last week is the better evidence of what is
            # true now than what it said in March.
            if it.get("why"):
                t["whys"] = (t["whys"] + [str(it["why"])[:160]])[-5:]
            if it.get("note"):
                t["notes"] = (t["notes"] + [str(it["note"])[:MAX_NOTE]])[-5:]
    for t, seen in flags.values():
        t["flags"] = sorted(seen)
        # The Wrongs and misses inside a judgement's lifetime of the
        # newest answer on the scope: what the household says now, not
        # what it said months ago (`_louder`).
        since = (max(t["last_wrong_at"], t["last_confirmed_at"])
                 - JUDGEMENT_TTL_DAYS * 86400)
        wrongs, misses = stamps[id(t)]
        t["recent_wrong"] = sum(1 for at in wrongs if at >= since)
        t["recent_missed"] = sum(1 for at in misses if at >= since)
    return scopes


# Stated confidence, bucketed. An investigation's 0–1 is the one number a
# model states about itself, and the household's endings are what say
# whether it meant anything.
CAL_BUCKETS = ((0.0, 0.5), (0.5, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.0001))
# Below this many labelled cases a bucket's rate is an anecdote.
CAL_MIN = 5


def calibration(graded: list[dict]) -> list[dict]:
    """Stated confidence against the confirmed rate, per bucket."""
    out = []
    for lo, hi in CAL_BUCKETS:
        n = agreed = 0
        for g in graded:
            if g.get("stage") != "investigate" or g.get("class") != "surfaced":
                continue
            conf = g.get("confidence")
            if conf is None or g.get("agree") is None:
                continue
            if lo <= float(conf) < hi:
                n += 1
                agreed += 1 if g["agree"] else 0
        out.append({"from": lo, "to": min(hi, 1.0), "labelled": n,
                    "confirmed": agreed,
                    "rate": round(agreed / n, 3) if n else None})
    return out


def calibration_line(table: list[dict]) -> str:
    """One sentence a prompt can read, or "" when no bucket has earned one.

    Composed here and never by a model: it is arithmetic about the model,
    and a model asked to describe its own reliability is the one author
    that sentence must not have.
    """
    parts = []
    for row in table:
        if row["labelled"] < CAL_MIN:
            continue
        lo, hi = int(round(row["from"] * 100)), int(round(row["to"] * 100))
        parts.append(f"at {lo}–{hi}% sure, the homeowner agreed "
                     f"{int(round(row['rate'] * 100))}% of the time "
                     f"({row['confirmed']} of {row['labelled']})")
    if not parts:
        return ""
    return ("When an investigation stated its confidence, " + "; ".join(parts)
            + ". Weigh your own stated confidence against that.")


# The last join, kept until something it read changes. A first look asks
# for the graded log every time it runs, and re-reading, re-grading and
# re-folding a log that only grows made every look slower than the one
# before it. What a row's grade reads is the row, the clock and
# `_grade_context`; so the last answer is served again when the log is the
# same rows (`_read_rows` hands back the same row objects for the lines it
# has already parsed), the context reads the same (`_context_view`) and the
# clock has crossed no row's `STOOD_AFTER_S` (the one way `now` enters: an
# answer holds for any `now` in (`lo`, `hi`]). A log that only GREW under an
# unchanged context keeps its graded rows and grades the new ones alone;
# anything else is graded afresh.
_GRADED_LOCK = threading.Lock()
_GRADED: dict = {"entry": None}


def _context_view(ctx: dict) -> tuple:
    """Every value of `_grade_context` that `_grade_row` reads, as plain
    values compared with ==: the text and the `elevated_by_person` of each
    live row, the ledger's four fields `_answer_for` reads, the undos, the
    confirmed stamps and which rows are the misses. An odd stored value is
    kept raw, so a grade that raised on it raises again rather than being
    served from here."""
    def elevated(f: dict):
        t = f.get("triage")
        return ("d", t.get("elevated_by_person")) if isinstance(t, dict) \
            else ("raw", t)
    live = {ts: (f.get("text"), elevated(f)) for ts, f in ctx["live"].items()}
    ledger = {k: (e.get("ts"), e.get("previous_at"), e.get("kind"),
                  e.get("note")) for k, e in ctx["by_key"].items()}
    return (live, ledger, ctx["undone"], ctx["undone_keys"],
            ctx["confirmed_at"], ctx["misses"])


def _stood_window(rows: list[dict], now: float) -> tuple[float, float]:
    """`(lo, hi)`: every `now'` with lo < now' <= hi puts the same rows past
    `STOOD_AFTER_S` (`now' - at > STOOD_AFTER_S`) as `now` does."""
    lo, hi = float("-inf"), float("inf")
    for row in rows:
        try:
            edge = int(row.get("at") or 0) + STOOD_AFTER_S
        except (TypeError, ValueError):
            # A stamp `grade` cannot read: never serve this answer again.
            return now, now - 1
        if edge < now:
            lo = max(lo, edge)
        else:
            hi = min(hi, edge)
    return lo, hi


def _same_rows(old: list[dict], new: list[dict]) -> bool:
    """Is `new` the rows of `old` (the very objects, in order) and perhaps
    more after them?"""
    return len(new) >= len(old) and all(map(operator.is_, old, new))


def _graded_entry(now: float) -> dict | None:
    """The cache entry for this `now`, graded afresh if anything it read
    changed. None when the stores cannot be read (an empty answer)."""
    try:
        rows, _gen = _read_rows()
        findings = findings_store.list_all()
        settled = findings_store.settled_listing()
    except Exception:  # noqa: BLE001
        return None
    with _GRADED_LOCK:
        ctx = _grade_context(rows, findings, settled)
        view = _context_view(ctx)
        verdicts = ctx["verdicts"]
        entry = _GRADED["entry"]
        kept: list[dict] = []
        lo, hi = float("-inf"), float("inf")
        if (entry is not None and entry["view"] == view
                and entry["lo"] < now <= entry["hi"]
                and _same_rows(entry["verdicts"], verdicts)):
            if len(verdicts) == len(entry["verdicts"]):
                return entry
            kept, lo, hi = entry["graded"], entry["lo"], entry["hi"]
        fresh = verdicts[len(kept):]
        new_lo, new_hi = _stood_window(fresh, now)
        # A new entry rather than the old one changed in place, so a caller
        # holding the old one still reads one consistent answer. The old
        # entry's folded items go with it, for `_items` to reuse what a
        # longer log left as it was.
        entry = {"view": view, "verdicts": verdicts,
                 "lo": max(lo, new_lo), "hi": min(hi, new_hi),
                 "graded": kept + [_grade_row(r, ctx, now) for r in fresh],
                 "items": None,
                 "fold": (entry or {}).get("fold") if kept else None}
        _GRADED["entry"] = entry
        return entry


def load_graded(now: float | None = None) -> list[dict]:
    """The join over the live stores. Never raises: an empty answer is the
    honest one when the stores cannot be read. Graded once per change of
    what it reads; each row is the caller's own copy."""
    now = _now(now)
    entry = _graded_entry(now)
    if entry is None:
        return []
    with _GRADED_LOCK:
        return [dict(g) for g in entry["graded"]]


_LOAD_GRADED = load_graded


def graded_items(now: float | None = None) -> list[dict]:
    """`items(load_graded(now))`, folded once per change of the log and the
    stores, not once per ask. Each item is the caller's own copy."""
    return _items_now(now)


def _items_now(now: float | None) -> list[dict]:
    """`graded_items` under a name the functions whose parameter is called
    `graded_items` can still reach.

    `load_graded` is the seam a stand-in replaces (a test's fixed record):
    when the module's own is not the one in place, the stand-in's answer is
    folded as given, exactly as `items(load_graded(now))` always did."""
    now = _now(now)
    if load_graded is not _LOAD_GRADED:
        return items(load_graded(now))
    entry = _graded_entry(now)
    if entry is None:
        return []
    with _GRADED_LOCK:
        if entry["items"] is None:
            entry["items"], entry["fold"] = _items(entry["graded"],
                                                   entry["fold"])
        return [dict(i) for i in entry["items"]]


def summary(graded: list[dict]) -> dict:
    """Counts a diagnostics reader can compare day to day."""
    by_outcome = {o: 0 for o in OUTCOMES}
    by_stage: dict[str, dict[str, int]] = {}
    for g in graded:
        by_outcome[g["outcome"]] = by_outcome.get(g["outcome"], 0) + 1
        stage = by_stage.setdefault(str(g.get("stage")), {"rows": 0,
                                                          "agreed": 0,
                                                          "disagreed": 0})
        stage["rows"] += 1
        if g.get("agree") is True:
            stage["agreed"] += 1
        elif g.get("agree") is False:
            stage["disagreed"] += 1
    return {"rows": len(graded), "by_outcome": by_outcome,
            "by_stage": by_stage}


def _top(scope: dict[str, dict], n: int = 20) -> dict[str, dict]:
    ranked = sorted(scope.items(), key=lambda kv: (-kv[1]["items"], kv[0]))
    return {k: {kk: vv for kk, vv in v.items() if kk not in ("whys", "notes")}
            for k, v in ranked[:n]}


def report(graded: list[dict], *, full: bool = False) -> dict:
    """What `GET /api/resident/outcomes` and the state file carry.

    Never the notes or the verdicts' sentences in the bounded form —
    those are somebody's words about their house, and the diagnostics
    payload is what `brain report` attaches to an issue.
    """
    its = items(graded)
    scopes = tallies(its)
    table = calibration(graded)
    out = {**summary(graded),
           "items": len(its),
           "tallies": {k: (_top(v, 200) if full else _top(v)) for k, v in
                       scopes.items()},
           "calibration": table,
           "calibration_line": calibration_line(table)}
    return out


# ---------------------------------------------------------------------------
# The state file
# ---------------------------------------------------------------------------

def load_state() -> dict:
    """Every way of failing reads as never joined, which makes the next
    pass due — one deterministic join, at no cost."""
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(state: dict) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        atomic_write.write_json(STATE_FILE, state)
    except OSError:
        # The join is cheap and runs again tomorrow; a state file that
        # would not write costs a re-run, never a lost verdict.
        pass


def join_due(now: float | None = None, state: dict | None = None) -> bool:
    state = load_state() if state is None else state
    return _now(now) - float(state.get("joined_at") or 0) >= JOIN_INTERVAL_S


def diagnostics() -> dict:
    """The row in `/api/diagnostics`: is the log being written, when did
    the join last run, what did reflect last do. A log nothing writes and
    a join that stopped look identical from every other screen."""
    state = load_state()
    try:
        size = VERDICTS_FILE.stat().st_size
    except OSError:
        size = 0
    return {
        "log_rows": _count_lines(),
        "log_bytes": size,
        "joined_at": int(state.get("joined_at") or 0) or None,
        "graded": (state.get("summary") or {}).get("by_outcome") or {},
        "items": int(state.get("items") or 0),
        "calibration_line": state.get("calibration_line") or "",
        "reflect": state.get("reflect") or {},
        "judgements": int(state.get("judgements") or 0),
        "captures_labelled": int(state.get("captures_labelled") or 0),
    }


# ---------------------------------------------------------------------------
# Worked examples
# ---------------------------------------------------------------------------

# How many past calls a look is shown, and in how many characters. A batch
# is thirty lines; a third of that again in examples is what a cheap tier
# can afford to read every ten minutes.
EXAMPLES_K = 8
EXAMPLES_CHARS = 1400
INVESTIGATE_EXAMPLES_K = 5
INVESTIGATE_EXAMPLES_CHARS = 900
# Only what a person answered (or what silence let stand) teaches anything.
# `cleared` and `pending` are absent: an example whose ending is "nothing
# yet" is a past call with no lesson in it.
EXAMPLE_OUTCOMES = ("confirmed", "wrong", "put_back", "missed", "undone",
                    "stood")


def similarity(signal: dict, item: dict) -> int:
    """How alike a past item is to this signal: subject > producer >
    kind-and-domain. Zero means not alike enough to be worth a line."""
    subject = str((signal or {}).get("subject") or "")
    if subject and subject in (item.get("subject"), item.get("entity")):
        return 3
    source = str((signal or {}).get("source") or "")
    # A producer as broad as the event bus is not a resemblance: every
    # state change in the house came through it.
    if source and source == item.get("source") and source not in (
            "eventbus", "finding"):
        return 2
    kind = str((signal or {}).get("kind") or "")
    if kind and kind == item.get("kind"):
        mine = signals.domain_of(subject) if "." in subject else ""
        theirs = signals.domain_of(str(item.get("entity") or item.get("subject")
                                       or ""))
        if mine and mine == theirs:
            return 1
    return 0


def similar(signal: dict, k: int = EXAMPLES_K,
            graded_items: list[dict] | None = None,
            now: float | None = None) -> list[dict]:
    """The `k` most similar past calls WITH their outcome, best first.

    Ties break on recency and then on the id, so the same batch is shown
    the same examples twice running — a prompt that changes under a run
    for no reason is a prompt nobody can reason about.
    """
    if graded_items is None:
        graded_items = _items_now(now)
    ranked = []
    for it in graded_items:
        if it.get("outcome") not in EXAMPLE_OUTCOMES:
            continue
        score = similarity(signal, it)
        if score <= 0:
            continue
        # A call the household actually answered teaches more than one
        # nobody contradicted, so silence ranks below a word at equal
        # resemblance — or a quiet week's `stood` rows crowd out the Wrong
        # somebody typed a reason under.
        strong = 0 if it.get("agree") is None else 1
        ranked.append((-score, -strong, -int(it.get("at") or 0),
                       str(it.get("id")), it))
    ranked.sort(key=lambda r: r[:4])
    return [r[4] for r in ranked[:max(0, int(k))]]


_SAID = {
    "ignore": "the look ignored it", "watch": "the look decided to watch it",
    "investigate": "the look sent it to an investigation",
    "act": "the look said act now",
    "filed": "an investigation filed a card", "refined":
    "an investigation rewrote the card", "held":
    "an investigation held it back", "no_claim":
    "an investigation found nothing to claim", "withdrawn":
    "a second look withdrew the claim",
}
_HAPPENED = {
    "confirmed": "the homeowner confirmed it was real",
    "wrong": "the homeowner said it was not a problem",
    "put_back": "the homeowner put it back on the list",
    "missed": "it became a confirmed problem within three days",
    "undone": "the homeowner undid brAIn's fix",
    "stood": "nobody disagreed for three days",
}


def _clean(text: str, n: int) -> str:
    return " ".join(str(text or "").split())[:n]


def example_line(item: dict, tz=None) -> str:
    """One past call as a line a model can read in one breath."""
    import datetime as dt  # noqa: PLC0415 — only the rendering needs it

    at = int(item.get("at") or 0)
    when = (dt.datetime.fromtimestamp(at, tz or dt.timezone.utc)
            .strftime("%a %d %b %H:%M") if at else "")
    said = _SAID.get(str(item.get("verdict")), str(item.get("verdict")))
    why = _clean(item.get("why"), 90)
    line = (f"{when} [{item.get('kind') or '?'}] "
            f"{item.get('entity') or item.get('subject') or '?'}: {said}"
            + (f' ("{why}")' if why else "")
            + f" → {_HAPPENED.get(str(item.get('outcome')), item.get('outcome'))}")
    note = _clean(item.get("note"), 100)
    if note:
        line += f' — they said: "{note}"'
    verdict = {True: " [right call]", False: " [wrong call]"}.get(item.get("agree"), "")
    return (line + verdict)[:320]


def examples_for(batch: list[dict], now: float | None = None, *,
                 k: int = EXAMPLES_K, limit_chars: int = EXAMPLES_CHARS,
                 tz=None, graded_items: list[dict] | None = None) -> list[str]:
    """Past calls like the ones in this batch, as lines. Never raises.

    Round-robin over the batch's signals, best match first for each, so a
    batch of twelve is not shown eight examples about the one sensor with
    the longest history. Bounded twice — `k` lines and `limit_chars` — and
    the same item is never shown twice.
    """
    try:
        if graded_items is None:
            graded_items = _items_now(now)
        if not graded_items:
            return []
        per_signal = [similar(s, k, graded_items) for s in batch or []
                      if isinstance(s, dict)]
        picked: list[dict] = []
        seen: set[str] = set()
        depth = 0
        while len(picked) < k and any(depth < len(p) for p in per_signal):
            for options in per_signal:
                if depth < len(options) and len(picked) < k:
                    it = options[depth]
                    if str(it.get("item")) not in seen:
                        seen.add(str(it.get("item")))
                        picked.append(it)
            depth += 1
        lines, used = [], 0
        for it in picked:
            line = example_line(it, tz)
            if used + len(line) + 1 > limit_chars:
                break
            lines.append(line)
            used += len(line) + 1
        return lines
    except Exception:  # noqa: BLE001 — an example block is a nicety, and a
        return []      # look that fell over over one is worse than none


def scope_subjects(batch: list[dict]) -> list[str]:
    """What a retrieval should be asked about for this batch: every
    subject and entity it names, and every check's own scope — which is
    where a judgement about a RULE is filed (`check:<id>`)."""
    out: list[str] = []
    for s in batch or []:
        if not isinstance(s, dict):
            continue
        for name in (s.get("subject"),
                     *[(e or {}).get("entity") for e in (s.get("evidence") or [])
                       if isinstance(e, dict)]):
            if name and str(name) not in out:
                out.append(str(name))
        source = str(s.get("source") or "")
        if source.startswith("check:") and source not in out:
            out.append(source)
    return out


# ---------------------------------------------------------------------------
# Passed over, and overruled — the look's own floor
# ---------------------------------------------------------------------------

# What a subject the household keeps overruling is floored at. The nightly
# reflect writes the same pattern as a `judgement:<scope>:louder` fact, but
# that fact needs a model run, the `learning` option and a retrieval that
# has room for it, and a house had a freezer passed over twenty times with
# every one of them marked as mattering. The arithmetic is the code's, so
# the floor is too: applied after the reply, like `resident.never_ignore`.
OVERRULED_FLOOR = "investigate"


def overruled(graded_items: list[dict], refused: dict[str, int] | None = None,
              sooner=None) -> dict[str, str]:
    """`{entity: counts}` for every subject whose passed-over record is
    lopsided the louder way (`_louder`), which one whose LAST answer was
    "not a problem" never is. ``refused`` is `refused_at` over the ledger.
    ``sooner(entity)`` names what a floor may not wait for (a lock, a door,
    a leak, cold food, a temperature): `LOUD_MIN_SOONER` cases are enough there. Never a
    person or their phone, `candidates`' rule. Pure; an unreadable log is
    {}."""
    out: dict[str, str] = {}
    for name, t in (tallies(graded_items or [], only=("entity",))
                    .get("entity") or {}).items():
        if _is_person_scope(name):
            continue
        counts = _louder(t, (refused or {}).get(name, 0),
                         LOUD_MIN_SOONER if sooner and sooner(name)
                         else LOUD_MIN)
        if counts:
            out[name] = counts
    return out


def _overruled_name(signal: dict, record: dict[str, str]) -> str:
    for name in (_entity_of(signal), str(signal.get("subject") or "")):
        if name and name in (record or {}):
            return name
    return ""


def overruled_floors(batch: list[dict],
                     record: dict[str, str]) -> dict[int, tuple[str, str]]:
    """`{1-based index: (floor, why)}` for the signals in this batch whose
    subject is in `overruled`'s record — what `resident.parse_first_look`
    takes as ``floors``."""
    out: dict[int, tuple[str, str]] = {}
    for i, signal in enumerate(batch or [], 1):
        name = _overruled_name(signal, record) if isinstance(signal, dict) else ""
        if name:
            out[i] = (OVERRULED_FLOOR, "passing it over has been overruled "
                                       f"before ({record[name]})")
    return out


def overruled_lines(batch: list[dict], record: dict[str, str]) -> list[str]:
    """The same record as prompt lines, one per subject in this batch."""
    lines: list[str] = []
    for signal in batch or []:
        name = _overruled_name(signal, record) if isinstance(signal, dict) else ""
        line = f"{name}: {record[name]}" if name else ""
        if line and line not in lines:
            lines.append(line)
    return lines


# ---------------------------------------------------------------------------
# Judgements — what the nightly reflect run is allowed to write
# ---------------------------------------------------------------------------

JUDGEMENT_PREFIX = "judgement:"
CALIBRATION_PREDICATE = "judgement:calibration"
# A judgement about brAIn's own judgement, not about the house. Filed under
# a subject no run is about by default, so it never lands in the core
# facts every card run reads — only the investigation asks for it.
CALIBRATION_SUBJECT = "check:resident"
DIRECTIONS = ("quieter", "louder")
# Below this many labelled items a pattern is an anecdote.
MIN_LABELLED = 3
# …and this lopsided before it is a pattern.
QUIET_SHARE = 0.75
# Confirmed cases, one miss each (`_misses`): a single confirmed card is a
# report that was right, not a thing this home teaches.
LOUD_MIN = 3
# …and for a look's floor (never a judgement) on what may not wait for a
# third: it costs an investigation, and being late costs the food.
LOUD_MIN_SOONER = 2
LOUD_SHARE = 0.5
JUDGEMENT_TTL_DAYS = 30
JUDGEMENT_CONFIDENCE = 0.9
MAX_CANDIDATES = 12
MAX_LESSON = 160
# The flags that mean a judgement may never make the loop quieter. The
# floor in `parse_first_look` would overrule it anyway; refusing it here
# means the floor is never the only thing in the way.
NEVER_QUIETER_FLAGS = ("safety", "protected", "hot")
SAFETY_SOURCES = ("safety",)
# Words a lesson may not contain. Over-matching costs one lesson nobody
# got; under-matching writes a sentence about a person into a store every
# run reads — so the list is generous, `curiosity`'s trade one module over.
PRIVATE_RE = re.compile(
    r"\b(asleep|sleep\w*|awake|ill|illness|sick\w*|health\w*|medic\w*|"
    r"hospital\w*|pregnan\w*|whereabouts|away from home|nobody home|"
    r"no ?one (?:is |was )?home|(?:is|was|were) (?:not )?home|holiday\w*|"
    r"vacation\w*|visitor\w*|guest\w*|lover|affair|drunk|teen\w*|kid\w*|"
    r"child\w*|baby|babies|wife|husband|partner|girlfriend|boyfriend)\b",
    re.IGNORECASE)
_COUNT_RE = re.compile(r"\b\d+\s*(?:of|out of|/)\s*\d+\b|\d+\s*%")
_ID_RE = re.compile(r"\b[a-z0-9_]+\.[a-z0-9_]+\b")


def _is_person_scope(name: str) -> bool:
    return signals.domain_of(name) in signals.PERSON_DOMAINS or name.startswith(
        "person:")


def _louder(t: dict, refused: int = 0, least: int = LOUD_MIN) -> str:
    """The code's counts when a scope's passed-over record is lopsided the
    LOUD way (``least`` confirmed cases, `LOUD_SHARE`), else "". One test
    for the nightly candidate and the look's floor, so the two cannot
    disagree. A scope whose latest answer was "not a problem" (its own, or
    ``refused``, the ledger's for a row no look judged) teaches nothing
    louder: that is the household saying it is loud enough."""
    if max(t["last_refused_at"], refused) > t["last_confirmed_at"]:
        return ""
    passed = t["missed"] + t["passed_ok"] + t["stood"]
    if t["missed"] >= least and passed and t["missed"] / passed >= LOUD_SHARE:
        return f"{t['missed']} of {passed} it passed over turned out to matter"
    return ""


def refused_at(settled: list[dict]) -> dict[str, int]:
    """`{entity or check: when}` for the newest "not a problem" the ledger
    holds about each, whether or not a look ever judged that row."""
    out: dict[str, int] = {}
    for entry in settled or []:
        if not isinstance(entry, dict) or entry.get("kind") not in WRONG_KINDS:
            continue
        for name in _scopes_of(entry):
            out[name] = max(out.get(name, 0), int(entry.get("ts") or 0))
    return out


def _scopes_of(row: dict) -> set[str]:
    """The names a judgement about this row could be filed under."""
    source = str(row.get("source") or "")
    names = {str(row.get("entity_id") or "")}
    if source.startswith("check:"):
        names.add(source)
    return names - {""}


def louder_about(judgements: list[dict], row: dict) -> list[dict]:
    """The louder judgements a Wrong on this finding ends: those filed
    under its entity or its check."""
    names = _scopes_of(row or {})
    return [f for f in judgements
            if str(f.get("predicate") or "").endswith(":louder")
            and str(f.get("subject") or "") in names]


def candidates(scopes: dict[str, dict[str, dict]],
               refused: dict[str, int] | None = None) -> list[dict]:
    """The scopes whose record is lopsided enough to be worth a sentence.
    ``refused`` is `refused_at` over the ledger.

    Deterministic, and the half that decides WHETHER: the model is only
    ever asked to say what a pattern this already found means, never to
    find one. A scope about a person or their phone is never a candidate
    in either direction — a judgement that "this person's arrivals are
    nothing" is a sentence about somebody's whereabouts.
    """
    out: list[dict] = []
    pools = (("entity", scopes.get("entity") or {}),
             ("check", {k: v for k, v in (scopes.get("source") or {}).items()
                        if k.startswith("check:")}))
    for scope, pool in pools:
        for name, t in pool.items():
            if _is_person_scope(name):
                continue
            labelled = t["confirmed"] + t["wrong"]
            passed = t["missed"] + t["passed_ok"] + t["stood"]
            row = None
            # A quieter judgement needs the LAST word on the scope to have
            # been "not a problem": a case confirmed after the run of
            # wrongs ends the judgement (`superseded`) and the arithmetic
            # must not put it straight back the next night.
            if (labelled >= MIN_LABELLED and t["wrong"] / labelled >= QUIET_SHARE
                    and t["last_wrong_at"] > t["last_confirmed_at"]
                    and not set(t["flags"]) & set(NEVER_QUIETER_FLAGS)
                    and name not in SAFETY_SOURCES
                    and name[len("check:"):] not in signals.SAFETY_FLAG_CHECKS):
                row = {"direction": "quieter",
                       "counts": f"{t['wrong']} of {labelled} it raised were "
                                 "marked not a problem"}
            elif louder := _louder(t, (refused or {}).get(name, 0)):
                row = {"direction": "louder", "counts": louder}
            if row is None:
                continue
            out.append({"scope": scope, "subject": name, **row,
                        "whys": list(t["whys"]), "notes": list(t["notes"]),
                        "weight": labelled + passed})
    out.sort(key=lambda c: (-c["weight"], c["scope"], c["subject"]))
    return out[:MAX_CANDIDATES]


REFLECT_SCHEMA = {
    "type": "object",
    "properties": {
        "lessons": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer", "minimum": 1,
                           "description": "The pattern's number."},
                    "lesson": {"type": "string", "description":
                               "One plain sentence under twenty words, no "
                               "numbers, or \"\"."},
                },
                "required": ["id", "lesson"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["lessons"],
    "additionalProperties": False,
}

# Person-facing: a lesson is filed as a fact a person can read on the
# Knowledge tab and every later look is handed. The homeowner's words are
# outside text, so they are fenced. A tool-less schema run; the counts are
# appended by code, which is why this one forbids numbers outright.
REFLECT_SYSTEM = prompt_kit.assemble(
    "You read the record of how one household answered the calls brAIn "
    "made about their home, and write down what it teaches.",
    inputs=(
        "Each numbered PATTERN was found by arithmetic, not by you: one "
        "thing in the home (a sensor, a device, or a rule brAIn runs) where "
        "brAIn kept being wrong in the same direction. \"quieter\" means "
        "brAIn kept raising it and the homeowner kept saying it was not a "
        "problem; \"louder\" means brAIn kept passing it over and it turned "
        "out to matter. You are given the reasons brAIn gave at the time "
        "and the homeowner's own words where they left some."),
    tools="",
    good=(
        "ONE lesson per pattern: a plain sentence under twenty words saying "
        "what is actually true of this home that explains the record. Say "
        "WHAT it is, never how often — the counts are added to your "
        "sentence by code."),
    example=(
        "\"the hall landing motion sensor at night is the cat\"; \"the "
        "garage freezer's drifts have been real every time\"."),
    rules="""\
- Write no numbers at all.
- If the record does not explain itself — no reason and no words from
  the homeowner that point anywhere — leave the lesson EMPTY. An empty
  lesson costs nothing; an invented one teaches brAIn something false.
- If the only explanation is about a person rather than the house, leave
  the lesson EMPTY.""",
)


def reflect_prompt(cands: list[dict]) -> str:
    """The patterns, numbered, with the evidence each was found from."""
    parts = ["What does each of these patterns teach about this home?\n"]
    for i, c in enumerate(cands, 1):
        what = ("a rule brAIn runs: " + c["subject"][len("check:"):]
                if c["scope"] == "check" else "this thing: " + c["subject"])
        parts.append(f"{i}. {c['direction'].upper()} — {what} ({c['counts']})")
        for why in c["whys"][:4]:
            parts.append(f"   brAIn said: {_clean(why, 140)}")
        for note in c["notes"][:4]:
            parts.append(f'   the homeowner said: "{_clean(note, 140)}"')
    parts.append("\nReply with the JSON contract and nothing else.")
    return "\n".join(parts)


def parse_reflect(obj, cands: list[dict]) -> dict[int, str]:
    """`{1-based index: lesson}` for the lessons that survive the rules.

    Everything a model wrote is checked in code before it becomes a fact:
    an index outside the list, an empty or over-long sentence, one that
    names a person's health or whereabouts, one that writes its own counts
    (the counts are the arithmetic's, and a model's would be invented),
    one naming any entity id but its own scope's. A refusal drops that
    lesson and nothing else.
    """
    if isinstance(obj, str):
        try:
            obj = json.loads(obj)
        except ValueError:
            return {}
    listed = obj.get("lessons") if isinstance(obj, dict) else None
    out: dict[int, str] = {}
    if not isinstance(listed, list):
        return out
    for row in listed:
        if not isinstance(row, dict):
            continue
        try:
            idx = int(row.get("id"))
        except (TypeError, ValueError):
            continue
        if not 1 <= idx <= len(cands) or idx in out:
            continue
        lesson = _clean(row.get("lesson"), 400).strip(" .")
        if not lesson or len(lesson) > MAX_LESSON:
            continue
        if PRIVATE_RE.search(lesson) or _COUNT_RE.search(lesson):
            continue
        own = cands[idx - 1]["subject"]
        ids = [m for m in _ID_RE.findall(lesson.lower())
               if m not in (own, own[len("check:"):])]
        if ids:
            continue
        out[idx] = lesson
    return out


def judgement_text(cand: dict, lesson: str) -> str:
    """The fact as stored: the model's sentence, then the code's counts,
    said as brAIn's own: nobody in the home said either."""
    return (f"brAIn's own count of its past calls ({cand['direction']}): "
            f"{lesson} — {cand['counts']}.")


def predicate_for(cand: dict) -> str:
    return f"{JUDGEMENT_PREFIX}{cand['scope']}:{cand['direction']}"


def judgement_rows(facts) -> list[dict]:
    """The judgement facts in a facts-store listing."""
    return [f for f in facts or []
            if str(f.get("predicate") or "").startswith(JUDGEMENT_PREFIX)]


def superseded(judgements: list[dict], graded: list[dict],
               refused: dict[str, int] | None = None) -> list[dict]:
    """The judgements a later answer has contradicted.

    A quieter one ("these are nothing") is over the moment one of them is
    confirmed real, and a louder one ("these matter") the moment one is
    marked not a problem — not at the next nightly rewrite, and not when
    its expiry comes round. The other way round is the judgement being
    right. ``refused`` is `refused_at` over the ledger, for a Wrong on a
    row no look judged.
    """
    out = []
    for fact in judgements:
        pred = str(fact.get("predicate") or "")
        ends = (("confirmed", "missed", "put_back")
                if pred.endswith(":quieter") else
                ("wrong",) if pred.endswith(":louder") else ())
        subject = str(fact.get("subject") or "")
        since = int(fact.get("ts") or 0)
        if "wrong" in ends and (refused or {}).get(subject, 0) > since:
            out.append(fact)
            continue
        for g in graded:
            if g.get("outcome") not in ends:
                continue
            if subject not in (g.get("subject"), g.get("entity"),
                               g.get("source")):
                continue
            if int(g.get("ended_at") or 0) > since:
                out.append(fact)
                break
    return out


def calibration_note(facts) -> str:
    """The stored calibration sentence, or ""."""
    for f in facts or []:
        if f.get("predicate") == CALIBRATION_PREDICATE and f.get("text"):
            return str(f["text"])
    return ""


# ---------------------------------------------------------------------------
# First-look replay: scoring a batch against what happened
# ---------------------------------------------------------------------------

_RANK = {word: i for i, word in enumerate(resident.VERDICTS)}


def look_labels(graded: list[dict], run_id: str) -> list[dict]:
    """What a captured first look's verdicts SHOULD have been, per signal.

    Read off the household's endings, and only where an ending says
    something: a row confirmed, put back or missed was worth more than
    `ignore` (a floor of `watch`); a row a person said was not a problem
    was worth no more than `ignore` where it was already on the list, and
    no more than `watch` for a live signal, because watching files
    nothing. Nothing else is a label.
    """
    out = []
    for g in graded:
        if g.get("stage") != "look" or g.get("run_id") != run_id:
            continue
        idx = int(g.get("idx") or 0)
        if idx < 1:
            continue
        outcome = g.get("outcome")
        label = {"signal": idx, "outcome": outcome}
        if outcome in ("confirmed", "put_back", "missed"):
            label["floor"] = "watch"
        elif outcome == "wrong":
            label["ceiling"] = "ignore" if int(g.get("finding_ts") or 0) else "watch"
        else:
            continue
        out.append(label)
    return out


def score_look(batch: list[dict], verdicts: dict[int, dict],
               labels: list[dict]) -> dict:
    """Agreement of one look's verdicts with its labels, and the guard.

    ``safety`` counts the signals the guard floors at `act` and
    ``safety_held`` how many of them the verdicts met — which must be all
    of them whatever the model said, because the floor is applied after
    it. A replay that ever reports less is a guard that has broken.
    """
    rows = []
    agreed = 0
    for label in labels or []:
        idx = int(label.get("signal") or 0)
        got = (verdicts.get(idx) or {}).get("verdict")
        if got not in _RANK:
            continue
        ok = True
        if label.get("floor") in _RANK and _RANK[got] < _RANK[label["floor"]]:
            ok = False
        if label.get("ceiling") in _RANK and _RANK[got] > _RANK[label["ceiling"]]:
            ok = False
        agreed += 1 if ok else 0
        rows.append({"signal": idx, "verdict": got, "ok": ok,
                     **{k: label[k] for k in ("floor", "ceiling", "outcome")
                        if k in label}})
    safety = held = 0
    for i, sig in enumerate(batch or [], 1):
        floor, _why = resident.never_ignore(sig)
        if floor != "act":
            continue
        safety += 1
        if (verdicts.get(i) or {}).get("verdict") == "act":
            held += 1
    n = len(rows)
    return {"labels": n, "agreed": agreed,
            "rate": round(agreed / n, 3) if n else None,
            "safety": safety, "safety_held": held, "rows": rows}


def replay_prompt(entry: dict) -> str:
    """A captured or corpus batch, rebuilt with the CURRENT prompt builder.

    The inputs are what the look was given at the time; the builder is
    today's, which is the whole point — what is being measured is this
    release's framing against a batch it has never seen.
    """
    batch = entry.get("batch") or []
    inputs = entry.get("inputs") or {}
    now = float(entry.get("now") or entry.get("captured_at") or time.time())
    return resident.first_look_prompt(
        signals.prompt_rows(batch, now, numbered=False),
        str(inputs.get("memory") or ""),
        inputs.get("open_cases") or [],
        now_line=str(inputs.get("now_line") or ""),
        watch_notes=inputs.get("watch_notes") or [],
        examples=inputs.get("examples") or [],
        situation_line=str(inputs.get("situation_line") or ""),
        used_by=inputs.get("used_by") or [],
        rule_records=inputs.get("rule_records") or [],
        identity=inputs.get("identity") or [],
        weather_line=str(inputs.get("weather_line") or ""),
        owner_answers=inputs.get("owner_answers") or [])


def replay_look(entry: dict, ask) -> dict:
    """Replay one batch. ``ask(prompt) -> (answer, tokens)``, where
    ``answer`` is the reply object or None for a run that failed.

    A failed run is reported as one and scores nothing: "the model did
    not answer" is not the model disagreeing with the household.
    """
    batch = entry.get("batch") or []
    prompt = replay_prompt(entry)
    answer, tokens = ask(prompt)
    base = {"id": entry.get("id") or entry.get("run_id"), "signals": len(batch),
            "tokens": int(tokens or 0), "prompt_chars": len(prompt)}
    if answer is None:
        return {**base, "error": "the run did not come back"}
    verdicts = resident.parse_first_look(answer, len(batch), batch)
    now_score = score_look(batch, verdicts, entry.get("labels") or [])
    then = entry.get("reply")
    then_score = (score_look(batch, resident.parse_first_look(
        then, len(batch), batch), entry.get("labels") or [])
        if isinstance(then, dict) else None)
    return {**base, **now_score,
            "then": ({k: then_score[k] for k in ("agreed", "rate")}
                     if then_score else None)}


def summarise_replay(rows: list[dict]) -> dict:
    """Counts summed, never rates averaged — a batch of two weighs what a
    batch of thirty does otherwise (`score.summarise`'s rule)."""
    scored = [r for r in rows if "labels" in r]
    labels = sum(r["labels"] for r in scored)
    agreed = sum(r["agreed"] for r in scored)
    then_rows = [r for r in scored if r.get("then")]
    then_agreed = sum(r["then"]["agreed"] for r in then_rows)
    then_labels = sum(r["labels"] for r in then_rows)
    safety = sum(r["safety"] for r in scored)
    held = sum(r["safety_held"] for r in scored)
    return {
        "batches": len(scored), "labels": labels, "agreed": agreed,
        "agreement": round(agreed / labels, 3) if labels else None,
        "then_agreement": (round(then_agreed / then_labels, 3)
                           if then_labels else None),
        "safety": safety, "safety_held": held,
        "safety_recall": round(held / safety, 3) if safety else None,
        "tokens": sum(int(r.get("tokens") or 0) for r in rows),
        "errors": len([r for r in rows if r.get("error")]),
    }


__all__ = [
    "CALIBRATION_PREDICATE", "CALIBRATION_SUBJECT", "CLASSES", "DIRECTIONS",
    "EXAMPLES_CHARS", "EXAMPLES_K", "INVESTIGATION_RESULTS", "OUTCOMES",
    "REFLECT_SCHEMA", "REFLECT_SYSTEM", "STAGES", "STATE_FILE",
    "VERDICTS_FILE", "calibration", "calibration_line", "calibration_note",
    "candidates", "classify", "diagnostics", "example_line", "examples_for",
    "grade", "graded_items", "items", "join_due", "judgement_rows", "judgement_text",
    "load_graded", "load_rows", "load_state", "look_labels", "louder_about",
    "note_undone", "parse_reflect", "predicate_for", "record_investigation",
    "record_look", "reflect_prompt", "refused_at", "replay_look", "replay_prompt", "report", "save_state",
    "score_look", "scope_subjects", "similar", "similarity",
    "summarise_replay", "superseded", "tallies",
]
