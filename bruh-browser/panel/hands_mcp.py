#!/usr/bin/env python3
"""Direct control: the screen, the mouse and the keyboard, as MCP tools.

The other way an errand drives this add-on's Chrome. The Claude extension
refuses or stalls on a good many sites (owner: "Sites like Amazon, LinkedIn,
Reddit will pretty much always need the non-extension option"), and it needs
its own claude.ai sign-in and a paired browser. This needs none of that: it
is what a person at the screen has. A picture of the whole screen (Chrome's
tabs and address bar included), a pointer, and keys.

A stdio MCP server (`python3 hands_mcp.py`, newline-delimited JSON-RPC) named
`desktop` in the run's `--mcp-config`, so the model sees:

* `mcp__desktop__computer`: one tool shaped like Anthropic's computer tool,
  which the model already knows: `screenshot`, `left_click`, `right_click`,
  `middle_click`, `double_click`, `triple_click`, `mouse_move`,
  `left_click_drag`, `type`, `key`, `scroll`, `wait`, `zoom`. Every action
  answers with a fresh picture, so a step is one call, not two.
* `mcp__desktop__open_url`: a new tab on an http(s) address, done the way
  a person does it: ctrl+t, the address typed key by key, Return.
* `mcp__desktop__saved_sign_ins` and `mcp__desktop__sign_in`: the
  household's saved sign-ins (`vault.py`). The model sees each one's site,
  label and username, never a password; `sign_in` reads the address Chrome
  shows, refuses unless the sign-in is for that site over https, clicks the
  field and types the username or password into it like any other typing.

**A click says what it is on** (`target`, required, in words: "the Add to
cart button"). It is the line a person reads in the errand's log, and it is
what the spending guard reads (`purchase_hook.py`): a click at coordinates
names nothing by itself, and a guard that sees only numbers sees nothing.
It is the model's own word for what it presses, so it is a net and not a
proof, as the guard's own page says.

**Only a mouse and a keyboard reach Chrome, and they move like a hand**
(owner: "only ever use standard mouse and keyboard inputs ... interacts with
chrome exactly like a human would"). Every input is an ordinary X pointer or
key event (xdotool's XTEST, the same events a USB mouse and keyboard make);
nothing is handed to Chrome another way: no command line, no paste, no
JavaScript in the page, no DevTools protocol (remote debugging stays off),
no shell, no files. And the events have a person's timing: the pointer
travels a curved, eased path whose time grows with the distance (sometimes a
little past the target and back), rests before it presses, holds a button
or a key for tens of milliseconds, types one key at a time at a typist's
uneven pace, and turns the wheel a notch at a time. None of it is a fixed
pattern: every timing, curve, landing point and slip is drawn at random
(mostly normal draws kept within a person's range), and the person itself
is drawn anew for each run (`Hand`: pace, aim, typing speed, how often a
key slips and is taken back, how much the mouse wanders while looking). Looking (the screenshot,
`zoom`, where the pointer is, how big the screen is) only reads the screen.
The clipboard is read once, before a saved sign-in is typed: the address
bar's own copy of the address (ctrl+l, ctrl+c, Escape), taken only when the
keyboard is proved to be in the address bar (`current_host`), so the sign-in
goes only to its own site.
`capture()` is also what the panel uses for the picture it sends to a phone
when an errand stops to ask (`server.Helper`).

The picture is scaled so its long edge is at most `MAX_EDGE`, and the
model's coordinates are scaled back, so a bigger `screen_resolution` costs
nothing in accuracy the model can use.
"""
from __future__ import annotations

import base64
import io
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import time

import vault

DISPLAY = os.environ.get("DISPLAY", ":1")
MAX_EDGE = 1456
QUALITY = 72
SETTLE_S = 0.9            # after an action, before the picture
MAX_WAIT_S = 15
MAX_TYPE = 800            # typed key by key: about two minutes
SERVER = "desktop"

CLICKS = {"left_click": (1, 1), "right_click": (3, 1), "middle_click": (2, 1),
          "double_click": (1, 2), "triple_click": (1, 3)}
ACTIONS = ("screenshot", *CLICKS, "mouse_move", "left_click_drag", "type", "key",
           "scroll", "wait", "zoom")
SCROLL_BUTTON = {"up": 4, "down": 5, "left": 6, "right": 7}
# What the model calls a key, as the X keysym xdotool wants.
KEYS = {"enter": "Return", "return": "Return", "esc": "Escape", "escape": "Escape",
        "backspace": "BackSpace", "delete": "Delete", "del": "Delete", "tab": "Tab",
        "space": "space", "pageup": "Prior", "page_up": "Prior", "pgup": "Prior",
        "pagedown": "Next", "page_down": "Next", "pgdn": "Next", "home": "Home",
        "end": "End", "up": "Up", "down": "Down", "left": "Left", "right": "Right",
        "arrowup": "Up", "arrowdown": "Down", "arrowleft": "Left", "arrowright": "Right",
        "ctrl": "ctrl", "control": "ctrl", "cmd": "ctrl", "command": "ctrl",
        "meta": "ctrl", "alt": "alt", "option": "alt", "shift": "shift",
        "super": "super", "insert": "Insert", "plus": "plus", "minus": "minus"}
KEY_OK = re.compile(r"^[A-Za-z0-9_]{1,24}$")
_rng = random.SystemRandom()


