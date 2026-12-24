"""The check of this house's own cards that a change of Morph's card rules asks for.

AGENTS.md's rules for card code shape the next card brAIn writes. The files
already in /config/morph/cards and types were written under the rules of
their day, so when an update brings new ones the household is asked, as one
of `learning.py`'s suggestions, whether brAIn should check its cards.

What was last checked is kept beside the suggestions (``card_rules``), and
only a check that FINISHED moves it (`learning.settle_doing`): until then an
open suggestion takes in the rules of every further update.
"""
from __future__ import annotations

import re
import time

import learning

HEADING = "## Custom card code"
TITLE = "Check this house's own cards against Morph's card rules"
CASE_DETAIL = 600   # what brAIn keeps of a case's detail (`finding_requests.MORPH_DETAIL_MAX`)
# A bold sentence may wrap onto the bullet's next line: read on one line
# only, the group-summary rule (and any other that wraps) was no rule at
# all, so changing it never asked the house to recheck its cards.
_RULE_HEAD = re.compile(r"^- \*\*(.+?)\*\*", re.MULTILINE | re.DOTALL)


def rules_in(agents_text: str) -> list[str]:
    """The rules AGENTS.md sets for a house's own card code, one per bullet,
    by the bold sentence that starts it ("Every button and chip is a 40px
    target.")."""
    start = agents_text.find(HEADING)
    if start < 0:
        return []
    end = agents_text.find("\n## ", start + len(HEADING))
    body = agents_text[start:end if end > 0 else None]
    return [" ".join(m.group(1).split()) for m in _RULE_HEAD.finditer(body)]


def _why(new: list[str], never: bool = False, room: int = 0) -> str:
    """What a check of the house's cards rests on: each new rule in its own
    whole sentence. ``room`` is the length brAIn keeps of a case's detail:
    rules that do not fit whole are counted, never cut."""
    why = "Morph's rules for card code changed, and these cards were written before."
    if never:
        why += " Nothing has checked them against the rules since."
    if new:
        why += " The newest rules:" if never else " New since they were last checked:"
    left = 0
    for r in new:
        if room and len(why) + len(r) + 16 > room:
            left += 1
        else:
            why += " " + (r if r[-1] in ".!?" else r + ".")
    return why + (f" And {left} more." if left else "")


@learning._alone
def changed(rules: list[str], files: list[str], now: float | None = None) -> bool:
    """A Morph update changed the rules for card code, and this house has
    card files written before it. A rule only shapes the next card brAIn
    writes: the files already in /config/morph/cards went on breaking it
    (a group's summary that lists every member, buttons under 40px) through
    the releases that added it. So the house is asked whether brAIn should
    check its cards against them, naming each rule that is new, and its Do
    it is a Tell given the same rules. A No is kept (the next change of the
    rules does not ask again).

    ``card_rules`` in the store is what a new rule is new against: the rules
    in force when a check last FINISHED, when the house was first asked, or
    when there was nothing to check. ``card_rules_asked`` is what the open
    suggestion, or the Tell running for it, was given; it becomes
    ``card_rules`` once that Tell is done (`learning.settle_doing`).
    Answers whether a suggestion was opened or now says something else."""
    now = now or time.time()
    rules = [str(r) for r in rules or [] if str(r).strip()]
    if not rules:
        return False
    data = learning._load()
    had = data.get("card_rules")
    # Each named from /config/morph ("cards/doors.js", "types/vacuum.js").
    files = sorted(str(f)[:80] for f in files or [])
    key = learning._key(TITLE)
    item = next((it for it in data["items"] if it.get("key") == key), None)
    if not files or learning.turned_away(data, key):
        if had != rules:
            data["card_rules"] = rules
            learning._save(data)
        return False
    if item and item.get("status") == "doing":
        return False
    waiting = bool(item) and item.get("status") == "open"
    never = not isinstance(had, list)
    if waiting:
        never = bool(item.get("never"))
        if "checks" not in item:
            # Asked by a release that took a rule for checked once it had
            # named it, and kept 200 characters of each.
            kept = [r for r in had or [] if r.rstrip(".") not in item["why"]]
            never, had = len(kept) == len(had or []), kept
            data["card_rules"] = kept
    if never and not waiting:
        had = data["card_rules"] = rules
    new = [r for r in rules if r not in had and r[:200] not in had]
    if not new and (waiting or not never):
        return False
    why = _why(new, never)
    change = ("Morph's rules for this house's own card code changed (/config/morph/AGENTS.md, “Custom card code”). "
              + ("These rules are the newest, so look for them first:\n"
                 + "".join(f"- {r}\n" for r in new) if new else "")
              + f"Read that section, then check each file of card code in "
              f"/config/morph (card files and card types) against it: {', '.join(files)}. "
              "Fix what a file breaks, "
              "keeping what each card is for, and leave alone a file that already follows the rules. "
              "Say which files you changed and which rule each one broke.")
    said = {"why": why, "change": change, "detail": _why(new, never, CASE_DETAIL), "never": never, "checks": True}
    data["card_rules_asked"] = rules
    if waiting:
        # brAIn's case still says it in the old words: filed again in these.
        if item.get("filed") and item.get("why") != why and learning._drop_request(
                {"kind": "morph_case", "action": "withdraw", "key": item["id"], "via": learning.MORPH_SOURCE}):
            item.pop("filed")
        item.update(said)
    elif item:
        item.update(status="open", created=now, **said)
        for gone in ("snoozed_until", "filed", "withdrawn", "tell", "decided"):
            item.pop(gone, None)
    else:
        data["items"].append({"id": learning._mint_id(learning._taken(data), now), "key": key, "title": TITLE,
                              "kind": "dashboard", "status": "open", "created": now, **said})
    learning._save(data)
    return True
