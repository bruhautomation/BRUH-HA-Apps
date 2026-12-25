"""Stable stand-ins for what would locate a home: entity ids, the names
people gave things, and the rooms they are in.

A report has to be useful to somebody fixing brAIn and useless to
somebody reading it for the house. What a developer needs is the SHAPE —
which domain, which check, that two rows are about the same light — and
never which light. So every entity id becomes ``<domain>.<domain>_<n>``,
every friendly name becomes ``<Domain> <n>`` and every room ``Room <n>``,
numbered in the order this house first met them and remembered on disk,
so the same light is ``light.light_07`` in March and in May and two
issues about it can be told to be about one thing.

Three rules.

**The map never leaves the box.** It is `/data/devloop/aliases.json`,
which is the one file that could turn an alias back into a room, and
nothing in this package sends it anywhere.

**Only entity-shaped words in an entity domain are aliased.** A report is
full of `server.py`, `memory.md` and `e.g.`, and aliasing those would
make the report useless to the one person who reads it; `light.turn_on`
is a service and says nothing about the house, so a service verb in the
object position is left alone.

**A name is replaced longest first and only as a whole word**, because
"Kitchen" inside "Kitchen Ceiling" must not leave "Light 4 Ceiling", and
a two-letter name would eat half the English in the report. Names under
`MIN_NAME` characters are left; an id that names the same thing is still
aliased, which is where the useful half of the information was anyway.

**A name made only of Home Assistant's own words is not the household's**
(`GENERIC_WORDS`). An integration names its entities "Battery", "Power",
"Energy", "Mode" or "Restart", and replacing those as whole words rewrote
the PROSE of every report: "non-battery sensors" arrived as "non-Binary
sensor 269 sensors", "power-sensed" as "Sensor 13-sensed", and "brAIn"
itself as "Conversation 7", so the fixer read a report it could not parse.
Such a name says nothing about which home it is in, so it is left in the
text; its entity id is still aliased. A person's, a tracker's and a zone's
name is never treated as generic, whatever it is.

**A one-word name that is also a common English word is aliased where
it is used as a name, not where it is used as the word**
(`is_ordinary`, `_used_as_name`, `ordinary_words.txt`). Households name
things "Screen", "Inside" and "Box", and replacing every such word
rewrote the prose: "the message box sits under the home indicator inside
HA's frame; full-screen is off" arrived as "the message Binary sensor 251
sits under the home indicator Light 56 HA's frame; full-Switch 335 is
off". Privacy decides first and the way the word is written second. A
name is exempt at all only when it is one ASCII word whose lower-case
form is on the bundled list of common English words (names, pets' names
and rooms taken out of it), and it is not a person's or a room's:
"Dexter", "Nursery", "Emma" and "свет" are aliased everywhere, as are
"Ben's room", "Kitchen ceiling" and "Lamp2". A place or a tracker may be
called by such a word ("Work", "Phone"), but only one spelled with a
capital is exempt, and "at work" is the place. For an exempt name,
an occurrence written all lower case in running prose is the word and is
left, while one written with a capital (the household's own spelling,
which is how every field built from entity data carries it), quoted or in
a code span, followed by its domain word or beside its entity id, alone
in a table cell, list item or field, or between the `·` separators of a
`where` is the name and is aliased. A person's typed words and a log are
never prose to us: `apply(strict=True)` (the `owner_words` and
`log_excerpt` fields, the owner's note) and any line quoted with `>` or
inside a ``` fence keep the whole-word rule for every name. A name
somebody goes by is aliased however it is written ("will grace the hall"
loses its verb rather than risk a name).

**An everyday word that is only part of a longer name is the word where it
is written as one** (`_part_words`, `_inside_a_sentence`). "Uncle Bill" and
"Kit van Dorn" taught the map "uncle", "bill" and "van", and every "bill" in a
report became a person. Such a word is left only in lower case with the rest
of a sentence around it, and never beside another word of the same name;
with a capital, in a list, quoted or alone it is the name. Where anybody is
called by that word alone ("Will"), or who lives here has not been read, the
rule above stands. Hiding too much costs a reread, hiding too little a name.

**A first name is learnt where the house defines it, not guessed from
the text** (`name_parts`, `dashboard_names`). Morph draws a people tile,
a room's sleeper or a door by a name that is often no entity's whole
name: a card given `name:` in dashboard.yaml, "Ben" out of "Ben's room",
the first word of the person "Ben Smith", or the word left of "Ben door"
once the device words are gone; and brAIn's brief writes the same name
in free text ("ben's door is open"). So the map also holds every word of
a person's name, the owner in a possessive name, the words of a
tracker's or a zone's name and of a sleep, door, window or room-presence
sensor's name that are neither Home Assistant's vocabulary, common
English nor a gadget's (`_DEVICE_WORDS`), and the names Morph's own
configuration gives (a card's or a section's name, a group's label, and
any `person`/`sleeper`/`people` value). A common English word is never
learnt from these, so "Doors", "People" and "Kids" stay readable, and a
room named with two words is learnt as the two ("Living Room" out of
"Living Room Tablet", never "living").

**The names no entity carries come from the owner** (`people`): the list in
⚙ › Developer, minted whenever the map is loaded, so a report already
waiting is covered too.

**Our own product names are never a household's** (`is_product`). A
report says which add-on it is about ("BRUH Browser", `bruh-browser`),
and a house whose sensors are named "BRUH <something>" taught the map
the vendor word, so a canary arrived as "[canary] Name 13-browser" and
the cloud could no longer tell which add-on's release it judged. The
vendor word, every BRUH add-on's name and slug, brAIn and Morph are
never learnt and always written as they are; a longer household name
that contains one ("BRUH Hall Motion") is still a name, and aliased.
"""
from __future__ import annotations

