"""Proposals — what could be better, and the change that would make it so.

brAIn keeps four kinds of knowledge apart on purpose, because mixing them
makes each one worse. Memory is what is *true*. A hypothesis is what brAIn
might have *wrong*. A finding is what is *broken*. Activity is what
*happened*. This is the fifth: what could be **better**.

It gets its own store and its own tab rather than joining the work list,
and that is not tidiness. A list of things you might want, sitting beside
a list of things that are broken, makes both worse — the broken things
stop looking urgent and the nice-to-haves start to. The Findings tab
empties; this one does not have to.

The lifecycle is short, because a list of suggestions nobody ever answers
is a second inbox:

    proposed ──"Try it"──▶ trialling ──▶ accepted   it is a real automation now
             └──"No"──────────────────▶ declined    with a note that teaches

**Nothing brAIn writes is enabled on its own**, and that is the whole
point of the store existing. A person may accept a proposal straight from
`proposed` — it is their house and their yes — or try it for a week first.
A trial is a replay of the week as they live it (`trials.py`): every checks
pass replays the proposed automation over the days since it started and
grades each firing against the record of their own presses — *it would
have fired six times; on four of those you did the same thing by hand
within fifteen minutes; on one nothing happened; on one you did the
opposite.* An automation accepted after watching it be right four times
out of six is a different object from one accepted
because it sounded reasonable.

**A decline carries a note, and the note is the half that teaches.** "No"
suppresses one proposal; *"the hall light stays on because my partner works
nights"* is a fact brAIn did not have, and it is the difference between a
list that gets quieter and one that keeps making the same suggestion in new
words. It goes to the memory inbox exactly as a finding's "Wrong" does —
and the box is never required, because a mandatory field turns a one-press
dismissal into a chore and fills up with "no".

**A declined proposal is remembered by its KEY, not by its row.** The rows
are prunable and the ledger is not, for the same reason the findings ledger
is an index rather than a queue: sweeping it is how a suggestion you
already answered comes back next month.

**Nothing here writes an automation.** The store records what was decided;
performing an accepted change is the server's, through the same path the
fixer already uses. A store that could edit `/config` would be a second
writer to somebody's automations with none of the snapshotting the first
one has.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

import atomic_write
import automation_keys
import house_words
import numfmt
import textclip

STORE = Path(os.environ.get("BRAIN_PROPOSALS_FILE", "/data/proposals.json"))
SETTLED_FILE = Path(os.environ.get(
    "BRAIN_PROPOSALS_SETTLED", "/data/proposals-settled.json"))
# Home Assistant cannot see /data, so the tab's own state is republished
# here for the integration to read — derived, never read back.
SHARED = Path(os.environ.get("BRAIN_PROPOSALS_SHARED",
                             "/config/.brain/proposals_state.json"))

STATUSES = ("proposed", "trialling", "accepted", "declined")
# The two a person still owes an answer on. `open` spans both, because
# "how much is waiting on me" is the only question a badge answers.
OPEN_STATUSES = ("proposed", "trialling")

# Seven days, which is the shortest window that contains a whole week of
# a household's habits — a trial over three days answers about Tuesday.
TRIAL_DAYS = 7
# More than this on the tab and it has stopped being a list of things you
# might want and become a second inbox. New proposals are refused rather
# than pushing an unanswered one out.
MAX_OPEN = 12
MAX_ROWS = 200
MAX_SETTLED = 500
NOTE_MAX = 500
TITLE_MAX = 160


def _now() -> float:
    return time.time()


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------

def key_for(obj: dict) -> str:
    """What makes two proposals the same proposal.

    The **automation**, not the sentence describing it: a miner that
    rewords its own explanation next month is still offering the change
    you already declined, and keying on the prose would offer it again.
    """
    config = obj.get("config")
    if config:
        # Over the pre-2024.10 spelling, which every stored key was taken
        # over: brAIn now writes `triggers:`/`actions:`, and a hash that
        # moved with the spelling would offer again every proposal somebody
        # had already declined (`automation_keys.legacy`).
        body = json.dumps(automation_keys.legacy(config), sort_keys=True,
                          separators=(",", ":"))
    else:
        body = _normalise(str(obj.get("title") or ""))
    return hashlib.sha256(
        f"{obj.get('kind') or ''}|{body}".encode()).hexdigest()[:16]


def playbook_class(obj: dict) -> str:
    """The class (smoke, leak, freeze…) of an emergency playbook proposal or
    of the row/ledger entry it became, or "" for anything else."""
    if str((obj or {}).get("kind") or "") != "playbook":
        return ""
    book = (obj or {}).get("playbook")
    return str((book.get("class") if isinstance(book, dict) else "")
               or (obj or {}).get("playbook_class") or "")


def playbook_sensors(obj: dict) -> frozenset:
    """The detectors a playbook proposal (or the entry it became) fires on."""
    book = (obj or {}).get("playbook")
    rows = book.get("sensors") if isinstance(book, dict) else None
    if rows is None:
        rows = (obj or {}).get("playbook_sensors")
    return frozenset(str(r.get("entity_id") if isinstance(r, dict) else r)
                     for r in rows or ())


def _same_playbook(entry: dict, obj: dict) -> bool:
    """Is this row or ledger entry the same emergency playbook as `obj`?

    The class and the detectors that trigger it, and nothing it acts on:
    a playbook's config lists every light, thermostat and blind in the
    house, so a key over the config made a declined playbook a new one the
    day any of them changed. An entry written before this carries no
    detectors (and on the ledger no class, only its title, which is
    constant per class): it is matched on what it has, so a decline made
    under the old keys still stands.
    """
    if str(entry.get("kind") or "") != "playbook":
        return False
    cls = playbook_class(obj)
    have = playbook_class(entry)
    if have:
        if have != cls:
            return False
    elif not (obj.get("title") and entry.get("title") == obj.get("title")):
        return False
    theirs = playbook_sensors(entry)
    return not theirs or theirs == playbook_sensors(obj)


def _same_schedule(entry: dict, obj: dict) -> bool:
    """Is this row or ledger entry the same room's scene schedule as `obj`?

    A room is asked once. Its config moves with the measured wake time and
    with how Home Assistant spelled the scenes' ids, and neither makes one
    somebody answered a new question.
    """
    return (str(entry.get("source") or "") == obj.get("source") == "scene"
            and str(entry.get("kind") or "") == obj.get("kind") == "automation"
            and bool(obj.get("title"))
            and entry.get("title") == obj.get("title"))


def _normalise(text: str) -> str:
    text = str(text or "").lower()
    if any(c >= "\u0250" and c.isalpha() for c in text):
        # A title naming a room in another alphabet: the letters a to z alone
        # made "Four scenes for the …" one proposal whichever room it was.
        return " ".join(text.split())
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


# ---------------------------------------------------------------------------
# The store
# ---------------------------------------------------------------------------

def _read(path: Path, root: str) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = data.get(root) if isinstance(data, dict) else data
    return [r for r in (rows or []) if isinstance(r, dict)]


def _in_house_style(rows: list[dict]) -> list[dict]:
    """The rows with their title and reason in the house's one way of
    writing a time and a date (`numfmt.said_dates`). Every producer
    composes them on the 24-hour clock, and the card, brAIn's own list,
    History, the phone and the ledger all say them. The title of one asked
    for in a sentence is that sentence, and is left as it was typed."""
    for row in rows:
        asked = row.get("spoken") or row.get("intent")
        for key in ("why",) if asked else ("title", "why"):
            if row.get(key):
                row[key] = numfmt.said_dates(row[key])
    return rows


def listing() -> list[dict]:
    """Every proposal, newest first."""
    return sorted(_in_house_style(_read(STORE, "proposals")),
                  key=lambda r: r.get("ts", 0), reverse=True)


def _write(rows: list[dict]) -> None:
    rows = _in_house_style(rows[-MAX_ROWS:])
    atomic_write.write_store(STORE, {"proposals": rows})
    publish_state(rows)


def settled_keys() -> dict[str, dict]:
    return {r["key"]: r for r in _read(SETTLED_FILE, "settled") if r.get("key")}


def _write_settled(rows: list[dict]) -> None:
    atomic_write.write_store(SETTLED_FILE, {"settled": rows[-MAX_SETTLED:]})


def publish_state(rows: list[dict] | None = None) -> None:
    """Republish the mirror. Skipped where the shared volume is absent.

    Hooked into every write rather than called by the caller, so no path
    can change the store without the mirror following — the arrangement
    `findings_store` already keeps. An OSError is a warning and never a
    lost proposal: the row is safe in /data before this is touched.
    """
    rows = listing() if rows is None else rows
    if not SHARED.parent.parent.exists():
        return                       # a dev checkout must not grow a /config
    payload = {
        "generated_at": int(_now()),
        "open": sum(1 for r in rows if r.get("status") in OPEN_STATUSES),
        "proposals": [{k: r.get(k) for k in
                       ("ts", "key", "kind", "title", "why", "status",
                        "source", "trial_ends_at")}
                      for r in rows if r.get("status") in OPEN_STATUSES],
    }
    try:
        SHARED.parent.mkdir(parents=True, exist_ok=True)
        atomic_write.write_json(SHARED, payload)
    except OSError:
        pass                         # see the docstring: never a lost row


# ---------------------------------------------------------------------------
# Offering one
# ---------------------------------------------------------------------------

def _knows(key: str, rows: list[dict]) -> bool:
    return any(r.get("key") == key for r in rows) or key in settled_keys()


def _known(obj: dict, rows: list[dict]) -> bool:
    """`_knows` for a whole proposal: its key, and for a playbook the same
    class (for a scene schedule the same room) under any key an older build
    gave it."""
    if _knows(key_for(obj), rows):
        return True
    same = _same_playbook if playbook_class(obj) else _same_schedule
    return (any(same(r, obj) for r in rows)
            or any(same(e, obj) for e in _read(SETTLED_FILE, "settled")))


def knows(obj: dict) -> bool:
    """Has this change already been offered, or already been answered?

    The same predicate `add` uses, so a producer that asks before doing
    expensive work cannot get a different answer from the store that
    will refuse it — and a producer that does not ask is refused all the
    same.
    """
    return _known(obj, listing())


def _said(text, keep: bool = False) -> str:
    """A proposal's words as the household reads them: brAIn in the third
    person ("brAIn keeps its …", never "brAIn keeps brAIn's …") and the
    reader as "you", never "the homeowner" (`house_words`)."""
    words = " ".join(str(text or "").split())
    return house_words.household(house_words.self_said(words, keep=keep)) \
        if words else ""


def add(obj: dict) -> dict | None:
    """Offer a proposal, or `None` if it is already known or the tab is full.

    Deduped against the live rows **and** the settled ledger, so a
    proposal you declined in March is not offered again in April by a
    miner that has forgotten it asked.
    """
    key = key_for(obj)
    rows = listing()
    if _known(obj, rows):
        return None
    if sum(1 for r in rows if r.get("status") in OPEN_STATUSES) >= MAX_OPEN:
        # Refused rather than pushing an unanswered one out: a list that
        # silently drops what you have not answered is worse than one
        # that stops growing.
        return None

    # A millisecond is not unique and everything keys on this one. A
    # checks pass files playbooks, conditions and routines in one loop,
    # and a write plus a mirror publish takes well under a millisecond —
    # measured, eight adds gave four ids. Two rows under one `ts` is not
    # cosmetic: `get` and `decide` take the first, so pressing Accept on
    # one card writes the other card's automation and settles the other
    # card's key. `intents.note` has carried this guard since it was
    # written, in this shape, for this reason.
    stamp = int(_now() * 1000)
    taken = {int(r.get("ts") or 0) for r in rows}
    while stamp in taken:
        stamp += 1
    row = {
        "ts": stamp,
        "key": key,
        "kind": str(obj.get("kind") or "automation")[:40],
        # brAIn as its one narrator and the household as "you" (#1943),
        # whoever wrote the words: a miner's sentence comes back unchanged.
        "title": textclip.clip(_said(obj.get("title"), keep=True), TITLE_MAX),
        "why": textclip.clip(_said(obj.get("why")), 1000),
        "source": str(obj.get("source") or "")[:60],
        "config": obj.get("config"),
        "replay": obj.get("replay"),
        # What the automation does TODAY, replayed over the same window.
        # A condition proposal's whole case is the pair — "30 times, and
        # 22 with this" — and one number on its own is a fact about an
        # automation rather than an argument for changing it.
        "replay_before": obj.get("replay_before"),
        # The id of the entry an accept must REPLACE rather than append
        # to. Empty for every producer that adds an automation; set by
        # the condition miner, which edits somebody's own rule.
        "edits": str(obj.get("edits") or "")[:64],
        # Which automation that is, by entity id and by the name a person
        # would recognise — the accept path verifies against the entity
        # Home Assistant actually registered, which a rename moves and a
        # slug of the alias would not follow.
        "automation": obj.get("automation"),
        # An emergency playbook's evidence is the LIST of what it would
        # act on, exactly as a routine's is its replay — so it rides on
        # the row for the same reason. `key_for` hashes the config and
        # never this, so a card that renders differently is still the
        # same change.
        "playbook": obj.get("playbook"),
        # A one-off's evidence is the person's own sentence and Claude's
        # restatement of it, side by side — which half was misread is the
        # only thing worth knowing when it is wrong. It rides here for the
        # same reason a playbook's list does, and `key_for` hashes the
        # config and never this.
        "intent": obj.get("intent"),
        # A standing rule asked for in a sentence carries the sentence,
        # the restatement and the grade against the person ledger, for
        # the reason a one-off carries `intent`: `key_for` hashes the
        # config and never this.
        "spoken": obj.get("spoken"),
        # The digest of the automation an edit was built from, and for a
        # routine addition the one step it adds: what the nightly step
        # checks against the live entry before it writes anything
        # (`server._own_rebase`). Never in `key_for`.
        "built_from": str(obj.get("built_from") or "")[:64],
        "adds": obj.get("adds") if isinstance(obj.get("adds"), dict) else None,
        "status": "proposed",
        "note": "",
    }
    if not row["title"]:
        return None
    rows.append(row)
    _write(rows)
    return row


def config_digest(config) -> str:
    """One automation's config, as a digest stable across re-reads."""
    return hashlib.sha256(json.dumps(config, sort_keys=True, default=str)
                          .encode("utf-8")).hexdigest()[:32]


