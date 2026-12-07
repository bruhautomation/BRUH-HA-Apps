"""The looks: the built-in ones, and the ones a person (or brAIn) made.

Built-in looks are written here and never stored, so an update can improve
them; a person who wants one different presses Edit, and saving makes it
their own copy. A person's looks live in /data/looks.json.

The built-in set leans quiet on purpose. Twinkly's own effects are fast and
loud; these are the looks a tree in a living room is left on for a month.
"""
from __future__ import annotations

import os
import re
import time
import uuid

import effects
from store import read_json, write_json

WARM = "#FFA055"       # about 2700 K: an incandescent string
CANDLE = "#FF9227"     # about 2200 K
SOFT = "#FFB16E"       # about 3000 K
COOL = "#FFE4CE"       # about 5000 K
ICE = "#CFE6FF"

CLASSIC = ["#E5262B", "#1FA84F", "#2457D6", "#FF9F1C", "#F2C200"]
VINTAGE = ["#D8342C", "#2E8B57", "#3A5FCD", "#FF8C1A", "#E0609A"]

CATEGORIES = [
    ("whites", "Whites"),
    ("classic", "Classic colors"),
    ("gentle", "Gentle motion"),
    ("special", "Something different"),
]

PRESETS = [
    # -- whites --
    {"id": "warm-white", "name": "Warm White", "category": "whites",
     "blurb": "The classic incandescent glow, perfectly still.",
     "style": "steady", "colors": [WARM]},
    {"id": "candle-white", "name": "Candle White", "category": "whites",
     "blurb": "Deeper and more golden, like candlelight.",
     "style": "steady", "colors": [CANDLE]},
    {"id": "soft-white", "name": "Soft White", "category": "whites",
     "blurb": "A little brighter and cleaner than warm white.",
     "style": "steady", "colors": [SOFT]},
    {"id": "cool-white", "name": "Cool White", "category": "whites",
     "blurb": "Crisp, modern white with a hint of warmth left in.",
     "style": "steady", "colors": [COOL]},
    {"id": "warm-twinkle", "name": "Twinkling Warm White", "category": "whites",
     "blurb": "Warm white where a few bulbs slowly dim and return.",
     "style": "twinkle", "colors": [WARM], "speed": 2, "strength": 45, "density": 30},
    {"id": "warm-sparkle", "name": "Warm White Sparkle", "category": "whites",
     "blurb": "Warm white with the odd soft glint, like frost catching light.",
     "style": "sparkle", "colors": [WARM], "accent": "#FFF6EC",
     "speed": 3, "strength": 45, "density": 22},
    # -- classic colours --
    {"id": "classic-multi", "name": "Classic Multicolor", "category": "classic",
     "blurb": "Red, green, blue, orange and gold, in order like old C9 bulbs.",
     "style": "steady", "colors": CLASSIC, "arrange": "sequence"},
    {"id": "vintage-multi", "name": "Vintage Multicolor", "category": "classic",
     "blurb": "Softer, mixed vintage colors with a touch of pink.",
     "style": "steady", "colors": VINTAGE, "arrange": "mixed", "brightness": 90},
    {"id": "classic-twinkle", "name": "Classic Twinkle", "category": "classic",
     "blurb": "Classic multicolor where bulbs gently fade in their own time.",
     "style": "twinkle", "colors": CLASSIC, "arrange": "sequence",
     "speed": 2, "strength": 40, "density": 35},
    {"id": "red-green", "name": "Red & Green", "category": "classic",
     "blurb": "Two traditional colors, alternating.",
     "style": "steady", "colors": ["#E5262B", "#1FA84F"], "arrange": "sequence"},
    {"id": "candy-cane", "name": "Candy Cane", "category": "classic",
     "blurb": "Red and warm white with a slow, gentle twinkle.",
     "style": "twinkle", "colors": ["#E5262B", SOFT], "arrange": "sequence",
     "speed": 2, "strength": 35, "density": 30},
    # -- gentle motion --
    {"id": "candlelight", "name": "Candlelight", "category": "gentle",
     "blurb": "A warm, uneven flicker, as if each bulb were a small flame.",
     "style": "candle", "colors": [CANDLE, WARM], "arrange": "mixed",
     "speed": 3, "strength": 35},
    {"id": "slow-breath", "name": "Slow Breath", "category": "gentle",
     "blurb": "Warm white that swells and settles, about every twenty seconds.",
     "style": "breathe", "colors": [WARM], "speed": 1, "strength": 30},
    {"id": "color-drift", "name": "Slow Color Drift", "category": "gentle",
     "blurb": "Classic colors, each bulb melting slowly into the next color.",
     "style": "drift", "colors": CLASSIC, "arrange": "mixed",
     "speed": 2, "strength": 70},
    {"id": "gilded", "name": "Gilded Sparkle", "category": "gentle",
     "blurb": "Deep gold with slow glints of warm white.",
     "style": "sparkle", "colors": ["#FF8A1F"], "accent": "#FFE9CC",
     "speed": 3, "strength": 55, "density": 28},
    {"id": "winter-frost", "name": "Winter Frost", "category": "gentle",
     "blurb": "Icy blues and white, twinkling very slowly.",
     "style": "twinkle", "colors": [ICE, "#FFFFFF", "#8FBFFF"], "arrange": "mixed",
     "speed": 2, "strength": 40, "density": 35},
    # -- something different --
    {"id": "snowfall", "name": "Gentle Snowfall", "category": "special",
     "blurb": "Soft white flakes drifting down a warm white tree.",
     "style": "snowfall", "colors": [WARM], "accent": "#F2F7FF",
     "speed": 3, "strength": 40, "density": 30},
    {"id": "starlight", "name": "Midnight Starlight", "category": "special",
     "blurb": "Deep blue with bright stars appearing here and there.",
     "style": "sparkle", "colors": ["#22408F"], "accent": "#FFFFFF",
     "speed": 3, "strength": 70, "density": 30, "brightness": 85},
    {"id": "northern-lights", "name": "Northern Lights", "category": "special",
     "blurb": "Teal, green and violet rolling slowly up the tree.",
     "style": "glow", "colors": ["#16C79A", "#1E90FF", "#7B2FF7", "#13A10E"],
     "speed": 2, "strength": 35},
    {"id": "ember-glow", "name": "Ember Glow", "category": "special",
     "blurb": "Gold and amber bands rising like warmth from a fire.",
     "style": "glow", "colors": [WARM, "#FF7A1A", CANDLE], "speed": 2, "strength": 40},
]

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
MAX_LOOKS = 200
NAME_MAX = 40