import json
import os
import re
import threading
import unicodedata
from pathlib import Path
from typing import NamedTuple

import atomic_write

from . import data_dir, load_settings
from .siblings import CATALOG

# The domains whose object ids are chosen by, or named after, a household.
# A closed list rather than "anything with a dot" for the reason the
# module docstring gives: most dotted words in a report are file names.
ENTITY_DOMAINS = frozenset({
    "air_quality", "alarm_control_panel", "assist_satellite", "automation",
    "binary_sensor", "button", "calendar", "camera", "climate", "conversation",
    "counter", "cover", "date", "datetime", "device_tracker", "event", "fan",
    "group", "humidifier", "image", "input_boolean", "input_button",
    "input_datetime", "input_number", "input_select", "input_text", "lawn_mower",
    "light", "lock", "media_player", "notify", "number", "person", "remote",
    "scene", "schedule", "script", "select", "sensor", "siren", "stt", "sun",
    "switch", "text", "time", "timer", "todo", "tts", "update", "vacuum", "valve",
    "wake_word", "water_heater", "weather", "zone",
})
# A word in the object position that is a service rather than a thing.
SERVICE_WORDS = frozenset({
    "turn_on", "turn_off", "toggle", "reload", "trigger", "set_value",
    "press", "select_option", "set_temperature", "set_hvac_mode", "open_cover",
    "close_cover", "stop_cover", "lock", "unlock", "open", "play_media",
    "media_play", "media_pause", "media_stop", "volume_set", "send_message",
    "apply", "create", "delete", "update", "install", "start", "stop",
    "increment", "decrement", "set_percentage", "set_preset_mode",
    "persistent_notification", "speak", "announce", "home", "home_assistant",
})
MIN_NAME = 3
# Words Home Assistant and its integrations name entities with: device
# classes, split on underscores, and the names integrations give an
# entity of a device ("Restart", "Firmware", "Signal strength"). A name
# made of nothing else is vocabulary, not a household's choice. Domain
# names are deliberately absent: "Light" is aliased like any other name.
GENERIC_WORDS = frozenset("""
    absolute address alarm apparent aqi atmospheric auto battery brain
    bed brightness button carbon charge charging child cloud cold
    connected connectivity consumption current daily data device devices
    dioxide distance entities entity everything
    door duration enabled energy error factor filter firmware frequency
    garage gas heat high humidity identify illuminance indicator ip
    irradiance job last led level link linkquality lock low manual max
    min mode moisture monetary monoxide motion moving nozzle occupancy
    online opening overheating overloaded ozone ph plug power precipitation
    presence pressure print problem production progress rate reboot
    report reporting reports
    remaining reset restart rssi running safety seen setpoint signal size
    smoke sound speed state status strength sync tamper target temperature
    time today total update uptime version vibration voltage volume water
    weight wifi wind window
""".split())
# Kinds whose name is a person's or a place's, never vocabulary.
PERSONAL_KINDS = frozenset({"person", "device_tracker", "zone"})
ENTITY_RE = re.compile(r"\b([a-z_]+)\.([a-z0-9_]+)\b")
# The person-ish identifiers notify services carry, and the companion
# app's own prefix: `notify.mobile_app_brians_phone` is a name in an id.
_MOBILE_RE = re.compile(r"\bmobile_app_[a-z0-9_]+\b")
# A snake_case word outside an entity id: an object id on its own, an
# ESPHome event, a topic. Home Assistant makes them out of names.
_SLUG_RE = re.compile(r"(?<![A-Za-z0-9_])[a-z0-9]+(?:_[a-z0-9]+)+(?![A-Za-z0-9_])")


def is_generic(name: str, kind: str) -> bool:
    """True when ``name`` is made only of `GENERIC_WORDS` (and digits)."""
    if kind in PERSONAL_KINDS:
        return False
    words = re.findall(r"[a-z]+|\d+", str(name or "").casefold())
    return bool(words) and all(w.isdigit() or w in GENERIC_WORDS for w in words)