def rebase(ts: int, config: dict) -> dict | None:
    """Replace an open edit proposal's config with one built on the entry
    as it is now (a routine addition re-derived by the nightly step). The
    key is kept: it is still the same offer."""
    rows = listing()
    for row in rows:
        if row.get("ts") == ts and row.get("status") in OPEN_STATUSES:
            row["config"] = config
            _write(rows)
            return row
    return None


def refresh_playbook(obj: dict) -> bool:
    """Bring an unanswered playbook card up to how it is composed now.

    Only when every device in the new one is already on the card in the
    same group, so nothing is ever added to what somebody is reading.
    """
    def targets(book) -> dict:
        return {g.get("service"): {t.get("entity_id") for t in
                                   g.get("targets") or []}
                for g in (book or {}).get("groups") or []}

    rows = listing()
    for row in rows:
        if row.get("status") not in OPEN_STATUSES or \
                not _same_playbook(row, obj) or \
                row.get("config") == obj.get("config"):
            continue
        had, has = targets(row.get("playbook")), targets(obj.get("playbook"))
        if any(not ids <= had.get(service, set())
               for service, ids in has.items()):
            return False
        if had != has:
            row["why"] = textclip.clip(_said(obj.get("why")), 1000)
        row["config"], row["playbook"] = obj.get("config"), obj.get("playbook")
        _write(rows)
        return True
    return False


