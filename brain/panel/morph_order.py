"""Both orders of a Morph suggestion that only reorders things.

Morph sends them beside the question (`{"now": [...], "after": [...],
"moved": [...],
"moved_from": [...]}`, the last two places in `after` and `now`, `orders.py` in its service), and the card draws every item
of both. One that cannot be drawn whole is none at all: a list with an end
missing is what nobody could compare.
"""
from __future__ import annotations

NAME_MAX = 80
ITEMS_MAX = 60


def clean(value) -> dict | None:
    if not isinstance(value, dict):
        return None
    now, after = ([" ".join(x.split()) for x in rows if isinstance(x, str)]
                  if isinstance(rows := value.get(k), list) else [] for k in ("now", "after"))
    if (not 2 <= len(now) <= ITEMS_MAX or sorted(now) != sorted(after)
            or any(not x or len(x) > NAME_MAX for x in now)):
        return None
    return {"now": now, "after": after,
            **{k: [i for i in value[k] if type(i) is int and 0 <= i < len(now)]
               if isinstance(value.get(k), list) else [] for k in ("moved", "moved_from")}}


__all__ = ["clean", "ITEMS_MAX", "NAME_MAX"]
