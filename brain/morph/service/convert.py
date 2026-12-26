"""Morph's own dashboard as a Home Assistant dashboard (docs/design/morph-on-lovelace.md §3).

``to_lovelace`` turns /config/morph/dashboard.yaml (as ``store`` reads it)
into a Lovelace config that looks like the dashboard the house knows:

* a floor is a view (tab) of Home Assistant's own **sections** type, so
  every editing feature HA has works on it (add, move and resize sections
  and cards, badges, columns) and HA's grid does the layout; or, with
  ``tabs="section"``, every room is a tab of its own, named and iconed as
  the room is. The room rail comes along as the view's ``morph: {rail:
  …}``, which brAIn's layer draws on any sections view, on unless ``rail``
  is False (nothing reorders itself or folds, so there is no other switch);
* a room is a section: a heading with the room's name and icon (and a
  switch Morph showed in the room's title row as one of the heading's
  entities), a group's label as a smaller heading, and each card;
* each of Morph's card kinds is its Home Assistant card,
  ``custom:morph-<kind>-card``, with the same entity, name, icon, colour,
  buttons and opened-card (``detail``) as plain keys HA's visual editor
  edits, and a width the house set (``span``) as HA's ``grid_options``; a
  kind this house's own copy of Morph's cards added is its own card too; a
  hosted Lovelace card is copied as it is;
* Ask, the house-wide scenes and the theme come along when the dashboard
  had them. brAIn's cases do not: they are one list, in Needs you (design
  rule 12 of AGENTS.md). Their card is one a person may still put on a page.

Nothing is guessed silently: what could not come along is said in
``report``, one line each, and the old dashboard is left exactly as it was.

**A copy may be a mirror** (``mirror=True``): the config then carries its
own mark, ``morph: {mirror: {tabs, rail}}`` at its top, and morphd's sync
(`lovelace.sync`) writes it again from dashboard.yaml whenever that file
changes, with the same choices, so the two never drift. The mark is the
dashboard's own: nothing else records it, and deleting it (or the brAIn
button's "Keep in step" switch) makes the dashboard an ordinary one again.
"""
from __future__ import annotations

import re

import store

# Every card Morph draws has a Home Assistant card of its own.
KINDS = tuple(k for k in store.MORPH_TYPES if k != "lovelace")
# "Morph" follows each person's light/dark setting, which is what "auto"
# meant; a dashboard that WAS light or dark stays it (morph-fixed.yaml).
THEMES = {"medium": "Morph Medium", "dark": "Morph Dark", "light": "Morph Light", "auto": "Morph"}
# The layer's switches a converted view starts with: the rail, which is
# navigation; reordering and folding are a house's choice to turn on.
VIEW_MORPH = {"rail": True}
URL_PATH = "morph-home"
TABS = ("floor", "section")


def mirror_of(config) -> dict | None:
    """The mirror mark a converted dashboard carries, as ``{tabs, rail}``
    with every value checked, or None when it is not a mirror."""
    m = config.get("morph") if isinstance(config, dict) else None
    m = m.get("mirror") if isinstance(m, dict) else None
    if not isinstance(m, dict):
        return None
    return {"tabs": m.get("tabs") if m.get("tabs") in TABS else "floor", "rail": m.get("rail") is not False}


def tag(kind: str) -> str:
    return "custom:morph-" + kind.replace("_", "-") + "-card"


def _slug(text: str, used: set) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-") or "view"
    cand, n = base, 2
    while cand in used:
        cand, n = f"{base}-{n}", n + 1
    used.add(cand)
    return cand


def columns(span) -> int | None:
    """A width the house set in Morph (``span``, 1 to 4 of a room) as HA's
    12 columns; None when it set none (the kind's own size then)."""
    try:
        n = int(span)
    except (TypeError, ValueError):
        return None
    return max(1, min(4, n)) * 3


def card(c: dict, report: list[str], where: str, house: tuple = ()) -> dict | None:
    """One Morph card as its Home Assistant card. ``house`` is the kinds this
    house's own copy of Morph's cards adds (morphcode.card_types)."""
    kind = c.get("type")
    if kind == "lovelace":
        inner = c.get("card")
        if isinstance(inner, dict) and inner.get("type"):
            return dict(inner)
        report.append(f"{where}: a Lovelace card with no config was left out.")
        return None
    if kind not in KINDS and kind in house:
        pass  # the house's own kind: morph-cards.js registers it from the copy
    elif kind not in KINDS:
        report.append(f"{where}: the card type “{kind}” came from this house's own copy of Morph's code, "
                      "which a Home Assistant dashboard does not run; it is shown as a plain entity card.")
        kind = "entity"
        if not c.get("entity"):
            return None
    out: dict = {"type": tag(kind)}
    for key in ("entity", "name", "icon", "text", "color"):
        if c.get(key):
            out[key] = c[key]
    if c.get("entities"):
        out["entities"] = list(c["entities"])
    opts = dict(c.get("options") or {})
    if kind == "climate" and opts.get("actions"):
        out["actions"] = opts.pop("actions")
    opts.pop("header", None)  # the section's heading carries it (to_lovelace)
    if isinstance(opts.get("detail"), dict) and opts["detail"].get("type"):
        out["detail"] = opts.pop("detail")
    if opts:
        out["options"] = opts
    cols = columns(c.get("span"))
    if cols:
        out["grid_options"] = {"columns": cols}
    return out