def refresh_schedule(obj: dict) -> bool:
    """Point an unanswered schedule card at the scenes Home Assistant has:
    one composed before their ids were read off the registry names scenes
    that do not exist in a room called "Café" or "Sam's Room"."""
    rows = listing()
    for row in rows:
        config = row.get("config")
        if row.get("status") != "proposed" or not _same_schedule(row, obj) \
                or not isinstance(config, dict) \
                or config.get("actions") == obj["config"]["actions"]:
            continue
        row["config"], row["key"] = obj["config"], key_for(obj)
        row["why"] = textclip.clip(_said(obj.get("why")), 1000)
        _write(rows)
        return True
    return False


def get(ts: int) -> dict | None:
    for row in listing():
        if row.get("ts") == ts:
            return row
    return None


# ---------------------------------------------------------------------------
# Answering one
# ---------------------------------------------------------------------------

def start_trial(ts: int, now: float | None = None) -> dict | None:
    """Move a proposal into its shadow week. Only from `proposed`."""
    now = _now() if now is None else now
    rows = listing()
    for row in rows:
        if row.get("ts") != ts:
            continue
        if row.get("status") != "proposed":
            return None
        row["status"] = "trialling"
        row["trial_started_at"] = int(now)
        row["trial_ends_at"] = int(now + TRIAL_DAYS * 86400)
        _write(rows)
        return row
    return None


