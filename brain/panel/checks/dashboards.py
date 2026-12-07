"""Dashboard checks.

A card pointing at an entity that no longer exists renders as a red
"Entity not available" tile that the person has usually stopped seeing.
One finding per missing entity, naming every dashboard that shows it — a
deleted scene on two dashboards is one thing to fix, and was filed twice
when the rows were per dashboard (#341). Entities missing from exactly the
same dashboards share a row, so a rebuilt integration that renamed forty
entities is still one row and not forty.
"""
from __future__ import annotations

import difflib
import re

from ._registry_facts import FEATURE_PLATFORMS
from ._util import (_DOMAIN_NOUN, House, _kind_of, and_list, entity_list,
                    evidence_for, join_names, walk, with_article)

# What a person carries: a phone or tablet through the companion app. The
# same platforms whose entities are features of the device
# (`_registry_facts.FEATURE_PLATFORMS`).
PERSONAL_PLATFORMS = FEATURE_PLATFORMS


def _dashboard_refs(house: House, config) -> set[str]:
    refs: set[str] = set()
    # Explicit keys first — they are the reliable ones. `entity` and
    # `entities` may hold a string, a list of strings, or a list of dicts
    # with an `entity` key, depending on the card.
    for node in walk(config):
        if not isinstance(node, dict):
            continue
        for key in ("entity", "entities"):
            val = node.get(key)
            if isinstance(val, str):
                refs.add(val)
            elif isinstance(val, list):
                for item in val:
                    if isinstance(item, str):
                        refs.add(item)
                    elif isinstance(item, dict) and isinstance(item.get("entity"), str):
                        refs.add(item["entity"])
    # Then anything that looks like an entity id in a template or a
    # conditional card's state test.
    refs |= house.entity_refs(config)
    return {r for r in refs if "." in r and " " not in r and "{" not in r}


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name or "").casefold()).strip("_")


def _id_words(entity_id: str) -> list[str]:
    return [w for w in entity_id.partition(".")[2].split("_") if w]


def by_device(house: House, dead: list[str]) -> list[dict]:
    """The missing entities by the device they belonged to, in the words a
    household uses: ``[{"name", "members", "present"}]``, first seen first.

    Read off structure, never off the words: an entity the registry still
    puts on a device is that device's; otherwise Home Assistant built its
    id from the device's name, so an id that starts with a device's name
    (as an id) is that device's, the longest name winning; otherwise the
    ids that share their first two words are one device that is gone,
    called by the words they all start with. ``present`` is whether the
    device is still in the house (a card pointing at readings it no longer
    has) or gone with them; ``device`` is its registry row when present."""
    slugs = {}
    for dev in house.devices.values():
        slug = _slug(house.device_name(dev))
        if slug and slug not in slugs:
            slugs[slug] = dev
    order: list[tuple] = []
    groups: dict[tuple, dict] = {}

    def put(key: tuple, name: str, present: bool, eid: str,
            device: dict | None = None) -> None:
        if key not in groups:
            groups[key] = {"name": name, "members": [], "present": present,
                           "device": device}
            order.append(key)
        groups[key]["members"].append(eid)

    for eid in dead:
        dev = house.device_of(eid)
        if dev and dev.get("id"):
            put(("dev", str(dev["id"])), house.device_name(dev), True, eid,
                dev)
            continue
        obj = eid.partition(".")[2]
        owner = max((s for s in slugs if obj == s or obj.startswith(s + "_")),
                    key=len, default="")
        if owner:
            dev = slugs[owner]
            put(("dev", str(dev.get("id") or owner)), house.device_name(dev),
                True, eid, dev)
            continue
        words = _id_words(eid)
        put(("gone", tuple(words[:2]) if len(words) >= 3 else tuple(words)),
            "", False, eid)
    out = []
    for key in order:
        group = groups[key]
        if key[0] == "gone":
            split = [_id_words(m) for m in group["members"]]
            common = []
            for words in zip(*split):
                if len(set(words)) != 1:
                    break
                common.append(words[0])
            group["name"] = " ".join(common or split[0])
        out.append(group)
    return out