class Refused(Exception):
    """A call the tool will not make; its words go back to the model."""


def _env() -> dict:
    return {**os.environ, "DISPLAY": DISPLAY}


def _x(*argv: str, timeout: float = 15) -> str:
    try:
        done = subprocess.run(["xdotool", *argv], env=_env(), capture_output=True,
                              timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Refused(f"The screen could not be reached ({exc}).") from exc
    if done.returncode != 0:
        raise Refused("The screen did not take that: "
                      + done.stderr.decode(errors="replace").strip()[:200])
    return done.stdout.decode(errors="replace")


def _grab():
    """The whole screen as a PIL image."""
    from PIL import Image, ImageGrab
    try:
        return ImageGrab.grab(xdisplay=DISPLAY).convert("RGB")
    except Exception:  # noqa: BLE001 — a Pillow built without XCB: ask scrot
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.png")
            done = subprocess.run(["scrot", "-o", path], env=_env(),
                                  capture_output=True, timeout=15, check=False)
            if done.returncode != 0:
                raise Refused("No picture of the screen could be taken: "
                              + done.stderr.decode(errors="replace").strip()[:200])
            with Image.open(path) as shot:
                return shot.convert("RGB")


def _pointer() -> tuple[int, int] | None:
    try:
        out = _x("getmouselocation", "--shell", timeout=5)
        found = dict(line.split("=", 1) for line in out.split() if "=" in line)
        return int(found["X"]), int(found["Y"])
    except (Refused, KeyError, ValueError):
        return None


def _scale(size: tuple[int, int]) -> float:
    """Screen pixels per picture pixel (1.0 when the screen is small enough)."""
    return max(1.0, max(size) / float(MAX_EDGE))


def _jpeg(image, quality: int = QUALITY) -> bytes:
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue()


def capture(pointer: bool = True, max_edge: int = MAX_EDGE,
            quality: int = QUALITY) -> tuple[bytes, float]:
    """(a JPEG of the screen, screen pixels per picture pixel)."""
    from PIL import Image, ImageDraw
    shot = _grab()
    at = _pointer() if pointer else None
    if at:
        # ImageGrab leaves the pointer out; a person can see where theirs is.
        draw = ImageDraw.Draw(shot)
        x, y = at
        draw.ellipse((x - 7, y - 7, x + 7, y + 7), outline=(255, 0, 90), width=2)
        draw.line((x - 11, y, x + 11, y), fill=(255, 0, 90), width=1)
        draw.line((x, y - 11, x, y + 11), fill=(255, 0, 90), width=1)
    scale = max(1.0, max(shot.size) / float(max_edge))
    if scale > 1.0:
        shot = shot.resize((round(shot.size[0] / scale), round(shot.size[1] / scale)),
                           Image.LANCZOS)
    return _jpeg(shot, quality), scale


def _screen() -> tuple[int, int]:
    out = _x("getdisplaygeometry", timeout=5).split()
    return int(out[0]), int(out[1])


def look(coordinate, half: int = 48) -> bytes:
    """A small grey thumbnail of the screen around a point of the latest
    picture: what a tap on a human check compares, so it clicks only when
    the page still shows what the errand stopped at."""
    from PIL import Image
    shot = _grab()
    scale = _scale(shot.size)
    x, y = _point(coordinate, scale, shot.size)
    box = (max(0, x - half), max(0, y - half),
           min(shot.size[0], x + half), min(shot.size[1], y + half))
    part = shot.crop(box).convert("L").resize((16, 16), Image.BILINEAR)
    return part.tobytes()


def same_view(before: bytes | None, after: bytes | None, tolerance: float = 14.0) -> bool:
    """Two `look`s show the same thing (mean difference per pixel, 0-255)."""
    if not before or not after or len(before) != len(after):
        return False
    return sum(abs(a - b) for a, b in zip(before, after)) / len(before) <= tolerance


def _point(value, scale: float, size: tuple[int, int], name: str = "coordinate"):
    if (not isinstance(value, (list, tuple)) or len(value) != 2
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                       for v in value)):
        raise Refused(f"`{name}` must be [x, y] in the picture's pixels.")
    x, y = round(value[0] * scale), round(value[1] * scale)
    if not (0 <= x < size[0] and 0 <= y < size[1]):
        raise Refused(f"`{name}` {list(value)} is off the screen; take a screenshot "
                      "and read the position from it.")
    return x, y


def _between(lo: float, hi: float) -> float:
    return _rng.uniform(lo, hi)


def _gauss(mean: float, sd: float, lo: float, hi: float) -> float:
    """A normal draw kept between lo and hi: most values near the mean, the
    odd one far from it, as a person's timings are."""
    return min(hi, max(lo, _rng.gauss(mean, sd)))


def _rest(lo: float, hi: float) -> None:
    time.sleep(_between(lo, hi))


def _sleep_arg(seconds: float) -> list[str]:
    """xdotool's own `sleep`, so a chained sequence keeps its timing."""
    return ["sleep", f"{max(0.0, seconds):.3f}"]