def trial_due(row: dict, now: float | None = None) -> bool:
    """Whether a trial has run its week."""
    now = _now() if now is None else now
    return (row.get("status") == "trialling"
            and now >= (row.get("trial_ends_at") or 0))


def record_trial(ts: int, result: dict) -> dict | None:
    """Attach what the shadow week saw. Does not end the trial.

    Separate from `start_trial` and from the endings on purpose: the
    report is evidence a person reads, and a store that ended a trial by
    writing its own result would be deciding the thing it is reporting
    on.
    """
    rows = listing()
    for row in rows:
        if row.get("ts") == ts and row.get("status") == "trialling":
            row["trial_result"] = result
            _write(rows)
            return row
    return None


def _settle(row: dict, status: str, note: str, now: float,
            applied: dict | None = None, by: str = "") -> None:
    entry = {
        "key": row.get("key"),
        "kind": row.get("kind"),
        "title": row.get("title"),
        "status": status,
        "note": note,
        "source": row.get("source"),
        "settled_at": int(now),
    }
    if by:
        # Who said yes when it was not a person's press: the nightly step
        # working brAIn's own list (`backlog.py`). History says so.
        entry["by"] = by
    if playbook_class(row):
        entry["playbook_class"] = playbook_class(row)
        entry["playbook_sensors"] = sorted(playbook_sensors(row))
    if applied:
        # What an accept actually produced, on the one record that
        # outlives the row. "Accepted" and "accepted, and here is the
        # automation it became" are different claims, and only the second
        # one can be checked against the house six months later.
        entry["automation_id"] = applied.get("automation_id")
        entry["entity_id"] = applied.get("entity_id")
    ledger = _read(SETTLED_FILE, "settled")
    ledger.append(entry)
    _write_settled(ledger)