def personal(house: House, device: dict | None) -> bool:
    """Whether a device is something a person carries (a phone through the
    companion app), read off the registry: one of its entities comes from,
    or the device is identified by, a personal platform. Its own readings
    gone from a dashboard touch nothing in the house."""
    if not isinstance(device, dict) or not device.get("id"):
        return False
    for ident in device.get("identifiers") or ():
        if isinstance(ident, (list, tuple)) and ident \
                and str(ident[0]) in PERSONAL_PLATFORMS:
            return True
    return any(row.get("device_id") == device["id"]
               and str(row.get("platform") or "") in PERSONAL_PLATFORMS
               for row in house.entities)


def _personal_owner(house: House, dead: list[str]) -> str:
    """The personal device every missing entity belonged to, by name, or
    "" when any of them was the house's or an automation, script or scene
    still names one (then it touches the house: `auto.dead_ref`'s)."""
    groups = by_device(house, dead)
    if len(groups) != 1 or not personal(house, groups[0]["device"]):
        return ""
    configs = [*(house.snap.get("automations") or ()),
               *((house.snap.get("scripts") or {}).values()
                 if isinstance(house.snap.get("scripts"), dict) else ()),
               *(house.snap.get("scenes") or ())]
    if set(dead) & house.entity_refs(configs):
        return ""
    return groups[0]["name"]


def _removal_fix(dead: list[str], titles, personal_name: str) -> str:
    """The change the row proposes, naming the dashboard and every entity
    whose card goes (as many as fit; the rest are on the card's list)."""
    where = ("the " + join_names([f"'{t}'" for t in titles], 8, budget=150)
             + (" dashboard" if len(list(titles)) == 1 else " dashboards"))
    ids = join_names(dead, limit=len(dead), budget=360)
    if personal_name:
        return (f"Remove the cards showing {ids} from {where}: they are "
                f"{personal_name}'s own readings and nothing in the house "
                "uses them. Leave every other card as it is.")
    return (f"Edit {where}: point the cards showing {ids} at the entities "
            "that replaced them, or remove those cards. Leave every other "
            "card as it is.")


def _device_words(group: dict) -> str:
    """"the energy monitor" for a gone device named from its ids, a
    device's own name as the house writes it otherwise."""
    return group["name"] if group["present"] else f"the {group['name']}"


def _on_dashboards(titles) -> str:
    titles = list(titles)
    if len(titles) == 1:
        title = titles[0]
        return (f"the {title}" if title.casefold().endswith("dashboard")
                else f"the {title} dashboard")
    return f"{len(titles)} dashboards"


def headline(house: House, dead: list[str], titles) -> str:
    """What the card says: which dashboard, and which device in household
    words ("The energy monitor cards on the Kitchen dashboard point at a
    device that is gone"). Shown over the row's `text`, which stays its key
    (#1326), so it may name what moves from pass to pass."""
    groups = by_device(house, dead)
    where = _on_dashboards(titles)
    if len(groups) == 1 and not groups[0]["present"] \
            and len(groups[0]["members"]) == 1:
        # One entity of no known device: a scene, a helper. Said by what
        # it was, never called a device.
        lead = ("A card on" if len(list(titles)) == 1 else "Cards on")
        verb = "points" if lead == "A card on" else "point"
        return (f"{lead} {where} {verb} at "
                f"{house.label(groups[0]['members'][0])}, which is gone")
    if len(groups) == 1:
        group = groups[0]
        cards = "card" if len(group["members"]) == 1 else "cards"
        verb = "points" if cards == "card" else "point"
        if group["present"]:
            return (f"The {group['name']} {cards} on {where} {verb} at "
                    "readings that device no longer has")
        return (f"The {group['name']} {cards} on {where} {verb} at a "
                "device that is gone")
    gone = not any(g["present"] for g in groups)
    if len(groups) == 2:
        names = " and ".join(g["name"] for g in groups)
        return (f"The {names} cards on {where} point at "
                + ("devices that are gone" if gone else
                   "entities that are gone"))
    return (f"Cards on {where} point at {len(groups)} devices that are gone"
            if gone else
            f"Cards on {where} point at missing entities of "
            f"{len(groups)} devices")


