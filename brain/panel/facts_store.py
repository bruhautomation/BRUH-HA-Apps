"""The facts under the memory document — tagged, dated, and traceable.

``memory.md`` stays what it has always been: the human-readable document
the consolidator owns and the homeowner edits. Nothing here writes it.
What this adds is the layer *underneath* it — one row per durable fact,
carrying the three things a paragraph cannot:

* **a subject**, so a fact can be looked up by the thing it is about
  (``sensor.garage_fridge_temp``, ``area:lounge``, ``person:ben``, or
  ``house`` for a standing preference);
* **a predicate**, which is empty for an ordinary fact and
  ``exception:<check_id>`` for the one shape that has to reach code — a
  correction that stops a rule firing on one entity;
* **provenance**, which is the source, the date and the run id, so the
  House view can answer *why do you think that?* with a link to the run
  rather than with a shrug.

Three claims about this store, each of which is why it is a store and
not a second document.

**It is not a second writer of memory.md.** Every fact here arrives
through the memory inbox, which is the queue every writer already uses,
and :func:`ingest_inbox` is a *reader* of that queue: the consolidator
goes on filing the same lines into the document, and neither pass can
see the other's work. A fact filed here and a paragraph filed there are
two renderings of one line, which is the point — the document is what a
person reads and this is what a prompt and a check read.

**Retrieval replaces the whole document in a prompt, not the document
itself.** ``ha_data`` used to paste up to 66 KB of memory into every
insight bundle because there was no way to ask which part of it was
about this run's entities. :func:`retrieval_block` is that question, and
its answer is a couple of kilobytes: the core facts (the standing
preferences, which are subject ``house`` and ``person:*``) plus the
facts about the entities and areas the run is actually reading.

**Nothing here decides anything.** :func:`exceptions` and
:func:`exception_map` answer "has the homeowner said this rule is wrong
about this entity", and the checks decide what to do with the answer —
the same split ``baselines.py`` and ``closures.py`` keep, and for the
same reason: a store that also suppressed findings would be two rules in
one place with the threshold invisible.

The file is ``/config/.brain/memory/facts.json`` rather than ``/data``
for the reason the memory document is: both halves of this add-on read
it and only one of them is the panel. The panel writes it as root and
the consolidator, the study watcher and the terminal read it as the
``claude`` user, so a file created fresh is handed to that user the way
``atomic_write`` hands over a lock — root can give a file away and the
reverse is not true, which is exactly how ``run-sources.jsonl`` went
silently unwritable once before.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata
from pathlib import Path

import atomic_write
import categories
import fact_recall
import fact_words
import ha_data
import memory_history
import plain_words
import textclip
from fact_words import (  # noqa: F401 — read as facts_store.<name> elsewhere
    bare_acknowledgement, exception_text, is_moment, is_recovery,
    is_state_reading, is_transient, not_a_fact, shown_question, shown_source,
    shown_text)

# Under /config, beside the document it is the other half of. `/data` is
# invisible to Home Assistant and to everything that is not the panel.
FACTS_FILE = Path(os.environ.get(
    "BRAIN_FACTS_FILE", "/config/.brain/memory/facts.json"))
# What `ingest_inbox` has already read. Its own file: the facts store is
# the knowledge and this is bookkeeping about a queue, and a reader that
# had to load one to answer a question about the other would be two
# things kept in one place for no reason.
INGEST_STATE_FILE = Path(os.environ.get(
    "BRAIN_FACTS_INGEST_STATE", "/config/.brain/memory/facts-ingest.json"))

# Enough for years of a talkative house. The cap takes the oldest first,
# and never a correction or an exception before an ordinary fact: those
# are the two kinds somebody TYPED, and dropping one silently restores a
# rule they turned off.
MAX_FACTS = 2000
# How many facts about one subject a retrieval may carry when that
# subject was not asked for by name. Without it a house with forty facts
# about the boiler answers every question with the boiler.
PER_SUBJECT_CAP = 3
MAX_TEXT = 500
MAX_SUBJECT = 255
MAX_PREDICATE = 64
MAX_SUBJECTS = 12
# The default prompt budget. `ha_data` passes its own, which is bounded
# by `memory_budget()` as well — a retrieval is allowed to be smaller
# than the document's cap and never larger.
RETRIEVAL_CHARS = 1500

# Where a fact came from. A source outside this set is kept as itself
# rather than rewritten: a new writer showing its own tag is odd, and
# showing nothing is a lie (`kSourceLabel`'s rule, one surface over).
SOURCES = (
    "correction", "card", "study", "voice", "chat", "terminal", "person",
    "check", "assist", "insights", "panel", "reply", "hook", "homeowner",
    "confirmed", "curiosity", "resident", "feedback", "user", "automation",
    "gardenrx",
)
# A correction is what somebody typed to say brAIn had it wrong, and an
# exception is the machine-readable half of one. Neither may be pruned
# to make room for a fact an analyst discovered.
KEEP_SOURCES = ("correction", "person")
EXCEPTION_PREFIX = "exception:"
# A name somebody corrected and what it was heard as (`remember_fact`'s
# `heard` and `name`), kept as the row's `heard_as` for the voice prompt
# (`scripts/brain_voice_names.py`). A predicate, so that two mishearings of
# one name, which read almost the same, are never folded into one row.
HEARD_PREDICATE = "heard_as"

# The inbox writes confidence as a word (`_queue_memory_fact`,
# `remember_fact`, the assist reflection). One translation, here, because
# the store's own vocabulary is a number and two spellings of "how sure
# is this" is the drift a second copy always produces.
CONFIDENCE_WORDS = {"high": 0.9, "medium": 0.7, "low": 0.4}
DEFAULT_CONFIDENCE = 0.7

# A line the consolidator reads as "strike this from the document" is an
# instruction rather than a fact, and filing it would make the store
# assert the very thing somebody asked to have removed.
FORGET_PREFIX = "FORGET:"

_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\s]")
# Words that carry no signal in a lexical overlap and appear in nearly
# every sentence. Short on purpose: a long stoplist starts removing the
# words a house actually talks about.
_STOPWORDS = frozenset((
    "the", "a", "an", "is", "are", "was", "were", "it", "its", "this",
    "that", "these", "those", "and", "or", "but", "if", "then", "of",
    "in", "on", "at", "to", "for", "with", "by", "from", "as", "be",
    "been", "has", "have", "had", "do", "does", "did", "not", "no",
    "so", "than", "when", "what", "which", "who", "why", "how", "all",
    "any", "my", "our", "their", "there", "here", "about", "into",
))


def normalize(text: str) -> str:
    """Case/punctuation/whitespace-insensitive form, for deduplication.

    The same shape `knowledge_store.normalize` and
    `findings_store.normalize` use: two lines that say the same thing in
    different punctuation are one fact, and a store that thought
    otherwise would announce every correction twice.
    """
    text = unicodedata.normalize("NFKC", str(text or "")).lower()
    text = _PUNCT_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def fact_id(subject: str, text: str, predicate: str = "") -> str:
    """The id of a fact, derived from what it says about what.

    Content, not a stamp: nothing that writes into the memory inbox mints
    an id and `ts` is not unique — one insight run queues three facts
    inside the same second — so two lines that make the same claim about
    the same subject ARE one fact, whichever writer produced them.

    An exception's predicate is part of WHAT it says. Two Wrongs on one
    sensor under two checks carry the same pre-filled reason ("That is
    normal for this sensor.") far more often than not, and keyed on the
    text alone the second overwrote the first's predicate — so the rule
    turned off first quietly came back on. An ordinary fact has no
    predicate and keeps the id it always had.
    """
    tail = f"\x00{predicate}" if predicate else ""
    return hashlib.sha256(
        f"{subject}\x00{normalize(text)}{tail}".encode("utf-8", "replace")
    ).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

def _load() -> list[dict]:
    try:
        with open(FACTS_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    rows = data.get("facts") if isinstance(data, dict) else data
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _share(path: Path) -> None:
    """Hand a freshly created store to the user that also reads it.

    `atomic_write` preserves an existing file's owner and cannot invent
    one for a file that did not exist, so a store first written by the
    panel (root) is root's — and the consolidator, the study watcher and
    the terminal all run as `claude`. Root can give a file away; the
    reverse is not true, which is why this happens on the way in rather
    than being noticed later as a permission error nothing reports.
    """
    uid, gid = atomic_write._lock_owner(path)
    if uid < 0:
        return                      # a dev checkout: one user owns everything
    try:
        if path.stat().st_uid == uid:
            return
        os.chown(path, uid, gid)
    except OSError:
        # Not root, or a filesystem that will not. The store is written
        # either way; what is lost is the other half being able to read
        # it, and there is nothing this can do about that here.
        pass


def writable() -> bool:
    """The store lives beside the document and never creates its directory.

    `findings_store.publish_state`'s rule: a dev checkout must not grow a
    stray `/config`, and neither may the suite, where the inbox is patched
    to a temp directory far more often than this file is. run.sh creates
    `/config/.brain/memory` before the panel starts, so on a real install
    the parent is always there and a missing one is exactly the checkout.
    """
    try:
        return FACTS_FILE.parent.is_dir()
    except OSError:
        return False


def _write(rows: list[dict]) -> None:
    if not writable():
        return
    existed = FACTS_FILE.exists()
    atomic_write.write_store(FACTS_FILE, {"facts": rows})
    if not existed:
        _share(FACTS_FILE)


def _locked():
    """This store's lock, read off the module attribute at call time.

    `knowledge_store._locked`'s reason exactly: every mutation here is a
    read-modify-write of one JSON file, they run on the panel's thread
    pool, and the consolidator and the study watcher are other processes
    reading the same path.
    """
    return atomic_write.locked(FACTS_FILE)


# ---------------------------------------------------------------------------
# Subjects
# ---------------------------------------------------------------------------

_SCAN: dict = {}


def _entity_scanner():
    """A *search* form of the repo's own entity-id pattern, or None.

    `ha_data.ENTITY_ID_RE` is the authority on what an entity id looks
    like and it is anchored, because everywhere else in the panel an id
    is validated rather than found. Here it has to be found inside a
    sentence, so the anchors become word boundaries and nothing else: a
    second spelling of the id grammar would be a second answer to "is
    that an entity", and the two would drift the day one moved.
    """
    found = _SCAN.get("re")
    if found is None:
        body = ha_data.ENTITY_ID_RE.pattern
        if body.startswith("^"):
            body = body[1:]
        if body.endswith("$"):
            body = body[:-1]
        found = re.compile(r"(?<![\w.])(?:" + body + r")(?![\w.])")
        _SCAN["re"] = found
    return found


def tag_subjects(text: str, *, known_entities=frozenset(),
                 areas: dict | None = None, person: str = "",
                 names: dict | None = None) -> list[str]:
    """Every subject one fact is about, deterministically.

    No model call, ever: this runs on the panel's minute tick over every
    queued line, and a model asked which entity a sentence is about would
    be a model call per fact to decide how to file a fact.

    Three passes and a fallback. Entity ids written out in the text are
    subjects (filtered by `known_entities` when the caller has a list —
    a sentence about "the light.kitchen automation" names a real entity,
    where `version.2` does not). An area whose NAME appears as whole
    words is `area:<id>`, because people write "the lounge" and not
    "area:lounge". A `person` given by the caller is `person:<id>`. And
    a fact about nothing in particular is about the `house`, which is
    what makes the core-facts half of a retrieval possible at all. One that
    calls a thing by its name (``names``, `fact_words.name_index`) is about
    that thing first and is still the house's, so it is told to the same
    runs as before and listed under what it names.
    """
    body = str(text or "")
    low = body.lower()
    out: list[str] = []

    def take(subject: str) -> None:
        if subject and subject not in out and len(out) < MAX_SUBJECTS:
            out.append(subject)

    scanner = _entity_scanner()
    if scanner is not None:
        for eid in scanner.findall(low):
            if known_entities and eid not in known_entities:
                continue
            if not known_entities and not entity_shaped(eid):
                # "69.98" and "automations.yaml" match the id grammar and
                # name nothing.
                continue
            take(eid[:MAX_SUBJECT])
    for area_id, name in (areas or {}).items():
        label = str(name or "").strip().lower()
        if not label:
            continue
        if re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", low):
            take(f"area:{area_id}"[:MAX_SUBJECT])
    if person:
        take(f"person:{person}"[:MAX_SUBJECT])
    if not out:
        for eid in fact_words.named_in(body, names or {}):
            take(eid[:MAX_SUBJECT])
        take("house")
    return out


# What a subject may be. A subject is a THING — an entity, a room, a
# person, a rule, or the house — and every one of them has a shape a test
# can check, because the alternative is what shipped: a decimal ("69.98")
# and a file name ("automations.yaml") both match the bare id grammar the
# scanner reads (`ha_data.ENTITY_ID_RE` allows a digit-only domain) and
# were filed as device-like chips nobody could make sense of.
#
#   * an entity id must look like one — a letters-and-underscores domain of
#     two characters or more, an object id that is not all digits and not a
#     file suffix — AND, where the registry the last checks pass saw is
#     known, be in it (the registry is the authority; the shape is only the
#     floor for when it cannot be asked);
#   * `area:` is resolved to the REAL area id (`resolve_area`), and dropped
#     when the area registry was readable and names no such room;
#   * `person:`, `check:` and `house` stay;
#   * anything else is dropped, and a fact left about nothing is about the
#     house — which is what "about nothing in particular" has always meant.
_SUBJECT_ENTITY_RE = re.compile(r"^[a-z][a-z_]*\.[a-z0-9_]+$")
FILE_SUFFIXES = frozenset((
    "yaml", "yml", "json", "jsonl", "py", "sh", "txt", "log", "md", "js",
    "css", "html", "htm", "db", "conf", "cfg", "ini", "toml", "xml", "csv",
    "jpg", "jpeg", "png", "gif", "svg", "mp3", "mp4", "wav", "bin", "bak",
    "tmp", "zip", "gz", "tar", "pem", "key", "crt", "service", "lock",
))
KEPT_PREFIXES = ("person:", "check:")


def entity_shaped(subject: str) -> bool:
    """Shaped like an entity id, and not like a number or a file name."""
    value = str(subject or "")
    if len(value) > MAX_SUBJECT or not _SUBJECT_ENTITY_RE.match(value):
        return False
    domain, obj = value.split(".", 1)
    if len(domain) < 2 or obj in FILE_SUFFIXES or obj.isdigit():
        return False
    return True


def _room_word(text: str) -> str:
    """A room's name as a person would compare two of them: case and
    punctuation folded, a trailing "room" dropped — `_room_key`'s rule, so
    the filing side and the display side agree about what is one room."""
    key = normalize(str(text or "").replace("_", " "))
    if key.endswith(" room") and len(key) > 5:
        key = key[:-5].strip()
    return key


def resolve_area(value: str, areas: dict | None,
                 aliases: dict | None = None) -> str | None:
    """The real area id ``value`` names, or None — or ``value`` itself when
    there is no area registry to ask (an unreadable registry is not a
    house with no rooms).

    Exact id first, then the area's name, then its aliases, each compared
    as `_room_word` compares them; the id spelled as words counts as a
    name too, because a run guessing `laundry_room` for the area `laundry`
    meant that room. Ties go to the first id in sorted order, so the same
    guess files under the same room every time.
    """
    value = str(value or "").strip()
    if not value:
        return None
    if not areas:
        return value
    if value in areas:
        return value
    want = _room_word(value)
    if not want:
        return None
    ordered = sorted(areas)
    for area_id in ordered:
        if _room_word(areas.get(area_id) or "") == want:
            return area_id
    for area_id in ordered:
        if _room_word(area_id) == want:
            return area_id
    for area_id in ordered:
        for alias in (aliases or {}).get(area_id) or ():
            if _room_word(alias) == want:
                return area_id
    return None


# What the memory pass writes for the person who was talking
# (`brain-memory-extract.py`'s prompt): it means the conversation's
# speaker, and is kept as written when the panel could not tell who.
SPEAKER_SUBJECT = "person:me"


def _person_slug(value: str) -> str:
    """A person's key as the person registry spells it: lower case, words
    joined by `_`, accents off ("Zoë Smith" and "zoe-smith" are `zoe_smith`)."""
    plain = unicodedata.normalize("NFKD", str(value or "").lower())
    return "_".join(re.findall(r"[a-z0-9]+", re.sub("[\u0300-\u036f]", "", plain)))


def resolve_person(subject: str, known_entities=frozenset(),
                   speaker: str = "") -> str:
    """One `person:<slug>` per spelling of one person, or "" for nothing.

    Writers spell a person three ways — the person entity's object id
    (`person:alex`), the name a run wrote (`person:Alex`), and the memory
    pass's `person:me` — and Knowledge listed each spelling as a person of
    its own (#2280). Only the SAME slug is folded: case and separators
    ("Sam", "sam" → `sam`). A single-word slug the registry does not list
    is the one registered person whose first word it is, when exactly one
    is; a multi-word slug the registry does not list stays as written,
    because "alex_jones" is not "alex_smith". `person:me` is the speaker
    (`speaker`, a `person.<slug>` entity id) when one is known, and stays
    `person:me` otherwise: a personal fact whose person was not recorded,
    which no rule may guess (`subject_word` names it so).
    """
    if str(subject or "").strip().lower() == SPEAKER_SUBJECT:
        speaker = str(speaker or "")
        if not speaker.startswith("person."):
            return SPEAKER_SUBJECT
        rest = speaker[len("person."):]
    else:
        rest = str(subject or "")[len("person:"):]
    slug = _person_slug(rest)
    if not slug:
        return ""
    people = {str(e)[len("person."):] for e in (known_entities or ())
              if str(e).startswith("person.")}
    if people and slug not in people and "_" not in slug:
        near = [p for p in people if p.split("_", 1)[0] == slug]
        if len(near) == 1:
            slug = near[0]
    return f"person:{slug}"[:MAX_SUBJECT]


def clean_subjects(subjects, *, known_entities=frozenset(),
                   areas: dict | None = None,
                   area_aliases: dict | None = None,
                   strict_entities: bool = True,
                   speaker: str = "") -> list[str]:
    """Only the subjects that are things, deduplicated, in order.

    ``strict_entities`` False keeps a well-shaped entity the registry does
    not list: the repair of stored rows uses it, because a fact about an
    entity the house has since lost is `reconcile`'s orphan rule to age
    out, and dropping its subject here would turn it into a house fact.
    A person is spelled one way (`resolve_person`), ``speaker`` being who
    `person:me` is.
    May return an empty list; the caller decides what nothing means.
    """
    out: list[str] = []
    known = known_entities or frozenset()
    for raw in subjects or ():
        subject = str(raw or "").strip()[:MAX_SUBJECT]
        keep = ""
        if subject == "house":
            keep = subject
        elif subject.startswith("person:"):
            keep = resolve_person(subject, known, speaker)
        elif subject.startswith(KEPT_PREFIXES):
            head, _, rest = subject.partition(":")
            keep = subject if rest.strip() else ""
        elif subject.startswith("area:"):
            area = resolve_area(subject[5:], areas, area_aliases)
            keep = f"area:{area}" if area else ""
        elif entity_shaped(subject):
            keep = subject if (not known or not strict_entities
                               or subject in known) else ""
        elif known and subject in known:
            # The registry says it is an entity whatever its shape.
            keep = subject
        if keep and keep not in out and len(out) < MAX_SUBJECTS:
            out.append(keep)
    return out


def subject_kind(subject: str) -> str:
    """`entity`, `area`, `person`, `check` or `house` — for the summary."""
    head = str(subject or "").split(":", 1)[0]
    if head in ("area", "person", "check"):
        return head
    return "house" if subject == "house" else "entity"


# ---------------------------------------------------------------------------
# What a fact says: whole words, names rather than registry ids
# ---------------------------------------------------------------------------

# A 32-character hex run is a device or config-entry id out of the
# registry, and a fact carrying one is a log line nobody can read. Not
# preceded by `.` or `_`, so the object id of an entity (`sensor.<hex>`)
# is left alone.
_HEX_ID_RE = re.compile(r"(?<![0-9A-Fa-f._])[0-9a-fA-F]{32}(?![0-9A-Fa-f_])")
SHORT_ID = 8
_ENDS_WHOLE = ".!?…)]\"'”’"


def _looks_cut(text: str) -> bool:
    """A text exactly at the cap that ends inside a word was sliced there.

    Every writer that capped its line used to slice at `MAX_TEXT`
    (`_clean_strings` caps a card's `learned` at the same 500), so a text
    of exactly that length ending on a letter is the slice's work rather
    than a sentence somebody finished — and the one shape of it that can be
    recognised after the fact."""
    return (len(text) >= MAX_TEXT and bool(text)
            and text[-1].isalnum() and text[-1] not in _ENDS_WHOLE)


def settle_text(text: str) -> str:
    """At most `MAX_TEXT`, ending on a sentence or a word with "…" when it
    was cut — `textclip.clip`, the one implementation of that."""
    text = str(text or "").strip()
    if len(text) > MAX_TEXT:
        return textclip.clip(text, MAX_TEXT)
    if _looks_cut(text):
        return textclip.clip(text, len(text) - 1)
    return text


def name_registry_ids(text: str, *, devices: dict | None = None,
                      entries: dict | None = None) -> str:
    """Every 32-hex registry id replaced by what it names, or shortened.

    A device id becomes the device's name and a config entry's id its
    title; one the registry cannot name keeps its first `SHORT_ID`
    characters and an ellipsis — enough to search a log for, and not 32
    characters of a sentence nobody can read."""
    def swap(match):
        raw = match.group(0)
        key = raw.lower()
        name = (devices or {}).get(key) or (entries or {}).get(key) or ""
        name = " ".join(str(name).split())
        return name if name else key[:SHORT_ID] + textclip.ELLIPSIS
    return _HEX_ID_RE.sub(swap, str(text or ""))


def clean_text(text: str, source: str = "", *, devices: dict | None = None,
               entries: dict | None = None) -> str:
    """What a fact is filed as. A person's own words (`KEEP_SOURCES`) are
    only ever cut at a boundary; everything else also has its registry ids
    named, because a machine's sentence is not anybody's wording to keep."""
    if str(source or "") not in KEEP_SOURCES:
        text = name_registry_ids(text, devices=devices, entries=entries)
    return settle_text(text)


def said_key(text: str) -> str:
    """The id of the LINE a fact was filed from (its normalised text,
    hashed), kept on the row so a fact whose text was cleaned or folded is
    still recognised as that line by the queue and the inbox's ✕."""
    return hashlib.sha256(normalize(text).encode("utf-8", "replace")
                          ).hexdigest()[:16]


MAX_SAID = 8


def _said_of(row: dict) -> set[str]:
    got = row.get("said")
    return {str(x) for x in got} if isinstance(got, list) else set()


# ---------------------------------------------------------------------------
# A fact about brAIn itself is not a fact about the house
# ---------------------------------------------------------------------------
#
# "brAIn's get_history tool fails because …", "the fix belongs in the
# add-on": a correction or a run's note saying brAIn's own code is broken
# was filed as a house fact and outlived the release that fixed it, so
# every run went on being told the add-on was broken. Every fact now
# carries the version it was filed under (`version`, off `ADDON_VERSION`,
# the variable run.sh exports and the panel already reports), and one
# judged to be about brAIn being broken (`about_brain`) expires once a
# newer version is running — even a correction, because a correction about
# brAIn's code is about brAIn and not about the house. A rule
# (`exception:`/`judgement:`) never expires this way: its lifetime is the
# person's to end.
#
# The judgement is conservative on purpose: the fact must say something is
# broken (`_BROKEN_RE`) AND be about brAIn — a subject that is one of the
# `brain` integration's own entities, or text that names brAIn, "the
# add-on", the MCP server or a snake_case tool (`_NAMES_BRAIN_RE`). Either
# half alone is a fact about the house: "the ESPHome add-on fails to
# compile" names another add-on, and "brAIn reads the hall sensor" breaks
# nothing.
_NAMES_BRAIN_RE = re.compile(
    r"\bbrain\b|\bthe add-?on\b|\bmcp\b|\b[a-z]+(?:_[a-z0-9]+)+ tool\b",
    re.I)
_BROKEN_RE = re.compile(
    r"\b(?:broken|breaks|fails?|failed|failing|failure|bugs?|buggy|"
    r"crash(?:es|ed|ing)?|doesn'?t work|does not work|not working|"
    r"misreads?|misreports?|returns? (?:the )?wrong|"
    r"fix belongs)\b", re.I)
_VERSION_RE = re.compile(r"^\s*v?(\d+(?:\.\d+)*)")


def current_version() -> str:
    """The add-on version this process runs, read at call time."""
    return str(os.environ.get("ADDON_VERSION") or "").strip()


def version_tuple(value) -> tuple | None:
    """`2.12.1` as (2, 12, 1); None for `dev` or anything unreadable —
    and an unreadable version is never "older", so nothing expires on it."""
    found = _VERSION_RE.match(str(value or ""))
    if not found:
        return None
    return tuple(int(p) for p in found.group(1).split("."))


def about_brain(text: str, subjects=(), self_entities=frozenset()) -> bool:
    """A fact saying brAIn's own code is broken (see above)."""
    body = str(text or "")
    if not _BROKEN_RE.search(body):
        return False
    if any(s in (self_entities or ()) for s in subjects or ()):
        return True
    return bool(_NAMES_BRAIN_RE.search(body))


def outlived(row: dict, current: str | None = None) -> bool:
    """A fact about brAIn being broken, filed under an older version than
    the one running now."""
    if not row.get("about_brain"):
        return False
    predicate = str(row.get("predicate") or "")
    if predicate.startswith((EXCEPTION_PREFIX, "judgement:")):
        return False
    filed = version_tuple(row.get("version"))
    running = version_tuple(current if current is not None
                            else current_version())
    return bool(filed and running and running > filed)


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def _clean_confidence(value) -> float:
    if isinstance(value, str):
        return CONFIDENCE_WORDS.get(value.strip().lower(), DEFAULT_CONFIDENCE)
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return DEFAULT_CONFIDENCE


def _day(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ts))


def add(text: str, *, subject: str = "", source: str = "panel",
        confidence=DEFAULT_CONFIDENCE, run_id: str = "", predicate: str = "",
        expires: str = "", ts: float | None = None,
        extra_subjects=(), about: str = "", finding_key: str = "",
        near_dedupe: bool = False, said: str = "",
        brain_fact: bool | None = None,
        keyed: bool = False, unverified: bool = False,
        person_said: bool = False,
        explained=None, record: bool = False,
        cause: str = "", heard_as: dict | None = None, said_words: str = "",
        ) -> tuple[dict | None, bool]:
    """Record one fact. Returns ``(fact, created)``.

    A re-add is not a second fact: the id is the subject plus the
    normalised text (plus the predicate, for an exception), so the same
    claim from the same subject refreshes `ts` and `observed` — it is
    still true today — and keeps the `first_seen` it already had, which
    is the date that says how long this house has been like this.

    ``near_dedupe`` widens "the same claim" to a paraphrase of it, and to a
    newer reading of the same state, and is what the inbox sweep asks for
    (`_folds`): the newest wording wins and the older row is folded into
    it, keeping the earliest `first_seen` and a short `folded` provenance
    list — a person reading the list wants the current sentence, and "how
    long has this been true" is the first sighting's.

    ``about`` and ``finding_key`` ride only on an exception: the report a
    Wrong was pressed on, so a prompt reading the rule can say what it was
    about, and that report's settled-ledger key, so the press that puts the
    report back in play can also take the rule away.

    ``explained`` rides only on an exception too: the ``[low, high]`` of a
    reading the Wrong explained (`checks._util.explained_range`), so the
    rule holds only while the reading stays in it (`House._applies_now`).

    ``said`` is the queued line this fact came from, when cleaning changed
    its text (`said_key`); ``brain_fact`` is the caller's judgement of
    `about_brain` (computed from the text alone when not given). Every row
    is stamped with the `version` it was filed under.

    ``cause`` rides only on an exception too: the one cause a Wrong was
    given about (a check's `cause` on its row, #1664), so the rule holds for
    that cause alone. It is part of the id, so two causes answered on one
    thing in the same words are two rules.

    ``keyed`` marks a fact a producer keeps one of per ``predicate``
    (`replace_keyed`): its totals change, so its text — and its id — moves
    with every run, and the predicate is what names the row it replaces.

    ``record`` marks the record of something done (a suggestion accepted,
    a chore marked done) rather than a fact about the house: Knowledge
    keeps it in a group of its own (`is_record`, #1565).

    ``heard_as`` is the `{heard, name}` of a corrected name (`heard_pair`),
    and ``said_words`` what a person typed when the text is the sentence made
    of it, which Knowledge shows as where the fact came from.

    ``unverified`` files text from outside brAIn's own judgement (another
    add-on, an automation, a web page, a file, a tool's output — plan 2.3,
    `memory_history.provenance`): the row is marked, is never a core fact
    (`_is_core`), never replaces or folds away a row already held, and is
    said with "(unverified)" wherever it is read. ``person_said`` is the
    other side: a person's own words, which clear the mark on a row they
    corroborate — the same claim about the same subject (`_corroborate`).
    Nobody presses to confirm anything (the plan's section 0); a person
    saying the same thing later is the confirmation.
    """
    text = settle_text(text)
    if not text or not writable():
        return None, False
    subject = str(subject or "house").strip()[:MAX_SUBJECT] or "house"
    predicate = str(predicate or "").strip()[:MAX_PREDICATE]
    now = time.time() if ts is None else float(ts)
    subjects: list[str] = [subject]
    for extra in extra_subjects or ():
        extra = str(extra or "").strip()[:MAX_SUBJECT]
        if extra and extra not in subjects and len(subjects) < MAX_SUBJECTS:
            subjects.append(extra)
    cause = str(cause or "").strip()[:MAX_TEXT] \
        if _is_exception_predicate(predicate) else ""
    key = fact_id(subject, text, (predicate + (f"\x00{cause}" if cause else ""))
                  if _is_exception_predicate(predicate) else "")
    said_keys = [said_key(text)]
    if said and said_key(said) not in said_keys:
        said_keys.append(said_key(said))
    if brain_fact is None:
        brain_fact = about_brain(text, subjects)
    version = current_version()
    with _locked():
        rows = _load()
        same = None
        for row in rows:
            if row.get("id") == key:
                same = row
                break
        folds: list[dict] = []
        if same is None and near_dedupe and not predicate:
            twin = near_duplicate(rows, text, subjects)
            if twin is not None and (unverified or (
                    not _foldable(twin) and not (
                        memory_history.is_owner_source(source)
                        and _claim_tokens(twin.get("text", ""))
                        != _claim_tokens(text)))):
                # A person's sentence is never replaced by a paraphrase of
                # it; the paraphrase is a sighting of what they said — unless
                # the owner is the one saying it again with a word changed,
                # which may be the correction and is kept beside it. And
                # unverified text never rewrites a row already held — that
                # is the injection this mark exists to stop.
                same = twin
            elif not unverified:
                folds = _folds(rows, text, subjects, twin)
        if person_said:
            _corroborate(rows, text, subjects, source, skip=same)
        if same is not None:
            row = same
            row["ts"] = max(int(now), int(row.get("ts") or 0))
            row["observed"] = _day(max(now, float(row.get("ts") or 0)))
            # A later sighting may know more than the first did —
            # a run id, an expiry, a tighter subject list — and may
            # not know less: an empty field is not a correction.
            if run_id:
                row["run_id"] = str(run_id)[:64]
            if predicate:
                row["predicate"] = predicate
            if expires:
                row["expires"] = str(expires)[:10]
            if about:
                row["about"] = str(about)[:MAX_TEXT]
            if finding_key:
                row["finding_key"] = str(finding_key)[:MAX_TEXT]
            if explained and predicate:
                row["explained"] = list(explained)
            if version:
                row["version"] = version[:32]
            if brain_fact:
                row["about_brain"] = True
            if keyed:
                row["keyed"] = True
            if record:
                row["record"] = True
            if heard_as:
                row["heard_as"] = heard_as
            if said_words:
                row["said_words"] = str(said_words)[:MAX_TEXT]
            if person_said and row.get("unverified"):
                row.pop("unverified", None)
                row["corroborated"] = str(source or "person")[:32]
            kept_said = list(_said_of(row) | set(said_keys))
            row["said"] = sorted(kept_said)[:MAX_SAID]
            # Seen again is seen again, whatever the reconcile last said:
            # a fact somebody re-teaches is pending until the consolidator
            # has had its say about it a second time.
            row.pop("gone_since", None)
            if memory_history.is_owner_source(source):
                # The owner saying it again is what it is now; a study
                # reading an old automation is not.
                row.pop("superseded_by", None)
            for extra in subjects:
                kept = row.get("subjects")
                if not isinstance(kept, list):
                    kept = [row.get("subject") or subject]
                if extra not in kept and len(kept) < MAX_SUBJECTS:
                    kept.append(extra)
                row["subjects"] = kept
            _write(rows)
            return dict(row), False
        entry = {
            "id": key,
            "subject": subject,
            "subjects": subjects,
            "predicate": predicate,
            "text": text,
            "source": str(source or "panel")[:32],
            "confidence": _clean_confidence(confidence),
            "observed": _day(now),
            "ts": int(now),
            "first_seen": int(now),
            "run_id": str(run_id or "")[:64],
            "expires": str(expires or "")[:10],
            "said": sorted(set(said_keys))[:MAX_SAID],
        }
        if version:
            entry["version"] = version[:32]
        if brain_fact:
            entry["about_brain"] = True
        if keyed:
            entry["keyed"] = True
        if record:
            entry["record"] = True
        if unverified and not person_said:
            entry["unverified"] = True
        if about:
            entry["about"] = str(about)[:MAX_TEXT]
        if finding_key:
            entry["finding_key"] = str(finding_key)[:MAX_TEXT]
        if explained and predicate:
            entry["explained"] = list(explained)
        if cause:
            entry["cause"] = cause
        if heard_as:
            entry["heard_as"] = heard_as
        if said_words:
            entry["said_words"] = str(said_words)[:MAX_TEXT]
        if folds:
            _absorb(entry, folds)
            gone = {id(r) for r in folds}
            rows = [r for r in rows if id(r) not in gone]
        rows.append(entry)
        _write(_prune(rows))
    return dict(entry), True


# How much of the shorter claim a person's sentence must share with an
# unverified row to be saying the same thing about it. Looser than the
# near-dedupe bar on purpose: corroboration is somebody stating the claim in
# their own words, not a rewording of the same sentence.
CORROBORATE_SHARE = 0.5
CORROBORATE_MIN_TOKENS = 2


def _corroborate(rows: list[dict], text: str, subjects, source: str,
                 skip: dict | None = None) -> int:
    """Clear the unverified mark on rows a person's words confirm.

    Same subject (any of them; `house` only matches `house`), the same
    negation, and `CORROBORATE_SHARE` of the shorter claim's words. Called
    under the store's lock with the rows about to be written.
    """
    # Stemmed words (`memory_history.tokens`, the memory check's own), so
    # "sprays … Sundays" and "spray … every Sunday" are one claim; the
    # negation guard reads the plain words, which keep "not" and "never".
    mine = memory_history.tokens(text)
    negated = _negations_in(text)
    if len(mine) < CORROBORATE_MIN_TOKENS:
        return 0
    wanted = set(subjects or ())
    cleared = 0
    for row in rows:
        if row is skip or not row.get("unverified"):
            continue
        if not (wanted & set(_subjects_of(row))):
            continue
        theirs = memory_history.tokens(row.get("text", ""))
        if len(theirs) < CORROBORATE_MIN_TOKENS:
            continue
        if negated != _negations_in(row.get("text", "")):
            continue
        common = len(mine & theirs)
        if common < CORROBORATE_MIN_TOKENS:
            continue
        if common / min(len(mine), len(theirs)) >= CORROBORATE_SHARE:
            row.pop("unverified", None)
            row["corroborated"] = str(source or "person")[:32]
            cleared += 1
    return cleared


def replace_keyed(source: str, facts, *, ts: float | None = None) -> int:
    """A producer's whole set of keyed facts, replacing the set it wrote last.

    For a figure that changes — a season's totals — a fact per run would be
    a pile of old totals, each still "true when it was said". So a producer
    hands over everything it knows now, one fact per ``predicate``: each is
    `add`ed (same text refreshes the row it already has), and every keyed
    row of that ``source`` not in this set goes. Each fact is a dict with
    ``text`` and ``predicate`` and optionally ``subject``,
    ``extra_subjects``, ``expires`` and ``confidence``. Returns how many
    are now in the store. A producer that could not look must not call
    this: an empty set says there is nothing.
    """
    source = str(source or "").strip()[:32]
    if not source or not writable():
        return 0
    kept: set[str] = set()
    for fact in facts or ():
        if not isinstance(fact, dict) or not str(fact.get("predicate") or ""):
            continue
        row, _created = add(
            str(fact.get("text") or ""), subject=str(fact.get("subject") or ""),
            source=source, predicate=str(fact["predicate"]),
            expires=str(fact.get("expires") or ""),
            extra_subjects=fact.get("extra_subjects") or (),
            confidence=fact.get("confidence", 0.9), ts=ts, keyed=True,
            brain_fact=False)
        if row:
            kept.add(str(row.get("id")))
    with _locked():
        rows = _load()
        left = [r for r in rows if not (
            r.get("keyed") and str(r.get("source") or "") == source
            and str(r.get("id")) not in kept)]
        if len(left) != len(rows):
            _write(left)
    return len(kept)


def _is_exception_predicate(predicate: str) -> bool:
    return str(predicate or "").startswith(EXCEPTION_PREFIX)


# What makes two sentences one fact, for the inbox sweep. Deliberately a
# lexical test and never a model: it runs on the minute over every queued
# line (`tag_subjects`' reason). The bar is high and the floor is real,
# because the failure in the other direction is worse than a duplicate —
# two claims merged into one is a claim the store no longer holds.
NEAR_DUP_SHARE = 0.8
NEAR_DUP_MIN_TOKENS = 3
# Words the overlap stoplist drops that a SAME-FACT test may not: "the
# porch light is on a timer" and "the porch light is not on a timer" share
# every content word and say opposite things.
_NEGATIONS = frozenset((
    "not", "no", "never", "nor", "without", "cannot", "t", "isn", "aren",
    "wasn", "weren", "don", "doesn", "didn", "won", "can", "shouldn",
    "mustn", "off",
    "nicht", "kein", "keine", "pas", "jamais", "nunca", "niet", "geen",
    "inte", "ikke", "não", "nie", "не", "нет", "ни", "без", "ні", "δεν",
    "δε", "μην", "לא", "אין", "لا", "ليس", "غير",
))
# The same where it is found in the text and not as a token: scripts with no
# space around the word, or whose vowel signs `normalize` takes out.
_NEGATED_RE = re.compile("[不没沒無无未]|ない|ません|않|없|못|안 |ไม่|नहीं")


def _negations_in(text: str) -> set[str]:
    return (_claim_tokens(text) & _NEGATIONS) | set(
        _NEGATED_RE.findall(str(text or "")))


def _claim_tokens(text: str) -> set[str]:
    return {w for w in normalize(text).split()
            if w and (w not in _STOPWORDS or w in _NEGATIONS)}


def near_duplicate(rows: list[dict], text: str,
                    subjects: list[str]) -> dict | None:
    """The row this sentence is a rewording of, or None.

    Same subject (any of them), no predicate, and a Jaccard overlap of the
    claim's own words (two answers filed the same way are not one claim) at
    `NEAR_DUP_SHARE` or better — with negations kept as words, because a
    dedupe that read "is" and "is not" as the same sentence would merge a
    fact into the correction that replaced it. Short sentences are never
    merged: three words in common is most of a four-word sentence and none
    of its meaning.
    """
    mine = _claim_tokens(fact_words.claim_of(text))
    if len(mine) < NEAR_DUP_MIN_TOKENS:
        return None
    wanted = set(subjects)
    best, best_share = None, 0.0
    for row in rows:
        if row.get("predicate"):
            continue
        if not (wanted & set(_subjects_of(row))):
            continue
        theirs = _claim_tokens(fact_words.claim_of(row.get("text", "")))
        if len(theirs) < NEAR_DUP_MIN_TOKENS:
            continue
        # The negation guard is a hard one: if one sentence negates and
        # the other does not, they are not the same claim at any overlap.
        if (mine & _NEGATIONS) != (theirs & _NEGATIONS):
            continue
        share = len(mine & theirs) / len(mine | theirs)
        if share >= NEAR_DUP_SHARE and share > best_share:
            best, best_share = row, share
    return best


MAX_FOLDED = 5


def _foldable(row: dict) -> bool:
    """May this row be folded away into a newer one? Never something a
    person said (`KEEP_SOURCES`), never a rule or any other row carrying a
    predicate (an exception, a judgement, an occasion), never an occasion
    by source either."""
    if str(row.get("source") or "") in KEEP_SOURCES + ("occasion",):
        return False
    return not str(row.get("predicate") or "")


def _entity_set(subjects) -> set[str]:
    return {s for s in subjects or () if subject_kind(s) == "entity"}


def _folds(rows: list[dict], text: str, subjects: list[str],
           twin: dict | None) -> list[dict]:
    """The older rows a new fact replaces: its paraphrase (`twin`, already
    found by `near_duplicate`) and every older state reading about the
    same entities when the new fact is a state reading too.

    Deterministic and conservative, `near_duplicate`'s trade: the
    superseded row's entity subjects must all be the new fact's, so a
    reading about the freezer never folds away a reading about the freezer
    AND the garage door, and nothing `_foldable` refuses is ever taken.
    The Knowledge tab's Clean up is still where a judgement call goes.
    """
    out: list[dict] = []
    if twin is not None and _foldable(twin):
        out.append(twin)
    mine = _entity_set(subjects)
    if not mine or not is_state_reading(text):
        return out
    recovered = is_recovery(text)
    for row in rows:
        if any(row is o for o in out) or not _foldable(row):
            continue
        theirs = _entity_set(_subjects_of(row))
        if not theirs or not theirs <= mine:
            continue
        older = row.get("text", "")
        if not is_state_reading(older):
            continue
        # A recovery answers every older reading of the thing; a new
        # fault answers only an older recovery. Two faults about one
        # device (a low battery, then unavailable) can both be true, and
        # only a paraphrase folds one of those into the other.
        if recovered or is_recovery(older):
            out.append(row)
    return out


def _absorb(entry: dict, folds: list[dict]) -> None:
    """The new row inherits what the older ones knew: the earliest
    sighting, the lines they were filed from, and a short provenance list
    naming what was folded into it."""
    first = min([int(entry.get("first_seen") or entry.get("ts") or 0)]
                + [int(r.get("first_seen") or r.get("ts") or 0) for r in folds
                   if int(r.get("first_seen") or r.get("ts") or 0) > 0])
    entry["first_seen"] = first
    said = set(entry.get("said") or [])
    folded = list(entry.get("folded") or [])
    for row in folds:
        said |= _said_of(row) | {said_key(row.get("text", ""))}
        folded.extend(row.get("folded") or [])
        folded.append({"id": str(row.get("id") or ""),
                       "source": str(row.get("source") or ""),
                       "observed": str(row.get("observed") or ""),
                       "run_id": str(row.get("run_id") or "")})
    entry["said"] = sorted(said)[:MAX_SAID]
    entry["folded"] = folded[-MAX_FOLDED:]


def _prune(rows: list[dict]) -> list[dict]:
    """What is least worth keeping first — replaced, then left out of the
    document, then oldest — and never something the owner taught before
    something an analyst discovered.

    The cap exists so a store cannot grow without bound; what it must not
    do is quietly restore a rule the homeowner turned off, which is what
    dropping an `exception:` fact or a correction does.
    """
    if len(rows) <= MAX_FACTS:
        return rows
    def protected(row: dict) -> bool:
        return (str(row.get("source") or "") in KEEP_SOURCES
                or str(row.get("predicate") or "").startswith(EXCEPTION_PREFIX))
    keep = [r for r in rows if protected(r)]
    rest = sorted((r for r in rows if not protected(r)),
                  key=lambda r: (memory_history.is_owner_source(r.get("source")),
                                 not fact_recall.superseded(r),
                                 fact_recall.standing(r),
                                 int(r.get("ts") or 0)))
    room = max(0, MAX_FACTS - len(keep))
    kept = set(id(r) for r in keep) | set(id(r) for r in rest[len(rest) - room:]
                                          if room)
    # The original order is what the file has always been in, so the cap
    # takes rows out of it rather than re-sorting somebody's store.
    return [r for r in rows if id(r) in kept][-MAX_FACTS:]


def forget(fact_key: str) -> bool:
    """Drop one fact. The ✕ on the House view, and nothing else.

    Unlike `knowledge_store`, this store is not a dedup index — nothing
    re-announces a fact because it left here — so a row somebody has
    looked at and disagreed with may go. What it does NOT do is edit
    `memory.md`: a line already in the document is edited out of the
    document, which is the same admission the inbox's ✕ makes.
    """
    with _locked():
        rows = _load()
        kept = [r for r in rows if r.get("id") != fact_key]
        if len(kept) == len(rows):
            return False
        _write(kept)
    return True


def forget_ids(keys) -> int:
    """Drop every fact named. What an undo token carries back.

    A rule written by a Wrong press is an effect of that press, and the
    toast's Undo promises to put back every effect of an ending — the
    row, the settled key, the memory line and, since 2.2, this. Returns
    how many went, because a caller that cannot tell "gone" from "never
    there" cannot say which happened.
    """
    wanted = {str(k) for k in keys or () if k}
    if not wanted:
        return 0
    with _locked():
        rows = _load()
        kept = [r for r in rows if str(r.get("id") or "") not in wanted]
        if len(kept) == len(rows):
            return 0
        _write(kept)
    return len(rows) - len(kept)


# How long a fact is kept past the last day it was true on: nothing reads
# one that has ended, and only a full store ever dropped any.
ENDED_DAYS = 30


def forget_ended(now: float | None = None) -> int:
    """Drop what ended over `ENDED_DAYS` ago. Never a person's own words,
    and never a rule."""
    now = time.time() if now is None else float(now)
    line = _day(now - ENDED_DAYS * 86400)
    return forget_ids(
        r.get("id") for r in _load()
        if r.get("expires") and str(r["expires"]) < line
        and str(r.get("source") or "") not in KEEP_SOURCES
        and not memory_history.is_owner_source(r.get("source"))
        and not _is_exception_predicate(r.get("predicate")))


def forget_exceptions(finding_key: str) -> int:
    """Drop the rules a Wrong press on this report wrote.

    "Let brAIn raise it again" holds the report's settled key and nothing
    else — the row is long gone — so the rule is found by the key it was
    written under. Without this the press released the wording and left
    the rule muting the very check it was asking to hear from.
    """
    key = str(finding_key or "").strip()
    if not key:
        return 0
    with _locked():
        rows = _load()
        kept = [r for r in rows
                if not (_is_exception_predicate(r.get("predicate"))
                        and str(r.get("finding_key") or "") == key)]
        if len(kept) == len(rows):
            return 0
        _write(kept)
    return len(rows) - len(kept)


def forget_text(text: str, source: str = "") -> int:
    """Drop the facts one queued line became. The inbox's own ✕.

    The line's id is its source and its text (`server._inbox_id`), so the
    fact it was filed as is found the same way: the same normalised
    sentence from the same writer, under whatever subject the tagger gave
    it. An exception is never matched — it did not come out of the inbox.
    """
    key = normalize(text)
    if not key:
        return 0
    source = str(source or "")
    line = said_key(text)
    with _locked():
        rows = _load()
        kept = [r for r in rows
                if _is_exception_predicate(r.get("predicate"))
                or (normalize(r.get("text", "")) != key
                    and line not in _said_of(r))
                or (source and str(r.get("source") or "") != source)]
        if len(kept) == len(rows):
            return 0
        _write(kept)
    return len(rows) - len(kept)


# A `FORGET:` line names content rather than quoting a row, so it is
# matched the way the consolidator is told to match it — "the matching
# content, including rewordings of it" — and the bar is the share of the
# REQUEST's words a fact must carry. One word is too little to stand on:
# "brain memory forget fridge" is not a request to forget every fact that
# mentions one, so a single-word request only takes an exact match.
FORGET_SHARE = 0.8
FORGET_MIN_TOKENS = 2


def forget_matching(request: str) -> int:
    """Drop the facts a `FORGET:` line asks to have removed.

    `brain memory forget` reached the document and nothing else, so the
    runs reading this store went on asserting — under "do not contradict
    them" — exactly what somebody had asked brAIn to stop believing.
    Exceptions are included: a person asking brAIn to forget something it
    was told is asking about the telling, whatever shape it was stored in.
    """
    want = _claim_tokens(request)
    exact = normalize(request)
    if not exact:
        return 0
    with _locked():
        rows = _load()
        kept = []
        for row in rows:
            text = row.get("text", "")
            if normalize(text) == exact:
                continue
            if len(want) >= FORGET_MIN_TOKENS:
                theirs = _claim_tokens(text)
                if (want & _NEGATIONS) == (theirs & _NEGATIONS) and \
                        len(want & theirs) / len(want) >= FORGET_SHARE:
                    continue
            kept.append(row)
        if len(kept) == len(rows):
            return 0
        _write(kept)
    return len(rows) - len(kept)


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def _expired(row: dict, now: float) -> bool:
    if outlived(row):
        # A fact about brAIn being broken, filed under an older release
        # than the one running (`outlived`): the bug it describes is the
        # previous version's, and no run should be told it as true.
        return True
    stamp = str(row.get("expires") or "")
    if not stamp:
        return False
    return stamp < _day(now)


def _tokens(text: str) -> set[str]:
    return {w for w in normalize(text).split() if w and w not in _STOPWORDS}


def _subjects_of(row: dict) -> list[str]:
    got = row.get("subjects")
    if isinstance(got, list) and got:
        return [str(s) for s in got if s]
    return [str(row.get("subject") or "house")]


def _score(row: dict, now: float) -> float:
    """Confidence, aged. A fact stated last week outranks the same fact
    stated in March; a fact nobody is sure of never outranks one they are.

    Halves over a year, which is slow on purpose: these are supposed to
    be durable, and a decay fast enough to matter would be a store that
    forgets what the house is like over a quiet summer.
    """
    age_days = max(0.0, (now - float(row.get("ts") or 0)) / 86400.0)
    return _clean_confidence(row.get("confidence")) * (0.5 ** (age_days / 365.0))


def _question_terms(query: str) -> set[str]:
    """The words of a question worth looking for, or all of them when it is
    made of nothing else."""
    terms = _tokens(query)
    return fact_words.fold(
        {t for t in terms if t not in memory_history.STOPWORDS} or terms)


def _asked_of(row: dict) -> set[str]:
    """A fact's words, as `_question_terms` has the question's."""
    return fact_words.fold(_tokens(row.get("text", "")))


def recall(query: str = "", subject: str = "", subjects=(), limit: int = 20,
           now: float | None = None, used: bool = False) -> list[dict]:
    """The facts most likely to answer this, ranked and deterministic.

    Exact subject matches first — somebody asking about one entity wants
    that entity — then how much of the question a fact carries, weighed by
    how telling each word is and by the fact's standing in the document
    (`fact_recall`), then confidence aged by recency. A fact something has
    replaced comes after every other, still carrying ``superseded_by``, and
    a newer statement of a claim before the older one. Ties break on the
    stamp and then on the id, so two identical questions get the identical
    answer: a ranking that depends on dict order is a prompt that changes
    under a run for no reason.

    ``used`` says a run or a conversation is being told these, which is what
    a row's last use is (`fact_recall.used`); the panel's own pages leave it out.
    """
    now = time.time() if now is None else float(now)
    wanted = {str(s) for s in ([subject] if subject else []) + list(subjects) if s}
    live = [(row, _asked_of(row)) for row in _load()
            if _live_for_retrieval(row, now)]
    question = fact_recall.Question(_question_terms(query), [w for _r, w in live])
    scored: list[tuple] = []
    for row, words in live:
        exact = 1 if (wanted & set(_subjects_of(row))) else 0
        if (wanted or question.terms) and not exact \
                and not question.answered_by(words):
            # A fact with one everyday word of the question in it is not an
            # answer to it, and padding a recall with unrelated facts is how
            # a model comes to cite one.
            continue
        scored.append((*_rank(row, words, question, now, exact), row))
    scored.sort(key=lambda item: item[:-1])
    limit = max(1, int(limit or 20))
    ranked = [item[-1] for item in scored]
    if question.terms:
        ranked = fact_recall.newest_claim_first(ranked, limit * 2,
                                                question.terms)

    out: list[dict] = []
    per_subject: dict[str, int] = {}
    for row in ranked:
        head = str(row.get("subject") or "house")
        # A keyed fact is one row per key by construction (`replace_keyed`),
        # so its key is what the cap counts: nine crops' totals under one
        # sensor are nine things, not one busy subject.
        cap = (f"{head}\x00{row['predicate']}"
               if row.get("keyed") and row.get("predicate") else head)
        if head not in wanted:
            if per_subject.get(cap, 0) >= PER_SUBJECT_CAP:
                continue
            per_subject[cap] = per_subject.get(cap, 0) + 1
        out.append(dict(row))
        if len(out) >= limit:
            break
    if used:
        _note_used(out, now)
    return out


def _rank(row: dict, words: set[str], question, now: float,
          exact: int = 0) -> tuple:
    """Where a fact comes among the others, best first (see `recall`)."""
    worth = fact_recall.standing(row)
    return (fact_recall.superseded(row), -exact,
            -question.relevance(words) * worth, -_score(row, now) * worth,
            -int(row.get("ts") or 0), str(row.get("id") or ""))


# When a run or a conversation was last told each fact (`fact_recall.used`).
USED_FILE = Path(os.environ.get(
    "BRAIN_FACTS_USE_FILE", str(FACTS_FILE.parent / "facts-used.json")))


def _note_used(rows, now: float) -> None:
    if writable():
        fact_recall.note_used(USED_FILE, rows, now, MAX_FACTS)


# The Knowledge tab's browser. `recall` is the wrong reader for a person:
# it ranks for a model, caps three rows per subject so one busy sensor
# cannot fill a prompt, and drops anything with no word in common with the
# query — right for a prompt and the reason the tab could show a couple of
# hundred rows of a store holding two thousand, in an order nobody could
# name. A person wants every row, searchable, in an order they chose.
BROWSE_SORTS = ("newest", "oldest", "subject", "certain")
BROWSE_KINDS = ("house", "area", "entity", "person", "rule", "unwatched",
                "records")
# The groups listed only under their own chip, never under All: what brAIn
# keeps by itself (#1565), and what a Wrong or a Stop watching press set —
# a rule about what brAIn reports, read off the row's `exception:`
# predicate, not a fact about the house. As rows of All they read as a log
# of reports marked wrong and pushed the house's facts off the first screen
# (#1741).
OWN_VIEW_GROUPS = frozenset({"records", "rule", "unwatched"})
BROWSE_MAX = 200

# What the browser keeps out of every list but its own (#1565): rows brAIn
# keeps by itself, which nobody would say it "knows" about the house. A
# producer's figures (`keyed`: a season's totals, rewritten as they move),
# the Resident's own scorecard sentence (`CALIBRATION_PREDICATE`, the same
# string as `outcomes.CALIBRATION_PREDICATE`, copied so this module imports
# nothing more), and the record of something done (`record`, set by the writer: a suggestion accepted, a
# chore marked done). Rows filed before `record` existed are known by the
# opening brAIn's own templates gave them, from those writers alone
# (`proposals.memory_line`, the "done" ending in `server`): nothing a person
# typed is read for words.
CALIBRATION_PREDICATE = "judgement:calibration"
# Writers whose every row is brAIn's own: an insight card's or a
# milestone's discoveries and feedback on a card (`_submit_memory`'s
# default `insights`), and what a fix changed (`fix`). Their rows are
# records whatever they say, read by who wrote them (#1565).
MACHINE_SOURCES = frozenset({"insights", "fix"})
RECORD_SOURCES = frozenset({"homeowner"})
RECORD_LEADS = ("Asked brAIn for an automation and accepted it: ",
                "Accepted brAIn's suggestion: ",
                "Fixed by the homeowner on ")
# Who a person is when a fact came from them: they typed it, answered,
# confirmed or corrected (`memory_history.PERSON_SOURCES`), or pressed a
# feedback button. Their rows open the default list (#1565).
TAUGHT_SOURCES = (memory_history.PERSON_SOURCES - {"terminal-forget"}) | {"feedback"}


def is_record(row: dict) -> bool:
    """Whether a row is one brAIn keeps by itself rather than something it
    was taught or found about the house (see `RECORD_LEADS`). Never
    raises: a row this cannot read is an ordinary fact."""
    try:
        if row.get("keyed") is True or row.get("record") is True:
            return True
        if str(row.get("predicate") or "") == CALIBRATION_PREDICATE:
            return True
        if str(row.get("source") or "") in MACHINE_SOURCES:
            return True
        return (str(row.get("source") or "") in RECORD_SOURCES
                and str(row.get("text") or "").startswith(RECORD_LEADS))
    except Exception:  # noqa: BLE001 — a bad row is listed, never fatal
        return False


def _group_of(row: dict) -> str:
    """The browser's group for a row: ``records`` for one brAIn keeps by
    itself, else what the row is about (`_kind_of`)."""
    return "records" if is_record(row) else _kind_of(row)


def app_subject(subject: str) -> str:
    """The app a subject belongs to ("minecraft" for `minecraft:companion`),
    or "" for a subject that is part of the house. An entity id never holds
    a colon, and `area:`, `person:` and `check:` are the house's own; any
    other `<app>:` prefix is a sibling add-on's world (a game, a garden),
    which the browser names by its app and lists after the house (#1301)."""
    subject = str(subject or "")
    head, sep, rest = subject.partition(":")
    if not sep or not rest or head in ("area", "person", "check") or "." in head:
        return ""
    return head


def subject_word(subject: str, names: dict | None = None) -> str:
    """What a person calls a subject nobody named in `names`: a person by
    their name ("person:alex" → "Alex", or the person entity's name), a check
    by its plain name, an app's subject by its app ("Minecraft"). "" for the
    house and for an id with nothing better to say (#1301: chips read
    `minecraft:companion` and `alex`)."""
    subject = str(subject or "")
    names = names or {}
    if subject == SPEAKER_SUBJECT:
        # Said by somebody whose person was not recorded (a terminal, a
        # chat the panel could not tell): said so, never "Me" (#2280).
        return "Someone, not recorded who"
    if subject.startswith("person:"):
        slug = subject[7:].strip()
        named = names.get(f"person.{slug.replace(' ', '_')}")
        if named:
            return str(named)
        return " ".join(w[:1].upper() + w[1:]
                        for w in slug.replace("_", " ").split())
    if subject.startswith("check:"):
        return plain_words.producer_name(subject)
    app = app_subject(subject)
    return plain_words.words_of(app) if app else ""


def _kind_of(row: dict) -> str:
    """What a row is about, as the browser's filter chips name it.

    A rule somebody set by pressing Wrong is its own kind whatever entity
    it is about: those are the rows that change what brAIn does, and the
    ones a person most needs to be able to find and undo.
    """
    predicate = str(row.get("predicate") or "")
    # A rule about every check on a thing ("Stop watching", or a reason
    # read as "anything about it") is the list of what brAIn does not
    # watch, kept apart so it is one place to find and undo.
    if predicate in (EXCEPTION_PREFIX + "*", EXCEPTION_PREFIX + "retired",
                     EXCEPTION_PREFIX + "broken"):
        # And the owner's typed answer that it is not in use or broken
        # (`checks._util.SET_ASIDE_RULES`), which reaches every check too.
        return "unwatched"
    if predicate.startswith(EXCEPTION_PREFIX):
        return "rule"
    subject = str(row.get("subject") or "house")
    if app_subject(subject):
        # A game's or a garden's fact is not a device of the house: it is
        # listed under All and never counted under Devices.
        return "other"
    kind = subject_kind(subject)
    return "area" if kind == "check" else kind


# How many subjects the browser's room-and-device list carries. A house
# with more than this many things anybody has said something about is
# searched rather than scrolled.
SUBJECT_FACET_MAX = 400


def browse(*, query: str = "", kind: str = "", source: str = "",
           subject: str = "", sort: str = "newest", offset: int = 0,
           limit: int = 50, names: dict | None = None,
           subject_areas: dict | None = None,
           known_entities=None,
           now: float | None = None) -> dict:
    """Every live fact, filtered, searched and sorted for a person.

    ``names`` maps a subject to what a person calls it (an entity's
    friendly name, an area's name) so a search for "freezer" finds the
    facts about ``sensor.garage_chest_2_temp`` and the list can show the
    name rather than the id. Every word of the query must appear in the
    text, the subject or that name — a filter, not a ranking, because a
    person typing two words wants the rows with both.

    ``facets`` counts each kind and source over the rows the OTHER
    filters leave, so the chips say how many a press would show — and
    ``subjects`` is every room and device with facts under the search,
    kind and source in force (never the subject filter itself), which is
    what lets somebody browse what brAIn knows one thing at a time.
    ``subject_areas`` names the room a device subject is in, so the
    browser can put a device under its room. ``known_entities`` is every
    entity the last checks pass saw: an entity subject outside a non-empty
    set comes back in the row's ``subject_gone``, because "removed" is only
    sayable when the pass that would have seen it ran.
    """
    now = time.time() if now is None else float(now)
    names = names or {}
    sort = sort if sort in BROWSE_SORTS else "newest"
    words = [w for w in normalize(query).split() if w]
    live = [r for r in _load() if not _expired(r, now)]

    def label(subj: str) -> str:
        return str(names.get(subj) or subject_word(subj, names))

    def matches_query(row: dict) -> bool:
        if not words:
            return True
        subjects = _subjects_of(row)
        hay = " ".join([normalize(row.get("text", ""))]
                       + [normalize(s.replace(".", " ").replace(":", " "))
                          for s in subjects]
                       + [normalize(label(s)) for s in subjects])
        return all(w in hay for w in words)

    # A facet that folded several spellings of one room together hands
    # every id back joined by "|" — see `_fold_rooms` below.
    wanted = {s for s in str(subject or "").split("|") if s}

    def matches_subject(row: dict) -> bool:
        return not wanted or bool(wanted & set(_subjects_of(row)))

    base = [r for r in live if matches_query(r) and matches_subject(r)]
    # Each row's group, read once. Records and rules are their own groups
    # and are left out of every other view, All included (`OWN_VIEW_GROUPS`).
    group_of = {id(r): _group_of(r) for r in live}

    def in_view(row: dict) -> bool:
        group = group_of.get(id(row)) or _group_of(row)
        if kind in OWN_VIEW_GROUPS:
            return group == kind
        return group not in OWN_VIEW_GROUPS and (not kind or group == kind)

    kinds: dict[str, int] = {k: 0 for k in BROWSE_KINDS}
    sources: dict[str, int] = {}
    for row in base:
        if not source or str(row.get("source") or "") == source:
            k = group_of.get(id(row)) or _group_of(row)
            kinds[k] = kinds.get(k, 0) + 1
        if in_view(row):
            src = str(row.get("source") or "")
            sources[src] = sources.get(src, 0) + 1
    subject_counts: dict[str, int] = {}
    for row in live:
        if not matches_query(row):
            continue
        if not in_view(row):
            continue
        if source and str(row.get("source") or "") != source:
            continue
        subj = str(row.get("subject") or "house")
        subject_counts[subj] = subject_counts.get(subj, 0) + 1
    areas_of = subject_areas or {}
    subjects = sorted(
        _fold_rooms([{"id": subj, "name": label(subj) or "",
                      "kind": "other" if app_subject(subj) else subject_kind(subj),
                      "area": str(areas_of.get(subj) or ""), "count": n}
                     for subj, n in subject_counts.items()]),
        key=lambda r: (-r["count"], (r["name"] or r["id"]).lower()))[:SUBJECT_FACET_MAX]
    rows = [r for r in base
            if in_view(r)
            and (not source or str(r.get("source") or "") == source)]

    def subject_key(row: dict):
        subj = str(row.get("subject") or "house")
        return ((label(subj) or subj).lower(), -int(row.get("ts") or 0),
                str(row.get("id") or ""))

    if sort == "oldest":
        rows.sort(key=lambda r: (int(r.get("first_seen") or r.get("ts") or 0),
                                 str(r.get("id") or "")))
    elif sort == "subject":
        rows.sort(key=subject_key)
    elif sort == "certain":
        rows.sort(key=lambda r: (-_score(r, now), -int(r.get("ts") or 0),
                                 str(r.get("id") or "")))
    else:
        # Newest first, the house before an app's world: a game's choice pad
        # filed a moment ago is not what opening Knowledge is for (#1301).
        # What people taught, answered or corrected opens the list, before
        # what brAIn found by itself (#1565).
        rows.sort(key=lambda r: (bool(app_subject(str(r.get("subject") or ""))),
                                 str(r.get("source") or "") not in TAUGHT_SOURCES,
                                 -int(r.get("ts") or 0), str(r.get("id") or "")))

    offset = max(0, int(offset or 0))
    limit = max(1, min(int(limit or 50), BROWSE_MAX))
    page = []
    told = fact_recall.used(USED_FILE)
    for row in rows[offset:offset + limit]:
        out = dict(row)
        out["kind"] = _kind_of(row)
        # What Knowledge says for it, where that differs from the stored
        # text (`shown_text`); `text` stays the key.
        subj = str(row.get("subject") or "")
        # What it is about, as the house names it: only a name the names map
        # holds, never a word made up for it.
        about = str(names.get(subj) or "") if "." in subj else ""
        room = str(names.get(subj) or "") if subj.startswith("area:") else ""
        said = shown_text(row.get("text"), about, room=room,
                          reported=str(row.get("about") or ""))
        if said != row.get("text"):
            out["shown"] = said
            if shown_question(row.get("text")):
                out["shown_question"] = shown_question(row.get("text"))
        source = shown_source(row.get("text")) or str(row.get("said_words") or "")
        if source:
            out["shown_source"] = source
        if told.get(str(row.get("id") or "")):
            out["last_used"] = told[str(row["id"])]
        if group_of.get(id(row)) == "records":
            out["record"] = True
        subj = str(row.get("subject") or "house")
        out["subject_name"] = label(subj)
        # Every subject as a person would name it, so the row can show a
        # few as links without a second lookup; a room for the device.
        every = _subjects_of(row)
        out["subject_names"] = {s: label(s) for s in every[:MAX_SUBJECTS] if label(s)}
        if areas_of.get(subj):
            out["subject_room"] = str(areas_of[subj])
        if known_entities:
            out["subject_gone"] = [s for s in every[:MAX_SUBJECTS]
                                   if subject_kind(s) == "entity"
                                   and "." in s and s not in known_entities]
        page.append(out)
    # "Of how many": a group of its own is counted only in its own view, so
    # a list that leaves it out does not read as filtered (#1565).
    own = kind if kind in OWN_VIEW_GROUPS else ""
    held = sum(1 for r in live
               if (group_of.get(id(r)) == own if own
                   else group_of.get(id(r)) not in OWN_VIEW_GROUPS))
    return {"facts": page, "total": len(rows), "all": held,
            "offset": offset, "limit": limit, "sort": sort,
            "facets": {"kinds": kinds,
                       "sources": dict(sorted(sources.items(),
                                              key=lambda kv: (-kv[1], kv[0]))),
                       "subjects": subjects}}


def _room_key(row: dict) -> str:
    """What makes two room subjects the same room to a person reading the list.

    A run files a fact under whatever area id it guessed, so one room
    arrives as ``area:laundry`` (the real area, named "Laundry") and as
    ``area:laundry_room`` (an id no area has), and two areas can share a
    name outright. Listed apart, the rail reads "Irrigation, Irrigation"
    and "Laundry, laundry room": the same room twice with half its facts
    under each. A trailing "room" is dropped so the invented spelling
    meets the real one.
    """
    text = row.get("name") or str(row.get("id") or "")[5:]
    return _room_word(text)


def _fold_rooms(rows: list[dict]) -> list[dict]:
    """One facet per room (and per person) however many ids it was filed under.

    The folded facet's id is every id joined by "|", which `browse`
    reads back as "any of these", so picking it shows every fact. The
    name is the real area's (one with a name) where there is one.
    """
    out: list[dict] = []
    rooms: dict[str, dict] = {}
    for row in rows:
        if row.get("kind") == "person" and row.get("name"):
            # A person reached by two spellings the store could not tie to
            # one person entity is still one row under the one name (#2280).
            key = "person\0" + str(row["name"]).casefold()
        elif row.get("kind") != "area":
            out.append(row)
            continue
        else:
            key = _room_key(row)
        have = rooms.get(key)
        if have is None:
            rooms[key] = dict(row)
            out.append(rooms[key])
            continue
        have["id"] = f"{have['id']}|{row['id']}"
        have["count"] += row["count"]
        if not have.get("name") and row.get("name"):
            have["name"] = row["name"]
    return out


def exceptions(entity_id: str, check_id: str, now: float | None = None) -> list[dict]:
    """What the homeowner has said about this rule and this entity.

    The loop the Wrong button always promised: a correction on a check's
    finding lands here as `exception:<check_id>` on that entity, and the
    check reads it before filing the same row again in new words.
    `exception:*` is the whole-entity form — "stop telling me about this
    sensor" rather than "stop telling me this about it".
    """
    now = time.time() if now is None else float(now)
    want = {EXCEPTION_PREFIX + str(check_id), EXCEPTION_PREFIX + "*"}
    out = []
    for row in _load():
        if _expired(row, now):
            continue
        if str(row.get("predicate") or "") not in want:
            continue
        if entity_id in _subjects_of(row):
            out.append(dict(row))
    return out


def exception_map(now: float | None = None) -> dict[str, set]:
    """``{entity_id: {check_id, …}}`` for the whole store, in one read.

    A checks pass loads this once into the snapshot rather than asking
    per entity per rule: the checks are pure functions over a snapshot
    and a rule that went and read a file would be a check that could
    fail halfway through a batch.
    """
    now = time.time() if now is None else float(now)
    out: dict[str, set] = {}
    for row in _load():
        if _expired(row, now):
            continue
        predicate = str(row.get("predicate") or "")
        if not predicate.startswith(EXCEPTION_PREFIX):
            continue
        check_id = predicate[len(EXCEPTION_PREFIX):].strip()
        if not check_id:
            continue
        for subject in _subjects_of(row):
            if subject_kind(subject) == "entity":
                out.setdefault(subject, set()).add(check_id)
    return out


def exception_reasons(now: float | None = None) -> dict[str, list[str]]:
    """``{entity_id: [reason, …]}`` for every live exception rule, with the
    words the person gave. `exception_map` says which checks are stood down;
    this is what they said, for the readers that classify it."""
    now = time.time() if now is None else float(now)
    out: dict[str, list[str]] = {}
    for row in _load():
        if _expired(row, now):
            continue
        if not str(row.get("predicate") or "").startswith(EXCEPTION_PREFIX):
            continue
        for subject in _subjects_of(row):
            if subject_kind(subject) == "entity":
                out.setdefault(subject, []).append(str(row.get("text") or ""))
    return out


# ---------------------------------------------------------------------------
# The prompt block
# ---------------------------------------------------------------------------

# The same words `categories.memory_excerpt` puts above the head of the
# document, because a run reading this block and a run reading that one
# are being told the same thing about the same house. One copy, in the
# module that already owned it.
MEMORY_HEAD = categories.MEMORY_HEAD

CORE_SUBJECTS = ("house",)
CORE_SHARE = 0.4


def _is_core(row: dict) -> bool:
    """A standing fact every run is told — unless the consolidator dropped it.

    `house` and `person:*` are the facts that are not about any one thing,
    which is what makes them worth telling every run. But they arrive
    raw, within a minute of being queued, and the consolidator — which is
    told to drop transient states, one-off commands and reports that were
    marked wrong — has not been asked about them yet. A row it has since
    left out of the document (`curation: dropped`, see `reconcile`) keeps
    its subjects and still answers a question about one of them; what it
    loses is the right to be read to every run as a standing truth.
    """
    if row.get("curation") in ("dropped", "archived") \
            or fact_recall.superseded(row):
        # `archived` left the document to make room, not because it stopped
        # being true: it answers a question about its subject and is no
        # longer read to every run.
        return False
    if row.get("unverified"):
        # Plan 2.3: text from outside brAIn's own judgement is never read
        # to every run as a standing truth until a person's words confirm
        # it. It still answers a question about its own subject.
        return False
    for subject in _subjects_of(row):
        if subject in CORE_SUBJECTS or subject_kind(subject) == "person":
            return True
    return False


def _line(row: dict) -> str:
    source = str(row.get("source") or "")
    observed = str(row.get("observed") or "")
    stamp = ", ".join([p for p in (source, observed) if p])
    text = str(row.get("text", ""))
    predicate = str(row.get("predicate") or "")
    if _is_exception_predicate(predicate):
        # A rule's text is the homeowner's reason, which on its own does
        # not say what it was a reason ABOUT — "that is normal for this
        # sensor" under no report is a sentence a run cannot use. The
        # report rides with it, and so does what the rule stands down.
        about = str(row.get("about") or "").strip()
        if about and normalize(about) not in normalize(text):
            text = f'Reported "{about}" — marked wrong: {text}'
        rule = predicate[len(EXCEPTION_PREFIX):] or "*"
        text = (f"{text} [not to be reported again: {rule} on "
                f"{row.get('subject') or 'house'}]")
    if row.get("unverified") and memory_history.UNVERIFIED not in text:
        text = f"{text} {memory_history.UNVERIFIED}"
    if fact_recall.superseded(row):
        text = f"{text} [replaced since by: {row['superseded_by']}]"
    stale = row.get("stale")
    if isinstance(stale, dict) and stale.get("reads"):
        # A setting the fact gives a figure for reads something else now
        # (`mark_stale_settings`): the run is handed the reading, so it
        # quotes the setting as it is rather than as it was said.
        text = (f"{text} [out of date: "
                f"{stale.get('name') or stale.get('entity')} reads "
                f"{stale['reads']} now]")
    if isinstance(stale, dict) and stale.get("uses"):
        # And the sensor its automation reads is another one now (#2533).
        by = f"“{stale['by']}”" if stale.get("by") else "its automation"
        text = (f"{text} [out of date: {by} reads {stale['uses']} now, "
                f"not {stale.get('was') or stale.get('entity')}]")
    return f"- ({stamp}) {text}" if stamp else f"- {text}"


# Entities whose state IS a figure somebody set: a helper and a device's
# own setting (an alarm threshold, a thermostat offset). A fact
# that gives one a figure says what it was set to when somebody said it,
# and the entity says what it is set to now.
SETTING_DOMAINS = frozenset({"input_number", "number"})
_NUMBER = r"(?<![\w.,:/])(-?\d+(?:\.\d+)?)"
# A temperature written with its unit, however it is spelled ("5°F",
# "5 °F", "5F", "-15 °C").
_TEMPERATURE_FIGURE_RE = re.compile(_NUMBER + r"\s?(°\s?[CF]|[CF])(?![\w])")


def stated_figures(text: str, unit: str) -> list[float]:
    """The figures ``text`` states in ``unit`` (an entity's own unit), each
    converted to it: a temperature in either scale, anything else only in
    exactly that unit. A bare number is no figure for a setting — it could
    be a date, a count or a time — and nothing is read without a unit."""
    import numfmt  # noqa: PLC0415 — panel-local leaf
    unit = str(unit or "").strip()
    if not unit:
        return []
    text = str(text or "")
    own = numfmt.temperature_unit(unit)
    out: list[float] = []
    if own:
        for m in _TEMPERATURE_FIGURE_RE.finditer(text):
            value = float(m.group(1))
            said = numfmt.temperature_unit(m.group(2).replace(" ", ""))
            if said and said != own:
                value = value * 9 / 5 + 32 if own == "°F" \
                    else (value - 32) * 5 / 9
            out.append(value)
        return out
    pattern = re.compile(_NUMBER + r"\s?" + re.escape(unit) + r"(?![\w])")
    return [float(m.group(1)) for m in pattern.finditer(text)]


def settings_of_devices(drivers: dict) -> dict[str, dict]:
    """``{device: {"settings": [...], "reads": [...], "by": alias}}`` from
    `resident.drivers_of`'s map (#2533): for each entity an automation
    switches, the helpers its numeric triggers and conditions hold a
    reading to (its set point, a subject in `SETTING_DOMAINS`) and the
    readings they compare (the sensor it uses). Only an automation that
    starts the device, and only its numeric bounds: what the house is set
    to now, decided from the configuration and never from a name."""
    out: dict[str, dict] = {}
    for device, rules in (drivers or {}).items():
        settings: list[str] = []
        reads: list[str] = []
        by = ""
        for rule in rules or ():
            if not isinstance(rule, dict) or not rule.get("starts"):
                continue
            for bound in ((rule.get("trigger_bounds") or [])
                          + (rule.get("condition_bounds") or [])):
                eid = str(bound.get("entity") or "")
                if eid and eid.split(".", 1)[0] not in SETTING_DOMAINS \
                        and eid not in reads:
                    reads.append(eid)
                for key in ("above", "below"):
                    limit = bound.get(key)
                    if (isinstance(limit, str) and limit.split(".", 1)[0]
                            in SETTING_DOMAINS and limit not in settings):
                        settings.append(limit)
                by = by or str(rule.get("alias") or "")
        if settings or reads:
            out[str(device)] = {"settings": settings, "reads": reads,
                                "by": by}
    return out


def _figure_disagrees(row: dict, entity: str, readings: dict) -> dict | None:
    live = (readings or {}).get(entity)
    if not isinstance(live, dict):
        return None
    try:
        value = float(live.get("value"))
    except (TypeError, ValueError):
        return None
    figures = stated_figures(str(row.get("text") or ""),
                             str(live.get("unit") or ""))
    tolerance = 0.05 + abs(value) * 0.005
    if figures and all(abs(f - value) > tolerance for f in figures):
        return {"entity": entity,
                "reads": str(live.get("reads") or f"{value:g}"),
                "name": str(live.get("name") or "")}
    return None


def setting_disagrees(row: dict, readings: dict, devices=None,
                      sensors=None) -> dict | None:
    """``{"entity", "reads", "name"}`` when this fact gives a setting it
    names (a subject in `SETTING_DOMAINS`) a figure and the setting reads
    none of them now; else None. ``readings`` is ``{entity: {"value":
    float, "unit": str, "reads": str, "name": str}}``, the live states.
    Decided from the row's own subjects and the figures it states in the
    entity's unit, never from what the words around them say; a rule (an
    exception's reason) is not a statement of a setting.

    ``devices`` (`settings_of_devices`) reaches a fact filed under the
    device an automation switches rather than under its helper (#2533):
    "the heater holds near 60 °F" while the helper the automation holds it
    to reads 45 is the same stale figure. And a fact naming, beside that
    device, a sensor (``sensors``: ``{sensor: {"unit", "name"}}``) its
    automations no longer read, while they read another in the same unit,
    is out of date too: ``"uses"`` names the one they read now, ``"was"``
    the one the fact names, ``"by"`` the automation.
    """
    if not isinstance(row, dict) or _is_exception_predicate(
            str(row.get("predicate") or "")):
        return None
    subjects = _subjects_of(row)
    for subject in subjects:
        if subject.split(".", 1)[0] not in SETTING_DOMAINS:
            continue
        found = _figure_disagrees(row, subject, readings)
        if found:
            return found
    sensors = sensors or {}

    def unit(eid: str) -> str:
        return str((sensors.get(eid) or {}).get("unit") or "")

    def said(eid: str) -> str:
        name = str((sensors.get(eid) or {}).get("name") or "")
        return f"{name} ({eid})" if name and name != eid else eid
    for subject in subjects:
        info = (devices or {}).get(subject)
        if not isinstance(info, dict):
            continue
        found: dict = {}
        for helper in info.get("settings") or ():
            if helper in subjects:
                continue
            found = _figure_disagrees(row, helper, readings) or {}
            if found:
                break
        reads = [str(e) for e in info.get("reads") or ()]
        named = [e for e in subjects if e != subject and e not in reads
                 and e.split(".", 1)[0] == "sensor" and unit(e)]
        now_reads = [e for e in reads if named and unit(e) == unit(named[0])]
        if named and now_reads:
            found = {**found, "entity": found.get("entity") or named[0],
                     "name": found.get("name") or "",
                     "uses": said(now_reads[0]), "was": said(named[0]),
                     "by": str(info.get("by") or "")}
        if found:
            return found
    return None


def mark_stale_settings(readings: dict, now: float | None = None,
                        devices=None, sensors=None) -> int:
    """Mark every fact that gives a setting a figure it no longer reads
    (`setting_disagrees`), and take the mark off one that agrees again.
    Only facts naming an entity in ``readings`` are read, or a device in
    ``devices`` whose every helper is among them: a setting nobody read
    now keeps whatever it had. Returns how many rows changed."""
    if not (readings or devices) or not writable():
        return 0
    now = time.time() if now is None else float(now)
    readings = readings or {}
    wanted = set(readings) | {
        d for d, info in (devices or {}).items()
        if all(h in readings for h in (info or {}).get("settings") or ())}
    changed = 0
    with _locked():
        rows = _load()
        for row in rows:
            if not wanted & set(_subjects_of(row)):
                continue
            found = setting_disagrees(row, readings, devices, sensors)
            had = row.get("stale")
            if found:
                same = isinstance(had, dict) and all(
                    had.get(k) == found[k] for k in found) and all(
                    k in found for k in had if k != "at")
                if not same:
                    row["stale"] = {**found, "at": int(now)}
                    changed += 1
            elif had is not None:
                row.pop("stale", None)
                changed += 1
        if changed:
            _write(rows)
    return changed


def _live_for_retrieval(row: dict, now: float) -> bool:
    """Expired, or about something that is no longer in the house, is not
    something to tell a run. Both rows stay in the store — a person can
    still see them on the Knowledge tab — and the second goes for good
    once it has been gone long enough to be sure (`reconcile`)."""
    return not _expired(row, now) and not row.get("gone_since")


def _related_floor(terms: set[str]) -> int:
    """How many of a question's words a fact must share to be about it.

    One is enough for a short question — "is the lounge cold?" names the
    room and nothing else — and a quarter of them for a long one, so a
    paragraph of question does not pull in every fact that shares a
    word with it.
    """
    return max(1, -(-len(terms) // 4))


def _retrieved(*, entities=(), areas=(), domains=(), person: str = "",
               query: str = "", now: float) -> tuple[set[str], dict]:
    """The subjects a run named, and the facts it may be told in three pools
    (``core``, ``matched``, ``related``), each best first in `recall`'s order.
    The one selection `retrieval_block` and `retrieval_fingerprint` share."""
    wanted = {str(e) for e in entities if e}
    wanted |= {str(a) if str(a).startswith("area:") else f"area:{a}"
               for a in areas if a}
    if person:
        wanted.add(f"person:{person}")
    domain_set = {str(d) for d in domains if d}
    live = [(row, _asked_of(row)) for row in _load()
            if _live_for_retrieval(row, now)]
    question = fact_recall.Question(_question_terms(query), [w for _r, w in live])
    floor = _related_floor(question.terms)
    ranked: dict[str, list[tuple]] = {"core": [], "matched": [], "related": []}
    for row, words in live:
        mine = set(_subjects_of(row))
        if wanted & mine or any(
                subject_kind(s) == "entity" and s.split(".", 1)[0] in domain_set
                for s in mine):
            pool = "matched"
        elif _is_core(row):
            pool = "core"
        elif (question.answered_by(words)
              and len(question.terms & words) >= floor
              and not fact_recall.superseded(row)):
            pool = "related"
        else:
            continue
        ranked[pool].append((*_rank(row, words, question, now), row))
    pools = {}
    for pool, items in ranked.items():
        items.sort(key=lambda item: item[:-1])
        rows = [item[-1] for item in items]
        pools[pool] = (fact_recall.newest_claim_first(
            rows, CLAIMS_ORDERED, question.terms)
            if question.terms else rows)
    return wanted, pools


# How many rows of a pool are put newest claim first: more than a prompt's
# budget ever holds.
CLAIMS_ORDERED = 40


def retrieval_block(*, entities=(), areas=(), domains=(), person: str = "",
                    query: str = "", limit_chars: int = RETRIEVAL_CHARS,
                    now: float | None = None) -> str:
    """What this run should be told about this house, and nothing else.

    The core facts — standing preferences and whatever is known about
    the person asking — plus the facts about the entities and areas the
    run is reading. `domains` widens that to every fact about an entity
    in one of them, which is what a category-shaped run (all the lights,
    all the climate) actually wants. `query` is the question, and a fact
    sharing enough of its words is about it whatever it is tagged with —
    the lexical overlap `recall` ranks by, applied to the one call that
    used to take the argument and read nothing of it.

    A subject the run did not name may carry at most `PER_SUBJECT_CAP`
    rows: a house with forty facts about the boiler would otherwise answer
    every question about the heating with the boiler. `house` and the
    people are not capped — they are not one thing, they are everything
    that is not about one thing.

    Empty when there is nothing relevant, which matters: the caller
    falls back to the document's own head on an empty answer, so a fresh
    install behaves exactly as it did before this store existed.
    """
    now = time.time() if now is None else float(now)
    wanted, pools = _retrieved(entities=entities, areas=areas, domains=domains,
                               person=person, query=query, now=now)
    core, matched, related = (pools[k] for k in ("core", "matched", "related"))
    if not core and not matched and not related:
        return ""

    # The core facts get a share of the budget rather than the front of
    # it: a house with forty standing preferences would otherwise spend
    # the whole block on them and tell the run nothing about the entities
    # it is reading, which is the failure this replaced one size up.
    budget = max(0, int(limit_chars) - len(MEMORY_HEAD) - 1)
    core_budget = int(budget * CORE_SHARE) if (matched or related) else budget
    lines: list[str] = []
    told: list[dict] = []
    used = 0
    per_subject: dict[str, int] = {}
    for pool, allowance in ((core, core_budget), (matched, budget),
                            (related, budget)):
        for row in pool:
            named = bool(wanted & set(_subjects_of(row)))
            head = str(row.get("subject") or "house")
            capped = (not named and head not in wanted
                      and subject_kind(head) in ("entity", "area"))
            if capped and per_subject.get(head, 0) >= PER_SUBJECT_CAP:
                continue
            line = _line(row)
            if used + len(line) + 1 > allowance:
                break
            lines.append(line)
            told.append(row)
            used += len(line) + 1
            if capped:
                per_subject[head] = per_subject.get(head, 0) + 1
    if not lines:
        return ""
    _note_used(told, now)
    return MEMORY_HEAD + "\n" + "\n".join(lines)


def retrieval_fingerprint(*, entities=(), areas=(), domains=(),
                          query: str = "", now: float | None = None) -> str:
    """Which facts a run with these subjects would be told — as one digest.

    The ids, never the lines: a line carries the date a fact was last
    seen, and a fact re-taught today is the same fact it was yesterday.
    What a card's refresh gate needs to know is whether the SET moved, and
    an empty store answers "" so the caller can fall back to the document.
    """
    now = time.time() if now is None else float(now)
    _wanted, pools = _retrieved(entities=entities, areas=areas,
                                domains=domains, query=query, now=now)
    block_rows = [str(row.get("id") or "")
                  for rows in pools.values() for row in rows]
    if not block_rows:
        return ""
    return hashlib.sha256(
        "\n".join(sorted(block_rows)).encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# The inbox sweep
# ---------------------------------------------------------------------------

def _read_state(state_file) -> dict:
    try:
        with open(state_file, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"files": {}, "last_ingest": 0, "ingested": 0}
    if not isinstance(data, dict):
        return {"files": {}, "last_ingest": 0, "ingested": 0}
    files = data.get("files")
    return {"files": files if isinstance(files, dict) else {},
            "last_ingest": int(data.get("last_ingest") or 0),
            "ingested": int(data.get("ingested") or 0)}


# How many file fingerprints the state keeps. The consolidator prunes
# `processed/` after 30 days, so anything older than that cannot come
# back — and a state file that grew for ever would be the one thing here
# with no cap on it.
MAX_STATE_FILES = 2000


def _fingerprint(path: Path) -> str:
    """Inode and size, which is what says this is the SAME file.

    The consolidator archives what it consumes by MOVING it into
    `processed/`, so a name in the inbox and the same name under
    `processed/` are one file and must be ingested once — and a name that
    is free again is a name anything may reuse, which is what the inode
    is here for (`_inbox_fingerprint`'s reason, one module over).
    """
    st = path.stat()
    return f"{st.st_ino}:{st.st_size}"


def ingest_inbox(inbox_dir, processed_dir, *, known_entities=frozenset(),
                 areas: dict | None = None, state_file=None,
                 registry: dict | None = None) -> int:
    """Fold the memory inbox's queued lines into facts. Never raises.

    A *reader* of that queue and never a second drain of it: the
    consolidator goes on moving the files it has filed into `processed/`,
    and this sweeps both directories so a line is ingested whether it is
    still waiting or has already reached the document. Which is also why
    the bookkeeping is a file rather than a deletion — there is nothing
    here that may be taken out of somebody else's queue.

    Returns how many facts were created (not how many lines were read: a
    line that says what the store already holds is not news).

    ``registry`` is the rest of what the last checks pass saw (`context`):
    area aliases, device names, config-entry titles and the `brain`
    integration's own entities — what lets a subject be checked, a room be
    resolved to its real id and a registry id be named.
    """
    if not writable():
        return 0
    ctx = context(known_entities=known_entities, areas=areas,
                  registry=registry)
    state_file = INGEST_STATE_FILE if state_file is None else Path(state_file)
    state = _read_state(state_file)
    seen: dict = state["files"]
    created = 0
    alive: set[str] = set()
    # The archive first: what it holds is older than anything still
    # waiting, and a `FORGET:` in the queue has to land AFTER the line it
    # names, or it forgets nothing and the line is filed a moment later.
    for folder in (Path(processed_dir), Path(inbox_dir)):
        try:
            paths = sorted(folder.glob("*.jsonl"))
        except OSError:
            continue
        for path in paths:
            try:
                mark = _fingerprint(path)
            except OSError:
                continue
            alive.add(path.name)
            if seen.get(path.name) == mark:
                continue
            try:
                raw = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for line in raw.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    # A torn line is not a fact, and it must not stop the
                    # rest of the file being read.
                    continue
                if isinstance(obj, dict) and (
                        path.name.endswith(memory_history.TYPED_SUFFIX)
                        or path.name.startswith(memory_history.SHARE_PREFIX)):
                    obj["_file"] = path.name
                if _ingest_line(obj, ctx):
                    created += 1
            seen[path.name] = mark
    for name in [n for n in seen if n not in alive]:
        # The archive is pruned after 30 days; a fingerprint for a file
        # that is gone from both directories answers no question.
        del seen[name]
    if len(seen) > MAX_STATE_FILES:
        for name in sorted(seen)[:len(seen) - MAX_STATE_FILES]:
            del seen[name]
    try:
        atomic_write.write_json(state_file, {
            "files": seen, "last_ingest": int(time.time()),
            "ingested": int(state["ingested"]) + created})
    except OSError:
        # The facts are filed. A state file that would not write costs
        # one re-read of the same lines next pass, which `add` dedupes.
        pass
    return created


# How long a device-health observation is worth asserting. The same
# thirty days the consolidator is told to drop such a line from the
# document after (`brain-memory-consolidate.sh`'s dating rules), because a
# battery replaced weeks ago must not still be reported dead — and this
# store is what most panel runs read, not the document.
TRANSIENT_DAYS = 30
# How long a reading of one moment (`is_moment`) is worth asserting. An insight
# run files what it saw — "the hall moved across 69–72 °F in the last 12
# hours", "the freezer sensor is frozen right now" — and the store handed
# that to every later run as true for good, long after the window it
# described had moved on. Two days lets the next run or two be told what
# the last one saw, and no more.
MOMENT_DAYS = 2


def _moment_applies(source: str, predicate: str) -> bool:
    """A moment's short life is for a MACHINE's reading. What a person said
    (`KEEP_SOURCES`) is never aged out by its wording, and a row with a
    predicate (a rule, an exception, a judgement, an occasion) carries its
    own lifetime."""
    return str(source or "") not in KEEP_SOURCES and not str(predicate or "")


def _expiry_for(text: str, ts: float, given: str = "", *,
                source: str = "", predicate: str = "") -> str:
    given = str(given or "").strip()[:10]
    if given:
        return given
    if _moment_applies(source, predicate) and is_moment(text):
        return _day(float(ts) + MOMENT_DAYS * 86400)
    if is_transient(text):
        return _day(float(ts) + TRANSIENT_DAYS * 86400)
    return ""


def context(*, known_entities=frozenset(), areas: dict | None = None,
            registry: dict | None = None) -> dict:
    """What the filing rules may consult, as one dict with every key.

    ``registry`` is shaped like the panel's `_FACTS_CTX` (``entities``,
    ``areas``, ``area_aliases``, ``devices``, ``entries``,
    ``self_entities``, ``names``); the two named arguments win where given,
    which is how every caller that predates it goes on working. A key that is
    missing or not the right type is empty, and empty means "could not
    ask" to every rule that reads it.
    """
    reg = registry if isinstance(registry, dict) else {}

    def as_dict(value) -> dict:
        return value if isinstance(value, dict) else {}

    entities = known_entities or reg.get("entities") or frozenset()
    return {
        "entities": frozenset(entities),
        "areas": as_dict(areas) or as_dict(reg.get("areas")),
        "area_aliases": as_dict(reg.get("area_aliases")),
        "devices": as_dict(reg.get("devices")),
        "entries": as_dict(reg.get("entries")),
        "self_entities": frozenset(reg.get("self_entities") or ()),
        # What each entity is called, and the same turned round for the
        # tagger.
        "names": as_dict(reg.get("names")),
        "name_index": fact_words.name_index(
            as_dict(reg.get("names")), as_dict(reg.get("areas")).values()),
    }


def heard_pair(value) -> dict | None:
    """`{heard, name}` as a row keeps it, or None unless both are there."""
    if not isinstance(value, dict):
        return None
    pair = {k: _WS_RE.sub(" ", str(value.get(k) or "")).strip()[:MAX_PREDICATE]
            for k in ("heard", "name")}
    return pair if all(pair.values()) else None


def _ingest_line(obj, ctx) -> bool:
    if not isinstance(obj, dict):
        return False
    raw_text = str(obj.get("fact") or "").strip()
    if not raw_text:
        return False
    if raw_text.upper().startswith(FORGET_PREFIX):
        # Still not a fact: the store must not assert the very thing
        # somebody asked to have removed. What changed is that it is no
        # longer ignored — `brain memory forget` used to reach the
        # document and leave the store saying the old thing to every run.
        forget_matching(raw_text[len(FORGET_PREFIX):].strip())
        return False
    source = str(obj.get("source") or "panel")
    text = clean_text(raw_text, source, devices=ctx["devices"],
                      entries=ctx["entries"])
    if not text:
        return False
    heard = heard_pair(obj.get("heard_as"))
    predicate = str(obj.get("predicate") or "") or (
        HEARD_PREDICATE if heard else "")
    if not predicate:
        # An acknowledgement, a note about the software, a question nobody
        # answered: none is about the house, and the store is what every run
        # is handed.
        text = "" if not_a_fact(text) else _stated(text, source)
        if not text:
            return False
    person = str(obj.get("person") or "")
    named = str(obj.get("subject") or "").strip()
    also = [str(x).strip() for x in (obj.get("subjects") or [])
            if isinstance(x, str) and str(x).strip()]
    tagged = tag_subjects(text, known_entities=ctx["entities"],
                          areas=ctx["areas"], person=person,
                          names=ctx["name_index"])
    speaker = str(obj.get("speaker") or "")
    tagged = clean_subjects(tagged, known_entities=ctx["entities"],
                            areas=ctx["areas"],
                            area_aliases=ctx["area_aliases"],
                            speaker=speaker) or ["house"]
    lead = clean_subjects([named] + also, known_entities=ctx["entities"],
                          areas=ctx["areas"], area_aliases=ctx["area_aliases"],
                          speaker=speaker)
    if lead:
        # A writer that knows what its fact is about beats a scan of the
        # sentence: `remember_fact` takes a subject for exactly this, and
        # a tagger that overrode it would make the argument decorative.
        # The scan's `house` fallback goes when a writer named anything —
        # it means "about nothing in particular", which is now untrue.
        # What a writer named is checked first (`clean_subjects`): a
        # number, a file name or a room no area is called is not a thing
        # the fact is about, and naming only those is naming nothing.
        tagged = lead + [s for s in tagged if s not in lead and s != "house"]
    stamp = obj.get("ts") or None
    try:
        when = float(stamp) if stamp else time.time()
    except (TypeError, ValueError):
        when, stamp = time.time(), None
    trust = memory_history.provenance(obj, str(obj.get("_file") or ""))
    _row, created = add(
        text, subject=tagged[0], extra_subjects=tagged[1:], source=source,
        confidence=obj.get("confidence", DEFAULT_CONFIDENCE),
        run_id=str(obj.get("run_id") or ""),
        predicate=predicate, heard_as=heard,
        expires=_expiry_for(text, when, obj.get("expires") or "",
                            source=source, predicate=predicate),
        ts=stamp, near_dedupe=True,
        said=raw_text if raw_text != text else "",
        brain_fact=about_brain(text, tagged, ctx["self_entities"]),
        unverified=trust == "untrusted", person_said=trust == "person",
        record=obj.get("record") is True,
        said_words=str(obj.get("said_words") or ""))
    return created


def _stated(text: str, source: str, about: str = "", day: str = "") -> str:
    """A text that is not a question, or "" for one only a machine asked.

    A question somebody said Yes to is what they agreed to
    (`fact_words.statement`, on ``day``). One a person typed is kept, as
    their words and under what they were typed (``about``)."""
    if source in memory_history.CONFIRMED_SOURCES:
        question = fact_words.confirmed_question(text)
        if question:
            return settle_text(fact_words.statement(question, day=day))
    if not fact_words.asks(text):
        return text
    return settle_text(fact_words.heard(text, about)) \
        if memory_history.is_owner_source(source) else ""


# ---------------------------------------------------------------------------
# Reconcile: the document, the queue, and the registry
# ---------------------------------------------------------------------------
#
# The store is filed from the inbox within a minute, before the
# consolidator has judged a line — and the consolidator is the one that
# drops transient states, one-off commands and reports marked wrong, merges
# rewordings, and applies `FORGET:`. A person editing `memory.md`, `brain
# memory clear` and `brain memory undo` all change the document and
# nothing else. So the store and the document drifted apart from the
# moment the store existed, and the store is what most runs read.
#
# `reconcile` makes the document the curated truth the store answers to.
# Every fact that came out of the queue is in one of four states:
#
#   * pending  — its line is still in the inbox: nobody has judged it yet,
#                and it is told to runs exactly as it was before;
#   * kept     — the document carries it (in its own words or close to);
#   * dropped  — the consolidator has had it and the document does not:
#                it keeps its subjects, and loses the right to be read to
#                every run as a standing fact (`_is_core`);
#   * archived — the document carried it and no longer does, and nobody
#                asked for that: it says what replaced it where something did
#                (`superseded_by`). One a person took out is forgotten here
#                too.
#
# The registry half is cheaper and older than any of that: a fact whose
# every subject is an entity the house no longer has is about nothing, so
# it stops being retrieved at once and is dropped after `ORPHAN_DAYS`.

RECONCILE_STATE_FILE = Path(os.environ.get(
    "BRAIN_FACTS_RECONCILE_STATE",
    "/config/.brain/memory/facts-reconcile.json"))
# What share of a fact's own words one line of the document must carry for
# the document to be carrying it. Below the near-dedupe bar on purpose:
# the consolidator rewrites what it files ("observed" markers, merged
# sentences), and reading a reworded line as "gone" would forget a fact the
# document still holds.
REFLECT_SHARE = 0.6
ORPHAN_DAYS = 30

# What the document says, line by line — `categories.document_lines`, so
# the facts store and onboarding agree on what a fact line is.
document_lines = categories.document_lines


def _line_words(row: dict) -> set[str]:
    """The words a line of the document would carry this fact in."""
    return _claim_tokens(fact_words.claim_of(row.get("text", "")))


def _carried(words: set[str], line: set[str]) -> float:
    """What share of a fact's words one line has, 0 for a word in passing."""
    common = len(words & line)
    return common / len(words) if words and common >= min(2, len(words)) else 0.0


def _best_line(words: set[str], index: dict[str, set[int]]) -> float:
    """`_carried` for whichever line of the document has the most of it."""
    hits: dict[int, int] = {}
    for tok in words:
        for i in index.get(tok, ()):
            hits[i] = hits.get(i, 0) + 1
    best = max(hits.values(), default=0)
    return best / len(words) if best and best >= min(2, len(words)) else 0.0


def _replacement(row: dict, words: set[str], there: float,
                 replaced: list[dict]) -> dict | None:
    """What took this fact's place in the document, or None.

    A line that carried the fact better than anything there now does was
    rewritten (`memory_history.departures`), and the new one lost words of it.
    By a person, or where the pass itself replaced it, that is the answer.
    Otherwise only where the new facts merged in brought words of their own to
    the same claim: a line shortened to make room, or joined with something
    else, still says it."""
    for item in replaced:
        old, new = _claim_tokens(item["line"]), _claim_tokens(item["by"])
        had = _carried(words, old)
        if had < REFLECT_SHARE or had <= there or had <= _carried(words, new):
            continue
        if item["how"] in (memory_history.BY_HAND, memory_history.REPLACED):
            return item
        mine = memory_history.tokens(row.get("text", ""))
        if any((new - old) & _claim_tokens(fact)
               and memory_history.share(mine, memory_history.tokens(fact))
               >= memory_history.MATCH_SHARE for fact in item["facts"]):
            return item
    return None


def _how_it_left(words: set[str], gone: list[dict]) -> str:
    """What took out the line that carried this fact, or "" when nothing on
    record did: the closest line, the newest of two alike."""
    best, how = 0.0, ""
    for item in gone:
        share = _carried(words, _claim_tokens(item["line"]))
        if share >= REFLECT_SHARE and share > best:
            best, how = share, item["how"]
    return how


def _now_stated(row: dict, lines: list[str], restated: list[dict],
                ledger: dict) -> str:
    """The statement the document has for a Yes filed as its question, or "".

    The line the pass that read it wrote (``restated``), else one saying every
    word of the question: only those, or a line filed from a Yes."""
    if row.get("predicate") or str(row.get("source") or "") \
            not in memory_history.CONFIRMED_SOURCES:
        return ""
    question, added = fact_words.agreed(row.get("text", ""))
    if not question:
        return ""
    by = next((r["line"] for r in restated if r["asked"] == question), "")
    asked = fact_words.fold(_claim_tokens(question))
    for line in () if by or len(asked) < 2 else lines:
        said = memory_history.line_text(line)
        words = fact_words.fold(_claim_tokens(said))
        filed = set((ledger.get(memory_history.norm(line)) or {}).get("sources") or ())
        if asked <= words and (asked == words or filed & memory_history.CONFIRMED_SOURCES) \
                and _negations_in(said) == _negations_in(question) \
                and not (memory_history.marked(line) or fact_words.puts_a_question(said)):
            by = line
            break
    by = memory_history.line_text(by)
    if by and added and not _claim_tokens(added) <= _claim_tokens(by):
        by = f"{by.rstrip('.')}. {added}"
    return settle_text(by) if by else ""


def _pending_keys(inbox_dir) -> set[str] | None:
    """The normalised text of every line still waiting, or None.

    None is "I could not look", and the caller then decides nothing about
    any row — a queue that would not read is not a queue that is empty,
    and reading it as one would mark every waiting fact dropped.
    """
    keys: set[str] = set()
    try:
        paths = sorted(Path(inbox_dir).glob("*.jsonl"))
    except OSError:
        return None
    for path in paths:
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        for line in raw.splitlines():
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict):
                key = normalize(obj.get("fact") or "")
                if key:
                    keys.add(key)
    return keys


def _read_reconcile_state() -> dict:
    try:
        with open(RECONCILE_STATE_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# Bumped whenever `_repair` learns a new rule, so a store filed under the
# old rules is put right once and not on every pass. 2: a machine's
# reading of one moment (`is_moment`) filed before it was given a short
# life gets one, counted from when it was last said — so one from last month
# ages out on this pass rather than being asserted for ever. 3: a plain fact
# that is only an acknowledgement, a filed Wrong whose reason was one, or a
# note about Morph's or brAIn's own screens (`not_a_fact`) is dropped, and a
# rule whose text was only an acknowledgement says what it was about instead.
# 4: one person's spellings of one slug are one subject (`resolve_person`,
# #2280); a `person:me` filed without its speaker is kept as it is. 5: a
# question somebody said Yes to is stored as what they agreed to, a machine's
# question is dropped, words a person typed under a report say what they are
# about, and a fact that calls a thing by its name is about that thing.
REPAIR_VERSION = 5


# The source of what a person typed under a report and asked brAIn to keep
# (`resident_look._remember`): stored bare until 5.
UNDER_A_REPORT = "person"


def _repair_one(row: dict, ctx: dict, version: str) -> bool:
    """Put one stored row right under today's filing rules. True if moved.

    The same three rules a new line is filed under: subjects that are
    things (`clean_subjects`, keeping a well-shaped entity the registry no
    longer lists — that is the orphan rule's to age out), text that ends on
    a word with its registry ids named (`clean_text`), and the `version`
    and `about_brain` stamps. A row that predates the version stamp and is
    about brAIn being broken is stamped with the version running NOW: the
    honest "filed no later than this", so it expires at the next upgrade
    rather than never.
    """
    changed = False
    predicate = str(row.get("predicate") or "")
    is_rule = _is_exception_predicate(predicate) or predicate.startswith(
        "judgement:")
    subjects = _subjects_of(row)
    if not is_rule:
        cleaned = clean_subjects(subjects, known_entities=ctx["entities"],
                                 areas=ctx["areas"],
                                 area_aliases=ctx["area_aliases"],
                                 strict_entities=False) or ["house"]
        if cleaned == ["house"] and not predicate:
            cleaned = tag_subjects(row.get("text", ""), names=ctx["name_index"],
                                   known_entities=ctx["entities"],
                                   areas=ctx["areas"])
        if cleaned != subjects or row.get("subject") != cleaned[0]:
            row["subjects"] = cleaned
            row["subject"] = cleaned[0]
            changed = True
    text = str(row.get("text") or "")
    if _is_exception_predicate(predicate) and bare_acknowledgement(text):
        # "That's fine" is not why a rule stands; the report it answered is.
        text = exception_text(str(row.get("about") or ""), "")
        row["text"] = text
        changed = True
    source = str(row.get("source") or "")
    better = clean_text(text, source, devices=ctx["devices"],
                        entries=ctx["entries"])
    if not predicate and not row.get("about"):
        lead = str(row.get("subject") or "house")
        about = str(ctx["names"].get(lead)
                    or ctx["areas"].get(lead.removeprefix("area:")) or "")
        better = _stated(better, source, about, str(row.get("observed") or ""))
        if better and about and source == UNDER_A_REPORT \
                and not fact_words.names_one(better, [about]):
            better = settle_text(fact_words.heard(better, about))
    if better and better != text:
        said = _said_of(row) | {said_key(text)}
        row["said"] = sorted(said)[:MAX_SAID]
        row["text"] = better
        changed = True
    if not row.get("about_brain") and about_brain(
            row.get("text", ""), _subjects_of(row), ctx["self_entities"]):
        row["about_brain"] = True
        changed = True
    if row.get("about_brain") and not row.get("version") and version:
        row["version"] = version[:32]
        row["version_assumed"] = True
        changed = True
    if (not row.get("expires") and _moment_applies(row.get("source"),
                                                    predicate)
            and is_moment(row.get("text", ""))):
        filed = float(row.get("ts") or row.get("first_seen") or 0)
        if filed > 0:
            row["expires"] = _day(filed + MOMENT_DAYS * 86400)
            changed = True
    if changed:
        row["id"] = fact_id(str(row.get("subject") or "house"),
                            str(row.get("text") or ""),
                            predicate if _is_exception_predicate(predicate)
                            else "")
    return changed


def _repair(rows: list[dict], ctx: dict) -> tuple[list[dict], dict]:
    """Every row through `_repair_one`, then the folds `add` makes at
    ingest made over what is already stored. Never raises past a row."""
    out = {"repaired": 0, "folded": 0, "not_facts": 0}
    version = current_version()
    kept_rows = []
    for row in rows:
        if not str(row.get("predicate") or "") and (
                not_a_fact(row.get("text", ""))
                or not _stated(row.get("text", ""), str(row.get("source") or ""))):
            out["not_facts"] += 1
            continue
        kept_rows.append(row)
    rows = kept_rows
    for row in rows:
        try:
            if _repair_one(row, ctx, version):
                out["repaired"] += 1
        except Exception:  # noqa: BLE001 — one odd row is not the store
            continue
    # Oldest first, so the newest of a run of readings is the one kept.
    order = sorted(range(len(rows)),
                   key=lambda i: (int(rows[i].get("ts") or 0), i))
    kept: list[dict] = []
    gone: set[int] = set()
    seen_ids: dict[str, dict] = {}
    for i in order:
        row = rows[i]
        rid = str(row.get("id") or "")
        twin_by_id = seen_ids.get(rid)
        if twin_by_id is not None and _foldable(twin_by_id):
            # Two rows the repair turned into one id are one fact.
            _absorb(row, [twin_by_id])
            gone.add(id(twin_by_id))
            kept = [k for k in kept if k is not twin_by_id]
            out["folded"] += 1
        elif twin_by_id is not None:
            _absorb(twin_by_id, [row])
            gone.add(id(row))
            out["folded"] += 1
            continue
        if _foldable(row):
            subjects = _subjects_of(row)
            candidates = [k for k in kept
                          if set(_subjects_of(k)) & set(subjects)]
            twin = near_duplicate(candidates, row.get("text", ""), subjects)
            folds = _folds(candidates, row.get("text", ""), subjects, twin)
            if folds:
                _absorb(row, folds)
                for f in folds:
                    gone.add(id(f))
                kept = [k for k in kept if id(k) not in gone]
                out["folded"] += len(folds)
        kept.append(row)
        seen_ids[str(row.get("id") or "")] = row
    survivors = [r for r in rows if id(r) not in gone]
    return survivors, out


def _repair_mark(ctx: dict) -> str:
    """What the last repair could see, so a pass with MORE context (the
    registry arriving after boot) repairs again and one with the same does
    not."""
    return ":".join([str(REPAIR_VERSION),
                     "a" if ctx["areas"] else "-",
                     "e" if ctx["entities"] else "-",
                     "d" if ctx["devices"] or ctx["entries"] else "-",
                     "s" if ctx["self_entities"] else "-",
                     "n" if ctx["names"] else "-",
                     current_version() or "?"])


def reconcile(document: str | None, inbox_dir, *,
              known_entities=frozenset(), registry_fresh: bool = False,
              now: float | None = None, force: bool = False,
              registry: dict | None = None,
              areas: dict | None = None, by_hand: bool = False,
              writing: bool = False) -> dict:
    """Make the store answer to the document and the registry. Never raises.

    A fact whose line has left the document goes with it only when a person
    took it out (`memory_history.departures`: a hand edit, a request to
    forget, the whole document cleared) or, for what brAIn found by itself, an
    undo or a clean-up did. A line that went for room, or for a reason nobody
    recorded, leaves its fact here as ``archived``: still recalled, no longer
    read to every run. A fact the document has since replaced is marked with
    ``superseded_by``, and one filed as the question somebody said yes to takes
    the statement the document has for it.

    ``by_hand`` says a person saved this document just now, for one that has
    no history yet to say so. ``writing`` says a consolidation is running:
    the document and its record change a moment apart, so nothing that left is
    judged until it is done.

    ``document`` None is "the document could not be read", and then the
    curation half is skipped whole rather than reading every fact as gone.
    ``registry_fresh`` says `known_entities` is a real list from a recent
    pass; without it nothing is called an orphan, for the same reason.

    Cheap when nothing moved: the inputs are digested and a pass whose
    digest matches the last one returns at once, because this is asked on
    the minute and the document changes a few times a day.
    """
    out = {"forgotten": 0, "kept": 0, "dropped": 0, "pending": 0,
           "archived": 0, "orphaned": 0, "repaired": 0, "folded": 0,
           "skipped": False}
    if not writable():
        out["skipped"] = True
        return out
    now = time.time() if now is None else float(now)
    ctx = context(known_entities=known_entities, areas=areas,
                  registry=registry)
    try:
        # The store filed under older rules is put right once per rule
        # set and per amount of context (`_repair_mark`), ahead of the
        # digest's early return: a store nobody has edited since the
        # upgrade is exactly the one still carrying the old rows.
        mark = _repair_mark(ctx)
        if _read_reconcile_state().get("repair") != mark:
            with _locked():
                repaired, moved = _repair(_load(), ctx)
                if moved["repaired"] or moved["folded"] or moved["not_facts"]:
                    _write(repaired)
            out["repaired"], out["folded"] = moved["repaired"], moved["folded"]
            out["not_facts"] = moved["not_facts"]
            try:
                state0 = _read_reconcile_state()
                state0["repair"] = mark
                atomic_write.write_json(RECONCILE_STATE_FILE, state0)
            except OSError:
                # An unwritten mark repairs again next pass, which is
                # idempotent: the rows are already in their repaired shape.
                pass
        pending = _pending_keys(inbox_dir) if document is not None else None
        lines = document_lines(document) if document is not None else []
        def inputs_digest() -> str:
            try:
                facts_stamp = str(os.stat(FACTS_FILE).st_mtime_ns)
            except OSError:
                facts_stamp = "none"
            return hashlib.sha256("\x00".join([
                hashlib.sha256(str(document).encode("utf-8", "replace"))
                .hexdigest(),
                ",".join(sorted(pending)) if pending is not None else "?",
                facts_stamp,
                str(len(known_entities)) if registry_fresh else "-",
                _day(now),
            ]).encode("utf-8", "replace")).hexdigest()

        digest = inputs_digest()
        state = _read_reconcile_state()
        if not force and state.get("digest") == digest:
            out["skipped"] = True
            return out

        pending_said = ({said_key(k) for k in pending}
                        if pending is not None else set())
        index: dict[str, set[int]] = {}
        for i, line in enumerate(lines):
            for tok in _claim_tokens(line):
                index.setdefault(tok, set()).add(i)
        cleared = (document is not None and not lines and not writing
                   and int(state.get("doc_lines") or 0) > 0)
        left = {"seq": state.get("seq"), "versioned": True, "gone": [],
                "replaced": [], "restated": []}
        if document is not None and not writing:
            seen = state.get("seq")
            left = memory_history.departures(
                document, since=seen if isinstance(seen, int) else None)
        rewritten: list[tuple[str, dict]] = []
        ledger = memory_history.load_ledger()["lines"]
        stated = False
        known = set(known_entities or ())
        with _locked():
            rows = _load()
            kept_rows: list[dict] = []
            changed = False
            for row in rows:
                if _is_exception_predicate(row.get("predicate")):
                    kept_rows.append(row)
                    continue
                # -- the document --------------------------------------
                if pending is not None:
                    key = normalize(row.get("text", ""))
                    was = row.get("curation")
                    said = "" if writing or key in pending else _now_stated(
                        row, lines, left["restated"], ledger)
                    if said:
                        # A Yes with no statement in it takes the one the
                        # consolidator wrote for it.
                        row["said"] = sorted(
                            _said_of(row) | {said_key(row["text"])})[:MAX_SAID]
                        row["text"], key = said, normalize(said)
                        row["id"] = fact_id(str(row.get("subject") or "house"),
                                            said)
                        changed = stated = True
                    words = _line_words(row)
                    there = _best_line(words, index)
                    swap = _replacement(row, words, there, left["replaced"])
                    if key in pending or (_said_of(row) & pending_said):
                        now_is, swap = "pending", None
                    elif cleared and there < REFLECT_SHARE or (
                            swap and swap["how"] == memory_history.BY_HAND):
                        # A person took it out, or wrote it anew: what they
                        # wrote is filed in its place below.
                        if swap:
                            rewritten.append((swap["by"], row))
                        out["forgotten"] += 1
                        changed = True
                        continue
                    elif there >= REFLECT_SHARE:
                        now_is = "kept"
                    elif was == "kept" and not writing:
                        # It was in the document and is not any more.
                        how = _how_it_left(words, left["gone"]) or (
                            memory_history.BY_HAND
                            if by_hand and not left["versioned"] else "")
                        if how == memory_history.BY_HAND or (
                                how == memory_history.CHOSEN
                                and not memory_history.is_owner_source(
                                    row.get("source"))):
                            out["forgotten"] += 1
                            changed = True
                            continue
                        now_is = "archived"
                    else:
                        now_is = was if was in ("kept", "archived") else "dropped"
                    if swap:
                        by = settle_text(memory_history.line_text(swap["by"]))
                        if row.get("superseded_by") != by:
                            row["superseded_by"] = by
                            changed = True
                    elif row.get("superseded_by") and there >= 1.0:
                        # Its own line is back (an undo).
                        row.pop("superseded_by", None)
                        changed = True
                    if was != now_is:
                        row["curation"] = now_is
                        changed = True
                    out[now_is] += 1
                kept_rows.append(row)
            if stated:
                kept_rows, _folded = _repair(kept_rows, ctx)
            # -- the registry (exceptions included: a rule about an
            # entity that is gone stands nothing down) ----------------
            final: list[dict] = []
            for row in kept_rows:
                entity_subjects = [s for s in _subjects_of(row)
                                   if subject_kind(s) == "entity"]
                only_entities = (entity_subjects
                                 and len(entity_subjects) == len(_subjects_of(row)))
                if registry_fresh and known and only_entities:
                    gone = not any(s in known for s in entity_subjects)
                    if gone:
                        since = int(row.get("gone_since") or 0)
                        if not since:
                            row["gone_since"] = int(now)
                            changed = True
                            out["orphaned"] += 1
                        elif now - since > ORPHAN_DAYS * 86400:
                            out["forgotten"] += 1
                            changed = True
                            continue
                    elif row.get("gone_since"):
                        row.pop("gone_since", None)
                        changed = True
                final.append(row)
            if changed:
                _write(final)
                # The pass's own write moves the store's stamp, and a
                # digest taken before it would make the next tick repeat
                # a pass that has nothing left to do.
                digest = inputs_digest()
        for line, row in rewritten:
            subjects = _subjects_of(row)
            add(memory_history.line_text(line), subject=subjects[0],
                extra_subjects=subjects[1:], source="user", confidence=0.95,
                ts=now)
        if rewritten:
            digest = inputs_digest()
        if writing:
            return out
        try:
            atomic_write.write_json(RECONCILE_STATE_FILE, {
                "digest": digest, "at": int(now), "seq": left["seq"],
                "repair": _read_reconcile_state().get("repair", ""),
                "doc_lines": len(lines) if document is not None
                else int(state.get("doc_lines") or 0),
                "last": {k: v for k, v in out.items() if k != "skipped"}})
        except OSError:
            # The reconcile itself is done; a state that would not write
            # costs one repeat of it on the next tick.
            pass
    except Exception:  # noqa: BLE001 — accounting over a store, never a crash
        out["skipped"] = True
    return out


# ---------------------------------------------------------------------------
# Migration
# ---------------------------------------------------------------------------

def export_rows() -> list[dict]:
    """Every row, as stored — for `/api/memory/export`.

    The rules a Wrong press wrote live here and nowhere else: the settled
    ledger that rides beside them in an export suppresses one WORDING,
    where an `exception:` fact stands a check down for an entity whatever
    it says next. An export without this file was a migration that put
    every corrected mistake back.
    """
    return [dict(r) for r in _load()]


def _int_or(value, default: int) -> int:
    try:
        return int(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def merge_rows(rows) -> int:
    """Fold another install's rows in. Existing ids win. Never raises.

    A migration and not a sync, `findings_store.merge_rows`' rule: a fact
    this install already holds is this install's, and an import must not
    be able to rewrite it. Each incoming row is cleaned field by field —
    it is JSON somebody carried here from somewhere else — and the cap
    applies exactly as it does to a fact taught today.
    """
    if not isinstance(rows, list) or not writable():
        return 0
    added = 0
    with _locked():
        held = _load()
        seen = {str(r.get("id") or "") for r in held}
        for row in rows:
            if not isinstance(row, dict):
                continue
            text = str(row.get("text") or "").strip()[:MAX_TEXT]
            if not text:
                continue
            subject = str(row.get("subject") or "house").strip()[:MAX_SUBJECT] \
                or "house"
            predicate = str(row.get("predicate") or "").strip()[:MAX_PREDICATE]
            key = fact_id(subject, text, predicate
                          if _is_exception_predicate(predicate) else "")
            if key in seen:
                continue
            subjects = [str(x).strip()[:MAX_SUBJECT]
                        for x in (row.get("subjects") or [subject])
                        if isinstance(x, str) and str(x).strip()][:MAX_SUBJECTS]
            if subject not in subjects:
                subjects.insert(0, subject)
            stamp = _int_or(row.get("ts"), int(time.time()))
            entry = {
                "id": key, "subject": subject, "subjects": subjects,
                "predicate": predicate, "text": text,
                "source": str(row.get("source") or "import")[:32],
                "confidence": _clean_confidence(row.get("confidence")),
                "observed": str(row.get("observed") or _day(stamp))[:10],
                "ts": stamp,
                "first_seen": _int_or(row.get("first_seen"), stamp),
                "run_id": str(row.get("run_id") or "")[:64],
                "expires": str(row.get("expires") or "")[:10],
            }
            for field in ("about", "finding_key", "said_words", "superseded_by"):
                if row.get(field):
                    entry[field] = str(row[field])[:MAX_TEXT]
            if row.get("unverified"):
                entry["unverified"] = True
            heard = heard_pair(row.get("heard_as"))
            if heard:
                entry["heard_as"] = heard
            held.append(entry)
            seen.add(key)
            added += 1
        if added:
            _write(_prune(held))
    return added


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------

def count(now: float | None = None) -> int:
    """How many facts brAIn knows: THE facts count.

    Every live row — the number House › What it knows shows as its total
    (`browse`'s ``all``), `summary`'s ``count``, and what the status
    mirror hands `sensor.brain_facts_learned`. That sensor used to count
    lines in the memory change log, which said 99 beside a panel saying
    755; one rule now, so the two cannot disagree.
    """
    now = time.time() if now is None else float(now)
    return sum(1 for row in _load() if not _expired(row, now))


def summary(now: float | None = None) -> dict:
    """What is in here, for `/api/diagnostics` and the House view.

    Counts and stamps, never the text: this payload rides into the bundle
    `brain report` attaches to an issue, and a memory line is a fact about
    somebody's home rather than a diagnostic (`WEEKLY_STATE`'s rule).
    """
    now = time.time() if now is None else float(now)
    rows = _load()
    by_source: dict[str, int] = {}
    by_kind: dict[str, int] = {}
    exceptions_n = 0
    expired = 0
    by_curation: dict[str, int] = {}
    gone = 0
    for row in rows:
        if _expired(row, now):
            expired += 1
            continue
        source = str(row.get("source") or "")
        by_source[source] = by_source.get(source, 0) + 1
        kind = subject_kind(str(row.get("subject") or "house"))
        by_kind[kind] = by_kind.get(kind, 0) + 1
        if str(row.get("predicate") or "").startswith(EXCEPTION_PREFIX):
            exceptions_n += 1
        curation = str(row.get("curation") or "")
        if curation:
            by_curation[curation] = by_curation.get(curation, 0) + 1
        if row.get("gone_since"):
            gone += 1
    state = _read_state(INGEST_STATE_FILE)
    reconciled = _read_reconcile_state()
    return {
        "count": len(rows) - expired,
        "expired": expired,
        "cap": MAX_FACTS,
        "by_source": dict(sorted(by_source.items())),
        "by_subject": dict(sorted(by_kind.items())),
        "exceptions": exceptions_n,
        # What the document has made of what the queue said, and how many
        # rows are about entities the house no longer has. A store whose
        # every row is `dropped` is a consolidator that keeps refusing,
        # which reads exactly like a quiet house from anywhere else.
        "by_curation": dict(sorted(by_curation.items())),
        "gone": gone,
        "last_ingest": state["last_ingest"],
        "ingested": state["ingested"],
        "last_reconcile": int(reconciled.get("at") or 0),
    }


# ---------------------------------------------------------------------------
# Rows by predicate — what the Resident's nightly reflect pass rewrites
# ---------------------------------------------------------------------------

def with_predicate(prefix: str, now: float | None = None) -> list[dict]:
    """Every live fact whose predicate starts with ``prefix``, oldest first.

    `outcomes` files its `judgement:` facts here and has to find them again
    to supersede or replace one — and an empty prefix would be every fact
    in the store, which is never what a caller asking by predicate meant,
    so it answers nothing instead.
    """
    prefix = str(prefix or "")
    if not prefix:
        return []
    now = time.time() if now is None else float(now)
    rows = [dict(r) for r in _load()
            if str(r.get("predicate") or "").startswith(prefix)
            and not _expired(r, now)]
    rows.sort(key=lambda r: (int(r.get("ts") or 0), str(r.get("id") or "")))
    return rows
