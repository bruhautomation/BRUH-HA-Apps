"""What a room's screen looks like: the file, and what a screen is told of it.

A layout is one YAML file per room, which a person or brAIn may write. This
reads it, refuses what it does not understand with a sentence that says where,
and makes what `controls/surface/room.go` draws. A room without a file has the
standard one, made here from what is in the room, in the same words, so there
is always something to start from.

A layout decides how things look and which of them are there. What a screen may
do is not its to decide: every thing it touches is asked of `Rooms.may`.
"""
from __future__ import annotations

import math
import re

import yaml

from house import HouseError
from rooms import OPENS_THE_HOUSE, PARTS, Rooms, domain, reading, short, state

WIDE, HIGH = 1280, 800
MAX_BYTES = 64 * 1024
MAX_PAGES, MAX_PARTS, MAX_CONTROLS, MAX_SHAPES = 6, 80, 30, 600
THEMES = ("day", "evening", "night")
COLORS = ("plate", "light_edge", "dark_edge", "hole", "text", "quiet", "key", "key_low", "accent", "main",
          "main_text", "hole_text")
HARDWARE = ("header", "fader", "dial", "blind", "slide", "switches", "key")
SHAPES = ("box", "circle", "arc", "line", "path", "icon", "text")
WAYS = ("up", "down", "left", "right", "turn", "tap", "none")
SHOWN = ("always", "on", "off", "held", "gone")
MOVES = ("light", "fan", "media_player", "cover", "climate")      # what has a place between 0 and 100
FLIPS = ("switch", "input_boolean", "light", "fan")
PATH = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9eE+\-., \n]{1,8000}$")
ICON = re.compile(r"^mdi:[a-z0-9-]{1,60}$")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
WORD = re.compile(r"\{([^{}]*)\}")
THING = re.compile(r"^([a-z_]+\.[a-z0-9_]{1,200})(?::([a-z0-9_]{1,60}))?$")
NEVER_READ = {"camera", "image", "device_tracker", "person", "conversation", "update"}
PRIVATE = re.compile(r"token|password|code|picture|url|latitude|longitude|gps")

# What a key can do to a thing, and to which kinds. {} is the key's own `with`.
VERBS = {
    "toggle": (FLIPS + ("media_player",), "{domain}.toggle", None),
    "on": (FLIPS + ("media_player",), "{domain}.turn_on", None),
    "off": (FLIPS + ("media_player",), "{domain}.turn_off", None),
    "play_pause": (("media_player",), "media_player.media_play_pause", None),
    "next": (("media_player",), "media_player.media_next_track", None),
    "previous": (("media_player",), "media_player.media_previous_track", None),
    "stop": (("media_player", "cover"), "", None),
    "volume_up": (("media_player",), "media_player.volume_up", None),
    "volume_down": (("media_player",), "media_player.volume_down", None),
    "source": (("media_player",), "media_player.select_source", "source"),
    "open": (("cover",), "cover.open_cover", None),
    "close": (("cover",), "cover.close_cover", None),
    "send": (("remote",), "remote.send_command", "command"),
    "press": (("button", "input_button"), "{domain}.press", None),
    "run": (("scene", "script"), "{domain}.turn_on", None),
}

_SHAPE = {"at", "of", "color", "alpha", "show", "turn", "spin"}
FIELDS = {
    "header": {"at"},
    "fader": {"at", "of", "name"},
    "dial": {"at", "of", "name"},
    "blind": {"at", "of", "name"},
    "slide": {"at", "of", "name"},
    "switches": {"at", "of", "names"},
    "key": {"at", "name", "sub", "main", "color", "run", "page", "do", "of", "with", "lamp"},
    "control": {"at", "of", "name", "run", "page", "do", "with"},
    "box": _SHAPE | {"round", "look"},
    "circle": _SHAPE | {"look"},
    "arc": _SHAPE | {"from", "to", "wide"},
    "line": _SHAPE | {"wide"},
    "path": _SHAPE | {"path", "view"},
    "icon": _SHAPE | {"icon"},
    "text": (_SHAPE | {"text", "size", "bold", "align"}) - {"turn", "spin"},
}


class LayoutError(HouseError):
    """What is wrong with a layout, and where."""


