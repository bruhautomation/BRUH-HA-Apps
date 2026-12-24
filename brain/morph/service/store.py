"""The dashboard document: read it, check it, write it, mirror it.

``/config/morph/dashboard.yaml`` is the one source of truth, and three
writers share it: Edit (through the integration, over the request folder),
brAIn (editing the file directly with its own tools), and an approved
suggestion (which is a brAIn run). This module is how a document becomes
something the frontend can trust:

* ``normalize`` fills what may be left out (ids, widths, colours) and
  drops what cannot be drawn, collecting a sentence per problem rather than
  refusing the file — a dashboard with one bad card is a dashboard with one
  missing card, never a blank screen;
* ``publish`` writes the JSON mirror the integration serves, stamped with a
  revision, so a save made against an older revision can be refused instead
  of silently overwriting somebody else's change (brAIn's, usually).

The schema is written out for brAIn in ``defaults/AGENTS.md``; a field this
module learns to read is a field that page has to describe.
"""
from __future__ import annotations

import copy
import functools
import hashlib
import json
import re
import time

import yaml
from yaml.composer import Composer

import cardfiles
import morphcode
import paths

COLORS = ("amber", "sand", "sky", "violet", "teal", "lime", "rose", "peach", "indigo")

# The card types the panel draws itself. Anything else is a Lovelace card
# passed through untouched (`type: lovelace` with its config under `card`,
# or any `custom:`/core card type written directly).
MORPH_TYPES = (
    "light", "light_group", "cover_group", "fan_group", "fan", "cover", "lock", "switch", "climate",
    "sensor", "readings", "meter", "media", "camera", "list", "person",
    "weather", "vacuum", "alarm", "scenes", "button", "entity", "note",
    "lovelace",
)

_SLUG = re.compile(r"[^a-z0-9]+")
ENTITY_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")


def slug(text: str, fallback: str = "x") -> str:
    s = _SLUG.sub("_", str(text or "").lower()).strip("_")
    return s[:48] or fallback


def _pre(prefix: str, text) -> str:
    """An id with its kind in front, exactly once — a normalised document
    normalised again must keep every id it had."""
    s = slug(text)
    return s if s.startswith(prefix) else prefix + s


def empty() -> dict:
    return {"title": "Home", "greeting": True, "story": True, "ask": True, "coming_up": True,
            "scenes": [], "floors": []}


UNREADABLE = "dashboard.yaml could not be read"
LEADING_SEPARATORS = " \t-\u2013\u2014:|\u00b7"


def clip_lines(text: str, limit: int, rest: str) -> str:
    """``text`` cut to whole lines within ``limit``, ending in a line that
    says how much was cut and where the rest is. A cut nobody marks reads
    as the end of the file, and a model then edits a dashboard it has only
    seen the top of. One helper, because a Tell and a learning pass both
    show brAIn part of dashboard.yaml."""
    text = (text or "").rstrip("\n")
    if len(text) <= limit:
        return text
    lines = text.split("\n")
    kept, size = [], 0
    for ln in lines:
        if size + len(ln) + 1 > limit:
            break
        kept.append(ln)
        size += len(ln) + 1
    cut = len(lines) - len(kept)
    return "\n".join(kept + [f"# … {cut} more line{'' if cut == 1 else 's'} cut; {rest}"])


_STR, _BOOL = "tag:yaml.org,2002:str", "tag:yaml.org,2002:bool"
_PLAIN = (_BOOL, "tag:yaml.org,2002:int", "tag:yaml.org,2002:float", "tag:yaml.org,2002:null")
_STATE_KEYS = ("state", "state_not", "running", "not_running")


