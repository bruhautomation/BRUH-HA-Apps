"""Morph learning: two loops, the way brAIn has them.

**Loop one — suggestions you approve.** Morph keeps a log of how the
dashboard is used (what is opened, toggled, slid, and when; which of
brAIn's changes were kept and which were undone). A learning pass — at most
every ``learning_hours``, and only when something new happened — hands a
digest of that to brAIn, which may look at the house with read-only tools
and answers with at most ``MAX_SUGGESTIONS`` improvements. Each one appears
IN PLACE, in the section it is about, with *Do it*, *Not now* and *No*.
Nothing is changed until somebody presses Do it, and Do it is an ordinary
Tell (`tell.start`), so it lands as one commit with Undo.

**What makes it recursive** is that the pass is handed its own record:
which suggestions were done, which were declined and why, which changes
were then undone. It answers with a revised set of LESSONS, written to
``/config/morph/LEARNED.md`` — which every later Tell and every later pass
reads. A suggestion people keep refusing becomes a lesson not to make it;
a change people keep undoing becomes a lesson about how this household
wants its dashboard. The scorecard (`scorecard`) is the evidence the loop
is getting better rather than louder.

**Loop two — Morph's own code** lives in `devloop.py`: the faults and
gaps that need a change to Morph itself, not to this house's dashboard,
go to brAIn's development loop and on to the private reports repository.
A gap the learning pass notices is a suggestion of kind ``code``, and
since brAIn's development loop carries a structured, redacted block and a
cloud evaluator judges what it files (plan 3.5), it leaves the house with
the pass while the Development loop is on (`send_code_reports`) — the same
route, review setting and caps as every other report — rather than
waiting for somebody to press Send.

**This loop is about the dashboard and only the dashboard.** brAIn learns
the house on its own (memory, findings, measurements); a Morph pass that
proposed automations or filed house facts as lessons would be a second,
weaker copy of that. So a pass suggests dashboard changes, its lessons are
rules about how this household wants its dashboard to look and behave,
and a fact about the house it happens to notice is not a lesson.

Three rules:

* **A pass that has nothing new to read does not run.** The model call is
  the only cost here, and re-asking an unchanged question buys the same
  answer.
* **A declined suggestion is never offered again** — keyed on its words,
  the way brAIn's settled ledger keys a finding — and the declined list is
  in the prompt, so the model does not spend a slot rewording it.
* **The gates are brAIn's**: a pass is a SCHEDULED task, so brAIn's own
  pause and usage budget hold it, and with brAIn absent nothing runs.
"""
from __future__ import annotations

import collections
import datetime
import functools
import hashlib
import json
import logging
import os
import re
import threading
import time

import brain
import cardrepair
import orders
import paths
import places
import reasons
import settings
import store
import uselog
import wording
from uselog import LOG_SENTENCES, outcomes, record_outcome, usage, usage_log

log = logging.getLogger("morph.learning")

# suggestions.json and LEARNED.md are each read, changed and written back, by
# requests, the tick, a Tell and a learning pass at once: whoever wrote
# second put back what the first had just answered. Every function that does
# it runs `_alone`, from its read to its write. Never held while a Tell is
# started: that waits for the service's loop, and the loop must never wait
# here, so nothing on it calls one of these either.
_LOCK = threading.RLock()
# learning.json has its own, which the loop may take: nothing slow holds it.
_STATE_LOCK = threading.Lock()


def _alone(fn):
    @functools.wraps(fn)
    def run(*args, **kwargs):
        with _LOCK:
            return fn(*args, **kwargs)
    return run


MAX_SUGGESTIONS = 5
ACTIONS = ("add", "change", "move", "remove")
MAX_OPEN = 8
WHY_MAX = 600  # what brAIn keeps of a case's detail (`finding_requests.MORPH_DETAIL_MAX`)
# Over this many lines a pass is asked to fold lines that say the same thing
# and retire those the evidence no longer holds. Nothing is dropped to keep
# under it (#2413: a cap of 25 on the pass's answer and on the file lost every
# line past the 25th without anybody seeing which). ``LESSONS_CEILING`` is a
# runaway bound only, and what it drops is named in the commit.
MAX_LESSONS = 25
LESSONS_CEILING = 200
WINDOW_S = 30 * 86400
SNOOZE_S = 7 * 86400
PASS_TIMEOUT_S = 600
# A card is proposed for removal only when what it shows is gone: Home
# Assistant no longer has any of its entities, or every one of them has been
# unavailable for this long (#1262: a card whose device is off for a while is
# a card the household keeps on purpose). The proposal says how long.
DEAD_AFTER_S = 30 * 86400
# What a suggestion rests on, said by the pass as a typed field (#1316): a
# move or removal whose ground is how often things were pressed is never
# made, because a card is glanced at and a control is kept for standby.
GROUNDS = ("gone", "unavailable", "asked", "layout", "alike", "use")

SCHEMA = {
    "type": "object",
    "required": ["suggestions", "lessons"],
    "properties": {
        "suggestions": {"type": "array", "maxItems": MAX_SUGGESTIONS, "items": {
            "type": "object", "required": ["title", "why", "change", "action", "ground", "lowers"],
            "additionalProperties": False,
            "properties": {
                "title": {"type": "string", "description": "Under 60 characters, said as the change. Of an "
                                         "order, name only what moves."},
                "action": {"type": "string", "enum": list(ACTIONS),
                           "description": "What it does to what is on the page: add something, change "
                                          "a card in place, move (reorder) cards or sections, or remove "
                                          "(or hide) a card, group or section."},
                "ground": {"type": "string", "enum": list(GROUNDS),
                           "description": "What it rests on: what a card shows is gone from Home "
                                          "Assistant, or unavailable for a long time; the household "
                                          "asked for it; a design rule (layout); for a new `order`, "
                                          "the other rooms have it so (alike); or how often things "
                                          "were tapped (use), which is never a ground for taking "
                                          "anything away or lowering it."},
                "lowers": {"type": "array", "items": {"type": "string"},
                           "description": "The id of every card or section this makes less "
                                          "prominent: folded, shrunk, hidden, trimmed or taken off "
                                          "the page. Empty when it lowers nothing. For a move, Morph "
                                          "reads what goes lower from `moves` itself."},
                "moves": {"type": "array", "items": {"type": "string"},
                          "description": "For a move: the id of every section whose place it changes, "
                                         "in their new order, top first."},
                "order": {"type": "array", "items": {"type": "string"},
                          "description": "For a move or change that puts what one card, group or "
                                         "section lists in another order: every id in that list (entity "
                                         "or card ids), in the new order. Morph reads the present order "
                                         "itself and shows both whole. Name the `card` or `section` "
                                         "too. Not for sections (`moves`)."},
                "rule": {"type": "integer",
                         "description": "When the ground is layout: the number of the design rule "
                                        "it follows. For a new order, one that says where things go."},
                "quote": {"type": "string",
                          "description": "For a move whose ground is asked: the household's own words, "
                                         "copied from a change they asked brAIn for."},
                "before": {"type": "string",
                           "description": "For a change to a card that holds a control: what the "
                                          "control looks like and does now, in plain words to the "
                                          "household (\"a tile you tap to switch the fan on or off\"). "
                                          "No rule names or numbers. When only an order "
                                          "changes (`order`): the names in their present order, "
                                          "every one, and nothing else."},
                "after": {"type": "string",
                          "description": "For a change to a card that holds a control: what it will "
                                         "look like and do after the change, in the same plain words "
                                         "(or every name in the new order, and nothing else)."},
                "why": {"type": "string", "description": "One sentence of evidence from the digest. "
                                                          "Of an order, name only what moves."},
                "change": {"type": "string",
                           "description": "The instruction Morph will hand you if they press Do it."},
                "kind": {"type": "string", "enum": ["dashboard"]},
                "section": {"type": "string", "description": "Section id it belongs in, if any."},
                "card": {"type": "string", "description": "Card id it is about, if any."},
            }}},
        "lessons": {"type": "array", "items": {
            "type": "object", "required": ["text"], "additionalProperties": False,
            "properties": {
                "text": {"type": "string", "description": "The rule, without its (you)/(tell)/(learned) mark."},
                "about": {"type": "string",
                          "description": "Only for a rule about one part of the page: that card's or "
                                         "section's id, or a card type for every card of that type."},
                "replaces": {"type": "array", "items": {"type": "integer"},
                             "description": "For a line that folds existing lessons into one: their "
                                            "numbers (L3 is 3). Never a (you) line."},
                "evidence": {"type": "array", "items": {"type": "string"},
                             "description": "For a NEW lesson: at least two separate things in the digest "
                                            "that point to it, or one reason a person typed, quoted as "
                                            "`note: <their words>`. Not needed for a fold of two or more "
                                            "existing lines."}}},
            "description": "Only what is new: a new lesson, or one line folding several existing ones "
                           "(`replaces`). An existing line you do not mention is kept as it is. Rules "
                           "about the dashboard, never facts about the house."},
        "retire": {"type": "array", "items": {
            "type": "object", "required": ["n", "why"], "additionalProperties": False,
            "properties": {"n": {"type": "integer", "description": "The lesson's number (L3 is 3)."},
                           "why": {"type": "string", "description": "The evidence above that it no "
                                                                    "longer holds."}}},
            "description": "Existing lessons the evidence now contradicts. Never a (you) line."},
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "required": ["a", "b"], "additionalProperties": False,
            "properties": {"a": {"type": "integer", "description": "One line's number (L3 is 3)."},
                           "b": {"type": "integer", "description": "The other line's number."}}},
            "description": "Two existing lessons nobody could follow at once, (you) lines included: Morph "
                           "asks the household which one holds. Not a general rule beside a narrower "
                           "one (one card, room or time of day), which is its exception."},
        "code_reports": {"type": "array", "maxItems": 5, "items": {
            "type": "object", "required": ["what", "detail"], "additionalProperties": False,
            "properties": {"what": {"type": "string"}, "detail": {"type": "string"},
                           "why": {"type": "string",
                                   "description": "The evidence in the digest that shows the problem."}}},
            "description": "Problems that need a change to Morph's own code, not to this "
                           "dashboard. Morph asks the household whether to send each one."},
    },
}

_WS = re.compile(r"\s+")


def _key(text: str) -> str:
    return hashlib.sha1(_WS.sub(" ", str(text or "").lower()).strip().encode()).hexdigest()[:12]


_WORD = re.compile(r"[a-z0-9]{3,}")
SIMILAR = 0.75
EVENT_STEP = 25  # a pass is worth running after this many new uses, not after one


def _words(text: str) -> frozenset:
    return frozenset(_WORD.findall(str(text or "").lower()))


def _similar(a: frozenset, b: frozenset) -> bool:
    """A reworded title for the same idea. Exact keys only catch the same
    words; a model asked for fresh ideas rewords an open one all the time, and
    each reworded copy spends a slot of ``MAX_OPEN`` and a person's attention."""
    return bool(a and b) and len(a & b) / len(a | b) >= SIMILAR


# ----------------------------------------------------- what was kept

# An answer to a proposal about one card or one section is remembered against
# THAT card or section (`keeps` in the suggestions file), not only against the
# proposal's words: the declined list stops the same sentence, and a model
# asked again words the same removal differently. A card's keep holds while
# the card shows what it showed when the person answered (#1262, #1316: a
# No is for good, so renaming the card or changing an option does not undo
# it; pointing it at another entity makes it another card); a section's keep
# (its place, its presence) is for good. A keep also stops a card being shown to the model as
# dead or unused, so it is not even asked about.
_CHANGE = re.compile(r"\b(remov\w*|delet\w*|drop\w*|hid(?:e|ing)|hidden|mov(?:e|ing)|reorder\w*|"
                     r"re-?position\w*|re-?arrang\w*|swap\w*|demot\w*|collaps\w*|merg\w*|ungroup\w*)\b", re.I)


_GONE = re.compile(r"remov|delet|drop|hid", re.I)
# "Put Climate above Security" is a move with none of _CHANGE's verbs: until
# suggestions carried `action`, a No to one was kept against nothing.
_PLACE = re.compile(r"\b(above|below|ahead of|top of|bottom of)\b", re.I)


def _action(item: dict) -> str:
    """What a proposal does, from its typed `action`. A suggestion stored
    before the pass answered with one is read from its words."""
    act = str(item.get("action") or "")
    if act in ACTIONS:
        return act
    text = f"{item.get('title') or ''} {item.get('change') or ''}"
    m = _CHANGE.search(text)
    if m:
        return "remove" if _GONE.match(m.group(1)) else "move"
    return "move" if _PLACE.search(text) else ""


def _is_change(item: dict) -> bool:
    """Takes something away or moves it: the proposals a No is kept against."""
    act = _action(item)
    # A change in place argued from how often it was pressed is a demotion
    # (shrunk, folded, trimmed) and is kept against like a removal (1584),
    # and so is a change to a control (`founded`, #1753): a No to it is the
    # household keeping that control as it is.
    return act in ("move", "remove") or (act == "change" and (item.get("ground") == "use" or bool(item.get("founded"))))


# A card that holds a control is wanted for standby whether or not anybody
# pressed it this month (#1198: "doesn't mean I want to lose the control"),
# and one whose light is unavailable today is the same light tomorrow. Its
# type, or the domain of the entity it shows, says so.
CONTROL_TYPES = frozenset(("light", "light_group", "cover_group", "fan_group", "fan", "cover", "lock",
                           "switch", "button", "vacuum", "climate", "media", "alarm", "scenes"))
CONTROL_DOMAINS = frozenset(("light", "switch", "input_boolean", "lock", "cover", "fan", "climate",
                             "media_player", "alarm_control_panel", "scene", "script", "button",
                             "input_button", "vacuum", "valve", "siren", "humidifier", "water_heater",
                             "input_select", "select", "input_number", "number"))


def _shown_entities(node, depth: int = 0) -> list[str]:
    """Every entity id a card config names, the cards it hosts included: a
    hosted Lovelace card (`type: lovelace`, its `card`), a stack's `cards`,
    an opened card's `options.detail`, and `entities` rows written as
    `{entity: …}`. A built card holding the house's lights is a control as
    surely as Morph's own lights group is."""
    if depth > 6:
        return []
    out: list[str] = []
    if isinstance(node, str):
        return [node] if "." in node else []
    if isinstance(node, list):
        for item in node[:200]:
            out += _shown_entities(item, depth + 1)
        return out
    if not isinstance(node, dict):
        return []
    for key in ("entity", "entity_id"):
        v = node.get(key)
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, list):
            out += [e for e in v if isinstance(e, str)]
    for key in ("entities", "card", "cards", "options", "detail"):
        if key in node:
            out += _shown_entities(node[key], depth + 1)
    return out


def holds_control(card: dict) -> bool:
    if str(card.get("type") or "") in CONTROL_TYPES:
        return True
    return any(e.partition(".")[0] in CONTROL_DOMAINS for e in _shown_entities(card))


