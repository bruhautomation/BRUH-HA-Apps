"""What the household has closed, held against text brAIn is about to keep.

A check asks `House.should_report` before it files, and a card's own
findings are read against `findings_store.turned_down`. A sentence in a
card, the brief, the weekly note or a conversation's note had only the
prompt's word for it. This is the one reader for those: every live answer
that closes something (`Closed`), which sentences name such a thing
(`touching`), and whether one says the closed report again (`restates`).
`areas/closed_text.py` asks one short run which sentences raise a closed
matter and does the leaving out.

Closed is: a rule a Wrong or Stop watching wrote (a `*`, broken or retired
rule closes the whole thing, any other the one report), an answer in
History > Ignored, a row put off or muted until it changes, and what a muted
rule held back lately. Each ends where it always ended: nothing is stored
here, so Restore, a date or the hold's own end opens it again at once.

Never closed for a sentence: a lock, a leak, smoke or gas sensor, anything
protected, and whatever keeps food or water (`floored`).
"""
from __future__ import annotations

import html as htmllib
import re

import corrections
import decision_trail
import facts_store
import findings_store
import mutes
import numfmt
import textclip
from checks._util import SET_ASIDE_RULES

WHOLE = frozenset({"*", *SET_ASIDE_RULES})
MIN_WORDS = 3


def _matter(report, *, entities=(), area="", check="", said="", ends="",
            whole=False) -> dict:
    return {"report": " ".join(str(report or "").split()),
            "entities": [str(e) for e in entities if e], "area": area,
            "check": check, "said": " ".join(str(said or "").split()),
            "ends": ends, "whole": whole}


def _outside(row: dict, eid: str, reading) -> bool:
    """Whether the thing reads outside the range the answer explained: the
    rule does not stand then (`House._explains_now`)."""
    explained = row.get("explained")
    if not isinstance(explained, (list, tuple)) or len(explained) != 2:
        return False
    try:
        low, high, value = (float(v) for v in (*explained, reading(eid)))
    except (TypeError, ValueError):
        return False
    return not low <= value <= high


def _from_rules(now: float, reading) -> list[dict]:
    out = []
    for row in facts_store.export_rows():
        predicate = str(row.get("predicate") or "")
        if not predicate.startswith(facts_store.EXCEPTION_PREFIX) \
                or facts_store._expired(row, now):  # noqa: SLF001 — the store's own rule
            continue
        check = predicate[len(facts_store.EXCEPTION_PREFIX):].strip()
        whole = check in WHOLE
        if not whole and not row.get("about"):
            continue
        subjects = row.get("subjects") or [row.get("subject") or ""]
        kinds = {s: facts_store.subject_kind(str(s)) for s in subjects}
        entities = [s for s in subjects if kinds[s] == "entity" and "." in s]
        if any(_outside(row, eid, reading) for eid in entities):
            continue
        area = next((str(s).split(":", 1)[1] for s in subjects
                     if kinds[s] == "area"), "")
        if not entities and not area and "check" not in kinds.values():
            continue
        out.append(_matter(
            row.get("about"), entities=entities, area=area, check=check,
            said=row.get("text"), whole=whole and bool(entities),
            ends=f"after {row['expires']}" if row.get("expires")
            else "when they open it again"))
    return out


def _from_findings(now: float) -> list[dict]:
    out = [_matter(e.get("text"), entities=[e.get("entity_id")],
                   check=str(e.get("source") or ""), said=e.get("note"),
                   ends="when they open it again")
           for e in findings_store.settled_listing()
           if e.get("kind") == "ignored" and e.get("entity_id")]
    for row in findings_store.list_all("snoozed"):
        hold = row.get("hold") or {}
        out.append(_matter(
            row.get("text"), entities=[row.get("entity_id"),
                                       *(row.get("items") or [])],
            check=str(row.get("source") or ""), said=hold.get("said"),
            ends="when something about it changes" if hold
            else f"on {numfmt.day(row.get('snoozed_until'), now=now)}"))
    return [m for m in out if m["entities"] and m["report"]]


def _from_mutes(now: float, muted) -> list[dict]:
    muted = set(muted or ())
    if not muted:
        return []
    rows, _readable = decision_trail.read()
    return [_matter(r.get("text"),
                    entities=r.get("entities") or [r.get("subject")],
                    check=str(r.get("check") or ""),
                    said="you asked brAIn to stop raising these",
                    ends="when they open it again")
            for r in rows if r.get("kind") == "mute" and r.get("text")
            and {str(r.get("check") or ""), f"check:{r.get('check')}"} & muted
            and now - float(r.get("last_seen") or r.get("ts") or 0)
            <= mutes.STILL_HOLDING_S and (r.get("entities") or r.get("subject"))]


