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


def _id(entry) -> str:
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
        if sorted(map(_id, node)) == sorted(want):
            return node, own or {}
        for value in node:
            found = _listed(value, want, own)
            if found:
                return found
    return None


def _named(entry, own: dict, names: dict) -> str:
    eid = _id(entry)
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
        places = ([c for c in cards if cid and c.get("id") == cid]
                  + [s for s in secs if sid and s.get("id") == sid]) or secs
        found = _listed(places, want)
        if not found:
            return None
        now, own = found
        by = {_id(x): x for x in now}
        after = [by[w] for w in want]
    elif row.get("action") == "move":
        now, after = _sections(_ids(row.get("moves")), dash)
    else:
        return None
    if len(now) < 2 or len(now) > ITEMS_MAX or list(map(_id, now)) == list(map(_id, after)):
        return None
    words = dict(zip(map(_id, now), _short([_named(x, own, names) for x in now]), strict=True))
    was, new = [_id(x) for x in now], [_id(x) for x in after]
    picked = moved(was, new)
    return {"now": [words[x] for x in was], "after": [words[x] for x in new],
            "moved": picked, "moved_from": sorted(was.index(new[i]) for i in picked)}


def unread(row: dict, dash: dict) -> bool:
    """Whether ``row`` gives an order for something the dashboard does not list
    that way, so it can only be asked in words. One that names the order there
    is already changes nothing and is not one."""
    want = _ids(row.get("order"))
    places = [s for f in dash.get("floors") or [] for s in f.get("sections") or []]
    found = _listed(places, want) if want else None
    return bool(want) and not (found and list(map(_id, found[0])) == want)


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


def said(order: dict) -> str:
    """What moves, in half a sentence: "Puts Evening after Evening Bright and
    Movie after Movie Pause"."""
    after, runs = order["after"], []
    for i in order["moved"]:
        if runs and runs[-1][-1] == i - 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    # A name two things have says neither which moves nor where to.
    named = {after[i] for run in runs for i in [*run, max(run[0] - 1, 0)]}
    if len(order["moved"]) > SAID_MAX or any(after.count(n) > 1 for n in named):
        return f"Puts {len(order['moved'])} of the {len(after)} in another place"
    return "Puts " + _and([
        f"{_and([after[i] for i in run])} " + (f"after {after[run[0] - 1]}" if run[0] else "first")
        for run in runs])


__all__ = ["ITEMS_MAX", "NAME_MAX", "moved", "read", "said", "unread"]