# What a one-word name may stand beside and still be the household's thing.
_QUOTES = "\"'`\u2018\u2019\u201c\u201d"
_SEPARATORS = "\u00b7\u203a|"
_LINE_LEAD_RE = re.compile(r"^[\s>*\-\u2022|#]*(?:\d+[.)]\s*)?[*_`]*")
_LINE_TAIL_RE = re.compile(r"[*_`]*\s*(?::.*)?\|?\s*$")


# Never exempt, however common the word: a room says where, a person who.
_NEVER_ORDINARY = frozenset({"person", "room", "area"})
_ASCII_WORD_RE = re.compile(r"[A-Za-z]+")
_WORDS: frozenset | None = None


def ordinary_words() -> frozenset:
    """The bundled list (`ordinary_words.txt`), read once. An unreadable
    list is an empty one, so every name keeps the strict rule."""
    global _WORDS
    if _WORDS is None:
        try:
            lines = (Path(__file__).with_name("ordinary_words.txt")
                     .read_text(encoding="utf-8").split("\n"))
        except OSError:
            lines = []
        _WORDS = frozenset(w.strip() for w in lines
                           if w.strip() and not w.lstrip().startswith("#"))
    return _WORDS


def is_word(name: str) -> bool:
    """True when ``name`` is one ASCII word on the bundled list, whoever or
    whatever it names."""
    return bool(_ASCII_WORD_RE.fullmatch(name)) and name.lower() in ordinary_words()


def is_ordinary(name: str, kind: str) -> bool:
    """True when ``name`` is one ASCII word whose lower-case form is a common
    English word on the bundled list, and not a person's or a room's, so it
    is aliased only where it is used as a name. A place or a tracker spelled
    without a capital ("work") cannot be told from the word by how it is
    written, so it keeps the whole-word rule."""
    name = str(name or "")
    return (kind not in _NEVER_ORDINARY and is_word(name)
            and not (kind in PERSONAL_KINDS and name.islower()))


# The classes whose entity is named after the person or room it watches
# ("Ben door", "Ben sleep"), so what is left of its name once Home
# Assistant's and English's words are gone is that person or room.
_ABOUT_CLASSES = frozenset({"door", "window", "opening", "garage_door",
                            "occupancy", "presence", "motion"})
_SLEEP_RE = re.compile(r"(?i)(?:^|[\s_.])(?:a?sleep\w*|bed(?:time)?|in_bed)(?:$|[\s_.])")
_POSSESSIVE_RE = re.compile(r"([^\W\d_]{3,})['’]s\b")
_PART_RE = re.compile(r"[^\W\d_]{3,}")


# Our own products, which a report names to say what it is about: the
# vendor word, each BRUH add-on's name and slug, brAIn and Morph. And Home
# Assistant, whose `zone.home` is called "Home" in every house that never
# changed it: read as a household's, it turned the product into "Zone 1
# Assistant".
PRODUCT_NAMES = frozenset(
    " ".join(str(w).split()).casefold()
    for w in ("BRUH", "brAIn", "Morph", "Home", "Home Assistant",
              *(s["name"] for s in CATALOG), *(s["key"] for s in CATALOG)))


def is_product(name: str) -> bool:
    """True when ``name`` is one of our own product names (`PRODUCT_NAMES`),
    which is never a household's and never aliased."""
    return " ".join(str(name or "").split()).casefold() in PRODUCT_NAMES


# What a router calls the things on its network, and Home Assistant itself:
# a maker's or a gadget's word, which says nothing about who lives here. A
# word that is also a person's or a pet's name (Alexa, Echo, Pixel) is not
# on it.
_DEVICE_WORDS = frozenset("""
    android apple assistant bambu chromecast esp esphome espressif galaxy
    gateway google home hue ikea ipad iphone ipod lan macbook mini nas nest
    playstation raspberry ring roku samsung shelly sonos synology tplink
    tuya unifi wlan xbox xiaomi zigbee
""".split())


# The first half of a room's name that is English on its own and nobody's
# name: "Living Room Tablet" is about the living room, not about "living".
_ROOM_HALVES = frozenset({"dining", "guest", "laundry", "living", "master",
                          "sitting", "utility"})
_ROOM_HALF_RE = re.compile(rf"\b(?:{'|'.join(sorted(_ROOM_HALVES))})\s+(?:bed|bath)?room\b",
                           re.IGNORECASE)


def _common(word: str) -> bool:
    """A word that names nothing in particular: Home Assistant's own
    vocabulary, a common English word, a gadget's or a maker's, or one of
    our product names."""
    return (is_generic(word, "thing") or is_ordinary(word, "thing") or is_product(word)
            or word.casefold() in _DEVICE_WORDS)