class Hand:
    """The person at the screen for this run, drawn at random when the run
    starts (this server is started once per errand run): how quick their
    mouse is, how true their aim, how fast and how cleanly they type, how
    often they overshoot or let the mouse wander. Two runs are two people,
    so no two errands move or type with the same rhythm."""

    def __init__(self, rng=None):
        r = rng or _rng
        self.pace = r.uniform(0.8, 1.35)           # mouse time multiplier
        self.aim = r.uniform(0.7, 2.0)             # aim scatter, px (one sd)
        self.miss = r.uniform(0.15, 0.45)          # a long move lands off, then corrects
        self.wander = r.uniform(0.3, 0.8)          # the mouse drifts while looking
        self.key_gap = r.uniform(0.075, 0.17)      # mean gap between keys, s
        self.key_hold = r.uniform(0.045, 0.09)     # mean time a key is down, s
        self.typo = r.uniform(0.004, 0.025)        # per letter
        self.think = r.uniform(0.02, 0.06)         # a pause mid-typing


HAND = Hand()


def hand_path(start: tuple[int, int], end: tuple[int, int],
              size: tuple[int, int] | None = None) -> list[tuple[int, int, float]]:
    """The points a hand moves the pointer through, each with the pause
    after it. One quick movement on a bowed curve, slow at both ends and
    fast in the middle, its time growing with the distance (Fitts) and with
    this hand's pace, a pixel of tremor all the way; on a longer move, now
    and then, it lands a little past, short of or beside the target, rests a
    beat and makes a small second movement onto it. Every draw is random;
    the last point is exactly `end`."""
    (sx, sy), (ex, ey) = start, end
    dx, dy = ex - sx, ey - sy
    dist = math.hypot(dx, dy)
    if dist < 1:
        return [(ex, ey, 0.0)]
    width, height = size or (10 ** 6, 10 ** 6)
    goal = (float(ex), float(ey))
    missed = dist > 120 and _rng.random() < HAND.miss
    if missed:
        along = _gauss(0, 0.035, -0.08, 0.08) * dist
        along = along if abs(along) >= 3 else math.copysign(_between(3, 8), along or 1)
        beside = _gauss(0, 4, -10, 10)
        goal = (ex + dx / dist * along - dy / dist * beside,
                ey + dy / dist * along + dx / dist * beside)
    points = _stroke((sx, sy), goal, HAND.pace * _gauss(1, 0.12, 0.75, 1.35),
                     (width, height), jitter=True)
    if missed:
        if points:
            points[-1] = (*points[-1][:2], _gauss(0.09, 0.04, 0.03, 0.22))
        last = points[-1][:2] if points else (sx, sy)
        points += _stroke(last, (ex, ey), HAND.pace * _between(0.9, 1.3),
                          (width, height), jitter=False)
    if not points or points[-1][:2] != (ex, ey):
        points.append((ex, ey, 0.0))
    return points


def _stroke(start, goal, pace: float, size: tuple[int, int],
            jitter: bool) -> list[tuple[int, int, float]]:
    """One movement: a cubic curve with random bow, eased in and out."""
    (sx, sy), (gx, gy) = start, goal
    dx, dy = gx - sx, gy - sy
    dist = math.hypot(dx, dy)
    if dist < 1:
        return []
    duration = (0.1 + 0.085 * math.log2(1 + dist / 10.0)) * pace
    steps = max(4, min(100, round(duration / _between(0.009, 0.014))))
    nx, ny = -dy / dist, dx / dist              # across the line of travel
    bow = max(-90.0, min(90.0, dist * _gauss(0, 0.09, -0.22, 0.22)))
    c1 = (sx + dx * _between(0.15, 0.4) + nx * bow,
          sy + dy * _between(0.15, 0.4) + ny * bow)
    c2 = (sx + dx * _between(0.6, 0.9) + nx * bow * _between(0.2, 1.0),
          sy + dy * _between(0.6, 0.9) + ny * bow * _between(0.2, 1.0))
    # Some hands speed up sooner than they slow down, some the other way.
    skew = _between(0.8, 1.25)
    width, height = size
    points: list[tuple[int, int, float]] = []
    for i in range(1, steps + 1):
        t = 0.5 - 0.5 * math.cos(math.pi * (i / steps) ** skew)
        u = 1 - t
        x = u ** 3 * sx + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t ** 3 * gx
        y = u ** 3 * sy + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t ** 3 * gy
        if jitter and i < steps:
            x += _gauss(0, 0.45, -1.2, 1.2)
            y += _gauss(0, 0.45, -1.2, 1.2)
        px = min(max(round(x), 0), width - 1)
        py = min(max(round(y), 0), height - 1)
        if points and points[-1][:2] == (px, py):
            continue
        points.append((px, py, duration / steps * _gauss(1, 0.2, 0.5, 1.8)))
    return points


def aim(x: int, y: int, size: tuple[int, int]) -> tuple[int, int]:
    """Where the press really lands: near the point meant, never exactly
    on it every time, within a few pixels."""
    ax = round(x + _gauss(0, HAND.aim, -4, 4))
    ay = round(y + _gauss(0, HAND.aim, -4, 4))
    return min(max(ax, 0), size[0] - 1), min(max(ay, 0), size[1] - 1)


def _glide(x: int, y: int, size: tuple[int, int] | None = None,
           slow: float = 1.0) -> None:
    """Move the pointer there the way a hand does (`hand_path`), in one
    xdotool run so its timing holds: pages show menus and tooltips on the
    way in."""
    start = _pointer() or (x, y)
    argv: list[str] = []
    for px, py, pause in hand_path(start, (x, y), size):
        argv += ["mousemove", str(px), str(py)]
        if pause:
            argv += _sleep_arg(pause * slow)
    _x(*argv, timeout=20)


