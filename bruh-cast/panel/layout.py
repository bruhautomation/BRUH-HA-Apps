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
from rooms import OPENS_THE_HOUSE, PARTS, Rooms, arming, domain, reading, short, state

WIDE, HIGH = 1280, 800
MAX_BYTES = 64 * 1024
MAX_PAGES, MAX_PARTS, MAX_CONTROLS, MAX_SHAPES = 16, 80, 30, 600
MAX_TABS, MAX_ROWS, MAX_CAMERAS, MAX_CHARTS = 8, 7, 8, 2
THEMES = ("day", "evening", "night", "medium", "dark")
COLORS = ("plate", "light_edge", "dark_edge", "hole", "text", "quiet", "key", "key_low", "accent", "main",
          "main_text", "hole_text", "cap", "heat", "cool", "good", "bad")
HARDWARE = ("header", "fader", "dial", "blind", "slide", "switches", "key", "whites", "thermostats", "chart", "cameras")
NEW = {"whites", "thermostats", "chart", "cameras"}          # what a program before 0.3 cannot draw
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
    "lock": (("lock",), "lock.lock", None),                     # never unlock: that takes a slide
    "arm": (("alarm_control_panel",), "", None),                # and so does turning an alarm off
}
SEVERAL = ("on", "off", "lock")              # what one tap can do to more than one thing
WHITES = {"Candle": 2200, "Warm": 2700, "White": 4000, "Daylight": 6000}
CHART_COLORS = ("#7f8ff0", "#c98a2b", "#2fa898", "#d9685a", "#b56fd6", "#86a83a", "#c6ccd3")
SKY = {"sunny": "weather-sunny", "clear-night": "weather-night", "partlycloudy": "weather-partly-cloudy",
       "partly-night": "weather-night-partly-cloudy", "cloudy": "weather-cloudy", "fog": "weather-fog", "rainy": "weather-rainy",
       "pouring": "weather-pouring", "snowy": "weather-snowy", "snowy-rainy": "weather-snowy-rainy", "hail": "weather-hail",
       "lightning": "weather-lightning", "lightning-rainy": "weather-lightning-rainy", "windy": "weather-windy",
       "windy-variant": "weather-windy-variant", "exceptional": "alert-circle-outline"}