def name_parts(name: str, kind: str, eid: str = "", klass: str = "") -> list[tuple[str, str]]:
    """The words inside a name that are a person's or a room's own, as
    ``(word, kind)``: every word of a person's name; the owner of a
    possessive ("Ben" in "Ben's room"); and what a tracker's, a zone's, or a
    sleep, door, window or presence sensor's name says beyond the device
    ("Ben" in "Ben door" and "Ben phone"), a room of two words as the room.
    Never a common English word or Home Assistant's vocabulary."""
    name = str(name or "")
    out: list[tuple[str, str]] = []
    if kind == "person":
        out += [(w, "person") for w in _PART_RE.findall(name) if not is_generic(w, "thing")]
    out += [(w, "person") for w in _POSSESSIVE_RE.findall(name) if not _common(w)]
    if (klass in _ABOUT_CLASSES or kind in ("device_tracker", "zone")
            or _SLEEP_RE.search(f"{eid} {name}")):
        rest = _POSSESSIVE_RE.sub("", name)
        out += [(room, "room") for room in _ROOM_HALF_RE.findall(rest)]
        out += [(w, "name") for w in _PART_RE.findall(_ROOM_HALF_RE.sub(" ", rest))
                if not _common(w)]
    return [(w, k) for w, k in out if w.casefold() != name.casefold()]


def person_names() -> list[str]:
    """The names no entity need carry, whole: the owner's own list
    (`names_out`) and everybody with a profile, a child added by hand
    included."""
    import people as profiles  # noqa: PLC0415 — deferred: this module's `people`

    return [*load_settings()["names_out"],
            *(rec["name"] for rec in profiles.load()["people"].values())]


def people() -> list[tuple[str, str]]:
    """`person_names` as ``(name, kind)``, with every word of each: all of
    them are a person's, whatever the word."""
    found: list[tuple[str, str]] = []
    for name in person_names():
        found += [(name, "person"), *name_parts(name, "person")]
    return found


# Morph's configuration: which keys hold a name the dashboard draws, and
# which of them always hold a person's.
_CONFIG_NAME_KEYS = frozenset({"name", "title", "label"})
_CONFIG_PERSON_KEYS = frozenset({"person", "people", "sleeper", "sleepers", "who",
                                 "owner", "child", "children", "kid", "kids"})
_CONFIG_SKIP_RE = re.compile(r"[{}\[\]<>]|^[a-z_]+\.[a-z0-9_]+$|^(?:mdi|hass|custom):")
_CONFIG_MAX = 400


def _config_entities(node: dict) -> list[str]:
    ents = node.get("entities") if isinstance(node.get("entities"), list) else [node.get("entity")]
    return [e if isinstance(e, str) else str((e or {}).get("entity") or "")
            for e in ents if isinstance(e, (str, dict))]


def dashboard_names(data, found: list | None = None, person: bool = False,
                    depth: int = 0) -> list[tuple[str, str]]:
    """Every name Morph's configuration gives (a card's or a section's
    name, a group's label, any `person`/`sleeper`/`people` value), as
    ``(name, kind)``. A dashboard's or a floor's title is the page's, not
    the household's ("Home"), and a common word is no household's name."""
    found = [] if found is None else found
    if depth > 12 or len(found) >= _CONFIG_MAX:
        return found
    if isinstance(data, list):
        for item in data:
            dashboard_names(item, found, person, depth + 1)
        return found
    if isinstance(data, str):
        if person:
            found.append((data, "person"))
        return found
    if not isinstance(data, dict):
        return found
    domains = {e.split(".", 1)[0] for e in _config_entities(data) if "." in e}
    personal = person or bool(domains & PERSONAL_KINDS)
    for key, value in data.items():
        key = str(key)
        if key in _CONFIG_PERSON_KEYS:
            dashboard_names(value, found, True, depth + 1)
        elif key in _CONFIG_NAME_KEYS and isinstance(value, str):
            if key == "title" and ("sections" in data or "floors" in data):
                continue
            section = key == "title" and ("groups" in data or "cards" in data)
            kind = "person" if personal else ("room" if section else "name")
            found.append((value, kind))
        elif isinstance(value, (dict, list)):
            dashboard_names(value, found, False, depth + 1)
    return found


def house_config_names() -> list[tuple[str, str]]:
    """The names Morph's dashboard.yaml and its kept copies of Home
    Assistant's dashboards (`dashboards/*.yaml`, and `archive/*.yaml` once
    one is deleted there) give, read off the box.
    A file that is missing or does not parse gives none."""
    try:
        import yaml  # noqa: PLC0415 — the image ships py3-yaml
    except ImportError:
        return []
    main = Path(os.environ.get("BRAIN_MORPH_DASHBOARD", "/config/morph/dashboard.yaml"))
    files = [main]
    try:
        for folder in ("dashboards", "archive"):
            files += sorted((main.parent / folder).glob("*.yaml"))[:40]
    except OSError:
        pass
    found: list[tuple[str, str]] = []
    for path in files:
        try:
            dashboard_names(yaml.safe_load(path.read_text(encoding="utf-8")), found)
        except (OSError, ValueError, yaml.YAMLError):
            continue
    return found


def _typed_words(text: str, start: int) -> bool:
    """Whether ``start`` is inside a line quoted with ``>`` (a person's own
    words) or a ``` fence (a log, a traceback): never running prose."""
    line_start = text.rfind("\n", 0, start) + 1
    if text[line_start:start].lstrip().startswith(">"):
        return True
    return text.count("```", 0, start) % 2 == 1


