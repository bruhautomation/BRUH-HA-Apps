"""BRUH Twinkly's effect engine: a look in, a seamless loop of frames out.

A *look* is a handful of plain settings (a style, its colours, a speed, a
strength, how many lights take part). This module turns one into frames for
one tree, and is the only place that does: the page's preview, the live
preview streamed to the tree and the movie written into the tree's memory
are all the same frames, so what a person approves on screen is what the
tree plays.

Every loop is seamless by construction. A movie on a Twinkly plays round
and round, so anything that moves has to come back to where it started on
the last frame: every bulb's pulse runs a whole number of times per loop,
every sparkle and snowflake is placed on a circle of time, and a colour
drift completes its cycle. Nothing here ever "jumps" at the loop point.

Two colour domains, kept apart on purpose:

* **display**: what the page draws, colours as a person picked them on a
  screen (sRGB, 0..1), with brightness changes already applied as they are
  *seen*. The preview shows this, and the movie is built from it.
* **drive**: what the bulb is told. LEDs are linear (twice the number is
  twice the light) while eyes and screens are not, so `to_drive` raises the
  display value to the power `GAMMA`. That is why a slow fade here looks
  even on the tree instead of rushing through the dim end, which is most of
  what makes Twinkly's own effects look harsh.
"""
from __future__ import annotations

import hashlib
import json
import math
import uuid

import numpy as np

import compose

GAMMA = 2.2
MAX_COLORS = 8

# How a look's speed (1..10) becomes seconds: the length of one twinkle,
# breath or colour step. 1 is a breath every half minute, 10 is lively.
# Twinkly's own slowest is roughly our 7.
def period_seconds(speed: int) -> float:
    speed = max(1, min(10, int(speed)))
    return 24.0 * (0.68 ** (speed - 1))


# The styles, in the order the editor offers them. `uses` says which
# settings mean something for the style, so the editor can hide the rest.
STYLES = {
    "steady": {
        "label": "Steady",
        "blurb": "Every bulb holds its colour. Still and classic.",
        "uses": ["arrange"],
        "fps": 1,
    },
    "twinkle": {
        "label": "Twinkle",
        "blurb": "Bulbs gently dim and return, each in its own time.",
        "uses": ["arrange", "speed", "strength", "density"],
        "fps": 12,
    },
    "sparkle": {
        "label": "Sparkle",
        "blurb": "A soft glint on a few bulbs at a time, fading slowly.",
        "uses": ["arrange", "speed", "strength", "density", "accent"],
        "fps": 15,
    },
    "breathe": {
        "label": "Breathe",
        "blurb": "The whole tree slowly swells and settles.",
        "uses": ["arrange", "speed", "strength"],
        "fps": 10,
    },
    "drift": {
        "label": "Color drift",
        "blurb": "Each bulb slowly melts from one colour into the next.",
        "uses": ["arrange", "speed", "strength"],
        "fps": 8,
    },
    "candle": {
        "label": "Candlelight",
        "blurb": "A warm, uneven flicker, like real flames.",
        "uses": ["arrange", "speed", "strength"],
        "fps": 15,
    },
    "snowfall": {
        "label": "Snowfall",
        "blurb": "Soft flakes of light drift down the tree.",
        "uses": ["speed", "strength", "density", "accent"],
        "fps": 15,
        "spatial": True,
    },
    "glow": {
        "label": "Glow wave",
        "blurb": "Colours roll slowly up the tree in long, soft bands.",
        "uses": ["speed", "strength"],
        "fps": 10,
        "spatial": True,
    },
}

ARRANGEMENTS = {
    "mixed": "Mixed",
    "sequence": "In order",
    "bands": "Bands",
}

DEFAULT_LOOK = {
    "style": "steady",
    "colors": ["#FFA055"],
    "arrange": "mixed",
    "speed": 3,
    "strength": 40,
    "density": 40,
    "accent": "#FFF4E6",
    "brightness": 100,
    "seed": 7,
}

# The longest loop any look asks for, and the frame budget used when the
# tree has not said how much memory it has.
MAX_LOOP_S = 60.0
DEFAULT_BUDGET = 360
MIN_FPS = 6


# -- colours ------------------------------------------------------------------

def hex_to_rgb(value: str) -> tuple[float, float, float]:
    text = str(value or "").strip().lstrip("#")
    if len(text) == 3:
        text = "".join(c * 2 for c in text)
    if len(text) != 6:
        raise ValueError(f"{value!r} is not a colour like #FFA055")
    try:
        return tuple(int(text[i:i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError as err:
        raise ValueError(f"{value!r} is not a colour like #FFA055") from err


def rgb_to_hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c * 255))):02X}" for c in rgb)


