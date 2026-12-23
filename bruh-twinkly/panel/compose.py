"""Described looks: an effect written as layers, drawn by the same engine.

A built-in style (`effects.STYLES`) is one fixed recipe with a few dials. A
*described* look (style `composed`) is a short list of layers, each a
primitive with its own settings, stacked bottom to top like layers in a
paint program. It is what lets "a slow aurora rolling up the tree" or
"fireflies over deep blue" be drawn without a new style for each: brAIn (or
anyone) writes the layers, this module checks them and draws them.

It is data, never code. Every layer is one of `LAYER_TYPES`, every setting
is a number in a range, a word from a list or a colour, and anything else is
refused with a sentence that names the field (`layers[1].width ...`). There
is nothing to evaluate: no expressions, no formulas, no names looked up.

Everything stays a seamless loop. Time is the loop's phase (0..1); a motion
is a whole number of `cycles` per loop (for a wave of several colours, a
whole round of them: `_come_round`), a sparkle sits on a circle of time,
and a flowing pattern is a sum of waves whose every term repeats a whole
number of times. So the last frame flows into the first, however the
layers are stacked. A described loop is never shortened to fit a tree's
memory (that would speed it up); its frame rate is lowered instead.

And calm unless asked: the defaults are one slow cycle in a twenty-second
loop, and no bulb may turn from brightening to dimming (or back) more than
twice a second (`MAX_REVERSALS_PER_S`: one whole swing a second, far below
the three flashes a second where flashing light becomes a hazard). It is
held twice. `_reversals` bounds each layer from its settings: the fastest
part of its waveform, counted the way it is drawn (every colour of a moving
palette, twinkle's quicker bulbs, flicker's quickest part), and the layers'
sum is held to the cap, so a refusal names the quickest layer and the
setting to lower. Then `check_measured` draws the whole look on a test tree
and counts the reversals on the frames, so whatever the bound misses (two
layers multiplied, a palette that goes dark and light again) is still
refused before it reaches a tree. A look refused for being too quick
(`TooFast`) has a nearest calmer version that is not: `soften` finds it.
"""
from __future__ import annotations

import json
import math

import numpy as np

STYLE = "composed"
MAX_LAYERS = 6
MAX_COLORS = 8
LOOP_DEFAULT = 20
LOOP_MIN, LOOP_MAX = 4, 60
# A bulb may turn from brightening to dimming, or back, at most this often.
MAX_REVERSALS_PER_S = 2.0
# A change smaller than this (of 0..1 light, as seen) is not counted.
REVERSAL_DELTA = 0.02
# Flicker's parts run at 1x, 2x and 3x its cycles, each bulb up to this much quicker.
FLICKER_PARTS = ((0.55, 1.0), (0.3, 2.0), (0.15, 3.0))
FLICKER_JITTER = 0.15

AXES = ("height", "angle", "spiral", "radius", "index", "none")
BLENDS = ("normal", "add", "screen", "multiply", "lighten")

# Settings every layer that paints colour takes.
_PAINT = {
    "colors": ("colors", None),
    "blend": ("word", BLENDS, "normal"),
    "opacity": ("int", 0, 100, 100),
    "region": ("region", None),
}
# A modifier (pulse, flicker) changes the brightness of what is under it,
# so it has no colours and no blend.
_MODIFY = {
    "opacity": ("int", 0, 100, 100),
    "region": ("region", None),
}

# type -> setting -> spec. A spec is ("int", low, high, default),
# ("word", choices, default), ("colors", None) or ("region", None).
LAYER_TYPES: dict[str, dict] = {
    "solid": {**_PAINT},
    "gradient": {
        **_PAINT,
        "axis": ("word", AXES, "height"),
        "turns": ("int", -8, 8, 2),          # spiral only: turns from bottom to top
        "repeat": ("int", 1, 12, 1),         # how many times the colours repeat along the axis
        "sharpness": ("int", 0, 100, 0),     # 0 melts colour into colour, 100 is hard stripes
        "cycles": ("int", -30, 30, 0),       # how far it moves per loop; + is up / around / outward
    },
    "wave": {
        **_PAINT,
        "axis": ("word", AXES, "height"),
        "turns": ("int", -8, 8, 2),
        "repeat": ("int", 1, 40, 1),         # how many bands
        "width": ("int", 2, 100, 30),        # each band's width, % of the space between bands
        "sharpness": ("int", 0, 100, 0),
        "cycles": ("int", -30, 30, 1),
    },
    "noise": {
        **_PAINT,
        "scale": ("int", 1, 10, 3),          # 1 is broad washes, 10 is small patches
        "flow": ("int", 0, 12, 1),           # how much it churns per loop
        "axis": ("word", AXES, "none"),      # which way it drifts
        "cycles": ("int", -6, 6, 0),         # how far it drifts per loop
        "contrast": ("int", 0, 100, 50),
        "coverage": ("int", 0, 100, 100),    # share of the tree it paints; the rest shows what is under
    },
    "twinkle": {
        **_PAINT,
        "density": ("int", 0, 100, 40),      # share of bulbs taking part
        "cycles": ("int", 1, 30, 2),         # times each bulb fades in and out per loop
    },
    "sparkle": {
        **_PAINT,
        "density": ("int", 0, 100, 30),      # how many glints
        "fade": ("int", 10, 100, 20),        # how long each glint lasts, tenths of a second
    },
    "pulse": {
        **_MODIFY,
        "depth": ("int", 0, 100, 40),        # how dim the dip goes
        "cycles": ("int", 1, 30, 1),
        "axis": ("word", AXES, "none"),      # with an axis, the pulse rolls along it
        "repeat": ("int", 0, 8, 1),
    },
    "flicker": {
        **_MODIFY,
        "depth": ("int", 0, 100, 30),
        "cycles": ("int", 1, 20, 4),         # the slowest part's count per loop
    },
}