def _used_as_name(text: str, start: int, end: int, kinds: frozenset) -> bool:
    """Whether the lower-case word at ``text[start:end]`` stands where a
    name stands rather than where English does. Ids are parked as
    ``\x00n\x00`` placeholders by the time this runs."""
    before, after = text[max(0, start - 40):start], text[end:end + 40]
    # Quoted, or a code span: "screen", `screen`, 'screen'.
    if before[-1:] and before[-1] in _QUOTES and after[:1] and after[0] in _QUOTES:
        return True
    # Where somebody is ("at work", "zone: work"), or the name inside its own id.
    if "zone" in kinds and re.search(r"\b(?:at|zone:?)\s+$", before, re.IGNORECASE) \
            or any(before.endswith(f"{kind}.") for kind in kinds):
        return True
    # Followed by its domain word or beside an entity id: "screen switch",
    # "screen (switch.screen)". Not preceded by it: "the light inside the
    # box" is English.
    for kind in kinds:
        word = re.escape(kind).replace("_", "[ _]")
        if re.match(rf"\s+(?:{word}|entity)\b", after, re.IGNORECASE):
            return True
    if re.match(r"\s*\(?\x00\d+\x00", after) or re.search(r"\x00\d+\x00\)?\s*$", before):
        return True
    # Between the separators a `where` is built with: "Ask · screen".
    if re.search(rf"[{_SEPARATORS}]\s*$", before.split("\n")[-1]) \
            and re.match(rf"\s*(?:[{_SEPARATORS}]|$)", after.split("\n")[0]):
        return True
    # Alone on its line, in a list item or field ("- screen: off"), or as
    # the whole of a field the report built from entity data.
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    head = text[line_start:start]
    tail = text[end:len(text) if line_end < 0 else line_end]
    return bool(_LINE_LEAD_RE.fullmatch(head) and _LINE_TAIL_RE.fullmatch(tail))


def standing(text: str, name: str, kind: str) -> list[tuple[int, int]]:
    """Where a household's ``name`` stands in ``text``, as spans of whole
    words. A name that is no English word is found however it is written and
    inside a longer word too ("elmwood_gate"), unless that word is English
    itself ("small" around a place called Mall). One that is a common word is
    found as that word alone, and by `is_ordinary`'s rule only where it is
    used as the name: "at Work", never "network" or "how it works"."""
    words = [re.sub("['\u2019]", "['\u2019]", re.escape(w)) for w in str(name or "").split()]
    if not words:
        return []
    out = []
    for m in re.finditer(r"[\s_-]+".join(words), text, re.IGNORECASE):
        start, end = m.span()
        while start and (text[start - 1].isalnum() or text[start - 1] == "_"):
            start -= 1
        while end < len(text) and (text[end].isalnum() or text[end] == "_"):
            end += 1
        word = text[start:end]
        if is_word(name):
            if (start, end) != m.span() or (
                    is_ordinary(name, kind) and word.islower()
                    and not _used_as_name(text, start, end, frozenset({kind}))):
                continue
        elif is_word(word):
            continue
        out.append((start, end))
    return out


# Names that are also words code is written with (`grace_period`, `will_topic`,
# `page_size`): inside an id they are somebody only when the house has that id.
_CODE_WORDS = frozenset("""
    ace art bell blue chance chip field frost grace grant gray grey hunter
    king lane major mark may moon page park pat price rain ray reed snow star
    victor will
""".split())


# Everyday words that are also titles, particles and names, and so are kept off
# `ordinary_words.txt`, which would leave a lamp or a pet called one of them in
# a report. Read only for a word that is part of a longer person's name, and
# short on purpose: a word not here is replaced however it is written.
_ALSO_IN_NAMES = frozenset("""
    aunt auntie captain dad doctor grandma grandpa granny junior lady lord
    madam miss mister mom mrs mum saint senior sir uncle
    abu bin del della den der des dos las los san van von
    art bay bell bill blue bridge brown chance chase chip cook dawn drew
    faith field frost grace grant gray green grey hall hope joy king lane
    long love major mark may miles moon page park penny price rain red rose
    sky snow spring star summer will winter wood young
""".split())


def _inside_a_sentence(text: str, start: int, end: int, same_name: set) -> bool:
    """Whether the lower-case word at ``text[start:end]`` stands in running
    prose: words before it on its line, and words or a closing mark after it.
    Not in a list of names (", bill, kit"), and not beside another word of the
    name it belongs to (``same_name``), which is that person."""
    before = text[max(0, start - 80):start].split("\n")[-1]
    after = text[end:end + 80].split("\n")[0]
    then = re.match(r"\s+([^\W\d_]+)", after)
    last = re.search(r"([^\W\d_]+)\s+$", before)
    if {m.group(1).casefold() for m in (then, last) if m} & same_name:
        return False
    if re.search(r"[\w\x00)'\u2019\"\u201d]\s+$", before):
        return bool(then or re.match(r"[,;:.!?)]", after))
    # It opens a clause: "on a phone, the lamp", "(may be wrong)".
    return bool(then and then.group(1) not in ("and", "or")
                and re.search(r"\w.*[,;:(\u2013\u2014]\s*$", before))


