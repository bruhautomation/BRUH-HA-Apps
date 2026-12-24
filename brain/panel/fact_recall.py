"""Which facts answer a question, and in what order.

The ranking half of the facts store, over rows somebody else read. Three
things decide it, each read off the store itself and never a list of words:

* **how telling the shared words are.** A word most facts carry ("light")
  says little about which one is meant, and a word few carry ("boiler") says
  nearly all of it, so shared words are weighed by how rare they are here and
  one ordinary word in common is not an answer (`Question`);
* **what the document says now.** A fact memory.md carries, or has not
  judged yet, comes before one that left it for room (`archived`), and that
  before one the consolidator left out (`dropped`);
* **what replaced what.** A fact marked `superseded_by` comes after every
  other, and of two facts stating one claim, or the only two about what was
  asked, the newer comes first: until the consolidator has read a correction,
  its date is all that says so.

And when a fact was last told to somebody (`note_used`), which is what says
whether anybody has a use for it.

A leaf on purpose: `facts_store` imports it, and it imports no store.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import atomic_write
import memory_history

# A word is telling when at most this share of the facts carry it, or two of
# them: a fact and its correction are always two.
RARE_SHARE = 0.05
RARE_ROWS = 2
# How many ordinary words in common stand in for one telling one.
ORDINARY_WORDS = 2
# What a fact's standing in the document is worth against the words it
# shares: one that left still wins with clearly more of the question in it.
STANDING = {"archived": 0.75, "dropped": 0.5}
# How far down the ranking a newer statement of the same claim is looked for.
CLAIM_WINDOW = 40


def standing(row: dict) -> float:
    return STANDING.get(str(row.get("curation") or ""), 1.0)


def superseded(row: dict) -> bool:
    return bool(row.get("superseded_by"))


class Question:
    """One question's words, weighed against the facts it is asked of."""

    def __init__(self, terms, rows_words) -> None:
        self.terms = set(terms or ())
        held = [w & self.terms for w in rows_words] if self.terms else []
        count: dict[str, int] = {}
        for words in held:
            for word in words:
                count[word] = count.get(word, 0) + 1
        most = max(RARE_ROWS, int(len(held) * RARE_SHARE))
        self.telling = {w for w, n in count.items() if n <= most}
        # Half of a short question is enough of it.
        self.ordinary = min(ORDINARY_WORDS, (len(self.terms) + 1) // 2)
        self.weight = {w: math.log(1 + len(held) / n) for w, n in count.items()}
        self.total = sum(self.weight.values()) or 1.0

    def answered_by(self, words) -> bool:
        """One telling word in common, or two ordinary ones (one, for a
        question of a word or two)."""
        shared = self.terms & set(words)
        return bool(shared & self.telling) or (
            bool(shared) and len(shared) >= self.ordinary)

    def relevance(self, words) -> float:
        """How much of the question a fact carries, 0 to 1."""
        return round(sum(self.weight.get(w, 0.0)
                         for w in self.terms & set(words)) / self.total, 6)


def same_claim(a: dict, b: dict) -> bool:
    """Two facts about one thing in largely the same words: one says what the
    other said, perhaps with another value."""
    mine = set(a.get("subjects") or [a.get("subject") or "house"])
    theirs = set(b.get("subjects") or [b.get("subject") or "house"])
    return bool(mine & theirs) and memory_history.share(
        memory_history.tokens(a.get("text", "")),
        memory_history.tokens(b.get("text", ""))) >= memory_history.MATCH_SHARE


def _may_lead(lead: dict, newer: dict) -> bool:
    """Not one the document no longer has ahead of one it does. And not what
    brAIn found ahead of what the owner taught, unless the document has only
    that."""
    ahead = standing(newer) - standing(lead)
    return ahead > 0 or ahead == 0 and (
        memory_history.is_owner_source(newer.get("source"))
        or not memory_history.is_owner_source(lead.get("source")))


def newest_claim_first(rows: list[dict], want: int, terms) -> list[dict]:
    """The ranking, with a newer statement of a claim ahead of the older one
    it would have followed, and of the only two facts that open with a word of
    the question (``terms``) the newer first. Only the first ``want`` rows are
    looked at: what is past them is not handed to anybody."""
    rest, out = list(rows), []
    about: dict[str, list[dict]] = {}
    for row in rows:
        if not superseded(row) and (
                word := memory_history.opens_with(row.get("text", ""))) in terms:
            about.setdefault(word, []).append(row)
    pairs = {id(old): new for old, new in (
        sorted(two, key=lambda r: int(r.get("ts") or 0))
        for two in about.values() if len(two) == 2) if _may_lead(old, new)}
    while rest and len(out) < want:
        lead = rest[0]
        newer = [] if superseded(lead) else [
            r for r in rest[1:CLAIM_WINDOW]
            if int(r.get("ts") or 0) > int(lead.get("ts") or 0)
            and not superseded(r)
            and (same_claim(lead, r) or pairs.get(id(lead)) is r)]
        take = max(newer, key=lambda r: (int(r.get("ts") or 0),
                                         str(r.get("id") or ""))) if newer else lead
        out.append(take)
        rest = [r for r in rest if r is not take]
    return out + rest


# ---------------------------------------------------------------------------
# When a fact was last told to somebody
# ---------------------------------------------------------------------------
#
# A file of its own beside the store, never a field on the row: a stamp in
# `facts.json` would move that file with every run, and its change time is
# what the reconcile, the voice prompt and the Knowledge page read as "a fact
# changed".

A_DAY_S = 86400


def used(path: Path) -> dict[str, int]:
    """``{fact id: when a run or a conversation was last told it}``."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, int)} \
        if isinstance(data, dict) else {}


def note_used(path: Path, rows, now: float, most: int) -> None:
    """Stamp these facts as told to somebody, at most once a day each. The
    ``most`` newest stamps are kept. Best effort: one that would not write is
    a date Knowledge lacks, never a run's answer."""
    try:
        ids = {str(r.get("id") or "") for r in rows} - {""}
        held = used(path)
        due = {k for k in ids if now - held.get(k, 0) >= A_DAY_S}
        if not due:
            return
        with atomic_write.locked(path):
            held = {**used(path), **dict.fromkeys(due, int(now))}
            if len(held) > most:
                held = dict(sorted(held.items(), key=lambda kv: -kv[1])[:most])
            atomic_write.write_json(path, held)
    except Exception:  # noqa: BLE001 — a date on a page
        return
