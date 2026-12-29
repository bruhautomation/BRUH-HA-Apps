"""An answer given somewhere else, on its way back to the one store.

brAIn's work list lives on the Findings tab, behind ingress, and every
ending is a press there. The two places people actually are — the To-do
app and their phone's lock screen — could show a finding and could not
end one, so answering meant opening the panel to press a button you had
already pressed.

The panel owns the findings store and is deliberately the only writer:
`brain findings` goes through its API on 8099 rather than the files for
exactly that reason. Home Assistant cannot reach that port — 8099 is
`null` in `ports:` on purpose, and it is going to stay that way — so what
crosses the gap is a **request**, not a write. The integration drops a
small JSON file on the shared volume; the panel picks it up, applies it
through `findings_store` like any other ending, and deletes it. One
writer, two front doors.

Four rules, and each of them is about somebody's phone being out of date
by a few seconds rather than about anything going wrong.

**A request naming a finding that is gone is not an error.** Somebody
ticks an item off in the To-do app while the panel has already cleared
it, or presses a notification from Tuesday. The answer is to drop the
request and say so in the log — not to retry, and certainly not to
resurrect the row.

**Applying twice has to be harmless**, because the delete can fail (a
read-only `/config`, a permission that changed) and the next pass will
find the same file. Settling an already-settled finding returns nothing
and changes nothing, and a snooze written twice is the same snooze — so
there is no ledger of applied ids here, and there does not need to be.

**Every field is data from another process.** The id is an int or the
request is dropped; the verb is one of a closed set; the note is capped
and goes where a typed note goes. Nothing here trusts a filename or a
key it has not checked.

**An answer is a person's.** Home Assistant writes these files, as root; a
file that belongs to the user brAIn's own runs work as (`ownership.owner`)
is no answer and is dropped with a line in the log. ``"person": false`` on
one is Home Assistant saying that nobody signed in pressed it, and
`areas/requests` refuses that where a person's press is the point. ``true``
is a reply brAIn may read again by itself (`areas/kept_replies`).

**And the queue is bounded.** A directory nothing drains — an add-on
stopped for a week while somebody keeps pressing buttons — must not
become the reason the panel is slow to start.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path

import morph_order
import notify_kinds
import ownership

log = logging.getLogger("brain.requests")

REQUEST_DIR = Path(os.environ.get(
    "BRAIN_FINDING_REQUESTS_DIR", "/config/.brain/finding-requests"))

# The endings a person can give from outside the panel. They are the
# tab's own verbs and nothing new: "I've fixed it", "you have misread my
# house", and "not now". Anything else — a fix run, a regeneration — is
# work rather than an answer, and belongs behind the panel where the
# thing it starts can be watched.
ACTIONS = ("fixed", "wrong", "snooze", "reply", "todo", "ack", "undo",
           "dismiss", "confirm")

# ...and the tab's own verb for each, so the two front doors settle a
# finding through exactly the same code. "fixed" is the tab's "done" —
# a person saying they handled it — and the wording differs only because
# a button says "I've fixed it" while an action id has to be one word.
# "ack" is the *Got it* on a change brAIn made. "todo" is the feed's
# primary press on most problems and is not in this table because it is
# not a settle-and-clear: the server routes it through the same
# `_move_finding_to_todo` the panel's own button uses.
VERBS = {"fixed": "done", "wrong": "wrong", "ack": "ack",
         # "Yes" to a question filed as a finding — the Resident's, or one of
         # Morph's suggestions — the tab's own Yes (`FINDING_VERBS["confirm"]`).
         # The drain refuses it on a row that is not a question.
         "confirm": "confirm"}
# `reply` and `snooze` are deliberately absent: neither ends a finding.
# A reply is a turn in the case's conversation and is answered, not
# applied. `undo` is the Undo on the confirmation a reply is answered with
# — the toast's own token, found by the row's id — and is absent for the
# opposite reason: it takes an ending back. `dismiss` is the panel's own
# Dismiss and is absent because on a report it settles nothing: the row goes
# and no ledger key, memory line or rule is written (`findings._dismiss`).

# A request is a few hundred bytes. Anything larger is not one.
MAX_BYTES = 16 * 1024
# One pass. A backlog past this is drained over several, oldest first,
# so an add-on that was off for a week starts in bounded time.
MAX_PER_PASS = 50
# Past this the directory is not a queue any more, and the oldest are
# dropped: a request from three weeks ago is about a finding that has
# almost certainly been answered another way.
MAX_QUEUED = 500
KEEP_S = 14 * 86400
NOTE_MAX = 500
# What a snooze that names no length USED to buy, and what one naming
# nonsense is bounded by. A request that names no `hours` now carries
# None, and the panel gives it the feed's own stakes-based quiet
# (`cases.snooze_until`): a notification's Dismiss and the feed's are one
# press, and a flat day here against one, three or seven there was one
# word meaning three different things. Repairs' "Remind me tomorrow"
# names its 24 hours on the button and sends them, so it keeps them.
SNOOZE_DEFAULT_H = 24
SNOOZE_MAX_H = 24 * 30


TODO_ACTIONS = ("done", "drop", "add", "snooze")
TODO_TEXT_MAX = 200
# A To Do item slid aside in Morph comes back after this many days unless
# the request names its own (`cases.CHORE_SNOOZE_S` is the same week).
TODO_SNOOZE_DEFAULT_DAYS = 7
TODO_SNOOZE_MAX_DAYS = 90

# Morph's two kinds (Morph 1.0 / brAIn 3.0, contracts C.1 and C.3). A
# `morph` request is an answer on a CASE — any of the four stores, named by
# the `cases` id Morph read off `cases.json` — and `reply` carries free text
# the panel reads with the interpreter on the `morph` surface before it
# applies anything; every other action is one of the panel's own presses.
MORPH_KIND = "morph"
MORPH_ACTIONS = ("reply", "dismiss", "todo", "snooze", "fix", "apply", "undo",
                 "not_applicable", "recheck", "wrong", "done")
MORPH_TEXT_MAX = 1000
# A suggestion Morph files as a case of its own, and its withdrawal.
MORPH_CASE_KIND = "morph_case"
MORPH_CASE_ACTIONS = ("file", "withdraw")
MORPH_CASE_KINDS = ("opportunity", "question", "problem")
MORPH_CLAIM_MAX = 240
MORPH_DETAIL_MAX = 600
MORPH_ASK_MAX = 300
_CASE_ID_RE = re.compile(r"^[fhpt]:\d{1,16}$")
_KEY_RE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
_ENTITY_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")

# The third kind on this queue, and the only one that is not an answer
# about a row: `brain.check` and the Run-checks button ask the panel to
# look at the house now. It is an ASK rather than an ending, so nothing
# here applies it — `server._apply_finding_requests` starts the pass, and
# starting one is the panel's alone.
CHECKS_KIND = "checks"

# The fourth: an answer to one of brAIn's guesses, from `brain.answer_question`.
# Yes or no and nothing else, because a guess is a yes/no question; the
# reason a "no" may carry rides as the note, exactly as the tab's own No
# takes one. Applied by `server._answer_hypothesis` — the code the Findings
# tab's buttons run — so a guess answered from an automation teaches brAIn
# what the same press on the tab would have.
HYPOTHESIS_KIND = "hypothesis"
HYPOTHESIS_ACTIONS = ("confirm", "reject")

# The fifth: stop a timed action (`timed_actions`), Morph's Stop on the
# list it reads out of `timed.json`. One action and one id, the id an int
# the panel minted; the panel runs the action's ending through the same
# `_stop_timed` the panel's own route uses.
TIMED_KIND = "timed"
TIMED_ACTIONS = ("stop",)

# The sixth: a message an automation sent with `brain.notify`. `hold` is one
# that came in its kind's quiet hours, for the panel to send when they end;
# `sent` is one Home Assistant has already sent, for the delivery ledger and
# for the look at whether each phone's push service took it.
NOTIFY_KIND = "notify"
NOTIFY_ACTIONS = ("hold", "sent")
NOTIFY_TITLE_MAX = 200
NOTIFY_TEXT_MAX = 1500


def parse(obj) -> dict | None:
    """A validated request, or None for anything that is not one.

    Three kinds share this queue, because they arrive from the same few
    surfaces and their order matters between them — a tick on an item the
    same burst created has to be applied after the create, and a checks
    pass asked for in the same burst as an ending has to run after it, or
    it re-files what was just settled. A request with no `kind` is a
    finding's, which is what every request written before the to-do list
    existed is.
    """
    if not isinstance(obj, dict):
        return None
    kind = str(obj.get("kind") or "finding").strip().lower()
    if kind == "todo":
        return _parse_todo(obj)
    if kind == "checks":
        return _parse_checks(obj)
    if kind == HYPOTHESIS_KIND:
        return _parse_hypothesis(obj)
    if kind == MORPH_KIND:
        return _parse_morph(obj)
    if kind == MORPH_CASE_KIND:
        return _parse_morph_case(obj)
    if kind == TIMED_KIND:
        return _parse_timed(obj)
    if kind == NOTIFY_KIND:
        return _parse_notify(obj)
    ts = obj.get("ts")
    if isinstance(ts, bool) or not isinstance(ts, (int, float)):
        return None
    action = str(obj.get("action") or "").strip().lower()
    if action not in ACTIONS:
        return None
    hours = obj.get("hours")
    if isinstance(hours, bool) or not isinstance(hours, (int, float)):
        hours = None
    else:
        hours = max(1.0, min(float(hours), SNOOZE_MAX_H))
    return {
        "ts": int(ts),
        "action": action,
        "note": str(obj.get("note") or "").strip()[:NOTE_MAX],
        "hours": hours,
        # Where the answer came from, for the log line and for nothing
        # else: an ending is an ending whichever surface gave it, and a
        # per-surface rule here would be a second policy nobody can see.
        "via": str(obj.get("via") or "")[:32],
    }


def _parse_todo(obj: dict) -> dict | None:
    """A validated to-do request, or None. Every field is another process's.

    `add` carries a sentence and no id because the item does not exist
    yet; everything else carries an id and no sentence. A request that
    could never be applied is rejected here rather than reaching the
    panel and being dropped there with a puzzled log line.
    """
    action = str(obj.get("action") or "").strip().lower()
    if action not in TODO_ACTIONS:
        return None
    item_id = obj.get("id")
    if isinstance(item_id, bool) or not isinstance(item_id, (int, float)):
        item_id = 0
    text = str(obj.get("text") or "").strip()[:TODO_TEXT_MAX]
    if action == "add":
        if not text:
            return None
    elif not item_id:
        return None
    out = {
        "kind": "todo",
        "action": action,
        "id": int(item_id),
        "text": text,
        "note": str(obj.get("note") or "").strip()[:NOTE_MAX],
        "via": str(obj.get("via") or "")[:32],
    }
    if action == "snooze":
        # Morph's slide: a week unless the request names its own days.
        days = obj.get("days")
        if isinstance(days, bool) or not isinstance(days, (int, float)) \
                or days <= 0:
            days = TODO_SNOOZE_DEFAULT_DAYS
        out["days"] = max(1.0, min(float(days), TODO_SNOOZE_MAX_DAYS))
    return out


def _clean_line(value, cap: int) -> str:
    return " ".join(str(value or "").split())[:cap] \
        if isinstance(value, str) else ""


def _parse_morph(obj: dict) -> dict | None:
    """An answer Morph sent on a case, or None. Every field is Morph's.

    The case id is one `cases.case_id` could have minted (`f:`, `h:`, `p:`
    or `t:` and a number), the action one of `MORPH_ACTIONS`, and a reply
    carries words or it is not a turn. `hours` is a snooze's own length,
    bounded the way a finding's is.
    """
    case = obj.get("case")
    if not isinstance(case, str) or not _CASE_ID_RE.match(case.strip()):
        return None
    action = str(obj.get("action") or "").strip().lower()
    if action not in MORPH_ACTIONS:
        return None
    text = obj.get("text")
    text = str(text).strip()[:MORPH_TEXT_MAX] if isinstance(text, str) else ""
    if action == "reply" and not text:
        return None
    hours = obj.get("hours")
    if isinstance(hours, bool) or not isinstance(hours, (int, float)) \
            or hours <= 0:
        hours = None
    else:
        hours = max(1.0, min(float(hours), SNOOZE_MAX_H))
    return {"kind": MORPH_KIND, "case": case.strip(), "action": action,
            "text": text, "hours": hours,
            "via": str(obj.get("via") or "morph")[:32]}


def _parse_morph_case(obj: dict) -> dict | None:
    """A suggestion Morph files (or withdraws) as a case, or None.

    Filing needs a key and a claim; withdrawing needs only the key. The
    words are capped where the store caps a case's own, and an entity id
    that is not shaped like one is dropped rather than trusted.
    """
    action = str(obj.get("action") or "").strip().lower()
    if action not in MORPH_CASE_ACTIONS:
        return None
    key = obj.get("key")
    if not isinstance(key, str) or not _KEY_RE.match(key.strip()):
        return None
    out = {"kind": MORPH_CASE_KIND, "action": action, "key": key.strip(),
           "via": str(obj.get("via") or "morph")[:32]}
    if action == "withdraw":
        return out
    claim = _clean_line(obj.get("claim"), MORPH_CLAIM_MAX)
    if not claim:
        return None
    case_kind = str(obj.get("case_kind") or "opportunity").strip().lower()
    if case_kind not in MORPH_CASE_KINDS:
        case_kind = "opportunity"
    entity = _clean_line(obj.get("entity_id"), 255)
    out.update({
        "case_kind": case_kind,
        "claim": claim,
        "detail": _clean_line(obj.get("detail"), MORPH_DETAIL_MAX),
        "order": morph_order.clean(obj.get("order")),
        "ask": _clean_line(obj.get("ask"), MORPH_ASK_MAX),
        "entity_id": entity if _ENTITY_RE.match(entity) else "",
    })
    return out


def _parse_checks(obj: dict) -> dict:
    """A validated ask for a house checks pass. Never None.

    There is nothing to validate but the word `checks`, which `parse` has
    already read: this request names no row, carries no verb and takes no
    argument, so the only field left is where it came from — and a `via`
    that could not be read is a log line missing four characters, not a
    reason to drop somebody's press.
    """
    return {"kind": "checks", "via": str(obj.get("via") or "")[:32]}


def _parse_hypothesis(obj: dict) -> dict | None:
    """A validated answer to a guess, or None. Every field is another process's.

    The id is an int or the request is dropped, the answer is one of two
    words, and the note is capped where a typed note is capped — the same
    three checks a finding's ending gets, for the same reason.
    """
    ts = obj.get("ts")
    if isinstance(ts, bool) or not isinstance(ts, (int, float)) or not ts:
        return None
    action = str(obj.get("action") or "").strip().lower()
    if action not in HYPOTHESIS_ACTIONS:
        return None
    return {
        "kind": HYPOTHESIS_KIND,
        "ts": int(ts),
        "action": action,
        # Only a "no" has anything to say: a yes files the guess's own claim.
        "note": (str(obj.get("note") or "").strip()[:NOTE_MAX]
                 if action == "reject" else ""),
        "via": str(obj.get("via") or "")[:32],
    }


def _parse_timed(obj: dict) -> dict | None:
    """A request to stop a timed action, or None."""
    action = str(obj.get("action") or "").strip().lower()
    if action not in TIMED_ACTIONS:
        return None
    task_id = obj.get("id")
    if isinstance(task_id, bool) or not isinstance(task_id, int) \
            or task_id <= 0:
        return None
    return {"kind": TIMED_KIND, "action": action, "id": task_id,
            "via": str(obj.get("via") or "")[:32]}


def _parse_notify(obj: dict) -> dict | None:
    """An automation's message, held or sent, or None. `went` is one row for
    each phone: its service, when the call began and ended, and the error
    Home Assistant gave, "" for none. `told` says it is in Home Assistant's
    own notifications already."""
    action = str(obj.get("action") or "").strip().lower()
    message = str(obj.get("message") or "").strip()[:NOTIFY_TEXT_MAX]
    at = obj.get("at")
    if action not in NOTIFY_ACTIONS or not message \
            or obj.get("notify_kind") not in notify_kinds.KINDS \
            or isinstance(at, bool) or not isinstance(at, (int, float)):
        return None
    out = {"kind": NOTIFY_KIND, "action": action, "message": message,
           "notify_kind": obj["notify_kind"],
           "title": str(obj.get("title") or "").strip()[:NOTIFY_TITLE_MAX],
           "at": float(at), "told": obj.get("told") is True,
           "via": str(obj.get("via") or "")[:32]}
    if action == "sent":
        went = []
        for row in obj.get("went") or []:
            row = row if isinstance(row, dict) else {}
            times = [row.get("since"), row.get("until")]
            if isinstance(row.get("service"), str) and all(
                    isinstance(t, (int, float)) and not isinstance(t, bool)
                    for t in times):
                went.append({"service": row["service"][:120],
                             "since": float(times[0]), "until": float(times[1]),
                             "error": str(row.get("error") or "")[:200]})
        if not went:
            return None
        out["went"] = went[:notify_kinds.MAX_PHONES + 1]
    return out


def verb_for(action: str) -> str:
    """The Findings tab's verb for a request's action, or "" for a snooze."""
    return VERBS.get(action, "")


def _files() -> list[Path]:
    try:
        found = [p for p in REQUEST_DIR.glob("*.json") if p.is_file()]
    except OSError:
        return []
    found.sort(key=lambda p: p.name)
    return found


def _prune(files: list[Path], now: float) -> list[Path]:
    """Drop what is too old or too many, oldest first. Returns what is left."""
    stale = []
    for path in files:
        try:
            if now - path.stat().st_mtime > KEEP_S:
                stale.append(path)
        except OSError:
            continue
    keep = [p for p in files if p not in stale]
    if len(keep) > MAX_QUEUED:
        stale += keep[:len(keep) - MAX_QUEUED]
        keep = keep[len(keep) - MAX_QUEUED:]
    for path in stale:
        _drop(path)
    if stale:
        log.warning("dropped %d stale finding request(s)", len(stale))
    return keep


def _drop(path: Path) -> None:
    try:
        path.unlink()
    except OSError as exc:
        # The request was already applied by the time this runs, and
        # applying it again is a no-op — see the module docstring.
        log.info("could not remove %s: %s", path, exc)


def _no_link(path, flags):
    return os.open(path, flags | os.O_NOFOLLOW)


def _read(path: Path) -> dict | None:
    who = ownership.owner()
    try:
        # Whose it is and what it says, off the one open file.
        with open(path, encoding="utf-8", errors="replace",
                  opener=_no_link) as fh:
            st = os.fstat(fh.fileno())
            if st.st_size > MAX_BYTES:
                return None
            if who is not None and st.st_uid == who[0]:
                log.warning("%s was written by brAIn itself: only a person "
                            "gives an answer", path.name)
                return None
            raw = fh.read()
    except OSError:
        return None
    try:
        said = json.loads(raw)
    except ValueError:
        return None
    req = parse(said)
    if req is not None and isinstance(said.get("person"), bool):
        req["person"] = said["person"]
    return req


def collect(now: float | None = None) -> list[dict]:
    """Take what is waiting: validated requests, files removed.

    Deliberately does NOT apply them. An ending is three things — the
    settled key, the memory line in the homeowner's own words, and the
    row deleted — and the panel already has one implementation of that
    (`FINDING_VERBS`, shared with the tab's own buttons). A second one
    here would be a tick in the To-do app teaching brAIn something
    different from the identical press on the Findings tab.
    """
    now = time.time() if now is None else now
    files = _prune(_files(), now)
    out: list[dict] = []
    for path in files[:MAX_PER_PASS]:
        req = _read(path)
        _drop(path)
        if req is None:
            log.info("ignored an unreadable finding request: %s", path.name)
            continue
        out.append(req)
    return out


def pending() -> int:
    """How many requests are waiting, for the diagnostics bundle."""
    return len(_files())


__all__ = [
    "MORPH_ACTIONS", "MORPH_CASE_ACTIONS", "MORPH_CASE_KIND", "MORPH_KIND",
    "ACTIONS", "CHECKS_KIND", "HYPOTHESIS_ACTIONS", "HYPOTHESIS_KIND", "KEEP_S", "MAX_BYTES", "MAX_PER_PASS", "MAX_QUEUED",
    "NOTE_MAX", "REQUEST_DIR", "SNOOZE_DEFAULT_H", "SNOOZE_MAX_H",
    "NOTIFY_ACTIONS", "NOTIFY_KIND",
    "TIMED_ACTIONS", "TIMED_KIND", "TODO_ACTIONS", "TODO_TEXT_MAX",
    "collect", "parse", "pending", "verb_for",
]