def idle(seconds: float) -> None:
    """Look at the screen for about that long. Often the hand on the mouse
    drifts a few pixels meanwhile, slowly, as a resting hand does."""
    seconds = max(0.2, seconds * _gauss(1, 0.25, 0.6, 1.6))
    at = _pointer()
    if at is None or _rng.random() > HAND.wander:
        time.sleep(seconds)
        return
    began = time.monotonic()
    time.sleep(seconds * _between(0.1, 0.5))
    reach = _gauss(5, 3, 1.5, 14)
    angle = _between(0, 2 * math.pi)
    to = (round(at[0] + reach * math.cos(angle)), round(at[1] + reach * math.sin(angle)))
    try:
        size = _screen()
        to = (min(max(to[0], 0), size[0] - 1), min(max(to[1], 0), size[1] - 1))
        argv: list[str] = []
        for px, py, pause in _stroke(at, to, _between(2.0, 4.0), size, jitter=True):
            argv += ["mousemove", str(px), str(py), *_sleep_arg(pause)]
        if argv:
            _x(*argv, timeout=10)
    except Refused:
        pass
    left = seconds - (time.monotonic() - began)
    if left > 0:
        time.sleep(left)


def _press(button: int, repeat: int = 1) -> None:
    """A button pressed and let go as a finger does: held for tens of
    milliseconds, and a double click as two presses a beat apart."""
    argv: list[str] = []
    for i in range(repeat):
        if i:
            argv += _sleep_arg(_gauss(0.1, 0.025, 0.05, 0.18))
        argv += ["mousedown", str(button), *_sleep_arg(_gauss(0.085, 0.022, 0.04, 0.16)),
                 "mouseup", str(button)]
    _x(*argv)


def _chord(combo: str) -> None:
    """One key or chord as fingers press it: modifiers down first, a beat
    apart, the key held briefly, then everything let go in reverse."""
    parts = combo.split("+")
    argv: list[str] = []
    for part in parts:
        if argv:
            argv += _sleep_arg(_gauss(0.05, 0.018, 0.02, 0.11))
        argv += ["keydown", part]
    argv += _sleep_arg(_gauss(HAND.key_hold * 1.2, 0.02, 0.035, 0.16))
    for part in reversed(parts):
        argv += ["keyup", part, *_sleep_arg(_gauss(0.03, 0.012, 0.008, 0.07))]
    _x(*argv)


def _hold(keys: list[str]) -> None:
    for key in keys:
        _x("keydown", key)
        _rest(0.03, 0.08)


def _let_go(keys: list[str]) -> None:
    for key in reversed(keys):
        try:
            _x("keyup", key)
        except Refused:
            pass


# The US keyboard this add-on's screen has: a shifted character and the key
# under it, so Shift can be pressed as its own key.
SHIFTED = dict(zip('~!@#$%^&*()_+{}|:"<>?',
                   ("grave", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0",
                    "minus", "equal", "bracketleft", "bracketright", "backslash",
                    "semicolon", "apostrophe", "comma", "period", "slash")))


def shifted(ch: str) -> str | None:
    """The unshifted key for a character typed with Shift, else None."""
    if "A" <= ch <= "Z":
        return ch.lower()
    return SHIFTED.get(ch)


NEIGHBOURS = {
    "q": "wa", "w": "qes", "e": "wrd", "r": "etf", "t": "ryg", "y": "tuh",
    "u": "yij", "i": "uok", "o": "ipl", "p": "ol", "a": "qsz", "s": "awdx",
    "d": "sefc", "f": "drgv", "g": "fthb", "h": "gyjn", "j": "hukm",
    "k": "jil", "l": "ko", "z": "asx", "x": "zsdc", "c": "xdfv", "v": "cfgb",
    "b": "vghn", "n": "bhjm", "m": "njk"}


def _key(ch: str) -> None:
    """One character's key, held for a little while."""
    hold = _gauss(HAND.key_hold, HAND.key_hold * 0.3, 0.025, 0.16)
    base = shifted(ch)
    if base:
        # Shift goes down first and comes up last, as a finger does,
        # never in the same instant as the key.
        _x("keydown", "shift", *_sleep_arg(_gauss(0.05, 0.015, 0.025, 0.1)),
           "keydown", base, *_sleep_arg(hold),
           "keyup", base, *_sleep_arg(_gauss(0.03, 0.012, 0.008, 0.07)),
           "keyup", "shift", timeout=10)
    else:
        # xdotool holds a key for half its --delay, then waits the other half.
        _x("type", "--delay", str(round(hold * 2000)), "--", ch, timeout=10)


def _gap(ch: str, word: float) -> float:
    """The pause after a key: this typist's pace, this word's pace, longer
    after a space or punctuation, and now and then a pause to think."""
    gap = _gauss(HAND.key_gap, HAND.key_gap * 0.35, 0.02, 0.6) * word
    if ch in " \n\t":
        gap += _gauss(0.07, 0.04, 0.0, 0.25)
    elif ch in ".,;:!?@/-":
        gap += _gauss(0.05, 0.03, 0.0, 0.2)
    if _rng.random() < HAND.think:
        gap += _gauss(0.45, 0.2, 0.15, 1.2)
    return max(0.0, gap - 0.006)   # what xdotool itself takes to start