# What the page calls a described look's motion: the tag on its card, where a
# built-in look names its style. Picked from the layer that moves
# (`motion_layer`).
_MOTION = {
    "gradient": "Color roll", "wave": "Chase", "noise": "Color flow", "twinkle": "Twinkle",
    "sparkle": "Sparkle", "pulse": "Breathe", "flicker": "Flicker",
}
_STILL = "Steady"

# How a layer goes along each axis, for the plain line: the verb, the way it
# goes with positive cycles, the way with negative ones, and how it lies when
# it does not move.
_WAYS = {
    "height": ("rolling", "up the tree", "down the tree", "from bottom to top"),
    "angle": ("rolling", "around the tree", "around the tree the other way", "around the tree"),
    "spiral": ("winding", "up the tree", "down the tree", "winding around the tree"),
    "radius": ("rolling", "outward", "inward", "from the middle out"),
    "index": ("running", "along the string", "back along the string", "along the string"),
    "none": ("changing", "all together", "all together", ""),
}
# What each kind of layer is called where one of its settings is named.
_NOUNS = {
    "solid": "the color", "gradient": "the rolling colors", "wave": "the bands",
    "noise": "the flowing color", "twinkle": "the twinkle", "sparkle": "the glints",
    "pulse": "the breathing", "flicker": "the flicker",
}
LINE_MAX = 140  # as long as a look's line may be

# The words of the plain lines earlier versions gave, so a saved look still
# carrying one can be told from a line somebody wrote (`old_lines`): 0.1.12
# and earlier listed the layers, 0.1.13 to 0.1.16 said one motion.
_OLD_WORDS = {
    "solid": "a solid color", "gradient": "a gradient", "wave": "moving bands",
    "noise": "flowing color", "twinkle": "twinkling bulbs", "sparkle": "soft glints",
    "pulse": "a slow pulse", "flicker": "a flicker",
}
_OLD_MOTION = {
    "gradient": "Colors rolling", "wave": "Bands of light moving", "noise": "Color flowing",
    "twinkle": "Bulbs twinkling", "sparkle": "Soft glints", "pulse": "Swelling and settling",
    "flicker": "Flickering",
}


class TooFast(ValueError):
    """Everything about the look is in order except that a bulb would turn too
    often, so a calmer version of it (`soften`) may play."""


# -- checking -----------------------------------------------------------------

def _hex(value, field: str) -> str:
    text = str(value or "").strip().lstrip("#")
    if len(text) == 3:
        text = "".join(c * 2 for c in text)
    if len(text) != 6 or any(c not in "0123456789abcdefABCDEF" for c in text):
        raise ValueError(f"{field} is a colour like #FFA055, not {str(value)[:20]!r}.")
    return "#" + text.upper()


def _int(value, low: int, high: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"{field} is a number from {low} to {high}.")
    try:
        number = float(value)
    except (ValueError, OverflowError) as err:
        raise ValueError(f"{field} is a number from {low} to {high}.") from err
    if not math.isfinite(number):
        raise ValueError(f"{field} is a number from {low} to {high}.")
    number = int(round(number))
    if not low <= number <= high:
        raise ValueError(f"{field} is a number from {low} to {high}, not {number}.")
    return number


def _region(value, field: str) -> dict | None:
    if value in (None, {}):
        return None
    if not isinstance(value, dict):
        raise ValueError(f"{field} is a part of the tree, like "
                         '{"axis": "height", "from": 0, "to": 50}.')
    extra = set(value) - {"axis", "from", "to"}
    if extra:
        raise ValueError(f"{field}.{sorted(extra)[0]} is not a setting; a region takes axis, from and to.")
    axis = str(value.get("axis", "height")).strip().lower()
    if axis not in AXES or axis == "none":
        raise ValueError(f"{field}.axis is one of " + ", ".join(a for a in AXES if a != "none") + ".")
    lo = _int(value.get("from", 0), 0, 100, f"{field}.from")
    hi = _int(value.get("to", 100), 0, 100, f"{field}.to")
    if lo == hi:
        raise ValueError(f"{field}.from and {field}.to are the same, so the layer would cover nothing.")
    return {"axis": axis, "from": lo, "to": hi}