class Closed:
    """Everything closed now, and what a sentence says about it.

    ``names`` is the last checks pass's (`common._NAMES`), ``named_in`` the
    panel's reader of the entities a sentence names. A store that cannot be
    read closes nothing."""

    def __init__(self, now: float, *, names: dict, named_in,
                 entity_areas: dict | None = None, muted=(), protected=(),
                 reading=lambda eid: None):
        self.names, self.named_in = names, named_in
        self.areas, self.protected = entity_areas or {}, protected
        self._devices: dict[str, list[str]] = {}
        for eid, row in names.items():
            if row.get("device"):
                self._devices.setdefault(str(row["device"]), []).append(eid)
        self.matters: list[dict] = []
        seen = set()
        for load in (lambda: _from_rules(now, reading),
                     lambda: _from_findings(now),
                     lambda: _from_mutes(now, muted)):
            try:
                found = load()
            except Exception:  # noqa: BLE001 — "could not read" leaves the text be
                continue
            for m in found:
                key = (findings_store.normalize(m["report"]),
                       tuple(sorted(m["entities"])), m["area"], m["whole"])
                if key not in seen and self._closable(m):
                    seen.add(key)
                    self.matters.append(m)
        self.matters.sort(key=lambda m: not m["whole"])
        self._reopened()

    def _reopened(self) -> None:
        """Out with whatever is on the list again: brAIn raised it past the
        answer (it got worse, it is news), and one text may say so."""
        try:
            live = findings_store.list_all("live")
        except Exception:  # noqa: BLE001 — nothing to compare with
            return
        self.matters = [m for m in self.matters if not any(
            m["entities"] and row.get("entity_id") in m["things"]
            and self.restates(f"{row.get('text')} {row.get('claim') or ''}", m)
            for row in live)]

    def _family(self, eid: str) -> list[str]:
        """This entity and every other of its device."""
        device = str((self.names.get(eid) or {}).get("device") or "")
        return self._devices.get(device) or [eid]

    def _said_names(self, eids) -> set[str]:
        return {" ".join(str((self.names.get(e) or {}).get(k) or "").split()
                         ).lower()
                for e in eids for k in ("name", "device_name")} - {""}

    def floored(self, eid: str, check: str = "") -> bool:
        """Whether what brAIn says about this thing is never left out."""
        family = [(e, self.names.get(e) or {}) for e in self._family(eid)]
        row = self.names.get(eid) or {}
        if corrections.never_covered(
                eid, check, device_class=str(row.get("class") or ""),
                device_classes={str(r.get("class") or "") for _e, r in family},
                protected=self.protected):
            return True
        return any(corrections.food_floor(
            e, device_class=str(r.get("class") or ""),
            name=f"{r.get('name') or ''} {r.get('device_name') or ''}")
            for e, r in family)

    def _closable(self, m: dict) -> bool:
        check = m["check"].removeprefix("check:")
        if not m["entities"]:
            return check not in corrections.NEVER_CHECKS
        m["entities"] = [e for e in m["entities"]
                         if not self.floored(e, check)]
        m["things"] = {f for e in m["entities"] for f in self._family(e)}
        m["names"] = self._said_names(m["entities"])
        return bool(m["entities"])

    def _named(self, m: dict, sentence: str, named: set[str]) -> bool:
        """Whether a sentence names a matter's own thing: an entity of its
        device, or the device by a name of two words or more."""
        low = " ".join(sentence.lower().split())
        return bool(named & m["things"]) or any(
            len(n.split()) > 1 and re.search(
                rf"(?<!\w){re.escape(n)}(?!\w)", low) for n in m["names"])

    def restates(self, sentence: str, m: dict, named=()) -> bool:
        """Whether a sentence about the thing carries the closed report
        again: half of what that report says beyond the thing's own name
        and figures (`findings_store.turned_down`'s share). A whole thing
        closed is raised by being named."""
        if m["whole"]:
            return True
        words = findings_store._settled_words  # noqa: SLF001 — one word reader
        own = set()
        for name in m.get("names") or self._said_names(named):
            own |= words(name)
        theirs = {w for w in words(m["report"]) - own if not w.isdigit()}
        both = theirs & words(sentence)
        return bool(theirs) and (len(both) / len(theirs)
                                 >= findings_store.TURNED_DOWN_SHARE)

    def touching(self, sentence: str) -> list[dict]:
        """The closed matters about something ``sentence`` names, or none
        when it also names a thing whose news is never left out. A rule for
        a room or for the whole house names no thing of its own, so it
        touches a sentence only where the sentence restates its report."""
        named = set(self.named_in(sentence))
        out = [m for m in self.matters
               if (self._named(m, sentence, named) if m["entities"] else
                   any((not m["area"] or self.areas.get(e) == m["area"])
                       and self.restates(sentence, m, [e]) for e in named))]
        if out and any(self.floored(e) for e in named):
            return []
        return out

    def honest(self, rewrite: str, sentence: str) -> str:
        """A rewrite that may stand: no longer than the sentence, no figure
        or thing the sentence did not have, nothing closed in it. Else ""."""
        said = " ".join(str(rewrite or "").split())
        figures = re.compile(r"\d+(?:[.,:]\d+)*")
        if (not said or len(said) > len(sentence) + 20
                or set(figures.findall(said)) - set(figures.findall(sentence))
                or set(self.named_in(said)) - set(self.named_in(sentence))
                or any(self.restates(said, m) for m in self.touching(said))):
            return ""
        return said


