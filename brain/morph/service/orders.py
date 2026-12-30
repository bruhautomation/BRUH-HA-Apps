"""A suggestion that puts things in another order, as a person can judge it.

Two sentences each naming a dozen things ("Now: … After: …") had to be cut to
fit, and two cut lists cannot be compared. So the pass names the things in
their new order by id (`moves` for sections, `order` for anything a card, a
group or a section lists), the present order is read off the dashboard, and
the question says in one sentence what moves and why. Both orders ride beside
it whole (``{"now": [...], "after": [...]}``), and the page and brAIn's card
draw them as a preview.
"""
from __future__ import annotations

import bisect
import re

NAME_MAX = 80
SAID_MAX = 4    # past this many the sentence counts them, and the preview says which
ITEMS_MAX = 60  # more than this is no preview; brAIn's panel holds to it too (morph_order.py)


def entry_id(entry) -> str:
    if isinstance(entry, dict):
        entry = entry.get("id") or entry.get("entity") or entry.get("entity_id")
    return entry if isinstance(entry, str) else ""


def _ids(value) -> list[str]:
    return [x for x in value if isinstance(x, str) and x] if isinstance(value, list) else []


def _listed(node, want: list[str], own: dict | None = None):
    """The one list in ``node`` that holds exactly these ids, and the
    `options.names` of the card it is in."""
    if isinstance(node, dict):
        options = node.get("options")
        if isinstance(options, dict) and isinstance(options.get("names"), dict):
            own = options["names"]
        for value in node.values():
            found = _listed(value, want, own)
            if found:
                return found
    elif isinstance(node, list):
        if sorted(map(entry_id, node)) == sorted(want):
            return node, own or {}
        for value in node:
            found = _listed(value, want, own)
            if found:
                return found
    return None


def _named(entry, own: dict, names: dict) -> str:
    eid = entry_id(entry)
    said = own.get(eid)
    if not said and isinstance(entry, dict):
        said = (entry.get("name") or entry.get("title") or entry.get("label")
                or names.get(entry.get("entity") or ""))
        if not said and entry.get("entities"):
            said = names.get(_ids(entry["entities"])[0] if _ids(entry["entities"]) else "")
    said = said or names.get(eid) or eid.split(".")[-1].replace("_", " ").capitalize()
    return " ".join(str(said).split())[:NAME_MAX]


def _short(words: list[str]) -> list[str]:
    """Without the prefix every one of them has ("Den - Bright", "Den - Dim"),
    as the scenes card says them."""
    parts = [re.match(r"(.+?)\s+[-–]\s+(.+)$", w) for w in words]
    if all(parts) and len({m.group(1).lower() for m in parts}) == 1:
        return [m.group(2) for m in parts]
    return words


def called(rows, own: dict, names: dict) -> list[str]:
    """What the page calls each entry of a list."""
    return _short([_named(x, own, names) for x in rows if entry_id(x)])


def bare(words: list[str], title: str) -> list[str]:
    """Each without the room's name in front, as the page says it there."""
    cut = re.compile(rf"{re.escape(title)}[\s\-–—:|/·,]+(?=\S)", re.I)
    return [cut.sub("", w, count=1) if title and cut.match(w) else w for w in words]


def _sections(moves: list[str], dash: dict) -> tuple[list, list]:
    """The sections of each floor the move touches, now and after: the ones it
    names take their own places in the order it gives them."""
    floors = [f.get("sections") or [] for f in dash.get("floors") or []]
    floors = [f for f in floors if any(s.get("id") in moves for s in f)]
    now = [s for f in floors for s in f]
    by = {s.get("id"): s for s in now}
    order = [m for m in dict.fromkeys(moves) if m in by]
    if len(order) < 2:
        return [], []
    queue = iter(order)
    return now, [by[next(queue)] if s.get("id") in order else s for s in now]


def read(row: dict, dash: dict, names: dict | None = None) -> dict | None:
    """Both orders of what ``row`` puts in another one, every item by the name
    the page gives it, or None when it reorders nothing that can be read."""
    names = names or {}
    want = _ids(row.get("order"))
    own: dict = {}
    if len(want) > 1 and len(set(want)) == len(want):
        cid, sid = str(row.get("card") or ""), str(row.get("section") or "")
        secs = [s for f in dash.get("floors") or [] for s in f.get("sections") or []]
        cards = [c for s in secs for g in s.get("groups") or [] for c in g.get("cards") or []]
        # Only where the row says it is: two cards may list the same things.
        places = [x for x in (cards if cid else secs) if x.get("id") == (cid or sid)]
        found = _listed(places, want)
        if not found:
            return None
        now, own = found
        by = {entry_id(x): x for x in now}
        after = [by[w] for w in want]
    elif row.get("action") == "move":
        now, after = _sections(_ids(row.get("moves")), dash)
    else:
        return None
    if len(now) < 2 or len(now) > ITEMS_MAX or list(map(entry_id, now)) == list(map(entry_id, after)):
        return None
    words = dict(zip(map(entry_id, now), _short([_named(x, own, names) for x in now]), strict=True))
    was, new = [entry_id(x) for x in now], [entry_id(x) for x in after]
    picked = moved(was, new)
    return {"now": [words[x] for x in was], "after": [words[x] for x in new],
            "now_items": now, "after_items": after,  # for `reasons` alone
            "moved": picked, "moved_from": sorted(was.index(new[i]) for i in picked),
            "moved_to": [i - was.index(new[i]) for i in picked]}  # places down, for `said` alone


