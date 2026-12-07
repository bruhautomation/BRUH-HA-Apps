"""When a device gains choices, the cards that list its choices.

A light's effects (`effect_list`) and a select's `options` are lists Home
Assistant hands over whole, and a card built around one of them often
copies the list: a row of effect buttons, a template's chips, a type
brAIn wrote whose code names each effect. The device gets new effects (a
firmware update, an integration that learned more of them, effects
somebody set up in the maker's app) and the card goes on offering the old
ones, with nothing anywhere saying so. The household finds out by not
finding the new effect, and then has to ask.

So the service keeps the last list it saw for each entity that has one
(`/data/morph/option-lists.json`) and, when a list GROWS, looks through
everything Morph keeps for a card that lists that entity's choices and is
missing the new ones:

* a card that names the entity (its `entity`/`entities`, a hosted card, a
  row) and holds a list in which at least two items each carry one of the
  old choices — a plain list of names, or a list of buttons each with its
  effect — which is a structural reading, never a word list;
* a card type or card code file brAIn wrote (`types/`, `cards/`) that
  names the entity and two of the old choices as quoted strings, or that
  a card naming the entity is drawn with.

What it finds becomes ONE suggestion for every list that grew in the same
look (`learning.options_grew`), and a second growth while it is still open
is folded into it rather than raised again: the household hears about it
once. Its Do it is an ordinary Tell, so the change is one commit with Undo,
and nothing is changed before somebody says yes — the cards are this
house's, and a list somebody trimmed on purpose looks the same as one that
fell behind.

The first look at an entity records its list and says nothing: a list
seen for the first time has not grown, it has only been read. A list that
shrinks or disappears (a light that is off or unavailable may drop it)
is not news, so a choice once seen stays in the record, and one that
comes back is not new.
"""
from __future__ import annotations

import re
import time

import paths

STORE = paths.DATA / "option-lists.json"
# Lists longer than this are a catalogue (a media source list, a select of
# every playlist), not a set of choices a card would copy out.
MAX_OPTIONS = 200
# The fewest of the old choices a card has to carry before it is said to
# list them. One effect named on a card is a favourite, not a list.
MIN_LISTED = 2


def lists_of(states) -> dict[str, list[str]]:
    """`{entity_id: [choice, ...]}` for every entity that offers choices.

    `effect_list` on any entity that has one, `options` on a select or an
    input_select (elsewhere `options` is not a list of choices)."""
    out: dict[str, list[str]] = {}
    rows = states.values() if isinstance(states, dict) else states or []
    for st in rows:
        if not isinstance(st, dict):
            continue
        eid = str(st.get("entity_id") or "")
        attrs = st.get("attributes") or {}
        if not eid or not isinstance(attrs, dict):
            continue
        raw = attrs.get("effect_list")
        if not isinstance(raw, list) and eid.split(".", 1)[0] in ("select", "input_select"):
            raw = attrs.get("options")
        if not isinstance(raw, list):
            continue
        names = [str(v) for v in raw if isinstance(v, (str, int, float)) and str(v).strip()]
        if names and len(names) <= MAX_OPTIONS:
            out[eid] = list(dict.fromkeys(names))
    return out


def grown(before: dict, now: dict) -> dict[str, dict]:
    """The entities whose list gained choices: `{eid: {"before", "added"}}`.

    Only an entity that was seen before can grow."""
    out = {}
    for eid, names in now.items():
        old = before.get(eid)
        if not isinstance(old, list) or not old:
            continue
        added = [n for n in names if n not in old]
        if added:
            out[eid] = {"before": list(old), "added": added}
    return out


# ------------------------------------------------------------ the cards

def _strings(node, depth: int = 0):
    if depth > 12:
        return
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from _strings(v, depth + 1)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v, depth + 1)


def _lists(node, depth: int = 0):
    if depth > 12:
        return
    if isinstance(node, list):
        yield node
        for v in node:
            yield from _lists(v, depth + 1)
    elif isinstance(node, dict):
        for v in node.values():
            yield from _lists(v, depth + 1)


def card_lists(card, entity_id: str, before: list[str], added: list[str]) -> bool:
    """Does this card config name the entity and list its old choices
    without the new ones?

    A list counts when at least `MIN_LISTED` of its items each carry one of
    the old choices as a whole string — `[Rainbow, Candle]`, or buttons
    `[{effect: Rainbow, …}, {effect: Candle, …}]` — so a card that merely
    mentions `on` and `off` somewhere is not a list of a select's options."""
    strings = set(_strings(card))
    if entity_id not in strings:
        return False
    if all(a in strings for a in added):
        return False                         # already has them
    old = set(before)
    for lst in _lists(card):
        carried = set()
        for item in lst:
            hit = old & set(_strings(item))
            if len(hit) == 1:
                carried |= hit
        if len(carried) >= MIN_LISTED:
            return True
    return False


def code_lists(text: str, entity_id: str, before: list[str], added: list[str],
               need_entity: bool = True) -> bool:
    """The same question of card code: the entity and two of the old
    choices as quoted strings, and not every new one."""
    def quoted(name: str) -> bool:
        return re.search(r"""(["'`])""" + re.escape(name) + r"\1", text) is not None
    if need_entity and not quoted(entity_id):
        return False
    if all(quoted(a) for a in added):
        return False
    return sum(1 for n in before if quoted(n)) >= MIN_LISTED


