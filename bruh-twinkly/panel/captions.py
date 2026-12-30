"""What a look's card says about it: the tag, and the line under its name.

Both are worked out from the look's settings when they are shown and never
stored, so neither can be left behind when a look, or one beside it, changes.
A line somebody wrote is theirs and is shown as it is (`looks.Looks`).

A line says what a person would see on the tree, in everyday words. Two looks
that would read the same are told apart by what sets the later one off from
the earlier: "Like Porch, but with fewer glints."
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from itertools import chain, count

import compose
import effects
import old_lines
from old_lines import WAYS, covers, pace, speed_pace, where

LINE_MAX = 140  # as long as Home Assistant lets a look's line be

# The style on Create that each kind of layer looks like.
_STYLE = {
    "gradient": "glow", "wave": "glow", "noise": "drift", "twinkle": "twinkle",
    "sparkle": "sparkle", "pulse": "breathe", "flicker": "candle",
}
_ALL_OFF = "All bulbs off."
_MANY = 65  # the density from which glints, or bulbs twinkling, are "many"

# How one look has less or more of something than another, and of what, where
# that is not the layer's own `_THINGS`.
_THINGS = {
    "solid": "color", "gradient": "colors", "wave": "bands", "noise": "patches",
    "twinkle": "twinkling", "sparkle": "glints", "pulse": "breathing", "flicker": "flickering",
}
_LESS_MORE = {
    "density": ("fewer", "more", {"twinkle": "bulbs twinkling", "snowfall": "flakes"}),
    "fade": ("shorter", "longer", {}),
    "width": ("narrower", "wider", {}),
    "repeat": ("fewer", "more", {"gradient": "stripes", "pulse": "swells"}),
    "sharpness": ("softer", "crisper", {"gradient": "edges", "wave": "edges"}),
    "scale": ("larger", "smaller", {}),
    "coverage": ("less", "more", {"noise": "of the tree covered"}),
    "contrast": ("softer", "stronger", {"noise": "contrast"}),
    "depth": ("gentler", "deeper", {}),
    "opacity": ("fainter", "stronger", {}),
    "turns": ("fewer", "more", {"gradient": "turns around the tree", "wave": "turns around the tree"}),
}


# The swatches under Whites in Create (`WHITES` in app.js), by what they are
# called there. `old_lines.color_name` goes by hue alone and calls the warm ones
# orange, so a white a person picked as a white is named as one here.
_WHITES = {
    "#FF9227": "candle white", "#FFA055": "warm white", "#FFB16E": "soft white",
    "#FFCEA6": "neutral white", "#FFE4CE": "cool white",
}


def color_name(value: str) -> str:
    """A plain name for a colour: one of Create's whites by its name there,
    any other by `old_lines.color_name`."""
    return _WHITES.get(str(value).strip().upper()) or old_lines.color_name(value)


def color_words(colors: list[str], most: int = 3) -> str:
    """"deep blue, teal and violet": a look's colours by name, three at most.
    `old_lines.color_words` with this module's names, which it cannot take
    (nothing in that module may change)."""
    names: list[str] = []
    for c in colors:
        name = color_name(c)
        base = name.removeprefix("deep ")
        if base in [n.removeprefix("deep ") for n in names]:
            # A dark and a bright one of the same colour read as that colour.
            names = [base if n.removeprefix("deep ") == base else n for n in names]
            continue
        names.append(name)
    shown = names[:most]
    if len(names) > most:
        return ", ".join(shown) + " and more"
    return shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]


# -- what can be seen ---------------------------------------------------------

def _lit(colors: list[str]) -> list[str]:
    """The colours that light a bulb: black is a bulb that is off."""
    return [c for c in colors if color_name(c) != "black"]


def _drawn(layer: dict) -> dict:
    """A layer with the settings that draw nothing taken out or set alike, so
    that what is left is what is seen."""
    out = dict(layer)
    region = out.get("region")
    if region and (region["from"], region["to"]) == (0, 100):
        del out["region"]
    colors = out.get("colors", [])
    if out["type"] == "solid" or (out["type"] in ("gradient", "noise") and out.get("coverage", 100) == 100
                                  and (len(set(colors)) == 1 or not _lit(colors))):
        # Every bulb the same colour all the time, whatever else is set.
        return {"type": "solid", "colors": colors[:1],
                **{k: out[k] for k in ("blend", "opacity", "region") if k in out}}
    if out["type"] == "pulse" and (out["axis"] == "none" or not out["repeat"]):
        out.update(axis="none", repeat=0)
    elif out.get("axis") == "none" and "repeat" in out:
        out["repeat"] = 1
    if "turns" in out and out["axis"] != "spiral":
        out["turns"] = 0
    return out


def _seen(look: dict) -> list[dict]:
    """The layers of a described look that can be seen, bottom first."""
    out: list[dict] = []
    for index, layer in enumerate(look["layers"]):
        layer = _drawn(compose.normalize_layer(layer, index))
        if not layer["opacity"] or not layer.get("depth", 1) or (layer["type"], layer.get("density")) == ("twinkle", 0):
            continue
        paints = "colors" in layer
        dark = paints and not _lit(layer["colors"])
        if dark and layer["blend"] in ("add", "screen", "lighten"):
            continue  # these add light, and black has none to add
        if paints and covers(layer):
            out = []
        # What only changes the light under it is seen where there is some.
        if out or not (dark or not paints or layer["blend"] == "multiply"):
            out.append(layer)
    return out


def _reach(layer: dict) -> float:
    """The part of the tree a layer is kept to, times how strongly it shows
    there, 0 to 1."""
    region = layer.get("region")
    part = (region["to"] - region["from"]) % 100 / 100 if region else 1.0
    return part * layer["opacity"] / 100


def _share(layer: dict) -> float:
    """How much of the tree a layer changes, 0 to 1: how many of the bulbs, and
    how strongly."""
    kind = layer["type"]
    if kind == "sparkle":
        # Each glint is over in seconds, so few are lit at once (`compose._layer`).
        amount = 0.0035 * layer["density"] / 100 * layer["fade"]
    else:
        amount = layer.get({"wave": "width", "noise": "coverage", "twinkle": "density",
                            "pulse": "depth", "flicker": "depth"}.get(kind, ""), 100) / 100
    return amount * _reach(layer)


def _on_a_pattern(layer: dict, seen: list[dict]) -> bool:
    """Whether a layer is only some glints on colours that stand still in a
    pattern: a blend, stripes, bands, patches or a part in another colour. The
    pattern is then what the tree looks like. Over one plain colour the glints
    are all there is to see, as in Create's Sparkle, and many show on anything."""
    if layer["type"] != "sparkle" or layer["density"] * _reach(layer) >= _MANY:
        return False
    still = [one for one in seen if "colors" in one and not compose.layer_moves(one)]
    for index, one in enumerate(still):
        if one["type"] == "solid":
            plain = not index or "region" not in one
        else:  # laid along no axis, its colours are the same on every bulb
            plain = one["type"] != "noise" and one["axis"] == "none"
        if not plain and _share(one) > _share(layer):
            return True
    return False


