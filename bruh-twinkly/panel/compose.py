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
is a whole number of `cycles` per loop, a sparkle sits on a circle of time,
and a flowing pattern is a sum of waves whose every term repeats a whole
number of times. So the last frame flows into the first, however the
layers are stacked, and however the frame budget shortens the loop.

And calm unless asked: the defaults are one slow cycle in a twenty-second
loop, and no bulb may change faster than about twice a second
(`MAX_HZ`), which keeps every description out of flashing territory.
"""
from __future__ import annotations

import math

import numpy as np

STYLE = "composed"
MAX_LAYERS = 6
MAX_COLORS = 8
LOOP_DEFAULT = 20
LOOP_MIN, LOOP_MAX = 4, 60
MAX_HZ = 2.0  # how often any one bulb may go round its change, at most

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
        "fade": ("int", 2, 100, 20),         # how long each glint lasts, tenths of a second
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
        "cycles": ("int", 1, 60, 8),         # the slowest flicker's count per loop
    },
}

# For the one plain line a described look gets when nobody wrote one.
_WORDS = {
    "solid": "a solid color", "gradient": "a gradient", "wave": "moving bands",
    "noise": "flowing color", "twinkle": "twinkling bulbs", "sparkle": "soft glints",
    "pulse": "a slow pulse", "flicker": "a flicker",
}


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
    except ValueError as err:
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


def normalize(look: dict) -> dict:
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
    for i, layer in enumerate(out):
        hz = _rate(layer) / loop
        if hz > MAX_HZ:
            raise ValueError(
                f"layers[{i}] changes each bulb about {hz:.1f} times a second; the most is "
                f"{MAX_HZ:g}. Lower its cycles{_rate_hint(layer)} or lengthen loop.")
    return {"layers": out, "loop": loop}


def _rate(layer: dict) -> float:
    """How many times per loop one bulb goes round its change, at most."""
    kind = layer["type"]
    cycles = abs(layer.get("cycles", 0))
    if kind in ("gradient", "wave"):
        return cycles * layer["repeat"] * (abs(layer["turns"]) if layer["axis"] == "spiral" else 1)
    if kind == "noise":
        return layer["flow"] + cycles * layer["scale"]
    if kind == "pulse":
        return cycles
    if kind == "flicker":
        return cycles / 3.0  # the quick parts are small; it is the base rate that reads
    if kind == "twinkle":
        return cycles
    return 0.0


def _rate_hint(layer: dict) -> str:
    kind = layer["type"]
    if kind in ("gradient", "wave"):
        return ", repeat" + (" or turns" if layer["axis"] == "spiral" else "")
    if kind == "noise":
        return ", flow or scale"
    return ""


def colors_of(layers: list[dict]) -> list[str]:
    """The colours a described look shows, for its card and its row."""
    seen: list[str] = []
    for layer in layers:
        for c in layer.get("colors", []):
            if c not in seen:
                seen.append(c)
    return seen[:MAX_COLORS] or ["#FFA055"]


def describe(look: dict) -> str:
    words = [_WORDS[layer["type"]] for layer in look["layers"]]
    words = list(dict.fromkeys(words))
    if len(words) == 1:
        text = words[0]
    else:
        text = ", ".join(words[:-1]) + " and " + words[-1]
    return f"Described look: {text}."


def moves(look: dict) -> bool:
    for layer in look["layers"]:
        kind = layer["type"]
        if kind in ("twinkle", "sparkle", "pulse", "flicker"):
            return True
        if kind in ("gradient", "wave") and layer["cycles"]:
            return True
        if kind == "noise" and (layer["flow"] or layer["cycles"]):
            return True
    return False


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
        count = max(1, min(6000, int(round(rate * n * seconds))))
        attack = min(0.6, fade * 0.3)
        decay = max(0.1, fade - attack)
        times = (np.arange(count) + rng.random(count)) / count * seconds
        bulbs = rng.integers(0, n, count)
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
        for weight, mult in ((0.55, 1.0), (0.3, 3.0), (0.15, 7.0)):
            cycles = np.maximum(1, np.round(layer["cycles"] * mult * (0.75 + 0.5 * rng.random(n))))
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