def kelvin_to_hex(kelvin: float) -> str:
    """A white of this colour temperature, as it should look on screen.

    Tanner Helland's fit of the black-body curve, which is close enough
    between 1500 K and 9000 K for choosing a white by eye.
    """
    t = max(1500.0, min(9000.0, float(kelvin))) / 100.0
    r = 255.0
    if t <= 66:
        g = 99.4708025861 * math.log(t) - 161.1195681661
        b = 0.0 if t <= 19 else 138.5177312231 * math.log(t - 10) - 305.0447927307
    else:
        r = 329.698727446 * ((t - 60) ** -0.1332047592)
        g = 288.1221695283 * ((t - 60) ** -0.0755148492)
        b = 255.0
    return rgb_to_hex([max(0.0, min(255.0, c)) / 255.0 for c in (r, g, b)])


# -- the look -----------------------------------------------------------------

def normalize(look: dict) -> dict:
    """A look with every setting present, in range and of the right type.

    Raises ValueError with a sentence a person can act on. Unknown keys are
    dropped, so whatever arrives from the page, the integration or brAIn is
    never stored as-is.
    """
    if not isinstance(look, dict):
        raise ValueError("A look is a set of settings.")
    out = dict(DEFAULT_LOOK)
    # A described look (layers, see compose.py) is style `composed`; layers
    # sent without a style mean one. Layers sent WITH a built-in style are
    # ignored: the style was chosen.
    style = str(look.get("style") or "").strip().lower()
    if not style:
        style = compose.STYLE if look.get("layers") is not None else out["style"]
    if style == compose.STYLE:
        return _normalize_composed(look, out)
    if style not in STYLES:
        raise ValueError("The style is one of " + ", ".join(STYLES) + ", or composed (with layers).")
    out["style"] = style
    colors = look.get("colors", out["colors"])
    if isinstance(colors, str):
        colors = [c for c in colors.replace(";", ",").split(",") if c.strip()]
    if not isinstance(colors, list) or not colors:
        raise ValueError("A look needs at least one colour.")
    if len(colors) > MAX_COLORS:
        raise ValueError(f"A look has at most {MAX_COLORS} colours.")
    out["colors"] = [rgb_to_hex(hex_to_rgb(c)) for c in colors]
    arrange = str(look.get("arrange") or out["arrange"]).strip().lower()
    if arrange not in ARRANGEMENTS:
        raise ValueError("The arrangement is mixed, sequence or bands.")
    out["arrange"] = arrange
    for key, low, high in (("speed", 1, 10), ("strength", 0, 100),
                           ("density", 0, 100), ("brightness", 5, 100)):
        value = look.get(key, out[key])
        try:
            value = int(round(float(value)))
        except (TypeError, ValueError, OverflowError) as err:
            raise ValueError(f"{key} is a number from {low} to {high}.") from err
        out[key] = max(low, min(high, value))
    out["accent"] = rgb_to_hex(hex_to_rgb(look.get("accent") or out["accent"]))
    try:
        out["seed"] = int(look.get("seed", out["seed"])) % 1_000_000
    except (TypeError, ValueError, OverflowError):
        out["seed"] = DEFAULT_LOOK["seed"]
    return out


def _normalize_composed(look: dict, out: dict) -> dict:
    """A described look: its layers checked, the built-in dials at their
    defaults (they draw nothing here, so they never change its fingerprint)."""
    described = compose.normalize(look)
    out["style"] = compose.STYLE
    out["colors"] = compose.colors_of(described["layers"])
    value = look.get("brightness", out["brightness"])
    try:
        out["brightness"] = max(5, min(100, int(round(float(value)))))
    except (TypeError, ValueError, OverflowError) as err:
        raise ValueError("brightness is a number from 5 to 100.") from err
    try:
        out["seed"] = int(look.get("seed", out["seed"])) % 1_000_000
    except (TypeError, ValueError, OverflowError) as err:
        raise ValueError("seed is a whole number, such as 7.") from err
    out.update(described)
    try:
        compose.check_measured(out)
    except ValueError:
        # Saved before waves came round (compose._come_round) and calm as
        # written, but not with the cycles that rule gives it.
        out.update(compose.normalize(look, come_round=False))
        compose.check_measured(out)
    return out