class _Plain(yaml.SafeLoader):
    """YAML without anchors: a few lines of those can stand for millions."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.events.AliasEvent):
            raise LayoutError("A layout cannot use YAML's & and * (anchors). Write it out, or make a control.")
        return super().compose_node(parent, index)


def read(text: str) -> dict:
    """The file as data, or a sentence."""
    if len(text.encode()) > MAX_BYTES:
        raise LayoutError(f"A layout can be {MAX_BYTES // 1024} KB at most.")
    try:
        data = yaml.load(text, Loader=_Plain)       # noqa: S506 - a SafeLoader
    except yaml.YAMLError as err:
        mark = getattr(err, "problem_mark", None)
        where = f" at line {mark.line + 1}" if mark else ""
        raise LayoutError(f"The file is not YAML{where}: {getattr(err, 'problem', None) or 'it cannot be read'}.") from None
    except RecursionError:
        raise LayoutError("The file is nested too deeply.") from None
    if not isinstance(data, dict):
        raise LayoutError("A layout starts with `pages:`.")
    return data


def state_text(row: dict | None, what: str = "") -> str:
    """How a thing that is only read is said."""
    if not row or row["s"] in (None, "unavailable", "unknown") and not what:
        return "–"
    a = row["a"]
    value = a.get(what) if what else row["s"]
    if value is None or isinstance(value, (list, dict)):
        return ""
    said = str(value)
    try:
        number = float(said)
        if math.isfinite(number) and "." in said:
            said = f"{number:.1f}".removesuffix(".0")
    except ValueError:
        said = said.replace("_", " ")
        said = said[:1].upper() + said[1:]
    unit = "" if what else str(a.get("unit_of_measurement") or "")
    return (said + ("" if unit in ("", "%", "°", "°C", "°F") else " ") + unit)[:120]


class Layout:
    """One room's, compiled: `room` is what a screen draws, `moves` what a
    finger may move there, `presses` what its keys do, `reads` what it shows."""

    def __init__(self, rooms: Rooms, area: str, data: dict, theme: str, now: dict | None, icons: dict[str, str],
                 forgive: bool = False) -> None:
        """forgive leaves out a part that is wrong, as when its thing has gone from Home Assistant, and
        says so in `problems`; without it the first wrong part is an error."""
        self.rooms, self.area, self.now, self.icons = rooms, area, now, icons
        self.problems: list[str] = []
        self.moves: set[str] = set()
        self.presses: dict[str, tuple] = {}
        self.reads: dict[str, tuple[str, str]] = {}      # "sensor.x:" -> the thing, and which attribute
        self.wants: set[str] = set()                     # icons not at hand
        self._things: dict[str, dict] = {}
        self._shapes = 0
        self._made: dict[str, dict] = {}
        self._where = "The file"
        self._only(data, {"name", "look", "colors", "controls", "pages"})
        look = data.get("look", "auto")
        if look not in ("auto", *THEMES):
            self._no("`look` is auto, day, evening or night")
        theme = theme if look == "auto" else look
        pages = data.get("pages")
        if not isinstance(pages, list) or not pages:
            self._no("it needs `pages:`, a list with at least one page")
        if len(pages) > MAX_PAGES:
            self._no(f"there can be {MAX_PAGES} pages")
        self._names = []
        for n, page in enumerate(pages, 1):
            if not isinstance(page, dict):
                self._no(f"page {n} needs `name:` and `parts:`")
            self._names.append(self._words(page.get("name"), 30) or f"Page {n}")
        controls = data.get("controls") or {}
        if not isinstance(controls, dict) or len(controls) > MAX_CONTROLS:
            self._no(f"`controls` is a list of names, {MAX_CONTROLS} at most, each with its parts")
        for name, row in controls.items():
            self._where = f"Control {str(name)[:40]}"
            if not NAME.match(str(name)) or name in FIELDS:
                self._no("a control's name is small letters, digits and _, and not one of the ready-made kinds")
            self._made[name] = self._control(row)
        self.room = {"name": self._words(data.get("name"), 40) or rooms.plan(area)["name"], "theme": theme,
                     "colors": self._colors(data.get("colors"), theme), "pages": []}
        for name, page in zip(self._names, pages):
            self._where = f"Page {name}"
            self._only(page, {"name", "parts"})
            parts = page.get("parts") or []
            if not isinstance(parts, list) or len(parts) > MAX_PARTS:
                self._no(f"`parts` is a list, {MAX_PARTS} at most")
            out = []
            for n, part in enumerate(parts, 1):
                self._where = f"Page {name}, part {n}"
                try:
                    if row := self._part(part):
                        out.append(row)
                except LayoutError as err:
                    if not forgive:
                        raise
                    self.problems.append(str(err))
            self.room["pages"].append({"name": name, "parts": out})
        self.room["things"] = [*self._things.values(), *({"id": k, "name": "", "kind": "text"} for k in self.reads)]

    def states(self, line: dict[str, dict]) -> dict[str, dict]:
        """How everything on it is now, as a screen shows it."""
        return {e: state(e, line.get(e)) for e in self.moves} | {
            key: {"v": reading(line.get(e)), "t": state_text(line.get(e), what)} for key, (e, what) in self.reads.items()}

    @property
    def watched(self) -> set[str]:
        return self.moves | {entity for entity, _ in self.reads.values()}

    # ---------------------------------------------------------------- small

    def _no(self, why: str):
        raise LayoutError(f"{self._where}: {why}.")

    def _only(self, row: dict, known: set[str]) -> None:
        for key in row:
            if key not in known:
                self._no(f"`{str(key)[:40]}` is not something it can have. It can have {', '.join(sorted(known))}")

    @staticmethod
    def _words(value, most: int) -> str:
        return "" if value is None or isinstance(value, (dict, list)) else " ".join(str(value).split())[:most]

    def _number(self, value, what: str, low=-4000.0, high=4000.0) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            self._no(f"`{what}` is a number from {low:g} to {high:g}")
        return value

    def _num(self, value, what: str, moves: bool, low=-4000.0, high=4000.0):
        """A number, or in a shape [at the bottom, at the top]."""
        if isinstance(value, list):
            if not moves:
                self._no(f"`{what}` is one number here. Two belong to a shape's")
            if len(value) != 2:
                self._no(f"`{what}` is one number, or two: at 0 and at 100")
            return [self._number(v, what, low, high) for v in value]
        return self._number(value, what, low, high)

    def _at(self, row: dict, moves: bool = False) -> list:
        at = row.get("at")
        if not isinstance(at, list) or len(at) != 4:
            self._no("it needs `at: [x, y, width, height]`")
        out = [self._num(v, "at", moves) for v in at]
        if not moves and (out[2] < 20 or out[3] < 20):
            self._no("it is too small to touch: `at` is [x, y, width, height], and 20 is the least")
        return out

    def _color(self, value):
        if isinstance(value, list) and len(value) == 2:
            return [self._color(v) for v in value]
        if not isinstance(value, str) or value not in COLORS and not HEX.match(value):
            self._no(f"a color is \"#rrggbb\", in quotation marks, or one of {', '.join(COLORS)}")
        return value

    def _colors(self, given, theme: str) -> dict:
        self._where = "Colors"
        if given is None:
            return {}
        if not isinstance(given, dict):
            self._no("they are listed under all, day, evening or night")
        self._only(given, {"all", *THEMES})
        out: dict[str, str] = {}
        for when in ("all", *THEMES):
            rows = given.get(when) or {}
            if not isinstance(rows, dict):
                self._no(f"`{when}` lists names and colors")
            self._only(rows, set(COLORS))
            for name, color in rows.items():
                if not isinstance(color, str) or not HEX.match(color):
                    self._no(f"{name} is \"#rrggbb\", in quotation marks")
                if when in ("all", theme):
                    out[name] = color
        return out

    # --------------------------------------------------------------- things

    def _entity(self, value) -> str:
        entity = str(value or "")
        if not THING.match(entity) or ":" in entity:
            self._no(f"{entity[:80] or 'nothing'} is not the name of a thing, like light.lamp")
        if entity not in self.rooms.things:
            self._no(f"Home Assistant has no {entity[:80]}")
        return entity

    def _touch(self, value, kinds: tuple, what: str) -> str:
        """A thing a finger moves here."""
        entity = self._entity(value)
        if domain(entity) not in kinds:
            self._no(f"{entity} cannot be {what}. That takes a {', '.join(kinds)}")
        self._allowed(entity)
        item = self.rooms.item(entity)
        if item is None:
            self._no(f"{entity} has nothing that can be set from 0 to 100")
        self.moves.add(entity)
        self._things[entity] = {**item, "name": short(item["name"], self.rooms.known[self.area]["name"])}
        return entity

    def _allowed(self, entity: str) -> None:
        if domain(entity) == "cover" and self.rooms.things[entity]["a"].get("device_class") in OPENS_THE_HOUSE:
            self._no(f"{entity} is a way into the house, so a screen may not move it")
        if not self.rooms.may(self.area, entity):
            self._no(f"this room's screens may not use {entity}. A person can allow it in Cast: Edit room › Also allowed")

    def _of(self, row: dict, kinds: tuple, what: str, most: int = 1) -> list[str]:
        of = row.get("of")
        of = of if isinstance(of, list) else [of]
        if not 1 <= len(of) <= most:
            self._no(f"`of` is {'one thing' if most == 1 else f'1 to {most} things'}")
        return [self._touch(e, kinds, what) for e in of]

    def _read(self, entity: str, what: str = "") -> str:
        """A thing that is only shown."""
        self._entity(entity)
        if domain(entity) in NEVER_READ or PRIVATE.search(what):
            self._no(f"{entity}{':' + what if what else ''} is not shown on a screen")
        key = f"{entity}:{what}"
        self.reads[key] = (entity, what)
        return key

    def _text(self, value) -> str:
        def word(found) -> str:
            name = found[1].strip()
            if name in ("room", "clock", "status", "name", "value"):
                return "{" + name + "}"
            thing = THING.match(name)
            if not thing:
                self._no(f"{{{name[:60]}}} is not known. Use {{room}}, {{clock}}, {{status}}, {{name}}, {{value}}, "
                         "{sensor.name} or {media_player.name:media_title}")
            return "{" + self._read(thing[1], thing[2] or "") + "}"
        return WORD.sub(word, self._words(value, 200))

    # ---------------------------------------------------------------- parts

    def _part(self, row) -> dict | None:
        if not isinstance(row, dict):
            self._no("it needs `kind:` and `at:`")
        kind = row.get("kind")
        made = self._made.get(kind) if isinstance(kind, str) else None
        if not made and kind not in HARDWARE + SHAPES:
            self._no(f"there is no kind {str(kind)[:40]!r}. There are {', '.join(HARDWARE + SHAPES)}, and what "
                     "`controls:` makes")
        rest = {k: v for k, v in row.items() if k != "kind"}
        if kind in SHAPES:
            return self._shape(kind, rest, True)
        self._where += f" ({kind})"
        self._only(rest, FIELDS["control" if made else kind])
        out: dict = {"kind": "control" if made else kind, "at": self._at(rest)}
        if made:
            self._shapes += len(made["parts"])
            self._enough()
            out |= {k: v for k, v in made.items() if k != "tap"}
            out["name"] = self._words(rest.get("name"), 40)
            touched = made["by"] not in ("tap", "none")
            if rest.get("of") is not None and not rest.get("do"):
                kinds = ("light",) if made.get("warmth") else MOVES if touched else MOVES + FLIPS
                out["of"] = self._of(rest, kinds, "moved by it")
                if made["by"] == "tap" and domain(out["of"][0]) == "climate":
                    self._no("a tap does nothing to a thermostat")
            elif touched:
                self._no("it is moved by a finger, so it needs `of:`")
            if out.get("of") and not out["name"]:
                out["name"] = self._things[out["of"][0]]["name"]
            if any(rest.get(k) is not None for k in ("run", "page", "do")):
                if made["by"] == "none":
                    self._no("its control has `by: none`, so nothing touches it")
                out |= self._press(rest)
                out.pop("light", None)
                if rest.get("do") and rest.get("of") is not None:
                    self._show(out, rest["of"])
        elif kind == "fader":
            out["of"] = self._of(rest, MOVES, "a fader", 12)
        elif kind == "dial":
            out["of"] = self._of(rest, MOVES, "a dial")
        elif kind == "blind":
            out["of"] = self._of(rest, ("cover",), "a blind")
        elif kind == "slide":
            out["of"] = self._of(rest, ("lock",), "a slide")
        elif kind == "switches":
            out["of"] = self._of(rest, FLIPS, "a switch", 6)
            names = rest.get("names") or []
            if not isinstance(names, list) or len(names) > len(out["of"]):
                self._no("`names` is a list, one for each thing")
            for entity, name in zip(out["of"], names):
                self._things[entity] = {**self._things[entity], "name": self._words(name, 30)}
        elif kind == "key":
            out |= {"main": rest.get("main") is True, "sub": self._words(rest.get("sub"), 60),
                    "name": self._words(rest.get("name"), 40), **self._press(rest)}
            if rest.get("color") is not None:
                out["color"] = self._color(rest["color"])
                if isinstance(out["color"], list):
                    self._no("a key has one color")
            if out.get("press") == "now":
                if not self.now:
                    return None         # at this time of day there is nothing for it to do
                out["name"], out["sub"] = out["name"] or self.now["name"], out["sub"] or self.now["sub"]
            lamp = rest.get("lamp")
            if lamp == "none":
                out.pop("light", None)
            elif lamp is not None:
                out["light"] = self._lamp(lamp)
            if not out["name"]:
                self._no("a key needs a `name:`")
        if kind in ("fader", "dial", "blind", "slide"):
            several = len(out["of"]) > 1
            out["name"] = self._words(rest.get("name"), 40) or ("Room" if several else self._things[out["of"][0]]["name"])
        return out

    def _lamp(self, value) -> str:
        """A thing whose being on lights a key. It is told as a number."""
        entity = self._entity(value)
        if domain(entity) in NEVER_READ:
            self._no(f"{entity} is not shown on a screen")
        return self._read(entity)

    def _show(self, out: dict, value) -> None:
        """A made key looks like the thing it works on, where that can be on or off."""
        out["of"] = [self._read(self._entity(value))]

    def _press(self, row: dict) -> dict:
        """What a tap does. A screen sends only the name of it, and only names given here are done."""
        ways = [k for k in ("run", "page", "do") if row.get(k) is not None]
        if len(ways) != 1:
            self._no("it needs one of `run:` (a scene, a script or now), `page:` (another page's name) or `do:` with `of:`")
        if ways[0] == "page":
            name = self._words(row["page"], 30)
            if name not in self._names:
                self._no(f"there is no page {name!r}. There are {', '.join(self._names)}")
            return {"page": self._names.index(name) + 1, "light": "page"}
        if ways[0] == "run" and row["run"] == "now":
            self.presses["now"] = ("now",)
            return {"press": "now"}
        verb = "run" if ways[0] == "run" else {True: "on", False: "off"}.get(row["do"], str(row["do"]))    # YAML's yes and no
        if verb not in VERBS:
            self._no(f"`do` is one of {', '.join(v for v in VERBS if v != 'run')}")
        kinds, action, takes = VERBS[verb]
        entity = self._entity(row["run"] if ways[0] == "run" else row.get("of"))
        if domain(entity) not in kinds:
            self._no(f"{entity} cannot do that. {verb} takes a {', '.join(kinds)}")
        self._allowed(entity)
        data = {}
        if takes:
            data[takes] = self._words(row.get("with"), 100)
            if not data[takes]:
                self._no(f"{verb} needs `with:`, the {takes}")
        action = action.format(domain=domain(entity)) or (
            "cover.stop_cover" if domain(entity) == "cover" else "media_player.media_stop")
        press = entity if verb == "run" else "|".join((verb, entity, *data.values()))
        self.presses[press] = (action, entity, data)
        light = "last" if verb == "run" else self._read(entity) if verb in ("toggle", "on") else ""
        return {"press": press, **({"light": light} if light else {})}

    # --------------------------------------------------------------- shapes

    def _enough(self) -> None:
        if self._shapes > MAX_SHAPES:
            self._no(f"that is more than {MAX_SHAPES} shapes, which is too much to draw at once")

    def _shape(self, kind: str, row: dict, on_page: bool) -> dict:
        self._where += f" ({kind})"
        known = FIELDS[kind] if on_page else FIELDS[kind] - {"of"}
        self._only(row, known)
        self._shapes += 1
        self._enough()
        moves = not on_page or row.get("of") is not None
        out: dict = {"kind": kind, "at": self._at(row, True)}
        if on_page and row.get("of") is not None:
            entity = self._entity(row["of"])
            item = self.rooms.item(entity) if self.rooms.may(self.area, entity) else None
            if item:        # it follows a finger that is on the thing elsewhere
                self.moves.add(entity)
                self._things.setdefault(entity, item)
                out["of"] = [entity]
            else:
                out["of"] = [self._read(entity)]
        for name, low, high in (("round", 0, 2000), ("wide", 0, 1000), ("from", -720, 720), ("to", -720, 720),
                                ("turn", -720, 720), ("spin", -3600, 3600), ("size", 6, 400), ("alpha", 0, 1)):
            if row.get(name) is not None:
                out[name] = self._num(row[name], name, True, low, high)
        if not moves and any(isinstance(v, list) for k, v in out.items() if k not in ("at", "of")) or (
                not moves and any(isinstance(v, list) for v in out["at"])):
            self._no("a number with two ends needs `of:`, the thing that moves it")
        if row.get("color") is not None:
            out["color"] = self._color(row["color"])
        if row.get("show") is not None:
            if row["show"] is True or row["show"] is False:       # YAML reads on and off as yes and no
                row["show"] = "on" if row["show"] else "off"
            if row["show"] not in SHOWN:
                self._no(f"`show` is one of {', '.join(SHOWN)}")
            out["show"] = row["show"]
        if kind in ("box", "circle") and row.get("look") is not None:
            if row["look"] not in ("flat", "raised", "sunk"):
                self._no("`look` is flat, raised or sunk")
            out["look"] = row["look"]
        if kind in ("arc", "line") and "wide" not in out:
            out["wide"] = 6
        if kind == "arc" and ("from" not in out or "to" not in out):
            self._no("it needs `from:` and `to:`, in degrees with 0 at the top")
        if kind == "path":
            if not PATH.match(str(row.get("path") or "")):
                self._no("`path` is an SVG path, like \"M4 4H20V20H4Z\"")
            out["path"], out["view"] = str(row["path"]), self._number(row.get("view", 24), "view", 1, 4000)
        if kind == "icon":
            name = str(row.get("icon") or "")
            if not ICON.match(name):
                self._no("`icon` is a Material Design icon, like mdi:television")
            out |= {"kind": "path", "path": self.icons.get(name, ""), "view": 24}
            if name not in self.icons:
                self.wants.add(name)
            elif not out["path"]:
                self._no(f"there is no icon {name}")
        if kind == "text":
            out["text"] = self._text(row.get("text"))
            if not out["text"]:
                self._no("it needs `text:`")
            out.setdefault("size", 28)
            out["bold"] = row.get("bold") is True
            align = row.get("align", "start")
            if align not in ("start", "middle", "end"):
                self._no("`align` is start, middle or end")
            out["align"] = align
        return out

    def _control(self, row) -> dict:
        if not isinstance(row, dict):
            self._no("it needs `box:`, `by:` and `parts:`")
        self._only(row, {"box", "by", "span", "sets", "parts"})
        box = row.get("box")
        if not isinstance(box, list) or len(box) != 2:
            self._no("it needs `box: [width, height]`, the size its parts are placed in")
        box = [self._number(v, "box", 10, 2000) for v in box]
        by = row.get("by", "none")
        if by not in WAYS:
            self._no(f"`by` is how a finger moves it: {', '.join(WAYS)}")
        if row.get("sets", "level") not in ("level", "warmth"):
            self._no("`sets` is level or warmth")
        parts = row.get("parts")
        if not isinstance(parts, list) or not 1 <= len(parts) <= MAX_PARTS:
            self._no(f"`parts` is a list of shapes, {MAX_PARTS} at most")
        where, out, before = self._where, [], self._shapes
        for n, part in enumerate(parts, 1):
            self._where = f"{where}, part {n}"
            kind = part.get("kind") if isinstance(part, dict) else None
            if kind not in SHAPES:
                self._no(f"a control is made of {', '.join(SHAPES)}")
            out.append(self._shape(kind, {k: v for k, v in part.items() if k != "kind"}, False))
        self._where, self._shapes = where, before      # they count where they are used
        long = box[0] if by in ("left", "right") else box[1]
        return {"box": box, "by": by, "span": self._number(row.get("span", long), "span", 10, 4000),
                "parts": out, **({"warmth": True} if row.get("sets") == "warmth" else {})}


# ------------------------------------------------------------- the standard one

def standard(rooms: Rooms, area: str, part: str = "") -> dict:
    """A room's layout before anybody made one: faders at the left, a dial and
    blinds at the right, keys along the bottom. part is the part of the day it
    is for, or none for all of them."""
    plan = rooms.plan(area)
    parts: list[dict] = [{"kind": "header", "at": [58, 18, 1164, 92]}]
    lights, knob, blinds = plan["lights"], plan["knob"][:1], plan["blinds"]
    lock, switches = ([], []) if blinds else (plan["lock"][:1], plan["switches"])
    top, bottom, high = 110, 618, 494
    side = 792 if knob or blinds or lock or switches else 1222
    if side == 792:
        low, tall = top, high
        if knob:
            half = (high - 16) / 2 if blinds or lock or switches else high
            size = min(218, half)
            parts.append({"kind": "dial", "at": [792, round(top + (half - size) / 2), 430, round(size)],
                          "of": knob[0]["id"], "name": knob[0]["name"]})
            low, tall = top + half + 16, high - half - 16
        if blinds:
            h = min(tall, 250)
            w = (430 - 14 * (len(blinds) - 1)) / len(blinds)
            for i, row in enumerate(blinds):
                parts.append({"kind": "blind", "at": [round(792 + i * (w + 14)), round(low + (tall - h) / 2), round(w), round(h)],
                              "of": row["id"], "name": row["name"]})
        else:
            y = low + (tall - (104 * bool(lock) + 86 * bool(switches) + 16 * bool(lock and switches))) / 2
            if lock:
                parts.append({"kind": "slide", "at": [792, round(y), 430, 104], "of": lock[0]["id"], "name": lock[0]["name"]})
                y += 120
            if switches:
                parts.append({"kind": "switches", "at": [792, round(y), 430, 86], "of": [r["id"] for r in switches],
                              "names": [r["name"] for r in switches]})
        side -= 44
    faders = [{"kind": "fader", "of": r["id"], "name": r["name"]} for r in lights]
    if len(faders) > 1:                             # one light is the room
        faders.insert(0, {"kind": "fader", "of": [r["id"] for r in lights], "name": "Room"})
    if faders:
        several = len(faders) > 1
        gap = 12 if len(faders) > 6 else 20
        one = min(150, (side - 58 - gap * (len(faders) - 1) - 14 * several) / (len(faders) + 0.25 * several))
        x = 58.0
        for i, row in enumerate(faders):
            w = one * 1.25 if several and i == 0 else one
            parts.append({**row, "at": [round(x), top, round(w), high]})
            x += w + gap + (14 if several and i == 0 else 0)
    keys = [{"kind": "key", "name": r["name"], "run": r["id"]} for r in plan["scenes"]]
    if any(rooms.now(plan, p) for p in ([part] if part else PARTS)):
        keys.append({"kind": "key", "run": "now", "main": True})
    if keys:
        one = (1164 - 18 * (len(keys) - 1)) / (len(keys) + 0.9 * (keys[-1]["run"] == "now"))
        x = 58.0
        for row in keys:
            w = one * 1.9 if row["run"] == "now" else one
            parts.append({**row, "at": [round(x), bottom, round(w), 136]})
            x += w + 18
    order = ("kind", "at", "of", "name", "names", "run", "main")
    return {"pages": [{"name": "Room", "parts": [{k: p[k] for k in order if k in p} for p in parts]}]}


class _Dumper(yaml.SafeDumper):
    pass


def written(data: dict) -> str:
    """A layout as a file somebody would write: a line for each part."""
    def line(value) -> str:
        return yaml.dump(value, Dumper=_Dumper, default_flow_style=True, sort_keys=False, allow_unicode=True, width=10**6).strip()
    out = []
    for key, value in data.items():
        if key == "pages":
            out.append("pages:")
            for page in value:
                out.append(f"  - name: {line({'n': page['name']})[4:-1]}\n    parts:")
                out += [f"      - {line(part)}" for part in page["parts"]]
        else:
            out.append(yaml.dump({key: value}, Dumper=_Dumper, sort_keys=False, allow_unicode=True).rstrip())
    return "\n".join(out) + "\n"