class _Rules:
    """A dashboard file read the way Home Assistant's own editor reads one,
    where PyYAML's rules answer with something JSON cannot hold, or with
    true and false for a word: a date stays the text it was written as, so
    does a key (``on: green``), and a bare on or off as the state of an
    entity named beside it is that state (``{entity: …, state: on}``)."""

    yaml_implicit_resolvers = {
        first: [(tag, rx) for tag, rx in rows if tag != "tag:yaml.org,2002:timestamp"]
        for first, rows in yaml.SafeLoader.yaml_implicit_resolvers.items()}

    def flatten_mapping(self, node):
        super().flatten_mapping(node)
        keys = [k for k, _ in node.value if isinstance(k, yaml.ScalarNode)]
        for k in keys:
            if k.tag in _PLAIN:
                k.tag = _STR
        if not any(k.value in ("entity", "entities") for k in keys):
            return
        for k, v in node.value:
            if isinstance(k, yaml.ScalarNode) and k.value in _STATE_KEYS:
                for n in v.value if isinstance(v, yaml.SequenceNode) else [v]:
                    if isinstance(n, yaml.ScalarNode) and n.tag == _BOOL and n.value.lower() in ("on", "off"):
                        n.tag, n.value = _STR, n.value.lower()


class _Loader(_Rules, yaml.SafeLoader):
    """In Python: slower, and the one whose sentence about a bad file is shown."""


_LOADERS: tuple = (_Loader,)
if hasattr(yaml, "CSafeLoader"):
    class _FastLoader(_Rules, yaml.CSafeLoader):
        """The same, with the text read by libyaml (a sixth of the time).
        The tree is still built by PyYAML's own Composer: the C one runs off
        the end of its stack, and takes the service with it, on a file of
        brackets inside brackets that this one answers with an error."""

        check_node, get_node = Composer.check_node, Composer.get_node
        get_single_node, compose_document = Composer.get_single_node, Composer.compose_document
        compose_node, compose_scalar_node = Composer.compose_node, Composer.compose_scalar_node
        compose_sequence_node = Composer.compose_sequence_node
        compose_mapping_node = Composer.compose_mapping_node

        def __init__(self, stream):
            yaml.CSafeLoader.__init__(self, stream)
            Composer.__init__(self)

    _LOADERS = (_FastLoader, _Loader)

# What ``parse`` raises for a file that cannot be used.
BAD_YAML = (yaml.YAMLError, ValueError, TypeError, RecursionError)


@functools.lru_cache(maxsize=16)
def _parsed(text: str):
    for loader in _LOADERS:
        try:
            raw = yaml.load(text, Loader=loader)
            break
        except BAD_YAML:
            if loader is _LOADERS[-1]:
                raise
    json.dumps(raw)
    return raw


def parse(text: str):
    """Every dashboard, card and card type Morph reads goes through here.
    What comes back can be written as JSON: a value that cannot (a set, a
    ``!!binary``) is one of ``BAD_YAML`` here, not a mirror that fails to
    write on every pass. The same words are read once and handed out as a
    copy each time, because the same files are asked for all day."""
    return copy.deepcopy(_parsed(text))


def load_text(text: str) -> tuple[dict, list[str]]:
    """Parse and normalise. Never raises: an unreadable file comes back as
    an empty dashboard and the parser's own sentence."""
    try:
        raw = parse(text) if text and text.strip() else {}
    except BAD_YAML as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" (line {mark.line + 1})" if mark is not None else ""
        return empty(), [f"{UNREADABLE}{where}: {exc}"]
    return normalize(raw)


def file_text() -> str:
    """dashboard.yaml's text, "" when there is none. A byte that is not
    UTF-8 reads as a replacement mark, so the file still has a revision."""
    try:
        return paths.DASHBOARD.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def read() -> tuple[dict, list[str], str]:
    text = file_text()
    if "\ufffd" in text:
        try:
            paths.DASHBOARD.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            line = exc.object.count(b"\n", 0, exc.start) + 1
            return empty(), [f"{UNREADABLE} (line {line}): it is not saved as UTF-8 text"], text
        except OSError:
            pass  # gone since it was read; its text is what is judged
    dash, problems = load_text(text)
    return dash, problems, text


def _rows(value, problems: list[str], where: str) -> list:
    """A list the file gives, or nothing and a line saying so."""
    if isinstance(value, list):
        return value
    if value:
        problems.append(f"{where} must be a list")
    return []