def tag(look: dict) -> str:
    """The tag on a card: a style's name on Create. A described look gets the
    style that what most of its tree is doing looks like, standing still too."""
    style = look["style"]
    if style == compose.STYLE:
        seen = _seen(look)
        moving = [layer for layer in seen if compose.layer_moves(layer) and not _on_a_pattern(layer, seen)]
        # Of two that change as much, colour before brightness, then the upper.
        main = max(reversed(moving), key=lambda one: (_share(one), "colors" in one), default=None)
        style = _STYLE[main["type"]] if main else "steady"
    return effects.STYLES[style]["label"]


# -- the line -----------------------------------------------------------------

def _in_words(look: dict, layer: dict, most: int = 3) -> str:
    """One layer as a person would see it: "6 stripes of red and white winding
    slowly up the tree". `most` is how many of its colours are named; a colour
    that is off is a dark gap, not a colour."""
    kind = layer["type"]
    how = {"very slow": " very slowly", "slow": " slowly", "medium": "", "lively": " quickly"}[
        pace(look, layer)] if compose.layer_moves(layer) else ""
    going = ""
    if "axis" in layer:
        verb, on, back, still = WAYS[layer["axis"]]
        forward = layer["cycles"] * (layer.get("turns", 1) if layer["axis"] == "spiral" else 1) >= 0
        going = f" {verb}{how} {on if forward else back}" if layer["cycles"] else f" {still}" if still else ""
    if kind == "flicker":
        return "flickering" + how + where(layer)
    if kind == "pulse":
        return ("breathing" + how if layer["axis"] == "none" else "with a swell" + going) + where(layer)

    lit = _lit(layer["colors"])
    names = color_words(lit, most) if lit else ""
    gaps = len(lit) < len(layer["colors"]) and layer["blend"] in ("normal", "multiply")
    if kind == "solid":
        text = names or ("unlit bulbs" if layer["opacity"] == 100 else "dimmed bulbs")
    elif kind in ("twinkle", "sparkle"):
        some = "a few " if layer["density"] <= 25 else "many " if layer["density"] >= _MANY else ""
        if not lit:
            text = f"{some}bulbs going dark" + (f"{how} in turn" if kind == "twinkle" else " for a moment")
        elif kind == "twinkle":
            text = f"{some}bulbs twinkling{how} in {names}"
        else:
            text = some + ("quick" if layer["fade"] < 15 else "long" if layer["fade"] >= 40 else "soft") \
                + f" glints of {names}"
        text += " with others going dark" if lit and gaps else ""
    elif kind == "gradient":
        many = layer["repeat"] * len(lit)
        what = ("stripe" if layer["sharpness"] >= 50 else "soft stripe" if len(lit) == 1 else "blend")
        many = layer["repeat"] if what == "blend" else many
        text = (f"{many} {what}s" if many > 1 else f"a {what}") + f" of {names}" \
            + (" with dark gaps" if gaps else "") + going
    elif kind == "wave":
        what = ("thin " if layer["width"] <= 15 else "wide " if layer["width"] >= 60 else "") \
            + ("band" if lit else "dark band")
        text = (f"{layer['repeat']} {what}s" if layer["repeat"] > 1 else f"a {what}") \
            + (f" of {names}" if lit else "") + (" with dark ones between" if lit and gaps else "") + going
    else:  # noise
        what = "patches" if layer["coverage"] < 100 else "a wash"
        text = (f"{what} of {names}" if lit else f"dark {what}") + (" with dark gaps" if lit and gaps else "")
        if layer["axis"] != "none" and layer["cycles"]:
            text += going.replace(" rolling", " drifting", 1)
        elif layer["flow"]:
            text += f" flowing{how}"
    return text + where(layer)