def missing_line(house: House, dead: list[str], budget: int = 160) -> str:
    """"Missing: 7 sensors from the energy monitor and 2 entities from
    Garage heater plug." — one part a device, whole parts only."""
    parts = [house.label(g["members"][0])
             if not g["present"] and len(g["members"]) == 1 else
             f"{_kind_of(g['members'], len(g['members']))} from "
             f"{_device_words(g)}" for g in by_device(house, dead)]
    listed = join_names(parts, limit=len(parts), budget=budget)
    if ", " in listed and " more" not in listed:
        head, _, last = listed.rpartition(", ")
        listed = f"{head} and {last}"
    return f"Missing: {listed}."


# What makes one name the closest: a ratio of the ids' own words, and a
# lead over the next closest, so two near-equal candidates name neither.
NAME_RATIO = 0.85
DEVICE_NAME_RATIO = 0.6
NAME_MARGIN = 0.05
_DIGITS_RE = re.compile(r"\d+")
_NUMBER_SUFFIX_RE = re.compile(r"^(.+)_(\d{1,2})$")


def _noun(domain: str) -> str:
    return _DOMAIN_NOUN.get(domain, domain.replace("_", " "))


def _closest(obj: str, candidates: list[str], floor: float) -> str:
    """The one candidate whose id is closest to ``obj``'s, or "" when none
    reaches ``floor`` or two are near-equal."""
    # A name that differs only in its numbers is a sibling, not a
    # successor: zone 1 and zone 2 are two things (the number Home
    # Assistant adds to a re-added device is `replacement`'s first rule).
    shape = _DIGITS_RE.sub("#", obj)
    candidates = [c for c in candidates
                  if _DIGITS_RE.sub("#", c.partition(".")[2]) != shape]
    scored = sorted(((difflib.SequenceMatcher(None, obj, c.partition(".")[2])
                      .ratio(), c) for c in candidates), reverse=True)
    if not scored or scored[0][0] < floor:
        return ""
    if len(scored) > 1 and scored[0][0] - scored[1][0] < NAME_MARGIN:
        return ""
    return scored[0][1]


# How a replacement was found, which decides what the card may do with it
# (#1759). A name alone is not evidence: two lights called "Hall lamp" and
# "Hall lamp 2" may be two lamps. So an entity is offered as the card's new
# entity only when it shares something structural with the one that went —
# the device it belonged to, or the room — and one that only has a similar
# name is said as a guess, which the owner confirms before any card changes.
SHARED_DEVICE = "device"
SHARED_AREA = "area"
NAME_ONLY = "name"


def _renumbered(obj: str, domain: str, live: list[str]) -> list[str]:
    """The ids that are ``obj`` with the number Home Assistant gives a
    device set up again, or ``obj`` without it."""
    out = [e for e in live
           if _NUMBER_SUFFIX_RE.match(e.partition(".")[2])
           and _NUMBER_SUFFIX_RE.match(e.partition(".")[2]).group(1) == obj]
    m = _NUMBER_SUFFIX_RE.match(obj)
    if m and f"{domain}.{m.group(1)}" in live:
        out.append(f"{domain}.{m.group(1)}")
    return out


def _pick(obj: str, domain: str, among: list[str], floor: float) -> str:
    """The renumbered id when there is exactly one among ``among``, else
    the one clearly closest id, else ""."""
    again = _renumbered(obj, domain, among)
    if len(again) == 1:
        return again[0]
    return _closest(obj, among, floor)