def _state_words(value) -> list[str]:
    """The states a file names, as Home Assistant spells them. ``true`` is
    on to whoever wrote it, and an earlier release wrote a bare on or off
    back as 'True' or 'False'; a template sensor's state really can be
    True, so that word is kept beside it."""
    out: list[str] = []
    for v in value if isinstance(value, list) else [value]:
        if str(v) in ("True", "False"):
            out.append("on" if str(v) == "True" else "off")
        out.append(str(v))
    return list(dict.fromkeys(out))


def _when(raw) -> dict | None:
    """``when: {entity, state | state_not}``, or None when it asks nothing."""
    if not isinstance(raw, dict) or not isinstance(raw.get("entity"), str) or not ENTITY_RE.match(raw["entity"]):
        return None
    when: dict = {"entity": raw["entity"]}
    for key in ("state", "state_not"):
        v = raw.get(key)
        v = [v] if isinstance(v, (str, int, float, bool)) else v
        if isinstance(v, list) and v:
            when[key] = _state_words(v)[:8]
    return when if len(when) > 1 else None


def _entities(value) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    value = [v.get("entity") if isinstance(v, dict) else v for v in value]  # a Lovelace row: {entity: …}
    return [str(v).strip() for v in value if isinstance(v, str) and ENTITY_RE.match(v.strip())]


def _scene_rows(value) -> list:
    """The scenes a list names: an id each, or ``{entity, name}`` where the
    house gave one a name of its own. Read again, it comes back the same."""
    out: list = []
    for v in value if isinstance(value, list) else [value]:
        for eid in _entities(v if isinstance(v, str) else [v]):
            name = str(v.get("name") or "").strip()[:80] if isinstance(v, dict) else ""
            out.append({"entity": eid, "name": name} if name else eid)
    return out


def scene_names(rows: list) -> dict[str, str]:
    """The names in ``_scene_rows``'s rows, by scene: a card's ``options.names``."""
    return {r["entity"]: r["name"] for r in rows if isinstance(r, dict)}


def _scenes(raw: dict, ents: list[str]) -> tuple[list[str], dict | None]:
    """A scenes card's entities and options. A scene only one of its groups
    names is the card's too, so everything that asks what a card holds is
    told of it; and a name written on a row goes to ``options.names``, the
    one place it is then read from and changed in."""
    options = raw.get("options")
    opts = options if isinstance(options, dict) else {}
    rows = _scene_rows(raw.get("entities"))
    if isinstance(opts.get("groups"), list):
        groups = [g for g in opts["groups"] if isinstance(g, dict)]
        rows += [r for g in groups for r in _scene_rows(g.get("entities"))]
        opts = {**opts, "groups": [{**g, "entities": _entities(g.get("entities"))} for g in groups]}
    names = scene_names(rows)
    if names:
        given = opts.get("names") if isinstance(opts.get("names"), dict) else {}
        opts = {**opts, "names": {**names, **given}}
    return ents + [e for e in dict.fromkeys(_entities(rows)) if e not in ents], opts or options


def guess_type(entity: str) -> str:
    domain = entity.split(".", 1)[0]
    return {
        "light": "light", "fan": "fan", "cover": "cover", "lock": "lock",
        "switch": "switch", "input_boolean": "switch", "siren": "switch",
        "climate": "climate", "sensor": "sensor", "media_player": "media",
        "camera": "camera", "binary_sensor": "list", "person": "person",
        "device_tracker": "person", "weather": "weather", "vacuum": "vacuum",
        "alarm_control_panel": "alarm", "scene": "scenes", "script": "button",
        "button": "button", "input_button": "button", "automation": "switch",
    }.get(domain, "entity")