def removes_control(row: dict, dash: dict, d: dict) -> bool:
    """A proposal to remove or hide a card that holds a control, or a group
    or section with one in it (a row that names no card is about the cards
    of its section). Only a control whose entity Home Assistant no longer
    has at all may go: there is nothing left for it to control."""
    if _action(row) != "remove":
        return False
    gone = set(d.get("missing") or [])
    cid = str(row.get("card") or "")
    if cid:
        card = _find(dash, card_id=cid)
        return card is not None and holds_control(card) and cid not in gone
    sec = _find(dash, sec_id=str(row.get("section") or "")) if row.get("section") else None
    return any(holds_control(c) and c.get("id") not in gone
               for g in (sec or {}).get("groups") or [] for c in g.get("cards") or [])


def _card_sig(card: dict) -> str:
    return _key(json.dumps({k: v for k, v in card.items() if k != "id"}, sort_keys=True, default=str))


def card_entities(card: dict) -> list[str]:
    """Every entity a card shows: its own and its list's."""
    ents = [card.get("entity")] + list(card.get("entities") or [])
    return [e for e in dict.fromkeys(ents) if isinstance(e, str) and "." in e]


def _subject(card: dict) -> str:
    """What a keep holds a card by: the entities it shows, or (for a card
    that shows none, a note or a hosted card) its type and name."""
    ents = card_entities(card)
    return _key("|".join(sorted(ents)) if ents else f"{card.get('type')}|{card.get('name') or ''}")


def _find(dash: dict, card_id: str = "", sec_id: str = ""):
    for fl in dash.get("floors") or []:
        for sec in fl.get("sections") or []:
            if sec_id and sec.get("id") == sec_id:
                return sec
            for g in sec.get("groups") or []:
                for c in g.get("cards") or []:
                    if card_id and c.get("id") == card_id:
                        return c
    return None


def _section_of(dash: dict, card_id: str) -> str:
    """The id of the section a card sits in, or ""."""
    for fl in dash.get("floors") or []:
        for sec in fl.get("sections") or []:
            for g in sec.get("groups") or []:
                if any(c.get("id") == card_id for c in g.get("cards") or []):
                    return str(sec.get("id") or "")
    return ""


def _keep(data: dict, item: dict, dash: dict, why: str, now: float) -> None:
    """Remember the answer against the card or section the item was about."""
    # Only a No to taking something away or moving it is a keep: a No to
    # "add a light card" says nothing about the section it was for.
    if not _is_change(item):
        return
    keeps = data.setdefault("keeps", {})
    cid, sid = str(item.get("card") or ""), str(item.get("section") or "")
    card = _find(dash, card_id=cid) if cid else None
    if card is not None:
        # And the section it sits in: a reorder of that section is a move of
        # this card, so it is not proposed while the keep holds.
        keeps[f"card:{cid}"] = {"entity": card.get("entity") or "", "subject": _subject(card),
                                "section": _section_of(dash, cid),
                                "title": item.get("title"), "why": why, "at": now}
    elif sid and not cid:
        keeps[f"section:{sid}"] = {"title": item.get("title"), "why": why, "at": now}
    # A refused reorder keeps the place of every section it would have moved
    # (#1198: "Put Climate above Security" named one section and moved two).
    for other in item.get("moves") or []:
        if _find(dash, sec_id=str(other)) is not None:
            keeps[f"section:{other}"] = {"title": item.get("title"), "why": why, "at": now}
    if len(keeps) > 200:
        for k in sorted(keeps, key=lambda k: keeps[k].get("at") or 0)[:len(keeps) - 200]:
            del keeps[k]


def kept_ids(data: dict, dash: dict) -> tuple[set, set]:
    """(card ids, section ids) whose keep still holds. A kept card's section
    is among the sections: reordering or removing it would move the card."""
    cards, secs = set(), set()
    for k, v in (data.get("keeps") or {}).items():
        kind, _, ident = k.partition(":")
        if kind == "section":
            secs.add(ident)
        elif kind == "card":
            card = _find(dash, card_id=ident)
            # A keep written before `subject` holds by the card's whole config.
            if card is not None and (v.get("subject") == _subject(card) if v.get("subject")
                                     else v.get("sig") == _card_sig(card)):
                cards.add(ident)
                where = _section_of(dash, ident)
                if where:
                    secs.add(where)
    return cards, secs


def _answer(key: str, keep: dict) -> tuple:
    """Which answer wrote a keep: one refused reorder writes one for every
    section it would have moved."""
    return (keep.get("why"), keep["title"]) if keep.get("title") else (key,)


def keeps_listing(data: dict | None = None, dash: dict | None = None) -> list[dict]:
    """What the household chose to keep, for ⚙ › Dashboard: one row per
    answer that still holds, newest first, with every card and section it
    keeps by name. ``key`` is what `clear_keep` takes."""
    data = _load() if data is None else data
    dash = store.read()[0] if dash is None else dash
    cards, secs = kept_ids(data, dash)
    rows: dict[tuple, dict] = {}
    for k, v in (data.get("keeps") or {}).items():
        kind, _, ident = k.partition(":")
        if kind == "card" and ident not in cards:
            continue
        thing = _find(dash, card_id=ident) if kind == "card" else _find(dash, sec_id=ident)
        name = str((thing or {}).get("name") or (thing or {}).get("title")
                   or (thing or {}).get("entity") or v.get("entity") or "")
        if kind == "section" and not thing:
            continue
        row = rows.setdefault(_answer(k, v), {
            "key": k, "names": [], "said": str(v.get("title") or ""),
            "how": "undone" if v.get("why") == "undone" else "declined", "at": 0.0})
        row["names"].append(name or ("a card" if kind == "card" else "a section"))
        row["at"] = max(row["at"], float(v.get("at") or 0))
    return sorted(rows.values(), key=lambda r: -r["at"])


@_alone
def clear_keep(key: str) -> bool:
    """Forget the answer a keep came from: Morph may propose moving or
    removing everything it kept again."""
    data = _load()
    keeps = data.get("keeps") or {}
    if key not in keeps:
        return False
    answer = _answer(key, keeps[key])
    data["keeps"] = {k: v for k, v in keeps.items() if _answer(k, v) != answer}
    _save(data)
    return True


def record_declined_moves(data: dict, dash: dict) -> bool:
    """A No to a move worded only by where things go ("Put Climate above
    Security"), given before suggestions said what they do, was kept
    against nothing, so the same reorder could be proposed again in other
    words. Keep each such answer now, once."""
    changed = False
    for it in data["items"]:
        if it.get("status") != "declined" or it.get("action") or it.get("kept_noted"):
            continue
        text = f"{it.get('title') or ''} {it.get('change') or ''}"
        if _CHANGE.search(text) or not _PLACE.search(text):
            continue
        _keep(data, it, dash, "declined", float(it.get("decided") or time.time()))
        it["kept_noted"] = True
        changed = True
    return changed


def record_reverted(data: dict, dash: dict, now: float | None = None) -> bool:
    """A suggestion that was done and then undone is an answer too: the
    person put the card or order back, by Undo or by restoring an earlier
    version. Returns whether anything was added."""
    import gitrepo
    now = now or time.time()
    changed = False
    for it in data["items"]:
        if it.get("status") != "done" or not it.get("commit") or it.get("kept_noted"):
            continue
        if not (it.get("card") or it.get("section")):
            continue
        # Undone by a revert, or by a Restore of a version from before it.
        if not (gitrepo.is_reverted(it["commit"]) or gitrepo.is_restored_over(it["commit"])):
            continue
        _keep(data, it, dash, "undone", now)
        it["kept_noted"] = True
        changed = True
    return changed


def retract_unfounded(data: dict) -> bool:
    """A reorder still waiting for an answer that was made before reorders
    had to rest on a design rule or the household's own words (#1481) is
    taken back: its reason may be nothing but how often things were
    pressed. So is an order whose layout rule was never held against it
    (no `placed`): the pass may make it again with its reason. `sync_brain`
    withdraws its case. Returns whether any was."""
    changed = False
    for it in data["items"]:
        unplaced = (it.get("ground") == "layout" and not it.get("placed")
                    and float(it.get("snoozed_until") or 0) <= time.time())
        if (it.get("status") == "open" and it.get("kind") != "code"
                and (_action(it) == "move" and (unplaced or not it.get("founded")) or unplaced and it.get("order"))):
            it.update(status="retracted", decided=time.time())
            changed = True
    return changed


def proposals(rows: list, d: dict, dash: dict, data: dict | None = None) -> list[dict]:
    """The pass's suggestions that may be made: not a move or removal whose
    only ground is how little something was pressed, not the removal of a
    control, and not a removal of anything that still works. A removal
    that may be made says, in Morph's words, what was measured.
    `add_suggestions` then drops what the household already refused or kept.
    A reorder is made only on a design rule or the household's own request,
    and says which (`move_why`); a change in place that trims a control on
    use alone is not made (`trims_control`), and any other change in place
    to a control rests on the same two things, or on the card being dead,
    and says which (`control_change_why`, #1753)."""
    out = []
    rules = design_rule_texts()
    # After a No to the low-use kind (`demotes_rare`), none is offered
    # again on any ground but the household's words or its being gone.
    wide = declined_low_use(_load() if data is None else data, d, dash)
    for r in rows or []:
        if (not isinstance(r, dict) or rests_on_disuse(r, d) or removes_control(r, dash, d)
                or trims_control(r, dash)):
            continue
        # Rarely tapped is not rarely used (#2535): only the household's
        # words or what it shows being gone lowers it.
        if lowers_rarely_tapped(r, d, dash) or (wide and demotes_rare(r, d, dash)):
            continue
        if demotes_rare(r, d, dash):
            # Lowers something about a card or section rarely tapped: a No
            # to it is the household refusing that kind.
            r = {**r, "low_use": True}
        # The orders are drawn beside the words; only a suggestion known to be
        # nothing else is said in Morph's own (`alone`).
        order = orders.read(r, dash, d.get("names")) if _action(r) in ("move", "change") else None
        alone = order if orders.only(r, order) else None
        place = (reasons.of(r, order, dash, d.get("names")) if order
                 else None if reasons.unread(r, _find(dash, card_id=str(r.get("card") or ""))) else "")
        if _action(r) in ("remove", "move"):
            why = removal_why(r, d) if _action(r) == "remove" else move_why(r, d, rules, alone, place)
            if not why:
                continue
            r = {**r, "why": why, "founded": True}
        elif _action(r) == "change" and (changes_control(r, dash) or alone and r.get("ground") in ("layout", "alike")):
            why = control_change_why(r, d, rules, alone, place)
            if not why:
                continue
            r = {**r, "why": why, "founded": True}
        claim = ""
        if alone and orders.names_kept(alone, r.get("title")):
            claim = f"{orders.said(alone).replace('Moves', 'Move', 1)} {_whose(r, alone, d, dash)}"
        out.append({**r, "kind": "dashboard", "order": order, "claim": claim})
    return out


def _whose(row: dict, order: dict, d: dict, dash: dict) -> str:
    """The card and room, or the floor, whose order a suggestion is about."""
    cid, sid = str(row.get("card") or ""), str(row.get("section") or "")
    label = next((c.get("label") for c in d.get("cards") or [] if c.get("id") == cid), "")
    label = "" if orders.names_kept(order, label) else label
    for f in dash.get("floors") or []:
        for s in f.get("sections") or []:
            if s.get("id") in (row.get("moves") or []) and _action(row) == "move":
                return f"on {f.get('title')}"
            if any(c.get("id") == cid for g in s.get("groups") or [] for c in g.get("cards") or []) or s.get("id") == sid:
                return f"in {label}, {s.get('title')}" if label else f"in {s.get('title')}"
    return ""


def removal_why(row: dict, d: dict) -> str:
    """Why a card, or every card of a section, may be removed, from the
    digest's live read of Home Assistant (states and the entity registry),
    or "" when it may not: a removal is offered only for a card whose
    entities are all gone or all unavailable for ``DEAD_AFTER_S`` (#1262,
    #1316). A removal that names no card and no section names nothing that
    was checked, so it is not made."""
    dead = set(d.get("dead") or [])
    cards = {c["id"]: c for c in d.get("cards") or []}
    cid, sid = str(row.get("card") or ""), str(row.get("section") or "")
    if cid:
        about = [cards[cid]] if cid in cards else []
    elif sid:
        about = [c for c in cards.values() if c.get("section") == sid]
    else:
        about = []
    if not about or any(c["id"] not in dead for c in about):
        return ""
    said = []
    for c in about[:3]:
        if c.get("missing"):
            said.append(f"Home Assistant no longer has {c.get('label') or 'what this card shows'}.")
        else:
            lt = time.localtime(float(c.get("down_since") or 0))
            said.append(f"{c.get('label') or 'What this card shows'} has been unavailable for "
                        f"{c.get('down_days')} days, since {time.strftime('%b', lt)} {lt.tm_mday}, "
                        "though Home Assistant still has it.")
    if len(about) > 3:
        said.append(f"And {len(about) - 3} more cards like it.")
    return " ".join(said) + " Nothing is removed unless you say yes, and Undo puts it back."


DESIGN_RULES_HEADING = "## The design rules"
_NUMBERED = re.compile(r"^(\d+)\.\s+(.+?)(?=^\d+\.\s|^\S|\Z)", re.MULTILINE | re.DOTALL)


def design_rule_texts(agents_text: str | None = None) -> dict[int, str]:
    """AGENTS.md's numbered design rules by number, each in plain words
    (its whole text when that is short, else its bold sentence): what a
    reorder may rest on as a `layout` ground, said to the household."""
    if agents_text is None:
        try:
            agents_text = paths.AGENTS.read_text(encoding="utf-8")
        except OSError:
            return {}
    start = agents_text.find(DESIGN_RULES_HEADING)
    if start < 0:
        return {}
    end = agents_text.find("\n## ", start + len(DESIGN_RULES_HEADING))
    body = agents_text[start:end if end > 0 else None].split("\n", 1)[-1]
    out = {}
    for m in _NUMBERED.finditer(body):
        whole = " ".join(m.group(2).replace("**", "").replace("`", "").split())
        head = re.match(r"\*\*(.+?)\*\*", m.group(2).strip(), re.DOTALL)
        # A rule's bold head that is a sentence of its own is its NAME
        # ("One grammar."), which tells the household nothing (#1943): what
        # it says is the sentences after it, as many whole ones as fit. A
        # head the sentence runs on from ("Scenes sit above lights, as
        # words…") is part of the rule.
        said = whole
        if head and head.group(1).strip().endswith((".", "!", "?")):
            name = " ".join(head.group(1).split())
            rest = whole[len(name):].strip() if whole.startswith(name) else ""
            if rest:
                said = rest
        if len(said) > 240:
            kept = ""
            for sentence in re.split(r"(?<=[.!?])\s+", said):
                if len(kept) + len(sentence) + 1 > 240:
                    break
                kept = f"{kept} {sentence}".strip()
            said = kept or wording.clip(said, 240)
        out[int(m.group(1))] = said
    return out