def replacement(house: House, dead: str, taken=()) -> tuple[str, str, str]:
    """(the entity that most likely replaced a missing one, how it was
    chosen in words, what it shares with it), or ("", "", "") when nothing
    did. Only an entity of the same domain that exists now and is not
    ``taken`` (already shown beside it). What it shares is one of
    `SHARED_DEVICE` (it is on the device the missing one belonged to: the
    only one of its kind left there, the same id with Home Assistant's
    re-added number, or the clearly closest id there), `SHARED_AREA` (in
    the room that device is in, by the same id rules) or `NAME_ONLY` (the
    clearly closest id in the house and nothing else: a guess the card
    says is one, never a change it makes)."""
    domain, _, obj = dead.partition(".")
    live = [e for e in house.states if e.partition(".")[0] == domain
            and e != dead and e not in taken]
    if not live:
        return "", "", ""
    group = by_device(house, [dead])[0]
    device = group.get("device") if group["present"] else None
    if isinstance(device, dict) and device.get("id"):
        mine = [e for e in live
                if (house.registry.get(e) or {}).get("device_id")
                == device["id"]]
        name = house.device_name(device)
        if len(mine) == 1:
            return (mine[0], f"it is the only {_noun(domain)} left on {name}",
                    SHARED_DEVICE)
        best = _pick(obj, domain, mine, DEVICE_NAME_RATIO)
        if best:
            return best, f"it is on the same device, {name}", SHARED_DEVICE
        area_id = str(device.get("area_id") or "")
        room = house.areas.get(area_id, "")
        if area_id and room:
            here = [e for e in live if house.area_id_of(e) == area_id]
            best = _pick(obj, domain, here, DEVICE_NAME_RATIO)
            if best:
                return (best, f"it is in the same room, the {room}, with a "
                        "similar name", SHARED_AREA)
    best = _pick(obj, domain, live, NAME_RATIO)
    if best:
        return best, "only their names are alike", NAME_ONLY
    return "", "", ""


_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth",
             "seventh", "eighth", "ninth", "tenth")


def _tab_name(view: dict, index: int) -> str:
    title = " ".join(str(view.get("title") or "").split())
    if title:
        return f"the {title} tab"
    return (f"the {_ORDINALS[index]} tab" if index < len(_ORDINALS)
            else f"tab {index + 1}")


def _card_name(card: dict) -> str:
    """A card as the dashboard shows it: its own title or name in quotes,
    else what kind of card it is ("a tile card")."""
    for node in walk(card):
        if isinstance(node, dict):
            for key in ("title", "name"):
                val = node.get(key)
                if isinstance(val, str) and val.strip() and "{" not in val:
                    return f"the “{' '.join(val.split())[:40]}” card"
    kind = str(card.get("type") or "").removeprefix("custom:")
    kind = re.sub(r"[-_]+", " ", kind).strip()
    kind = re.sub(r"\s*card$", "", kind)
    return with_article(f"{kind} card") if kind else "a card"


def card_places(house: House, config: dict
                ) -> dict[str, list[tuple[str, str]]]:
    """Where each entity a dashboard names is shown, as a person finds it:
    ``{entity_id: [("the “Power” card", "the Energy tab"), …]}``."""
    out: dict[str, list[tuple[str, str]]] = {}
    views = config.get("views") if isinstance(config, dict) else None
    for i, view in enumerate(views if isinstance(views, list) else ()):
        if not isinstance(view, dict):
            continue
        tab = _tab_name(view, i)
        cards = [c for c in view.get("cards") or () if isinstance(c, dict)]
        for section in view.get("sections") or ():
            if isinstance(section, dict):
                cards += [c for c in section.get("cards") or ()
                          if isinstance(c, dict)]
        holders = [(c, (_card_name(c), tab)) for c in cards]
        holders += [(b, ("a badge", tab)) for b in view.get("badges") or ()
                    if isinstance(b, (dict, str))]
        for holder, where in holders:
            refs = ({holder} if isinstance(holder, str)
                    else _dashboard_refs(house, holder))
            for ref in refs:
                places = out.setdefault(ref, [])
                if where not in places:
                    places.append(where)
    return out


def _board(title: str) -> str:
    return (f"the {title}" if title.casefold().endswith("dashboard")
            else f"the {title} dashboard")


