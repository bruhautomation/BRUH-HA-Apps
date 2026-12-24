"""What part of the dashboard a household rule is about.

A line of LEARNED.md may name it in its mark, ``(you: s_hall)``: a floor, a
room or a card by its id, or a type of card. A line that names none is about
the whole page, which is what every line was before a mark could say more,
and nothing adds a place to a line somebody wrote. The place only sorts:
every request carries every rule (`tell.household_rules`), the ones about
what it changes first.

A person never sees an id: ⚙ › Dashboard shows the lines under a heading
per part, and a line typed under a heading is about that part.
"""
from __future__ import annotations

import re

from dashdiff import _cards

SOURCES = ("you", "tell", "learned")
_MARK = re.compile(r"^(.*?)\s*\((you|tell|learned)(?::\s*([^()]{1,80}?))?\)\s*$", re.S)
WHOLE = "The whole page"
GONE = "No longer on the page"


def split_mark(line: str) -> tuple[str, str, str]:
    """(text, who wrote it, the part of the page it names or "") of one line."""
    line = " ".join(str(line or "").split())
    m = _MARK.match(line)
    return (m.group(1).strip(), m.group(2), (m.group(3) or "").strip()) if m else (line, "you", "")


def row(text: str, source: str, about: str = "") -> dict:
    return {"text": text, "source": source, **({"about": about} if about else {})}


def marked(r: dict) -> str:
    """A rule as LEARNED.md has it, after its bullet."""
    return f"{r['text']} ({r['source']}{': ' + r['about'] if r.get('about') else ''})"


def _types(card: dict) -> set[str]:
    """What a card is, as a rule may name it: a card of Home Assistant's or
    of the house's own by the type it hosts, with or without ``custom:``."""
    inner = card.get("card")
    t = str((inner.get("type") if isinstance(inner, dict) else "") or card.get("type") or "")
    return {t, t.removeprefix("custom:")} - {""}


def _rooms(dash: dict):
    """(floor, room, [(card, its words)]) down the page."""
    words = _cards(dash)
    for fl in dash.get("floors") or []:
        for sec in fl.get("sections") or []:
            yield fl, sec, [(c, words[c.get("id")][0]) for g in sec.get("groups") or [] for c in g.get("cards") or []]


def near(target: dict, dash: dict, hosted: dict | None = None) -> set[str] | None:
    """Every name a rule may use for what a request is about: the card held,
    its type, its room and its floor; for a room or a floor, everything in it
    too. ``hosted`` is the card held on one of Home Assistant's dashboards.
    None when the request is about no one part of the page."""
    if isinstance(hosted, dict):
        kinds = _types(hosted)
        return {t.casefold() for t in kinds | {re.sub(r"^morph-(.+)-card$", r"\1", t) for t in kinds}} or None
    kind, tid = target.get("kind"), target.get("id")
    out: set = set()
    for fl, sec, cards in _rooms(dash):
        whole = bool(tid) and tid == {"section": sec.get("id"), "floor": fl.get("id")}.get(kind)
        held = [(c, w) for c, w in cards if whole or (kind == "card" and c.get("id") == tid)]
        if whole or held:
            out |= {fl.get("id"), fl.get("title"), sec.get("id"), sec.get("title")}
            for c, w in held:
                out |= {c.get("id"), w, *_types(c)}
    return {str(x).casefold() for x in out if x} or None


def _parts(dash: dict) -> list[tuple[str, str, str]]:
    """Every part of the page a rule can be about, down the page: (what a
    mark calls it, its own name, its heading, which no other part has)."""
    rows, floors, types = [], {}, {}
    for fl, sec, cards in _rooms(dash):
        floor, room = str(fl.get("title") or ""), str(sec.get("title") or "")
        floors[fl.get("id")] = floor
        rows.append((sec.get("id"), room, room, floor))
        for c, words in cards:
            rows.append((c.get("id"), words, f"{words} in {room}", floor))
            t = min(_types(c), key=len, default="")
            types[t] = f"Every {re.sub(r'[_-]+', ' ', t.removesuffix('-card'))} card"
    rows += [(fid, floor, floor, "the floor") for fid, floor in floors.items()]
    rows += [(t, t, words, t) for t, words in types.items() if t]
    out, taken = [], {WHOLE.casefold(), GONE.casefold()}
    for key, name, head, more in rows:
        for head in (head, f"{head} ({more})", f"{head} ({key})"):  # noqa: B020 — the first nothing else has
            if head.casefold() not in taken:
                break
        taken.add(head.casefold())
        out.append((str(key), name, head))
    return out


def resolve(name, dash: dict) -> str:
    """The part of the page ``name`` says, as a mark writes it: its id, the
    type of a card on the page, its heading, or a name only one part has.
    "" for anything else."""
    want = " ".join(str(name or "").split()).casefold().removeprefix("custom:")
    parts = _parts(dash) if want else []
    for said in (lambda p: p[0].casefold() == want, lambda p: p[2].casefold() == want,
                 lambda p: p[1].casefold() == want, lambda p: p[0].casefold()[2:] == want):
        hits = {p[0] for p in parts if said(p)}
        if len(hits) == 1:
            return hits.pop()
    return ""


# ------------------------------------------------ the list a person edits

def shown(rows: list[dict], dash: dict) -> list[str]:
    """The rules as ⚙ › Dashboard shows them, one per line: under a heading
    ("# Hall") per part of the page they are about, in the page's order, and
    the ones about the whole page last, where a line added at the end lands.
    No rule names a part: no headings."""
    if not any(r.get("about") for r in rows):
        return [marked(r) for r in rows]
    heads = {key: head for key, _, head in _parts(dash)}
    under: dict[str, list[str]] = {head: [] for head in [*heads.values(), GONE, WHOLE]}
    for r in rows:
        key = resolve(r.get("about"), dash)
        head = heads[key] if key else GONE if r.get("about") else WHOLE
        under[head].append(marked(r if head == GONE else row(r["text"], r["source"])))
    return [ln for head, lines in under.items() if lines for ln in (f"# {head}", *lines)]


def typed(lines, dash: dict, had: list[dict]) -> list[dict]:
    """The rules out of the list as a person saved it. A line is about the
    part its heading names, unless its own mark names one; under a heading
    that is no part of the page any more it keeps the part it had."""
    was = {r["text"].casefold(): r.get("about", "") for r in had}
    rows, about, known = [], "", True
    for line in lines:
        head = re.match(r"#+\s+(.*)$", str(line).strip())
        if head:
            words = head.group(1).strip()
            about = resolve(words, dash)
            known = bool(about) or words.casefold() == WHOLE.casefold()
            continue
        text, source, own = split_mark(line)
        if text:
            rows.append(row(text, source, resolve(own, dash) or own or (
                about if known else was.get(text.casefold(), ""))))
    return rows