def _card(raw, problems: list[str], where: str, extra: tuple = ()) -> dict | None:
    if not isinstance(raw, dict):
        problems.append(f"{where}: a card must be a mapping")
        return None
    card: dict = {}
    options = raw.get("options")
    ctype = str(raw.get("type") or "").strip()
    # A Lovelace card written directly (`type: tile`, `type: custom:x`) is
    # wrapped, so the frontend has one shape to read.
    if ctype and ctype not in MORPH_TYPES and ctype not in extra:
        card["type"] = "lovelace"
        card["card"] = {k: v for k, v in raw.items() if k not in ("id", "span", "morph_name")}
    elif ctype == "lovelace":
        inner = raw.get("card")
        if not isinstance(inner, dict) or not inner.get("type"):
            problems.append(f"{where}: a lovelace card needs `card:` with a `type`")
            return None
        card["type"] = "lovelace"
        card["card"] = inner
    else:
        ents = _entities(raw.get("entities")) or _entities(raw.get("entity"))
        if ctype == "scenes":
            ents, options = _scenes(raw, ents)
        if ctype in ("note",):
            card["type"] = "note"
            card["text"] = str(raw.get("text") or "")[:2000]
        elif not ents:
            problems.append(f"{where}: no entity, so nothing to draw")
            return None
        else:
            card["type"] = ctype or guess_type(ents[0])
            if len(ents) == 1 and card["type"] not in ("scenes", "list", "readings"):
                card["entity"] = ents[0]
            else:
                card["entities"] = ents
                if card["type"] not in ("scenes", "list", "readings", *extra):
                    card["entity"] = ents[0]  # the rest stay in the file: nothing written there is dropped
                    problems.append(f"{where}: a {card['type']} card shows one entity, so only {ents[0]} is drawn. "
                                    "Write a card for each of the others.")
    for key in ("name", "icon", "unit"):
        if raw.get(key):
            card[key] = str(raw[key])[:80]
    if card.get("name"):
        # A dashboard generated before the separator went with the room
        # (#357) carries "- Bread Stretch" as a card's name; nobody means a
        # name to open on a dash, so the file reads right without a rebuild.
        card["name"] = card["name"].lstrip(LEADING_SEPARATORS) or card["name"]
    if raw.get("span") is not None:
        try:
            card["span"] = max(1, min(4, int(raw["span"])))
        except (TypeError, ValueError):
            pass  # a span that is not a number leaves the card its natural size
    if isinstance(raw.get("color"), str) and raw["color"] in COLORS:
        card["color"] = raw["color"]
    if isinstance(options, dict):
        card["options"] = options
        when = _when(options.get("when"))
        if when:
            card["options"] = {**options, "when": when}
    # Keep here (vision §11): a pin keeps the card in the Now band, always
    # (`true`) or while it is on (`active`, the written form of "always show
    # the printer while it runs").
    if raw.get("pin") is True or raw.get("pin") in ("always", "active"):
        card["pin"] = True if raw["pin"] in (True, "always") else "active"
    card["id"] = str(raw.get("id") or "")
    return card


