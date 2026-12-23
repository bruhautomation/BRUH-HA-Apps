"""Dedup index for the insights analyst — what it has already said and asked.

Two collections live in one JSON file at /data/knowledge.json:

  facts      — discoveries the analyst has already announced. Deduplicated
               by normalized text so the same finding is never announced,
               or re-queued to memory, twice.
  questions  — every clarifying question ever put to the homeowner, with a
               lifecycle: open → answered | dismissed. This is the single
               source of truth for "have I asked this before?".

This store is a DEDUP INDEX, not memory. Memory is the document at
memory.md, which the consolidator owns and which is injected separately.
What lives here is the bookkeeping that stops the analyst repeating
itself: which discoveries it has already announced, and which questions
it has already put to the homeowner.

``prompt_block()`` therefore renders almost none of it — only the
rejected lines of inquiry, because "that was the wrong track" is something
the model cannot work out for itself. Those are read from BOTH this store
and the hypothesis queue, since a rejection lands in one, the other, or
both depending on which surface it was given on; see its docstring.

Retention (plan 2.4, `docs/design/self-learning-plan-2026-11.md`): the
store is bounded by age and reference count, and what leaves keeps its
fingerprint. A fact's body stays while it is referenced — every re-add
of the same claim is a reference (`hits`, `last_seen`) — and leaves once
it has gone `RETAIN_DAYS` without one (longer for a fact referenced
`KEEP_HITS` times or more). Over the `MAX_FACTS` cap the least referenced,
longest unseen body goes first. Either way the body becomes a digest in
`seen`, so the analyst still knows it said it — the invariant "nothing may
be deleted from it" always protected. Questions are the same: an answered
or dismissed question's body ages out into `asked` digests, so
`is_known_question` still says it was asked; an open one never ages, and
the newest dismissed ones the prompt's dead-ends block reads are kept.

File shape:
  {"facts": [{"ts": 1752…, "text": "...", "source": "insights",
              "category": "energy", "hits": 2, "last_seen": 1752…}],
   "questions": [{"ts": 1752…, "text": "...", "category": "energy",
                  "status": "open"|"answered"|"dismissed",
                  "answer": "...", "answered_at": 1752…,
                  "asked_count": 2, "last_asked": 1752…}]}

This module deliberately avoids aiohttp so the test suite can import it
without the add-on runtime.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata

import atomic_write
import hypotheses

KNOWLEDGE_FILE = os.environ.get("BRAIN_KNOWLEDGE_FILE", "/data/knowledge.json")

MAX_FACTS = 200
# How many announcements the ledger REMEMBERS, as opposed to how many it
# keeps in full. The list above is what a person scrolls and is capped for
# that; the dedup half is a set of short digests and has to outlive it, or
# the 201st discovery pushes the first one out and the analyst announces it
# again — the one thing this store exists to prevent. Ten times the list,
# sixteen hex characters each: a few hundred kilobytes at the very most.
MAX_SEEN = 5000
MAX_QUESTIONS = 200
# Retention by age plus reference count. A body unseen for RETAIN_DAYS
# leaves for its digest; one referenced KEEP_HITS times or more is kept
# KEEP_HITS_FACTOR times as long. Questions use the same clock.
RETAIN_DAYS = 180
KEEP_HITS = 3
KEEP_HITS_FACTOR = 4
MAX_ASKED = 5000
MAX_TEXT_CHARS = 500
MAX_ANSWER_CHARS = 1000
# prompt_block renders ONLY rejected lines of inquiry, hard-capped. Facts
# live in the memory document and are injected from there; the ask-history
# is enforced in code, not in the prompt.
PROMPT_DEAD_ENDS = 20
PROMPT_MAX_CHARS = 2000

_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\s]")


def normalize(text: str) -> str:
    """Case/punctuation/whitespace-insensitive form used for deduplication."""
    text = unicodedata.normalize("NFKC", str(text or "")).lower()
    text = _PUNCT_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

def _load() -> dict:
    try:
        with open(KNOWLEDGE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        facts = data.get("facts")
        questions = data.get("questions")
        seen = data.get("seen")
        asked = data.get("asked")
        return {
            "facts": [f for f in facts if isinstance(f, dict)] if isinstance(facts, list) else [],
            "questions": [q for q in questions if isinstance(q, dict)]
            if isinstance(questions, list) else [],
            "seen": [s for s in seen if isinstance(s, str)]
            if isinstance(seen, list) else [],
            "asked": [s for s in asked if isinstance(s, str)]
            if isinstance(asked, list) else [],
        }
    except (OSError, ValueError, AttributeError, TypeError):
        return {"facts": [], "questions": [], "seen": [], "asked": []}


def _digest(key: str) -> str:
    """A normalised fact as the ledger remembers it once it has aged out.

    Only ever compared against itself, so a short digest is enough and a
    copy of the sentence would be the list again under another name.
    """
    return hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:16]


def _write(data: dict) -> None:
    atomic_write.write_json(KNOWLEDGE_FILE, data)


def _last_seen(row: dict) -> int:
    return int(row.get("last_seen") or row.get("last_asked")
               or row.get("answered_at") or row.get("ts") or 0)


def _expired(row: dict, now: float) -> bool:
    days = RETAIN_DAYS * (KEEP_HITS_FACTOR
                          if int(row.get("hits") or 0) >= KEEP_HITS else 1)
    return now - _last_seen(row) > days * 86400


def _retain(data: dict, now: float | None = None) -> bool:
    """Apply the retention policy in place; True when anything moved.

    Bodies leave, fingerprints stay: a fact's digest joins `seen` and a
    question's joins `asked`, so neither is ever announced or asked again.
    """
    now = time.time() if now is None else float(now)
    moved = False
    # Facts: aged out first, then the cap by reference count and age.
    keep, out = [], []
    for f in data["facts"]:
        (out if _expired(f, now) else keep).append(f)
    if len(keep) > MAX_FACTS:
        # Least referenced first, then least recently referenced, then
        # oldest by position (a `ts` is unique only among rows still held).
        ranked = sorted(range(len(keep)), key=lambda i: (
            int(keep[i].get("hits") or 0), int(keep[i].get("last_seen") or 0), i))
        drop = set(ranked[:len(keep) - MAX_FACTS])
        out += [f for i, f in enumerate(keep) if i in drop]
        keep = [f for i, f in enumerate(keep) if i not in drop]
    if out:
        moved = True
        data["facts"] = keep
        seen = data["seen"] + [_digest(normalize(f.get("text", ""))) for f in out]
        data["seen"] = list(dict.fromkeys(seen))[-MAX_SEEN:]
    # Questions: an open one never ages; the newest dismissed ones stay for
    # the prompt's dead ends; everything else ages out, then the cap.
    questions = data["questions"]
    dismissed = [i for i, q in enumerate(questions)
                 if q.get("status") == "dismissed"][-PROMPT_DEAD_ENDS:]
    pinned = set(dismissed)
    keep_q, out_q = [], []
    for i, q in enumerate(questions):
        settled = q.get("status") in ("answered", "dismissed")
        if settled and i not in pinned and _expired(q, now):
            out_q.append(q)
        else:
            keep_q.append(q)
    if len(keep_q) > MAX_QUESTIONS:
        over = len(keep_q) - MAX_QUESTIONS
        removable = [q for q in keep_q if q.get("status") != "open"][:over]
        if len(removable) < over:
            removable += [q for q in keep_q if q.get("status") == "open"][
                :over - len(removable)]
        gone = {id(q) for q in removable}
        out_q += removable
        keep_q = [q for q in keep_q if id(q) not in gone]
    if out_q:
        moved = True
        data["questions"] = keep_q
        asked = data["asked"] + [_digest(normalize(q.get("text", "")))
                                 for q in out_q]
        data["asked"] = list(dict.fromkeys(asked))[-MAX_ASKED:]
    return moved


def retain(now: float | None = None) -> bool:
    """Apply the retention policy to the file now (the scheduler's or a
    test's call; every write applies it too)."""
    with _locked():
        data = _load()
        if _retain(data, now):
            _write(data)
            return True
    return False


def _locked():
    """This store's lock, read off the module attribute at call time.

    Every mutation below is a read-modify-write of one JSON file, and they
    run on the panel's thread pool: ``asyncio.to_thread`` means two requests
    really are in two threads, and two `add_fact` calls that overlap both
    load the same list and both write their own copy of it back — the
    second one lands and the first one's fact is simply not in the file.
    An in-process lock would not be enough even so: the consolidator and
    the study watcher are separate processes reading the same path.
    """
    return atomic_write.locked(KNOWLEDGE_FILE)


def _unique_ts(used: set[int]) -> int:
    ts = int(time.time())
    while ts in used:
        ts += 1
    return ts


# ---------------------------------------------------------------------------
# Facts
# ---------------------------------------------------------------------------

def list_facts() -> list[dict]:
    """All stored facts, oldest first: [{ts, text, source, category}, ...]."""
    out = []
    for f in _load()["facts"]:
        text = str(f.get("text") or "").strip()
        if text:
            out.append({
                "ts": int(f.get("ts") or 0),
                "text": text[:MAX_TEXT_CHARS],
                "source": str(f.get("source") or "insights"),
                "category": str(f.get("category") or ""),
            })
    return out


def add_fact(text: str, source: str = "insights", category: str = "") -> tuple[dict | None, bool]:
    """Store a fact unless an equivalent one exists.

    Returns (entry, created): the stored/existing entry and whether it is
    new. Callers use `created` to avoid re-announcing (or re-submitting to
    the shared memory) a fact the store already holds.
    """
    text = str(text or "").strip()[:MAX_TEXT_CHARS]
    if not text:
        return None, False
    key = normalize(text)
    if not key:
        return None, False
    with _locked():
        data = _load()
        for f in data["facts"]:
            if normalize(f.get("text", "")) == key:
                # A reference: what retention keeps a body for.
                f["hits"] = int(f.get("hits") or 0) + 1
                f["last_seen"] = int(time.time())
                _write(data)
                return f, False
        # Aged out of the list is not forgotten: the digest outlives the
        # row. Nothing to return but the claim itself — the entry it was
        # is gone, and inventing one would be a row nobody stored.
        if _digest(key) in set(data["seen"]):
            return {"text": text, "source": str(source or "insights")[:32],
                    "category": str(category or "")[:64]}, False
        entry = {
            "ts": _unique_ts({int(f.get("ts") or 0) for f in data["facts"]}),
            "text": text,
            "source": str(source or "insights")[:32],
            "category": str(category or "")[:64],
        }
        data["facts"].append(entry)
        # The list is capped for the person reading it, and bounded by age
        # and references (`_retain`); what leaves it is remembered as a
        # digest, which is what "nothing may be deleted from it" was always
        # about (see MAX_SEEN).
        _retain(data)
        _write(data)
    return entry, True


# There is deliberately no remove_fact. The ledger is a dedup index —
# deleting an entry is how the analyst comes to re-announce something the
# homeowner has already seen — and the one function that could do it sat
# here for months, called by nothing, waiting to be "helpfully" wired up.


# ---------------------------------------------------------------------------
# Questions
# ---------------------------------------------------------------------------

def list_questions(status: str | None = None) -> list[dict]:
    """Stored questions, oldest first; optionally filtered by status."""
    out = []
    for q in _load()["questions"]:
        text = str(q.get("text") or "").strip()
        if not text:
            continue
        st = q.get("status")
        if st not in ("open", "answered", "dismissed"):
            st = "open"
        if status is not None and st != status:
            continue
        out.append({
            "ts": int(q.get("ts") or 0),
            "text": text[:MAX_TEXT_CHARS],
            "category": str(q.get("category") or ""),
            "status": st,
            "answer": str(q.get("answer") or "")[:MAX_ANSWER_CHARS],
            "answered_at": int(q.get("answered_at") or 0),
            "asked_count": int(q.get("asked_count") or 1),
            "last_asked": int(q.get("last_asked") or q.get("ts") or 0),
        })
    return out


def is_known_question(text: str) -> bool:
    """True when an equivalent question exists in ANY status — i.e. the
    analyst has asked it before and must not surface it again."""
    key = normalize(text)
    if not key:
        return True  # blank never surfaces
    data = _load()
    if _digest(key) in set(data["asked"]):
        return True   # aged out of the list, still asked
    return any(normalize(q.get("text", "")) == key for q in data["questions"])


def record_question(text: str, category: str = "") -> dict | None:
    """Register that the analyst asked a question.

    A brand-new question is stored open. An equivalent existing question
    just gets its asked_count/last_asked bumped — its status (answered,
    dismissed) is never reset, so it stays retired.
    """
    text = str(text or "").strip()[:MAX_TEXT_CHARS]
    key = normalize(text)
    if not key:
        return None
    now = int(time.time())
    with _locked():
        data = _load()
        for q in data["questions"]:
            if normalize(q.get("text", "")) == key:
                q["asked_count"] = int(q.get("asked_count") or 1) + 1
                q["last_asked"] = now
                _write(data)
                return q
        entry = {
            "ts": _unique_ts({int(q.get("ts") or 0) for q in data["questions"]}),
            "text": text,
            "category": str(category or "")[:64],
            "status": "open",
            "answer": "",
            "answered_at": 0,
            "asked_count": 1,
            "last_asked": now,
        }
        data["questions"].append(entry)
        _retain(data)
        _write(data)
    return entry


def answer_question(text: str, answer: str) -> dict | None:
    """Mark a question answered (matched by normalized text; created if it
    was never recorded). The answer itself is durable knowledge — callers
    should also add_fact("Q … → A …") so it lands in the facts list."""
    answer = str(answer or "").strip()[:MAX_ANSWER_CHARS]
    if not answer:
        return None
    key = normalize(text)
    if not key:
        return None
    now = int(time.time())
    with _locked():
        data = _load()
        for q in data["questions"]:
            if normalize(q.get("text", "")) == key:
                q["status"] = "answered"
                q["answer"] = answer
                q["answered_at"] = now
                _write(data)
                return q
        entry = {
            "ts": _unique_ts({int(q.get("ts") or 0) for q in data["questions"]}),
            "text": str(text).strip()[:MAX_TEXT_CHARS],
            "category": "",
            "status": "answered",
            "answer": answer,
            "answered_at": now,
            "asked_count": 1,
            "last_asked": now,
        }
        data["questions"].append(entry)
        _retain(data)
        _write(data)
    return entry


def dismiss_question(ts: int) -> bool:
    """Retire a question without answering — it will never be re-asked."""
    with _locked():
        data = _load()
        for q in data["questions"]:
            if int(q.get("ts") or 0) == ts:
                q["status"] = "dismissed"
                _write(data)
                return True
    return False


def remove_question(ts: int) -> bool:
    """Forget a question entirely (it becomes askable again)."""
    with _locked():
        data = _load()
        kept = [q for q in data["questions"] if int(q.get("ts") or 0) != ts]
        if len(kept) == len(data["questions"]):
            return False
        data["questions"] = kept
        _write(data)
    return True


# ---------------------------------------------------------------------------
# Prompt injection
# ---------------------------------------------------------------------------

def prompt_block() -> str:
    """The only part of this store worth putting in a prompt: dead ends.

    Facts are NOT rendered here. The memory document is the single source
    of what this home is, and it is injected separately — duplicating it
    out of this ledger was how the same fact ended up stated two ways in
    one prompt. Likewise the ask-history: re-asking is prevented in code
    by ``is_known_question``, not by pasting every question ever asked
    into the context.

    What survives is the rejected list, because "you were on the wrong
    track here" is information the model cannot derive on its own. It is
    capped hard — an unbounded dead-ends section is exactly the runaway
    this redesign removed.

    **And that list is the union of two stores, because a rejection is
    written in two places and only one route wrote both.** Turning a guess
    down is bookkept as a dismissed `question` here *and* as a rejected
    entry in `hypotheses.jsonl`, and only the panel's own route writes the
    pair: `brain memory reject` on the CLI and `brain-learn.sh`'s fallback
    path write the hypothesis queue and nothing else. So a correction given
    while the panel was down — which is exactly when somebody reaches for
    the CLI — reached the queue, reached the consolidator, and never
    reached a single card prompt, for ever. The fix is one derivation
    rather than a second writer: there is one reader, it reads both, and it
    therefore cannot miss either. Deduped on the CLAIM (a hypothesis line
    carries the homeowner's reason after ``DEAD_END_SEP``, which is the
    same rejection said at more length, not a second one).
    """
    rows = [(q["last_asked"], q["text"])
            for q in list_questions("dismissed")[-PROMPT_DEAD_ENDS:]]
    try:
        rows += [(e["settled_at"] or e["ts"], hypotheses.dead_end_line(e))
                 for e in hypotheses.list_all("rejected")]
    except OSError:
        # An unreadable queue is a thinner prompt, never a card that failed
        # to generate: this is the half that has another half.
        pass

    # Newest first over both halves, and cut to the cap only after they are
    # merged: twenty dismissed questions used to fill it before the queue,
    # the half with the reasons, was read at all.
    at: dict[str, int] = {}
    kept: list[str] = []
    for _when, line in sorted(rows, key=lambda r: -r[0]):
        key = normalize(line.split(hypotheses.DEAD_END_SEP, 1)[0])
        if not key:
            continue
        if key in at:
            # The same claim from both stores. The hypothesis half may carry
            # the homeowner's own reason, and the reason is the part that
            # generalises — "no" retires one claim, the sentence explaining
            # it rules out everything built on the same mistake — so the
            # line that has one replaces the line that does not.
            if (hypotheses.DEAD_END_SEP in line
                    and hypotheses.DEAD_END_SEP not in kept[at[key]]):
                kept[at[key]] = line
            continue
        at[key] = len(kept)
        kept.append(line)
    kept = kept[:PROMPT_DEAD_ENDS]
    if not kept:
        return ""

    parts = ["LINES OF INQUIRY THE HOMEOWNER REJECTED — you were on the wrong "
             "track. Don't revisit these or build analysis around them:"]
    parts += [f"- {line}" for line in kept]
    block = "\n".join(parts)
    if len(block) > PROMPT_MAX_CHARS:
        block = block[:PROMPT_MAX_CHARS].rsplit("\n", 1)[0]
    return block