def type_text(text: str) -> None:
    """Typed one key at a time as a person types: an uneven pace, each word
    a little quicker or slower than the last, and now and then a wrong
    neighbouring key, noticed a key or two later, taken back with Backspace
    and typed again, so the field ends with exactly `text`. Never pasted,
    whatever the length."""
    word = 1.0
    i = 0
    while i < len(text):
        ch = text[i]
        if i == 0 or text[i - 1] in " \n\t":
            word = _gauss(1, 0.18, 0.65, 1.5)
        slip = NEIGHBOURS.get(ch.lower())
        if slip and _rng.random() < HAND.typo:
            wrong = _rng.choice(slip)
            _key(wrong.upper() if ch.isupper() else wrong)
            time.sleep(_gap(wrong, word))
            # Carried on for a key or two before noticing, within the word.
            ahead = 0
            for _ in range(_rng.choice((0, 0, 1, 1, 2))):
                nxt = i + 1 + ahead
                if nxt < len(text) and text[nxt].isalpha():
                    _key(text[nxt])
                    time.sleep(_gap(text[nxt], word))
                    ahead += 1
            time.sleep(_gauss(0.3, 0.12, 0.12, 0.8))       # noticing
            for _ in range(ahead + 1):
                _chord("BackSpace")
                time.sleep(_gauss(0.1, 0.03, 0.05, 0.2))
            time.sleep(_gauss(0.12, 0.05, 0.04, 0.3))
        _key(ch)
        time.sleep(_gap(ch, word))
        i += 1


def press_keys(text) -> None:
    """Keys and chords (`key_combo`) pressed in turn, a beat apart."""
    for i, combo in enumerate(key_combo(text)):
        if i:
            time.sleep(_gauss(0.2, 0.07, 0.08, 0.45))
        _chord(combo)


def key_combo(text: str) -> list[str]:
    """`ctrl+l`, `Page_Down`, `shift+Tab` → xdotool's names, one per press."""
    combos = []
    for combo in str(text or "").split():
        parts = []
        for part in combo.split("+"):
            name = KEYS.get(part.lower(), part)
            if not KEY_OK.match(name):
                raise Refused(f"`{part}` is not a key name. Use names like Return, "
                              "Tab, Escape, Page_Down, ctrl+l, ctrl+t, alt+Left.")
            parts.append(name)
        if parts:
            combos.append("+".join(parts))
    if not combos or len(combos) > 20:
        raise Refused("`text` must name one to twenty keys, for example ctrl+l or Return.")
    return combos


def _held(args: dict) -> list[str]:
    """Modifier keys to hold during a click (`text`: "ctrl", "shift")."""
    raw = str(args.get("text") or "").strip()
    return key_combo(raw)[0].split("+") if raw else []


def act(args: dict) -> tuple[str, bool]:
    """Do one action. (what was done in words, whether to settle first)."""
    action = str(args.get("action") or "")
    if action not in ACTIONS:
        raise Refused("`action` must be one of: " + ", ".join(ACTIONS) + ".")
    if action == "screenshot":
        return "The screen now.", False
    target = " ".join(str(args.get("target") or "").split())
    if action in CLICKS and len(target) < 3:
        # Before anything is touched: a click the guard cannot read is no click.
        raise Refused("A click needs `target`: what you are clicking, in words, "
                      "as its label reads on the screen (for example \"the Add "
                      "to cart button\").")
    size = _screen()
    scale = _scale(size)
    if action in CLICKS:
        x, y = aim(*_point(args.get("coordinate"), scale, size), size)
        button, repeat = CLICKS[action]
        held = _held(args)
        _glide(x, y, size)
        time.sleep(_gauss(0.14, 0.06, 0.04, 0.4))   # eyes on the target, then press
        try:
            _hold(held)
            _press(button, repeat)
        finally:
            _let_go(held)
        return f"Clicked {target[:120]}.", True
    if action == "mouse_move":
        x, y = _point(args.get("coordinate"), scale, size)
        _glide(x, y, size)
        return "Moved the pointer.", True
    if action == "left_click_drag":
        sx, sy = _point(args.get("start_coordinate"), scale, size, "start_coordinate")
        x, y = _point(args.get("coordinate"), scale, size)
        _glide(sx, sy, size)
        _rest(0.08, 0.2)
        _x("mousedown", "1")
        try:
            _rest(0.1, 0.22)
            _glide(x, y, size, slow=1.6)    # a drag is a careful move
            _rest(0.08, 0.2)
        finally:
            _x("mouseup", "1")
        return "Dragged.", True
    if action == "type":
        text = str(args.get("text") or "")
        if not text:
            raise Refused("`text` is what to type.")
        if len(text) > MAX_TYPE:
            raise Refused(f"Type at most {MAX_TYPE} characters in one call: it is "
                          "typed key by key, as a person types.")
        type_text(text)
        return f"Typed {len(text)} characters.", True
    if action == "key":
        press_keys(args.get("text"))
        return "Pressed " + str(args.get("text"))[:60] + ".", True
    if action == "scroll":
        direction = str(args.get("scroll_direction") or "down").lower()
        if direction not in SCROLL_BUTTON:
            raise Refused("`scroll_direction` must be up, down, left or right.")
        try:
            amount = max(1, min(int(args.get("scroll_amount") or 3), 30))
        except (TypeError, ValueError) as exc:
            raise Refused("`scroll_amount` is a number of wheel clicks.") from exc
        if args.get("coordinate") is not None:
            _glide(*_point(args.get("coordinate"), scale, size), size)
            _rest(0.05, 0.15)
        notch = str(SCROLL_BUTTON[direction])
        burst = _rng.randint(3, 5)
        argv: list[str] = []
        for i in range(amount):
            if i:
                # A finger rolls a few notches quickly, lifts, and rolls again.
                argv += _sleep_arg(_between(0.18, 0.35) if i % burst == 0
                                   else _between(0.03, 0.09))
            argv += ["click", notch]
        _x(*argv, timeout=30)
        return f"Scrolled {direction}.", True
    if action == "wait":
        try:
            seconds = max(0.2, min(float(args.get("duration") or 2), MAX_WAIT_S))
        except (TypeError, ValueError) as exc:
            raise Refused("`duration` is a number of seconds.") from exc
        time.sleep(seconds)
        return f"Waited {seconds:g} seconds.", False
    return "", False   # zoom: answered by the caller