def _where_shown(dead: list[str], places: dict, titles) -> str:
    """"the “Power” card on the Energy tab of the Kitchen dashboard" for
    every place the missing entities are shown, as many as fit; cards on
    one tab said together, the tab once ("an entities card and a tile card
    on the Main tab of the Home dashboard", #1761)."""
    tabs: dict[str, list[str]] = {}
    for title in titles:
        for ref in dead:
            for card, tab in places.get((title, ref)) or ():
                cards = tabs.setdefault(f"{tab} of {_board(title)}", [])
                if card not in cards:
                    cards.append(card)
    spots = [f"{and_list(cards, limit=3, budget=120)} on {tab}"
             for tab, cards in tabs.items()]
    return and_list(spots, limit=4, budget=220)


def _repair(house: House, dead: list[str], places, titles,
            shown: set[str]) -> tuple[str, str, list[dict], bool]:
    """(the one change the card proposes, the sentence of what replaced
    each missing entity, the evidence naming each replacement by id for
    whoever plans the edit, whether brAIn may draft that change). A
    replacement is part of the change only when it shares the missing
    entity's device or room (`replacement`), with which said; one that only
    has a similar name is said as a guess and its card is left alone until
    the owner says (#1759). Nothing found: the change is taking the card
    off. Only guesses: nothing for brAIn to draft until the owner answers."""
    found = {ref: replacement(house, ref, shown) for ref in dead}
    swap = [(ref, *found[ref]) for ref in dead
            if found[ref][0] and found[ref][2] != NAME_ONLY]
    guess = [(ref, *found[ref]) for ref in dead
             if found[ref][0] and found[ref][2] == NAME_ONLY]
    gone = [ref for ref in dead if not found[ref][0]]
    found_words = []
    for ref, new, how, _shared in swap[:4]:
        found_words.append(f"{house.label(new)} looks like what replaced "
                           f"{house.label(ref)}: {how}.")
    for ref, new, _how, _shared in guess[:3]:
        found_words.append(
            f"{house.label(new)} may be what replaced {house.label(ref)}, "
            "but only their names are alike, so that is a guess: say "
            "whether it is before any card is changed.")
    if gone:
        found_words.append(
            f"Nothing in the house replaced "
            f"{and_list([house.label(r) for r in gone], limit=3)}.")
    steps = []
    if swap:
        pairs = join_names([f"{house.label(new)} instead of "
                            f"{house.label(ref)}" for ref, new, _, _ in swap],
                           limit=4, budget=220)
        where = _where_shown([r for r, _, _, _ in swap], places, titles)
        steps.append(f"Point {where} at {pairs}" if len(swap) == 1 else
                     f"Point the cards at {pairs} ({where})")
    if gone:
        where = _where_shown(gone, places, titles)
        verb = "and remove" if steps else "Remove"
        steps.append(f"{verb} {where}" if where else
                     f"{verb} the cards showing "
                     + join_names([house.label(r) for r in gone], limit=3))
    asked = and_list([f"{house.label(new)} replaced {house.label(ref)}"
                      for ref, new, _, _ in guess], limit=3, budget=200)
    evidence = [row for ref, new, _, _ in swap
                for row in evidence_for([new], f"replaces {ref}")]
    if not steps:
        # Only guesses: the owner's answer comes first, and nothing is
        # drafted on a name.
        refs = [r for r, _, _, _ in guess]
        where = _where_shown(refs, places, titles)
        one = len(guess) == 1
        spots = sum(len(places.get((t, r)) or ()) for t in titles
                    for r in refs)
        fix = (f"Say whether {asked}. If so, point "
               + (where or ("the card" if spots <= 1 else "the cards"))
               + (" at it" if one else " at the one that replaced each")
               + "; if not, remove "
               + ("it." if spots <= 1 else "them."))
        return fix, " ".join(found_words), evidence, False
    fix = ", ".join(steps) + "."
    if guess:
        where = _where_shown([r for r, _, _, _ in guess], places, titles)
        fix += (f" Leave {where or 'the cards showing them'} as "
                + ("it is" if len(guess) == 1 else "they are")
                + f" until you say whether {asked}.")
    fix += " Every other card stays as it is."
    return fix[:1].upper() + fix[1:], " ".join(found_words), evidence, True