def _slug(name: str) -> str:
    """A one-word name the way an id spells it: lower case, no accents."""
    plain = unicodedata.normalize("NFKD", name)
    return "".join(c for c in plain if not unicodedata.combining(c)).casefold()


def _file() -> Path:
    return data_dir() / "aliases.json"


class _Reading(NamedTuple):
    """The map as `Aliases.apply` reads it: what each folded name becomes,
    what decides whether a common word is one (`parts`, `kinds`), who lives
    here as an id spells them (`people`: ``{word: (alias, common word)}``),
    and the one pattern that finds every name."""
    lookup: dict[str, str]
    parts: dict[str, set]
    people: dict[str, tuple[str, bool]]
    kinds: dict[str, frozenset]
    pattern: re.Pattern | None


def _name_pattern(names) -> re.Pattern:
    """Every name of ``names`` as a whole word, the longest first where two
    begin alike. By their first letter: a word in a text is then held against
    the names that begin as it does, not against all of a house's thousands."""
    def spelled(name: str) -> str:
        return re.escape(name).replace("'", "['\u2019]").replace("\\ ", r"[^\S\n]+")

    begin: dict[str, list[str]] = {}
    for name in sorted(names, key=len, reverse=True):
        # A dotless i is an i to a pattern that ignores case.
        begin.setdefault(name[:1].replace("\u0131", "i"), []).append(spelled(name))
    return re.compile(
        r"(?<![\w])(" + "|".join(
            f"(?={spelled(first)})(?:{'|'.join(rest)})" for first, rest in begin.items())
        + r")(?![\w])", re.IGNORECASE)