def look_key(look: dict) -> str:
    """A stable fingerprint of what a look draws (not its name)."""
    settings = normalize(look)
    blob = json.dumps(settings, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()[:20]


UID_NAMESPACE = uuid.UUID("6f1d3c5e-9a4b-4e7d-8a21-b7c0f3e2d915")


def movie_uid(look: dict, leds: int, profile: str) -> str:
    """The unique_id a look carries on a tree.

    Derived from what it draws and for which tree shape, so a look already
    in a tree's memory is recognised by reading the tree's movie list, and
    an edited look (different frames) is never mistaken for the old one.
    """
    return str(uuid.uuid5(UID_NAMESPACE, f"{look_key(look)}:{int(leds)}:{profile}")).upper()


# -- the tree's shape ---------------------------------------------------------

class Shape:
    """Where each bulb is, as the effects need it.

    `h` is height, 0 at the bottom and 1 at the top; `a` is the angle around
    the trunk; `x`, `y`, `z` are for drawing (y up, z toward the viewer).
    `mapped` says whether these came from the tree's own mapping (the
    Twinkly app's camera step) or were made up from the order of the bulbs.
    """

    def __init__(self, n: int, coordinates=None, source: str = ""):
        self.n = int(n)
        self.mapped = False
        self.source = source or "none"
        pts = _points(coordinates, self.n, source)
        if pts is not None:
            self.mapped = True
            self.h, self.a, self.x, self.y, self.z = pts
        else:
            self.h, self.a, self.x, self.y, self.z = _cone(self.n)

    def for_page(self) -> dict:
        return {
            "mapped": self.mapped,
            "source": self.source,
            "points": [[round(float(x), 4), round(float(y), 4), round(float(z), 4)]
                       for x, y, z in zip(self.x, self.y, self.z)],
        }


def _cone(n: int):
    """A made-up cone: the string wound round from the bottom to the top."""
    i = np.arange(n, dtype=float)
    h = i / max(1, n - 1)
    turns = max(6.0, n / 36.0)
    a = (2 * math.pi * turns * h) % (2 * math.pi)
    r = 0.48 * (1.0 - h) + 0.03
    return h, a, r * np.cos(a), h * 2.0 - 1.0, r * np.sin(a)


def _points(coordinates, n: int, source: str):
    """Heights and angles from the tree's own mapping, or None."""
    if not isinstance(coordinates, list) or len(coordinates) != n or n < 3:
        return None
    if str(source).lower() not in ("2d", "3d"):
        return None
    try:
        xyz = np.array([[float(c.get("x", 0)), float(c.get("y", 0)), float(c.get("z", 0))]
                        for c in coordinates], dtype=float)
    except (TypeError, ValueError, AttributeError):
        return None
    if not np.all(np.isfinite(xyz)):
        return None
    if str(source).lower() == "2d":
        xyz[:, 2] = 0.0
        axes = [1]
    else:
        axes = [0, 1, 2]
    # The trunk is the axis along which the tree narrows: the other two
    # coordinates' spread around the centre falls with height on a cone.
    best = None
    for axis in axes:
        v = xyz[:, axis]
        if np.ptp(v) < 1e-6:
            continue
        others = [k for k in range(3) if k != axis]
        centred = xyz[:, others] - np.median(xyz[:, others], axis=0)
        radius = np.sqrt((centred ** 2).sum(axis=1))
        if np.ptp(radius) < 1e-9:
            corr = 0.0
        else:
            corr = float(np.corrcoef(v, radius)[0, 1])
        score = abs(corr) if math.isfinite(corr) else 0.0
        if best is None or score > best[0]:
            best = (score, axis, corr)
    if best is None:
        return None
    _, axis, corr = best
    v = xyz[:, axis]
    h = (v - v.min()) / max(1e-9, np.ptp(v))
    if corr > 0:  # wider at the top of this axis: it is upside down
        h = 1.0 - h
    others = [k for k in range(3) if k != axis]
    u = xyz[:, others[0]] - np.median(xyz[:, others[0]])
    w = xyz[:, others[1]] - np.median(xyz[:, others[1]])
    span = max(1e-9, float(max(np.abs(u).max(), np.abs(w).max())))
    u, w = u / span, w / span
    a = np.arctan2(w, u) % (2 * math.pi)
    tall = 2.0
    return h, a, u * 0.5, h * tall - tall / 2, w * 0.5


# -- planning a loop ----------------------------------------------------------

class Plan:
    def __init__(self, fps: int, frames: int, note: str = "", cycle: float | None = None):
        self.fps = int(fps)
        self.frames = int(frames)
        self.note = note
        self.cycle = cycle  # seconds one change takes as drawn, where that is a thing

    @property
    def seconds(self) -> float:
        return self.frames / self.fps


def plan(look: dict, budget: int | None = None) -> Plan:
    """How many frames, at what rate, for this look within this budget."""
    look = normalize(look)
    budget = max(1, int(budget or DEFAULT_BUDGET))
    style = look["style"]
    if style == compose.STYLE:
        if not compose.moves(look):
            return Plan(1, 1)
        # Never shortened to fit (that would speed it up past what was
        # checked): fewer frames a second instead, as few as one.
        want = float(look["loop"])
        fps = max(1, min(compose.fps(look), int(budget // want)))
        return Plan(fps, max(2, int(round(fps * want))))
    else:
        info = STYLES[style]
    if style == "steady":
        return Plan(1, 1)
    p = period_seconds(look["speed"])
    n_colors = len(look["colors"])
    if style == "drift":
        cycle = p * max(2, n_colors)
        want = cycle * max(1, round(20.0 / cycle)) if cycle < 20 else cycle
    elif style == "glow":
        cycle = p * 2.0
        want = cycle * max(1, round(24.0 / cycle))
    elif style == "breathe":
        want = p * max(1, round(16.0 / p))
    elif style in ("sparkle", "snowfall"):
        # Glints and flakes are placed evenly round the loop, so a short
        # loop does not read as repeating; a high frame rate matters more.
        want = 20.0
    else:  # twinkle, candle
        want = max(16.0, min(MAX_LOOP_S, p * 2.0))
    want = min(MAX_LOOP_S, want)
    fps = info["fps"]
    note = ""
    if fps * want > budget:
        fps = max(MIN_FPS, int(budget // want))
    if fps * want > budget:
        want = budget / fps
        note = "Shortened to fit the lights' memory, so it repeats a little sooner."
    frames = min(max(2, int(round(fps * want))), budget)
    cycle, asked = _cycle(look, frames / fps)
    if cycle and cycle < 0.9 * asked:
        note = "Runs faster than its speed setting, to fit the lights' memory."
    return Plan(fps, frames, note, cycle)


def _cycle(look: dict, seconds: float) -> tuple[float | None, float]:
    """How long one change takes in a loop this long, and how long the speed
    asks for. The loop holds a whole number of them, so a loop cut short to
    fit runs quicker. Counted as `render` counts it; the styles timed in
    seconds (glints, flakes, a flame) keep their time and have none."""
    p = period_seconds(look["speed"])
    if look["style"] in ("twinkle", "breathe"):
        return seconds / max(1, round(seconds / p)), p
    if look["style"] == "glow":
        return seconds / max(1, round(seconds / (p * 2))), p * 2
    if look["style"] == "drift":
        k = max(2, len(look["colors"]))
        return seconds / max(1, round(seconds / (p * k))) / k, p
    return None, p


# -- drawing ------------------------------------------------------------------

def _rng(look: dict) -> np.random.Generator:
    return np.random.default_rng(int(look["seed"]) * 7919 + 17)


def _palette(look: dict) -> np.ndarray:
    return np.array([hex_to_rgb(c) for c in look["colors"]], dtype=float)


def _assign(look: dict, shape: Shape, rng: np.random.Generator) -> np.ndarray:
    """Each bulb's own colour, (N, 3)."""
    pal = _palette(look)
    n, k = shape.n, len(pal)
    if k == 1:
        return np.repeat(pal, n, axis=0)
    arrange = look["arrange"]
    if arrange == "sequence":
        idx = np.arange(n) % k
    elif arrange == "bands":
        pos = np.clip(shape.h, 0, 0.999999) * k
        lo = np.floor(pos).astype(int)
        f = pos - lo
        # A soft edge between bands, a fifth of a band wide.
        t = np.clip((f - 0.9) / 0.1, 0, 1)
        t = t * t * (3 - 2 * t)
        hi = np.minimum(lo + 1, k - 1)
        return pal[lo] * (1 - t)[:, None] + pal[hi] * t[:, None]
    else:  # mixed: random, never the same colour twice in a row
        idx = np.empty(n, dtype=int)
        prev = -1
        for i in range(n):
            choice = int(rng.integers(0, k - 1)) if k > 1 else 0
            if choice >= prev and prev >= 0:
                choice += 1
            idx[i] = choice % k
            prev = idx[i]
    return pal[idx]


def _phase_offsets(look: dict, shape: Shape, rng: np.random.Generator) -> np.ndarray:
    if look["arrange"] == "bands":
        return shape.h.copy()
    if look["arrange"] == "sequence":
        return (np.arange(shape.n) / max(1, shape.n)) * 3.0 % 1.0
    return rng.random(shape.n)


def _smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def render(look: dict, shape: Shape, budget: int | None = None) -> tuple[np.ndarray, Plan]:
    """The loop, in the display domain: (frames, bulbs, 3), 0..1."""
    look = normalize(look)
    pl = plan(look, budget)
    rng = _rng(look)
    n, F = shape.n, pl.frames
    seconds = pl.seconds
    t = (np.arange(F, dtype=float) / F)[:, None]  # (F, 1) loop phase 0..1
    base = _assign(look, shape, rng)               # (N, 3)
    style = look["style"]
    if style == compose.STYLE:
        out = compose.render(look, shape, F, seconds, look["seed"])
        out = np.clip(out, 0.0, 1.0) * (look["brightness"] / 100.0)
        return out.astype(np.float32), pl
    strength = look["strength"] / 100.0
    density = look["density"] / 100.0
    p = period_seconds(look["speed"])

    if style == "steady":
        out = np.broadcast_to(base, (F, n, 3)).copy()

    elif style == "twinkle":
        cycles = max(1, round(seconds / p))
        k = np.full(n, cycles, dtype=float)
        if cycles >= 2:
            k += (rng.random(n) < 0.35)  # some bulbs a touch quicker
        phase = rng.random(n)
        width = 0.22 + 0.6 * density  # share of each cycle spent dipping
        x = (k[None, :] * t + phase[None, :]) % 1.0
        dip = np.where(x < width, 0.5 - 0.5 * np.cos(2 * math.pi * x / width), 0.0)
        depth = 0.18 + 0.72 * strength
        env = 1.0 - depth * dip
        out = base[None, :, :] * env[:, :, None]

    elif style == "sparkle":
        accent = np.array(hex_to_rgb(look["accent"]))
        rest = 1.0 - 0.25 * strength
        rate = 0.006 + 0.06 * density  # glints per bulb per second
        count = max(1, int(round(rate * n * seconds)))
        attack = 0.12
        decay = float(np.clip(p * 0.22, 0.35, 3.0))
        reach = attack + decay * 4.0
        times = (np.arange(count) + rng.random(count)) / count * seconds
        bulbs = rng.integers(0, n, count)
        clock = t[:, 0] * seconds
        glint = np.zeros((F, n))
        for when, bulb in zip(times, bulbs):
            dt = (clock - when) % seconds
            env = np.where(dt < attack, _smooth(dt / attack),
                           np.where(dt < reach, np.exp(-(dt - attack) / decay * 1.6), 0.0))
            np.maximum(glint[:, bulb], env, out=glint[:, bulb])
        amount = 0.55 + 0.45 * strength
        resting = base * rest
        out = resting[None] + (accent[None, None, :] - resting[None]) * (glint * amount)[:, :, None]

    elif style == "breathe":
        cycles = max(1, round(seconds / p))
        roll = 0.3 if shape.mapped else 0.0
        x = cycles * t - roll * shape.h[None, :]
        depth = 0.12 + 0.6 * strength
        env = 1.0 - depth * (0.5 - 0.5 * np.cos(2 * math.pi * x))
        out = base[None] * env[:, :, None]

    elif style == "drift":
        pal = _palette(look)
        k = len(pal)
        if k == 1:  # one colour: drift its brightness instead, very gently
            pal = np.vstack([pal, pal * 0.55])
            k = 2
        cycles = max(1, round(seconds / (p * k)))
        offsets = _phase_offsets(look, shape, rng)
        pos = ((cycles * t + offsets[None, :]) % 1.0) * k
        lo = np.floor(pos).astype(int) % k
        f = pos - np.floor(pos)
        blend_share = 0.3 + 0.6 * strength  # how much of each step is blending
        mix = _smooth((f - (1 - blend_share)) / blend_share)
        hi = (lo + 1) % k
        out = pal[lo] * (1 - mix)[:, :, None] + pal[hi] * mix[:, :, None]

    elif style == "candle":
        speed = 1.0 / max(0.4, p / 8.0)
        flick = np.zeros((F, n))
        weights = (0.55, 0.3, 0.15)
        for weight, hz in zip(weights, (0.35, 1.1, 2.6)):
            cycles = np.maximum(1, np.round(seconds * hz * speed * (0.75 + 0.5 * rng.random(n))))
            phase = rng.random(n)
            flick += weight * np.sin(2 * math.pi * (cycles[None, :] * t + phase[None, :]))
        flick = np.clip(flick, -1, 1)
        depth = 0.12 + 0.55 * strength
        env = 1.0 - depth * (0.5 + 0.5 * flick)
        # A flame cools toward orange as it dips.
        warm = np.stack([env, env ** 1.35, env ** 2.0], axis=-1)
        out = base[None] * warm

    elif style == "snowfall":
        accent = np.array(hex_to_rgb(look["accent"]))
        ground = base * (0.45 + 0.35 * (1.0 - strength))
        fall = float(np.clip(p * 1.1, 2.5, 18.0))
        flakes_per_s = (0.4 + 4.0 * density) * max(0.4, n / 400.0)
        count = max(1, int(round(flakes_per_s * seconds)))
        starts = (np.arange(count) + rng.random(count)) / count * seconds
        angles = rng.random(count) * 2 * math.pi
        clock = t[:, 0] * seconds
        sigma_h = 0.045 if shape.mapped else 0.012
        snow = np.zeros((F, n))
        for when, ang in zip(starts, angles):
            dt = (clock - when) % seconds
            live = dt < fall
            if not live.any():
                continue
            y = 1.05 - 1.1 * (dt[live] / fall)
            dh = shape.h[None, :] - y[:, None]
            near = np.exp(-(dh / sigma_h) ** 2)
            if shape.mapped:
                da = np.angle(np.exp(1j * (shape.a - ang)))
                near = near * np.exp(-(da / 0.45) ** 2)[None, :]
            else:
                near = near * (np.cos(shape.a - ang) > 0.92)[None, :]
            snow[live] = np.maximum(snow[live], near)
        amount = 0.6 + 0.4 * strength
        out = ground[None] + (accent[None, None, :] - ground[None]) * (np.clip(snow, 0, 1) * amount)[:, :, None]

    elif style == "glow":
        pal = _palette(look)
        k = len(pal)
        cycles = max(1, round(seconds / (p * 2)))
        pos = ((shape.h[None, :] * 0.8 - cycles * t) % 1.0) * k
        lo = np.floor(pos).astype(int) % k
        f = pos - np.floor(pos)
        mix = 0.5 - 0.5 * np.cos(math.pi * f)
        hi = (lo + 1) % k
        col = pal[lo] * (1 - mix)[:, :, None] + pal[hi] * mix[:, :, None]
        depth = 0.1 + 0.5 * strength
        wave = 0.5 - 0.5 * np.cos(2 * math.pi * (shape.h[None, :] * 1.5 - cycles * t))
        out = col * (1.0 - depth * wave)[:, :, None]

    else:  # pragma: no cover - normalize() refuses unknown styles
        raise ValueError(style)

    out = np.clip(out, 0.0, 1.0) * (look["brightness"] / 100.0)
    return out.astype(np.float32), pl


# -- encoding -----------------------------------------------------------------

# A Twinkly with a white chip (led_profile RGBW) takes four bytes a bulb,
# white first. The white chip is warm, so whites are made from it and the
# colour chips add only what it lacks: a warm white is the white chip alone,
# a cool white is the white chip plus some blue and green.
# A 2700 K chip, in the drive domain (kelvin_to_hex(2700) raised to GAMMA).
WHITE_CHIP = np.array([1.0, 0.40, 0.095])


def to_drive(display: np.ndarray) -> np.ndarray:
    return np.clip(display, 0.0, 1.0) ** GAMMA


def encode(display: np.ndarray, profile: str = "RGB") -> bytes:
    """Frames for the tree: frame after frame, bulb after bulb."""
    drive = to_drive(display)
    if str(profile).upper() == "RGBW":
        w = np.min(drive / WHITE_CHIP, axis=-1)
        w = np.clip(w, 0.0, 1.0)
        rgb = np.clip(drive - w[..., None] * WHITE_CHIP, 0.0, 1.0)
        out = np.concatenate([w[..., None], rgb], axis=-1)
    else:
        out = drive
    return np.round(out * 255.0).astype(np.uint8).tobytes()


def encode_preview(display: np.ndarray) -> bytes:
    """Frames for the page, as they look: RGB bytes."""
    return np.round(np.clip(display, 0.0, 1.0) * 255.0).astype(np.uint8).tobytes()


def bytes_per_led(profile: str) -> int:
    return 4 if str(profile).upper() == "RGBW" else 3