def _plain(text: str) -> str:
    return _WS.sub(" ", re.sub(r"[^a-z0-9 ]", " ", str(text or "").lower())).strip()


def move_why(row: dict, d: dict, rules: dict[int, str] | None = None, order: dict | None = None,
             place: str | None = None) -> str:
    """Why a reorder may be proposed, in words the household can judge, or
    "" when it may not be (#1481): a design rule it follows, named by number
    in `rule` and checked against AGENTS.md, or a change the household asked
    brAIn for by hand, quoted in `quote` and found among their requests
    (not one they then undid). Morph writes the sentence from what it
    checked; the pass's own `why` is not shown, because a reorder argued
    from how often things were pressed reads the same whatever its ground.
    With both orders known (`orders.read`) it says in one sentence what moves
    and why, and the orders are drawn beside it. ``place`` is why things go
    there (`reasons.of`): "" when no rule or other room says so, None when no
    order could be read. A rule that asks for no order is no reason for one."""
    ground = row.get("ground")
    if ground in ("layout", "alike"):
        rules = design_rule_texts() if rules is None else rules
        try:
            text = rules.get(int(row.get("rule")))
        except (TypeError, ValueError):
            text = None
        if place and order:
            kept = place in reasons.PLACES.values() and orders.names_kept(order, place)
            lead = orders.said(order) + (", to follow one of Morph's layout rules." if kept else f": {place}.")
        elif place:
            lead = f"{place[:1].upper()}{place[1:]}."
        elif (not text or order or ground == "alike"
              or (place is not None and (_action(row) == "move" or int(row["rule"]) in reasons.PLACES))):
            return ""
        else:
            lead = f"It follows one of Morph's layout rules: “{text.rstrip('.')}”."
    elif ground == "asked":
        quote = _plain(row.get("quote"))
        if len(quote) < 8:
            return ""
        asked = next((str(t.get("asked") or "") for t in d.get("tells") or []
                      if not t.get("undone") and quote in _plain(t.get("asked"))), "")
        if not asked:
            return ""
        if order:
            lead = f"{orders.said(order)}, as you asked by hand."
        else:
            lead = f"You asked brAIn for this by hand: “{wording.clip(asked, 200).rstrip('.')}”."
    else:
        return ""
    return lead + " Nothing moves unless you say yes, and Undo puts it back."


def trims_control(row: dict, dash: dict) -> bool:
    """A change in place to a card that holds a control, or to a section
    with one in it, whose only ground is how often things were pressed:
    trimming a lights group to the members that were used takes the others'
    controls away as surely as removing the card does (#1481)."""
    if _action(row) != "change" or row.get("ground") != "use":
        return False
    cid = str(row.get("card") or "")
    if cid:
        card = _find(dash, card_id=cid)
        return card is not None and holds_control(card)
    sec = _find(dash, sec_id=str(row.get("section") or "")) if row.get("section") else None
    return any(holds_control(c) for g in (sec or {}).get("groups") or [] for c in g.get("cards") or [])


def changes_control(row: dict, dash: dict) -> bool:
    """A change in place to a card that holds a control, or to a section
    with one in it (a row that names neither is about no control)."""
    if _action(row) != "change":
        return False
    cid = str(row.get("card") or "")
    if cid:
        card = _find(dash, card_id=cid)
        return card is not None and holds_control(card)
    sec = _find(dash, sec_id=str(row.get("section") or "")) if row.get("section") else None
    return any(holds_control(c) for g in (sec or {}).get("groups") or [] for c in g.get("cards") or [])


def control_shift(row: dict) -> str:
    """"Now: … After: …" from a suggestion's typed `before` and `after`
    (what the control looks like and does today, and after the change),
    or "" when either is missing or says the same as the other."""
    before = " ".join(str(row.get("before") or "").split()).rstrip(".")
    after = " ".join(str(row.get("after") or "").split()).rstrip(".")
    if len(before) < 8 or len(after) < 8 or _plain(before) == _plain(after):
        return ""
    return f"Now: {wording.clip(before, 280)}. After: {wording.clip(after, 280)}."


def control_change_why(row: dict, d: dict, rules: dict[int, str] | None = None, order: dict | None = None,
                       place: str | None = None) -> str:
    """Why a change in place to a control may be proposed, in Morph's words,
    or "" when it may not (#1753). A control is kept for the time it is
    needed and glanced at as the page scrolls by, so how often it was
    pressed says nothing about how it should look: the change rests on a
    design rule it follows or the household's own request (`move_why`'s
    two checks), or on what the card shows being dead (`removal_why`'s)."""
    ground = row.get("ground")
    if ground in ("layout", "alike", "asked"):
        # What the control does now and what it will do after, in the
        # pass's typed fields (#1943): "follows a layout rule" alone gives
        # nobody a way to know what they are agreeing to, so a change to a
        # control that does not say both is not made.
        # One that is nothing but the order that is drawn says what moves.
        if order:
            return move_why(row, d, rules, order, place)
        shift = control_shift(row)
        why = move_why(row, d, rules, None, place) if shift else ""
        whole = shift + " " + why.replace("Nothing moves unless", "Nothing changes unless")
        # Both halves whole come before the rule when brAIn's card holds no more.
        return (whole if len(whole) <= WHY_MAX else shift) if why else ""
    if ground in ("gone", "unavailable"):
        why = removal_why(row, d)
        return why.replace("Nothing is removed unless you say yes, and Undo puts it back.",
                           "Nothing changes unless you say yes, and Undo puts it back.") if why else ""
    return ""


def rests_on_disuse(row: dict, d: dict) -> bool:
    """A proposal to remove, hide or move something whose ground is how
    little it was pressed: said so by the pass (`ground`), or with nothing
    else to rest on. A card that is unavailable is another matter."""
    if not _is_change(row):
        return False
    if row.get("ground") == "use":
        return True  # moves, removals and in-place changes alike (1584)
    card = str(row.get("card") or "")
    if card:
        return card in set(d.get("never_used") or []) and card not in set(d.get("dead") or [])
    sec = next((s for s in d.get("sections") or [] if s.get("section") == row.get("section")), None)
    broken = any(c.get("unavailable") for c in d.get("cards") or [] if c.get("section") == row.get("section"))
    return bool(sec) and not sec.get("uses") and not broken


# Fewer taps than this in the 30-day window (about one a week) is "rarely
# tapped" (#2535). A tap count is not a measure of use: a card is read at a
# glance as the page scrolls by, and a control is kept there for the time
# it is needed. So something rarely tapped is not moved lower, taken away
# or made smaller on a design rule either: a rule cited over the thing
# nobody taps is how the tap argument was put once `use` was refused as a
# ground. Only the household's own words (`asked`) or what it shows being
# gone may.
LOW_TAPS = 4
# The grounds that may still lower something rarely tapped.
_NOT_TAPS = ("asked", "gone", "unavailable")


def _counted(d: dict) -> bool:
    """Whether the digest's tap counts say anything: the same bar as
    `never_used` (a week of days with use, and a log that is writing)."""
    return int(d.get("days_with_use") or 0) >= 7 and (d.get("log") or {}).get("state") == "ok"


def _rare(ids, d: dict) -> bool:
    """Any of these card or section ids was tapped fewer than `LOW_TAPS`
    times in the window. Off the digest's counts, never a proposal's
    words; a log too short to count is no evidence, so nothing is rare."""
    if not _counted(d):
        return False
    taps = {c["id"]: c.get("uses") for c in d.get("cards") or []}
    taps.update({s["section"]: s.get("uses") for s in d.get("sections") or []})
    return any(i in taps and int(taps[i] or 0) < LOW_TAPS for i in ids)


def _ids(value) -> list[str]:
    return [str(x) for x in value if str(x)] if isinstance(value, list) else []


def _touched(row: dict) -> list[str]:
    """Every card and section a proposal is about: its card, else its
    section, and every section a reorder moves."""
    cid, sid = str(row.get("card") or ""), str(row.get("section") or "")
    return ([cid] if cid else [sid] if sid else []) + _ids(row.get("moves"))


def _order(dash: dict) -> list[str]:
    """Every section id, top of the page first."""
    return [str(sec.get("id")) for fl in dash.get("floors") or []
            for sec in fl.get("sections") or []]


def lowered(row: dict, dash: dict) -> list[str]:
    """What a proposal makes less prominent. A reorder's is read off its
    `moves` (the sections it reorders, in their new order) against where
    they are now: each that ends lower among them than it is now. A
    reorder that names fewer than two sections on the page cannot be read
    that way and is taken as lowering all it touches. A removal lowers
    what it removes; a change in place says in its typed `lowers`."""
    act = _action(row)
    if act == "move":
        now = _order(dash)
        moved = [m for m in dict.fromkeys(_ids(row.get("moves"))) if m in now]
        if len(moved) < 2:
            return _touched(row)
        before = sorted(moved, key=now.index)
        return [m for m in moved if moved.index(m) > before.index(m)]
    if act == "remove":
        return list(dict.fromkeys(_touched(row) + _ids(row.get("lowers"))))
    return _ids(row.get("lowers"))


def lowers_rarely_tapped(row: dict, d: dict, dash: dict) -> bool:
    """A proposal that would move lower, shrink, fold, hide or take away
    something rarely tapped, on a ground that is not the household's words
    or its being gone (#2535). A raise of something rarely tapped lowers
    only what it passes, and is not this."""
    return row.get("ground") not in _NOT_TAPS and _rare(lowered(row, dash), d)


def demotes_rare(row: dict, d: dict, dash: dict) -> bool:
    """The low-use kind (#2535): a removal, a reorder or a change in place
    that lowers something, where what it lowers, or the card or section a
    change or removal is about, is rarely tapped. A change that lowers
    nothing (a trend line, a better name) and a raise are not it."""
    if row.get("ground") in _NOT_TAPS or _action(row) not in ("remove", "move", "change"):
        return False
    low = lowered(row, dash)
    if not low:
        return False
    return _rare(low + (_touched(row)[:1] if _action(row) != "move" else []), d)


def declined_low_use(data: dict, d: dict, dash: dict) -> bool:
    """Whether the household said No to the low-use kind (`demotes_rare`):
    a declined suggestion marked `low_use` when it was made, one whose
    ground was `use`, or one declined before the mark existed that is that
    kind against today's counts. Read from the declined answers a No
    already writes (`data["declined"]`, the items)."""
    if any(isinstance(v, dict) and v.get("low_use") for v in (data.get("declined") or {}).values()):
        return True
    for it in data.get("items") or []:
        if it.get("status") != "declined" or it.get("kind") == "code":
            continue
        if it.get("low_use") or (it.get("ground") == "use" and _action(it) in ("remove", "move", "change")):
            return True
        if "low_use" not in it and demotes_rare(it, d, dash):
            return True
    return False


def turned_away(data: dict, key: str) -> bool:
    """Whether a suggestion is not to be made again: the household said No
    to it, or closed it without an answer. Not asked of a card file's repair:
    a broken card is a fault, and only a No ends that (`_repair_ended`)."""
    return key in data["declined"] or any(
        it.get("key") == key and it.get("status") == "dismissed"
        for it in data["items"])


def _declined_entry(item: dict, note: str, now: float) -> dict:
    """What `data["declined"]` keeps of a No: its title and reason, and
    whether it was the low-use kind (`declined_low_use`)."""
    row = {"title": item["title"], "note": note, "at": now}
    if item.get("low_use"):
        row["low_use"] = True
    return row


# ------------------------------------------------------------------ the log

USAGE_KINDS = ("open", "toggle", "slide", "scene", "history", "tell", "undo", "ask", "edit")
# The kinds that are a press on a card; the rest (a Tell, an undo, Ask, an
# edit) may name no card and are not reported as unmatched.
PRESS_KINDS = ("open", "toggle", "slide", "scene", "history")


def prune_due(now: float | None = None) -> bool:
    """Prune both logs once a day: every pass parses all of them."""
    now = now or time.time()
    if now - float(state().get("last_prune") or 0) < 86400:
        return False
    uselog.prune(now)
    _set_state(last_prune=now)
    return True


# ------------------------------------------------------------- suggestions

def _mint_id(taken: set, now: float) -> str:
    """An id no other suggestion has. It was a millisecond stamp plus one
    character, and a pass that made several in one millisecond (or two
    broken card files reported together) gave them one id between them, so
    an answer to one changed whichever came first. Minted past what is
    taken, the way brAIn's proposals and to-do ids are."""
    n = int(float(now or 0) * 1000)
    while f"g{n}" in taken:
        n += 1
    taken.add(f"g{n}")
    return f"g{n}"


def _repair_ids(items: list) -> bool:
    """Give every suggestion after the first that shares an id one of its
    own. The first keeps its id, and with it the brAIn case filed under it;
    the others are filed again under their new ids."""
    taken = {str(it.get("id") or "") for it in items if isinstance(it, dict)}
    seen: set = set()
    changed = False
    for it in items:
        if not isinstance(it, dict):
            continue
        iid = str(it.get("id") or "")
        if not iid or iid in seen:
            it["id"] = _mint_id(taken, float(it.get("created") or 0) or time.time())
            it.pop("filed", None)
            it.pop("withdrawn", None)
            changed = True
        seen.add(it["id"])
    return changed


