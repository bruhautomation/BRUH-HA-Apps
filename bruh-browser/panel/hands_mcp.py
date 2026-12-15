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
nothing is handed to Chrome another way: no command line, no clipboard read,
no JavaScript in the page, no DevTools protocol (remote debugging stays off),
no shell, no files. And the events have a person's timing: the pointer
travels a curved, eased path whose time grows with the distance (sometimes a
little past the target and back), rests before it presses, holds a button
or a key for tens of milliseconds, types one key at a time at a typist's
uneven pace, and turns the wheel a notch at a time. Looking (the screenshot,
`zoom`, where the pointer is, how big the screen is) only reads the screen.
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


def _rest(lo: float, hi: float) -> None:
    time.sleep(_between(lo, hi))


def _sleep_arg(seconds: float) -> list[str]:
    """xdotool's own `sleep`, so a chained sequence keeps its timing."""
    return ["sleep", f"{max(0.0, seconds):.3f}"]


def hand_path(start: tuple[int, int], end: tuple[int, int],
         size: tuple[int, int] | None = None) -> list[tuple[int, int, float]]:
    """The points a hand moves the pointer through, each with the pause
    after it: a bowed curve, slow at both ends and quick in the middle,
    taking longer the further it goes (Fitts), with a pixel of tremor on
    the way and, on a long move now and then, a little past the target and
    back. The last point is exactly `end`."""
    (sx, sy), (ex, ey) = start, end
    dx, dy = ex - sx, ey - sy
    dist = math.hypot(dx, dy)
    if dist < 1:
        return [(ex, ey, 0.0)]
    duration = (0.12 + 0.085 * math.log2(1 + dist / 10.0)) * _between(0.85, 1.2)
    steps = max(6, min(90, round(duration / 0.011)))
    nx, ny = -dy / dist, dx / dist              # across the line of travel
    bow = max(-90.0, min(90.0, dist * _between(-0.16, 0.16)))
    c1 = (sx + dx * _between(0.2, 0.4) + nx * bow,
          sy + dy * _between(0.2, 0.4) + ny * bow)
    c2 = (sx + dx * _between(0.6, 0.85) + nx * bow * _between(0.3, 1.0),
          sy + dy * _between(0.6, 0.85) + ny * bow * _between(0.3, 1.0))
    over = dist > 220 and _rng.random() < 0.3
    goal = ((ex + dx / dist * _between(3, 9), ey + dy / dist * _between(3, 9))
            if over else (ex, ey))
    width, height = size or (10 ** 6, 10 ** 6)
    points: list[tuple[int, int, float]] = []
    for i in range(1, steps + 1):
        t = 0.5 - 0.5 * math.cos(math.pi * i / steps)   # ease in and out
        u = 1 - t
        x = u ** 3 * sx + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t ** 3 * goal[0]
        y = u ** 3 * sy + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t ** 3 * goal[1]
        if i < steps:
            x += _between(-0.7, 0.7)
            y += _between(-0.7, 0.7)
        px = min(max(round(x), 0), width - 1)
        py = min(max(round(y), 0), height - 1)
        if points and points[-1][:2] == (px, py):
            continue
        points.append((px, py, duration / steps * _between(0.8, 1.25)))
    if over and points:
        last = points[-1][:2]
        points[-1] = (*last, _between(0.04, 0.12))      # a beat, then back
        back = _rng.randint(3, 6)
        for i in range(1, back + 1):
            px = round(last[0] + (ex - last[0]) * i / back)
            py = round(last[1] + (ey - last[1]) * i / back)
            points.append((px, py, _between(0.012, 0.022)))
    if not points or points[-1][:2] != (ex, ey):
        points.append((ex, ey, 0.0))
    return points


def _glide(x: int, y: int, size: tuple[int, int] | None = None,
           slow: float = 1.0) -> None:
    """Move the pointer there the way a hand does (`hand_path`), in one xdotool
    run so its timing holds: pages show menus and tooltips on the way in."""
    start = _pointer() or (x, y)
    argv: list[str] = []
    for px, py, pause in hand_path(start, (x, y), size):
        argv += ["mousemove", str(px), str(py)]
        if pause:
            argv += _sleep_arg(pause * slow)
    _x(*argv, timeout=15)


def _press(button: int, repeat: int = 1) -> None:
    """A button pressed and let go as a finger does: held for tens of
    milliseconds, and a double click as two presses a beat apart."""
    argv: list[str] = []
    for i in range(repeat):
        if i:
            argv += _sleep_arg(_between(0.07, 0.14))
        argv += ["mousedown", str(button), *_sleep_arg(_between(0.05, 0.12)),
                 "mouseup", str(button)]
    _x(*argv)


def _chord(combo: str) -> None:
    """One key or chord as fingers press it: modifiers down first, a beat
    apart, the key held briefly, then everything let go in reverse."""
    parts = combo.split("+")
    argv: list[str] = []
    for part in parts:
        if argv:
            argv += _sleep_arg(_between(0.025, 0.07))
        argv += ["keydown", part]
    argv += _sleep_arg(_between(0.05, 0.11))
    for part in reversed(parts):
        argv += ["keyup", part, *_sleep_arg(_between(0.015, 0.04))]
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


def type_text(text: str) -> None:
    """Typed one key at a time at a person's uneven pace: each key held a
    little, a longer gap after a space or a line, and now and then a pause
    as if reading ahead. Never pasted, whatever the length."""
    for ch in text:
        hold_ms = round(_between(35, 95))
        base = shifted(ch)
        if base:
            # Shift goes down first and comes up last, as a finger does,
            # never in the same instant as the key.
            _x("keydown", "shift", *_sleep_arg(_between(0.03, 0.08)),
               "keydown", base, *_sleep_arg(hold_ms / 1000.0),
               "keyup", base, *_sleep_arg(_between(0.01, 0.05)),
               "keyup", "shift", timeout=10)
        else:
            # xdotool holds a key for half its --delay, then waits the other half.
            _x("type", "--delay", str(hold_ms * 2), "--", ch, timeout=10)
        gap = _between(0.03, 0.14)
        if ch in " \n\t":
            gap += _between(0.03, 0.12)
        elif ch in ".,;:!?@/":
            gap += _between(0.01, 0.08)
        if _rng.random() < 0.04:
            gap += _between(0.2, 0.55)
        time.sleep(gap)


def press_keys(text) -> None:
    """Keys and chords (`key_combo`) pressed in turn, a beat apart."""
    for i, combo in enumerate(key_combo(text)):
        if i:
            _rest(0.12, 0.3)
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
        x, y = _point(args.get("coordinate"), scale, size)
        button, repeat = CLICKS[action]
        held = _held(args)
        _glide(x, y, size)
        _rest(0.06, 0.22)                   # eyes on the target, then press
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
            time.sleep(SETTLE_S)
        shot, scale = capture()
        note = "" if scale == 1.0 else " (Coordinates are in this picture's pixels.)"
        return [{"type": "text", "text": said + note}, _image(shot)]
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