def header_switch(c: dict) -> str | None:
    """A switch Morph drew as a pill in its room's title row, or None."""
    opts = c.get("options") or {}
    return c.get("entity") if c.get("type") == "switch" and c.get("entity") and opts.get("header") is True else None


def _header_list(c: dict) -> bool:
    return c.get("type") == "list" and bool((c.get("options") or {}).get("header"))


def _ids(c: dict) -> set[str]:
    """The entities one of Morph's own cards is about."""
    rows = [c.get("entity"), *(c.get("entities") or [])]
    ids = (r.get("entity") if isinstance(r, dict) else r for r in rows)
    return {e for e in ids if isinstance(e, str) and e}


def shown_by_cards(dash: dict) -> set[str]:
    """What the dashboard shows without its title-row lists: the entities of
    every card of Morph's own that comes along. What a hosted card draws is
    its own business, so it vouches for nothing."""
    out: set[str] = set()
    for fl in dash.get("floors") or []:
        for sec in fl.get("sections") or []:
            if sec.get("hidden"):
                continue
            for g in sec.get("groups") or []:
                for c in g.get("cards") or []:
                    if any(x.get("when") for x in (sec, g, c)):
                        continue  # shown only at times, so it vouches for nothing
                    if c.get("type") != "lovelace" and not _header_list(c):
                        out |= _ids(c)
    return out


def kept_out(c: dict, shown: set[str]) -> bool:
    """A list marked for its room's title row, which Morph's page draws no
    card for, is left out only when other cards show everything in it."""
    return _header_list(c) and bool(_ids(c)) and _ids(c) <= shown


def _room(fl: dict, sec: dict, report: list[str], house: tuple, heading: bool,
          shown: set[str]) -> list[dict] | None:
    """One room's sections: its heading (name, icon, title-row switches),
    then each group's label and cards. With ``heading`` False (the room is
    its own tab, which names it) the heading is kept only when it carries the
    room's switches. None when the room is hidden in Morph."""
    name = sec.get("title") or "Room"
    if sec.get("hidden"):
        report.append(f"{fl.get('title')} › {name}: hidden in Morph, so it was not brought over.")
        return None
    head: dict = {"type": "heading", "heading": name}
    if sec.get("icon"):
        head["icon"] = sec["icon"]
    pills = [header_switch(c) for g in sec.get("groups") or [] for c in g.get("cards") or []]
    if any(pills):
        head["entities"] = [{"entity": e, "tap_action": {"action": "toggle"}} for e in pills if e]
    first: list[dict] = [head] if heading or any(pills) else []
    groups: list[list[dict]] = []
    for g in sec.get("groups") or []:
        cards: list[dict] = []
        if g.get("label") and g.get("cards"):  # an empty group is drawn in Edit only
            words = g["label"] + (f" · {g['note']}" if g.get("note") else "")
            cards.append({"type": "heading", "heading": words, "heading_style": "subtitle"})
        for c in g.get("cards") or []:
            if header_switch(c):
                continue  # on the heading, where Morph drew it
            where = f"{fl.get('title')} › {name} › {c.get('name') or c.get('entity') or c.get('type')}"
            if kept_out(c, shown):
                report.append(f"{where}: other cards show everything in this list, so it was not brought over.")
                continue
            got = card(c, report, where, house)
            if got:
                cards.append(got)
        if cards:
            groups.append(cards)
    if heading:
        # A room on a floor's tab is one section, as it was in Morph.
        return [{"type": "grid", "cards": first + [c for g in groups for c in g]}]
    # A room that is its own tab: each group a section, laid out by HA.
    out = [first + (groups[0] if groups else [])] + groups[1:]
    return [{"type": "grid", "cards": cards} for cards in out if cards]