def dead_ref(snap: dict, now: float) -> list[dict]:
    house = House(snap)
    # Which dashboards show each missing entity, in the order they are listed.
    shown_on: dict[str, list[str]] = {}
    # Where on each dashboard, by (title, entity): the card and the tab.
    places: dict[tuple[str, str], list[str]] = {}
    # Everything each dashboard shows, so a replacement already on it is
    # not offered as the card's new entity.
    on_board: dict[str, set[str]] = {}
    for dash in snap.get("dashboards") or []:
        if not isinstance(dash, dict) or not isinstance(dash.get("config"), dict):
            continue
        title = str(dash.get("title") or dash.get("url_path") or "Overview")
        refs = _dashboard_refs(house, dash["config"])
        on_board.setdefault(title, set()).update(refs)
        for ref, where in card_places(house, dash["config"]).items():
            places.setdefault((title, ref), []).extend(
                w for w in where if w not in places.get((title, ref), []))
        for ref in sorted(refs):
            if house.exists(ref) or ref.split(".", 1)[0] not in house.known_domains:
                continue
            on = shown_on.setdefault(ref, [])
            if title not in on:
                on.append(title)
    # Entities missing from the same dashboards are one thing to fix there.
    groups: dict[tuple[str, ...], list[str]] = {}
    for ref in sorted(shown_on):
        if not house.should_report(ref, "org.dashboard_dead_ref"):
            continue
        groups.setdefault(tuple(shown_on[ref]), []).append(ref)
    out = []
    for titles, dead in sorted(groups.items(), key=lambda g: g[1][0]):
        first = house.label(dead[0])
        # The text names the first missing entity and never the dashboards
        # or a count, which move from pass to pass: it is the dedupe key.
        text = (f"{first} is on a dashboard but no longer exists"
                if len(dead) == 1 else
                f"{first} and other entities on a dashboard no longer exist")
        quoted = [f"'{t}'" for t in titles]
        # Only a personal device's own readings (a phone's health sensors):
        # nothing in the house is touched, so it is a tidy-up, not a
        # warning, and the proposal is the removal of exactly those cards.
        owner = _personal_owner(house, dead)
        shown = set().union(*(on_board.get(t, set()) for t in titles))
        fix, found, replaced, draftable = (
            ("", "", [], True) if owner else
            _repair(house, dead, places, titles, shown))
        where = _where_shown(dead, places, titles)
        out.append({
            "text": text[:1].upper() + text[1:],
            # One label a device, numbered copies merged, every one said
            # while they fit (#1334).
            "detail": ("Missing: " + entity_list(house, dead, budget=240)
                       + ". Shown on "
                       + ("the dashboard " if len(titles) == 1 else "the dashboards ")
                       + join_names(quoted, 8, budget=150) + ", where "
                       + ("it renders" if len(dead) == 1 else "each one renders")
                       + " as a red 'entity not available' tile."),
            "fix": fix or _removal_fix(dead, titles, owner),
            # What the card shows (#1326): the dashboard and the device in
            # household words, over `text` and `detail`, which stay what
            # the row is keyed and compared by.
            "headline": headline(house, dead, titles),
            "shown_detail": ((missing_line(house, dead) + " Each shows"
                              if len(dead) > 1 else "It shows")
                             + " as a red "
                             "'entity not available' tile"
                             + (f" on {where}." if where else
                                "." if len(titles) == 1 else
                                ", on " + join_names(quoted, 8, budget=150)
                                + ".")
                             + (f" They are {owner}'s own readings; nothing "
                                "in the house uses them." if owner else "")
                             + (f" {found}" if found else "")),
            "severity": "info" if owner else "warning",
            "fixable": draftable,
            "entity_id": dead[0],
            "evidence": evidence_for(dead, "no longer exists") + replaced,
            # Every missing entity, for the card's Show all and so a Wrong
            # answers each (the sentence names only what fits).
            "items": dead,
        })
    return out


CHECKS = [
    {"id": "org.dashboard_dead_ref", "area": "dashboards",
     "title": "Dashboards showing missing entities",
     "needs": ("states", "registry", "dashboards"), "run": dead_ref},
]