def only(row: dict, order: dict | None) -> bool:
    """Whether ``row`` is known to be nothing but ``order``: a move of
    sections, or a change whose before and after are the two lists. Anything
    else may do more, so its own words are what a Yes is asked with."""
    if not order:
        return False
    before, after = str(row.get("before") or ""), str(row.get("after") or "")
    if row.get("action") == "move":
        return not (row.get("order") or before or after)
    for said in (list, _tails):  # whole, or as the page says them in their room
        was, new = _unlisted(before, said(order["now"])), _unlisted(after, said(order["after"]))
        if was != before and new != after and _plain(was) == _plain(new):
            return True
    return False


def _tails(names: list[str]) -> list[str]:
    """Without the words every one of them starts with ("Den Bright", "Den Off")."""
    words = [n.split() for n in names]
    while all(len(w) > 1 for w in words) and len({w[0].casefold() for w in words}) == 1:
        words = [w[1:] for w in words]
    return [" ".join(w) for w in words]


def moved(now: list[str], after: list[str]) -> list[int]:
    """Where in ``after`` the fewest things stand that were picked up and put
    down: all but the longest run that kept its order."""
    at = {x: i for i, x in enumerate(now)}
    tails: list[int] = []
    ends: list[int] = []
    before: dict[int, int] = {}
    for i, x in enumerate(after):
        k = bisect.bisect_left(tails, at[x])
        tails[k:k + 1] = [at[x]]
        ends[k:k + 1] = [i]
        before[i] = ends[k - 1] if k else -1
    kept, i = set(), ends[-1]
    while i >= 0:
        kept.add(i)
        i = before[i]
    return [i for i in range(len(after)) if i not in kept]


def _and(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _where(order: dict, k: int) -> str:
    """Where the ``k``-th moved thing goes, told without naming another one,
    or "" when its place has the same number as before."""
    at, by = order["moved"][k], order["moved_to"][k]
    ups = {i for i, n in zip(order["moved"], order["moved_to"], strict=True) if n < 0}
    downs = set(order["moved"]) - ups
    if not by:
        return ""
    # The run that goes there fills it, or it is told by how far it goes.
    if ups.issuperset(range(at + 1)):
        return "to the start"
    if downs.issuperset(range(at, len(order["after"]))):
        return "to the end"
    return f"{'up' if by < 0 else 'down'} {abs(by)} place{'s' if abs(by) > 1 else ''}"


def said(order: dict) -> str:
    """What moves and where to, in half a sentence that names nothing that
    stays where it is: "Moves Evening up 3 places and Movie to the end"."""
    after, picked = order["after"], order["moved"]
    groups: dict[str, list[str]] = {}
    for k, i in enumerate(picked):
        groups.setdefault(_where(order, k), []).append(after[i])
    # A name two things have does not say which of them moves.
    long = len(picked) > SAID_MAX or sum(len(after[i]) for i in picked) > 100
    if long or "" in groups or any(after.count(after[i]) > 1 for i in picked):
        return f"Moves {len(picked)} of the {len(after)} to another place"
    return "Moves " + _and([f"{_and(names)} {where}" for where, names in groups.items()])


def _plain(text) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", str(text or "").lower()).split())


def names_kept(order: dict, text) -> bool:
    """Whether ``text`` names something in the list that stays where it is."""
    picked = set(order["moved"])
    moves = {_plain(order["after"][i]) for i in picked}
    stays = {_plain(n) for i, n in enumerate(order["after"]) if i not in picked}
    left = f" {_plain(text)} "
    # The longest name first, so "Evening Bright" is not read as "Evening".
    for name in sorted(filter(None, stays | moves), key=len, reverse=True):
        left, found = re.subn(rf" {re.escape(name.removesuffix('s'))}s?(?= )", " |", left)
        if found and name in stays:
            return True
    return False


def _unlisted(text: str, names: list[str]) -> str:
    """``text`` without the list of every one of ``names`` in turn."""
    gap = r"[\s,;:>→–-]+(?:and\s+|then\s+)?"
    each = [r"(?:[^,;:]{1,40}\s[-–]\s)?" + re.escape(n) for n in names]  # `_short` took a prefix off
    return re.sub(rf"(?<!\w){gap.join(each)}(?!\w)", " ", text, flags=re.I)


__all__ = ["ITEMS_MAX", "NAME_MAX", "bare", "called", "entry_id", "moved", "names_kept", "only", "read", "said"]
