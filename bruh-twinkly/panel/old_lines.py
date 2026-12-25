"""The lines earlier versions stored under a look, so they can be told from a
line somebody wrote.

A look's line used to be worked out once, when it was saved, and kept in the
file. Now only a line somebody wrote is kept (`looks.Looks`) and the rest are
worked out when they are shown (`captions`), so a stored line this module
recognises is dropped as the looks are read.

**Nothing here may change**: each line is matched word for word, so one word
different and a look keeps its old line for good. `captions` uses the colour
names and paces below; where it wants another word, the word is its own.
"""
from __future__ import annotations

import compose

# How a layer goes along each axis, for the plain line: the verb, the way it
# goes with positive cycles, the way with negative ones, and how it lies when
# it does not move.
WAYS = {
    "height": ("rolling", "up the tree", "down the tree", "from bottom to top"),
    "angle": ("rolling", "around the tree", "around the tree the other way", "around the tree"),
    "spiral": ("winding", "up the tree", "down the tree", "winding around the tree"),
    "radius": ("rolling", "outward", "inward", "from the middle out"),
    "index": ("running", "along the string", "back along the string", "along the string"),
    "none": ("changing", "all together", "all together", ""),
}
_NOUNS = {
    "solid": "the color", "gradient": "the rolling colors", "wave": "the bands",
    "noise": "the flowing color", "twinkle": "the twinkle", "sparkle": "the glints",
    "pulse": "the breathing", "flicker": "the flicker",
}
_LISTED = {
    "solid": "a solid color", "gradient": "a gradient", "wave": "moving bands",
    "noise": "flowing color", "twinkle": "twinkling bulbs", "sparkle": "soft glints",
    "pulse": "a slow pulse", "flicker": "a flicker",
}
_MOTION = {
    "gradient": "Colors rolling", "wave": "Bands of light moving", "noise": "Color flowing",
    "twinkle": "Bulbs twinkling", "sparkle": "Soft glints", "pulse": "Swelling and settling",
    "flicker": "Flickering",
}
# The style buttons on Create.
_STYLES = {
    "twinkle": "Twinkle", "sparkle": "Sparkle", "breathe": "Breathe", "drift": "Color drift",
    "candle": "Candlelight", "snowfall": "Snowfall", "glow": "Glow wave",
}
_LINE_MAX = 140


def lines(look: dict) -> set[str]:
    """Every line an earlier version could have stored under this look."""
    if look["style"] != compose.STYLE:
        return {_built_in(look)}
    said = _described(look)
    return {_listed(look), _one_motion(look), said, *_with_a_setting(look, said)}


# -- the words, which `captions` uses too -------------------------------------

def pace(look: dict, layer: dict) -> str:
    """How quickly it moves, in the words the built-in looks' lines use."""
    kind = layer["type"]
    if kind == "sparkle":
        seconds = layer["fade"] / 10  # how long one glint lasts
        return "very slow" if seconds >= 5 else "slow" if seconds >= 2.5 else "medium"
    rate = max(layer["flow"], abs(layer["cycles"])) if kind == "noise" else abs(layer["cycles"])
    seconds = look["loop"] / max(1, rate)
    return ("very slow" if seconds >= 15 else "slow" if seconds >= 6
            else "medium" if seconds >= 2.5 else "lively")


def speed_pace(speed: int) -> str:
    """How quickly a built-in style moves at this speed."""
    return "very slow" if speed <= 2 else "slow" if speed <= 4 else "medium" if speed <= 7 else "lively"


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


def where(layer: dict) -> str:
    """The part of the tree a layer keeps to, or nothing for all of it."""
    region = layer.get("region")
    if not region or (region["from"], region["to"]) == (0, 100):
        return ""
    if region["axis"] != "height" or region["from"] > region["to"]:
        return " on part of the tree"
    middle = (region["from"] + region["to"]) / 2
    return " at the bottom" if middle < 40 else " at the top" if middle > 60 else " in the middle"


def covers(layer: dict) -> bool:
    """Whether nothing under this layer can be seen."""
    return (layer["type"] in ("solid", "gradient", "noise") and layer.get("coverage", 100) == 100
            and layer["blend"] == "normal" and layer["opacity"] == 100 and not layer.get("region"))


# -- the lines ----------------------------------------------------------------