def normalize(raw, where: dict | None = None) -> tuple[dict, list[str]]:
    """The dashboard as the panel draws it. ``where``, when given, is
    filled with each card's path in ``raw`` (keys and indexes), so one
    card's lines can be found in the file it was read from."""
    problems: list[str] = []
    if not isinstance(raw, dict):
        if raw not in (None, {}):
            problems.append("dashboard.yaml must be a mapping at the top")
        raw = {}
    out = empty()
    out["title"] = str(raw.get("title") or "Home")[:60]
    for flag in ("greeting", "story", "ask", "coming_up"):
        if flag in raw:
            out[flag] = bool(raw[flag])
    out["scenes"] = _scene_rows(raw.get("scenes"))
    if isinstance(raw.get("theme"), str) and raw["theme"] in ("auto", "dark", "light", "medium"):
        out["theme"] = raw["theme"]
    # Kept only where somebody set them, so a house that never did gets no
    # new line in its file: night_dim (off: night does not dim the page,
    # #343). room_marks went with the marks themselves: a room's title line
    # carries no chips or marks.
    for flag in ("night_dim",):
        if flag in raw:
            out[flag] = bool(raw[flag])
    # The machines Coming up gives a lane of their own (upcoming.js setLanes):
    # each {label, entities, running | not_running, attribute, word, color}.
    lanes = []
    for lane in raw.get("coming_up_lanes") or [] if isinstance(raw.get("coming_up_lanes"), list) else []:
        if not isinstance(lane, dict):
            continue
        ents = _entities(lane.get("entities")) or _entities(lane.get("entity"))
        if not ents:
            continue
        row = {"label": str(lane.get("label") or "Machines")[:40], "entities": ents[:20]}
        for key in ("running", "not_running"):
            v = lane.get(key)
            v = [v] if isinstance(v, (str, int, float, bool)) else v
            if isinstance(v, list) and v:
                row[key] = _state_words(v)[:12]
        for key in ("attribute", "word", "color", "id"):
            if isinstance(lane.get(key), str) and lane[key]:
                row[key] = lane[key][:40]
        lanes.append(row)
    if lanes:
        out["coming_up_lanes"] = lanes[:12]

    used: set[str] = set()
    # Types a copy of cards.js in /config/morph/frontend adds are Morph's own
    # for as long as that copy is served (morphcode.card_types).
    extra = tuple(morphcode.card_types())

    def unique(base: str) -> str:
        cand, n = base, 2
        while cand in used:
            cand = f"{base}_{n}"
            n += 1
        used.add(cand)
        return cand

    floors = raw.get("floors")
    top: tuple = ("floors",)
    if floors is None and isinstance(raw.get("sections"), list):
        floors = [{"title": out["title"], "sections": raw["sections"]}]
        top = ()
    for fi, fraw in enumerate(_rows(floors, problems, "`floors`")):
        if not isinstance(fraw, dict):
            problems.append(f"floor {fi + 1}: must be a mapping")
            continue
        ftitle = str(fraw.get("title") or f"Floor {fi + 1}")[:60]
        floor = {"id": unique(_pre("f_", fraw.get("id") or ftitle)), "title": ftitle,
                 "sections": []}
        if fraw.get("heading") is False:
            floor["heading"] = False
        for si, sraw in enumerate(_rows(fraw.get("sections"), problems, f"{ftitle}: `sections`")):
            if not isinstance(sraw, dict):
                problems.append(f"{ftitle} › section {si + 1}: must be a mapping")
                continue
            stitle = str(sraw.get("title") or "Section")[:60]
            sec = {"id": unique(_pre("s_", sraw.get("id") or stitle)), "title": stitle,
                   "color": sraw.get("color") if sraw.get("color") in COLORS else COLORS[si % len(COLORS)],
                   "width": 2, "groups": []}
            try:
                sec["width"] = max(1, min(4, int(sraw.get("width") or 2)))
            except (TypeError, ValueError):
                pass  # a width that is not a number keeps the default of 2
            if sraw.get("area"):
                sec["area"] = str(sraw["area"])[:64]
            if sraw.get("hidden"):
                sec["hidden"] = True
            # A room's own faint icon before its name (`mdi:…`).
            if isinstance(sraw.get("icon"), str) and re.fullmatch(r"[a-z0-9-]+:[a-z0-9-]+", sraw["icon"]):
                sec["icon"] = sraw["icon"]
            # A room whose controls ask before acting while its sleeper is
            # asleep (a child's room): `sleep_guard: true`.
            if sraw.get("sleep_guard") is True:
                sec["sleep_guard"] = True
            groups = sraw.get("groups")
            spath = (*top, fi, "sections", si) if top else ("sections", si)
            grouped = True
            if groups is None and sraw.get("cards"):
                groups = [{"cards": sraw["cards"]}]
                grouped = False
            for gi, graw in enumerate(_rows(groups, problems, f"{ftitle} › {stitle}: `groups`")):
                if not isinstance(graw, dict):
                    continue
                group = {"cards": []}
                if graw.get("label"):
                    group["label"] = str(graw["label"])[:40]
                if graw.get("note"):
                    group["note"] = str(graw["note"])[:80]
                # `when: {entity, state}`: the group shows only while that
                # entity is in that state (or one of a list of states).
                when = _when(graw.get("when"))
                if when:
                    group["when"] = when
                for ci, craw in enumerate(_rows(graw.get("cards"), problems, f"{ftitle} › {stitle}: `cards`")):
                    card = _card(craw, problems, f"{ftitle} › {stitle} › card {ci + 1}", extra)
                    if not card:
                        continue
                    inner = card.get("card") or {}
                    base = card.pop("id") or (card.get("entity") or inner.get("entity")
                                              or card.get("name")
                                              or (card.get("entities") or [card["type"]])[0])
                    cid = unique(_pre("c_", base))
                    group["cards"].append({"id": cid, **card})
                    if where is not None:
                        where[cid] = (*spath, *(("groups", gi) if grouped else ()), "cards", ci)
                # One with a heading is kept empty: somebody named it in Edit
                # and has yet to put a card in it. The page draws it in Edit only.
                if group["cards"] or group.get("label"):
                    sec["groups"].append(group)
            floor["sections"].append(sec)
        out["floors"].append(floor)
    return out, problems