def normalize_layer(layer, index: int) -> dict:
    where = f"layers[{index}]"
    if not isinstance(layer, dict):
        raise ValueError(f"{where} is a set of settings with a type, like "
                         '{"type": "gradient", "colors": ["#16C79A", "#7B2FF7"]}.')
    kind = str(layer.get("type") or "").strip().lower()
    if kind not in LAYER_TYPES:
        raise ValueError(f"{where}.type is one of " + ", ".join(LAYER_TYPES) + ".")
    spec = LAYER_TYPES[kind]
    extra = [k for k in layer if k != "type" and k not in spec]
    if extra:
        raise ValueError(f"{where}.{extra[0]} is not a setting of a {kind} layer; it takes "
                         + ", ".join(spec) + ".")
    out: dict = {"type": kind}
    for key, rule in spec.items():
        field = f"{where}.{key}"
        value = layer.get(key)
        if rule[0] == "colors":
            if value is None:
                raise ValueError(f"{field} is needed: one to {MAX_COLORS} colours like #FFA055.")
            if isinstance(value, str):
                value = [c for c in value.replace(";", ",").split(",") if c.strip()]
            if not isinstance(value, list) or not 1 <= len(value) <= MAX_COLORS:
                raise ValueError(f"{field} is one to {MAX_COLORS} colours like #FFA055.")
            out[key] = [_hex(c, f"{field}[{i}]") for i, c in enumerate(value)]
        elif rule[0] == "word":
            word = rule[2] if value in (None, "") else str(value).strip().lower()
            if word not in rule[1]:
                raise ValueError(f"{field} is one of " + ", ".join(rule[1]) + ".")
            out[key] = word
        elif rule[0] == "int":
            out[key] = rule[3] if value in (None, "") else _int(value, rule[1], rule[2], field)
        elif rule[0] == "region":
            region = _region(value, field)
            if region:
                out[key] = region
    return out


def normalize(look: dict, come_round: bool = True) -> dict:
    """The `layers` and `loop` of a described look, checked and filled in."""
    layers = look.get("layers")
    if not isinstance(layers, list) or not layers:
        raise ValueError(f"layers is a list of 1 to {MAX_LAYERS} layers, bottom first.")
    if len(layers) > MAX_LAYERS:
        raise ValueError(f"layers has at most {MAX_LAYERS} layers, not {len(layers)}.")
    loop = LOOP_DEFAULT if look.get("loop") in (None, "") else _int(look["loop"], LOOP_MIN, LOOP_MAX, "loop")
    out = [normalize_layer(layer, i) for i, layer in enumerate(layers)]
    if not any(layer["type"] not in ("pulse", "flicker") for layer in out):
        raise ValueError("layers needs at least one layer with colours; pulse and flicker "
                         "only change the brightness of what is under them.")
    if come_round:
        for layer in out * 2:  # twice: a wave slowed down can leave room for another
            _come_round(layer, out, loop)
    rates = [_reversals(layer) / loop for layer in out]
    if sum(rates) > MAX_REVERSALS_PER_S:
        # Always the sum, with the quickest layer named: slowing any layer, or
        # a longer loop, then lowers the figure of the next refusal.
        top = max(range(len(out)), key=rates.__getitem__)
        who, whose = f"layers[{top}]", "its"
        if sum(map(bool, rates)) > 1:
            who, whose = "These layers together", f"the quickest one's (layers[{top}])"
        raise TooFast(_too_fast(who, f"{sum(rates) / 2:.2f} times a second",
                                f"Lower {whose} {_rate_hint(out[top])}, or lengthen loop."))
    return {"layers": out, "loop": loop}