_SHAPE = {"at", "of", "color", "alpha", "show", "turn", "spin"}
FIELDS = {
    "header": {"at", "name", "date"},
    "fader": {"at", "of", "name", "page"},
    "dial": {"at", "of", "name"},
    "blind": {"at", "of", "name"},
    "slide": {"at", "of", "name"},
    "switches": {"at", "of", "names"},
    "key": {"at", "name", "sub", "main", "color", "run", "page", "do", "of", "with", "lamp", "icon", "size", "set", "match", "wait", "does", "over"},
    "whites": {"at", "of", "names", "across"},
    "thermostats": {"at", "of", "names"},
    "chart": {"at", "rooms", "heating", "weather"},
    "cameras": {"at", "of", "names"},
    "control": {"at", "of", "name", "run", "page", "do", "with"},
    "box": _SHAPE | {"round", "look"},
    "circle": _SHAPE | {"look"},
    "arc": _SHAPE | {"from", "to", "wide"},
    "line": _SHAPE | {"wide"},
    "path": _SHAPE | {"path", "view"},
    "icon": _SHAPE | {"icon"},
    "text": (_SHAPE | {"text", "size", "bold", "align", "lines"}) - {"turn", "spin"},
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


def state_text(row: dict | None, what: str = "", most: int = 120) -> str:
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
    return (said + ("" if unit in ("", "%", "°", "°C", "°F") else " ") + unit)[:most]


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
        self.cameras: set[str] = set()                   # whose pictures it shows
        self.charts: dict[str, dict] = {}                # what each chart is of: see charts.py
        self.new = False                                 # it needs a program of 0.3 or later
        self._long: set[str] = set()                     # what is read over more than one line
        self._things: dict[str, dict] = {}
        self._shapes = 0
        self._made: dict[str, dict] = {}
        self._where = "The file"
        self._only(data, {"name", "look", "colors", "controls", "bar", "pages"})
        look = data.get("look", "auto")
        if look not in ("auto", "vesper", *THEMES):
            self._no("`look` is auto, vesper, day, evening, night, medium or dark")
        if look == "vesper":
            theme = "dark" if theme in ("night", "dark") else "medium"
        elif look != "auto":
            theme = look
        self.new = theme in ("medium", "dark")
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
        self._under = [self._page(p["under"]) if p.get("under") is not None else 0 for p in pages]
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
        bar = self._bar(data.get("bar"))
        for number, (name, page) in enumerate(zip(self._names, pages), 1):
            self._where = f"Page {name}"
            self._only(page, {"name", "parts", "under"})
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
            under = self._under[number - 1]
            out += [{**tab, "here": True} if tab.get("page") in (number, under) else tab for tab in bar]
            self.room["pages"].append({"name": name, "parts": out, **({"under": under} if under else {})})
            self.new = self.new or bool(under)
        self.room["things"] = [*self._things.values(), *({"id": k, "name": "", "kind": "text"} for k in self.reads)]

    def states(self, line: dict[str, dict]) -> dict[str, dict]:
        """How everything on it is now, as a screen shows it."""
        return {e: state(e, line.get(e)) for e in self.moves} | {
            key: {"v": reading(line.get(e)), "t": state_text(line.get(e), what, 500 if key in self._long else 120)} for key, (e, what) in self.reads.items()}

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
            self._no("they are listed under all, day, evening, night, medium or dark")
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

    def _icon(self, value) -> str:
        """An icon's path, or none until it is at hand."""
        name = str(value or "")
        if not ICON.match(name):
            self._no("`icon` is a Material Design icon, like mdi:television")
        if name not in self.icons:
            self.wants.add(name)
        elif not self.icons[name]:
            self._no(f"there is no icon {name}")
        return self.icons.get(name, "")

    def _page(self, value) -> int:
        name = self._words(value, 30)
        if name not in self._names:
            self._no(f"there is no page {name!r}. There are {', '.join(self._names)}")
        return self._names.index(name) + 1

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
            if name == "ampm":
                return "{half}"
            if name in ("room", "clock", "date", "status", "name", "value"):
                return "{" + name + "}"
            thing = THING.match(name)
            if not thing:
                self._no(f"{{{name[:60]}}} is not known. Use {{room}}, {{clock}}, {{ampm}}, {{date}}, {{status}}, {{name}}, {{value}}, "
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
        rest = {k: v for k, v in row.items() if k not in ("kind", "when")}
        self.new = self.new or kind in NEW
        when = self._when(row["when"]) if row.get("when") is not None else {}
        out = self._shape(kind, rest, True) if kind in SHAPES else self._piece(kind, made, rest)
        return out and {**out, **when}

    def _when(self, value) -> dict:
        """It is there while any of these are on, or while none is."""
        if not isinstance(value, dict) or len(value) != 1 or next(iter(value)) not in ("any", "none"):
            self._no("`when` is `any:` or `none:`, with the things to look at: it is there while any of them is on, or none")
        of = next(iter(value.values()))
        of = of if isinstance(of, list) else [of]
        if not 1 <= len(of) <= 12:
            self._no("`when` looks at 1 to 12 things")
        self.new = True
        return {"when": {"of": [self._read(self._entity(e)) for e in of], **({"off": True} if "none" in value else {})}}

    def _piece(self, kind: str, made: dict | None, rest: dict) -> dict | None:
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
        elif kind == "header":
            if rest.get("name") is not None or rest.get("date") is not None:
                out |= {"name": self._words(rest.get("name"), 40), "date": rest.get("date") is True}
                self.new = True
        elif kind in NEW:
            out |= getattr(self, f"_{kind}")(rest)
        elif kind == "fader":
            out["of"] = self._of(rest, MOVES, "a fader", 12)
            if rest.get("page") is not None:
                out["page"], self.new = self._page(rest["page"]), True
        elif kind == "dial":
            out["of"] = self._of(rest, MOVES, "a dial")
        elif kind == "blind":
            out["of"] = self._of(rest, ("cover",), "a blind")
        elif kind == "slide":
            out["of"] = self._of(rest, ("lock", "alarm_control_panel"), "a slide")
            self.new = self.new or domain(out["of"][0]) != "lock"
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
            self._more_key(rest, out)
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

    def _more_key(self, row: dict, out: dict) -> None:
        """An icon in a key's middle, larger letters, and a countdown before it does anything."""
        if row.get("icon") is not None:
            out |= {"path": self._icon(row["icon"]), "view": 24}
        if row.get("size") is not None:
            out["size"] = self._number(row["size"], "size", 16, 120)
        if row.get("wait") is not None:
            over = row.get("over")
            if not isinstance(over, list) or len(over) != 4:
                self._no("a key with `wait:` needs `over: [x, y, width, height]`, where its countdown is shown")
            over = [self._number(v, "over", 0, 1280) for v in over]
            if over[2] < 500 or over[3] < 240:
                self._no("`over` has to be at least 500 wide and 240 high")
            does = row.get("does") or []
            if not isinstance(does, list) or len(does) > 8:
                self._no("`does` is a list of what it does, 8 lines at most")
            if not out.get("press"):
                self._no("`wait` is for a key with `run:` or `do:`")
            out |= {"wait": int(self._number(row["wait"], "wait", 1, 60)), "over": over,
                    "does": [self._words(d, 60) for d in does]}
        elif row.get("does") is not None or row.get("over") is not None:
            self._no("`does` and `over` belong to a key with `wait:`")
        self.new = self.new or any(row.get(k) is not None for k in ("icon", "size", "wait", "set", "match"))

    # -------------------------------------------------------- the larger ones

    def _bar(self, given) -> list[dict]:
        """The row of tabs at the foot of every page."""
        if given is None:
            return []
        self._where, self.new = "Bar", True
        if not isinstance(given, list) or not 2 <= len(given) <= MAX_TABS:
            self._no(f"it is a list of 2 to {MAX_TABS} tabs")
        wide, out = (1164 - 12 * (len(given) - 1)) / len(given), []
        for n, row in enumerate(given):
            self._where = f"Bar, tab {n + 1}"
            if not isinstance(row, dict):
                self._no("it needs `name:` and `page:`")
            self._only(row, {"name", "page", "icon", "text", "tones"})
            page = self._page(row.get("page") or row.get("name"))
            if self._under[page - 1]:
                self._no("a tab opens a page that is not under another")
            tones = row.get("tones") or {}
            if not isinstance(tones, dict) or len(tones) > 12:
                self._no("`tones` lists things and the color the tab has while each is on")
            if (row.get("icon") is None) == (row.get("text") is None):
                self._no("it needs an `icon:` or a `text:`")
            out.append({"kind": "tab", "at": [round(58 + n * (wide + 12), 1), 660, round(wide, 1), 106], "page": page,
                        "name": self._words(row.get("name"), 20) or self._names[page - 1],
                        "tones": [[self._read(self._entity(e)), self._color(c)] for e, c in tones.items()],
                        **({"path": self._icon(row["icon"]), "view": 24} if row.get("icon") is not None else
                           {"text": self._text(row["text"])})})
        return [{"kind": "box", "at": [58, 645, 1164, 3], "color": "light_edge", "round": 2}, *out]

    def _named(self, row: dict, of: list[str]) -> list[dict]:
        names = row.get("names") or []
        if not isinstance(names, list) or len(names) > len(of):
            self._no("`names` is a list, one for each thing")
        names = [self._words(n, 30) for n in names] + [""] * len(of)
        area = self.rooms.known[self.area]["name"]
        return [{"k": e, "name": n or short(self.rooms.things[e]["name"], area)} for e, n in zip(of, names)]

    def _whites(self, row: dict) -> dict:
        names = row.get("names") or WHITES
        if not isinstance(names, dict) or not 2 <= len(names) <= 8:
            self._no("`names` is 2 to 8 names, each with its color temperature, like Warm: 2700")
        return {"of": self._of(row, ("light",), "a light", 12), "cols": int(self._number(row.get("across", 4), "across", 1, 8)),
                "list": [{"k": "", "name": self._words(n, 20), "kelvin": self._number(k, str(n)[:20], 1000, 12000)}
                         for n, k in names.items()]}

    def _thermostats(self, row: dict) -> dict:
        if self._at(row)[3] < 480 or self._at(row)[2] < 340:
            self._no("it needs a place at least 340 wide and 480 high")
        of = self._of(row, ("climate",), "a thermostat", 3)
        return {"list": self._named(row, of)}

    def _cameras(self, row: dict) -> dict:
        of = row.get("of")
        of = of if isinstance(of, list) else [of]
        if not 1 <= len(of) <= MAX_CAMERAS:
            self._no(f"`of` is 1 to {MAX_CAMERAS} cameras")
        for entity in of:
            if domain(self._entity(entity)) != "camera":
                self._no(f"{entity} is not a camera")
            self._allowed(entity)
            self.cameras.add(entity)
        return {"list": self._named(row, of)}

    def _chart(self, row: dict) -> dict:
        """What is drawn of the last day; charts.py asks Home Assistant for it."""
        if len(self.charts) >= MAX_CHARTS:
            self._no(f"there can be {MAX_CHARTS} charts")
        key, views, spec = f"chart{len(self.charts) + 1}", [], {}
        for kind, title in (("rooms", "Rooms"), ("heating", "Heating")):
            if row.get(kind) is None:
                continue
            given, rows = row[kind], []
            if not isinstance(given, list) or not 1 <= len(given) <= MAX_ROWS:
                self._no(f"`{kind}` is a list of 1 to {MAX_ROWS} lines")
            for n, one in enumerate(given):
                if not isinstance(one, dict):
                    self._no(f"each of `{kind}` needs `of:`")
                self._only(one, {"of", "name", "short", "color", "shown"})
                of = one.get("of")
                of = of if isinstance(of, list) else [of]
                if of == ["set"]:
                    if kind != "heating":
                        self._no("`of: set`, what the thermostats are set to, belongs in `heating`")
                    rows.append({"k": "set", "name": self._words(one.get("name"), 14) or "Set to", "on": one.get("shown") is not False})
                    continue
                if not 1 <= len(of) <= 3:
                    self._no("a line is of one thing, or of 3 at most")
                for entity in of:
                    if domain(self._entity(entity)) not in ("sensor", "climate"):
                        self._no(f"{entity} is not a sensor or a thermostat")
                color = self._color(one["color"]) if one.get("color") is not None else CHART_COLORS[n % len(CHART_COLORS)]
                if isinstance(color, list):
                    self._no("a line has one color")
                name = self._words(one.get("name"), 14) or short(self.rooms.things[of[0]]["name"], "")[:14]
                spec.setdefault("rows", {})["+".join(of)] = of
                rows.append({"k": "+".join(of), "name": name, "short": self._words(one.get("short"), 8) or name[:8],
                             "color": color, "on": one.get("shown") is not False})
            views.append({"kind": kind, "name": title, "rows": rows})
        icons = {}
        if row.get("weather") is not None:
            of = row["weather"] if isinstance(row["weather"], list) else [row["weather"]] * 2
            if len(of) != 2 or any(domain(self._entity(e)) != "weather" for e in of):
                self._no("`weather` is a weather thing, or two: the one for the hours and the one for the days")
            spec["weather"] = of
            views.append({"kind": "weather", "name": "Weather"})
            icons = {k: self._icon("mdi:" + v) for k, v in SKY.items()}
        if not views:
            self._no("it needs `rooms:`, `heating:` or `weather:`")
        self.charts[key] = spec
        return {"name": key, "views": views, "icons": icons}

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
        ways = [k for k in ("run", "page", "do", "set", "match") if row.get(k) is not None]
        if len(ways) != 1:
            self._no("it needs one of `run:` (a scene, a script or now), `page:` (another page's name), `do:` with `of:`, "
                     "`set:` (things and how far each is) or `match:` (lights to bring to one level)")
        if ways[0] == "page":
            return {"page": self._page(row["page"]), "light": "page"}
        if ways[0] == "set":
            if not isinstance(row["set"], dict) or not 1 <= len(row["set"]) <= 20:
                self._no("`set` lists 1 to 20 things, each with a number from 0 to 100")
            return {"set": {self._touch(e, MOVES[:3] + FLIPS, "set by a key"): self._number(v, "set", 0, 100)
                            for e, v in row["set"].items()}, "light": "set"}
        if ways[0] == "match":
            of = row["match"]
            if not isinstance(of, list) or not 2 <= len(of) <= 12:
                self._no("`match` is a list of 2 to 12 lights")
            return {"match": [self._touch(e, ("light",), "matched") for e in of]}
        if ways[0] == "run" and row["run"] == "now":
            self.presses["now"] = ("now",)
            return {"press": "now"}
        verb = "run" if ways[0] == "run" else {True: "on", False: "off"}.get(row["do"], str(row["do"]))    # YAML's yes and no
        if verb not in VERBS:
            self._no(f"`do` is one of {', '.join(v for v in VERBS if v != 'run')}")
        kinds, action, takes = VERBS[verb]
        many = row.get("of") if verb in SEVERAL and isinstance(row.get("of"), list) else None
        if many is not None and not 1 <= len(many) <= 12:
            self._no(f"{verb} works on 1 to 12 things at once")
        for entity in many or [row["run"] if ways[0] == "run" else row.get("of")]:
            entity = self._entity(entity)
            if domain(entity) not in kinds:
                self._no(f"{entity} cannot do that. {verb} takes a {', '.join(kinds)}")
            self._allowed(entity)
        if many:
            if len({domain(e) for e in many}) > 1:
                self._no("things of one kind at a time")
            self.new = True
            press = "|".join((verb, *many))
            self.presses[press] = (action.format(domain=domain(entity)), many, {})
            return {"press": press}
        if verb == "arm":
            self.new = True
            try:
                action = arming(self.rooms.things[entity]["a"], self._words(row.get("with"), 20))
            except HouseError as err:
                self._no(str(err).rstrip("."))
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
            follows = domain(entity) != "alarm_control_panel" and self.rooms.may(self.area, entity)
            item = self.rooms.item(entity) if follows else None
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
            out |= {"kind": "path", "path": self._icon(row.get("icon")), "view": 24}
        if kind == "text":
            out["text"] = self._text(row.get("text"))
            if not out["text"]:
                self._no("it needs `text:`")
            out.setdefault("size", 28)
            if row.get("lines") is not None:
                out["lines"], self.new = int(self._number(row["lines"], "lines", 1, 12)), True
                self._long |= set(WORD.findall(out["text"]))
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
