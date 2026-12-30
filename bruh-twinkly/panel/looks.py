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

import captions
import compose
import effects
import old_lines
from store import read_json, write_json

WARM = "#FFA055"       # about 2700 K: an incandescent string
CANDLE = "#FF9227"     # about 2200 K
SOFT = "#FFB16E"       # about 3000 K
COOL = "#FFE4CE"       # about 5000 K
ICE = "#CFE6FF"

CLASSIC = ["#E5262B", "#1FA84F", "#2457D6", "#FF9F1C", "#F2C200"]
VINTAGE = ["#D8342C", "#2E8B57", "#3A5FCD", "#FF8C1A", "#E0609A"]
# Painted-glass C9s of the fifties: every color a little faded and warm.
OLD_GLASS = ["#C8452E", "#3F7A4A", "#3C5A9A", "#D9822B", "#D9B13A"]
GOLD = "#E0A526"
TRUE_RED = "#C41E3A"
EVERGREEN = "#1F7A3A"

CATEGORIES = [
    ("whites", "Whites"),
    ("classic", "Classic colors"),
    ("vintage", "Vintage"),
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
    {"id": "vintage-multi", "name": "Vintage Multicolor", "category": "vintage",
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
    # -- whites, more --
    {"id": "quiet-twinkle", "name": "Quiet Twinkle", "category": "whites",
     "blurb": "Soft white where a few bulbs dim so slowly you barely notice.",
     "style": "twinkle", "colors": [SOFT], "speed": 1, "strength": 30, "density": 22},
    {"id": "champagne", "name": "Champagne", "category": "whites",
     "blurb": "Pale gold with tiny bubbles of light rising here and there.",
     "style": "sparkle", "colors": ["#F5D9A8"], "accent": "#FFF8EE",
     "speed": 2, "strength": 40, "density": 20},
    {"id": "moonlit-white", "name": "Moonlit White", "category": "whites",
     "blurb": "A cool, silvery white, still and calm.",
     "style": "steady", "colors": ["#E9EEFF"], "brightness": 85},
    {"id": "golden-hour", "name": "Golden Hour", "category": "whites",
     "blurb": "Warm whites and soft gold, each bulb drifting slowly between them.",
     "style": "drift", "colors": [WARM, CANDLE, "#FFC46B"], "arrange": "mixed",
     "speed": 1, "strength": 50},
    # -- classic colours, more --
    {"id": "red-gold", "name": "Red & Gold", "category": "classic",
     "blurb": "Deep red and warm gold, alternating: a formal, elegant tree.",
     "style": "steady", "colors": [TRUE_RED, GOLD], "arrange": "sequence"},
    {"id": "evergreen-gold", "name": "Evergreen & Gold", "category": "classic",
     "blurb": "Forest green and gold with a slow twinkle.",
     "style": "twinkle", "colors": [EVERGREEN, GOLD], "arrange": "sequence",
     "speed": 2, "strength": 35, "density": 28},
    {"id": "holly-berry", "name": "Holly Berry", "category": "classic",
     "blurb": "Mostly holly green, with red berries scattered through it.",
     "style": "steady", "colors": [EVERGREEN, EVERGREEN, EVERGREEN, TRUE_RED],
     "arrange": "mixed"},
    {"id": "classic-bands", "name": "Classic Bands", "category": "classic",
     "blurb": "Classic colors in wide stripes around the tree.",
     "style": "steady", "colors": CLASSIC, "arrange": "bands"},
    {"id": "peppermint", "name": "Peppermint", "category": "classic",
     "blurb": "Red and white, each bulb melting slowly from one to the other.",
     "style": "drift", "colors": ["#E5262B", COOL], "arrange": "mixed",
     "speed": 1, "strength": 60},
    # -- vintage --
    {"id": "vintage-c9", "name": "Vintage C9", "category": "vintage",
     "blurb": "Big painted-glass bulbs of the fifties, faded and warm, in order.",
     "style": "steady", "colors": OLD_GLASS, "arrange": "sequence", "brightness": 85},
    {"id": "vintage-twinkle", "name": "Vintage Twinkle", "category": "vintage",
     "blurb": "Old-fashioned mixed colors, gently fading in their own time.",
     "style": "twinkle", "colors": VINTAGE, "arrange": "mixed",
     "speed": 2, "strength": 35, "density": 30, "brightness": 90},
    {"id": "bubble-lights", "name": "Bubble Lights", "category": "vintage",
     "blurb": "The shimmer of old bubble lights: every bulb trembles softly.",
     "style": "candle", "colors": OLD_GLASS, "arrange": "mixed",
     "speed": 4, "strength": 22},
    {"id": "grandmas-tree", "name": "Grandma's Tree", "category": "vintage",
     "blurb": "A cheerful mix of old colors and warm white, just as it was.",
     "style": "steady", "colors": [*VINTAGE, WARM], "arrange": "mixed",
     "brightness": 85},
    {"id": "mercury-glass", "name": "Mercury Glass", "category": "vintage",
     "blurb": "Antique silvered ornaments: a warm, pale glow with rare glints.",
     "style": "sparkle", "colors": ["#E8D5B5"], "accent": "#FFFFFF",
     "speed": 2, "strength": 40, "density": 16},
    {"id": "sepia", "name": "Sepia", "category": "vintage",
     "blurb": "Deep amber, like an old photograph, breathing very slowly.",
     "style": "breathe", "colors": ["#E08A3C"], "speed": 1, "strength": 25},
    # -- gentle motion, more --
    {"id": "hearth", "name": "Hearth", "category": "gentle",
     "blurb": "Amber and orange flickering low, like the last of the fire.",
     "style": "candle", "colors": [CANDLE, "#FF7A1A"], "arrange": "mixed",
     "speed": 2, "strength": 30},
    {"id": "silver-blue", "name": "Silver & Blue", "category": "gentle",
     "blurb": "Icy white and soft blue, alternating, with a slow twinkle.",
     "style": "twinkle", "colors": [ICE, "#2E5BBA"], "arrange": "sequence",
     "speed": 2, "strength": 35, "density": 30},
    {"id": "frosted-pine", "name": "Frosted Pine", "category": "gentle",
     "blurb": "Evergreen and icy white, twinkling as if dusted with frost.",
     "style": "twinkle", "colors": [EVERGREEN, ICE], "arrange": "mixed",
     "speed": 2, "strength": 35, "density": 30},
    # -- something different, more --
    {"id": "starry-gold", "name": "Gold Stars", "category": "special",
     "blurb": "A night-blue tree with warm gold stars appearing slowly.",
     "style": "sparkle", "colors": ["#1B2A55"], "accent": "#FFD27A",
     "speed": 2, "strength": 70, "density": 26, "brightness": 85},
    {"id": "snow-evergreen", "name": "Snow on Evergreen", "category": "special",
     "blurb": "Soft white flakes drifting down a deep green tree.",
     "style": "snowfall", "colors": [EVERGREEN], "accent": "#F2F7FF",
     "speed": 2, "strength": 45, "density": 28},
]

# What a described look carries beyond the built-in settings (compose.py).
DESCRIBED_KEYS = ("layers", "loop")

# What reading a hand-edited entry can raise: it is left exactly as it loaded.
_MALFORMED = (ValueError, KeyError, TypeError, IndexError, AttributeError)

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
MAX_LOOKS = 200
NAME_MAX = 40
# What Create calls a new design until somebody names it (`newDraft` in
# app.js). Designs left with it share a name nobody chose, not an idea.
FILLER_NAME = "my look"


def _with_defaults(entry: dict) -> dict:
    look = effects.normalize(entry)
    out = {k: entry[k] for k in ("id", "name", "category", "blurb") if k in entry}
    out.update(look)
    return out


def numbered(name: str, number: int) -> str:
    """`name` with a number after it, cut so that it still fits."""
    suffix = f" {number}"
    return name[:NAME_MAX - len(suffix)].rstrip() + suffix


def families(names: list[str], built_in: list[str]) -> dict[str, str]:
    """Which look each of a person's looks is a version of, by its name, for
    every look with two versions or more. The names in `names` are unique.

    A version is what `numbered` makes: the name of another look and a number
    from 2. Where no look has the name any more (its first version was deleted
    or renamed) the numbers alone say so. Never where there is a 1, which only
    a person writes: "Porch 1" and "Porch 2" are two names somebody chose.
    """
    own = {n.lower(): n for n in names}
    # A person's own look before a built-in one of the same name.
    whole = {**{n.lower(): n for n in built_in}, **own}
    parent: dict[str, str] = {}
    for low, name in own.items():
        stem, _, digits = name.rpartition(" ")
        # More than there can be looks is a year or the like, never our number.
        if not stem or not re.fullmatch(r"[1-9][0-9]{0,2}", digits) or not 2 <= int(digits) <= MAX_LOOKS:
            continue
        if f"{stem} 1".lower() in own:
            continue
        cut = numbered("x" * NAME_MAX, int(digits)).rpartition(" ")[0]
        full = whole.get(stem.lower()) or next(
            (n for n in whole.values() if len(n) > len(cut) and numbered(n, int(digits)).lower() == low), None)
        parent[low] = full or stem

    def first(name: str) -> str:
        # A copy of a numbered version is a version of the same look.
        while name.lower() in parent:
            name = parent[name.lower()]
        return name

    found: dict[str, list[str]] = {}
    for name in names:
        found.setdefault(first(name).lower(), []).append(name)
    return {name: first(name) for low, group in found.items()
            if len(group) > 1 and low != FILLER_NAME for name in group}


def _same_drawing(entry: dict, settings: dict) -> bool:
    """Whether a saved look draws what `settings` do, apart from how bright and
    which bulb is which: a line written for the one is still true of the other."""
    try:
        saved = effects.normalize(entry)
    except _MALFORMED:
        return False
    return all(saved.get(k) == settings.get(k) for k in {**saved, **settings} if k not in ("brightness", "seed"))


def _line_was_ours(entry) -> bool:
    """Whether a saved look carries a line an earlier version worked out, from
    its settings as they are in the file or as they are drawn today."""
    for settings_of in (dict, _with_defaults):
        try:
            if entry["blurb"] in old_lines.lines(settings_of(entry)):
                return True
        except _MALFORMED:
            continue
    return False


def _time(entry, *keys: str) -> float:
    """The first of these times a look carries, 0 for one that has none."""
    if isinstance(entry, dict):
        for key in keys:
            if isinstance(entry.get(key), (int, float)):
                return entry[key]
    return 0


class Looks:
    def __init__(self, path: str):
        self.path = path
        # Newest first, as the page and Home Assistant list them; `save` keeps
        # it so. A look with no time stays at the end, where it was.
        self._mine = sorted(read_json(path, []), key=lambda e: _time(e, "updated", "created"), reverse=True)
        # Only a line somebody wrote is kept with a look (`blurb`); the others
        # are worked out here, whenever a look is saved or deleted.
        for entry in self._mine:
            if _line_was_ours(entry):
                del entry["blurb"]
        self._lines: dict[str, str] = {}
        self._versions: dict[str, dict] = {}
        self._presets = [{**_with_defaults(p), "preset": True} for p in PRESETS]
        self._say_lines()
        # Names the lights' memories carry (lower case), set by the server:
        # a number added to a name skips them as well as the saved looks'.
        self.names_on_lights = lambda: set()

    def _say_lines(self) -> None:
        """Work out the line of every look nobody wrote one for."""
        ready = []
        # In the order they were made, which no later save or rename changes.
        for entry in sorted(filter(lambda e: isinstance(e, dict), self._mine),
                            key=lambda e: (_time(e, "created"), str(e.get("id")))):
            try:
                ready.append({**_with_defaults(entry), "id": str(entry["id"]), "name": entry["name"]})
            except _MALFORMED:
                continue
        self._lines = captions.lines(ready)
        self._versions = self._told_as_versions(ready, {str(e.get("id")) for e in self._mine
                                                        if isinstance(e, dict) and e.get("blurb")})

    def _told_as_versions(self, ready: list[dict], written: set[str]) -> dict[str, dict]:
        """What the page needs to group the versions of a look, by id:
        `version_of`, the look they are versions of; `same_as`, the look one is
        an exact copy of; and `lead` and `about`, its line with what sets it
        off from an earlier version first."""
        family = families([lk["name"] for lk in ready], [p["name"] for p in self._presets])
        twins = captions.twins(ready)
        out: dict[str, dict] = {}
        # A line somebody wrote for a look on its own does not say it is a copy.
        for look_id, twin in twins.items():
            if look_id not in written:
                out[look_id] = {"same_as": twin["id"]}
        groups: dict[str, list[dict]] = {}
        for look in ready:
            if look["name"] in family:
                groups.setdefault(family[look["name"]], []).append(look)
        for name, group in groups.items():
            leads = captions.leads([lk for lk in group if lk["id"] not in twins])
            for look in group:
                twin = twins.get(look["id"])
                out[look["id"]] = {
                    "version_of": name, "same_as": twin["id"] if twin else "",
                    "lead": f"Same as {twin['name']}." if twin else leads.get(look["id"], ""),
                    "about": look.get("blurb") or captions.line_alone(look)}
        return out

    # -- reading --

    def all(self) -> list[dict]:
        return [*self._presets, *[{**m, "blurb": m.get("blurb") or self._lines.get(str(m.get("id")), ""), "preset": False}
                                  for m in self._mine]]

    def versions(self) -> dict[str, dict]:
        """How each of a person's looks stands to their others (`_told_as_versions`)."""
        return self._versions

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

    def unused_name(self, name: str) -> str:
        """`name`, or `name 2`, `name 3`… if a look is already called that.

        The number skips the names on the lights too, so a new look is never
        given the name an older or deleted look is still stored under.
        """
        taken = {lk["name"].lower() for lk in self.all()}
        if name.lower() not in taken:
            return name
        taken |= self.names_on_lights()
        number = 2
        while True:
            candidate = numbered(name, number)
            if candidate.lower() not in taken:
                return candidate
            number += 1

    # -- writing --

    def save(self, data: dict) -> dict:
        """Create or update one of a person's looks. Built-in ones are copied."""
        name = " ".join(str(data.get("name") or "").split())[:NAME_MAX]
        if not name:
            raise ValueError("Give the look a name.")
        settings = effects.normalize(data)
        blurb = " ".join(str(data.get("blurb") or "").split())[:140]
        look_id = str(data.get("id") or "").strip()
        existing = next((m for m in self._mine if m["id"] == look_id), None)
        if existing is None:
            if len(self._mine) >= MAX_LOOKS:
                raise ValueError(f"There are already {MAX_LOOKS} saved looks; delete one first.")
            # A new look never takes the name of a saved one: replacing a look
            # is saving with its id (the page asks first), so a second look
            # by the same name would only be a second row nobody can tell apart.
            name = self.unused_name(name)
            look_id = _new_id(name, {lk["id"] for lk in self.all()})
            entry = {"id": look_id, "created": int(time.time())}
        else:
            entry = existing
            self._mine.remove(entry)
            # The page sends no line: one somebody wrote stays while the look
            # it is about is still drawn the same.
            blurb = blurb or (entry.get("blurb") if _same_drawing(entry, settings) else "")
        self._mine.insert(0, entry)
        if settings["style"] != compose.STYLE:
            # Edited from a described look into a built-in style: its layers go.
            for key in DESCRIBED_KEYS:
                entry.pop(key, None)
        entry.update(settings)
        entry["name"] = name
        entry["category"] = "mine"
        entry.pop("blurb", None)
        if blurb:
            entry["blurb"] = blurb
        entry["updated"] = int(time.time())
        self._say_lines()
        write_json(self.path, self._mine)
        return self.get(look_id)

    def delete(self, look_id: str) -> dict:
        found = next((m for m in self._mine if m["id"] == look_id), None)
        if found is None:
            if any(p["id"] == look_id for p in self._presets):
                raise ValueError("Built-in looks cannot be deleted.")
            raise ValueError("There is no such look.")
        self._mine.remove(found)
        self._say_lines()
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