def _come_round(layer: dict, layers: list[dict], loop: int) -> None:
    """Bands of several colours join up at the loop's end only when they have
    moved on by a whole round of the colours, so a wave's `cycles` go to the
    next multiple of the number of colours: up, or down where up would be
    refused as too quick. Where neither is calm enough they stay as written:
    a look saved before this rule must still be drawn."""
    k = len(layer.get("colors", []))
    asked = layer.get("cycles", 0)
    if layer["type"] != "wave" or k < 2 or asked % k == 0:
        return
    most = LAYER_TYPES["wave"]["cycles"][2]
    for rounds in (abs(asked) // k + 1, abs(asked) // k):
        layer["cycles"] = int(math.copysign(rounds * k, asked))
        if 0 < rounds * k <= most and sum(map(_reversals, layers)) / loop <= MAX_REVERSALS_PER_S:
            return
    layer["cycles"] = asked


def _too_fast(who: str, rate: str, advice: str) -> str:
    return (f"{who} would make a bulb brighten and dim {rate}; the most is "
            f"{MAX_REVERSALS_PER_S / 2:g} in any second, to stay calm and never flash. {advice}")


def _reversals(layer: dict) -> float:
    """At most how often, per loop, one bulb turns from brightening to dimming
    or back because of this layer. From how each layer is drawn (`_layer`):
    a waveform whose quickest part repeats D times a loop turns at most 2·D
    times, and every colour of a moving palette can be a turn of its own."""
    kind = layer["type"]
    cycles = abs(layer.get("cycles", 0))
    k = len(layer.get("colors", [])) or 1
    if kind == "gradient":
        return float(cycles * k) if k > 1 else 0.0
    if kind == "wave":
        return float(2 * cycles * (2 if k > 1 else 1))
    if kind == "noise":
        # A sum of waves, each repeating at most flow + scale·cycles times a
        # loop, read through a palette of k colours and a coverage edge.
        return float(2 * (layer["flow"] + layer["scale"] * cycles) * (k + 1))
    if kind == "twinkle":
        return float(2 * (cycles + 1))  # some bulbs run one cycle quicker
    if kind == "pulse":
        return float(2 * cycles)
    if kind == "flicker":
        return float(2 * flicker_top(layer["cycles"]))
    # solid; sparkle: each bulb's glints are spaced far apart (see `_layer`)
    # and a glint lasts at least a second, so one rise and one fall a second.
    return 0.0


def flicker_top(cycles: int) -> int:
    """The quickest part of a flicker, in repeats per loop, on any bulb."""
    top = FLICKER_PARTS[-1][1]
    return int(round(cycles * top * (1 + FLICKER_JITTER)))


def _rate_hint(layer: dict) -> str:
    kind = layer["type"]
    if kind == "noise":
        return "flow, scale or cycles"
    if kind == "sparkle":
        return "density"
    return "cycles"


def colors_of(layers: list[dict]) -> list[str]:
    """The colours a described look shows, for its card and its row."""
    seen: list[str] = []
    for layer in layers:
        for c in layer.get("colors", []):
            if c not in seen:
                seen.append(c)
    return seen[:MAX_COLORS] or ["#FFA055"]


def _layer_moves(layer: dict) -> bool:
    kind = layer["type"]
    if kind in ("twinkle", "sparkle", "pulse", "flicker"):
        return True
    if kind in ("gradient", "wave"):
        return bool(layer["cycles"])
    if kind == "noise":
        return bool(layer["flow"] or layer["cycles"])
    return False


def motion_layer(look: dict) -> dict | None:
    """The layer that says how a described look moves, or None if it is still.

    The top moving layer that paints colour, else the top moving modifier:
    fireflies over deep blue sparkle, a rolling gradient under a pulse rolls.
    """
    layers = look["layers"]
    for paints in (True, False):
        for layer in reversed(layers):
            if (layer["type"] not in ("pulse", "flicker")) == paints and _layer_moves(layer):
                return layer
    return None


def motion(look: dict) -> str:
    """The tag a described look's card carries, as a built-in look's style."""
    layer = motion_layer(look)
    return _MOTION[layer["type"]] if layer else _STILL


def _pace(look: dict, layer: dict) -> str:
    """How quickly it moves, in the words the built-in looks' lines use."""
    kind = layer["type"]
    if kind == "sparkle":
        seconds = layer["fade"] / 10  # how long one glint lasts
        return "very slow" if seconds >= 5 else "slow" if seconds >= 2.5 else "medium"
    rate = max(layer["flow"], abs(layer["cycles"])) if kind == "noise" else abs(layer["cycles"])
    seconds = look["loop"] / max(1, rate)
    return ("very slow" if seconds >= 15 else "slow" if seconds >= 6
            else "medium" if seconds >= 2.5 else "lively")


def color_name(value: str) -> str:
    """A plain name for a colour, close enough to say on a card."""
    text = str(value).lstrip("#")
    r, g, b = (int(text[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hi, lo = max(r, g, b), min(r, g, b)
    sat = (hi - lo) / hi if hi else 0.0
    if hi < 0.08:
        return "black"
    if hi == lo:
        hue = 0.0
    elif hi == r:
        hue = (60 * (g - b) / (hi - lo)) % 360
    elif hi == g:
        hue = 60 * (b - r) / (hi - lo) + 120
    else:
        hue = 60 * (r - g) / (hi - lo) + 240
    if sat < 0.12:
        return "white" if hi > 0.8 else "grey"
    if sat < 0.35 and hi > 0.8 and 10 <= hue <= 60:
        return "warm white"
    for top, name in ((12, "red"), (35, "orange"), (50, "gold"), (66, "yellow"), (90, "lime"),
                      (150, "green"), (190, "teal"), (250, "blue"), (290, "violet"),
                      (340, "pink"), (361, "red")):
        if hue < top:
            break
    return f"deep {name}" if hi < 0.45 else name


def color_words(colors: list[str], most: int = 3) -> str:
    """"deep blue, teal and violet": a look's colours by name, three at most."""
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


def old_lines(look: dict) -> set[str]:
    """The lines earlier versions gave a described look (see `_OLD_WORDS`)."""
    words = list(dict.fromkeys(_OLD_WORDS[layer["type"]] for layer in look["layers"]))
    listed = words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
    colours, layer = color_words(colors_of(look["layers"])), motion_layer(look)
    return {f"Described look: {listed}.",
            f"{_OLD_MOTION[layer['type']]} in {colours}, {_pace(look, layer)}." if layer
            else f"Steady in {colours}."}


def _in_words(look: dict, layer: dict, most: int) -> str:
    """One layer as a person would see it: "6 stripes of red and white winding
    slowly up the tree". `most` is how many of its colours are named."""
    kind = layer["type"]
    if kind == "solid":
        return color_words(layer["colors"][:1]) + _where(layer)
    pace = {"very slow": " very slowly", "slow": " slowly", "medium": "", "lively": " quickly"}[
        _pace(look, layer)] if _layer_moves(layer) else ""
    if kind == "flicker":
        return "flickering" + pace + _where(layer)
    going = ""
    if "axis" in layer:
        verb, on, back, still = _WAYS[layer["axis"]]
        forward = layer["cycles"] * (layer.get("turns", 1) if layer["axis"] == "spiral" else 1) >= 0
        going = f" {verb}{pace} {on if forward else back}" if layer["cycles"] else f" {still}" if still else ""
    if kind == "pulse":
        return ("breathing" + pace if layer["axis"] == "none" or not layer["repeat"]
                else "with a swell" + going) + _where(layer)
    colours = color_words(layer["colors"], most)
    some = {"twinkle": "bulbs", "sparkle": "glints"}.get(kind)
    if some:
        if kind == "sparkle":
            some = ("quick " if layer["fade"] < 15 else "long " if layer["fade"] >= 40 else "soft ") + some
        some = ("a few " if layer["density"] <= 25 else "many " if layer["density"] >= 65 else "") + some
        text = f"{some} twinkling{pace} in {colours}" if kind == "twinkle" else f"{some} of {colours}"
    elif kind == "gradient":
        if len(layer["colors"]) == 1:
            return colours + _where(layer)
        many = layer["repeat"] * len(layer["colors"])
        text = (f"{many} stripes of {colours}" if layer["sharpness"] >= 50
                else f"{layer['repeat']} blends of {colours}" if layer["repeat"] > 1
                else f"a blend of {colours}") + going
    elif kind == "wave":
        size = "thin " if layer["width"] <= 15 else "wide " if layer["width"] >= 60 else ""
        text = (f"{layer['repeat']} {size}bands" if layer["repeat"] > 1 else f"a {size}band") + f" of {colours}{going}"
    else:  # noise
        text = f"{'patches' if layer['coverage'] < 100 else 'a wash'} of {colours}"
        if layer["axis"] != "none" and layer["cycles"]:
            text += going.replace(" rolling", " drifting", 1)
        elif layer["flow"]:
            text += f" flowing{pace}"
    return text + _where(layer)


def _where(layer: dict) -> str:
    """The part of the tree a layer keeps to, or nothing for all of it."""
    region = layer.get("region")
    if not region or (region["from"], region["to"]) == (0, 100):
        return ""
    if region["axis"] != "height" or region["from"] > region["to"]:
        return " on part of the tree"
    middle = (region["from"] + region["to"]) / 2
    return " at the bottom" if middle < 40 else " at the top" if middle > 60 else " in the middle"


def _covers(layer: dict) -> bool:
    """Whether nothing under this layer can be seen."""
    return (layer["type"] in ("solid", "gradient", "noise") and layer.get("coverage", 100) == 100
            and layer["blend"] == "normal" and layer["opacity"] == 100 and not layer.get("region"))


def describe(look: dict, others: list[dict] = ()) -> str:
    """One plain line for a described look: its layers from the top down, as
    they are seen, and what they do.

    "Soft glints of gold over 6 stripes of red and white winding slowly up the
    tree, breathing slowly." A layer hidden by the one above it is left out.
    `others` are the looks it stands beside: where one of them already says
    the same, one setting that differs is added, so no two cards read alike.
    """
    layers = look["layers"]
    seen = []
    for index in range(len(layers) - 1, -1, -1):
        layer = layers[index]
        paints = "colors" in layer
        if layer["opacity"] and (paints or any("colors" in below for below in layers[:index])):
            seen.append(layer)
        if paints and _covers(layer):
            break
    line = ""
    for most, keep in ((3, 6), (2, 6), (1, 6), (1, 3), (1, 2), (1, 1)):
        paint = list(dict.fromkeys(_in_words(look, layer, most) for layer in seen if "colors" in layer))
        change = list(dict.fromkeys(_in_words(look, layer, most) for layer in seen if "colors" not in layer))
        parts = [" over ".join(paint[:keep]) + (", and other layers" if len(paint) > keep else ""), *change]
        if not moves(look):
            parts.append("steady")
        line = ", ".join(parts) + "."
        line = line[0].upper() + line[1:]
        if len(line) <= LINE_MAX:
            break
    return _told_apart(look, line, others)


def _told_apart(look: dict, line: str, others: list[dict]) -> str:
    """`line`, with a setting added when another look already says the same."""
    same = [o for o in others if o.get("blurb") == line]
    taken = {o.get("blurb") for o in others}
    best = ""
    for index in range(len(look["layers"]) - 1 if same else -1, -1, -1):
        layer = look["layers"][index]
        for key, value in layer.items():
            theirs = [(o["layers"][index] if index < len(o["layers"]) else {}).get(key) for o in same]
            if all(value == other for other in theirs):
                continue
            if key == "colors":
                key, value = "color", next((c for c in value if any(c not in (o or []) for o in theirs)), value[0])
            elif key == "region":
                value = f"{value['from']} to {value['to']}"
            told = f"{line[:-1]}, with {key} {value} for {_NOUNS[layer['type']]}."
            if key != "type" and len(told) <= LINE_MAX:
                if told not in taken:
                    return told
                best = best or told
    return best or line


def moves(look: dict) -> bool:
    return any(_layer_moves(layer) for layer in look["layers"])


def fps(look: dict) -> int:
    quick = any(layer["type"] in ("sparkle", "twinkle", "flicker") for layer in look["layers"])
    return 15 if quick else 12


# -- drawing ------------------------------------------------------------------

def _rgb(hexes: list[str]) -> np.ndarray:
    return np.array([[int(h[i:i + 2], 16) / 255.0 for i in (1, 3, 5)] for h in hexes], dtype=float)


def _smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def _coord(shape, axis: str, turns: int = 0) -> tuple[np.ndarray, bool]:
    """Each bulb's place along an axis, 0..1, and whether the axis wraps round."""
    n = shape.n
    if axis == "height":
        return shape.h.astype(float), False
    if axis == "angle":
        return shape.a / (2 * math.pi), True
    if axis == "spiral":
        return shape.h * turns + shape.a / (2 * math.pi), True
    if axis == "radius":
        p = np.stack([shape.x, shape.y, shape.z], axis=1)
        d = np.sqrt(((p - p.mean(axis=0)) ** 2).sum(axis=1))
        return d / max(1e-9, float(d.max())), False
    if axis == "index":
        return np.arange(n) / max(1, n), True
    return np.zeros(n), False


def _sample(pal: np.ndarray, pos, cyclic: bool, sharpness: int):
    """Colours at positions along a palette: (.., 3)."""
    k = len(pal)
    if k == 1:
        return np.broadcast_to(pal[0], (*np.shape(pos), 3)).copy()
    width = 1.0 - 0.95 * sharpness / 100.0
    if cyclic:
        p = (np.asarray(pos) % 1.0) * k
        lo = np.floor(p).astype(int) % k
        hi = (lo + 1) % k
    else:
        p = np.clip(np.asarray(pos), 0.0, 1.0) * (k - 1)
        lo = np.minimum(np.floor(p).astype(int), k - 2)
        hi = lo + 1
    f = p - np.floor(p) if cyclic else p - lo
    mix = _smooth((f - 0.5) / width + 0.5)
    return pal[lo] * (1 - mix)[..., None] + pal[hi] * mix[..., None]


def _region_mask(shape, region: dict | None) -> np.ndarray | None:
    if not region:
        return None
    u, cyclic = _coord(shape, region["axis"], 2)
    u = u % 1.0 if cyclic else u
    lo, hi = region["from"] / 100.0, region["to"] / 100.0
    soft = 0.04
    if lo < hi:
        inside = _smooth((u - lo) / soft + 0.5) * _smooth((hi - u) / soft + 0.5)
    else:  # wraps round, as from 80 to 20 around the tree
        inside = np.maximum(_smooth((u - lo) / soft + 0.5), _smooth((hi - u) / soft + 0.5))
    return inside


def _layer(layer: dict, shape, t: np.ndarray, seconds: float, rng) -> tuple[np.ndarray | None, np.ndarray]:
    """One layer: (colour (F, N, 3) or None for a modifier, alpha or gain (F, N))."""
    kind = layer["type"]
    n, F = shape.n, len(t)
    tt = t[:, None]  # (F, 1)

    if kind == "solid":
        col = np.broadcast_to(_rgb(layer["colors"])[0], (F, n, 3))
        return col, np.ones((F, n))

    if kind == "gradient":
        u, cyclic = _coord(shape, layer["axis"], layer["turns"])
        moving = layer["cycles"] != 0
        if moving or cyclic:
            pos = u[None, :] * layer["repeat"] - layer["cycles"] * tt
            col = _sample(_rgb(layer["colors"]), pos, True, layer["sharpness"])
        else:
            pos = (u * layer["repeat"]) % 1.0 if layer["repeat"] > 1 else u
            col = np.broadcast_to(_sample(_rgb(layer["colors"]), pos, False, layer["sharpness"]), (F, n, 3))
        return col, np.ones((F, n))

    if kind == "wave":
        u, _ = _coord(shape, layer["axis"], layer["turns"])
        pos = u[None, :] * layer["repeat"] - layer["cycles"] * tt
        band = np.floor(pos).astype(int)
        x = np.abs((pos % 1.0) - 0.5) * 2.0          # 0 at a band's middle, 1 between bands
        half = layer["width"] / 100.0
        edge = max(0.02, half * (1.0 - layer["sharpness"] / 100.0))
        alpha = _smooth((half - x) / edge + 0.5) if layer["sharpness"] else \
            np.clip(0.5 + 0.5 * np.cos(math.pi * np.clip(x / max(half, 1e-6), 0, 1)), 0, 1)
        pal = _rgb(layer["colors"])
        col = pal[band % len(pal)]
        return col, alpha

    if kind == "noise":
        p = np.stack([shape.x, shape.y, shape.z], axis=1)
        p = p - p.mean(axis=0)
        p = p / max(1e-9, float(np.abs(p).max()))
        u, cyclic = _coord(shape, layer["axis"] if layer["axis"] != "none" else "height", 2)
        drift = layer["cycles"] if layer["axis"] != "none" else 0
        scale = layer["scale"]
        total = np.zeros((F, n))
        weight = 0.0
        for j in range(8):
            # Along the drift axis a whole number of waves, so a drift of whole
            # cycles comes back to where it started; across it, any direction.
            k_axis = int(rng.integers(1, scale + 1))
            direction = rng.normal(size=3)
            direction /= max(1e-9, float(np.linalg.norm(direction)))
            k_free = direction * scale * (0.4 + 0.8 * rng.random())
            m = int(rng.integers(-layer["flow"], layer["flow"] + 1)) if layer["flow"] else 0
            amp = 1.0 / (1.0 + 0.35 * j)
            phase = rng.random()
            arg = (k_axis * (u[None, :] - drift * tt) + (p @ k_free)[None, :] * 0.5
                   + m * tt + phase)
            total += amp * np.sin(2 * math.pi * arg)
            weight += amp
        v = total / (weight * 0.55)
        gain = 0.6 + 2.4 * layer["contrast"] / 100.0
        v = 0.5 + 0.5 * np.tanh(v * gain) / math.tanh(gain)
        col = _sample(_rgb(layer["colors"]), v, False, 0)
        cover = layer["coverage"] / 100.0
        if cover >= 1.0:
            alpha = np.ones((F, n))
        else:
            # The brightest part of the field shows; the rest is clear.
            cut = 1.0 - cover
            alpha = _smooth((v - cut) / 0.12 + 0.5)
        return col, alpha

    if kind == "twinkle":
        share = layer["density"] / 100.0
        chosen = rng.random(n) < share
        phase = rng.random(n)
        k = np.full(n, layer["cycles"], dtype=float)
        if layer["cycles"] >= 2:
            k += (rng.random(n) < 0.3)
        x = (k[None, :] * tt + phase[None, :]) % 1.0
        alpha = (0.5 - 0.5 * np.cos(2 * math.pi * x)) ** 2 * chosen[None, :]
        pal = _rgb(layer["colors"])
        col = np.broadcast_to(pal[rng.integers(0, len(pal), n)], (F, n, 3))
        return col, alpha

    if kind == "sparkle":
        pal = _rgb(layer["colors"])
        fade = layer["fade"] / 10.0
        rate = 0.004 + 0.06 * layer["density"] / 100.0          # glints per bulb per second
        # Each bulb glints at most once per round of every bulb, in one
        # shuffled order kept for the whole loop: a bulb's glints are then a
        # whole round apart (over fifteen seconds at the most glints), across
        # the seam too, so they never bunch into a flash.
        per_bulb = rate * seconds
        order = rng.permutation(n)
        if per_bulb >= 1:
            rounds = max(1, min(int(round(per_bulb)), 6000 // n))
            bulbs = np.tile(order, rounds)
        else:
            bulbs = order[:max(1, int(round(per_bulb * n)))]
        count = len(bulbs)
        attack = min(0.6, fade * 0.3)
        decay = max(0.1, fade - attack)
        times = (np.arange(count) + rng.random(count)) / count * seconds
        hue = rng.integers(0, len(pal), count)
        clock = t * seconds
        alpha = np.zeros((F, n))
        col = np.zeros((F, n, 3))
        for when, bulb, c in zip(times, bulbs, hue):
            dt = (clock - when) % seconds
            env = np.where(dt < attack, _smooth(dt / max(attack, 1e-6)),
                           np.where(dt < attack + decay * 2.5,
                                    np.exp(-(dt - attack) / decay * 1.6), 0.0))
            take = env > alpha[:, bulb]
            alpha[take, bulb] = env[take]
            col[take, bulb] = pal[c]
        return col, alpha

    if kind == "pulse":
        u, _ = _coord(shape, layer["axis"], 2)
        roll = layer["repeat"] if layer["axis"] != "none" else 0
        x = layer["cycles"] * tt - roll * u[None, :]
        depth = layer["depth"] / 100.0
        return None, 1.0 - depth * (0.5 - 0.5 * np.cos(2 * math.pi * x))

    if kind == "flicker":
        flick = np.zeros((F, n))
        for weight, mult in FLICKER_PARTS:
            jitter = 1.0 + FLICKER_JITTER * rng.random(n)
            cycles = np.maximum(1, np.round(layer["cycles"] * mult * jitter))
            phase = rng.random(n)
            flick += weight * np.sin(2 * math.pi * (cycles[None, :] * tt + phase[None, :]))
        depth = layer["depth"] / 100.0
        return None, 1.0 - depth * (0.5 + 0.5 * np.clip(flick, -1, 1))

    raise ValueError(kind)  # pragma: no cover - normalize_layer refuses unknown types


def render(look: dict, shape, frames: int, seconds: float, seed: int) -> np.ndarray:
    """A described look's loop in the display domain: (frames, bulbs, 3)."""
    t = np.arange(frames, dtype=float) / frames
    out = np.zeros((frames, shape.n, 3))
    for index, layer in enumerate(look["layers"]):
        rng = np.random.default_rng(int(seed) * 7919 + 17 + 1009 * index)
        col, alpha = _layer(layer, shape, t, seconds, rng)
        strength = layer["opacity"] / 100.0
        mask = _region_mask(shape, layer.get("region"))
        if col is None:  # a modifier: a gain on what is under it
            amount = strength if mask is None else strength * mask[None, :]
            gain = 1.0 - (1.0 - alpha) * amount
            out = out * gain[:, :, None]
            continue
        a = alpha * strength
        if mask is not None:
            a = a * mask[None, :]
        a = a[:, :, None]
        blend = layer["blend"]
        if blend == "add":
            out = out + col * a
        elif blend == "screen":
            out = 1.0 - (1.0 - out) * (1.0 - col * a)
        elif blend == "multiply":
            out = out * (1.0 - a + col * a)
        elif blend == "lighten":
            out = out * (1.0 - a) + np.maximum(out, col) * a
        else:
            out = out * (1.0 - a) + col * a
        out = np.clip(out, 0.0, 1.0)
    return out


# -- the measured check -------------------------------------------------------

PROBE_LEDS = 64
PROBE_FPS = 15  # the most frames a second a described look is ever drawn at
_MEASURED: dict[str, tuple[int, int]] = {}


def count_reversals(lum: np.ndarray, window: int) -> tuple[int, int]:
    """The most times any bulb turns (brightening to dimming or back, by more
    than `REVERSAL_DELTA`) within `window` frames, the loop read round its
    seam, and the most any bulb turns in the whole loop.
    `lum` is (frames, bulbs) of light as seen, 0..1."""
    frames, n = lum.shape
    seq = np.concatenate([lum, lum, lum[:window]], axis=0)
    ext = seq[0].copy()
    direction = np.zeros(n, dtype=int)  # 1 rising, -1 falling, 0 not yet known
    turns = np.zeros((len(seq), n), dtype=bool)
    for i in range(1, len(seq)):
        v = seq[i]
        up = direction >= 0
        down = direction <= 0
        ext = np.where(up & (v > ext), v, np.where(down & (v < ext), v, ext))
        start_up = (direction == 0) & (v - seq[0] > REVERSAL_DELTA)
        start_down = (direction == 0) & (seq[0] - v > REVERSAL_DELTA)
        direction = np.where(start_up, 1, np.where(start_down, -1, direction))
        fell = (direction == 1) & (ext - v > REVERSAL_DELTA)
        rose = (direction == -1) & (v - ext > REVERSAL_DELTA)
        turned = fell | rose
        turns[i] = turned
        direction = np.where(fell, -1, np.where(rose, 1, direction))
        ext = np.where(turned, v, ext)
    counts = np.cumsum(turns, axis=0)
    # Windows that start in the second pass, so the first turn is settled.
    starts = np.arange(frames, 2 * frames)
    inside = counts[starts + window - 1] - counts[starts - 1]
    return int(inside.max()), int((counts[2 * frames - 1] - counts[frames - 1]).max())


def check_measured(look: dict) -> None:
    """Draw the look on a test tree and refuse it if any bulb turns more than
    `MAX_REVERSALS_PER_S` times in any one second. Remembered per look.

    The worst second alone hardly moves as a look is slowed: one glint that
    meets one turn of the colours under it is three turns, however seldom it
    happens. So the refusal gives the rate over the whole loop as well, which
    falls with every step in the right direction."""
    if not moves(look):
        return
    key = json.dumps([look["layers"], look["loop"], look["seed"]], sort_keys=True)
    counted = _MEASURED.get(key)
    if counted is None:
        import effects  # here, not at the top: effects imports this module

        shape = effects.Shape(PROBE_LEDS)
        frames = int(PROBE_FPS * look["loop"])
        out = render(look, shape, frames, float(look["loop"]), look["seed"])
        lum = 0.2126 * out[..., 0] + 0.7152 * out[..., 1] + 0.0722 * out[..., 2]
        counted = count_reversals(lum, PROBE_FPS)
        if len(_MEASURED) > 256:
            _MEASURED.clear()
        _MEASURED[key] = counted
    second, whole = counted
    if second > MAX_REVERSALS_PER_S:
        raise TooFast(_too_fast(
            "These layers together",
            f"{second / 2:g} times in its quickest second "
            f"({whole / 2 / look['loop']:.2f} times a second over the whole loop)",
            "Lower a layer's cycles, flow or density, or lengthen loop."))


# -- the nearest look that plays ----------------------------------------------

# The settings that make a layer calmer as they go down, and how low they may
# go: what moved still moves, and what glinted still glints.
_CALMER = {
    "gradient": {"cycles": 1},
    "wave": {"cycles": 1},
    "noise": {"cycles": 1, "flow": 1, "scale": 1},
    "twinkle": {"cycles": 1},
    "sparkle": {"density": 5},
    "pulse": {"cycles": 1},
    "flicker": {"cycles": 1},
}


def _lower(layer: dict, key: str) -> list[int]:
    """The calmer values of one setting, the nearest first."""
    now, floor = abs(layer[key]), _CALMER[layer["type"]][key]
    step = 1
    if key == "density":
        step = 5
    elif layer["type"] == "wave" and len(layer["colors"]) > 1:
        floor = step = len(layer["colors"])  # whole rounds only (`_come_round`)
    first = (now - 1) // step * step
    return [int(math.copysign(v, layer[key])) for v in range(first, floor - 1, -step)]


def soften(look: dict) -> tuple[dict, str] | None:
    """The nearest version of a look refused as `TooFast` that plays, and what
    was changed: `({"layers", "loop"}, "density 20 instead of 30 for the
    glints (layers[1])")`. None when nothing calm enough is left of it.

    Nearest is the smallest change that passes both checks: one setting of one
    layer, a longer loop, which slows every layer alike, or where those would
    have to go far, all of them by the same share."""
    import effects  # here, not at the top: effects imports this module

    layers = [normalize_layer(layer, i) for i, layer in enumerate(look["layers"])]
    loop = LOOP_DEFAULT if look.get("loop") in (None, "") else _int(look["loop"], LOOP_MIN, LOOP_MAX, "loop")
    lower = {(i, key): _lower(layer, key) for i, layer in enumerate(layers)
             for key in _CALMER.get(layer["type"], ()) if layer[key]}
    tries = [(abs(layers[i][key] / value), {(i, key): value})
             for (i, key), values in lower.items() for value in values]
    tries += [(longer / loop, {"loop": longer}) for longer in range(loop + 1, LOOP_MAX + 1)]
    for share in (1.25, 1.5, 2, 2.5, 3, 4, 6, 8, 12, 20, 30):
        longer = min(LOOP_MAX, math.ceil(loop * share))
        together = {"loop": longer} if longer != loop else {}
        for (i, key), values in lower.items():
            # The longer loop slows the layers already; glints are timed in seconds.
            most = abs(layers[i][key]) / share * (1 if key == "density" else longer / loop)
            calm = [v for v in values if abs(v) <= most] or values[-1:]
            if calm and most < abs(layers[i][key]):
                together[i, key] = calm[0]
        tries.append((share * 1.5, together))  # one change is nearer than several
    tries.sort(key=lambda one: one[0])
    for _, change in tries:
        calmer = {"layers": [{**layer, **{key: change[i, key] for key in layer if (i, key) in change}}
                             for i, layer in enumerate(layers)],
                  "loop": change.get("loop", loop)}
        try:
            effects.normalize({**look, "style": STYLE, **calmer})
        except TooFast:
            continue
        said = [f"{where[1]} {value} instead of {layers[where[0]][where[1]]} for "
                f"{_NOUNS[layers[where[0]]['type']]} (layers[{where[0]}])"
                for where, value in change.items() if where != "loop"]
        if calmer["loop"] != loop:
            said.append(f"a loop of {calmer['loop']} seconds instead of {loop}")
        return calmer, said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1]
    return None
