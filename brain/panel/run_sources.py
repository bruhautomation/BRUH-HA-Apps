"""Who asked for a conversation — the one thing Claude Code doesn't record.

The CLI files every conversation under its working directory and says
nothing about which of us started it. Six things drive the same Claude Code
from ``/config``: you (the chat pane and the classic terminal), the voice
assistant, the automation listener, a study session, and the memory
consolidator. In the rail they all looked identical, so a house that talks
to Assist and files memory on a schedule showed a column of near-identical
machine prompts with the person's own chats buried among them.

The contract is one line long, and it is a contract rather than a guess:
**a background caller mints the session id itself** (``--session-id``) and
records it here *before* the run. A conversation whose id is not in this
ledger is one nobody claimed — which is exactly what "a person typed it"
looks like, so the default falls out for free rather than being inferred
from prompt text that would drift the moment a prompt was reworded.

The ledger is an index, not a queue: nothing reads an entry and removes it.
It is capped instead, oldest-first, because a session id whose transcript
the CLI pruned months ago has nothing left to label — and never below the
CLI's own clean-up window (`KEEP_S`), because one whose transcript is still
there does.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import atomic_write

# Persistent and add-on owned. Not under /config: it is bookkeeping about
# our own processes, not something a person edits or backs up.
LEDGER = Path(os.environ.get("BRAIN_RUN_SOURCES", "/data/run-sources.jsonl"))

# Every face that drives Claude Code, and what to call it on screen. The
# panel renders `label`; `blurb` is the one-line "what this is" for the
# filter. "you" is not here on purpose — it is the absence of an entry.
#
# Most faces run from /config; the two marked `store: "engine"` run from
# CLAUDE_HOME (`engine._run_cli`), so the CLI files their transcripts under
# a different project directory and the panel lists them from there. They
# are records to read, never conversations to resume: the CLI can in fact
# resume by id across directories, but their earlier turns ran under the
# analyst's read-only scoping (or the fixer's) with a card contract, and
# quietly continuing that under the chat's permissions would change the
# conversation's rules mid-thread. In the engine's directory an UNCLAIMED
# id is dropped, not defaulted — nothing there is yours, and the odd
# unclaimed run (the auth self-check) is a probe, not a conversation.
SOURCES: dict[str, dict[str, str]] = {
    "voice": {"label": "Voice", "blurb": "Assist asked it something"},
    "automation": {"label": "Automation", "blurb": "an automation ran a task"},
    # Morph, the dashboard: a change request somebody told it, its learning
    # pass, and a conversation typed into its Ask line. Every Morph task
    # carries `"source": "morph"`, and the automation listener claims its
    # session under that rather than as Automation (a change request) or as
    # nobody's (a conversation, which then read as the person's own chat in
    # brAIn). In /config's store, not the engine's: a Morph conversation is
    # one the person may carry on in brAIn's chat, never a record.
    "morph": {"label": "Morph", "blurb": "what Morph asked for: changes, its "
              "learning pass and conversations from its Ask line"},
    "memory": {"label": "Memory", "blurb": "filing the inbox into memory"},
    "study": {"label": "Study", "blurb": "a study session"},
    "card": {"label": "Cards", "blurb":
             "an insight run — scheduled, or a question you asked",
             "store": "engine"},
    "fix": {"label": "Fixes", "blurb": "a Fix it run at the house",
            "store": "engine"},
    # `brain doctor --deep` and `brain doctor --rehearse`. Claimed for the
    # same reason the consolidator's runs are: they are probes, not
    # conversations, and a rail offering somebody "Reply with exactly: OK"
    # as something they said is a rail with the person's own chats buried
    # under machine ones. Filed under the engine's store because that is
    # where nearly all of them run from (`engine._run_cli` works from
    # CLAUDE_HOME); the deep run's one chat-session probe lives in
    # /config's store and is claimed here too, so the default rail — which
    # asks for "you" — does not show it either.
    "doctor": {"label": "Doctor", "blurb": "a deep self-check round trip",
               "store": "engine"},
    # Removed in 5.9.0; kept so its old rows still have a name.
    "curiosity": {"label": "Curiosity",
                  "blurb": "working out why somebody did something by hand",
                  "store": "engine"},
    # Deciding whether a house check's finding is worth showing. A probe
    # like `doctor`, and the one whose transcript somebody
    # is most likely to open on purpose: the Findings tab links a held row
    # straight to it, because "I can see the discussion you had about it"
    # is what makes a verdict arguable rather than a word.
    "triage": {"label": "Triage",
               "blurb": "checking whether a finding is worth showing",
               "store": "engine"},
    # The attention loop: a first look over a batch of signals, and the
    # investigation a verdict buys. A probe like `triage`, which is what it
    # replaced — and the one here somebody is most likely to open on
    # purpose, because a case on the Home feed links straight to the run
    # that made the claim, and "I can read what it looked at" is what makes
    # a claim arguable rather than an assertion.
    "resident": {"label": "Watching",
                 "blurb": "watching the house, and looking into what it saw",
                 "store": "engine"},
    # The action gate's model question (`gate.py`): a probe, never a
    # conversation — it is shown the person's words, a proposed call and
    # what it reaches, and answers one word.
    "gate": {"label": "Action gate",
             "blurb": "checking an action against what you asked for",
             "store": "engine"},
    # A follow-up look at a fix brAIn made a day, a week or a month ago,
    # when nothing deterministic could say whether it held.
    "followup": {"label": "Follow-up",
                 "blurb": "checking a fix brAIn made is still holding",
                 "store": "engine"},
    # `tests/corpus/replay.py` — the same argument as `doctor`, one step
    # further from a person: a replay re-runs somebody else's captured
    # prompt to score this release's version of it, so every turn is a
    # measurement and none of it is a conversation anybody had.
    "replay": {"label": "Replay", "blurb": "a corpus run, scoring a prompt",
               "store": "engine"},
    # Home Assistant's own maintainer: names and rooms proposed for
    # review, the house book, the overnight health check, an upgrade
    # verdict and the access review. Probes over a digest, never a
    # conversation anybody had — and the one whose transcript a person may
    # open on purpose, to see what an upgrade verdict actually read.
    "maintenance": {"label": "Upkeep",
                    "blurb": "tidying, the house book, health and updates",
                    "store": "engine"},
}

# The sources whose transcripts live in the engine's project directory
# rather than /config's. The server routes their listing there.
ENGINE_SOURCES = frozenset(
    key for key, meta in SOURCES.items() if meta.get("store") == "engine")

# Newest entries kept. Generous — a busy house making a session every voice
# command still takes weeks to roll a fortnight of chats out of the file.
MAX_ENTRIES = 4000
# Rewriting the file on every append would be one read+write per voice
# command; instead let it drift this far past the cap before compacting.
PRUNE_SLACK = 1000
# **Never prune a claim whose transcript can still be on disk** (#1919). The
# cap counted entries, and every engine run (cards, triage, the Resident)
# claims on this one ledger beside /config's background runs: at 180 claims
# a day the newest 4000 were 22 days, so a background run's transcript the
# CLI still held (30 days, or 23 once `conversations.age_background` moved
# it) lost its claim and became "a person's" — listed in Chats, read into
# the conversation digests, kept in the archive and never aged in the
# terminal's /resume. Entries younger than the CLI's own clean-up (30 days)
# and a day are kept whatever the count; only older ones go to the cap.
KEEP_S = 31 * 86400
# ...under a ceiling, so a runaway caller cannot make every read slow.
HARD_MAX = 40000

_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,120}")


def known(source: str) -> bool:
    return source in SOURCES


def label(source: str) -> str:
    entry = SOURCES.get(source)
    return entry["label"] if entry else source


def record(session_id: str, source: str) -> bool:
    """Claim a session id for a source. Never raises — this is bookkeeping.

    Called before the run, because the point is to know whose a session is
    even if the run then fails: a crashed study session still left a
    transcript behind, and it should still be labelled as one.
    """
    if not session_id or not _ID_RE.fullmatch(session_id) or not known(source):
        return False
    line = json.dumps({"id": session_id, "source": source,
                       "ts": int(time.time())}, separators=(",", ":"))
    try:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with LEDGER.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        return False
    _maybe_prune()
    return True


# A conversation's title, when whoever opened it knew one: an ask-about's
# subject or the person's own words, a discussion's card, what somebody
# typed into Morph's Ask line. Written on the same ledger, as a line with a
# `title` and no `source` (a person's own chat has no source), so it costs
# no second file and `lookup` never reads it as a claim.
MAX_TITLE = 120


def record_title(session_id: str, title: str) -> bool:
    """Name a conversation as it opens. Never raises."""
    title = " ".join(str(title or "").split())[:MAX_TITLE]
    if not session_id or not _ID_RE.fullmatch(session_id) or not title:
        return False
    line = json.dumps({"id": session_id, "title": title, "ts": int(time.time())},
                      separators=(",", ":"), ensure_ascii=False)
    try:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with LEDGER.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        return False
    _maybe_prune()
    return True


def titles(session_ids) -> dict[str, str]:
    """``{session id: title}`` for the ids whose opener named them; the
    first title recorded for an id is its title, so a resumed conversation
    keeps the name it opened with."""
    wanted = {sid for sid in session_ids if sid}
    found: dict[str, str] = {}
    if not wanted:
        return found
    for entry in _read():
        sid = entry.get("id")
        title = entry.get("title")
        if sid in wanted and sid not in found and isinstance(title, str) and title.strip():
            found[sid] = " ".join(title.split())[:MAX_TITLE]
    return found


def voice_claims() -> dict[str, list[tuple[float, str]]]:
    """Every voice session with who was asking in it, oldest first:
    ``{session id: [(from when, who)]}``. Who is what the claim says
    (`brain_voice_context.ASKED_BY`), "" where it does not: a claim from
    before it was recorded, or a core that could not tell."""
    found: dict[str, list[tuple[float, str]]] = {}
    for entry in _read():
        sid, source = entry["id"], entry.get("source")
        if source == "voice":
            found.setdefault(sid, []).append(
                (_ts(entry), str(entry.get("asked_by") or "")))
        elif known(source):
            found.pop(sid, None)        # last claim wins, as in `lookup`
    return found


def _read() -> list[dict]:
    try:
        text = LEDGER.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("id"):
            out.append(entry)
    return out


def _ts(entry: dict) -> float:
    try:
        return float(entry.get("ts") or 0)
    except (TypeError, ValueError):
        return 0.0


# Once a look found nothing old enough to drop, this many appends go by
# before the next one: the ledger may stay over the cap for a month of
# claims (`KEEP_S`), and reading all of it on every append is not worth it.
PRUNE_EVERY = 200
_SINCE_LOOK = [0]


def _maybe_prune() -> None:
    if _SINCE_LOOK[0] > 0:
        _SINCE_LOOK[0] -= 1
        return
    try:
        if LEDGER.stat().st_size < (MAX_ENTRIES + PRUNE_SLACK) * 60:
            return          # cheap upper bound on "could it even be over?"
    except OSError:
        return
    entries = _read()
    if len(entries) <= MAX_ENTRIES + PRUNE_SLACK:
        return
    since = time.time() - KEEP_S
    first = len(entries) - MAX_ENTRIES
    while first > 0 and _ts(entries[first - 1]) >= since:
        first -= 1
    first = max(first, len(entries) - HARD_MAX)
    if first < PRUNE_SLACK:
        _SINCE_LOOK[0] = PRUNE_EVERY
        return      # nothing old enough to drop yet: no rewrite
    keep = entries[first:]
    try:
        atomic_write.write_lines(LEDGER, keep, separators=(",", ":"))
    except OSError:
        # Pruning is housekeeping: an over-long ledger still answers every
        # question a short one does. The scratch file is cleaned up by the
        # writer, so there is nothing left to tidy here.
        pass


def lookup(session_ids) -> dict[str, str]:
    """``{session id: source}`` for the ids that were claimed.

    One read for a whole listing rather than one per row. Ids nobody
    claimed are simply absent — the caller's default is what "yours" means.
    """
    wanted = {sid for sid in session_ids if sid}
    if not wanted:
        return {}
    found: dict[str, str] = {}
    for entry in _read():
        sid = entry.get("id")
        source = entry.get("source")
        if sid in wanted and known(source):
            found[sid] = source          # last claim wins, as with a resume
    return found