def zoom(args: dict) -> bytes:
    """A part of the screen, enlarged, for small print."""
    from PIL import Image
    region = args.get("region")
    if (not isinstance(region, (list, tuple)) or len(region) != 4
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                       for v in region)):
        raise Refused("`region` must be [x0, y0, x1, y1] in the picture's pixels.")
    shot = _grab()
    scale = _scale(shot.size)
    x0, y0, x1, y1 = (round(v * scale) for v in region)
    x0, x1 = sorted((max(0, x0), min(shot.size[0], x1)))
    y0, y1 = sorted((max(0, y0), min(shot.size[1], y1)))
    if x1 - x0 < 8 or y1 - y0 < 8:
        raise Refused("That region is too small to enlarge.")
    part = shot.crop((x0, y0, x1, y1))
    grow = min(4.0, MAX_EDGE / float(max(part.size)))
    if grow > 1.05:
        part = part.resize((round(part.size[0] * grow), round(part.size[1] * grow)),
                           Image.LANCZOS)
    return _jpeg(part, 85)


def open_url(args: dict) -> str:
    """A new tab and the address typed into it, as a person does it: ctrl+t,
    the address key by key, Return. Chrome is never handed an address any
    other way."""
    url = str(args.get("url") or "").strip()
    if not re.match(r"^https?://[^\s\"'<>]{3,2000}$", url, re.I):
        raise Refused("`url` must be a whole http:// or https:// address.")
    if len(url) > MAX_TYPE:
        raise Refused(f"That address is longer than {MAX_TYPE} characters, more than a "
                      "person would type. Open the site's own page and get there by "
                      "clicking or with its search.")
    press_keys("ctrl+t")
    _rest(0.35, 0.8)                        # the new tab, its address bar ready
    type_text(url)
    _rest(0.15, 0.4)
    press_keys("Return")
    time.sleep(2.5)
    return (f"Pressed ctrl+t, typed {url[:200]} and pressed Return. If the picture "
            "shows the address typed anywhere but a new tab's address bar, Chrome "
            "did not have the keyboard: click on Chrome, then try again.")