@_alone
def _load() -> dict:
    data = paths.read_json(paths.SUGGESTIONS, {}) or {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("items", [])
    data.setdefault("declined", {})
    data["items"] = [it for it in data["items"] if isinstance(it, dict)]
    if _repair_ids(data["items"]):
        _save(data)
    return data


def _taken(data: dict) -> set:
    return {str(it.get("id") or "") for it in data["items"]}


def _save(data: dict) -> None:
    paths.write_json_if_changed(paths.SUGGESTIONS, data)


def listing(now: float | None = None) -> list[dict]:
    """What the dashboard shows: open suggestions, snoozed ones hidden until
    their date, and its one note over the card files only drawn badly."""
    now = now or time.time()
    out = []
    for it in _load()["items"]:
        if it.get("status") in ("open", "doing") and float(it.get("snoozed_until") or 0) <= now:
            out.append(it)
    drawn = cardrepair.split(out)[1]
    note = cardrepair.note(drawn, store.read()[0]) if drawn else None
    return [*out, note] if note else out


def _named(data: dict, sid: str) -> list[dict]:
    """The suggestions an answer on the page is about: the one with this id,
    or every card file its repair note stood for that is still open."""
    ids = cardrepair.noted(sid)
    if not ids:
        return [it for it in data["items"] if it.get("id") == sid][:1]
    return [it for it in data["items"] if it.get("id") in ids and it.get("status") == "open"]


def wanted(sid: str) -> dict | None:
    """What a Do it on the page starts a Tell for."""
    items = _named(_load(), sid)
    if not items:
        return None
    return cardrepair.item(items, store.read()[0]) if cardrepair.noted(sid) else items[0]


@_alone
def add_suggestions(rows: list[dict], dash: dict) -> int:
    data = _load()
    # A suggestion ended as `kept` (its card's entity came back) is no
    # answer about the idea, so it may be made again if the thing goes for
    # good; every other one already made is not made twice.
    live = [it for it in data["items"] if it.get("status") not in ("kept", "retracted")]
    known = {it["key"] for it in live} | set(data["declined"])
    sections = {s["id"] for f in dash.get("floors") or [] for s in f.get("sections") or []}
    cards = {c["id"]: c.get("entity") or "" for f in dash.get("floors") or []
             for s in f.get("sections") or []
             for g in s.get("groups") or [] for c in g.get("cards") or []}
    kept_cards, kept_secs = kept_ids(data, dash)
    open_now = sum(1 for it in data["items"] if it.get("status") == "open")
    seen_words = [_words(it["title"]) for it in live] + \
        [_words(v.get("title")) for v in data["declined"].values()]
    added = 0
    taken = _taken(data)
    for row in rows or []:
        if not isinstance(row, dict) or open_now >= MAX_OPEN:
            continue
        title = str(row.get("title") or "").strip()[:80]
        change = wording.clip(row.get("change"), 1200)
        if not title or not change:
            continue
        key = _key(title)
        if key in known:
            continue
        moves = [str(x) for x in row.get("moves") or [] if str(x) in sections] if isinstance(row.get("moves"), list) else []
        if (row.get("card") in kept_cards or (row.get("section") in kept_secs and not row.get("card"))
                or kept_secs.intersection(moves)) and _is_change({**row, "title": title, "change": change}):
            continue
        words = _words(title)
        if any(_similar(words, w) for w in seen_words):
            continue
        known.add(key)
        seen_words.append(words)
        item = {"id": _mint_id(taken, time.time()), "key": key, "title": title,
                "why": wording.clip(row.get("why"), WHY_MAX), "change": change,
                "kind": "code" if row.get("kind") == "code" else "dashboard",
                "status": "open", "created": time.time()}
        if row.get("action") in ACTIONS:
            item["action"] = row["action"]
        if row.get("ground") in GROUNDS:
            item["ground"] = row["ground"]
        if row.get("founded"):
            item["founded"] = item["placed"] = True
        if row.get("low_use"):
            item["low_use"] = True
        if isinstance(row.get("lowers"), list):
            item["lowers"] = _ids(row["lowers"])[:20]
        if moves:
            item["moves"] = moves
        if isinstance(row.get("order"), dict):
            item["order"] = {k: row["order"][k] for k in ("now", "after", "moved", "moved_from")}
            # The title stays what a No is remembered by, and brAIn files one
            # suggestion under one text, so a claim is used once.
            if row.get("claim") and row["claim"] not in {it.get("claim") or it["title"] for it in data["items"]}:
                item["claim"] = row["claim"]
            # A Yes is to the order that was shown.
            item["change"] += "\n\nThe order that was shown, first to last: " + "; ".join(row["order"]["after"]) + "."
        if row.get("section") in sections:
            item["section"] = row["section"]
        if row.get("card") in cards:
            item["card"] = row["card"]
            # The entity the card shows rides on brAIn's case, so a "fixing
            # it" answer can end early when that entity reports again.
            if cards[row["card"]]:
                item["entity_id"] = str(cards[row["card"]])[:255]
        data["items"].append(item)
        added += 1
        open_now += 1
    data["items"] = data["items"][-200:]
    _save(data)
    return added


def code_suggestions(reports: list) -> list[dict]:
    """A pass's ``code_reports`` as suggestions of kind ``code``: the
    household is asked whether brAIn should make it on this house's copy of
    Morph (Do it) or only send it as an issue, rather than the model's
    sentence being filed in their name."""
    out = []
    for rep in (reports or [])[:5]:
        if not isinstance(rep, dict) or not str(rep.get("what") or "").strip():
            continue
        what = str(rep["what"]).strip()[:140]
        why = str(rep.get("why") or "").strip()[:400]
        out.append({"kind": "code", "title": what[:80],
                    "why": why or ("A change to Morph itself. brAIn can make it here now, then ask "
                                   "whether to send it to Morph's developers."),
                    "change": f"{what}\n\n{wording.clip(rep.get('detail'), 1100)}"})
    return out


@_alone
def send_code_reports(now: float | None = None) -> int:
    """File every open ``code`` suggestion through brAIn's development loop
    without a press (plan 3.5). Only while the Development loop is on —
    off, nothing leaves this box, and the suggestion keeps its Send. Not
    recorded as the household's answer: nobody was asked, and the learning
    digest must not read the loop's filing as somebody agreeing."""
    if not settings.load()["report_code_issues"]:
        return 0
    import devloop
    now = now or time.time()
    data = _load()
    sent = 0
    for item in data["items"]:
        if item.get("kind") != "code" or item.get("status") != "open":
            continue
        detail = item["change"] + (f"\n\nWhy brAIn suggested it: {item['why']}" if item.get("why") else "")
        devloop.note_fault("Learning", item["title"], detail, source="learning", now=now)
        item.update(status="sent", decided=now, auto_sent=True)
        sent += 1
    if sent:
        _save(data)
    return sent


HOUSE_CARD_TITLE = "Fix the card code {name}"


@_alone
def house_card_broken(name: str, error: str, now: float | None = None) -> bool:
    """A card file in /config/morph/cards failed to load. That code is
    this house's — brAIn wrote it in a Tell — so it is not a fault in
    Morph's code and is not sent to Morph's developers; it comes back to
    the house as a suggestion whose Do it is a Tell that fixes the file.

    A file that breaks again after it was fixed is offered again (a done
    suggestion is reopened); one the household said No to stays quiet, and so
    does another app's, which that app puts back."""
    now = now or time.time()
    name = str(name or "")[:80]
    if name in cardrepair.APP_CARDS:
        log.warning("%s is another app's card and does not load: %s", name, " ".join(str(error or "").split())[:400])
        return False
    error = " ".join(str(error or "").split())[:400]
    title = HOUSE_CARD_TITLE.format(name=name)
    key = _key(title)
    data = _load()
    if key in data["declined"]:
        return False
    why = f"It fails to load in the browser: {error}" if error else "It fails to load in the browser."
    change = (f"The custom card code /config/morph/cards/{name} fails to load in the browser"
              + (f": {error}" if error else "") + ". Fix the file so it loads, keeping what the card is for. "
              "It is this house's card code, not Morph's.")
    item = next((it for it in data["items"] if it.get("key") == key), None)
    if item and item.get("status") in ("open", "doing"):
        item.update(why=why, change=change, card_file=name)
    elif item:
        item.update(status="open", why=why, change=change, created=now, card_file=name)
        for gone in ("snoozed_until", "filed", "withdrawn"):
            item.pop(gone, None)
    else:
        data["items"].append({"id": _mint_id(_taken(data), now), "key": key, "title": title, "why": why,
                              "change": change, "kind": "dashboard", "status": "open", "created": now,
                              "card_file": name})
    _save(data)
    return True


@_alone
def house_card_loaded(name: str, now: float | None = None) -> bool:
    """The panel loaded a card file cleanly that had a "Fix the card code"
    suggestion open: the file is fixed, however it was fixed, so the
    suggestion closes itself rather than asking somebody to fix a working
    card. Answers whether one closed."""
    now = now or time.time()
    key = _key(HOUSE_CARD_TITLE.format(name=str(name or "")[:80]))
    data = _load()
    item = next((it for it in data["items"] if it.get("key") == key
                 and it.get("status") in ("open", "doing")), None)
    if not item or float(item.get("created") or 0) > now:
        return False
    item.update(status="done", decided=now)
    _save(data)
    record_outcome({"kind": "suggestion", "id": item["id"], "verb": "fixed", "title": item["title"], "at": now})
    return True


PHONE_CARD_TITLE = "Fix how the card {name} draws on a phone"


def fault_lines(rows: list) -> list[str]:
    """What a card breaks on a phone, for brAIn: each kind once, with every
    place it was measured and the card rule it breaks (the household's words
    are `cardrepair.faults_said`)."""
    by: dict = collections.OrderedDict()
    for r in rows:
        by.setdefault(r["k"], []).append(r)
    lines = []
    for k, rs in by.items():
        shown = ", ".join(f"“{r['t']}”" + (f" ({r['w']}×{r['h']}px)" if k == "small" else f" ({r['px']}px)" if k == "tiny" else "")
                          for r in rs)
        lines.append(f"{cardrepair.PHONE_FAULTS[k][4]}: {shown} (rule: “{cardrepair.PHONE_FAULTS[k][5]}”)")
    return lines


def clean_faults(faults) -> list[dict]:
    """What a page measured on a card, as `fault_lines` reads it. A row that
    is not one is left out: a page wrote it."""
    rows = []
    for r in faults if isinstance(faults, list) else []:
        t = " ".join(str(r.get("t") or "").split())[:60] if isinstance(r, dict) else ""
        if t and isinstance(r.get("k"), str) and r["k"] in cardrepair.PHONE_FAULTS:
            row = {"k": r["k"], "t": t}
            try:
                if r["k"] == "small":
                    row.update(w=int(r.get("w") or 0), h=int(r.get("h") or 0))
                elif r["k"] == "tiny":
                    row["px"] = round(float(r.get("px") or 0), 1)
            except (TypeError, ValueError, OverflowError):
                continue
            if all(0 <= v < 10_000 for v in list(row.values())[2:]):  # nan is not
                rows.append(row)
    return rows


def phone_card_file(name: str, tag: str):
    """The house's card file a measure is about: named, or the one that
    defines the element ``tag`` (none: a card of Morph's own or of another
    add-on, which is not the house's to fix)."""
    if name:
        return paths.CARDS_DIR / name if cardrepair.CARD_NAME.fullmatch(name) and (paths.CARDS_DIR / name).is_file() else None
    if not cardrepair.TAG_NAME.fullmatch(tag or "") or not paths.CARDS_DIR.is_dir():
        return None
    quoted = r"""['"`]""" + re.escape(tag) + r"""['"`]"""
    texts = []
    for f in sorted(paths.CARDS_DIR.glob("*.js")):
        try:
            texts.append((f, f.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            continue
    for pat in (r"define\(\s*" + quoted, quoted):
        hit = next((f for f, text in texts if re.search(pat, text)), None)
        if hit and cardrepair.CARD_NAME.fullmatch(hit.name):
            return hit
    return None


@_alone
def house_card_faults(name: str, tag: str, faults, now: float | None = None) -> bool:
    """The panel measured a house card at phone width (#2085-#2090): a name
    cut with "…", a Lock button 30px tall, a diagram's labels at 5px over
    its ducts, an entity id Home Assistant renamed. A rule in AGENTS.md
    only shapes the next card brAIn writes, so a card already written goes
    on breaking it; this offers the fix for that one file as a suggestion
    whose Do it is a Tell naming each measured fault and the rule it
    breaks. What is measured is added to an open suggestion. After a fix,
    only a fault not handed over before opens it again, so a fault brAIn's
    change did not clear is never asked for in a loop; a No is kept, and a
    file another app keeps is not the house's to fix.
    Answers whether a suggestion was opened or changed."""
    now = now or time.time()
    f = phone_card_file(str(name or ""), str(tag or ""))
    rows = clean_faults(faults)
    if f is None or not rows or f.name in cardrepair.APP_CARDS:
        return False
    title = PHONE_CARD_TITLE.format(name=f.name)
    key = _key(title)
    data = _load()
    item = next((it for it in data["items"] if it.get("key") == key), None)
    if key in data["declined"] or (item and item.get("status") == "doing"):
        return False
    had = {(x.get("k"), x.get("t")) for x in (item or {}).get("faults") or [] if isinstance(x, dict)}
    new = [r for r in rows if (r["k"], r["t"]) not in had]
    if not new:
        return False
    if item and item.get("status") == "open":
        rows = (item.get("faults") or []) + new
    rows = rows[:16]
    why = "On a phone this card " + cardrepair.faults_said(rows) + "."
    change = (f"Morph measured the custom card code /config/morph/cards/{f.name} as it is drawn at phone width "
              "(390px), and it breaks the card rules in /config/morph/AGENTS.md (“Custom card code”): "
              + "; ".join(fault_lines(rows)) + ". Fix the file so each of these is whole, readable, clear of other words and big enough at 390px, "
              "keeping what the card is for. For an entity id Home Assistant no longer has, find the entity "
              "that replaced it (same device, area or name) and point the card at it, or have the card say "
              "it needs pointing at the new one. It is this house's card code, not Morph's.")
    if item:
        if item.get("status") != "open":
            item.update(status="open", created=now)
            for gone in ("snoozed_until", "filed", "withdrawn", "tell", "decided", "commit"):
                item.pop(gone, None)
        item.update(why=why, change=change, faults=rows, phone_card=f.name)
    else:
        item = {"id": _mint_id(_taken(data), now), "key": key, "title": title, "why": why,
                "change": change, "kind": "dashboard", "status": "open", "created": now,
                "faults": rows, "phone_card": f.name}
        data["items"].append(item)
    if cardrepair.TAG_NAME.fullmatch(str(tag or "")):
        # The element the page drew it as: how the repair case finds the
        # card's title on screen (`cardrepair.places`).
        item["phone_tag"] = str(tag)
    _save(data)
    return True


@_alone
def decide(sid: str, verb: str, note: str = "") -> dict:
    """Not now / No / Send. Do it is `tell.start` with the suggestion's
    change, and calls `mark_doing` once it has an id; on a ``code``
    suggestion the yes is Send, which files it for Morph's own loop."""
    data = _load()
    items = _named(data, sid)
    if not items:
        return {"ok": False, "error": "That suggestion is gone."}
    item = items[0]
    note = str(note or "").strip()[:400]
    if cardrepair.noted(sid):
        if verb not in ("not_now", "no"):
            return {"ok": False, "error": "Unknown answer."}
        _files_answered(data, items, "declined" if verb == "no" else "", note, time.time())
        _save(data)
        return {"ok": True}
    if verb == "send":
        if item.get("kind") != "code":
            return {"ok": False, "error": "Only a problem with Morph itself is sent as an issue."}
        if not settings.load()["report_code_issues"]:
            return {"ok": False, "error": "The Development loop is off in brAIn's ⚙ › Features, so "
                                          "nothing reaches the development repository."}
        import devloop
        # The evidence goes with the change: a report that says only what
        # to do is one nobody can weigh.
        detail = item["change"] + (f"\n\nWhy brAIn suggested it: {item['why']}" if item.get("why") else "")
        devloop.note_fault("Learning", item["title"], detail, source="learning")
        item["status"] = "sent"
        item["decided"] = time.time()
    elif verb == "not_now":
        item["snoozed_until"] = time.time() + SNOOZE_S
    elif verb == "no":
        item["status"] = "declined"
        item["note"] = note
        item["decided"] = time.time()
        data["declined"][item["key"]] = _declined_entry(item, note, time.time())
        _keep(data, item, store.read()[0], "declined", time.time())
        # The reason is not written down as a lesson here. "We watch it at
        # night" under "Hide the camera" is evidence, not a rule; it reaches
        # the next pass in the digest (the outcome below carries it), and
        # becomes a lesson only if it states a rule about the dashboard.
    else:
        return {"ok": False, "error": "Unknown answer."}
    _save(data)
    record_outcome({"kind": "suggestion", "id": sid, "verb": verb, "title": item["title"],
                    "note": note, "at": time.time()})
    return {"ok": True}


@_alone
def mark_doing(sid: str, tell_id: str) -> None:
    data, now = _load(), time.time()
    items = _named(data, sid)
    for item in items:
        item.update(status="doing", tell=tell_id, decided=now)
    _save(data)
    for item in items:
        record_outcome({"kind": "suggestion", "id": item["id"], "verb": "do", "title": item["title"],
                        "tell": tell_id, "at": now})


@_alone
def settle_doing(read_tell) -> None:
    """A suggestion being done is settled by its tell: done, or failed (and
    then offered again, because a run that failed said nothing about the
    idea). A tell whose record is gone can settle nothing any more, so it
    counts as failed."""
    data = _load()
    changed = False
    for it in data["items"]:
        if it.get("status") != "doing":
            continue
        st = read_tell(it.get("tell") or "") or {"phase": "failed"}
        if st.get("phase") == "done":
            it["status"] = "done"
            it["commit"] = st.get("commit") or ""
            if it.get("checks") and data.get("card_rules_asked"):
                # The house's cards were checked against these (cardrules.py).
                data["card_rules"] = data.pop("card_rules_asked")
            changed = True
        elif st.get("phase") == "failed":
            it["status"] = "open"
            it["last_error"] = st.get("say") or ""
            it.pop("filed", None)
            it.pop("withdrawn", None)
            changed = True
    if changed:
        _save(data)


# ------------------------------------------------------ brAIn's one list

# A suggestion is not a list of Morph's own any more (docs/design/
# morph-vision.md §13.1): each open one is FILED as one of brAIn's cases
# (source "morph", kind "opportunity") through brAIn's request queue, and
# its ending — given in Morph, on a phone, in Repairs or in brAIn's Today —
# comes back in brAIn's `cases.json` under `ended_morph`. This file keeps
# what it filed and what it was told, as an index (it is what stops the
# next pass proposing the same thing), never as something drawn.
MORPH_SOURCE = "morph"
# `kept`: brAIn ended a suggestion to remove a card because the thing on it
# reports again after a "fixing it for now" answer — the card stays, and a
# later pass may suggest it again if it goes for good (it is not declined).
# `dismissed`: closed without an answer, so it is not made again and nothing
# is learned from it: no `declined` entry, no keep, no outcome for the pass.
ENDED = ("declined", "dismissed", "sent", "doing", "done", "kept", "retracted")
_SEQ = 0


def _brain_requests_dir():
    return paths.BRAIN_SHARED / "finding-requests"


def _drop_request(body: dict) -> bool:
    """One request into brAIn's queue: a scratch name renamed, a name that
    sorts chronologically (brAIn drains oldest first)."""
    global _SEQ
    d = _brain_requests_dir()
    if not paths.BRAIN_SHARED.is_dir():
        return False
    try:
        d.mkdir(parents=True, exist_ok=True)
        _SEQ += 1
        name = f"{int(time.time() * 1000):015d}-{_SEQ:06d}-morph"
        scratch = d / f".{name}.tmp"
        scratch.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        os.replace(scratch, d / f"{name}.json")
        return True
    except OSError:
        return False


def case_body(item: dict) -> dict:
    """The case brAIn files for one suggestion: the claim is the change in a
    sentence, the ask is the question a person answers in their own words."""
    code = item.get("kind") == "code"
    return {"kind": "morph_case", "action": "file", "key": item["id"], "case_kind": "opportunity",
            "claim": item.get("claim") or item["title"], "detail": item.get("detail") or item.get("why") or "",
            **({"order": item["order"]} if item.get("order") else {}),
            "ask": "Should brAIn change Morph itself for this?" if code else "Should I make this change to the dashboard?",
            "section": item.get("section") or "", "card": item.get("card") or "",
            "entity_id": item.get("entity_id") or "", "via": MORPH_SOURCE}


def layout_only(item: dict, dash: dict) -> bool:
    """A suggestion that only moves or restyles what is on the page (#2049),
    read from its typed fields: a move, or a change in place that touches
    no control and does not rest on what a card shows being gone. Adding or
    removing something, a change to a control and a change to Morph's own
    code are not. A suggestion stored without a typed `action` is not."""
    if not isinstance(item, dict) or item.get("kind") == "code":
        return False
    act = item.get("action")
    if act == "move":
        return True
    return (act == "change" and item.get("ground") not in ("gone", "unavailable")
            and not changes_control(item, dash))


# Defects in this house's own card files — one that does not load
# (`house_card_broken`), one measured breaking the card rules on a phone
# (`house_card_faults`) — are brAIn's own work to repair, not a household
# finding each: the ones whose repair is a choice reach brAIn's list as ONE
# case (#2330), naming the cards as the page titles them, and the ones only
# drawn badly are ONE note on the dashboard (`cardrepair.split`, `listing`);
# a Yes to either is brAIn's own repair (one Tell over every file). Each file
# keeps its suggestion here, as the index of what was measured and what a fix
# closes (`house_card_loaded`).
REPAIR_KEY = cardrepair.KEY


def sync_brain(start_tell=None) -> dict:
    """File what is open and not yet filed; withdraw what ended here; read
    the endings brAIn published and act on them. ``start_tell(item)``
    begins the Tell an accepted suggestion asks for and returns its id.

    A layout-only suggestion (`layout_only`) is never filed: it is about how
    the page looks, not about the house, so it is answered on the dashboard
    (`listing`, the panel's suggestion notes) and stays out of brAIn's
    Findings and Needs you. One filed before is withdrawn."""
    out, accepted = _sync_cases()
    for key, mark in accepted if start_tell else ():
        # The Tell is started between two holds of the store, on what is
        # still open when its turn comes.
        item, ids = _to_start(key)
        tid = start_tell(item) if item else ""
        if item and not tid:
            continue  # could not start: this Yes is read again next time
        out["applied"] += _started(mark, ids, tid)
    return out


def _to_start(key: str) -> tuple[dict | None, list[str]]:
    """What a Yes to one of brAIn's cases starts, and the suggestions it
    settles; None when each has been answered some other way since."""
    data = _load()
    ids = set((data.get("repair") or {}).get("ids") or []) if key == REPAIR_KEY else {key}
    items = [it for it in data["items"] if it.get("id") in ids and it.get("status") == "open"]
    if not items:
        return None, []
    return (cardrepair.item(items, store.read()[0]) if key == REPAIR_KEY else items[0]), [it["id"] for it in items]


@_alone
def _started(mark: str, ids: list[str], tid: str) -> bool:
    """A Yes was acted on: ``ids`` are being done by the Tell ``tid``.
    Answers whether any suggestion took it."""
    data, now = _load(), time.time()
    if mark.startswith(REPAIR_KEY + "@"):
        data["repair"] = data["repair_was"] = {}
    for it in data["items"]:
        if it.get("id") in ids and it.get("status") == "open":
            it.update(status="doing", tell=tid, decided=now, withdrawn=now)
            record_outcome({"kind": "suggestion", "id": it["id"], "verb": "do", "title": it["title"], "tell": tid, "at": now})
    _mark_seen(data, mark)
    _save(data)
    return bool(ids)


def _mark_seen(data: dict, mark: str) -> None:
    data["ended_seen"] = [m for m in data.get("ended_seen") or [] if m != mark][-199:] + [mark]


@_alone
def _sync_cases() -> tuple[dict, list[tuple[str, str]]]:
    """`sync_brain`'s own half: every request filed and every ending read
    but a Yes, which is handed back as (the case's key, its mark)."""
    import rules
    data = _load()
    filed = withdrawn = applied = 0
    now = time.time()
    dash = None
    for it in data["items"]:
        if it.get("status") == "open" and (it.get("rules") and not rules.both_stand(it)
                                           or cardrepair.file_of(it) in cardrepair.APP_CARDS):
            # One of the two has gone some other way, or an older brAIn
            # offered to repair a file another app puts back.
            it.update(status="retracted", decided=now)
        snoozed = float(it.get("snoozed_until") or 0) > now
        local = False
        if it.get("status") == "open" and it.get("kind") != "code":
            if dash is None:
                dash = store.read()[0]
            local = layout_only(it, dash)
            it["layout"] = local
            # A defect in one of the house's card files is asked with the
            # others, in one place (`_sync_repair`, `listing`).
            local = local or bool(cardrepair.file_of(it))
        if it.get("status") == "open" and not it.get("filed") and not snoozed and not local:
            if _drop_request(case_body(it)):
                it["filed"] = now
                filed += 1
        elif it.get("filed") and not it.get("withdrawn") and (
                it.get("status") in ENDED or (it.get("status") == "open" and (snoozed or local))):
            # Answered here — No, Send, Do it, a card that loads again — or
            # snoozed, or only about the page's layout: brAIn's case goes,
            # or it goes on asking about a suggestion the page no longer
            # shows. A snoozed one is filed again when its date comes round.
            if _drop_request({"kind": "morph_case", "action": "withdraw", "key": it["id"], "via": MORPH_SOURCE}):
                withdrawn += 1
                if it.get("status") == "open":
                    it.pop("filed", None)
                else:
                    it["withdrawn"] = now
    feed = paths.read_json(paths.BRAIN_SHARED / "morph" / "cases.json", {}) or {}
    ended = feed.get("ended_morph") if isinstance(feed, dict) else None
    ended = [e for e in ended if isinstance(e, dict)] if isinstance(ended, list) else []
    # What brAIn still lists goes last, where `_mark_seen` never lets it go:
    # an ending forgotten while it is listed would be acted on again.
    listed = {f"{e.get('key') or ''}@{e.get('at')}" for e in ended}
    data["ended_seen"] = sorted(data.get("ended_seen") or [], key=lambda m: m in listed)
    seen = set(data["ended_seen"])
    accepted = []
    for e in ended:
        key = str(e.get("key") or "")
        mark = f"{key}@{e.get('at')}"
        if not key or mark in seen:
            continue
        how = str(e.get("how") or "")
        note = str(e.get("note") or "")[:400]
        if how == "accepted":
            accepted.append((key, mark))
            continue
        seen.add(mark)
        _mark_seen(data, mark)
        if how == "undone":
            taken_back = [m for k, m in accepted if k == key]
            for m in taken_back:  # a Yes nothing was started for yet
                _mark_seen(data, m)
            accepted = [a for a in accepted if a[0] != key]
            if taken_back or _undone(data, key, now):
                applied += 1
            elif _drop_request({"kind": "morph_case", "action": "withdraw", "key": key, "via": MORPH_SOURCE}):
                withdrawn += 1  # being done, or answered here since: nothing left to ask
            continue
        if key == REPAIR_KEY:
            if _repair_ended(data, how, note, now):
                applied += 1
            continue
        it = next((x for x in data["items"] if x.get("id") == key), None)
        if not it or it.get("status") not in ("open",):
            if it:
                it.pop("answered", None)
            continue
        it["answered"] = how
        if how == "kept":
            it.update(status="kept", decided=now, withdrawn=now)
            record_outcome({"kind": "suggestion", "id": key, "verb": "kept", "title": it["title"], "at": now})
        elif how == "declined":
            it.update(status="declined", note=note, decided=now, withdrawn=now)
            data["declined"][it["key"]] = _declined_entry(it, note, now)
            _keep(data, it, store.read()[0], "declined", now)
            record_outcome({"kind": "suggestion", "id": key, "verb": "no", "title": it["title"], "note": note, "at": now})
        elif how == "dismissed":
            it.update(status="dismissed", decided=now, withdrawn=now)
        else:
            # Snoozed or put on To Do: not now, and filed again when it
            # comes back round.
            it["snoozed_until"] = now + SNOOZE_S
            it.pop("filed", None)
            record_outcome({"kind": "suggestion", "id": key, "verb": "not_now", "title": it["title"], "at": now})
        applied += 1
    # Last, so an answer above is about the case as the household read it; a
    # Yes nothing was started for yet still is.
    if all(k != REPAIR_KEY for k, _ in accepted):
        said, gone = _sync_repair(data, now)
        filed, withdrawn = filed + said, withdrawn + gone
    _save(data)
    return {"filed": filed, "withdrawn": withdrawn, "applied": applied}, accepted


def _sync_repair(data: dict, now: float) -> tuple[int, int]:
    """The one repair case: filed while a card file has an open defect that
    takes a choice (`cardrepair.split`), filed again in new words when what it
    says changes, withdrawn when none is left or nothing wrong can be said of
    them. Answers how many requests to file and to withdraw were sent."""
    filed = withdrawn = 0
    files = cardrepair.split(it for it in data["items"] if float(it.get("snoozed_until") or 0) <= now)[0]
    repair = data.get("repair") if isinstance(data.get("repair"), dict) else {}
    body = cardrepair.body(files, store.read()[0]) if files else None
    says = [body["claim"], body["detail"]] if body else []
    if repair.get("filed") and says != repair.get("says"):
        if _drop_request({"kind": "morph_case", "action": "withdraw", "key": REPAIR_KEY, "via": MORPH_SOURCE}):
            withdrawn = 1
            repair = {"ids": repair.get("ids") or []}  # an answer may already be on its way
    if body is not None and not repair.get("filed") and _drop_request(body):
        repair = {"filed": now, "says": says}
        filed = 1
    if repair.get("filed"):
        repair["ids"] = [it["id"] for it in files]
    data["repair"] = repair
    return filed, withdrawn


def _undone(data: dict, key: str, now: float) -> bool:
    """brAIn's Undo put a card back: what its answer did here is taken back
    too, so the next answer is acted on. False where no answer of brAIn's
    (``answered``) is what ended it."""
    was = (data.get("repair_was") or {}) if key == REPAIR_KEY else {}
    ids = was.get("ids") or [key]
    items = [it for it in data["items"] if it.get("id") in ids and it.get("answered")
             and it.get("status") in ("open", "declined", "dismissed")]
    for it in items:
        if it["status"] == "declined":
            data["declined"].pop(it["key"], None)
            data["keeps"] = {k: v for k, v in (data.get("keeps") or {}).items()
                             if (v.get("at"), v.get("title")) != (it.get("decided"), it["title"])}
        if it.pop("answered") != "dismissed":  # which was never recorded
            record_outcome({"kind": "suggestion", "id": it["id"], "verb": "undone", "title": it["title"], "at": now})
        for gone in ("snoozed_until", "withdrawn", "decided", "note"):
            it.pop(gone, None)
        it["status"] = "open"
        if key != REPAIR_KEY:
            it["filed"] = now
    if items and was and not (data.get("repair") or {}).get("filed"):
        data["repair"] = {**was, "filed": was.get("filed") or now}  # brAIn lists it again
    return bool(items)


def _repair_ended(data: dict, how: str, note: str, now: float) -> bool:
    """The household's answer to the repair case, applied to every card
    file it covered: No declines each, anything else is not now, Dismiss
    included: a card that is still broken in a week is asked about again.
    (A Yes starts one Tell over all of them, `_to_start`, and each settles
    by it.)"""
    ids = set((data.get("repair") or {}).get("ids") or [])
    items = [it for it in data["items"] if it.get("id") in ids and it.get("status") == "open"]
    data["repair_was"], data["repair"] = data.get("repair"), {}
    for it in items:
        it["answered"] = how
    _files_answered(data, items, how, note, now)
    return bool(items)


def _files_answered(data: dict, items: list[dict], how: str, note: str, now: float) -> None:
    """No or not now to repairing these card files, from the case or the
    dashboard's note."""
    if how == "declined":
        for it in items:
            it.update(status="declined", note=note, decided=now, withdrawn=now)
            data["declined"][it["key"]] = {"title": it["title"], "note": note, "at": now}
            record_outcome({"kind": "suggestion", "id": it["id"], "verb": "no", "title": it["title"], "note": note, "at": now})
    else:
        for it in items:
            it["snoozed_until"] = now + SNOOZE_S
            if how != "dismissed":  # Dismiss teaches the learning pass nothing
                record_outcome({"kind": "suggestion", "id": it["id"], "verb": "not_now", "title": it["title"], "at": now})


# ----------------------------------------------------------------- lessons

# LEARNED.md has three writers: the household (by hand, or in ⚙ › Dashboard), a
# Tell's `lesson`, and the learning pass, which rewrites the list. Each line
# says which wrote it, because the pass used to replace the whole file and a
# rule somebody typed by hand was one rewrite away from being gone. A line
# with no mark — every line of a file from before the marks — is the
# household's: the safe reading of "nobody said" is that a person did.
# The mark may also name the part of the page the line is about (places.py).
SOURCES = places.SOURCES


def split_lesson(line: str) -> tuple[str, str]:
    """(text, source) of one LEARNED.md line."""
    return places.split_mark(line)[:2]


LESSONS_HEAD = ("# What this household has taught Morph\n\n"
                "Every Tell and every learning pass reads this. Edit it freely — it is yours.\n"
                "Each line ends with who wrote it: (you) the household, (tell) brAIn during a Tell,\n"
                "(learned) Morph's learning pass. A line with no mark is yours, and Morph never\n"
                "rewords or drops a line of yours.\n"
                "A line about one part of the page may name it in its mark: (you: Hall).\n\n")
_BULLET = re.compile(r"^\s*(?:[-*+]|\d{1,3}[.)])\s+")


def _learned_text() -> str:
    """LEARNED.md's text, "" when there is none. It is edited by hand, so a
    file saved in an older encoding is read as that rather than not at all."""
    try:
        raw = paths.LEARNED.read_bytes()
    except OSError:
        return ""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def read_lesson_rows(text: str | None = None) -> list[dict]:
    """The lessons in LEARNED.md (or in ``text``, an earlier version of it),
    however somebody wrote them: a line behind
    any bullet or number, one with none, and an indented line as the rest of
    the one above it. The file is written again from these rows, so a line
    left out here is a rule deleted; only headings and Morph's own opening
    lines are not lessons."""
    ours = {ln.strip() for ln in LESSONS_HEAD.splitlines()}
    ours.add("Rewritten by Morph's learning loop from what was done, declined and undone.")  # the first releases' opening
    lines: list[str] = []
    for ln in (_learned_text() if text is None else text).splitlines():
        words = _BULLET.sub("", ln, count=1).strip()
        if re.match(r"\s*#+(\s|$)", ln) or ln.strip() in ours or not re.search(r"\w", words):
            continue
        if lines and ln[:1].isspace() and not _BULLET.match(ln):
            lines[-1] += " " + words
        else:
            lines.append(words)
    return [places.row(*said) for said in map(places.split_mark, lines) if said[0]]


# A lesson is never shortened: every rewrite of LEARNED.md runs through
# ``_rows_of``, and a cut here (a flat 300, then a cap by writer) left rules
# that stopped mid-sentence. The file is bounded by ``MAX_LESSONS``, not by
# the length of a line.


# A machine-written line is held to a generous length so a runaway one cannot
# bloat every prompt; a household's line and a Tell's are never cut.
LEARNED_CAP = 2000


def _cap_learned(text: str) -> str:
    if len(text) <= LEARNED_CAP:
        return text
    head = text[:LEARNED_CAP]
    stop = max(head.rfind(". "), head.rfind("! "), head.rfind("? "))
    return head[:stop + 1] if stop > 0 else head[:head.rfind(" ")].rstrip(" ,;:") + "…" if " " in head else head


def _rows_of(lessons) -> list[dict]:
    rows = []
    for x in lessons or []:
        if isinstance(x, dict):
            source = str(x.get("source") or "you")
            text, tagged, about = places.split_mark(str(x.get("text") or ""))
            source, about = source if source in SOURCES else tagged, x.get("about") or about
        else:
            text, source, about = places.split_mark(str(x))
        if source == "learned":
            text = _cap_learned(text)
        if text:
            rows.append(places.row(text, source, about))
    return rows


def _row_key(row: dict) -> tuple[str, str]:
    """What makes two lines the same one: the words and the part of the page
    they are about, so one rule may stand for two rooms."""
    return _key(row["text"]), row.get("about", "").casefold()


@_alone
def write_lessons(lessons, commit: bool = True, message: str = "", who: str = "learning") -> None:
    """Write LEARNED.md from lines (marks parsed; an unmarked line is the
    household's) or ``{text, source, about}`` rows. Every line is kept: the list is
    kept short by the learning pass folding and retiring lines it names
    (`merge_pass_lessons`), never by dropping the oldest unseen. Only past
    ``LESSONS_CEILING``, a runaway, does the oldest machine-written line go,
    and the commit names it."""
    import gitrepo
    seen, out = set(), []
    for row in _rows_of(lessons):
        k = _row_key(row)
        if k not in seen:
            seen.add(k)
            out.append(row)
    dropped = []
    while len(out) > LESSONS_CEILING:
        machine = next((i for i, r in enumerate(out) if r["source"] != "you"), None)
        if machine is None:
            break
        dropped.append(out.pop(machine)["text"])
    if dropped:
        log.warning("LEARNED.md over %d lines: dropped the %d oldest machine-written", LESSONS_CEILING, len(dropped))
        message = (message or "Learned: revised what Morph knows about this household") + (
            f"\n\nOver {LESSONS_CEILING} lines, so the oldest machine-written went:\n"
            + "\n".join("- " + t for t in dropped))
    body = LESSONS_HEAD + "".join(f"- {places.marked(r)}\n" for r in out)
    if _learned_text() == body:
        return
    paths.write_text(paths.LEARNED, body)
    paths.hand_to_brain(paths.LEARNED)
    if not commit:
        return
    try:
        gitrepo.commit(message or "Learned: revised what Morph knows about this household", who)
    except Exception:  # noqa: BLE001 — a lesson is still on disk without its commit
        log.warning("could not commit LEARNED.md")


def _past_lessons() -> list[tuple[str, str]]:
    """Every (text, source) LEARNED.md ever held in Morph's history, newest first."""
    import gitrepo
    r = gitrepo._git("log", "-500", "--format=%H", "--", paths.LEARNED.name, check=False)
    out = []
    for sha in r.stdout.split():
        for ln in (gitrepo.file_at(sha, paths.LEARNED.name) or "").splitlines():
            if ln.startswith("- "):
                text, source = split_lesson(ln[2:])
                out.append((text, source))
    return out


# The flat cut that clipped lines before lessons stopped being cut: 300 characters.
OLD_CUT = 300


@_alone
def restore_clipped_lessons() -> list[str]:
    """Once: give back the lines the old flat cut left short. A line is
    taken for cut only when it ends in "…" or is 299-300 characters long;
    it is restored only from an earlier line with the SAME source mark that
    begins with exactly its words (a "…" cut fell on a word boundary, so the
    fuller line must go on at one) and is longer. A line a person shortened
    on purpose is never touched, and nothing is written that was not once
    there. Returns the restored lines' openings (for the log and the commit)."""
    marker = paths.DATA / "lessons-restored"
    if marker.exists():
        return []
    rows, restored = read_lesson_rows(), []
    try:
        past = _past_lessons()
    except Exception:  # noqa: BLE001 — no history now: try again at the next start
        log.warning("could not read LEARNED.md history", exc_info=True)
        return []
    for i, row in enumerate(rows):
        t = row["text"]
        ellipsis = t.endswith("…")
        if not (ellipsis or OLD_CUT - 1 <= len(t) <= OLD_CUT):
            continue
        base = t.rstrip("…").rstrip()
        if not base:
            continue
        def goes_on(p: str) -> bool:
            if len(p) <= len(base) or not p.startswith(base):
                return False
            return not ellipsis or not (p[len(base)].isalnum() and base[-1].isalnum())
        best = max((p for p, src in past if src == row["source"] and goes_on(p)), key=len, default="")
        if not best:
            continue
        k = _key(best)
        if any(j != i and _key(o["text"]) == k for j, o in enumerate(rows)):
            continue
        row["text"] = best
        restored.append(base[:60])
    try:
        paths.DATA.mkdir(parents=True, exist_ok=True)
        marker.write_text(f"{len(restored)} restored\n", encoding="utf-8")
    except OSError:
        pass
    if restored:
        log.info("restored %d clipped LEARNED.md lines from history: %s", len(restored), "; ".join(restored))
        write_lessons(rows, message="Learned: restored %d clipped lines from history\n\n%s" % (
            len(restored), "\n".join("- " + x + "…" for x in restored)))
    return restored


@_alone
def add_lesson(text: str, source: str = "tell", replaces: str = "", about: str = "") -> None:
    """Append a line. ``replaces``: a machine-written line that starts with
    these words is the same lesson said earlier (a figure that has moved
    since), and the new line takes its place instead of standing beside it.
    A line with the same words that is already about ``about``, or about the
    whole page, is that lesson."""
    body, _ = split_lesson(text)
    if not body:
        return
    rows = read_lesson_rows()
    if replaces:
        rows = [r for r in rows if r["source"] == "you" or not r["text"].startswith(replaces)]
    if any(_key(r["text"]) == _key(body) and (not about or r.get("about", "") in ("", about)) for r in rows):
        return
    write_lessons(rows + [places.row(body, source if source in SOURCES else "tell", about)])


def _norm(text: str) -> str:
    return " ".join(_WORD.findall(str(text or "").lower()))


def _evidenced(evidence, notes) -> bool:
    """Whether a NEW lesson has what it needs: two separate pieces of
    evidence, or one reason a person actually typed (checked against the
    reasons in the digest, so a model cannot invent one)."""
    items = [str(e).strip() for e in (evidence or []) if str(e).strip()] if isinstance(evidence, list) else []
    if len({_norm(e) for e in items if _norm(e)}) >= 2:
        return True
    said = [_norm(n) for n in notes or [] if _norm(n)]
    for e in items:
        if e.lower().startswith("note:"):
            quoted = _norm(e[5:])
            if quoted and any(quoted in n or n in quoted for n in said):
                return True
    return False


@_alone
def merge_pass_lessons(returned, notes=(), retire=(), sent=None, dash=None) -> dict:
    """A pass's answer about the lessons, merged under rules the prompt
    states and this enforces:

    * a line the pass does not mention is kept: only a line it names goes,
      folded into one of its lines (`replaces`) or retired with a reason
      (`retire`), so a list of any length is read and none is dropped
      unseen (#2413);
    * a (you) line is kept exactly as written: never folded or retired, and
      a pass line that rewords one is dropped rather than added beside it;
    * a NEW line needs evidence (`_evidenced`), or it is not written; a fold
      of two or more existing lines carries theirs.

    Numbers are the ones the pass was shown (``sent``, the rows the prompt
    listed), resolved by the line's words, so a line added or edited while
    the pass ran is never the one a number takes away. Answers what changed,
    for the pass's note and the commit."""
    current = read_lesson_rows()
    shown = sent if sent is not None else current
    numbered = {i: _row_key(r) for i, r in enumerate(shown, 1) if isinstance(r, dict)}
    by_key = {_row_key(r): r for r in current}
    said = {k for k, _ in by_key}
    yours = [r for r in current if r["source"] == "you"]
    your_words = [_words(r["text"]) for r in yours]

    def machine(n) -> tuple:
        try:
            k = numbered.get(int(n), ())
        except (TypeError, ValueError):
            return ()
        r = by_key.get(k)
        return k if r and r["source"] != "you" else ()

    gone: dict[tuple, str] = {}
    for item in retire or []:
        if not isinstance(item, dict):
            continue
        k, why = machine(item.get("n")), " ".join(str(item.get("why") or "").split())
        if k and why:
            gone[k] = why
    retired_n = len(gone)
    new: list[dict] = []
    folded = 0
    unsupported = 0
    for item in returned or []:
        if isinstance(item, dict):
            text, evidence, replaces = item.get("text"), item.get("evidence"), item.get("replaces")
            about = places.resolve(item.get("about"), dash or {})
        else:
            text, evidence, replaces, about = item, None, None, ""
        body, _ = split_lesson(str(text or ""))
        k = _key(body)
        if not body or k in said:
            continue  # already on the list (or a repeat): kept as it is
        if any(_similar(_words(body), w) for w in your_words):
            continue  # a rewording of a household line: theirs stands as written
        parts = {m for m in (machine(n) for n in (replaces if isinstance(replaces, list) else [])) if m}
        if len(parts) < 2 and not _evidenced(evidence, notes):
            unsupported += 1
            continue
        theirs = {by_key[m].get("about", "") for m in parts}
        about = about or (theirs.pop() if len(theirs) == 1 else "")
        fresh = [m for m in parts if m not in gone]
        for m in fresh:
            gone[m] = "folded into: " + body[:120]
        folded += len(fresh)
        said.add(k)
        new.append(places.row(_cap_learned(body), "learned", about))
    rows = [r for r in current if _row_key(r) not in gone] + new
    retired = [f"- {by_key[k]['text']} ({why})" for k, why in gone.items()]
    write_lessons(rows, message=("Learned: revised what Morph knows about this household"
                                 + ("\n\nRetired or folded:\n" + "\n".join(retired) if retired else "")))
    return {"added": len(new), "unsupported": unsupported, "retired": retired_n, "folded": folded}


# --------------------------------------------------------------- the digest

def _bucket(hour: int) -> str:
    return ("night" if hour < 6 else "morning" if hour < 12 else
            "afternoon" if hour < 18 else "evening" if hour < 23 else "night")


def _when(iso) -> float:
    """A Home Assistant timestamp in epoch seconds, or 0."""
    try:
        return datetime.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _is_down(st: dict | None) -> bool:
    """Unavailable now: no state at all (a disabled entity the registry
    still has) or `unavailable`. `unknown` is not: a button never pressed
    and a sensor between readings are `unknown` and still work."""
    return st is None or st.get("state") == "unavailable"


def track_down(data: dict, dash: dict, states: dict | None, now: float | None = None) -> None:
    """When each entity a card shows went away, kept across passes in the
    suggestions file (`down_since`). Home Assistant's `last_changed` starts
    again at every restart, so it only seeds the first sighting; an entity
    seen working again starts over. With no live read nothing is changed."""
    if not states:
        return
    now = now or time.time()
    down = data.get("down_since") if isinstance(data.get("down_since"), dict) else {}
    shown = {e for fl in dash.get("floors") or [] for sec in fl.get("sections") or []
             for g in sec.get("groups") or [] for c in g.get("cards") or [] for e in card_entities(c)}
    out = {}
    for e in shown:
        st = states.get(e)
        if _is_down(st):
            seen = _when((st or {}).get("last_changed")) or now
            out[e] = min(float(down.get(e) or now), seen, now)
    data["down_since"] = out


def digest(dash: dict, now: float | None = None, states: dict | None = None,
           registry: dict | None = None, down_since: dict | None = None) -> dict:
    """What the learning pass reads. ``states`` is the live read of Home
    Assistant and ``registry`` its entity registry (entity id → name), the
    two things a removal is checked against; ``down_since`` is
    `track_down`'s record of when each entity went away."""
    now = now or time.time()
    down_since = down_since or {}
    rows = usage(now - WINDOW_S)
    # Every card on the page, where it sits now, and every entity it shows
    # (its list's and a hosted card's included): a press is credited to a
    # card, and a section's count is the sum of its cards', so the two agree.
    home: dict[str, str] = {}
    showing: dict[str, list[str]] = collections.defaultdict(list)
    for fl in dash.get("floors") or []:
        for sec in fl.get("sections") or []:
            for g in sec.get("groups") or []:
                for c in g.get("cards") or []:
                    home[c["id"]] = sec["id"]
                    for e in dict.fromkeys(card_entities(c) + _shown_entities(c)):
                        showing[e].append(c["id"])
    by_card = collections.Counter()
    when = collections.defaultdict(collections.Counter)
    kinds = collections.Counter()
    unmatched = collections.Counter()
    days = set()
    for r in rows:
        card, sec = str(r.get("card") or ""), str(r.get("section") or "")
        if card not in home:
            # A press the panel could not tie to a card (a scene row, a
            # hosted card's own control, from before it learned to), or
            # tied to a card since removed, still names the entity it acted
            # on: it counts toward the card showing that, the one in the
            # section it was pressed in first.
            cands = showing.get(str(r.get("detail") or ""), [])
            card = next((c for c in cands if home[c] == sec), cands[0] if cands else "")
        if card:
            by_card[card] += 1
            try:
                when[home[card]][_bucket(int(r.get("hour") or 0))] += 1
            except (TypeError, ValueError):
                pass  # a row with no readable hour still counts as a use, just not by time of day
        elif r.get("kind") in PRESS_KINDS:
            unmatched[r["kind"]] += 1
        kinds[r.get("kind") or "?"] += 1
        days.add(time.strftime("%Y-%m-%d", time.localtime(float(r.get("ts") or 0))))
    by_section = collections.Counter()
    for card, n in by_card.items():
        by_section[home[card]] += n
    cards, order = [], []
    for fl in dash.get("floors") or []:
        for i, sec in enumerate(fl.get("sections") or []):
            order.append({"floor": fl["title"], "section": sec["id"], "title": sec["title"],
                          "position": i + 1, "uses": by_section.get(sec["id"], 0),
                          "when": dict(when.get(sec["id"]) or {})})
            for g in sec.get("groups") or []:
                for c in g.get("cards") or []:
                    ent = c.get("entity") or ""
                    ents = card_entities(c)
                    st = (states or {}).get(ent) if ent else None
                    # Gone: Home Assistant has none of the card's entities,
                    # in its states or its registry. Without a registry read
                    # nothing is called gone: a disabled entity has no state.
                    missing = bool(ents and states and registry
                                   and all(e not in states and e not in registry for e in ents))
                    down = bool(ents and states and all(_is_down(states.get(e)) for e in ents))
                    row = {"id": c["id"], "section": sec["id"], "type": c["type"], "entity": ent,
                           "uses": by_card.get(c["id"], 0),
                           "unavailable": down, "missing": missing,
                           "label": str(c.get("name") or ((st or {}).get("attributes") or {}).get("friendly_name")
                                        or (registry or {}).get(ent) or "")[:80]}
                    if down and not missing:
                        # The card is dead since the last of its entities went.
                        since = max(float(down_since.get(e) or now) for e in ents)
                        row.update(down_since=since, down_days=int((now - since) // 86400))
                    cards.append(row)
    out = outcomes(now - WINDOW_S)
    tells = [o for o in out if o.get("kind") == "tell"]
    undone = {o.get("id") for o in out if o.get("kind") == "undo"}
    import gitrepo
    for t in tells:
        if t.get("commit") and t["id"] not in undone and gitrepo.is_reverted(t["commit"]):
            undone.add(t["id"])
    shown = []
    for t in tells[-30:]:
        row = {"asked": t.get("text"), "phase": t.get("phase"), "undone": t.get("id") in undone}
        if row["undone"] and t.get("commit"):
            # What was rejected, read off the commit: "undone" alone says a
            # person did not keep something, not what it was.
            row["rejected"] = rejected_change(t.get("base") or "", t["commit"])
        shown.append(row)
    sugg = []
    for o in (o for o in out if o.get("kind") == "suggestion"):
        if o.get("verb") == "undone":  # the answer before it was taken back
            for i in [i for i, s in enumerate(sugg) if s.get("id") == o.get("id")][-1:]:
                del sugg[i]
        else:
            sugg.append(o)
    log = usage_log(now - WINDOW_S)
    log["sentence"] = LOG_SENTENCES[log["state"]]
    return {
        "days_with_use": len(days), "events": len(rows), "by_kind": dict(kinds), "log": log,
        "sections": order, "cards": cards,
        # Presses no card on the page could be credited with, by kind.
        "unmatched": dict(unmatched),
        "never_used": [c["id"] for c in cards if not c["uses"]] if len(days) >= 7 and log["state"] == "ok" else [],
        # What a removal may be proposed for (`removal_why`).
        "dead": [c["id"] for c in cards if c["missing"]
                 or (c["unavailable"] and now - c.get("down_since", now) >= DEAD_AFTER_S)],
        "missing": [c["id"] for c in cards if c["missing"]],
        "tells": shown,
        "suggestions": [{"title": o.get("title"), "verb": o.get("verb"), "note": o.get("note", "")}
                        for o in sugg][-30:],
        # Totals and the newest stamp, for the fingerprint: the lists above
        # are capped at 30, so their lengths stop moving once a house has
        # been answering for a while.
        "outcomes_total": len(out),
        "last_outcome_at": max((float(o.get("at") or 0) for o in out), default=0.0),
    }


def rejected_change(base: str, commit: str) -> list[str]:
    """What an undone Tell changed on the dashboard, in a person's words."""
    import dashdiff
    import gitrepo
    try:
        new_text = gitrepo.file_at(commit, "dashboard.yaml")
        if new_text is None:
            return []
        old_text = gitrepo.file_at(base, "dashboard.yaml") if base else None
        old = store.load_text(old_text)[0] if old_text is not None else store.empty()
        return dashdiff.describe_change(old, store.load_text(new_text)[0])[:4]
    except Exception:  # noqa: BLE001 — evidence is best-effort; a pass runs without it
        return []


def fingerprint(d: dict) -> str:
    """What has to change for a pass to be worth running."""
    # Uses are counted in steps: the log grows with every tap, and a pass keyed
    # on the exact count ran every interval for any house that is lived in,
    # re-asking a question the last twenty-four hours had barely changed.
    # Answers are counted by their total and newest stamp, never by the
    # length of a list capped at 30 (which stops moving at 30).
    total = d.get("outcomes_total", len(d.get("tells") or []) + len(d.get("suggestions") or []))
    last = d.get("last_outcome_at", 0)
    dead = ",".join(sorted(d.get("dead") or []))
    return _key(f"{d['events'] // EVENT_STEP}|{total}|{last}|{dead}")


AGENTS_SECTIONS = ("## The design rules", "### Card types Morph draws itself")


def design_rules() -> list[str]:
    """AGENTS.md's design rules and its card-type table, handed to the pass
    as text: a read-only task has no file access (brAIn denies Read for
    that scope), so telling it to "read AGENTS.md" asked for something it
    could never do — and a pass that does not know which card types exist
    suggests cards Morph cannot draw."""
    try:
        text = paths.AGENTS.read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for heading in AGENTS_SECTIONS:
        start = text.find(heading)
        if start < 0:
            continue
        level = heading.split(" ", 1)[0]
        ends = [i for i in (text.find("\n## ", start + 5), text.find(f"\n{level} ", start + 5)) if i > 0]
        body = text[start:min(ends) if ends else None].strip()
        out += [body, ""]
    return out


def _compact(obj) -> str:
    import json
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def fit(items: list, limit: int, noun: str, newest: bool = False) -> str:
    """``items`` as compact JSON, as many WHOLE items as fit in ``limit``,
    then a line saying how many were left out. Slicing the serialised text
    cut an item mid-token, which reads as broken JSON rather than as "there
    is more"; ``newest`` keeps the end of the list rather than the start."""
    order = list(reversed(items)) if newest else list(items)
    kept, size = [], 2
    for it in order:
        s = _compact(it)
        if size + len(s) + 1 > limit:
            break
        kept.append(it)
        size += len(s) + 1
    if newest:
        kept.reverse()
    cut = len(items) - len(kept)
    return _compact(kept) + (f"\n({cut} more {noun} not shown{', the oldest' if newest else ''}.)" if cut else "")


# The dashboard's YAML is handed to a pass whole only while it is this small.
# A larger file was cut to its first lines (#2414), and a pass that saw the
# top rooms only could not hold the design rules to the rest; it gets the
# outline below instead, which is never cut. Acting on a suggestion is a Tell,
# and a Tell is handed the full YAML of the card or section it names
# (`tell.target_yaml`), so the outline is what a pass decides from.
YAML_WHOLE = 16000
_CARD_KEYS = ("id", "type", "entity", "entities", "name", "card", "options", "cards")


def _q(text) -> str:
    return "“" + " ".join(str(text or "").split()) + "”"


def _scalar(v) -> bool:
    return isinstance(v, (str, int, float, bool)) and len(str(v)) <= 60


def yaml_block(text: str) -> list[str]:
    """The dashboard's own YAML when it is small enough to read whole, and
    otherwise a line saying why it is not here: never a cut file."""
    text = (text or "").rstrip("\n")
    if len(text) <= YAML_WHOLE:
        return ["The dashboard as it is now (dashboard.yaml, whole):", "```yaml", text, "```"]
    return [f"dashboard.yaml is {text.count(chr(10)) + 1} lines, too long to include here; the outline "
            "above lists every card in it. Name the card or section each suggestion is about in "
            "`card` or `section`: if a person presses Do it, the change is handed to brAIn with that "
            "card's or section's full YAML."]


def outline(dash: dict, d: dict, kept: set | frozenset = frozenset()) -> list[str]:
    """Every floor, section, group and card of the dashboard, one line each,
    with what the digest knows of it (uses, unavailable, gone). Whole at any
    size: a line per card is what lets a pass check every room."""
    cards = {c["id"]: c for c in d.get("cards") or []}
    secs = {s["section"]: s for s in d.get("sections") or []}
    dead = set(d.get("dead") or [])
    page = {k: v for k, v in dash.items() if k != "floors"}
    out = ["page " + _compact(page)] if page else []
    for fl in dash.get("floors") or []:
        out.append(f"floor {fl.get('id', '')} {_q(fl.get('title'))}"
                   + (" (no heading)" if fl.get("heading") is False else ""))
        for sec in fl.get("sections") or []:
            info = secs.get(sec.get("id"), {})
            bits = [f"position {info['position']}"] if info.get("position") else []
            bits += [f"{k} {_compact(sec[k]) if not isinstance(sec[k], str) else sec[k]}"
                     for k in sec if k not in ("id", "title", "groups") and _scalar(sec[k])]
            if "uses" in info:
                bits.append(f"taps {info['uses']}" + (f" {_compact(info['when'])}" if info.get("when") else ""))
            out.append(f"  section {sec.get('id', '')} {_q(sec.get('title'))} · " + ", ".join(bits))
            for g in sec.get("groups") or []:
                head = "    group " + (_q(g["label"]) if g.get("label") else "(no label)")
                if g.get("note"):
                    head += f" note {_q(g['note'])}"
                if g.get("when"):
                    head += f" shown when {_compact(g['when'])}"
                out.append(head)
                for c in g.get("cards") or []:
                    t = str(c.get("type") or "")
                    hosted = c.get("card") if isinstance(c.get("card"), dict) else None
                    if hosted and hosted.get("type"):
                        t += f"({hosted['type']})"
                    parts = [str(c.get("id") or ""), t]
                    ents = list(dict.fromkeys(_shown_entities(c)))
                    if ents:
                        parts.append(" ".join(ents))
                    if c.get("name"):
                        parts.append(f"name {_q(c['name'])}")
                    extra = [f"{k}={c[k]}" for k in c if k not in _CARD_KEYS and _scalar(c[k])]
                    extra += [k for k in c if k not in _CARD_KEYS and not _scalar(c[k])]
                    if isinstance(c.get("options"), dict) and c["options"]:
                        extra.append("options: " + ",".join(map(str, c["options"])))
                    if extra:
                        parts.append(" ".join(extra))
                    row = cards.get(c.get("id"))
                    if c.get("id") in kept:
                        parts.append("kept as it is")
                    elif row:
                        st = [f"taps {row['uses']}"]
                        if row.get("missing"):
                            st.append("gone from Home Assistant")
                        elif row.get("unavailable"):
                            st.append(f"unavailable {row.get('down_days', 0)} days")
                        if row["id"] in dead:
                            st.append("may be removed")
                        parts.append(", ".join(st))
                    out.append("      card " + " · ".join(p for p in parts if p))
    return out


def build_prompt(d: dict, dash_text: str, lessons, declined: dict,
                 items: list[dict] | None = None, keeps: dict | None = None,
                 dash: dict | None = None, kept: set | frozenset = frozenset()) -> str:
    import json
    pending = [it["title"] for it in items or [] if it.get("status") in ("open", "doing")]
    finished = [it["title"] for it in items or [] if it.get("status") in ("done", "sent")]
    marked = [f"L{i}. {places.marked(r)}" if isinstance(r, dict) else f"L{i}. {r}"
              for i, r in enumerate(lessons or [], 1)]
    # Only the lines the pass may fold or retire count toward the limit: a
    # household's line is kept whatever it answers, so a list long with
    # those alone is no reason to ask it to shorten anything.
    changeable = sum(r["source"] != "you" for r in _rows_of(lessons))
    lines = [
        "MORPH · learning pass. Morph is this house's dashboard. You are improving the DASHBOARD —",
        "its layout, its cards, what is on it and where — from how the household actually uses it.",
        "Learning about the house itself is brAIn's job elsewhere; do not suggest automations,",
        "helpers, renames or other changes to Home Assistant here.",
        "You may LOOK at the house with your read-only Home Assistant tools (this run has no file",
        "access; everything you need from Morph's files is below). You must NOT change anything —",
        "every suggestion waits for a person to press Do it, and then it is handed back to you as",
        "an ordinary request.",
        "",
        *design_rules(),
        "Presses over the last 30 days (counts only):",
        json.dumps({k: d[k] for k in ("days_with_use", "events", "by_kind")}),
        *([(d.get("log") or {}).get("sentence")] if (d.get("log") or {}).get("sentence") else []),
        "These count taps and nothing else. Glancing at a card as the page scrolls by, and keeping a",
        "control available on the page for when it is needed, are uses too, and no count records",
        "them: a card tapped rarely or never is not a card used rarely or never. Never suggest",
        "moving, hiding, removing, folding, shrinking or demoting a card, group or section, or",
        "moving it lower, because it was tapped rarely or never, and never cite a design rule for a",
        "change whose real reason is that: something rarely tapped is moved, taken away or made",
        "smaller only because the household asked for it or what it shows is gone. Tap counts are",
        "not a ground for any change that takes something away or makes it less prominent.",
        *(["The household has already said No to taking away or lowering something they rarely tap:",
           "do not offer that kind of change again, reworded or on another card or section."]
          if declined_low_use({"declined": declined, "items": items or []}, d, dash or {}) else []),
        "Never suggest removing or hiding a card that",
        "holds a control (lights, a lights group, switches, locks, covers, fans, a thermostat, media,",
        "scenes), nor a group or section with one in it, even while it is unavailable. The only",
        "cards that may be removed are those listed below as gone or long unavailable; the",
        "household is asked first, and Morph says how long it has been unavailable.",
        "A move (any reorder) rests on one of two things and nothing else: a numbered design rule",
        "above that the page breaks now (`ground` layout, its number in `rule`), or a change the",
        "household asked brAIn for by hand below (`ground` asked, their words copied into `quote`).",
        "A new order rests on a rule only when that rule says where a thing goes (5, 6, and 7 for one",
        "kind together) and the order follows it better; `ground` alike is for one the other rooms",
        "have already (Off last in a row of scenes). Morph checks each and writes the reason the",
        "household sees; one with none is not shown. Never change a card that holds a control, or a section with one, because of",
        "how it was used (trimming a lights group to the lights that were pressed takes the others",
        "away): a change in place to a control rests on the same two things as a move (its rule",
        "number or the household's quote), or on its card being gone or long unavailable, and Morph",
        "writes the reason the household sees from what it checked. A change to a control also says",
        "what the control looks like and does now in `before` and after the change in `after`, in",
        "plain words to the household; one without both is not shown. When all that changes is the",
        "order of what a card, group or section lists, give every id of that list in its new order in",
        "`order` too, and only the two lists of names in `before` and `after`: Morph draws both orders",
        "whole. A change that does more says so in all of them. In `title` and `why` name only",
        "what moves (\"Move the evening scene up\"), never what it goes after. Say what each suggestion does",
        "in `action`, what it rests on in `ground`, for a move every section it reorders in `moves`",
        "in their new order (top first), and in `lowers` every card or section it folds, shrinks,",
        "hides or takes away (empty when it lowers nothing).",
        "",
        "The dashboard, every floor, section, group and card in order, one line each (a card: id,",
        "type, the entities it shows, its name, the keys it sets, then its taps in 30 days and",
        "whether what it shows is unavailable, gone, or may be removed: whole days every entity",
        "it shows has been unavailable, or Home Assistant no longer has them):",
        *outline(dash or {}, d, kept),
        "",
        *([f"{len(d['never_used'])} cards nobody has tapped in a month (taps 0 above); they may still "
           "be read at a glance every day."] if d["never_used"] else []),
        *([f"{sum(d['unmatched'].values())} presses could not be tied to any card on the page "
           f"({_compact(d['unmatched'])}), so a card at taps 0 may still have been pressed."]
          if d.get("unmatched") else []),
        f"Only a card marked \"may be removed\" may be proposed for removal (Home Assistant no longer "
        f"has what it shows, or it has been unavailable for {DEAD_AFTER_S // 86400} days or more).",
        "",
        "Changes people asked brAIn for, whether they were then UNDONE, and for an undone one what",
        "it had changed on the dashboard (`rejected`):",
        fit(d["tells"], 4000, "changes", newest=True),
        "",
        "How earlier suggestions were answered (do / not_now / no, with the reason when one was typed):",
        fit(d["suggestions"], 4000, "answers", newest=True),
        "",
        "Never suggest these again — they were declined:",
        json.dumps([v.get("title") for v in declined.values()][-60:], ensure_ascii=False),
        "",
        "The household chose to keep these exactly as they are (a card, or a section's place and",
        "presence). Do not propose removing, hiding, moving or reordering them, reworded or not:",
        json.dumps(sorted({v.get("title") or k for k, v in (keeps or {}).items()})[-60:], ensure_ascii=False),
        "",
        "Already waiting for an answer, or snoozed (do not suggest them again, reworded or not):",
        json.dumps(pending[-30:], ensure_ascii=False),
        "Already done or sent (the dashboard reflects them; suggest only what is still missing):",
        json.dumps(finished[-30:], ensure_ascii=False),
        "",
        f"Lessons so far (LEARNED.md), all {len(marked)} of them, numbered. Each ends with who wrote",
        "it: (you) the household, (tell) brAIn during a Tell, (learned) an earlier pass; a name after",
        "that is the one part of the page the line is about. A (you) line",
        "is kept exactly as written whatever you answer: never fold, retire or reword it.",
        *marked,
        *([f"{changeable} of them are (tell) or (learned) lines, more than {MAX_LESSONS}: fold those that "
           "say the same thing and retire the ones the evidence no longer holds, so the list stays "
           "short enough to follow."]
          if changeable > MAX_LESSONS else []),
        "",
        *yaml_block(dash_text),
        "",
        f"Answer with at most {MAX_SUGGESTIONS} dashboard suggestions, each backed by the evidence",
        "above (a card whose entity Home Assistant no longer has; something the household keeps",
        "asking for by hand that could be one tap on the dashboard; a part that breaks a design",
        "rule). Fewer is better than weak; none is a fine answer. `change` is the",
        "exact instruction you would want to be handed.",
        "",
        "Then revise the lessons. A line you do not mention is kept as it is, so answer only what",
        "changes: in `lessons` a NEW line, or one line that folds two or more lines saying the same",
        "thing (their numbers in `replaces`); in `retire` a line the evidence now contradicts, with",
        "its number and why. A NEW lesson needs evidence — at least two separate things above that point to",
        "it (two undone changes, an undo and a decline) or one reason a person typed — listed in its",
        "`evidence`, a person's reason quoted as `note: <their words>`. A lesson without that is not",
        "written. A reason given for a decline is evidence; it is a lesson only if it states a rule",
        "about the dashboard. One that holds for a single card, section or type of card says so in",
        "`about`. Lessons are rules about how THIS household wants its dashboard to look",
        "and behave; a fact about the house (what a device is, who uses a room) is not a lesson.",
        "Two lines that say opposite things about the same thing go in `conflicts` by number, and you",
        "change neither: the household is asked once which one holds.",
        "",
        "Put a problem that needs Morph's own code changed (not this dashboard) in code_reports, with",
        "its evidence in `why`; the household can have brAIn make it on this house's copy of Morph,",
        "or send it as an issue, so say plainly what should change.",
    ]
    return "\n".join(lines)


def state() -> dict:
    return paths.read_json(paths.LEARN_STATE, {}) or {}


def _set_state(**kw) -> None:
    with _STATE_LOCK:
        st = state()
        st.update(kw)
        paths.write_json(paths.LEARN_STATE, st)


def due(now: float | None = None) -> bool:
    now = now or time.time()
    s = settings.load()
    if not s["learning"]:
        return False
    return now - float(state().get("last_pass") or 0) >= s["learning_hours"] * 3600


@_alone
def _judged(dash: dict, states: dict | None) -> dict:
    """The suggestions as a pass finds them, with what the house did since
    the last one written down."""
    data = _load()
    track_down(data, dash, states)
    record_reverted(data, dash)
    record_declined_moves(data, dash)
    retract_unfounded(data)
    _save(data)
    return data


def _prepare(states: dict | None, pressed: bool, registry: dict | None) -> dict:
    """What a pass asks brAIn, and what its answer is judged against; or
    ``skipped`` and why."""
    dash, _, text = store.read()
    data = _judged(dash, states)
    d = digest(dash, states=states, registry=registry, down_since=data.get("down_since"))
    kept_cards, kept_secs = kept_ids(data, dash)
    # What the household chose to keep is not shown as dead or unused.
    for k in ("dead", "never_used"):
        d[k] = [c for c in d[k] if c not in kept_cards]
    d["cards"] = [c for c in d["cards"] if c["id"] not in kept_cards]
    fp = fingerprint(d)
    st = state()
    if not pressed and fp == st.get("fingerprint"):
        _set_state(last_pass=time.time(), last_note="Nothing new to learn from since the last pass.")
        return {"skipped": "unchanged"}
    sent = read_lesson_rows()
    prompt = build_prompt(d, text, sent, data["declined"], data["items"], data.get("keeps"),
                          dash=dash, kept=kept_cards)
    # What the page calls each entity, for a suggestion that shows an order.
    d["names"] = {e: (st.get("attributes") or {}).get("friendly_name") for e, st in (states or {}).items()
                  if isinstance(st, dict)}
    return {"prompt": prompt, "d": d, "dash": dash, "data": data, "sent": sent, "fp": fp}


def _finish(asked: dict, res: dict) -> dict:
    """What a pass's answer comes to: suggestions, lessons and a note."""
    import devloop
    import rules
    d, dash = asked["d"], asked["dash"]
    obj, rtext, err = brain.answer_data(res)
    if err or not isinstance(obj, dict):
        note = rtext[:300] if err else "brAIn's answer could not be read."
        _set_state(running="", last_note=note)
        # A run that failed (signed out, paused, out of time) is brAIn's
        # weather; only an answer that came back unreadable is the two
        # halves' contract failing, which is Morph's to fix.
        if not err:
            devloop.note_fault("Learning", "brAIn's answer to a learning pass could not be read",
                               rtext[:800])
        return {"error": err or "unreadable"}
    rows = [r for r in (obj.get("suggestions") or []) if isinstance(r, dict)]
    rows = proposals(rows, d, dash, asked["data"])
    added = add_suggestions(rows + code_suggestions(obj.get("code_reports")), dash)
    # Morph's own code problems go with the pass (plan 3.5).
    send_code_reports()
    merged = {"unsupported": 0}
    returned = obj.get("lessons") if isinstance(obj.get("lessons"), list) else []
    retire = obj.get("retire") if isinstance(obj.get("retire"), list) else []
    if returned or retire:
        notes = [s.get("note") for s in d["suggestions"] if s.get("note")]
        merged = merge_pass_lessons(returned, notes, retire, asked["sent"], dash)
    clashes = rules.ask_about(obj.get("conflicts"), asked["sent"])
    note = f"Learned from {d['events']} uses; {added} new suggestion{'s' if added != 1 else ''}."
    if merged.get("retired") or merged.get("folded"):
        note += (f" Lessons: {merged.get('folded', 0)} folded into fewer lines, "
                 f"{merged.get('retired', 0)} retired.")
    if merged["unsupported"]:
        note += (f" {merged['unsupported']} new lesson{'s' if merged['unsupported'] != 1 else ''} "
                 "without enough evidence left out.")
    if clashes:
        note += " Some rules cannot both be followed: which one holds is asked on the dashboard."
    _set_state(running="", fingerprint=asked["fp"], last_note=note, last_added=added)
    return {"added": added}


async def run_pass(states: dict | None = None, *, pressed: bool = False,
                   registry: dict | None = None) -> dict:
    """One learning pass, one at a time (`morphd.learn`); answers what
    happened. Reading the logs and writing down what came of it are work of
    seconds, done off the service's loop so a press is answered meanwhile."""
    import asyncio
    if not brain.available():
        _set_state(last_note=brain.status()["sentence"])
        return {"skipped": "brain"}
    asked = await asyncio.to_thread(_prepare, states, pressed, registry)
    if "prompt" not in asked:
        return asked
    tid = brain.new_id("morph-learn")
    # The fingerprint is recorded only by a pass that answered: one written
    # here would let a pass that failed (brAIn stopped, signed out, slow)
    # mark the evidence as read, and every later pass would skip it as
    # "nothing new" until somebody happened to use the dashboard again.
    _set_state(running=tid, last_pass=time.time())
    try:
        await asyncio.to_thread(brain.submit, tid, asked["prompt"], schema=SCHEMA, tools="read_only",
                                timeout=PASS_TIMEOUT_S, model=settings.load().get("learn_model") or "",
                                scheduled=not pressed)
        deadline = time.time() + brain.CLAIM_GRACE_S
        while not brain.claimed(tid):
            if time.time() > deadline:
                brain.withdraw(tid)
                _set_state(running="", last_note="Nothing picked the pass up; brAIn's Automation "
                           "integration has to be on.")
                return {"skipped": "unclaimed"}
            await asyncio.sleep(1)
        deadline = time.time() + PASS_TIMEOUT_S + 120
        res = None
        while res is None and time.time() < deadline:
            res = await asyncio.to_thread(brain.result, tid)
            if res is None:
                await asyncio.sleep(2)
        if res is None:
            _set_state(running="", last_note="brAIn did not answer the learning pass in time.")
            return {"error": "timeout"}
        return await asyncio.to_thread(_finish, asked, res)
    except Exception as exc:  # noqa: BLE001
        log.exception("learning pass failed")
        _set_state(running="", last_note=f"The learning pass failed: {exc}")
        return {"error": str(exc)}


def scorecard(now: float | None = None) -> dict:
    """Is the loop getting better or only louder? Counts, no judgement."""
    import gitrepo
    now = now or time.time()
    out = outcomes(now - 90 * 86400)
    items = _load()["items"]
    tells = [o for o in out if o.get("kind") == "tell" and o.get("phase") == "done" and o.get("commit")]
    undone = sum(1 for t in tells if gitrepo.is_reverted(t["commit"]))
    return {
        "suggested": len(items),
        "done": sum(1 for it in items if it.get("status") == "done"),
        "declined": sum(1 for it in items if it.get("status") == "declined"),
        "sent": sum(1 for it in items if it.get("status") == "sent"),
        "open": sum(1 for it in items if it.get("status") == "open"),
        "tells": len(tells),
        "tells_kept": len(tells) - undone,
        "tells_undone": undone,
        "lessons": len(read_lesson_rows()),
    }