def _with_defaults(entry: dict) -> dict:
    look = effects.normalize(entry)
    out = {k: entry[k] for k in ("id", "name", "category", "blurb") if k in entry}
    out.update(look)
    return out


def describe(look: dict) -> str:
    """One plain line for a look nobody wrote a description for."""
    style = effects.STYLES[look["style"]]["label"].lower()
    n = len(look["colors"])
    colours = "one color" if n == 1 else f"{n} colors"
    if look["style"] == "steady":
        return f"Steady, {colours}."
    speed = look["speed"]
    pace = "very slow" if speed <= 2 else "slow" if speed <= 4 else "medium" if speed <= 7 else "lively"
    return f"{style.capitalize()}, {colours}, {pace}."


class Looks:
    def __init__(self, path: str):
        self.path = path
        self._mine = read_json(path, [])
        self._presets = [{**_with_defaults(p), "preset": True} for p in PRESETS]

    # -- reading --

    def all(self) -> list[dict]:
        return [*self._presets, *[{**m, "preset": False} for m in self._mine]]

    def get(self, ref: str) -> dict | None:
        """A look by id, or by name (any case; part of a name if only one matches)."""
        ref = str(ref or "").strip()
        if not ref:
            return None
        looks = self.all()
        for look in looks:
            if look["id"] == ref:
                return look
        low = ref.lower()
        exact = [lk for lk in looks if lk["name"].lower() == low]
        if exact:
            # A person's own look wins over a built-in one of the same name.
            return sorted(exact, key=lambda lk: lk.get("preset", False))[0]
        part = [lk for lk in looks if low in lk["name"].lower()]
        return part[0] if len(part) == 1 else None

    def candidates(self, ref: str) -> list[str]:
        low = str(ref or "").strip().lower()
        return [lk["name"] for lk in self.all() if low and low in lk["name"].lower()][:8]

    # -- writing --

    def save(self, data: dict) -> dict:
        """Create or update one of a person's looks. Built-in ones are copied."""
        name = " ".join(str(data.get("name") or "").split())[:NAME_MAX]
        if not name:
            raise ValueError("Give the look a name.")
        settings = effects.normalize(data)
        look_id = str(data.get("id") or "").strip()
        existing = next((m for m in self._mine if m["id"] == look_id), None)
        if existing is None:
            if len(self._mine) >= MAX_LOOKS:
                raise ValueError(f"There are already {MAX_LOOKS} saved looks; delete one first.")
            look_id = _new_id(name, {lk["id"] for lk in self.all()})
            entry = {"id": look_id, "created": int(time.time())}
            self._mine.append(entry)
        else:
            entry = existing
        entry.update(settings)
        entry["name"] = name
        entry["category"] = "mine"
        blurb = " ".join(str(data.get("blurb") or "").split())[:140]
        entry["blurb"] = blurb or describe(settings)
        entry["updated"] = int(time.time())
        write_json(self.path, self._mine)
        return {**entry, "preset": False}

    def delete(self, look_id: str) -> dict:
        found = next((m for m in self._mine if m["id"] == look_id), None)
        if found is None:
            if any(p["id"] == look_id for p in self._presets):
                raise ValueError("Built-in looks cannot be deleted.")
            raise ValueError("There is no such look.")
        self._mine.remove(found)
        write_json(self.path, self._mine)
        return found


def _new_id(name: str, taken: set[str]) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "look"
    candidate = f"my-{slug}"
    while candidate in taken or not ID_RE.match(candidate):
        candidate = f"my-{slug}-{uuid.uuid4().hex[:4]}"
    return candidate


def default_path() -> str:
    return os.path.join(os.environ.get("TWINKLY_DATA", "/data"), "looks.json")
