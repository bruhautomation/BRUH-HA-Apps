"""Whether a finding reaches a phone, and when.

Before this there was a sender and no router: five callers — an insight
run, two sweeps, a checks pass and the startup sweep — each handed a list
of new findings straight to one notify service, and the entire policy was
two options, a service name and a severity floor. Three things follow
from that, and all three are what makes people turn a notifier off.

**Severity is how bad, not how soon.** A `critical` battery forecast is
three weeks out; a `warning` about a boiler that has stopped answering is
now. Ordering by badness and delivering everything immediately gets the
urgent ones through and wakes the house for the rest, so urgency is its
own axis here — declared per **producer**, never per row, because a
producer is a line of code and a row is a sentence a model wrote.

**Nothing knew what time it was.** `sys.disk_low` at 03:40 is a phone
lighting up a bedroom about something that will still be true at
breakfast, and the second time that happens the notification is gone for
good. Quiet hours are in the house's own timezone, from the same cache
`baselines` reads, and they fall back to UTC *and say which*.

**A quiet hour is a hold, not a silence.** Dropping what arrives at night
would be worse than sending it: the finding is on the list either way,
and a notifier that silently decides some problems are not worth
mentioning is one nobody can reason about. Held rows queue on disk and
leave together, in one message, when the quiet ends — and a row that was
settled or cleared while it waited is dropped from the queue rather than
announced, because telling somebody at 07:00 about a problem that went
away at 04:00 is worse than never mentioning it.

**Most problems are not worth a phone at all.** Severity and urgency
between them say how loud a row should be, and for a long time there were
only two volumes: above the floor it was pushed once, below it nothing
happened. That put a dying battery and a freezing pipe through the same
door, so the floor was the only dial anybody had and turning it down to
hear about the pipe let everything else in behind it. There are three
tiers now (`tier_of`). **Escalate** is `critical` severity AND a producer
whose rows are `now` — a leak, a freeze, a hub that has stopped answering
— and it goes out immediately, quiet hours or not, and then *asks again*
on a ladder until somebody answers it. **Notify** is everything else
above the floor: exactly what happened before, once, held through the
night unless it is urgent. **Quiet** is below the floor, and quiet does
not mean lost — the row is on the Findings tab, in `todo.brain` and in
Home Assistant's own Repairs, all of which are places somebody looks
rather than places that interrupt.

**A reminder is only worth sending while the problem is still there.**
The ladder reads the findings store on every tick and never the ledger's
own copy: fixed, dismissed, snoozed, moved to the to-do list or cleared
by the check that filed it are five different endings and all of them
mean stop. And the ladder *ends* — three reminders, and the last one says
so, because a notification that will go on arriving for ever is one
people silence rather than answer.

What is deliberately not here is coalescing across those five callers.
Each already hands over its whole batch at once, so a checks pass is one
message however many rows it filed; two callers landing together are two
genuinely different events, and a debounce holding the urgent ones back
to merge them would be machinery paying for a failure nobody can produce.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import time

import answers
import numfmt
from urgency import (  # re-exported (named in __all__): callers read these here
    DEFAULT_URGENCY, PRODUCER_URGENCY, URGENCY, is_urgent, urgency_of)
import textclip

log = logging.getLogger("brain.notify")

QUEUE_FILE = os.environ.get("BRAIN_NOTIFY_QUEUE", "/data/notify-queue.json")


# A queue that has grown past this is a notifier nobody has read for
# days; the digest says how many rather than listing them.
QUEUE_MAX = 200
# How many rows a message names before it counts the rest.
LINES_MAX = 12
# HA's own notify payloads are not meant to be essays.
MESSAGE_MAX = 1500

# Where a still-open emergency's ladder lives. On disk, and written after
# every message, because backoff that lives only in memory is a promise a
# restart breaks — and a restart is the first thing anybody does when
# something is wrong. `usage-limits-tracker._resume_backoff`'s reason.
ESCALATION_FILE = os.environ.get("BRAIN_NOTIFY_ESCALATION",
                                 "/data/notify-escalation.json")

# The floor a fresh install ships with, read by the panel AND by run.sh's
# env fallback rather than spelled separately in each — a default that
# disagrees with itself is a second answer that wins exactly when nobody
# is looking (`${VAR:-default}`'s rule). `critical` rather than `serious`
# because the tiers below make the floor mean something different from
# what it used to: everything under it is still on the Findings tab, in
# `todo.brain` and in Repairs, and what the floor now governs is only
# whether a phone is interrupted. Somebody who wants the old behaviour
# sets it back to `serious`.
DEFAULT_MIN_SEVERITY = "critical"

# The row saying brAIn's alerts stopped reaching the notify target
# (`server._push_failing_sync`, #1837). Never sent to that target.
PUSH_FAILING_SOURCE = "notify_failing"

# How loud a row is allowed to be. Ordered quietest first, the way
# URGENCY and `findings_store.SEVERITIES` are.
TIERS = ("quiet", "notify", "escalate")

# The ladder a still-open emergency climbs, as offsets **from the first
# message** rather than gaps between them. Offsets, because that is what
# survives a restart with no arithmetic: the rung is the number of
# reminders already sent, so a ledger read off disk lands on the same
# minute the process that wrote it would have. Three, and then it stops —
# a notification that will go on arriving for ever is one people silence
# rather than answer, which is the opposite of what a reminder is for.
ESCALATION_S = (60 * 60, 4 * 60 * 60, 12 * 60 * 60)
# The producers said once however urgent, and again only when it gets worse
# (`server._run_watched`): a freezer that is warming is not made colder by
# being told about it four times.
SAID_ONCE_SOURCES = frozenset({"check:safety.food_warm"})
# A ledger past this is not an emergency, it is an outage, and fifty
# phones' worth of reminders about it helps nobody. The cap REFUSES the
# ladder rather than making room: the room would be made by dropping a
# row that has been escalating for hours, which is the one thing on the
# list most likely to still matter. The row is still announced — only the
# repeats are refused — and it is said out loud in the log.
ESCALATION_MAX_ROWS = 50
# One announcement plus every rung. The ladder already stops itself —
# `_next_at` answers 0 past the last rung — so this is a bound on what a
# file off disk can make the list grow to, not a second policy.
ESCALATION_SENDS_MAX = len(ESCALATION_S) + 1
# A send that failed is tried again rather than counted as said: after this
# long, then after as long as it has been failing, up to an hour. A target
# that is gone for a week is asked once an hour, not every pass.
RETRY_MIN_S = 15 * 60
RETRY_MAX_S = 60 * 60


def retry_wait(failing_since: float, now: float) -> float:
    """How long to wait before a message that did not go out is tried again."""
    return min(RETRY_MAX_S, max(RETRY_MIN_S,
                                float(now) - float(failing_since or now)))


# ---------------------------------------------------------------------------
# When it is
# ---------------------------------------------------------------------------

def parse_hour(text: str) -> int | None:
    """`"22"`, `"22:00"` or `"22:30"` as an hour, or None for unset.

    Minutes are read and deliberately discarded: quiet hours are a
    bedtime, the flush already coalesces, and an option that accepts
    22:30 and behaves as 22:00 is worse than one that says it takes an
    hour. The parse tolerates the shape people type anyway.
    """
    raw = str(text or "").strip()
    if not raw:
        return None
    head = raw.split(":", 1)[0].strip()
    try:
        hour = int(head)
    except (TypeError, ValueError):
        return None
    return hour if 0 <= hour <= 23 else None


def in_quiet_hours(now: float, start: int | None, end: int | None,
                   tz: dt.tzinfo | None = None) -> bool:
    """Whether local `now` is inside the quiet window.

    A window that crosses midnight (22 → 7) is the normal case and the
    one an ordinary `start <= h < end` gets backwards, so it is written
    out rather than assumed. `start == end` is not a 24-hour silence: it
    is somebody who has set the two the same by accident, and the honest
    reading of that is no quiet hours at all.
    """
    if start is None or end is None or start == end:
        return False
    hour = dt.datetime.fromtimestamp(now, tz or dt.timezone.utc).hour
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def quiet_ends_at(now: float, end: int, tz: dt.tzinfo | None = None) -> float:
    """The next local moment the quiet window closes, as an epoch."""
    tz = tz or dt.timezone.utc
    local = dt.datetime.fromtimestamp(now, tz)
    target = local.replace(hour=end, minute=0, second=0, microsecond=0)
    if target <= local:
        target += dt.timedelta(days=1)
    return target.timestamp()


# ---------------------------------------------------------------------------
# How soon
# ---------------------------------------------------------------------------



def worth_sending(findings: list[dict], min_severity: str) -> list[dict]:
    """The rows above the severity floor, in the order they were filed."""
    import findings_store  # noqa: PLC0415 — panel-local

    if min_severity not in findings_store.SEVERITIES:
        min_severity = DEFAULT_MIN_SEVERITY
    floor = findings_store.SEVERITIES.index(min_severity)
    out = []
    for f in findings or []:
        if (f or {}).get("informational") is True:
            # A note brAIn filed for a person to read (`triage.is_note`)
            # is never a notification: it is on the list, and that is all.
            continue
        sev = str((f or {}).get("severity") or "warning")
        if sev not in findings_store.SEVERITIES:
            sev = "warning"
        if findings_store.SEVERITIES.index(sev) >= floor:
            out.append(f)
    return out


def tier_of(finding: dict, min_severity: str | None = None) -> str:
    """How loud this row is allowed to be: quiet, notify or escalate.

    The floor is applied FIRST, so nothing under it can escalate however
    urgent its producer is — that is the setting doing what it says, and
    it is also why a house that wants the old behaviour can reach it by
    moving one option rather than by learning a second rule.

    **Escalate is severity AND urgency, never either.** A `critical`
    battery forecast is three weeks out, and a `now` producer files
    plenty of rows that are merely a nuisance — it is the pair that
    describes a leak, a freeze, a hub that has stopped answering. The
    urgency half is `urgency_of`'s, which is declared per producer, so
    the set of rows that can wake a house is a set of lines of code
    rather than a set of sentences a model wrote.

    **A case's own `stakes: high` is the other half of the pair**, for the
    one producer whose rows are not one kind of thing: the Resident files
    whatever an investigation found, so no single urgency fits its source.
    `critical` is still required — and `resident.SEVERITY_BY_STAKES` tops
    out at `serious`, so an investigation's own confidence cannot reach a
    phone at three in the morning; only a row something deterministic
    stamped `critical` can. Before this, the safety case the Resident
    filed promised "sent straight through, whatever the hour" and was held
    until morning, because `resident` had no entry in the table above.
    """
    # A row saying alerts are not reaching the phone is never sent to it
    # (#1837): it is on Today, in Repairs and in Home Assistant's own
    # notification instead.
    if str((finding or {}).get("source") or "") == PUSH_FAILING_SOURCE:
        return "quiet"
    sev = str((finding or {}).get("severity") or "warning")
    kept = worth_sending([finding or {}],
                         min_severity or DEFAULT_MIN_SEVERITY)
    if not kept:
        return "quiet"
    if sev == "critical" and (
            urgency_of(finding) == "now"
            or str((finding or {}).get("stakes") or "") == "high"):
        return "escalate"
    return "notify"




def classify(findings: list[dict],
             min_severity: str | None = None) -> dict[str, list[dict]]:
    """The batch split three ways, each list in the order it was filed.

    One pass and one answer, because a caller asking `tier_of` per row
    and re-grouping would be a second place the split is decided.
    """
    out: dict[str, list[dict]] = {name: [] for name in TIERS}
    for f in findings or []:
        out[tier_of(f, min_severity)].append(f)
    return out


# ---------------------------------------------------------------------------
# Said once
# ---------------------------------------------------------------------------
#
# A finding is a new row each time its producer files it, so the store's
# dedupe — against every status and the settled ledger — does not see a
# subject that was told to a phone on Tuesday and filed again on Thursday.
# The delivery ledger does: it keeps what each message was about.

# How long a subject that reached a phone is not sent again unchanged.
SAID_ONCE_S = 7 * 24 * 60 * 60
# …counted from a day back. The last day's messages are what the
# dispatcher is shown (`deliveries.recent`) and judges a repeat against;
# what nothing remembered was the day before that.
SAID_ONCE_AFTER_S = 24 * 60 * 60
# The message kinds that carried a finding to a phone.
_FINDING_KINDS = ("notify", "escalate", "held", "reminder")


# A thing put right and gone wrong again within the week is a new job: a
# tank filled on Monday and low on Thursday. One nobody filled is the same
# job for as long as it lasts, the very next evening included.
AGAIN_WHEN_CHANGED = frozenset({"check:chore.water_low"})
# No use to anybody once the quiet hours have begun: never rung in them, and
# never held for a morning that is too late (`areas.dispatch._announce_rows`).
EVENING_ONLY = frozenset({"check:chore.water_low"})


def _again_since(entity: str, at: float) -> bool:
    from checks import tanks  # noqa: PLC0415 — panel-local

    return tanks.LOW_SINCE.get(entity, 0.0) > at


def said_before(row: dict, sent: list[dict] | None, now: float,
                window_s: float = SAID_ONCE_S) -> dict | None:
    """The earlier message that already told a phone about this row's
    subject, or None.

    The subject is the producer AND the device: the same check about the
    same entity. A row about no device is matched by producer only when
    that producer is one check (`check:…`): "resident" or "followup" files
    about anything, and two of their rows share nothing but the name. What
    changed makes it news again: another device, a worse severity than
    the message carried,
    or a tank filled and low again (`AGAIN_WHEN_CHANGED`). Only a message that
    went (`ok`) counts, and only one from before the last day, which the
    dispatcher already reads, except where being unchanged is what decides.
    """
    import findings_store  # noqa: PLC0415 — panel-local

    source = str((row or {}).get("source") or "")
    entity = str((row or {}).get("entity_id") or "")
    if not source or (not entity and not source.startswith("check:")):
        return None
    order = findings_store.SEVERITIES
    sev = str(row.get("severity") or "warning")
    rank = order.index(sev) if sev in order else order.index("warning")
    for msg in sent or ():
        if not isinstance(msg, dict) or not msg.get("ok", True):
            continue
        if msg.get("kind") not in _FINDING_KINDS:
            continue
        age = now - float(msg.get("at") or 0)
        if age > window_s or (age < SAID_ONCE_AFTER_S
                              and source not in AGAIN_WHEN_CHANGED):
            continue
        if source not in (msg.get("sources") or ()):
            continue
        if entity and entity not in (msg.get("entities") or ()):
            continue
        if source in AGAIN_WHEN_CHANGED and _again_since(
                entity, float(msg.get("at") or 0)):
            continue
        said = str(msg.get("severity") or "")
        if said in order and order.index(said) < rank:
            continue
        return msg
    return None


# ---------------------------------------------------------------------------
# The hold queue
# ---------------------------------------------------------------------------

def _row(finding: dict, now: float) -> dict:
    """The least of a finding that a digest needs. Not a second copy of it.

    `ts` is the id the store already has, and it is what lets a settled
    row be dropped from the queue before it is ever announced.
    """
    row = {
        "ts": int(finding.get("ts") or 0),
        "text": str(finding.get("text") or "")[:200],
        "severity": str(finding.get("severity") or "warning"),
        "held_at": int(now),
    }
    if finding.get("notify_kind"):
        # Who it is for (`notify_kinds`): this copy is too slim to say.
        row["notify_kind"] = str(finding["notify_kind"])
    return row


# What the queue or the ladder should hold when its file could not be
# written (a full disk), read in place of the file until a write works. Off
# the file, a message that had just gone out was still due, and the phone
# rang every half minute for as long as the disk was full.
_UNSAVED: dict[str, str] = {}


def _load_json(target: str):
    if target in _UNSAVED:
        return json.loads(_UNSAVED[target])
    with open(target, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_queue(path: str | None = None) -> list[dict]:
    try:
        data = _load_json(path or QUEUE_FILE)
    except (OSError, ValueError):
        return []
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def save_queue(rows: list[dict], path: str | None = None) -> None:
    import atomic_write  # noqa: PLC0415 — panel-local

    target = path or QUEUE_FILE
    parent = os.path.dirname(target)
    if parent and not os.path.isdir(parent):
        return
    try:
        atomic_write.write_store(target, rows[-QUEUE_MAX:])
        _UNSAVED.pop(target, None)
    except OSError as exc:
        _UNSAVED[target] = json.dumps(rows[-QUEUE_MAX:])
        log.warning("could not write the notification queue: %s", exc)
        # A queue that could not be written is a finding that will never be
        # announced, and the only other symptom is a phone that stayed
        # quiet. Off the event loop: a report fetches the add-on log.
        _report_queue_failure(target, exc)


def _report_queue_failure(target: str, exc: BaseException) -> None:
    import threading  # noqa: PLC0415 — panel-local, and only on failure

    def run() -> None:
        import reports  # noqa: PLC0415 — deferred: reports imports nothing of ours
        reports.file_incident(
            "notify", "the notification hold queue could not be written",
            f"A finding held for the end of quiet hours could not be queued "
            f"at {target}, so it will not be announced when they end.\n"
            f"The error was: {exc}",
            "Check that /data is writable and not full; `brain doctor` "
            "reports the disk.",
            run={"source": "notify_queue", "outcome": "notify",
                 "error": str(exc)[:300]})

    threading.Thread(target=run, name="brain-reports-queue", daemon=True).start()


def hold(findings: list[dict], now: float, path: str | None = None) -> int:
    """Queue rows for the end of the quiet window. Returns the queue depth.

    Deduped on `ts`, because the sweeps re-file and a person should not
    be handed the same sentence twice in one digest.
    """
    rows = load_queue(path)
    seen = {r.get("ts") for r in rows}
    for f in findings or []:
        row = _row(f, now)
        if row["ts"] in seen:
            continue
        seen.add(row["ts"])
        rows.append(row)
    save_queue(rows, path)
    return len(rows[-QUEUE_MAX:])


# Messages an automation sent in the quiet hours, kept for their end: how
# many, and how long one that cannot be sent is worth keeping.
MESSAGES_MAX = 40
MESSAGE_KEEP_S = 24 * 60 * 60


def is_message(row: dict) -> bool:
    """Whether a queued row is an automation's own message (`hold_message`)
    and not a finding, which has an id and may be answered while it waits."""
    return int(row.get("ts") or 0) < 0


def hold_message(kind: str, title: str, body: str, now: float,
                 path: str | None = None) -> None:
    """Queue an automation's message for the end of its kind's quiet hours.
    One said again while it waits is one message, and only the newest
    `MESSAGES_MAX` are kept, so a busy automation never pushes a finding out
    of the queue."""
    rows = [r for r in load_queue(path)
            if not (is_message(r) and (r.get("notify_kind"), r.get("title"),
                                       r.get("body")) == (kind, title, body))]
    mine = [r for r in rows if is_message(r)]
    dropped = {r["ts"] for r in mine[:max(0, len(mine) - MESSAGES_MAX + 1)]}
    rows = [r for r in rows if r.get("ts") not in dropped]
    rows.append({"ts": min([0, *(int(r.get("ts") or 0) for r in rows)]) - 1,
                 "notify_kind": kind, "title": title, "body": body,
                 "text": title, "severity": "info", "held_at": int(now)})
    save_queue(rows, path)


def compose_messages(rows: list[dict]) -> tuple[str, str]:
    """Held automation messages as one: the message itself when it is alone."""
    if len(rows) == 1:
        return str(rows[0].get("title") or ""), str(rows[0].get("body") or "")
    return (f"{len(rows)} messages waited for you", textclip.shorten(
        "\n".join(": ".join(p for p in (str(r.get("title") or ""),
                                        str(r.get("body") or "")) if p)
                  for r in rows), MESSAGE_MAX))


def due_rows(live_ids: set[int] | None = None, now: float | None = None,
             path: str | None = None) -> list[dict]:
    """What the queue releases now, read and never taken: the flush and the
    morning brief (#2045) both send these, and take them out with `drop`
    only once the message has gone — a send that failed leaves them for
    the next one, never lost.

    `live_ids` is what the findings store still holds waiting on somebody.
    A row settled or cleared while it waited is not in it and is not
    announced: a problem at 07:00 that went away at 04:00 teaches somebody
    that these messages are not about anything. `None` means the store
    could not be read, and then everything is due — an unreadable store is
    not evidence that a problem is over.

    A row the dispatcher held to a TIME (`until`, see `hold_timed`) is due
    only once that time has passed."""
    now = time.time() if now is None else float(now)
    rows = [r for r in load_queue(path) if held_until(r) <= now]
    if live_ids is None:
        return rows
    return [r for r in rows if int(r.get("ts") or 0) in live_ids]


def drop(ts_ids, path: str | None = None) -> None:
    """Take these rows out of the queue: they were said another way."""
    gone = {int(t) for t in ts_ids or ()}
    if not gone:
        return
    rows = load_queue(path)
    kept = [r for r in rows if int(r.get("ts") or 0) not in gone]
    if len(kept) != len(rows):
        save_queue(kept, path)


# ---------------------------------------------------------------------------
# The ladder
# ---------------------------------------------------------------------------

def _escalation_row(finding: dict, now: float) -> dict:
    """The least of an escalating finding that a reminder needs.

    `_row`'s rule: not a second copy of the store. `ts` is what the live
    store is read against on every tick and what `actions_for` puts on
    the buttons, and `first_at` is what the ladder's rungs are measured
    from — which is what makes a ledger read off disk land on the same
    minute the process that wrote it would have.
    """
    return {
        "ts": int(finding.get("ts") or 0),
        "text": str(finding.get("text") or "")[:200],
        "severity": str(finding.get("severity") or "critical"),
        "first_at": int(now),
        "sent_at": [int(now)],
        "next_at": _next_at(now, 1),
    }


def _next_at(first_at: float, sends: int, last_at: float = 0.0) -> float:
    """When the next reminder is due, or 0 once the ladder has ended.

    Derived from the first message and the number of messages already
    sent, so a stamp read off disk and a stamp computed here cannot
    disagree — and so a restart resumes the rung it was on instead of
    starting the ladder again. A reminder that went out late (`last_at`:
    a notifier that was failing, an app that was stopped) can leave the
    next rung already in the past, so no rung comes sooner after the last
    message than the first one comes after the first.
    """
    rung = max(0, int(sends) - 1)
    if rung >= len(ESCALATION_S):
        return 0.0
    return max(float(first_at) + ESCALATION_S[rung],
               float(last_at or 0) + ESCALATION_S[0])


def _due_at(row: dict) -> float:
    """When this row is due: its retry while a send of it has failed
    (`record_failed`), else its rung. Where only some phones missed it, the
    rung stands and their retry comes between."""
    due = _next_at(row["first_at"], len(row["sent_at"]), row["sent_at"][-1])
    retry = row.get("retry_at")
    if row.get("missed"):
        return min((float(t) for t in (due, retry) if t), default=0.0)
    return float(retry) if due and isinstance(retry, (int, float)) and retry \
        else due


def load_escalations(path: str | None = None) -> dict[int, dict]:
    """The ladder, keyed by the finding's ts. `{}` for anything unreadable."""
    try:
        data = _load_json(path or ESCALATION_FILE)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[int, dict] = {}
    for key, row in data.items():
        if not isinstance(row, dict):
            continue
        try:
            ts = int(key)
        except (TypeError, ValueError):
            continue
        sent = [s for s in row.get("sent_at") or [] if isinstance(s, (int, float))]
        if not sent:
            continue
        row = dict(row)
        row["ts"] = ts
        row["sent_at"] = [int(s) for s in sent]
        row["first_at"] = int(row.get("first_at") or sent[0])
        row["next_at"] = _due_at(row)
        out[ts] = row
    return out


def save_escalations(rows: dict[int, dict], path: str | None = None) -> None:
    import atomic_write  # noqa: PLC0415 — panel-local

    target = path or ESCALATION_FILE
    parent = os.path.dirname(target)
    if parent and not os.path.isdir(parent):
        return
    data = {str(ts): row for ts, row in rows.items()}
    try:
        atomic_write.write_json(target, data)
        _UNSAVED.pop(target, None)
    except OSError as exc:
        _UNSAVED[target] = json.dumps(data)
        # Losing this file costs repeats on a problem that is still on the
        # Findings tab, so it is a log line rather than a raised error —
        # but it is never silent, `save_queue`'s reason.
        log.warning("could not write the escalation ledger: %s", exc)


def begin_escalation(findings: list[dict], now: float,
                     path: str | None = None) -> int:
    """Start the ladder for rows that have just been announced.

    Idempotent on `ts`: a row already climbing keeps the rung it is on,
    because a second `add_many` that somehow re-offered it must not reset
    a ladder that is most of the way to its last reminder. Returns how
    many were added.
    """
    rows = load_escalations(path)
    added = 0
    for f in findings or []:
        if str((f or {}).get("source") or "") in SAID_ONCE_SOURCES:
            continue
        row = _escalation_row(f, now)
        if not row["ts"] or row["ts"] in rows:
            continue
        if len(rows) >= ESCALATION_MAX_ROWS:
            log.warning(
                "not escalating %s: %d already on the ladder (the cap)",
                row["ts"], len(rows))
            break
        rows[row["ts"]] = row
        added += 1
    if added:
        save_escalations(rows, path)
    return added


def prune_escalations(live_ids: set[int], path: str | None = None) -> list[int]:
    """Forget every row that is no longer an open finding. Returns the ids.

    Fixed, dismissed, snoozed, moved to the to-do list, cleared by the
    check that filed it — five endings, and every one of them means stop.
    The caller reads the findings store for this on every tick and never
    the ledger's own copy, because the ledger cannot know.
    """
    rows = load_escalations(path)
    gone = [ts for ts in rows if ts not in live_ids]
    if gone:
        for ts in gone:
            rows.pop(ts, None)
        save_escalations(rows, path)
    return gone


def stop_escalation(ts: int, path: str | None = None) -> bool:
    """Take one row off the ladder while it stays on the list.

    `prune_escalations` stops a ladder when the row ENDS; this is the one
    case where the row stays and the reminders should not: a safety
    detector that reported clear. The card is still owed a look — water
    that dried by itself still came from somewhere — but a phone told
    three more times about a leak the sensor says is over is a phone that
    is being argued with. Returns whether anything was climbing.
    """
    rows = load_escalations(path)
    if rows.pop(int(ts), None) is None:
        return False
    save_escalations(rows, path)
    return True


def due_escalations(now: float, path: str | None = None) -> list[dict]:
    """The reminders that have come due, oldest ladder first."""
    rows = [r for r in load_escalations(path).values()
            if r.get("next_at") and float(r["next_at"]) <= now]
    rows.sort(key=lambda r: float(r.get("first_at") or 0))
    return rows


def record_reminder(ts: int, now: float,
                    path: str | None = None) -> dict | None:
    """Write down that a reminder went out, and when the next one is due.

    Written after every send, `usage-limits-tracker._resume_backoff`'s
    reason: a ladder that lived only in memory would start again from
    the first rung on the restart somebody performs precisely because
    their phone is going off.
    """
    rows = load_escalations(path)
    row = rows.get(int(ts))
    if row is None:
        return None
    row["sent_at"] = [*row.get("sent_at", []), int(now)][-ESCALATION_SENDS_MAX:]
    for key in ("failed_at", "retry_at", "missed"):
        row.pop(key, None)
    row["next_at"] = _due_at(row)
    save_escalations(rows, path)
    return row


def missed_by(row: dict, now: float) -> tuple[str, ...]:
    """The phones a due row is only being tried again on, or () when it is
    its next reminder, which goes to all of them."""
    rung = _next_at(row["first_at"], len(row["sent_at"]), row["sent_at"][-1])
    return () if rung and rung <= now else tuple(row.get("missed") or ())


def record_caught_up(ts: int, got, path: str | None = None) -> None:
    """These phones have the message they had missed. No reminder of its own."""
    rows = load_escalations(path)
    row = rows.get(int(ts))
    if row is None:
        return
    row["missed"] = [p for p in row.get("missed") or [] if p not in got]
    if not row["missed"]:
        for key in ("failed_at", "retry_at", "missed"):
            row.pop(key, None)
    row["next_at"] = _due_at(row)
    save_escalations(rows, path)


def record_failed(ts: int, now: float, path: str | None = None,
                  sent: float = 0.0, phones=()) -> bool:
    """A message about this row did not go out: its rung is not used up,
    and it is tried again after `retry_wait`. On disk like the rungs, so a
    restart neither forgets the failure nor hammers a dead notifier.

    `sent` is when a message already counted as gone was sent: the reminder
    written down since is taken back. `phones` are the ones that missed it
    where another got it: the rung is used, and only they are tried again.
    True when this is the first of a run of failures, or the row has no
    reminders."""
    rows = load_escalations(path)
    row = rows.get(int(ts))
    if row is None:
        return True
    first = not row.get("failed_at")
    if phones:
        row["missed"] = sorted({*(row.get("missed") or ()), *phones})
    else:
        row.pop("missed", None)
    if sent and not phones:
        row["sent_at"] = row["sent_at"][:1] + [
            s for s in row["sent_at"][1:] if s < int(sent)]
    row["failed_at"] = int(row.get("failed_at") or now)
    row["retry_at"] = int(now + retry_wait(row["failed_at"], now))
    row["next_at"] = _due_at(row)
    save_escalations(rows, path)
    return first


def next_escalation_at(path: str | None = None) -> float:
    """The soonest reminder due, or 0 when nothing is climbing.

    The flush loop's wait reads this, because a ladder due in ten minutes
    must not wait out a nine-hour night.
    """
    due = [float(r["next_at"]) for r in load_escalations(path).values()
           if r.get("next_at")]
    return min(due) if due else 0.0


def escalation_state(path: str | None = None) -> dict:
    """What the ladder is holding, for `/api/diagnostics`.

    A queue nobody can see is a queue that silently swallows — the hold
    queue's rule, and it applies twice over here, because the failure
    this would hide is a house being reminded about nothing or not being
    reminded about a leak.
    """
    rows = load_escalations(path)
    # Named for the diagnostics block it is spread into rather than for
    # this function: a bare `next_at` beside the hold queue's own stamps
    # is a number nobody reading the payload could attribute.
    return {
        "escalating": len(rows),
        "escalation_next_at": int(next_escalation_at(path)),
        "escalation_reminders_sent": sum(
            max(0, len(r.get("sent_at") or []) - 1) for r in rows.values()),
        "escalation_since": min((int(r.get("first_at") or 0)
                                 for r in rows.values()), default=0),
    }


# ---------------------------------------------------------------------------
# The message
# ---------------------------------------------------------------------------

def assistant() -> str:
    """The household's name for the assistant, for a title a person reads
    (`personality.assistant_name`: "brAIn" until one is chosen)."""
    try:
        import personality  # noqa: PLC0415 — a stdlib leaf, read per message
        return personality.assistant_name()
    except Exception:  # noqa: BLE001 — a name is never why a message failed
        return "brAIn"


def _speak(text, who: str) -> str:
    """A finding's words with brAIn called by its name (Personality)."""
    try:
        import personality  # noqa: PLC0415 — a stdlib leaf, read per message
        return personality.speak(text, who)
    except Exception:  # noqa: BLE001 — a name is never why a message failed
        return "" if text is None else str(text)


def compose(rows: list[dict], held: bool = False) -> tuple[str, str]:
    """One title and one body for however many rows there are."""
    n = len(rows)
    who = assistant()
    if held:
        title = (f"{who} held a problem overnight" if n == 1
                 else f"{who} held {n} problems overnight")
    else:
        title = (f"{who} found a problem" if n == 1
                 else f"{who} found {n} problems")
    lines = [f"[{r.get('severity', 'warning')}] {_speak(r.get('text', ''), who)}"
             for r in rows[:LINES_MAX]]
    if n > LINES_MAX:
        # Counted, never truncated: a list that stops mid-way reads as
        # the whole of what happened.
        lines.append(f"…and {n - LINES_MAX} more in Insights › Needs you.")
    return title, textclip.shorten("\n".join(lines), MESSAGE_MAX)


def _ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"


def compose_escalation(row: dict, tz: dt.tzinfo | None = None) -> tuple[str, str]:
    """The message a reminder sends, and the one that says it is the last.

    **It says which repeat it is**, because the second copy of a sentence
    somebody has already read is otherwise indistinguishable from the
    notifier having sent it twice by mistake — and it says since when,
    which is the fact that makes a reminder worth reading rather than
    worth silencing.

    **And the last one says so.** A notification that will go on arriving
    for ever is one people turn off, which takes the next real emergency
    with it; saying where the ladder ends is what makes the ones before
    it safe to leave on. The finding does not go away — it is on the
    Findings tab, in `todo.brain` and in Repairs — so what stops is the
    asking rather than the problem.
    """
    sent = list(row.get("sent_at") or [])
    number = max(1, len(sent))
    last = number >= len(ESCALATION_S)
    first = dt.datetime.fromtimestamp(
        float(row.get("first_at") or 0), tz or dt.timezone.utc)
    when = numfmt.house_clock(first.hour, first.minute)
    title = f"{assistant()}: still open"
    lines = [f"[{row.get('severity', 'critical')}] {_speak(row.get('text', ''), assistant())}",
             "",
             f"Still open since {when} — {_ordinal(number)} reminder."]
    if last:
        lines.append(f"{assistant()} will not ask about this again; it stays "
                     "on Needs you.")
    return title, textclip.shorten("\n".join(lines), MESSAGE_MAX)



# An accepted proposal is the one message here that is not about a
# finding, and it is `whenever` — nothing is wrong, nothing is waiting.
# It is nonetheless **sent rather than held**, and that is not the quiet
# window being ignored: this message answers a button somebody pressed
# seconds ago, so unlike every producer above it there is a person awake
# and looking by construction. What quiet hours protect against is an
# unattended producer, and this is the only sender that is not one.
ACCEPTED_URGENCY = "whenever"


def compose_accepted(title: str, entity_id: str) -> tuple[str, str]:
    """The one message an accepted proposal sends.

    Composed here rather than in the panel so both messages this module
    can send are written in one place — and deliberately NOT shaped like
    a finding, because a change you asked for arriving under "brAIn found
    a problem" is how a notification stops being read.
    """
    body = textclip.clip(_speak(title or "a change you accepted",
                                assistant()).strip(), MESSAGE_MAX)
    if entity_id:
        body = f"{body}\n\nIt is now {entity_id}."
    return f"{assistant()} made a change you accepted", body[:MESSAGE_MAX]


# ---------------------------------------------------------------------------
# Buttons on the message
# ---------------------------------------------------------------------------

# The identifier the companion app hands back in
# `mobile_app_notification_action`. Prefixed so a house with other
# actionable notifications can tell whose button was pressed, and short
# because it travels in a payload with a length limit nobody documents.
ACTION_PREFIX = "brain"
ACTION_LABELS = tuple((verb, answers.REQUEST_LABELS[verb])
                      for verb in ("todo", "fixed", "wrong", "snooze", "reply"))
# The one button that opens a text box rather than pressing a verb: the
# companion app renders `behavior: textInput` as a reply field on both
# platforms and fires the same event with `reply_text` filled in. What is
# typed continues the case's conversation — the Resident answers it with
# a look at the house, and the answer arrives as the next notification,
# carrying the same buttons, so "why?" works from a lock screen.
ACTION_BEHAVIOUR = {"reply": "textInput"}
# The panel's own Dismiss, on a lock screen: the card leaves brAIn and
# nothing is recorded — no memory line, no rule — so a problem comes back
# only if brAIn sees it again (a question is not asked again). Every other button records an answer, and
# the commonest card is a transient one (a device offline for a minute)
# that needs no answer at all. It travels as a request like the rest.
DISMISS_ACTION = "dismiss"
DISMISS_LABEL = answers.REQUEST_LABELS["dismiss"]
# Android renders the first three buttons and drops the rest; iOS shows
# them all on a long-press. Dismiss is always within the first three, so it
# is the one answer every phone can give.
DISMISS_SLOT = 2


def can_answer(service: str) -> bool:
    """Whether this notifier is one that can carry buttons back.

    Only the Home Assistant companion app. Every other notifier — a
    Telegram bot, a Discord webhook, `persistent_notification`, a group
    that fans out to several — takes `data` and means something different
    by it or nothing at all, and a payload built on a guess is how a
    working notification stops arriving. A missing button is a much
    smaller loss than that, so the gate is the one signal that is not a
    guess: the service is a `mobile_app_*` one.

    A notify GROUP containing mobile apps is deliberately not detected.
    It cannot be, from a name, and guessing wrong is the failure above.
    """
    name = str(service or "").strip().removeprefix("notify.")
    return name.startswith("mobile_app_")


# How many answer buttons ride on one notification, before Reply. Three
# is what the companion app renders on Android; the fourth would be the
# one that never appears, so the row is the feed's own three.
MAX_ANSWER_BUTTONS = 3
# Everything a message can carry: the answers, Dismiss and Reply. Past the
# third only iOS shows them, which is why their order is decided above.
MAX_BUTTONS = 5


def actions_for(rows: list[dict], service: str) -> list[dict]:
    """The buttons for this message, or none.

    **Only ever for a message about exactly one finding.** A digest is
    several problems in one notification, and a button on it would have
    to guess which — so a held batch and a checks pass that filed three
    arrive as they always did, and the person opens the tab. That is the
    honest answer rather than ending an arbitrary one of them.

    **The buttons are the card's own answers**, decided once in
    `answers.request_answers` off the row itself — the feed's fixed row
    less the one press a phone cannot start (a plan run), so *Add to To Do
    · Dismiss · Not a problem* — capped at `MAX_ANSWER_BUTTONS`, and then
    Dismiss, which answers nothing and only closes the notification, always
    sits in the third slot so Android (which renders three) shows it; Snooze
    is what moves past it when there is no room. Reply rides last. A row
    that answers with nothing — a run in flight — gets Dismiss and Reply. The classic labels in `ACTION_LABELS` are what a row's
    action is called when the answers carry no label of their own.
    """
    if len(rows) != 1 or not can_answer(service):
        return []
    row = rows[0]
    ts = row.get("ts")
    if isinstance(ts, bool) or not isinstance(ts, (int, float)):
        return []
    offered = row.get("answers")
    if not isinstance(offered, list):
        offered = answers.request_answers(row)
    fallback = dict(ACTION_LABELS)
    out = []
    seen: set[str] = set()
    for item in offered:
        if not isinstance(item, dict):
            continue
        verb = str(item.get("action") or "")
        if not verb or verb in seen or verb in ("reply", DISMISS_ACTION):
            continue
        seen.add(verb)
        title = str(item.get("label") or fallback.get(verb) or verb)
        out.append({"action": f"{ACTION_PREFIX}.{verb}.{int(ts)}",
                    "title": title[:40]})
        if len(out) >= MAX_ANSWER_BUTTONS:
            break
    dismiss = {"action": f"{ACTION_PREFIX}.{DISMISS_ACTION}.{int(ts)}",
               "title": DISMISS_LABEL}
    # Snooze is the answer closest to Dismiss, so it is the one moved past
    # the third slot when there is no room for both on an Android phone.
    if len(out) > DISMISS_SLOT:
        snooze = [b for b in out if b["action"].split(".")[1] == "snooze"]
        if snooze and out.index(snooze[0]) < DISMISS_SLOT + 1:
            out.remove(snooze[0])
            out.append(snooze[0])
    out.insert(min(DISMISS_SLOT, len(out)), dismiss)
    button = {"action": f"{ACTION_PREFIX}.reply.{int(ts)}", "title": answers.REQUEST_LABELS["reply"]}
    button["behavior"] = ACTION_BEHAVIOUR["reply"]
    out.append(button)
    return out[:MAX_BUTTONS]


def open_link(service: str, path: str | None) -> dict:
    """What tapping the notification opens: the panel, on the Findings tab.

    A notification about a finding used to land on Home Assistant's front
    page, with the row it was about three taps away and the person having
    to remember which add-on had sent it. The companion app takes a
    relative path under two names — `url` on iOS and `clickAction` on
    Android — and both are harmless on the other platform, so both are
    sent. Gated the way the buttons are (`can_answer`): only a
    `mobile_app_*` service reads these keys and means this by them, and a
    payload built on a guess about another notifier is how a working
    notification stops arriving. No path — the Supervisor has not said
    what this add-on's slug is — is no link, never a made-up one.
    """
    if not path or not can_answer(service):
        return {}
    return {"url": path, "clickAction": path}


def parse_action(identifier: str) -> tuple[str, int] | None:
    """`"brain.fixed.1720"` as `("fixed", 1720)`, or None for anything else.

    The companion app fires one event for every actionable notification
    in the house, brAIn's and everybody else's, so this has to reject far
    more than it accepts.
    """
    parts = str(identifier or "").split(".")
    if len(parts) != 3 or parts[0] != ACTION_PREFIX:
        return None
    verb = parts[1]
    # Every action a button can carry: the classic four, and the two the
    # answers row added (`todo`, `ack`) — one list, `answers.py`'s.
    if verb not in ("reply", DISMISS_ACTION, *answers.REQUEST_ACTIONS):
        return None
    try:
        return verb, int(parts[2])
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Timed holds — the dispatcher's half of the transport (W2D)
# ---------------------------------------------------------------------------
#
# The dispatcher (`dispatch.py`) decides when a notify-tier row is worth an
# interruption; this module still carries it. A row it holds rides the same
# queue the quiet hours already use — one queue, so one digest, one
# "settled while it waited" rule and one row in /api/diagnostics — with
# two additions: the moment it may leave (`until`) and the words the
# dispatcher wrote for it. The flush runs only outside quiet hours, so a
# hold that comes due inside them leaves when they end: the household's
# window is the floor under every hold, and only an explicit `now` (which
# the household's own sentence has to license) can break it.

# The longest any hold may run. Past a day and a half a finding is not
# being held, it is being hidden, and the Findings tab is where it already
# is. `dispatch.parse` refuses a later time rather than clamping it.
HOLD_MAX_S = 36 * 60 * 60
# The lock screen. A title and a body the dispatcher writes must fit in
# this between them, which is roughly what a phone shows before it cuts.
WORDS_MAX = 160
TITLE_MAX = 60


def held_until(row: dict) -> float:
    """When a queued row may leave: its `until`, or 0 for a quiet-hours
    hold, which leaves on the next flush as it always did."""
    try:
        return float((row or {}).get("until") or 0)
    except (TypeError, ValueError):
        return 0.0


def hold_timed(entries: list[dict], now: float,
               path: str | None = None) -> int:
    """Queue rows to leave at a time the dispatcher chose. Returns the depth.

    Each entry is `{"finding", "until", "title", "body"}`. Deduped on `ts`
    exactly as `hold` is, so a row already waiting keeps the slot it has.
    """
    rows = load_queue(path)
    seen = {r.get("ts") for r in rows}
    for entry in entries or []:
        finding = (entry or {}).get("finding") or {}
        row = _row(finding, now)
        if not row["ts"] or row["ts"] in seen:
            continue
        seen.add(row["ts"])
        row["until"] = int(min(float(entry.get("until") or now),
                               now + HOLD_MAX_S))
        title = str(entry.get("title") or "").strip()[:TITLE_MAX]
        body = textclip.clip(str(entry.get("body") or "").strip(), WORDS_MAX)
        if title and body:
            row["title"], row["body"] = title, body
        rows.append(row)
    save_queue(rows, path)
    return len(rows[-QUEUE_MAX:])


def next_hold_at(path: str | None = None, after: float = 0.0) -> float:
    """The soonest timed hold later than `after`, or 0. The flush loop's
    wait reads it, for `next_escalation_at`'s reason: a hold due at 07:10
    must not wait for a poll that comes round at 07:15. One whose time has
    passed is waiting for something else (the quiet hours, the brief, a
    failed send's retry), so the loop asks only for those still to come."""
    due = [held_until(r) for r in load_queue(path) if held_until(r) > after]
    return min(due) if due else 0.0


def held_title(rows: list[dict]) -> str:
    """A released hold's title: what is wrong, named (#2045). The first
    row's own title where the dispatcher wrote one, else its sentence, cut
    on a word to fit, and how many more ride with it. "One thing from
    earlier" said nothing a lock screen could act on."""
    rows = [r for r in rows or () if isinstance(r, dict)]
    if not rows:
        return ""
    first = rows[0]
    subject = " ".join(str(first.get("title") or first.get("text")
                           or "").split()).rstrip(" .")
    more = f" and {len(rows) - 1} more" if len(rows) > 1 else ""
    if not subject:
        return ("One thing from earlier" if len(rows) == 1
                else f"{len(rows)} things from earlier")
    return textclip.clip(subject, TITLE_MAX - len(more)) + more


def compose_released(rows: list[dict]) -> tuple[str, str]:
    """The message for whatever the queue released.

    Rows held only by the quiet hours keep `compose(held=True)`'s body.
    Once the dispatcher has held something it is not necessarily
    overnight any more, and a row it wrote words for is sent in those
    words when it leaves on its own. Either way the title names what is
    wrong (`held_title`), never only that something was held.
    """
    rows = list(rows or [])
    if len(rows) == 1 and rows[0].get("title") and rows[0].get("body"):
        return str(rows[0]["title"]), str(rows[0]["body"])
    if len(rows) == 1:
        # The title is its sentence, so the body says the rest of it (what
        # it found and what to do, where the caller handed them in) rather
        # than the same sentence again.
        row = rows[0]
        rest = " ".join(str(row.get(k) or "").strip()
                        for k in ("detail", "fix") if row.get(k)).strip()
        said = str(row.get("text") or "").strip()
        title = held_title(rows)
        body = rest or (said if title != said.rstrip(" .") else "")
        return title, textclip.shorten(
            body or "Held until now, so it did not wake anybody.",
            MESSAGE_MAX)
    if not any(r.get("until") for r in rows):
        _title, body = compose(rows, held=True)
        return held_title(rows), body
    n = len(rows)
    lines = [str(r.get("body") or "").strip()
             or f"[{r.get('severity', 'warning')}] {r.get('text', '')}"
             for r in rows[:LINES_MAX]]
    if n > LINES_MAX:
        lines.append(f"…and {n - LINES_MAX} more in Insights › Needs you.")
    return held_title(rows), textclip.shorten("\n".join(lines), MESSAGE_MAX)


# ---------------------------------------------------------------------------
# The two messages that are not about a problem (W2D)
# ---------------------------------------------------------------------------
#
# The morning brief and the weekly report used to be handed to the
# findings composer as a one-row "finding", so both arrived as "brAIn found
# a problem" with "[info]" in front of the paragraph — on the two messages
# whose whole design is that they are NOT a list of problems. Each has its
# own title and goes out as the paragraph it is.

def compose_brief(body: str) -> tuple[str, str]:
    """The morning brief: a paragraph, under a title that says what it is."""
    return f"{assistant()} this morning", textclip.shorten(_speak(body, assistant()).strip(), MESSAGE_MAX)


def compose_note(title: str) -> tuple[str, str]:
    """A note left in Insights › Notes (#1902): the push names it and says
    nothing more, because a phone notification is no place to read
    something long, and a tap opens the note itself."""
    return f"{assistant()} left a note", textclip.shorten(" ".join(_speak(title, assistant()).split()), MESSAGE_MAX)


__all__ = [
    "ACCEPTED_URGENCY", "ACTION_LABELS", "assistant", "ACTION_PREFIX", "DISMISS_ACTION",
    "DISMISS_LABEL", "MAX_BUTTONS",
    "DEFAULT_MIN_SEVERITY", "DEFAULT_URGENCY", "ESCALATION_FILE",
    "ESCALATION_MAX_ROWS", "ESCALATION_S", "PRODUCER_URGENCY", "QUEUE_FILE",
    "TIERS", "URGENCY", "actions_for", "begin_escalation", "can_answer",
    "classify", "compose", "compose_accepted", "compose_escalation",
    "due_escalations", "escalation_state", "hold", "in_quiet_hours", "is_urgent",
    "load_escalations", "load_queue", "next_escalation_at", "parse_action",
    "parse_hour", "prune_escalations", "quiet_ends_at", "record_failed",
    "record_reminder", "retry_wait",
    "save_escalations", "save_queue", "stop_escalation",
    "tier_of", "urgency_of", "worth_sending",
    "MESSAGES_MAX", "MESSAGE_KEEP_S", "compose_messages", "hold_message",
    "is_message", "missed_by", "record_caught_up",
    "HOLD_MAX_S", "SAID_ONCE_S", "said_before", "TITLE_MAX", "WORDS_MAX",
    "compose_brief",
    "compose_released", "compose_note", "held_until", "hold_timed",
    "next_hold_at", "due_rows", "drop", "held_title",
]