def to_lovelace(dash: dict, title: str = "", house: tuple = (), *, tabs: str = "floor",
                rail: bool = True, mirror: bool = False) -> tuple[dict, list[str]]:
    """(Lovelace config, report). ``dash`` is ``store.normalize``'s form;
    ``house`` the kinds this house's own copy of Morph's cards adds;
    ``tabs`` a tab per floor or per room (``section``); ``rail`` the room
    rail on every tab; ``mirror`` marks the copy to be written again from
    dashboard.yaml whenever it changes."""
    tabs = tabs if tabs in TABS else "floor"
    report: list[str] = []
    shown = shown_by_cards(dash)
    used: set = set()
    views = []
    view_morph = {**VIEW_MORPH, "rail": bool(rail)}
    theme = THEMES.get(dash.get("theme") or "auto")
    # Each tab: (title, icon, sections).
    tabs_out: list[tuple[str, str, list[dict]]] = []
    for fi, fl in enumerate(dash.get("floors") or []):
        if tabs == "floor":
            sections = []
            for sec in fl.get("sections") or []:
                sections += _room(fl, sec, report, house, True, shown) or []
            tabs_out.append((fl.get("title") or f"Floor {fi + 1}", "", sections))
            continue
        for sec in fl.get("sections") or []:
            got = _room(fl, sec, report, house, False, shown)
            if got is not None:
                tabs_out.append((sec.get("title") or "Room", str(sec.get("icon") or ""), got))
    for ti, (name, icon, sections) in enumerate(tabs_out):
        top = []
        if ti == 0:
            if dash.get("ask", True):
                top.append({"type": "custom:morph-ask-card"})
            if dash.get("scenes"):
                names = store.scene_names(dash["scenes"])
                top.append({"type": tag("scenes"),
                            "entities": [r["entity"] if isinstance(r, dict) else r for r in dash["scenes"]],
                            **({"options": {"names": names}} if names else {})})
        if top:
            sections.insert(0, {"type": "grid", "cards": top})
        view = {"title": name, "path": _slug(name, used)}
        if icon:
            view["icon"] = icon
        view.update({"type": "sections", "max_columns": 4, "sections": sections, "morph": dict(view_morph)})
        if theme:
            view["theme"] = theme
        views.append(view)
    if not views:
        views.append({"title": "Home", "path": "home", "type": "sections", "max_columns": 4, "sections": [],
                      "morph": dict(view_morph)})
    if dash.get("story", True):
        report.append("The story line at the top is Morph's panel's own and was not brought over.")
    if dash.get("coming_up", True):
        report.append("Coming up is Morph's panel's own and was not brought over.")
    out: dict = {"title": title or dash.get("title") or "Home", "views": views}
    if mirror:
        out["morph"] = {"mirror": {"tabs": tabs, "rail": bool(rail)}}
    return out, report


def from_morph_view(view: dict) -> dict | None:
    """A view a 5.0 conversion wrote as ``custom:morph-view``, as HA's own
    sections view (5.1): the same sections and cards, its ``morph`` switches
    kept (the layer reads them on a sections view), reordering and folding
    off unless the view had turned them on by name. None when it is not one."""
    if not isinstance(view, dict) or view.get("type") != "custom:morph-view":
        return None
    out = {k: v for k, v in view.items() if k != "type"}
    out["type"] = "sections"
    out.setdefault("max_columns", 4)
    had = view.get("morph") if isinstance(view.get("morph"), dict) else {}
    out["morph"] = {**VIEW_MORPH, **{k: bool(had[k]) for k in ("rail",) if k in had}}
    return out


def migrate(config: dict) -> tuple[dict, int]:
    """(config, how many views changed): every Morph view a sections view."""
    if not isinstance(config, dict) or not isinstance(config.get("views"), list):
        return config, 0
    views, n = [], 0
    for v in config["views"]:
        new = from_morph_view(v)
        views.append(new if new is not None else v)
        n += new is not None
    return ({**config, "views": views} if n else config), n


def without_cases(config: dict) -> tuple[dict, int]:
    """(config, how many went): the cards of brAIn's cases an older
    conversion put on a dashboard, taken off it. They are known by where it
    wrote them: a room's first card, for the room's area, or the first tab's
    first, beside Ask. One anywhere else, or with anything set, is a person's
    own."""
    if not isinstance(config, dict) or not isinstance(config.get("views"), list):
        return config, 0
    views, n = [], 0
    for v in config["views"]:
        if not (isinstance(v, dict) and v.get("type") == "sections" and isinstance(v.get("morph"), dict)
                and isinstance(v.get("sections"), list)):
            views.append(v)
            continue
        sections = []
        for j, sec in enumerate(v["sections"]):
            cards = sec.get("cards") if isinstance(sec, dict) else None
            i = _case_card(cards, not views and j == 0) if isinstance(cards, list) else None
            if i is not None:
                n += 1
                sec = {**sec, "cards": cards[:i] + cards[i + 1:]}
                if not sec["cards"]:
                    continue  # it held nothing else
            sections.append(sec)
        views.append({**v, "sections": sections})
    return ({**config, "views": views} if n else config), n


def _case_card(cards: list, top: bool) -> int | None:
    """Where a conversion's case card stands in a section's cards; ``top`` is
    the dashboard's first section, the one that could hold every room's."""
    for i, c in enumerate(cards):
        if not isinstance(c, dict):
            return None
        if c.get("type") == "custom:morph-cases-card":
            before = {b["type"] for b in cards[:i]}
            ours = before <= {"heading"} if set(c) == {"type", "area"} else \
                top and set(c) == {"type"} and before <= {"custom:morph-ask-card"}
            return i if ours else None
        if c.get("type") not in ("heading", "custom:morph-ask-card"):
            return None
    return None
