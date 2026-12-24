"""What the loop has to see last before it calls it a fault.

Home Assistant answers nothing while it restarts, and a sign-in check gets
no answer while the network is down. brAIn asks again about each by itself,
so one such refusal is a moment and not a fault, and an issue about it is
one nobody can fix. `reports.faults` marks those rows ``passing``; a sweep
only remembers one here, in the queue's own file, and it goes on to be filed
once a LATER look, `LASTS_S` after the first, was refused as well. Reading
one look again every hour is not a later look: a row says when it was true
(``seen_at``). What a sweep no longer shows is over and forgotten.

⚙ › Diagnostics and a problem report show the row at once, as before.
"""
from __future__ import annotations

from . import upstream

# Longer than Home Assistant takes to come back, and than the gap between the
# checks pass after an update and the second one made for it.
LASTS_S = 30 * 60


def lasting(data: dict, stream: str, rows: list[dict], now: float) -> list[dict]:
    """``rows`` without the passing ones that have not lasted. One that has
    carries ``held``: what its report starts from, so the looks it was held
    back for are counted and dated. Keeps its memory in ``data``."""
    every = data["passing"] if isinstance(data.get("passing"), dict) else {}
    before = every.get(stream) or {}
    held: dict[str, dict] = {}
    for row in rows:
        if not row.get("passing"):
            continue
        fp, at = upstream.row_key(stream, row), upstream._seen_at(row, now)
        rec = held.get(fp) or dict(before.get(fp) or {})
        if at > float(rec.get("last") or 0):
            rec.update(last=at, times=int(rec.get("times") or 0) + 1)
        rec["first"] = min(float(rec.get("first") or at), float(row.get("since") or at), at)
        held[fp] = rec
    out = []
    for row in rows:
        rec = held.get(upstream.row_key(stream, row)) if row.get("passing") else None
        if rec is None:
            out.append(row)
        elif rec["last"] - rec["first"] >= LASTS_S:
            out.append({**row, "held": {
                "first_seen": rec["first"], "seen": rec["times"] - 1,
                "days": [upstream._day(rec["first"])]}})
    every = {name: rec for name, rec in {**every, stream: held}.items() if rec}
    data.pop("passing", None)
    if every:
        data["passing"] = every
    return out