class Aliases:
    """The map, loaded once per pass and saved once if it grew.

    One map may be read by a thread (the Screens pass redacts off the event
    loop) while another adds to it: every change is made under ``_lock``, and
    a reader works on a copy of the names, never on the map itself."""

    def __init__(self, data: dict | None = None):
        data = data if isinstance(data, dict) else {}
        self.ids: dict[str, str] = {k: v for k, v in (data.get("ids") or {}).items()
                                    if isinstance(k, str) and isinstance(v, str)}
        self.names: dict[str, str] = {k: v for k, v in (data.get("names") or {}).items()
                                      if isinstance(k, str) and isinstance(v, str)}
        self.counters: dict[str, int] = {
            k: int(v) for k, v in (data.get("counters") or {}).items()
            if isinstance(k, str) and isinstance(v, int)}
        # The one-word names somebody here goes by. None until the people of
        # this house have been read, and then no part of a name is spared.
        self.whole: set[str] | None = {str(w) for w in data["whole"]} \
            if isinstance(data.get("whole"), list) else None
        self.dirty = False
        self._lock = threading.RLock()
        # The object ids in `ids`, and the map as `apply` last read it, strict
        # and not (`_reading`). Making that costs more than a page of text
        # does, so it is kept until a name changes, never made for a string.
        self._objects: set[str] = {eid.split(".", 1)[1] for eid in self.ids if "." in eid}
        self._kept: dict[bool, _Reading] = {}

    # -- persistence -------------------------------------------------------

    @classmethod
    def load(cls) -> "Aliases":
        """The map on disk, with the names no entity carries in it already
        (`people`): a name the owner lists is out of a report that was
        waiting before they listed it."""
        try:
            aliases = cls(json.loads(_file().read_text(encoding="utf-8")))
        except (OSError, ValueError):
            aliases = cls()
        aliases._mint(people())
        aliases._go_by(person_names())
        return aliases

    def save(self) -> None:
        with self._lock:
            if not self.dirty:
                return
            atomic_write.write_json(_file(), {
                "ids": self.ids, "names": self.names, "counters": self.counters,
                **({} if self.whole is None else {"whole": sorted(self.whole)})},
                mode=0o600)
            self.dirty = False

    # -- minting -----------------------------------------------------------

    def _next(self, kind: str) -> int:
        n = self.counters.get(kind, 0) + 1
        self.counters[kind] = n
        self.dirty = True
        return n

    def _renamed(self) -> None:
        """A name was learnt or forgotten: what `apply` reads is made again.
        A new dict and not an emptied one, so a reading still being made from
        the names before goes nowhere."""
        self.dirty, self._kept = True, {}

    def entity(self, entity_id: str) -> str:
        with self._lock:
            if entity_id not in self.ids:
                domain, dot, obj = entity_id.partition(".")
                self.ids[entity_id] = f"{domain}.{domain}_{self._next(domain):02d}"
                if dot:
                    self._objects.add(obj)
            return self.ids[entity_id]

    def name(self, name: str, kind: str) -> str:
        key = f"{kind}:{name}"
        with self._lock:
            if key not in self.names:
                label = kind.replace("_", " ").capitalize()
                self.names[key] = f"{label} {self._next('name:' + kind)}"
                self._renamed()
            return self.names[key]

    def learn(self, names: dict) -> None:
        """Mint aliases for every friendly name and room in ``names``
        (`server._NAMES`'s shape: ``{entity_id: {"name", "area"}}``), so the
        numbering follows the house rather than the order faults happen."""
        for eid in sorted(names or {}):
            row = names.get(eid) or {}
            if not isinstance(row, dict):
                continue
            domain = eid.split(".", 1)[0]
            if domain in ENTITY_DOMAINS:
                self.entity(eid)
            nm = str(row.get("name") or "").strip()
            if len(nm) >= MIN_NAME and not is_product(nm):
                self.name(nm, domain if domain in ENTITY_DOMAINS else "thing")
            area = str(row.get("area") or "").strip()
            if len(area) >= MIN_NAME and not is_product(area):
                self.name(area, "room")
        # The words inside those names that are a person's or a room's,
        # the names no entity carries, and the names Morph's configuration
        # draws: after every whole name, so a word that is already one keeps
        # its own alias.
        found: list[tuple[str, str]] = people()
        called = person_names()
        for eid in sorted(names or {}):
            row = names.get(eid) or {}
            if isinstance(row, dict):
                domain = eid.split(".", 1)[0]
                found += name_parts(str(row.get("name") or ""), domain,
                                    eid, str(row.get("class") or ""))
                found += name_parts(str(row.get("area") or ""), "room")
                if domain == "person" and row.get("name"):
                    with self._lock:
                        if self.whole is None:
                            self.whole = set()
                            self._renamed()
                    called.append(str(row["name"]))
        for real, kind in house_config_names():
            real = " ".join(str(real).split())[:60]
            if kind == "person":
                called.append(real)
            if kind != "person" and _common(real):
                continue
            found.append((real, kind))
            found += name_parts(real, kind)
        self._mint(found)
        self._go_by(called)
        self._unlearn(names or {}, found)

    def _go_by(self, called: list[str]) -> None:
        """Remember the one-word names among ``called``, once the people of
        this house are known. Never forgotten: a doubt hides the word."""
        new = {n.strip().casefold() for n in called if len(n.split()) == 1}
        with self._lock:
            if self.whole is not None and not new <= self.whole:
                self.whole |= new
                self._renamed()

    @staticmethod
    def _part_words(names: dict, whole: set | None) -> dict[str, set]:
        """Each everyday word that is in the map only as part of a longer
        person's name, with every word of the names it is part of."""
        if whole is None:
            return {}
        of: dict[str, set] = {}
        held: dict[str, set] = {}
        for key in names:
            kind, real = key.split(":", 1)
            words = [w.casefold() for w in _PART_RE.findall(real)]
            if kind == "person" and len(real.split()) > 1:
                for w in words:
                    of.setdefault(w, set()).update(words)
            elif len(real.split()) == 1:
                held.setdefault(real.casefold(), set()).add(kind)
        return {w: near for w, near in of.items()
                if (w in _ALSO_IN_NAMES or is_word(w)) and w not in whole
                and held.get(w, set()) <= {"person", "name"}}

    def _mint(self, found: list[tuple[str, str]]) -> None:
        """An alias for every ``(name, kind)`` the map has none for. A
        person's name is minted as one even where a lamp has the same: only
        a person's is replaced however it is written."""
        known, persons = set(), set()
        with self._lock:
            held = list(self.names)
        for key in held:
            kind, real = key.split(":", 1)
            known.add(real.casefold())
            if kind == "person":
                persons.add(real.casefold())
        for real, kind in found:
            folded = real.casefold()
            if len(real) >= MIN_NAME and folded not in (persons if kind == "person" else known) \
                    and not is_generic(real, kind) and not is_product(real):
                known.add(folded)
                if kind == "person":
                    persons.add(folded)
                self.name(real, kind)

    def _unlearn(self, names: dict, found: list[tuple[str, str]]) -> None:
        """Forget the ordinary words an earlier release took for a person's
        name: every word of a router's "The Print Server", the "Living" of
        "Living Room Tablet". The map is kept, so they stay in it. Only where
        the people can be read, so a word that IS somebody's name stays while
        Home Assistant is away."""
        household = {str((row or {}).get("name") or "").strip().casefold()
                     for eid, row in names.items()
                     if str(eid).startswith("person.") and isinstance(row, dict)}
        if not household:
            return
        keep = household | {w.casefold() for w, _ in found}
        with self._lock:
            for key in list(self.names):
                kind, word = key.split(":", 1)
                if _PART_RE.fullmatch(word) and word.casefold() not in keep and (
                        kind == "person" and _common(word)
                        or kind == "name" and word.casefold() in _ROOM_HALVES):
                    del self.names[key]
                    self._renamed()

    # -- applying ----------------------------------------------------------

    def _reading(self, strict: bool) -> _Reading:
        """The map as `apply` reads it, made once and kept until a name is
        learnt or forgotten. Made outside the lock, from a copy: it takes a
        large part of a second, which nobody adding a name waits for."""
        with self._lock:
            kept = self._kept
            if strict in kept:
                return kept[strict]
            names, whole = dict(self.names), None if self.whole is None else set(self.whole)
        kept[strict] = self._make_reading(names, whole, strict)
        return kept[strict]

    @staticmethod
    def _make_reading(names: dict, whole: set | None, strict: bool) -> _Reading:
        # Names, longest first, as whole words, case-insensitively — a
        # sentence starting with a room's name capitalises it.
        # ONE pass over an alternation, so an alias just written ("Room 2")
        # is never read again by a shorter real name ("Room"). Our product
        # names are in it as themselves: a map that learnt one (before
        # `learn` refused them) still never rewrites it, and a longer
        # household name around one is still matched whole.
        lookup: dict[str, str] = dict.fromkeys(PRODUCT_NAMES, "")
        # A one-word name every holder of which is ordinary, with the kinds
        # it names (their domain words are where it stands as a name).
        ordinary: dict[str, set] = {}
        strict_names: set[str] = set()
        parts = {} if strict else Aliases._part_words(names, whole)
        people: dict[str, tuple[str, bool]] = {}
        for key, alias in names.items():
            kind, real = key.split(":", 1)
            if len(real) >= MIN_NAME and not is_generic(real, kind) \
                    and not is_product(real):
                folded = " ".join(real.casefold().replace("\u2019", "'").split())
                lookup.setdefault(folded, alias)
                if kind in ("person", "name") and _PART_RE.fullmatch(real):
                    word = _common(real) or folded in _CODE_WORDS
                    people.setdefault(_slug(real), (alias, word))
                    if not word and folded not in parts:  # "Zoes bike", "Bens room"
                        lookup.setdefault(_slug(real), alias)
                        for owner in (folded + "s", _slug(real) + "s"):
                            if not _common(owner):
                                lookup.setdefault(owner, alias)
                elif kind == "person" and len(joined := "".join(folded.split())) > 5:
                    lookup.setdefault(joined, alias)
                if is_ordinary(real, kind):
                    ordinary.setdefault(folded, set()).add(kind)
                else:
                    strict_names.add(folded)
        kinds = {} if strict else {
            k: frozenset(v) for k, v in ordinary.items() if k not in strict_names}
        return _Reading(lookup, parts, people, kinds,
                        _name_pattern(lookup) if len(lookup) > len(PRODUCT_NAMES) else None)

    def apply(self, text: str, strict: bool = False) -> str:
        """``text`` with every id, name and room swapped for its alias.
        ``strict`` is for a person's typed words and logs: every name is
        replaced wherever it stands, the rule before one-word names were
        read by their use."""
        text = str(text or "").replace("\x00", "")
        # Ids first, parked behind placeholders while the names run: a room
        # called "Kitchen" would otherwise rewrite `light.kitchen` into
        # `light.Room 2`, and a lamp called "Light" would rewrite the
        # alias `light.light_07` that was just put there.
        parked: list[str] = []

        def _id(match: re.Match) -> str:
            domain, obj = match.group(1), match.group(2)
            if domain not in ENTITY_DOMAINS or obj in SERVICE_WORDS:
                return match.group(0)
            parked.append(self.entity(f"{domain}.{obj}"))
            return f"\x00{len(parked) - 1}\x00"

        text = ENTITY_RE.sub(_id, text)
        lookup, parts, people, kinds, pattern = self._reading(strict)

        def _name(m: re.Match) -> str:
            word = m.group(1)
            folded = " ".join(word.casefold().replace("\u2019", "'").split())
            if folded in PRODUCT_NAMES:
                return word
            if (folded in parts and word.islower()
                    and not _typed_words(m.string, m.start(1))
                    and _inside_a_sentence(m.string, m.start(1), m.end(1), parts[folded])):
                return word
            if (folded in kinds and word.islower()
                    and not _typed_words(m.string, m.start(1))
                    and not _used_as_name(m.string, m.start(1), m.end(1), kinds[folded])):
                return word
            return lookup[folded]

        if pattern is not None:
            text = pattern.sub(_name, text)
        if people and "_" in text:
            def _in_slug(m: re.Match) -> str:
                # A common word ("will", "grace") in an id is code's own
                # unless the house has that very id.
                parts = m.group(0).split("_")
                for i, part in enumerate(parts):
                    alias, common = people.get(part) or people.get(
                        part.removesuffix("s")) or ("", False)
                    if alias and (not common or m.group(0) in self._objects):
                        parts[i] = alias.casefold().replace(" ", "_")
                return "_".join(parts)
            text = _SLUG_RE.sub(_in_slug, text)
        text = _MOBILE_RE.sub("mobile_app_device", text)
        return re.sub(r"\x00(\d+)\x00", lambda m: parked[int(m.group(1))], text)