def _built_in(look: dict) -> str:
    """0.1.18 and earlier, for a look made in Create."""
    n = len(look["colors"])
    colours = "one color" if n == 1 else f"{n} colors"
    if look["style"] == "steady":
        return f"Steady, {colours}."
    return f"{_STYLES[look['style']]}, {colours}, {speed_pace(look['speed'])}."


def _listed(look: dict) -> str:
    """0.1.12 and earlier: what kinds of layer there are."""
    words = list(dict.fromkeys(_LISTED[layer["type"]] for layer in look["layers"]))
    return "Described look: " + (words[0] if len(words) == 1 else
                                 ", ".join(words[:-1]) + " and " + words[-1]) + "."


def _one_motion(look: dict) -> str:
    """0.1.13 to 0.1.16: the colours, and how the top moving layer moves."""
    colours = color_words(compose.colors_of(look["layers"]))
    for paints in (True, False):
        for layer in reversed(look["layers"]):
            if (layer["type"] not in ("pulse", "flicker")) == paints and compose.layer_moves(layer):
                return f"{_MOTION[layer['type']]} in {colours}, {pace(look, layer)}."
    return f"Steady in {colours}."


def _in_words(look: dict, layer: dict, most: int) -> str:
    """One layer, for `_described`."""
    kind = layer["type"]
    if kind == "solid":
        return color_words(layer["colors"][:1]) + where(layer)
    how = {"very slow": " very slowly", "slow": " slowly", "medium": "", "lively": " quickly"}[
        pace(look, layer)] if compose.layer_moves(layer) else ""
    if kind == "flicker":
        return "flickering" + how + where(layer)
    going = ""
    if "axis" in layer:
        verb, on, back, still = WAYS[layer["axis"]]
        forward = layer["cycles"] * (layer.get("turns", 1) if layer["axis"] == "spiral" else 1) >= 0
        going = f" {verb}{how} {on if forward else back}" if layer["cycles"] else f" {still}" if still else ""
    if kind == "pulse":
        return ("breathing" + how if layer["axis"] == "none" or not layer["repeat"]
                else "with a swell" + going) + where(layer)
    colours = color_words(layer["colors"], most)
    some = {"twinkle": "bulbs", "sparkle": "glints"}.get(kind)
    if some:
        if kind == "sparkle":
            some = ("quick " if layer["fade"] < 15 else "long " if layer["fade"] >= 40 else "soft ") + some
        some = ("a few " if layer["density"] <= 25 else "many " if layer["density"] >= 65 else "") + some
        text = f"{some} twinkling{how} in {colours}" if kind == "twinkle" else f"{some} of {colours}"
    elif kind == "gradient":
        if len(layer["colors"]) == 1:
            return colours + where(layer)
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
            text += f" flowing{how}"
    return text + where(layer)


def _described(look: dict) -> str:
    """0.1.17 and 0.1.18: the layers from the top down."""
    layers = look["layers"]
    seen = []
    for index in range(len(layers) - 1, -1, -1):
        layer = layers[index]
        paints = "colors" in layer
        if layer["opacity"] and (paints or any("colors" in below for below in layers[:index])):
            seen.append(layer)
        if paints and covers(layer):
            break
    line = ""
    for most, keep in ((3, 6), (2, 6), (1, 6), (1, 3), (1, 2), (1, 1)):
        paint = list(dict.fromkeys(_in_words(look, layer, most) for layer in seen if "colors" in layer))
        change = list(dict.fromkeys(_in_words(look, layer, most) for layer in seen if "colors" not in layer))
        parts = [" over ".join(paint[:keep]) + (", and other layers" if len(paint) > keep else ""), *change]
        if not compose.moves(look):
            parts.append("steady")
        line = ", ".join(parts) + "."
        line = line[0].upper() + line[1:]
        if len(line) <= _LINE_MAX:
            break
    return line


def _with_a_setting(look: dict, line: str) -> set[str]:
    """0.1.17 and 0.1.18, where another look had the same line: one setting of
    one layer added to it, whichever one differed."""
    out = set()
    for layer in look["layers"]:
        for key, value in layer.items():
            if key == "colors":
                said = [f"color {c}" for c in value]
            elif key == "region":
                said = [f"region {value['from']} to {value['to']}"]
            else:
                said = [f"{key} {value}"]
            out.update(f"{line[:-1]}, with {one} for {_NOUNS[layer['type']]}." for one in said)
    return out