def _described(look: dict) -> Iterator[str]:
    """A described look: its layers from the top down, and what they do, said
    in full and then ever shorter.

    "Soft glints of gold over 6 stripes of red and white winding slowly up the
    tree, breathing slowly." The lowest layer that can be seen is the tree's
    background and keeps its colours longest: the others name fewer of theirs,
    then glints are left out, then the layers nearest the background, and what
    is left at the end is its colours alone.
    """
    seen = _seen(look)
    if not seen:
        yield _ALL_OFF
        return
    paint = [layer for layer in reversed(seen) if "colors" in layer]
    rest = [layer for layer in reversed(seen) if "colors" not in layer]
    still = not any(compose.layer_moves(layer) for layer in seen)
    first_out = sorted(range(len(paint) - 1), key=lambda i: (paint[i]["type"] != "sparkle", -i))
    tries = [(gone, most, 3, rest) for gone in range(len(paint)) for most in (3, 2, 1)]
    tries += [(len(paint) - 1, 1, 2, kept) for kept in (rest, [])]
    for gone, most, ground, kept in tries:
        words = [_in_words(look, layer, most) for i, layer in enumerate(paint[:-1]) if i not in first_out[:gone]]
        words.append(_in_words(look, paint[-1], ground))
        parts = [" over ".join(dict.fromkeys(words)), *dict.fromkeys(_in_words(look, one) for one in kept)]
        yield _sentence(", ".join(parts + ["steady"] * still))
    yield _sentence(color_words(_lit(paint[-1]["colors"])))


def _sentence(text: str) -> str:
    return f"{text[0].upper()}{text[1:]}."


def _made(look: dict) -> Iterator[str]:
    """A look made in Create, in full and then with fewer of its colours named:
    "Twinkle in red and green, very slow."."""
    style = effects.STYLES[look["style"]]
    lit = _lit(look["colors"])
    accent = _lit([look["accent"]]) if "accent" in style["uses"] else []
    if not lit and not accent:
        yield _ALL_OFF
        return
    for most in (3, 2, 1):
        names = color_words(lit, most) if lit else ""
        if "accent" in style["uses"]:
            text = f"{style['label']} of {color_words(accent) if accent else 'dark bulbs'}" \
                + (f" over {names}" if lit else "")
        else:
            text = f"{style['label']} in {names}"
        if lit and len(lit) < len(look["colors"]):
            text += " with some bulbs dark"
        yield text + (f", {speed_pace(look['speed'])}." if "speed" in style["uses"] else ".")


def _line(look: dict, room: int = LINE_MAX) -> str:
    """The fullest line that is no longer than `room`, or the shortest."""
    line = ""
    for line in _described(look) if look["style"] == compose.STYLE else _made(look):
        if len(line) <= room:
            break
    return line