def decide(ts: int, status: str, note: str = "",
           now: float | None = None,
           applied: dict | None = None, by: str = "") -> dict | None:
    """Accept or decline. The row leaves the list and the key is remembered.

    `note` is optional by design — "not for me" needs no essay, and a
    required field turns a one-press dismissal into a chore.
    """
    if status not in ("accepted", "declined"):
        return None
    now = _now() if now is None else now
    rows = listing()
    for i, row in enumerate(rows):
        if row.get("ts") != ts:
            continue
        if row.get("status") not in OPEN_STATUSES:
            return None
        note = str(note or "").strip()[:NOTE_MAX]
        row["status"] = status
        row["note"] = note
        row["decided_at"] = int(now)
        if applied:
            row["automation_id"] = applied.get("automation_id")
            row["entity_id"] = applied.get("entity_id")
        if by:
            row["by"] = by
        _settle(row, status, note, now, applied, by)
        rows.pop(i)
        _write(rows)
        return row
    return None


def reopen(row: dict) -> dict | None:
    """Put an answered proposal back on the list — the undo half.

    Keyed on the original ``ts``, exactly as ``findings_store.restore``
    is and for the same reason: that id is what every pending token and
    open dialog holds, and a proposal that came back under a new one
    would be a different row to everything referring to it. It refuses
    over an occupied id rather than overwriting.

    It also drops the settled key, which is ``unsettle``'s job on the
    findings side: leaving it would put the row back on a list that the
    next producer is forbidden from ever offering again.
    """
    ts = int(row.get("ts") or 0)
    if not ts or not str(row.get("title") or "").strip():
        return None
    rows = listing()
    if any(int(r.get("ts") or 0) == ts for r in rows):
        return None

    back = {k: v for k, v in row.items()
            if k not in ("decided_at", "automation_id", "entity_id")}
    back["status"] = "proposed"
    back["note"] = ""
    # A trial that was running when it was accepted comes back as a
    # proposal rather than as a trial with a week that has since passed:
    # "try it for a week" is a promise about the next seven days, and
    # restoring one whose window closed while the automation was live
    # would show a report about a week the house was not in.
    for key in ("trial_started_at", "trial_ends_at", "trial_result"):
        back.pop(key, None)
    rows.append(back)
    _write(rows)

    key = str(row.get("key") or "")
    if key:
        ledger = _read(SETTLED_FILE, "settled")
        kept = [e for e in ledger if e.get("key") != key]
        if len(kept) != len(ledger):
            _write_settled(kept)
    return back