def _tool(*argv: str, given: bytes | None = None) -> str:
    """One of the screen's small programs (xclip, xprop): what it printed.
    `given` goes to its stdin; xclip then stays behind holding the clipboard,
    so its output is not waited for."""
    try:
        if given is not None:
            subprocess.run(argv, env=_env(), input=given, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10, check=True)
            return ""
        done = subprocess.run(argv, env=_env(), capture_output=True, timeout=10,
                              check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Refused(f"The address could not be read ({exc}).") from exc
    return done.stdout.decode(errors="replace")


# What Chrome puts on the clipboard beside a copy a page made. The address
# bar's own copy has neither.
PAGE_COPY = ("chromium/x-source-url", "chromium/x-internal-source-rfh-token")
# The address bar's row on a maximised browser window, in screen pixels: under
# the tabs, above the page and above any dialog a page can open.
BAR_ROW = (46, 78)
BAR_MOVED = 0.008      # the share of the row that changes when text is selected
BAR_SAME = 0.004       # and the most that may differ when it is selected again


def _bar():
    """The address bar's row of the screen, only while a whole browser window
    is in front. A popup, a picture-in-picture window and a fullscreen page
    put a page's own drawing where the address bar would be."""
    from PIL import ImageOps
    shot = _grab()
    front = _x("getactivewindow", timeout=5).strip()
    kind = _tool("xprop", "-id", front, "WM_WINDOW_ROLE", "_NET_WM_STATE")
    stack = re.findall(r"0x[0-9a-f]+", _tool("xprop", "-root", "_NET_CLIENT_LIST_STACKING"))
    if ('= "browser"' not in kind or "FULLSCREEN" in kind
            or not stack or str(int(stack[-1], 16)) != front):
        raise Refused("The page in front is in a popup or fullscreen, where the address "
                      "Chrome shows cannot be trusted. Open the site's own sign-in page "
                      "in an ordinary tab and try again.")
    return ImageOps.grayscale(shot.crop((110, BAR_ROW[0], shot.size[0] * 6 // 10, BAR_ROW[1])))


def _changed(a, b) -> float:
    """The share of two pictures' pixels that differ clearly."""
    if a.size != b.size:
        return 1.0
    x, y = a.tobytes(), b.tobytes()
    return sum(abs(p - q) > 24 for p, q in zip(x, y)) / max(1, len(x))


def current_host() -> tuple[str, str]:
    """(scheme, host) of the page in front, read the way a person reads it
    off the address bar: ctrl+l, ctrl+c, Escape.

    The page has the keyboard first, so it can swallow ctrl+l and answer the
    copy itself, or open a prompt() whose text is an address: either way the
    clipboard would hold whatever the page chose. So the copy counts only
    when the keyboard is proved to be in Chrome's address bar, whose row no
    page can draw in: End and then ctrl+a must take the selection away and
    bring it back there. The clipboard starts with a word of ours, so an old
    copy is not taken for this one, and a copy Chrome marks as a page's is
    refused."""
    def press(keys: str) -> None:
        press_keys(keys)
        time.sleep(_gauss(0.25, 0.06, 0.15, 0.45))

    ours = f"bruh-browser-{_rng.getrandbits(64):x}"
    _tool("xclip", "-i", "-selection", "clipboard", given=ours.encode())
    try:
        press("ctrl+l")
        press("End")                # the whole address, scheme and all
        press("ctrl+a")
        press("ctrl+c")
        text = _tool("xclip", "-o", "-selection", "clipboard").strip()
        kinds = _tool("xclip", "-o", "-selection", "clipboard", "-t", "TARGETS").split()
        chosen = _bar()
        press("End")
        plain = _bar()
        press("ctrl+a")
        again = _bar()
    finally:
        press_keys("Escape")
    if (text == ours or any(kind in PAGE_COPY for kind in kinds)
            or _changed(chosen, plain) < BAR_MOVED or _changed(chosen, again) > BAR_SAME):
        raise Refused("The address bar could not be read: the page may be holding the "
                      "keyboard or showing a dialog, so nothing was typed. Close any "
                      "dialog and try again; if it happens again, stop with kind "
                      "sign_in.")
    return vault.host_of_url(text[:4000])


def _saved(read):
    """What the saved sign-ins answer. A file that cannot be read is said as
    that, never as none saved."""
    try:
        return read(vault.Vault())
    except vault.Unreadable as exc:
        raise Refused(f"{exc} When a site asks you to sign in, stop with kind sign_in "
                      "and say this in the question.") from None


def saved_sign_ins(_args: dict) -> str:
    rows = _saved(lambda saved: saved.public())
    if not rows:
        return ("No sign-ins are saved. When a site asks you to sign in, stop with kind "
                "sign_in.")
    lines = [f"- id {r['id']}: {r['site']}" + (f" ({r['label']})" if r["label"] else "")
             + f", username {r['username']}" for r in rows]
    return ("Saved sign-ins (the passwords are never shown; `sign_in` types them):\n"
            + "\n".join(lines))


def sign_in(args: dict) -> str:
    """Click a sign-in field and type the saved username or password into it,
    only on the sign-in's own site over https."""
    field = str(args.get("field") or "")
    if field not in vault.FIELDS:
        raise Refused("`field` is username or password.")
    entry = str(args.get("sign_in") or "").strip()
    target = " ".join(str(args.get("target") or "").split())
    if len(target) < 3:
        raise Refused("`target` is the field you are typing into, as it reads on the "
                      "screen (for example \"the Password box\").")
    size = _screen()
    _point(args.get("coordinate"), _scale(size), size)        # checked before any key
    scheme, host = current_host()
    if not host:
        raise Refused("The address of the page in front could not be read. Take a "
                      "screenshot, click the page, and try again.")
    if scheme != "https":
        raise Refused(f"The page in front ({host}) is not https. A saved sign-in is "
                      "typed only on a secure page of its own site.")
    rows = _saved(lambda saved: saved.for_host(host))
    row = next((r for r in rows if r["id"] == entry), None)
    if row is None:
        if not rows:
            raise Refused(f"No saved sign-in is for {host}. If this is the site you "
                          "meant, stop with kind sign_in; never type a password yourself.")
        raise Refused(f"Sign-in {entry or '(none)'} is not for {host}. For this site: "
                      + ", ".join(f"id {r['id']} ({r.get('username', '')})" for r in rows))
    value = str(row.get(field) or "")
    if not value:
        raise Refused(f"That sign-in has no {field} saved.")
    act({"action": "left_click", "coordinate": args.get("coordinate"), "target": target})
    time.sleep(_gauss(0.35, 0.12, 0.15, 0.8))
    type_text(value)
    return f"Typed the saved {field} for {row['site']} into {target[:80]}."


TOOLS = [
    {"name": "computer",
     "description": (
         "See and use the BRUH Browser screen the way a person does: a picture of "
         "the whole screen (Chrome with its tabs and address bar), the mouse and "
         "the keyboard. Every action answers with a fresh picture of the screen. "
         "Coordinates are [x, y] in that picture's pixels, from its top left. "
         "Actions: screenshot; left_click, right_click, middle_click, double_click, "
         "triple_click (coordinate, and target: what you are clicking, in words; "
         "text may name a key to hold, like ctrl or shift); mouse_move (coordinate; "
         "to hover); left_click_drag (start_coordinate, coordinate); type (text; "
         "into whatever has the keyboard, so click the field first); key (text: "
         "Return, Tab, Escape, Page_Down, ctrl+l for the address bar, ctrl+t new "
         "tab, ctrl+w close tab, ctrl+Tab next tab, alt+Left back, ctrl+a, F5; "
         "several separated by spaces are pressed in turn); scroll (coordinate, "
         "scroll_direction up/down/left/right, scroll_amount in wheel clicks, 3 to "
         "10 is usual); wait (duration in seconds, for a page still loading); zoom "
         "(region [x0, y0, x1, y1]: that part enlarged, for small print)."),
     "inputSchema": {
         "type": "object", "required": ["action"],
         "properties": {
             "action": {"type": "string", "enum": list(ACTIONS)},
             "coordinate": {"type": "array", "items": {"type": "number"},
                            "minItems": 2, "maxItems": 2},
             "start_coordinate": {"type": "array", "items": {"type": "number"},
                                  "minItems": 2, "maxItems": 2},
             "target": {"type": "string", "description": (
                 "For a click: what you are clicking, as its label reads on the "
                 "screen, for example \"the Add to cart button\" or \"the search box\".")},
             "text": {"type": "string"},
             "scroll_direction": {"type": "string",
                                  "enum": ["up", "down", "left", "right"]},
             "scroll_amount": {"type": "integer"},
             "duration": {"type": "number"},
             "region": {"type": "array", "items": {"type": "number"},
                        "minItems": 4, "maxItems": 4},
         }}},
    {"name": "saved_sign_ins",
     "description": ("The household's saved sign-ins: each one's id, site and "
                     "username. Never their passwords; `sign_in` types those."),
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "sign_in",
     "description": (
         "Click a field of a sign-in form and type a saved username or password "
         "into it, the way a person types. It first reads the address bar and "
         "refuses unless the page is https on the sign-in's own site. It never "
         "tells you the password. coordinate: the field, in the latest picture; "
         "target: the field as it reads (\"the Email box\"); sign_in: the id from "
         "saved_sign_ins; field: username or password. Afterwards, click the "
         "page's own Sign in button yourself."),
     "inputSchema": {
         "type": "object", "required": ["sign_in", "field", "coordinate", "target"],
         "properties": {
             "sign_in": {"type": "string"},
             "field": {"type": "string", "enum": list(vault.FIELDS)},
             "coordinate": {"type": "array", "items": {"type": "number"},
                            "minItems": 2, "maxItems": 2},
             "target": {"type": "string"}}}},
    {"name": "open_url",
     "description": ("Open a web address in a new tab of the BRUH Browser Chrome the "
                     "way a person does (ctrl+t, the address typed, Return), then "
                     "show the screen. Use it to start on a site; after that, use "
                     "the page like a person."),
     "inputSchema": {"type": "object", "required": ["url"],
                     "properties": {"url": {"type": "string"}}}},
]


def _image(data: bytes) -> dict:
    return {"type": "image", "data": base64.b64encode(data).decode(),
            "mimeType": "image/jpeg"}


def call(name: str, args: dict) -> list[dict]:
    """One tool call → MCP content blocks. Raises Refused with words."""
    args = args if isinstance(args, dict) else {}
    if name == "computer":
        if args.get("action") == "zoom":
            return [{"type": "text", "text": "That part of the screen, enlarged."},
                    _image(zoom(args))]
        said, settle = act(args)
        if settle:
            idle(SETTLE_S)
        shot, scale = capture()
        note = "" if scale == 1.0 else " (Coordinates are in this picture's pixels.)"
        return [{"type": "text", "text": said + note}, _image(shot)]
    if name == "saved_sign_ins":
        return [{"type": "text", "text": saved_sign_ins(args)}]
    if name == "sign_in":
        said = sign_in(args)
        idle(SETTLE_S)
        return [{"type": "text", "text": said}, _image(capture()[0])]
    if name == "open_url":
        said = open_url(args)
        return [{"type": "text", "text": said}, _image(capture()[0])]
    raise Refused(f"There is no tool called {name}.")


def answer(request: dict) -> dict | None:
    """One JSON-RPC request → its response (None for a notification)."""
    method = request.get("method")
    rid = request.get("id")
    if rid is None:
        return None
    if method == "initialize":
        asked = (request.get("params") or {}).get("protocolVersion") or "2024-11-05"
        result = {"protocolVersion": asked, "capabilities": {"tools": {}},
                  "serverInfo": {"name": SERVER, "version": "1"}}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = request.get("params") or {}
        try:
            result = {"content": call(str(params.get("name") or ""),
                                      params.get("arguments") or {})}
        except Refused as exc:
            result = {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        except Exception as exc:  # noqa: BLE001 — a tool error, never a dead server
            result = {"content": [{"type": "text", "text": (
                f"The screen tool failed ({type(exc).__name__}: {exc}).")[:400]}],
                "isError": True}
    elif method == "ping":
        result = {}
    else:
        return {"jsonrpc": "2.0", "id": rid,
                "error": {"code": -32601, "message": f"Unknown method {method}"}}
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def main() -> int:
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            request = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(request, dict):
            continue
        reply = answer(request)
        if reply is not None:
            sys.stdout.write(json.dumps(reply, separators=(",", ":")) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