# -- telling two apart --------------------------------------------------------

class _Apart:
    """What sets one look off from another, in words, with how much it shows."""

    def __init__(self):
        self.found: list[tuple[float, str]] = []

    def add(self, size: float, words: str) -> None:
        self.found.append((size, words))

    def amount(self, mine: float, theirs: float, less: str, more: str, of: str = "") -> None:
        if mine != theirs:
            size = abs(mine - theirs) / max(abs(mine), abs(theirs))
            word = ("slightly " if size < 0.2 else "") + (less if mine < theirs else more)
            self.add(size, f"with {word} {of}" if of else word)

    def setting(self, kind: str, key: str, mine: dict, theirs: dict) -> None:
        less, more, of = _LESS_MORE[key]
        self.amount(abs(mine[key]), abs(theirs[key]), less, more, of.get(kind) or _THINGS[kind])

    def colors(self, mine: list[str], theirs: list[str]) -> None:
        if mine == theirs:
            return
        if sorted(mine) == sorted(theirs):
            self.add(0.5, "with the colors in another order")
        elif list(map(color_name, mine)) == list(map(color_name, theirs)):
            self.add(0.5, "in slightly different colors")
        else:
            self.add(1.0, "in different colors")


def _in_short(layer: dict) -> str:
    """One layer in a few words: "glints of gold", "breathing"."""
    kind = layer["type"]
    if "colors" not in layer:
        return _THINGS[kind]
    lit = _lit(layer["colors"])
    if kind == "solid":
        return (color_words(lit) if lit else "unlit bulbs") + where(layer)
    thing = "blends" if kind == "gradient" else _THINGS[kind]
    return f"{thing} {'in' if kind == 'twinkle' else 'of'} {color_words(lit, 2)}" if lit else f"dark {thing}"


def _layers_apart(apart: _Apart, look: dict, other: dict) -> None:
    mine, theirs = _seen(look), _seen(other)
    mine.reverse()
    theirs.reverse()
    if [layer["type"] for layer in mine] != [layer["type"] for layer in theirs]:
        # Not the same kinds of layer: say what only one of them has.
        size = {_in_short(layer): _share(layer) for layer in mine + theirs}
        ours, others = Counter(map(_in_short, mine)), Counter(map(_in_short, theirs))
        for words in ours - others:
            apart.add(size[words], f"also with {words}")
        for words in others - ours:
            apart.add(size[words], f"without the {words}")
        return

    def rate(layer):
        return abs(layer.get("cycles", 0)) + layer.get("flow", 0)

    pairs = list(zip(mine, theirs))
    alike = all(rate(a) == rate(b) for a, b in pairs)
    if alike and any(rate(a) for a, _ in pairs):
        apart.amount(1 / look["loop"], 1 / other["loop"], "slower", "quicker")
    elif alike and look["loop"] != other["loop"] and any(map(compose.layer_moves, mine)):
        apart.add(0.05, f"repeating {'less' if look['loop'] > other['loop'] else 'more'} often")
    for a, b in pairs:
        kind = a["type"]
        thing = _THINGS[kind]
        if not alike:
            apart.amount(rate(a) / look["loop"], rate(b) / other["loop"], "slower", "quicker", thing)
        if "colors" in a:
            apart.colors(a["colors"], b["colors"])
            if a["blend"] != b["blend"]:
                apart.add(0.4, f"with the {thing} mixed in differently")
        if a.get("axis") != b.get("axis") or a.get("cycles", 0) * b.get("cycles", 0) < 0:
            apart.add(0.9, "moving another way" if compose.layer_moves(a) else "laid out another way")
        if a.get("region") != b.get("region"):
            apart.add(0.6, f"with the {thing} on another part of the tree")
        for key in _LESS_MORE:
            if key in a:
                apart.setting(kind, key, a, b)