def dump(dash: dict) -> str:
    """The document a person and brAIn read. Ids are kept, because Undo,
    notes and the usage log key on them, and losing them on a round trip
    would make every save look like a whole new dashboard."""
    header = ("# Morph dashboard. Edited by Morph's Edit mode, by brAIn, and by hand.\n"
              "# Every change is a git commit in this folder; see AGENTS.md for the schema.\n")
    return header + yaml.safe_dump(dash, sort_keys=False, allow_unicode=True, width=100)


def revision(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def publish(head: str = "") -> dict:
    """Write the mirror the integration serves. The revision is a hash of
    the file's text, so it moves with ANY change, including one made by an
    editor that never told anybody."""
    dash, problems, text = read()
    held = False
    if problems and problems[0].startswith(UNREADABLE):
        # A file that does not parse is somebody mid-edit, not a request
        # for an empty house: keep showing the last dashboard that read,
        # and say why it is not the file on disk.
        before = paths.read_json(paths.MIRROR, {}) or {}
        if isinstance(before.get("dashboard"), dict) and before["dashboard"].get("floors"):
            dash, held = before["dashboard"], True
    mirror = {"revision": revision(text), "commit": head, "dashboard": dash,
              "problems": problems, "held": held, "card_modules": cardfiles.rows(QUOTED_ID),
              "at": time.time()}
    paths.write_json_if_changed(paths.MIRROR, mirror)
    return mirror


def write(dash: dict) -> str:
    dash, _ = normalize(dash)
    text = dump(dash)
    paths.write_text(paths.DASHBOARD, text)
    paths.hand_to_brain(paths.DASHBOARD)
    return text


def _node_at(root, path: tuple):
    """The composed YAML node at ``path`` (mapping keys and sequence
    indexes), or None when the file's shape does not follow it."""
    node = root
    for step in path:
        if isinstance(step, int):
            if not isinstance(node, yaml.SequenceNode) or not 0 <= step < len(node.value):
                return None
            node = node.value[step]
        else:
            if not isinstance(node, yaml.MappingNode):
                return None
            hits = [v for k, v in node.value if isinstance(k, yaml.ScalarNode) and k.value == step]
            if len(hits) != 1:
                return None
            node = hits[0]
    return node


def splice_card(text: str, card_id: str, card: dict) -> str | None:
    """``text`` with one card's lines replaced by ``card`` and every other
    line, comment and blank as it was, or None when that cannot be done
    surely (the card is written in flow style, an anchor or a merge key
    shapes it, or the result would not read as the same dashboard with
    only that card changed). The caller then writes the whole file."""
    try:
        raw = parse(text)
        where: dict = {}
        before, problems = normalize(raw, where)
        path = where.get(card_id)
        root = yaml.compose(text, Loader=yaml.SafeLoader)
    except BAD_YAML:
        return None
    if not path or root is None:
        return None
    node, parent = _node_at(root, path), _node_at(root, path[:-1])
    if not isinstance(node, yaml.MappingNode) or not node.value or node.flow_style \
            or not isinstance(parent, yaml.SequenceNode) or parent.flow_style:
        return None
    lines = text.splitlines(keepends=True)
    first, col = node.start_mark.line, node.start_mark.column
    # A block collection ends where the next token starts (the next card's
    # line), so the card's last line is where its last scalar ends.
    tail = node.value[-1][1]
    while isinstance(tail, (yaml.MappingNode, yaml.SequenceNode)) and not tail.flow_style and tail.value:
        tail = tail.value[-1][1] if isinstance(tail, yaml.MappingNode) else tail.value[-1]
    end = tail.end_mark
    last = end.line if end.column > 0 else end.line - 1
    if not 0 <= first <= last < len(lines):
        return None
    prefix = lines[first][:col]
    if not re.fullmatch(r" *(- +)?", prefix):
        return None
    body = {"id": card_id, **{k: v for k, v in card.items() if k != "id"}}
    dumped = yaml.safe_dump(body, sort_keys=False, allow_unicode=True, width=100,
                            default_flow_style=False).rstrip("\n").split("\n")
    nl = "\r\n" if lines[last].endswith("\r\n") else "\n"
    block = [prefix + dumped[0] + nl] + [" " * col + ln + nl for ln in dumped[1:]]
    out = "".join(lines[:first] + block + lines[last + 1:])
    # The proof is the reading: the same dashboard, that one card changed.
    want = copy.deepcopy(before)
    for fl in want["floors"]:
        for sec in fl["sections"]:
            for g in sec["groups"]:
                g["cards"] = [dict(body) if c.get("id") == card_id else c for c in g["cards"]]
    want, _ = normalize(want)
    after, problems_after = load_text(out)
    if after != want or problems_after != problems:
        return None
    return out


def write_card(text: str, dash: dict, card_id: str) -> str:
    """Write ``dash``, in which one card changed, into the file ``text`` was
    read from: only that card's lines when it can be done surely, the whole
    document otherwise."""
    card = next((c for fl in dash.get("floors") or [] for sec in fl.get("sections") or []
                 for g in sec.get("groups") or [] for c in g.get("cards") or [] if c.get("id") == card_id), None)
    try:
        out = splice_card(text, card_id, card) if card is not None and text else None
    except Exception:  # noqa: BLE001 — a file shaped past the splice is written whole, never left half-done
        out = None
    if out is None:
        return write(dash)
    paths.write_text(paths.DASHBOARD, out)
    paths.hand_to_brain(paths.DASHBOARD)
    return out


def all_entities(dash: dict) -> list[str]:
    out: list[str] = []
    for fl in dash.get("floors") or []:
        for sec in fl.get("sections") or []:
            for g in sec.get("groups") or []:
                for c in g.get("cards") or []:
                    if c.get("entity"):
                        out.append(c["entity"])
                    out.extend(c.get("entities") or [])
    return out


def locate(dash: dict, card_id: str) -> tuple[str, str] | None:
    """(floor title, section title) of a card, for the path a prompt shows."""
    for fl in dash.get("floors") or []:
        for sec in fl.get("sections") or []:
            for g in sec.get("groups") or []:
                for c in g.get("cards") or []:
                    if c.get("id") == card_id:
                        return fl["title"], sec["title"]
    return None


# An entity id as Home Assistant writes one, and one quoted in card code.
ENTITY_ID = re.compile(r"[a-z_][a-z0-9_]*\.[a-z0-9_]+")
QUOTED_ID = re.compile(r"""(['"`])([a-z_][a-z0-9_]*\.[a-z0-9_]+)\1""")


def follow_rename(old: str, new: str) -> list[str]:
    """Home Assistant gave an entity a new id (#2085): point dashboard.yaml
    and this house's card files at it, so a card goes on showing the thing
    instead of "Unavailable" under an id that no longer exists. Only the
    exact id, as a whole id (``light.tree`` and never ``light.tree_2`` or
    ``sensor.light.tree``), and never across domains. Answers the files
    changed; the caller commits them, which is the Undo."""
    if not (ENTITY_ID.fullmatch(old or "") and ENTITY_ID.fullmatch(new or "")) or old == new \
            or old.split(".", 1)[0] != new.split(".", 1)[0]:
        return []
    pat = re.compile(r"(?<![\w.])" + re.escape(old) + r"(?![\w.])")
    files = [paths.DASHBOARD] + (sorted(paths.CARDS_DIR.glob("*.js")) if paths.CARDS_DIR.is_dir() else [])
    changed = []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        out = pat.sub(new, text)
        if out != text:
            paths.write_text(f, out)
            changed.append(f.name)
    return changed