def memory_line(row: dict, status: str) -> str:
    """The plain fact an ending records, in the homeowner's own words.

    A decline with a reason is a fact about the house; one without is a
    preference about a suggestion, which memory has no use for. An accept
    is always worth recording: the house now behaves differently.
    """
    title = row.get("title") or "a proposal"
    if status == "accepted":
        if row.get("spoken"):
            # Their own sentence, not brAIn's suggestion: the record has
            # to say who asked, or memory learns that brAIn proposed a
            # rule the homeowner wrote.
            return f"Asked brAIn for an automation and accepted it: {title}"
        return f"Accepted brAIn's suggestion: {title}"
    note = (row.get("note") or "").strip()
    if not note:
        return ""
    return f"Declined brAIn's suggestion ({title}). They said: {note}"


def counts(rows: list[dict] | None = None) -> dict:
    rows = listing() if rows is None else rows
    out = {s: 0 for s in STATUSES}
    for row in rows:
        status = row.get("status")
        if status in out:
            out[status] += 1
    out["open"] = sum(out[s] for s in OPEN_STATUSES)
    return out


__all__ = [
    "MAX_OPEN", "MAX_ROWS", "OPEN_STATUSES", "SETTLED_FILE", "SHARED",
    "STATUSES", "STORE", "TRIAL_DAYS", "add", "counts", "decide", "get",
    "key_for", "knows", "listing", "memory_line", "publish_state",
    "record_trial", "refresh_playbook",
    "refresh_schedule", "reopen", "settled_keys", "start_trial", "trial_due",
]