def _found(look: dict, other: dict) -> list[tuple[float, str]]:
    """What sets `look` off from `other`: how much it shows and in words, what
    shows most first."""
    apart = _Apart()
    if look["style"] == other["style"] == compose.STYLE:
        _layers_apart(apart, look, other)
    elif look["style"] == other["style"]:
        uses = effects.STYLES[look["style"]]["uses"]
        apart.colors(look["colors"], other["colors"])
        if "accent" in uses:
            apart.colors([look["accent"]], [other["accent"]])
        if "density" in uses:
            apart.setting(look["style"], "density", look, other)
        if "speed" in uses:
            apart.amount(look["speed"], other["speed"], "slower", "quicker")
        if "strength" in uses:
            apart.amount(look["strength"], other["strength"], "gentler", "stronger", "movement")
        if look["arrange"] != other["arrange"] and len(look["colors"]) > 1:
            apart.add(0.9, "with the colors " + {"mixed": "mixed", "sequence": "in order", "bands": "in bands"}[
                look["arrange"]])
    apart.amount(look["brightness"], other["brightness"], "dimmer", "brighter")
    if look["seed"] != other["seed"]:
        apart.add(0.01, "with the bulbs shuffled")
    return sorted(apart.found, key=lambda one: -one[0])


def _differences(look: dict, other: dict) -> list[str]:
    return list(dict.fromkeys(words for _, words in _found(look, other)))


def _settings(look: dict) -> list:
    return [look.get(key) for key in (*effects.DEFAULT_LOOK, "layers", "loop")]


def _told_apart(look: dict, line: str, alike: list[dict], taken: set[str]) -> str:
    """`line`, or where another look has it already, `line` and what sets this
    one off from the first look it is like, or else from the latest."""
    if line not in taken:
        return line
    likes = (f"Like {other['name']}, but {words}." for other in alike[:1] + alike[:0:-1]
             for words in _differences(look, other))
    # Where nothing is left to say that another look does not say already; the
    # numbers never run out, so one of these is always new.
    much = f"Much like {alike[0]['name']}" if alike else line[:-1]
    for like in chain(likes, [f"{much}."], (f"{much} ({number})." for number in count(2))):
        told = f"{_line(look, LINE_MAX - len(like) - 1)} {like}" if alike else like
        if len(told) > LINE_MAX:
            told = like
        if not {like, told} & taken:
            taken.add(like)
            return told


def _same_as(look: dict, twin: dict) -> str:
    """The line of a look whose every setting is an earlier one's: it says so,
    so it never reads as that look's line alone."""
    same = f"Same as {twin['name']}."
    told = f"{_line(look, LINE_MAX - len(same) - 1)} {same}"
    return told if len(told) <= LINE_MAX else same


def line_alone(look: dict) -> str:
    """The line of a look, with nothing about the looks it is like."""
    return _line(look)


def twins(looks: list[dict]) -> dict[str, dict]:
    """The earliest look each later one copies in every setting, by the later
    one's id. `looks` is oldest first."""
    first: list[tuple[list, dict]] = []
    out: dict[str, dict] = {}
    for look in looks:
        mine = _settings(look)
        twin = next((one for settings, one in first if settings == mine), None)
        if twin:
            out[look["id"]] = twin
        else:
            first.append((mine, look))
    return out


def leads(versions: list[dict]) -> dict[str, str]:
    """What sets each version of a look off from the earlier version it is most
    like, by id: "Slower, compared with Porch 2." `versions` is oldest first,
    without exact copies. The first has none, and neither has one in a style no
    earlier version has, which its own line tells apart."""
    out: dict[str, str] = {}
    for index, look in enumerate(versions):
        best = None
        for other in reversed(versions[:index]):
            if other["style"] != look["style"]:
                continue
            found = _found(look, other)
            # What hardly shows is said only where nothing else differs.
            words = list(dict.fromkeys(w for size, w in found if size > 0.05)) or [w for _, w in found[:1]]
            if words and (best is None or len(words) < len(best[0])):
                best = (words, other)
        if best:
            words, other = best
            words = words if len(words) <= 3 else [*words[:2], "with other changes"]
            told = words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
            out[look["id"]] = f"{told[0].upper()}{told[1:]}, compared with {other['name']}."
    return out


def lines(looks: list[dict]) -> dict[str, str]:
    """The line of every look nobody wrote one for, by id. `looks` is all of a
    person's looks, oldest first, so a look is told apart from the ones made
    before it and its line stays as it is when another is saved.

    No two are the same but where the settings are, and then the later one
    says which look it is the same as."""
    taken = {str(look["blurb"]) for look in looks if look.get("blurb")}
    alike: dict[str, list[dict]] = {}
    out: dict[str, str] = {}
    for look in looks:
        if look.get("blurb"):
            continue
        line = _line(look)
        before = alike.setdefault(line, [])
        twin = next((one for one in before if _settings(one) == _settings(look)), None)
        out[look["id"]] = _same_as(look, twin) if twin else _told_apart(look, line, before, taken)
        taken.add(out[look["id"]])
        before.append(look)
    return out