# ---------------------------------------------------------------------------
# The sentences of a text, and the text without some of them
# ---------------------------------------------------------------------------

_LEAD_RE = re.compile(r"\s*(?:(?:[-*+]|\d+[.)]|#{1,6}|>)\s+)*")
_HEADING_RE = re.compile(r"#{1,6}\s")
_INLINE = "a|abbr|b|code|em|i|mark|small|span|strong|sub|sup|time|u"
_BLOCK_RE = re.compile(
    r"(<script\b.*?</script\s*>|<style\b.*?</style\s*>|<!--.*?-->"
    rf"|<(?!/?(?:{_INLINE})\b)[^>]*>)", re.S | re.I)


def sentences(text: str) -> list[tuple[int, int, int]]:
    """``[(start, end, paragraph)]`` of each sentence, less a list or
    heading mark in front of it. A fenced block is no prose. Where a sentence
    ends is `textclip.sentence_ends`' to say: half of one is read, and may be
    left out, as if it stood alone."""
    out, at, fenced = [], 0, False
    for n, line in enumerate(text.split("\n")):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced:
            start = _LEAD_RE.match(line).end()
            for _end, after in textclip.sentence_ends(line, start):
                out.append((at + start, at + after, n))
                start = after
            if line[start:].strip():
                out.append((at + start, at + len(line), n))
        at += len(line) + 1
    return out


def without(text: str, changes: dict[tuple[int, int], str]) -> str:
    """``text`` with each ``(start, end)`` said as its new words, or gone
    for "". A line left with nothing but its mark goes with it, and so does
    a heading left with nothing under it."""
    out = text
    for (a, z), new in sorted(changes.items(), reverse=True):
        gap = out[a:z][len(out[a:z].rstrip()):]
        out = out[:a] + (new.strip() + gap if new.strip() else "") + out[z:]
    # A change stays on its own line, so the lines still pair up.
    before, lines = text.split("\n"), []
    for was, now in zip(before, out.split("\n")):
        if now != was:
            now = now.rstrip()
            if not _LEAD_RE.sub("", now + " ", count=1).strip():
                now = None
        lines.append(now)
    for i in range(len(before) - 1, -1, -1):
        if lines[i] is None or not _HEADING_RE.match(before[i]):
            continue
        depth = len(before[i]) - len(before[i].lstrip("#"))
        end = next((j for j in range(i + 1, len(before))
                    if _HEADING_RE.match(before[j])
                    and len(before[j]) - len(before[j].lstrip("#")) <= depth),
                   len(before))
        if any(line.strip() for line in before[i + 1:end]) and not any(
                line and line.strip() for line in lines[i + 1:end]):
            lines[i] = None
    return re.sub(r"\n{3,}", "\n\n", "\n".join(
        line for line in lines if line is not None)).strip("\n")


def prose(markup: str) -> tuple[list[str], list[tuple[int, str]]]:
    """A card's markup in its pieces, and which pieces are prose: ``(piece,
    its words)``. Script, style and tags are left alone."""
    pieces = _BLOCK_RE.split(markup or "")
    out = []
    for i in range(0, len(pieces), 2):
        words = " ".join(htmllib.unescape(
            re.sub(r"<[^>]*>", "", pieces[i])).split())
        if len(words.split()) >= MIN_WORDS:
            out.append((i, words))
    return pieces, out


__all__ = ["Closed", "prose", "sentences", "without"]