def _type_slug(card) -> str:
    t = str(card.get("type") or "") if isinstance(card, dict) else ""
    if isinstance(card, dict) and t == "lovelace":
        t = str((card.get("card") or {}).get("type") or "")
    return t[len("custom:morph-type-"):] if t.startswith("custom:morph-type-") else ""


def _type_text(slug: str) -> tuple[str, object]:
    js = yml = ""
    try:
        js = (paths.TYPES_DIR / f"{slug}.js").read_text(encoding="utf-8")
    except OSError:
        pass
    try:
        import yaml
        yml = yaml.safe_load((paths.TYPES_DIR / f"{slug}.yaml").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — a type that does not read lists nothing
        yml = None
    return js, yml


def _type_lists(slug: str, before: list[str], added: list[str]) -> bool:
    js, yml = _type_text(slug)
    if js and code_lists(js, "", before, added, need_entity=False):
        return True
    if isinstance(yml, (dict, list)):
        strings = set(_strings(yml))
        if all(a in strings for a in added):
            return False
        old = set(before)
        for lst in _lists(yml):
            carried = set()
            for item in lst:
                hit = old & set(_strings(item))
                if len(hit) == 1:
                    carried |= hit
            if len(carried) >= MIN_LISTED:
                return True
    return False


def _label(card: dict, names: dict) -> str:
    if card.get("name"):
        return str(card["name"])[:80]
    inner = card.get("card") if isinstance(card.get("card"), dict) else {}
    who = inner.get("name") or inner.get("title") or card.get("entity") or inner.get("entity")
    return str(names.get(who, who) or "a card")[:80]


def _lists_here(card, eid: str, grow: dict) -> bool:
    if card_lists(card, eid, grow["before"], grow["added"]):
        return True
    slug = _type_slug(card)
    return bool(slug and eid in set(_strings(card))
                and _type_lists(slug, grow["before"], grow["added"]))


def find_cards(growth: dict, names: dict | None = None) -> list[dict]:
    """Every place Morph keeps that lists a grown entity's old choices.

    Each row: `{entity_id, where, label, card?, file}` — `card` is a Morph
    dashboard card's id, so a Tell can be pointed at it."""
    import lovelace  # noqa: PLC0415 — the service's modules, read on demand
    import store  # noqa: PLC0415

    names = names or {}
    out: list[dict] = []
    dash, _, _ = store.read()
    for fl in dash.get("floors") or []:
        for sec in fl.get("sections") or []:
            for g in sec.get("groups") or []:
                for c in g.get("cards") or []:
                    for eid, grow in growth.items():
                        if _lists_here(c, eid, grow):
                            out.append({"entity_id": eid, "card": c.get("id") or "",
                                        "label": _label(c, names), "file": "dashboard.yaml",
                                        "where": f"{fl.get('title')} › {sec.get('title')}"})
    for key in lovelace.morphed():
        cfg, problem, _ = lovelace.read(key)
        if problem or not cfg:
            continue
        for where, c in lovelace.places(cfg):
            for eid, grow in growth.items():
                if _lists_here(c, eid, grow):
                    out.append({"entity_id": eid, "label": lovelace._label(c),
                                "file": lovelace.rel(key),
                                "where": f"{lovelace.title_of(cfg, key)} › {where}"})
    for folder, sub in ((paths.CARDS_DIR, "cards"), (paths.TYPES_DIR, "types")):
        if not folder.is_dir():
            continue
        for f in sorted(folder.glob("*.js")):
            try:
                text = f.read_text(encoding="utf-8")
            except OSError:
                continue
            for eid, grow in growth.items():
                if code_lists(text, eid, grow["before"], grow["added"]):
                    out.append({"entity_id": eid, "label": f.name, "file": f"{sub}/{f.name}",
                                "where": "card code"})
    return out


# ------------------------------------------------------------ the look

def _load() -> dict:
    data = paths.read_json(STORE, {}) or {}
    lists = data.get("lists") if isinstance(data, dict) else None
    return {"lists": lists if isinstance(lists, dict) else {}}


def look(states, now: float | None = None) -> dict:
    """One look: record every list, and raise one suggestion for what grew
    and is listed somewhere. Answers `{grown, cards, raised}`."""
    import learning  # noqa: PLC0415

    now = now or time.time()
    seen = lists_of(states)
    data = _load()
    before = data["lists"]
    growth = grown(before, seen)
    merged = dict(before)
    for eid, names in seen.items():
        old = before.get(eid) if isinstance(before.get(eid), list) else []
        merged[eid] = (names + [n for n in old if n not in names])[:MAX_OPTIONS]
    if merged != before:
        paths.write_json(STORE, {"lists": merged, "at": now})
    if not growth:
        return {"grown": 0, "cards": 0, "raised": False}
    rows = states.values() if isinstance(states, dict) else states or []
    names = {str(s.get("entity_id")): str((s.get("attributes") or {}).get("friendly_name") or s.get("entity_id"))
             for s in rows if isinstance(s, dict)}
    cards = find_cards(growth, names)
    raised = learning.options_grew(growth, cards, names, now) if cards else False
    return {"grown": len(growth), "cards": len(cards), "raised": raised}


__all__ = ["MAX_OPTIONS", "MIN_LISTED", "STORE", "card_lists", "code_lists", "find_cards",
           "grown", "lists_of", "look"]

