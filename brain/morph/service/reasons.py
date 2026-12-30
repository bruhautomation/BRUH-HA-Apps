"""Why a new order is worth a Yes, from the two orders themselves.

A suggestion that only puts things in another order may give as its reason
one of two things, and both are checked here, never taken from the pass: a
design rule that says where things go, when the new order follows it better
than the present one; or that the household's other rooms already have the
thing in that place. Without either there is no reason to give, and the
suggestion is not made.
"""
from __future__ import annotations

import orders

# AGENTS.md's design rules that say where things go, by number, with the words
# of each that do. No other rule asks for an order.
PLACES = {5: "scenes sit above a room's lights",
          6: "fans and blinds sit after a room's lights",
          7: "things of one kind go together"}
KINDS = {"scenes": "scene", "light_group": "light", "fan_group": "fan", "cover_group": "cover"}


def _kind(entry) -> str:
    if isinstance(entry, dict):
        kind = str(entry.get("type") or "") or orders.entry_id(entry).partition(".")[0]
    else:
        kind = str(entry or "").partition(".")[0]
    return KINDS.get(kind, kind)


def _behind(kinds: list[str], first: str, then: tuple) -> int:
    """How many times one of ``then`` stands before a ``first``."""
    return sum(1 for i, k in enumerate(kinds) if k in then for later in kinds[i:] if later == first)


def _runs(kinds: list[str]) -> int:
    return sum(1 for i, k in enumerate(kinds) if i == 0 or k != kinds[i - 1])


def _follows(rule: int, now: list[str], after: list[str]) -> bool:
    """Whether the new order keeps design rule ``rule`` better than this one."""
    if rule == 5:
        return _behind(after, "scene", ("light",)) < _behind(now, "scene", ("light",))
    if rule == 6:
        return _behind(after, "light", ("fan", "cover")) < _behind(now, "light", ("fan", "cover"))
    return rule == 7 and all(now) and _runs(after) < _runs(now)


def rule(row: dict, order: dict) -> str:
    """The words of the rule ``row`` names, when it calls for this order."""
    try:
        n = int(row.get("rule"))
    except (TypeError, ValueError):
        return ""
    now, after = ([_kind(x) for x in order[k]] for k in ("now_items", "after_items"))
    return PLACES[n] if n in PLACES and _follows(n, now, after) else ""


def unread(row: dict, card: dict | None) -> bool:
    """A layout rule may be the reason of a change whose order nobody could
    read only when the rule says where a thing goes (a move), or when it is
    about more than the order: never that things of one kind go together, of a
    row of scenes, which holds nothing else."""
    if str(row.get("action") or "") == "move":
        return row.get("rule") in (5, 6)
    return not (row.get("rule") == 7 and (card or {}).get("type") == "scenes")


def _alike(dash: dict, row: dict, names: dict) -> list[tuple[str, list[str]]]:
    """(room, names in order) of every other room's list of the same kind."""
    secs = [s for f in dash.get("floors") or [] for s in f.get("sections") or []]
    cid, sid = str(row.get("card") or ""), str(row.get("section") or "")
    kind = next((c.get("type") for s in secs for g in s.get("groups") or [] for c in g.get("cards") or []
                 if c.get("id") == cid), "") if cid else "scenes"
    out = []
    for s in secs:
        cards = [c for g in s.get("groups") or [] for c in g.get("cards") or []]
        if s.get("id") == sid or any(c.get("id") == cid for c in cards):
            continue
        lists = [(c.get("entities"), (c.get("options") or {}).get("names") or {}) for c in cards if c.get("type") == kind]
        if kind == "scenes":
            lists.append((s.get("scenes"), {}))
        title = str(s.get("title") or "")
        out += [(title, orders.bare(orders.called(rows, own, names), title)) for rows, own in lists if rows]
    return out


def _agreeing(rooms: list[tuple[str, bool]]) -> str:
    """The rooms that already have it so, in words, or "" when most do not."""
    yes = [title for title, ok in rooms if ok]
    if not yes or 2 * len(yes) <= len(rooms):
        return ""
    if len(rooms) == 1:
        return yes[0]
    return "your other rooms" if len(yes) == len(rooms) else "most of your other rooms"


def alike(row: dict, order: dict, dash: dict, names: dict) -> str:
    """What the household's other rooms already do that this order would do
    here too, or "". Where all that happens is one thing going to the start or
    the end, ``order`` is marked so: of two neighbours that change places,
    either could be said to move."""
    if row.get("action") == "move" and not row.get("order"):
        return ""  # sections: a floor's rooms are no other room's
    title = next((str(s.get("title") or "") for f in dash.get("floors") or [] for s in f.get("sections") or []
                  if s.get("id") == row.get("section") or any(
                      c.get("id") == row.get("card") for g in s.get("groups") or [] for c in g.get("cards") or [])), "")
    now, after = (orders.bare(order[k], title) for k in ("now", "after"))
    low = [x.casefold() for x in after]
    others = [(room, [x.casefold() for x in said]) for room, said in _alike(dash, row, names)]
    end = len(after) - 1
    for at, word in ((end, "last"), (0, "first")):
        thing = after[at]
        was = [x.casefold() for x in now].index(low[at])
        if low.count(low[at]) > 1 or was == at or now[:was] + now[was + 1:] != after[:at] + after[at + 1:]:
            continue
        where = _agreeing([(room, said[-1 if at else 0] == low[at]) for room, said in others
                           if low[at] in said and len(said) > 1])
        if where:
            order.update(moved=[at], moved_from=[was], moved_to=[at - was])
            return f"{thing} is {word} in {where}, so it is always in the same place"
    if len(set(low)) == len(low):
        same = []
        for room, said in others:
            shared = [x for x in said if x in low]
            if len(shared) > 1 and len(set(shared)) == len(shared):
                same.append((room, shared == [x for x in low if x in shared]))
        where = _agreeing(same)
        if where:
            return f"it is the order in {where}, so each is always in the same place"
    return ""


def of(row: dict, order: dict, dash: dict, names: dict) -> str:
    """The reason to show for this order, or "" when there is none."""
    return rule(row, order) or alike(row, order, dash, names or {})
