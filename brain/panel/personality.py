"""Who brAIn is in this house: a name, a persona, and how it has grown.

A household's chosen personality used to live in Morph's own code — a copy
of a frontend module under `/config/morph/frontend/personality.js` holding
`PERSONA` and `GROWTH` — and it was shown only in Morph's Settings. Not
everybody who uses brAIn uses Morph, and everybody who uses Morph uses
brAIn, so the personality is brAIn's: one JSON file in brAIn's own config,
read by the chat, the terminal and the voice prompt, and served at
`GET /api/personality` for Morph to read.

    /config/.brain/personality.json
    {"name": "…", "voice": "…", "persona": "…",
     "growth": [{"date": "YYYY-MM-DD", "at": 1700000000, "text": "…",
                 "by": "self"}],
     "learned": {"text": "…", "updated_at": 1700000000, "by": "self",
                 "history": [{"at": 1690000000, "text": "…", "by": "self"}]},
     "updated_at": 1700000000, "morph_import": 1700000000 | false}

`learned` is "how I have learned to be in this house": ONE paragraph the
assistant keeps up itself (the presence loop's nightly reflection proposes
the whole of it, `presence.write_learned`), the current state where the
growth notes are the dated trail. `by` says who wrote the version: "self",
or "household" when somebody corrected it in ⚙ › Personality. `history` is
the versions it replaced, oldest first, which is what Undo steps back
through. The name and the persona are the household's and nothing the
assistant writes ever touches them.

`by` is on a note the assistant wrote itself (the presence loop), and
`morph_import` is the `updated_at` of the import from Morph's copy while the
file is still exactly that import, false once anything else has written it
(`repair_from_morph` reads it).

Four rules. **Reading never raises**: an absent, unreadable or malformed
file is "no personality set", which changes nothing anywhere. **Everything
is capped** (the name, the persona, each growth entry and the number of
them), because what is here is handed to every chat turn. **The store never
creates its own directory** (`facts_store.writable`'s rule): run.sh makes
`/config/.brain`, so a missing parent is a dev checkout or a test. And
**Morph's copy is read once and never written**: `migrate_from_morph` runs
at panel startup only while brAIn has no file of its own.

`brain_voice_context.py` reads it from outside the panel: it appends the
panel directory to its path, so nothing here may pull the panel in.
"""
from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import re
import time

log = logging.getLogger("brain.personality")

STORE = os.environ.get("BRAIN_PERSONALITY_FILE", "/config/.brain/personality.json")
# brAIn's switches (features.py): Personality is one of them. Read here
# directly, not through features.py, because this module is also a voice-side
# import that cannot pull the panel in.
FEATURES_FILE = os.environ.get("BRAIN_FEATURES_FILE", "/config/.brain/features.json")
MORPH_FILE = os.environ.get(
    "BRAIN_MORPH_PERSONALITY_FILE", "/config/morph/frontend/personality.js")

NAME_MAX = 60
VOICE_MAX = 80
REPLACED_MAX = 10
# One ceiling for the persona everywhere it is stored, shown or typed.
PERSONA_MAX = 32000
# The ceiling before 4.0.1. A persona saved or moved over under it was cut
# with textclip's "…" (on a sentence end past 60% of it, else on a word past
# 50%), and
# is stored that way: `looks_cut` lets ⚙ › Personality say so once rather
# than show it as whole. Nothing is ever written back on a guess.
OLD_PERSONA_MAX = 4000
GROWTH_TEXT_MAX = 500
GROWTH_MAX = 200
# The learned paragraph: one paragraph, so a cap a paragraph fits in (it is
# carried whole by every chat turn, every voice request and every writer
# prompt), and the versions Undo can step back through.
LEARNED_MAX = 1200
LEARNED_HISTORY = 10
# Who wrote a version of it that was not the assistant: somebody in ⚙.
HOUSEHOLD = "household"
# What a file may be before it is not read at all: a persona, two hundred
# entries and eleven paragraphs are well under this, and a file past it is
# not one we wrote.
READ_MAX_BYTES = 256 * 1024
MORPH_READ_MAX_BYTES = 512 * 1024

# What a prompt carries: the persona whole (it is already capped by PERSONA_MAX,
# and the household chose it; a clip here showed up as a cut-off persona), and
# the newest few growth entries. Morph's websocket.py holds its own PERSONA_MAX
# (it cannot import this module); tests/test_personality_long.py keeps them equal.
PROMPT_GROWTH_ENTRIES = 3
# …and of the assistant's own notes, apart from those: one.
PROMPT_SELF_ENTRIES = 1
PROMPT_GROWTH_CHARS = 200
# What a WRITER prompt carries of the persona (`voice_block`): its opening,
# not the whole. The chat reads the persona once per conversation; the
# brief, an investigation and the lock-screen wording are runs that happen
# many times a day on small prompts, and a 32,000-character persona on each
# would be most of what they are handed. An outline leads with who it is
# and how it speaks, which is what tone needs; the learned paragraph rides
# whole beside it.
VOICE_PERSONA_CHARS = 1500

# Who wrote a growth entry when it was not the household: the assistant
# itself, in the presence loop's nightly reflection (`presence.py`).
SELF = "self"

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SPACE = re.compile(r"[ \t]+")


def _clip(text, limit: int) -> str:
    try:
        import textclip  # noqa: PLC0415 — panel-local; absent in some readers
        return textclip.clip(text, limit)
    except ImportError:  # pragma: no cover - the panel dir is always beside us
        s = "" if text is None else str(text)
        return s if len(s) <= limit else s[: max(0, limit - 1)].rstrip() + "…"


def _one_line(value, limit: int) -> str:
    text = _SPACE.sub(" ", str(value or "").replace("\r", " ").replace("\n", " ")).strip()
    return _clip(text, limit)


def _block(value, limit: int) -> str:
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    return _clip(text, limit)


# The keys a growth entry may carry its date and its words under. A file
# somebody wrote by hand names them however they like, and an entry read
# under none of these is an entry lost.
GROWTH_DATE_KEYS = ("date", "when", "day", "on", "at")
GROWTH_TEXT_KEYS = ("text", "note", "change", "entry", "what", "growth",
                    "summary", "learned")


def _date_of(entry: dict) -> str:
    for key in GROWTH_DATE_KEYS:
        raw = entry.get(key)
        if isinstance(raw, str):
            raw = raw.strip()[:10]
            if _DATE_RE.match(raw):
                return raw
    at = next((entry.get(k) for k in ("at", "when")
               if isinstance(entry.get(k), (int, float))), None)
    if isinstance(at, (int, float)) and not isinstance(at, bool) and at > 0:
        if at > 1e12:  # milliseconds, as a JavaScript Date.now() writes
            at = at / 1000
        try:
            return _dt.date.fromtimestamp(at).isoformat()
        except (OverflowError, OSError, ValueError):
            return ""
    return ""


def clean_growth(rows) -> list[dict]:
    """Growth entries as stored: dated, capped, oldest first."""
    out: list[dict] = []
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, str):
            row = {"text": row}
        if not isinstance(row, dict):
            continue
        text = _block(next((row[k] for k in GROWTH_TEXT_KEYS
                            if isinstance(row.get(k), str) and row[k].strip()),
                           ""), GROWTH_TEXT_MAX)
        if not text:
            continue
        entry = {"date": _date_of(row), "text": text}
        # A note the assistant wrote about itself (the presence loop's
        # nightly reflection) says so, so ⚙ can offer to remove it and a
        # prompt can tell it from what the household settled.
        if row.get("by") == SELF:
            entry["by"] = SELF
        at = row.get("at")
        if isinstance(at, (int, float)) and not isinstance(at, bool) and at > 0:
            entry["at"] = int(at / 1000 if at > 1e12 else at)
        out.append(entry)
    out.sort(key=lambda e: (e.get("date") or "", e.get("at") or 0))
    return out[-GROWTH_MAX:]


def _stamp(value) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return 0
    return int(value / 1000 if value > 1e12 else value)


def _author(value) -> str:
    return HOUSEHOLD if value == HOUSEHOLD else SELF


def clean_learned(raw) -> dict:
    """The learned paragraph as stored: `{text, updated_at, by, history}`,
    every part capped, whatever was in the file. Absent (every file from
    before it existed) or malformed is the empty one."""
    raw = raw if isinstance(raw, dict) else {}
    text = _block(raw.get("text") if isinstance(raw.get("text"), str) else "",
                  LEARNED_MAX)
    history = []
    for row in raw.get("history") if isinstance(raw.get("history"), list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("text"), str):
            continue
        was = _block(row["text"], LEARNED_MAX)
        if was:
            history.append({"at": _stamp(row.get("at")), "text": was,
                            "by": _author(row.get("by"))})
    out = {"text": text, "updated_at": _stamp(raw.get("updated_at")),
           "history": history[-LEARNED_HISTORY:]}
    if text:
        out["by"] = _author(raw.get("by"))
    return out


def normalise(data) -> dict:
    """Any parsed shape as the stored one, every field capped."""
    data = data if isinstance(data, dict) else {}
    out = {
        "name": _one_line(data.get("name"), NAME_MAX),
        # The voice brAIn speaks with: one line, the household's answer
        # (`identity`), set in ⚙ › Personality or by a growth note that says
        # the voice changed. Absent is "" — "not recorded", never a guess.
        "voice": _one_line(data.get("voice"), VOICE_MAX),
        "persona": _block(data.get("persona"), PERSONA_MAX),
        "growth": clean_growth(data.get("growth")),
        "learned": clean_learned(data.get("learned")),
    }
    # The voices a later answer replaced, oldest first: what a line of
    # brAIn's own files may still name (`self_care.voice_conflicts`, #769).
    replaced = [_one_line(v, VOICE_MAX) for v in data.get("replaced") or []
                if isinstance(v, str)]
    replaced = [v for v in dict.fromkeys(replaced) if v][-REPLACED_MAX:]
    if replaced:
        out["replaced"] = replaced
    # The names a later save replaced, likewise: what a line of brAIn's own
    # files may still call it (`self_care.disagreements`, #1679).
    names = [_one_line(v, NAME_MAX) for v in data.get("replaced_names") or []
             if isinstance(v, str)]
    names = [v for v in dict.fromkeys(names) if v][-REPLACED_MAX:]
    if names:
        out["replaced_names"] = names
    # A stored voice that no longer reads as one (an older parser stored
    # "says so" off "…the persona now says so.") is re-read from the
    # household's own notes, newest first, or dropped — every prompt and
    # finding quotes this field (#640). One typed in ⚙ (`voice_typed`) is
    # the household's words and stands: "Google UK English Female (Natural)"
    # is a name no test of its shape would pass.
    if out["voice"] and data.get("voice_typed") is True:
        out["voice_typed"] = True
    elif out["voice"] and not _voice_holds(out["voice"]):
        out["voice"] = _voice_from_growth(out["growth"])
    stamp = data.get("updated_at")
    if isinstance(stamp, (int, float)) and not isinstance(stamp, bool) and stamp > 0:
        out["updated_at"] = int(stamp)
    # Whether the file is still exactly the import from Morph's copy
    # (`repair_from_morph`): the import's `updated_at`, or False once
    # anything else wrote it. Absent on a file from before the mark.
    mark = data.get("morph_import")
    if mark is False:
        out["morph_import"] = False
    elif isinstance(mark, (int, float)) and not isinstance(mark, bool) and mark > 0:
        out["morph_import"] = int(mark)
    return out


def load(path: str | None = None) -> dict:
    """The personality, or the empty one. Never raises."""
    target = path or STORE
    try:
        with open(target, "rb") as fh:
            raw = fh.read(READ_MAX_BYTES + 1)
        if len(raw) > READ_MAX_BYTES:
            log.warning("%s is larger than brAIn writes; not read", target)
            return normalise({})
        return normalise(json.loads(raw.decode("utf-8")))
    except (OSError, ValueError):
        return normalise({})


DEFAULT_NAME = "brAIn"


def enabled(features_file: str | None = None) -> bool:
    """Whether Personality is switched on (⚙ › Features). A house whose
    switches were never written keeps what it had, which is on: only an
    explicit off turns it off. Never raises."""
    try:
        with open(features_file or FEATURES_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return True
    return not (isinstance(data, dict) and data.get("personality") is False)


def assistant_name(data: dict | None = None, path: str | None = None) -> str:
    """What brAIn's own fixed words call the assistant, to a person.

    The household's chosen name when one is set and Personality is
    switched on, else "brAIn". One helper
    for every sentence brAIn builds about itself in words somebody reads —
    the who-acts line on a card, a Repairs dialog, a notification's title —
    so a house that named its assistant does not meet two of them. Never
    raises: an unreadable file is no name."""
    if not enabled():
        return DEFAULT_NAME
    try:
        name = (data if isinstance(data, dict) else load(path)).get("name")
    except Exception:  # noqa: BLE001 — a name is a nicety, never a failure
        name = ""
    name = " ".join(str(name or "").split())
    return name or DEFAULT_NAME


# Where the name is not said, in the group. What stands in curly quotes is
# somebody's or something's exact words. And brAIn the add-on is still brAIn:
# its version, log and settings, and it being restarted, updated or installed
# are things a person finds under that name in Home Assistant. Read off how the
# word stands in the sentence, so anything not matched is the assistant: "After
# an update brAIn checks again" names it, "Update brAIn, then" does not. The
# same pattern is `PRODUCT` in the panel's ui/16-views.js and in Morph's
# util.js; change all three (no lookbehind: older tablets cannot read one).
_WORD = re.compile(
    r"("
    r"\u201c[^\u201d]*\u201d"
    r"|\x60[^\x60]*\x60"
    r"|\b\w+://[^\s<>\x22\x27\u201c\u201d\x60]+"
    r"|[/\\.:@-]brAIn\b"
    r"|\bbrAIn(?=[/\\@-]|[.:]\w| --\w)"
    r"|\bbrAIn(?:['\u2019]s)? (?:custom |new |latest |own )?(?:add-on|app|integration|panel|version|release|code|settings|options|log)\b"
    r"|\bbrAIn(?= v?\d+\.\d| (?:[\u203a>\u2192]|&gt;) (?:\u2699|[Ss]ettings\b))"
    r"| (?:[\u203a>\u2192]|&gt;) brAIn\b"
    r"|\b(?:[Oo]lder|[Nn]ewer) brAIn\b"
    r"|(?:\b[Ss]ettings|\u2699) in brAIn\b"
    r"|\b[Ii]n brAIn(?=, (?:open )?(?:[Ss]ettings\b|\u2699))"
    r"|\b(?:[Rr]estart|[Uu]pdate|[Uu]pgrade|(?:[Rr]e)?[Ii]nstall(?:ation)?|[Vv]ersion|[Rr]elease)s? (?:of|to|for) brAIn\b(?!['\u2019]s)"
    r"|\b(?:[Aa]n?|[Tt]he|[Tt]his|[Tt]hat|[Ee]ach|[Ee]very|[Ll]ast|[Nn]ext|[Nn]ew|[Rr]ecent) (?:brAIn )?(?:restart|update|upgrade|install)\b(?! (?:of|to|for) brAIn)"
    r"|\b(?:[Rr]estart(?:ed|ing)|[Uu]pdat(?:ed|ing)|[Uu]pgrad(?:ed|ing)|(?:[Rr]e)?[Ii]nstall(?:ed|ing)|[Rr]eload(?:ed|ing)) (?:Home Assistant (?:and|or) )?brAIn\b(?!['\u2019]s)"
    r"|\b(?:[Rr]estart|[Uu]pdate|[Uu]pgrade|(?:[Rr]e)?[Ii]nstall|[Rr]eload|[Ll]oad) (?:Home Assistant (?:and|or) )?brAIn(?=[.,;:)!?<]|$| [\u2013\u2014(]| (?:again|and|or|but|so|then|to|from|on|in|at|by|for|with|without|while|when|after|before|during|until|since|because|as|if|once|twice|first|now|today|tonight|yesterday|overnight|earlier|itself|manually|last (?:night|week|month|time|[A-Z]\w+day)|this (?:morning|afternoon|evening|week)|\d+ (?:time|minute|hour|day)s?)\b)"
    r"|\bbrAIn (?:is|was|been|has been|had been|gets|got|is being) (?:restarted|updated|upgraded|installed|reinstalled|reloaded)\b"
    r"|\bbrAIn is (?:restarting|updating)(?=[.,;:)!?<]|$| [\u2013\u2014(]| (?:itself|now|again|and|to v?\d)\b)"
    r"|(?:^|[.,;:!?(>\u2013\u2014] ?|\b(?:[Ww]hen|[Aa]fter|[Bb]efore|[Bb]ecause|[Ss]ince|[Ww]hile|[Ii]f|[Uu]ntil|[Oo]nce|[Aa]s|and|but|that|time) )brAIn (?:has |had |has to |needs to |will |must )?restart(?:s|ed)?(?=[.,;:)!?<]|$| [\u2013\u2014(]| (?:again|and|or|but|so|then|to|from|on|in|at|by|for|with|without|while|when|after|before|during|until|since|because|as|if|once|twice|first|now|today|tonight|yesterday|overnight|earlier|itself|manually|last (?:night|week|month|time|[A-Z]\w+day)|this (?:morning|afternoon|evening|week)|\d+ (?:time|minute|hour|day)s?)\b| [a-z]+ly\b)"
    r"|\bbrAIn (?:has )?updated (?=itself\b|to v?\d)"
    r"|\bbrAIn needs (?:a restart|an update|restarting|updating)\b"
    r")|\bbrAIn\b")


def speak(text, name: str | None = None) -> str:
    """Prose about to reach a person, with brAIn called by its name.

    With Personality on and a name set, the product's name ("brAIn", in
    exactly that spelling) is the household's name for it: on a card, in a
    notification, in Repairs; except where the add-on itself is meant
    (`_WORD`). `brain` in lower case is a command or a path
    and is never touched, nor is anything quoted (in curly quotes): a reply
    is repeated in the words it was given. Off, or with no name, the text is unchanged."""
    s = "" if text is None else str(text)
    name = assistant_name() if name is None else name
    if not s or name == DEFAULT_NAME or "brAIn" not in s:
        return s
    return _WORD.sub(lambda m: m[0] if m[1] else name, s)


def spoken(row: dict, keys, name: str | None = None) -> dict:
    """A copy of ``row`` with those of its texts in `speak`'s words."""
    return {**row, **{k: speak(row[k], name) for k in keys
                      if isinstance(row.get(k), str)}}


def spoken_all(value, keys, name: str | None = None):
    """``value``, a whole answer, with `speak`'s words in ``keys`` wherever
    they stand in it: what a reader other than the page is given, because the
    page says the name as it draws."""
    name = assistant_name() if name is None else name
    if name == DEFAULT_NAME:
        return value
    if isinstance(value, list):
        return [spoken_all(v, keys, name) for v in value]
    if isinstance(value, dict):
        return {k: speak(v, name) if k in keys and isinstance(v, str)
                else spoken_all(v, keys, name) for k, v in value.items()}
    return value


def is_set(data: dict | None) -> bool:
    data = data or {}
    return bool(data.get("name") or data.get("persona"))


def exists(path: str | None = None) -> bool:
    try:
        return os.path.isfile(path or STORE)
    except OSError:
        return False


def writable(path: str | None = None) -> bool:
    """Never creates its own directory (`facts_store.writable`'s rule)."""
    try:
        return os.path.isdir(os.path.dirname(path or STORE) or ".")
    except OSError:
        return False


def _write(data: dict, path: str) -> None:
    import atomic_write  # noqa: PLC0415 — panel-local
    # The `claude` user's sessions read this file through the terminal's
    # CLAUDE.md as well as the panel, so it is world-readable.
    atomic_write.write_store(path, data, mode=0o644, indent=1, ensure_ascii=False)


def save_refusal(name, persona, path: str | None = None) -> str:
    """Why `save` would refuse these, as the sentence a person reads, or
    "" when it would not. The routes answer with this rather than with an
    exception's text."""
    if not isinstance(name, str) or not isinstance(persona, str):
        return "send {name, persona} as text"
    if len(name.strip()) > NAME_MAX:
        return f"a name is at most {NAME_MAX} characters"
    if len(persona.strip()) > PERSONA_MAX:
        return f"a personality is at most {PERSONA_MAX} characters"
    if not writable(path or STORE):
        return "brAIn's config folder is not there to save into"
    return ""


def growth_refusal(text, path: str | None = None) -> str:
    """Why `add_growth` would refuse this, or ""."""
    if not _block(text, GROWTH_TEXT_MAX):
        return "say what changed"
    if not writable(path or STORE):
        return "brAIn's config folder is not there to save into"
    return ""


def _set_voice(data: dict, voice: str) -> None:
    """The stored voice, with the one it replaced remembered."""
    before = str(data.get("voice") or "")
    if before and before.lower() != voice.lower():
        data["replaced"] = ([v for v in data.get("replaced") or []
                             if v.lower() != before.lower()]
                            + [before])[-REPLACED_MAX:]
    data["voice"] = voice
    data.pop("voice_typed", None)


def save(name, persona, path: str | None = None, voice=None) -> dict:
    """Replace the name and the persona; the growth log is kept, and so is
    the voice unless ``voice`` is given.

    Raises ValueError when there is nowhere to write, or the text is past
    the cap (a person typed it, so it is refused rather than shortened).
    """
    import atomic_write  # noqa: PLC0415 — panel-local

    target = path or STORE
    if not isinstance(name, str) or not isinstance(persona, str):
        raise ValueError("send {name, persona} as text")
    if len(name.strip()) > NAME_MAX:
        raise ValueError(f"a name is at most {NAME_MAX} characters")
    if len(persona.strip()) > PERSONA_MAX:
        raise ValueError(f"a personality is at most {PERSONA_MAX} characters")
    if not writable(target):
        raise ValueError("brAIn's config folder is not there to save into")
    with atomic_write.locked(target):
        data = load(target)
        before = str(data.get("name") or "")
        new_name = _one_line(name, NAME_MAX)
        if before and before.lower() != new_name.lower():
            data["replaced_names"] = (
                [v for v in data.get("replaced_names") or []
                 if v.lower() not in (before.lower(), new_name.lower())]
                + [before])[-REPLACED_MAX:]
        data["name"] = new_name
        data["persona"] = _block(persona, PERSONA_MAX)
        if isinstance(voice, str):
            _set_voice(data, _one_line(voice, VOICE_MAX))
            data["voice_typed"] = True
        data["updated_at"] = int(time.time())
        data["morph_import"] = False
        _write(data, target)
    return data


def add_growth(text, when: float | None = None, path: str | None = None,
               by: str | None = None) -> dict:
    """Append one dated growth entry. Raises ValueError on nothing to say,
    or nowhere to write.

    ``by="self"`` is a note the assistant wrote about itself: it is marked
    so (⚙ shows it as its own, with Remove), and it can never change the
    stored voice — only the household's own words set that. Nothing here
    ever touches the name or the persona."""
    import atomic_write  # noqa: PLC0415 — panel-local

    target = path or STORE
    words = _block(text, GROWTH_TEXT_MAX)
    if not words:
        raise ValueError("say what changed")
    if not writable(target):
        raise ValueError("brAIn's config folder is not there to save into")
    at = int(when if when is not None else time.time())
    entry = {"date": _dt.date.fromtimestamp(at).isoformat(), "at": at, "text": words}
    if by == SELF:
        entry["by"] = SELF
    with atomic_write.locked(target):
        data = load(target)
        data["growth"] = (data.get("growth") or []) + [entry]
        said = voice_named(words) if by != SELF else ""
        if said:
            # The note that the voice changed IS the new answer: every
            # surface quotes the store (`identity`), never the note.
            _set_voice(data, said)
        data["growth"] = data["growth"][-GROWTH_MAX:]
        data["updated_at"] = at
        data["morph_import"] = False
        _write(data, target)
    return entry


def edit_persona_lines(edits, path: str | None = None) -> bool:
    """Rewrite lines of the persona, ``[(line, new)]``, each the first line
    reading exactly ``line``: the one-press Yes on brAIn's own question
    about a line naming a replaced voice (`self_care`). Nothing else in
    the file moves. Whether any line changed."""
    import atomic_write  # noqa: PLC0415 — panel-local

    target = path or STORE
    if not writable(target):
        return False
    with atomic_write.locked(target):
        data = load(target)
        lines = str(data.get("persona") or "").split("\n")
        changed = False
        for line, new in edits or ():
            wanted = str(line or "").strip()
            for i, have in enumerate(lines):
                if wanted and have.strip() == wanted:
                    lines[i] = str(new)
                    changed = True
                    break
        if not changed:
            return False
        data["persona"] = _block("\n".join(lines), PERSONA_MAX)
        data["updated_at"] = int(time.time())
        data["morph_import"] = False
        _write(data, target)
    return True


def set_voice(voice, path: str | None = None) -> bool:
    """Store the voice the household chose, remembering the one it
    replaced: the Yes on brAIn's question about a voice choice it found in
    memory (`self_care.choice_question`, 1534). Whether it changed."""
    import atomic_write  # noqa: PLC0415 — panel-local

    voice = _one_line(voice, VOICE_MAX)
    target = path or STORE
    if not voice or not _voice_holds(voice) or not writable(target):
        return False
    with atomic_write.locked(target):
        data = load(target)
        if str(data.get("voice") or "").lower() == voice.lower():
            return False
        _set_voice(data, voice)
        data["updated_at"] = int(time.time())
        data["morph_import"] = False
        _write(data, target)
    return True


def remove_growth(at, text, path: str | None = None) -> bool:
    """Take back one growth entry the assistant wrote itself. Returns
    whether one went. An entry the household settled is never removed
    here: that is theirs, and the persona is edited in ⚙ instead."""
    import atomic_write  # noqa: PLC0415 — panel-local

    target = path or STORE
    if not writable(target):
        return False
    try:
        at = int(at)
    except (TypeError, ValueError):
        return False
    text = str(text or "")
    with atomic_write.locked(target):
        data = load(target)
        growth = data.get("growth") or []
        keep = [g for g in growth
                if not (g.get("by") == SELF and int(g.get("at") or 0) == at
                        and g.get("text") == text)]
        if len(keep) == len(growth):
            return False
        data["growth"] = keep
        data["updated_at"] = int(time.time())
        data["morph_import"] = False
        _write(data, target)
    return True


def learned_refusal(text, path: str | None = None) -> str:
    """Why `set_learned` would refuse this, as the sentence a person reads,
    or ""."""
    if not isinstance(text, str) or not text.strip():
        return "write the paragraph, or use Clear"
    if len(text.strip()) > LEARNED_MAX:
        return f"the paragraph is at most {LEARNED_MAX} characters"
    if not writable(path or STORE):
        return "brAIn's config folder is not there to save into"
    return ""


def _replace_learned(data: dict, text: str, by: str, at: int) -> None:
    """Put a new version in place; the one it replaces joins the history."""
    was = data.get("learned") or clean_learned(None)
    history = list(was.get("history") or [])
    if was.get("text"):
        history.append({"at": int(was.get("updated_at") or 0),
                        "text": was["text"], "by": _author(was.get("by"))})
    data["learned"] = clean_learned({"text": text, "updated_at": at, "by": by,
                                     "history": history})
    data["updated_at"] = at
    data["morph_import"] = False


def set_learned(text, by: str = SELF, when: float | None = None,
                path: str | None = None) -> dict:
    """Replace the learned paragraph with a whole new version, keeping the
    one it replaces for Undo. Returns the stored `learned`. Raises
    ValueError on nothing to say, a paragraph past the cap (refused, never
    shortened: a clipped paragraph is not the one that was written) or
    nowhere to write. The same words again are not a new version. Nothing
    here touches the name, the persona, the voice or the growth log."""
    import atomic_write  # noqa: PLC0415 — panel-local

    target = path or STORE
    refusal = learned_refusal(text, target)
    if refusal:
        raise ValueError(refusal)
    words = _block(text, LEARNED_MAX)
    at = int(when if when is not None else time.time())
    with atomic_write.locked(target):
        data = load(target)
        if data["learned"]["text"] == words:
            return data["learned"]
        _replace_learned(data, words, _author(by), at)
        _write(data, target)
    return data["learned"]


def clear_learned(path: str | None = None) -> bool:
    """Empty the learned paragraph. The version cleared is kept, so Undo
    brings it back. Whether there was one to clear."""
    import atomic_write  # noqa: PLC0415 — panel-local

    target = path or STORE
    if not writable(target):
        return False
    with atomic_write.locked(target):
        data = load(target)
        if not data["learned"]["text"]:
            return False
        _replace_learned(data, "", HOUSEHOLD, int(time.time()))
        _write(data, target)
    return True


def undo_learned(path: str | None = None) -> bool:
    """Step the learned paragraph back to the version before it, in one
    press. The version stepped away from is dropped: Undo again goes one
    further back. Whether there was one to go back to."""
    import atomic_write  # noqa: PLC0415 — panel-local

    target = path or STORE
    if not writable(target):
        return False
    with atomic_write.locked(target):
        data = load(target)
        history = list(data["learned"].get("history") or [])
        if not history:
            return False
        back = history.pop()
        data["learned"] = clean_learned({
            "text": back["text"], "updated_at": back.get("at") or 0,
            "by": back.get("by"), "history": history})
        data["updated_at"] = int(time.time())
        data["morph_import"] = False
        _write(data, target)
    return True


# A growth note saying which voice brAIn now speaks with, said outright:
# "the spoken voice changed from A to B", "my voice is now B", "switched the
# voice to B", "speaks with the B voice". Anything looser took ordinary
# sentences for a change ("keep a calm voice when talking to children" set
# the voice to "children"), and the stored voice is quoted on every card.
_CHANGED = r"(?:changed|switched|set|moved|updated)"
_FROM = r"(?:\s+from\s+[^.;\n]{1,%d}?)?" % VOICE_MAX
_VOICE_NAME = r"[“\"']?(?P<v>[^\W_][\w'’-]*(?: [\w'’-]+){0,3}?)[”\"']?"
_NAME_ENDS = (r"(?=\s*(?:\b(?:voice|for|on|in|at|when|while|now|after|from|"
              r"instead|as)\b|[.,;:!?()]|$))")
_VOICE_NOTES = tuple(re.compile(p, re.I) for p in (
    # "the voice changed (from A) to B", "the voice is now B"
    r"\bvoice\s+(?:(?:has|had|was|is|got)\s+)?(?:now\s+)?(?:been\s+)?"
    r"(?:" + _CHANGED + _FROM + r"\s+to|is\s+now)\s+(?:the\s+)?"
    + _VOICE_NAME + _NAME_ENDS,
    # "switched the voice (from A) to B"
    r"\b" + _CHANGED + r"\s+(?:my|the|its|our|brAIn['’]s)\s+(?:spoken\s+)?voice"
    + _FROM + r"\s+to\s+(?:the\s+)?" + _VOICE_NAME + _NAME_ENDS,
    # "speaks with the B voice", "now uses the B voice"
    r"\b(?:speaks?|speaking|talks?|answers?|uses?|using)\s+(?:with\s+|in\s+)?"
    r"the\s+" + _VOICE_NAME + r"\s+voice\b",
    # The household's choice of brAIn's OWN voice, said as one (1534):
    # "chose B as brAIn's voice", "picked “B” as its voice". Only with the
    # voice named as brAIn's (never "the voice", which may be a speaker's
    # or a TV's: "picked the Dutch voice for the TV speaker" is not this),
    # or the name quoted.
    r"\b(?:chose|picked|selected|settled on|went with)\s+(?:the\s+)?"
    + _VOICE_NAME + r"(?:\s+\([^)]{1,40}\))?\s+as\s+(?:its|my|your|"
    r"brAIn['’]s|the assistant['’]s)\s+(?:own\s+)?(?:spoken\s+)?voice\b",
    r"\b(?:chose|picked|selected|settled on|went with)\s+(?:the\s+)?"
    r"[“\"](?P<v>[^\W_][\w'’-]*(?: [\w'’-]+){0,3}?)[”\"]"
    r"(?:\s+\([^)]{1,40}\))?\s+(?:as\s+(?:its|my|your|brAIn['’]s|"
    r"the assistant['’]s)\s+(?:spoken\s+)?)?voice\b",
    r"\b(?:its|your|brAIn['’]s|the assistant['’]s)\s+voice\s+(?:they|we|"
    r"the household|the family|you)\s+(?:chose|"
    r"picked|want(?:ed)?)\s+is\s+(?:the\s+)?" + _VOICE_NAME + _NAME_ENDS,
))
# Words a voice's name is not made of: what a sentence goes on with.
_NOT_A_NAME = frozenset("""
    a an the to for on in at of with by from as when while and or but so
    that this these those it its my your our their his her is are was were
    be been being now not no than then if because about after before
    instead also too very just only one used same
""".split())


def _name_like(words: str) -> bool:
    """A voice's name: one to four words, none of them a sentence's, and
    written as a name (capitalised, or an id like en_GB-alba-medium)."""
    parts = words.split()
    if not 1 <= len(parts) <= 4:
        return False
    if any(w.lower().strip("'’") in _NOT_A_NAME for w in parts):
        return False
    return words[:1].isupper() or any(c in words for c in "_-0123456789")


def _voice_holds(voice: str) -> bool:
    """A stored voice that still reads as a name: one to four words, none of
    them a sentence's. Looser than `_name_like` on case, because ⚙ takes
    what a person typed ("sara")."""
    parts = str(voice or "").split()
    return 1 <= len(parts) <= 4 and not any(
        w.lower().strip("'’\"“”.,;:!?()") in _NOT_A_NAME for w in parts)


def _voice_from_growth(growth) -> str:
    """The voice the household's newest note naming one says, or ""."""
    for entry in reversed(growth or []):
        if entry.get("by") == SELF:
            continue
        said = voice_named(entry.get("text"))
        if said:
            return said
    return ""


def voice_named(text) -> str:
    """The voice a growth note says brAIn now speaks with, or "" when the
    note does not say outright that the voice changed to a named one."""
    s = str(text or "")
    for pattern in _VOICE_NOTES:
        for m in pattern.finditer(s):
            said = _one_line(m.group("v"), VOICE_MAX)
            if _name_like(said):
                return said
    return ""


def identity(data: dict | None = None, path: str | None = None) -> dict:
    """THE answer to who brAIn is here: `{name, voice}`, read off the store.
    Findings and cards quote this and never a model's memory of it.

    With Personality switched off nothing reads the stored personality, the
    voice included: the name is "brAIn" and the voice is not recorded."""
    if not enabled():
        return {"name": DEFAULT_NAME, "voice": ""}
    try:
        data = data if isinstance(data, dict) else load(path)
    except Exception:  # noqa: BLE001 — an unreadable store is no answer
        data = {}
    return {"name": assistant_name(data), "voice": str(data.get("voice") or "")}


def identity_line(data: dict | None = None, path: str | None = None) -> str:
    """The line a prompt carries about brAIn's own name and voice."""
    who = identity(data, path)
    voice = (f"brAIn's spoken voice is {who['voice']}." if who["voice"] else
             "Which voice brAIn speaks with is not recorded: say nothing "
             "about it.")
    return ("BRAIN'S OWN VOICE (the one stored answer; quote it, never from "
            f"memory, and never ask the household to change brAIn's files): "
            f"{voice}")


def payload(path: str | None = None) -> dict:
    """What `GET /api/personality` answers: the file, newest growth first."""
    data = load(path)
    return {
        "set": is_set(data),
        "name": data["name"],
        "persona": data["persona"],
        "voice": data.get("voice") or "",
        "growth": list(reversed(data["growth"])),
        # The paragraph it keeps about how to be here, without its older
        # versions: the page needs only whether there is one to go back to.
        "learned": {"text": data["learned"]["text"],
                    "updated_at": data["learned"]["updated_at"],
                    "by": data["learned"].get("by") or "",
                    "can_undo": bool(data["learned"]["history"])},
        "updated_at": data.get("updated_at") or 0,
        "summary": summary(data),
        "cut_at_old_limit": looks_cut(data["persona"]),
        "path": path or STORE,
        "limits": {"name": NAME_MAX, "persona": PERSONA_MAX,
                   "growth": GROWTH_TEXT_MAX, "voice": VOICE_MAX,
                   "learned": LEARNED_MAX},
    }


# A labelled part of an outline (`line: …`, `who_i_am:`), at the start of a
# line with no indent: a few words, no sentence. The page's sections and
# the list row's tagline both read it (app.js `personaSections` is the same
# rule).
_LABEL = re.compile(r"^([A-Za-z][A-Za-z0-9_' -]{0,39}):(?:\s+(.*))?$")
TAGLINE_KEYS = ("line", "tagline", "tag line", "one_line", "one line", "summary")


def _label(line: str):
    if not line or line[:1].isspace():
        return None
    m = _LABEL.match(line.rstrip())
    if not m or len(m.group(1).split()) > 4:
        return None
    return m.group(1).strip(), (m.group(2) or "").strip()


def tagline(persona) -> str:
    """The persona in one line: an outline's `line:` (or `tagline:`)
    without its label, else its first words — never a bare label."""
    lines = str(persona or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for line in lines:
        got = _label(line)
        if got and got[0].lower() in TAGLINE_KEYS and got[1]:
            return got[1]
    for line in lines:
        got = _label(line)
        text = got[1] if got else line.strip()
        text = re.sub(r"^(?:[-*•]\s+|#+\s*)", "", text.strip())
        if text:
            return text
    return ""


def looks_cut(persona) -> bool:
    """True when the persona ends the way the old 4,000 cap cut it: "…"
    as its last character, at a length that cap could have left."""
    text = str(persona or "").rstrip()
    if not text.endswith("…"):
        return False
    # textclip's floor: a whole word past half the room before the "…" (a
    # sentence end needs 60%, but a word cut is taken from 50%).
    return int((OLD_PERSONA_MAX - 1) * 0.5) <= len(text) <= OLD_PERSONA_MAX


def summary(data: dict | None) -> str:
    """The ⚙ list row's second line: the current answer, in a few words.

    It says what the screen holds (the name, then which of a spoken voice
    and a character are written, each only when it is), never the persona's
    tagline: that is the household's own sentence, which may name brAIn and
    the new name side by side and read as a glitch with no screen around it
    (#1503)."""
    data = data or {}
    name = _one_line(data.get("name"), NAME_MAX)
    held = [word for word, value in (("voice", data.get("voice")), ("character", data.get("persona")))
            if str(value or "").strip()]
    said = " and ".join(held) + " set" if held else ""
    if name:
        return f"Called {name}" + (f" · {said}" if said else "")
    return said.capitalize() if said else "None set"


def prompt_growth(growth: list[dict]) -> list[dict]:
    """The growth entries a prompt carries, oldest first: the household's
    newest `PROMPT_GROWTH_ENTRIES`, and at most `PROMPT_SELF_ENTRIES` of
    the assistant's own. Taking the last N of both together let three
    nightly self-notes push every entry the household settled out of the
    window (#633)."""
    mine = [g for g in growth if g.get("by") == SELF][-PROMPT_SELF_ENTRIES:]
    theirs = [g for g in growth if g.get("by") != SELF][-PROMPT_GROWTH_ENTRIES:]
    keep = {id(g) for g in mine + theirs}
    return [g for g in growth if id(g) in keep]


def prompt_block(data: dict | None = None) -> str:
    """The lines a prompt carries, or "" when no personality is set or
    Personality is switched off."""
    if not enabled():
        return ""
    data = load() if data is None else data
    if not is_set(data):
        return ""
    parts = []
    if data.get("name"):
        parts.append(f"Your name is {data['name']}.")
    # Whole: PERSONA_MAX is the ceiling it was stored under, so this bounds
    # only a dict handed in without `normalise`.
    persona = _clip(data.get("persona") or "", PERSONA_MAX)
    if persona:
        parts.append(f"Your personality: {persona}")
    if data.get("voice"):
        # The one stored answer, where the chat and the terminal read it:
        # an older line in an instruction override naming another voice is
        # outranked here rather than quoted (#624).
        parts.append(f"Your spoken voice is {data['voice']}; where any other "
                     "instruction names a different voice, this one stands.")
    text = " ".join(parts)
    # The paragraph it keeps itself, whole: the current state of how it has
    # learned to be here. The growth notes under it are the dated trail.
    learned = _learned_text(data)
    if learned:
        text += ("\nHow you have learned to be in this house (your own "
                 "paragraph, which you revise as you learn):\n" + learned)
    growth = prompt_growth(data.get("growth") or [])
    if growth:
        lines = [f"- {g.get('date') or 'undated'}"
                 f"{' (your own note)' if g.get('by') == SELF else ''}: "
                 f"{_one_line(g['text'], PROMPT_GROWTH_CHARS)}"
                 for g in growth]
        text += "\nHow you have grown, most recent last:\n" + "\n".join(lines)
    return text + "\n" + INITIATIVE_RULE


# The one rule every persona carries about restraint (#1906). Growth notes
# and the learned paragraph are mostly about saying less, and read as a
# whole they only ever made brAIn quieter: fewer touches, then fewer
# questions, then no studies. Restraint is for interruptions; initiative is
# what the household asked for.
INITIATIVE_RULE = (
    "Restraint is about interruptions: unprompted messages, touches and "
    "announcements stay few, and a note about saying less means those. It "
    "never means less initiative. Keep asking the household good questions "
    "when they are talking with you, keep studying the house, keep "
    "proposing what would help and keep learning what each person cares "
    "about; when a kind of question or proposal was unwanted, stop that "
    "kind, not the asking.")


def _learned_text(data: dict | None) -> str:
    learned = (data or {}).get("learned")
    text = learned.get("text") if isinstance(learned, dict) else ""
    return _block(text if isinstance(text, str) else "", LEARNED_MAX)


# The rule every writer prompt carries with the voice, fixed here so no
# prompt words its own: the persona may change how a sentence sounds and
# nothing about what it says.
VOICE_RULE = (
    "This shapes TONE AND WORD CHOICE ONLY. Every fact, number, name and "
    "recommendation stays exactly what the data supports, and every rule "
    "above still holds: the length, the format, no greeting or sign-off "
    "where none is allowed, privacy. Never invent warmth, humour or "
    "reassurance about a problem. Short stays short: the voice never adds "
    "a sentence, and where there is no room for it, write plainly. "
    "Anything about safety (smoke, gas, water, a lock, an alarm, a door "
    "left open) is said plainly and first, with none of the personality.")


def voice_block(data: dict | None = None) -> str:
    """What a WRITER prompt carries so that what brAIn says unprompted (the
    morning brief, a report on something it looked into, a lock-screen
    message, the weekly report) sounds like the assistant the household
    named: the name, the opening of the persona, the learned paragraph
    whole, and `VOICE_RULE`. "" when Personality is switched off or none
    is set. Never raises: an unreadable file is no voice, and the prompt
    is the plain one it always was."""
    try:
        if not enabled():
            return ""
        data = load() if data is None else data
        if not is_set(data):
            return ""
        lines = ["THE VOICE TO WRITE IN. The household gave brAIn a name "
                 "and a personality (⚙ › Personality), and what you write "
                 "is read as coming from it."]
        if data.get("name"):
            lines.append(f"Its name here is {data['name']}. Keep writing "
                         "\"brAIn\" where the rules above say to: it is "
                         "shown under that name.")
        persona = _clip(data.get("persona") or "", VOICE_PERSONA_CHARS)
        if persona:
            lines.append("Its personality, in the household's words:\n"
                         + persona)
        learned = _learned_text(data)
        if learned:
            lines.append("How it has learned to be in this house (its own "
                         "paragraph):\n" + learned)
        lines.append(VOICE_RULE)
        return "\n".join(lines)
    except Exception:  # noqa: BLE001 — a voice is a nicety, never a failure
        return ""


# ---- the one-time read of Morph's copy ---------------------------------------
#
# Morph's file is a JavaScript module, so it is parsed as one: a tolerant
# reader of the object-literal subset such a file is written in (strings in
# any of the three quotes, unquoted keys, trailing commas, comments,
# numbers, true/false/null, arrays and objects). A template literal with a
# `${…}` in it, a function or anything else is a refusal, never a guess.

class _Unreadable(ValueError):
    pass


class _Literal:
    def __init__(self, src: str, pos: int):
        self.s = src
        self.i = pos

    def _skip(self) -> None:
        s = self.s
        while self.i < len(s):
            c = s[self.i]
            if c.isspace():
                self.i += 1
            elif s.startswith("//", self.i):
                end = s.find("\n", self.i)
                self.i = len(s) if end < 0 else end + 1
            elif s.startswith("/*", self.i):
                end = s.find("*/", self.i + 2)
                if end < 0:
                    raise _Unreadable("an unclosed comment")
                self.i = end + 2
            else:
                break

    def value(self):
        self._skip()
        if self.i >= len(self.s):
            raise _Unreadable("the file ends mid-value")
        c = self.s[self.i]
        if c in "'\"`":
            return self._string(c)
        if c == "[":
            return self._array()
        if c == "{":
            return self._object()
        m = re.match(r"-?\d+(\.\d+)?([eE][-+]?\d+)?", self.s[self.i:])
        if m:
            self.i += m.end()
            num = float(m.group(0))
            return int(num) if num.is_integer() and "." not in m.group(0) else num
        for word, val in (("true", True), ("false", False), ("null", None)):
            if self.s.startswith(word, self.i):
                self.i += len(word)
                return val
        raise _Unreadable(f"something that is not a value at character {self.i}")

    def _string(self, quote: str) -> str:
        s = self.s
        self.i += 1
        out = []
        escapes = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f",
                   "v": "\v", "0": "\0"}
        while self.i < len(s):
            c = s[self.i]
            if c == quote:
                self.i += 1
                return "".join(out)
            if c == "\\":
                nxt = s[self.i + 1:self.i + 2]
                if nxt == "u":
                    code = self._hex4(self.i + 2)
                    self.i += 6
                    # A character past U+FFFF is written as two escapes, high
                    # then low. Either alone is half a character, which UTF-8
                    # cannot hold: writing one raised out of the startup.
                    if 0xD800 <= code <= 0xDBFF and s.startswith("\\u", self.i):
                        low = self._hex4(self.i + 2)
                        if 0xDC00 <= low <= 0xDFFF:
                            code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00)
                            self.i += 6
                    if 0xD800 <= code <= 0xDFFF:
                        raise _Unreadable("a \\u escape that is half of a character")
                    out.append(chr(code))
                    continue
                if nxt == "\n":
                    self.i += 2
                    continue
                out.append(escapes.get(nxt, nxt))
                self.i += 2
                continue
            if quote == "`" and s.startswith("${", self.i):
                raise _Unreadable("a template literal with a substitution")
            if c == "\n" and quote != "`":
                raise _Unreadable("a string that runs over a line")
            out.append(c)
            self.i += 1
        raise _Unreadable("an unclosed string")

    def _hex4(self, at: int) -> int:
        hexa = self.s[at:at + 4]
        if not re.fullmatch(r"[0-9A-Fa-f]{4}", hexa):
            raise _Unreadable("a bad \\u escape")
        return int(hexa, 16)

    def _array(self) -> list:
        self.i += 1
        out = []
        while True:
            self._skip()
            if self.s[self.i:self.i + 1] == "]":
                self.i += 1
                return out
            out.append(self.value())
            self._skip()
            c = self.s[self.i:self.i + 1]
            if c == ",":
                self.i += 1
            elif c != "]":
                raise _Unreadable("an array that does not close")

    def _object(self) -> dict:
        self.i += 1
        out = {}
        while True:
            self._skip()
            c = self.s[self.i:self.i + 1]
            if c == "}":
                self.i += 1
                return out
            if c in ("'", '"'):
                key = self._string(c)
            else:
                m = re.match(r"[A-Za-z_$][\w$]*", self.s[self.i:])
                if not m:
                    raise _Unreadable(f"a key that is not a name at character {self.i}")
                key = m.group(0)
                self.i += m.end()
            self._skip()
            if self.s[self.i:self.i + 1] != ":":
                raise _Unreadable(f"no ':' after the key {key!r}")
            self.i += 1
            out[key] = self.value()
            self._skip()
            c = self.s[self.i:self.i + 1]
            if c == ",":
                self.i += 1
            elif c != "}":
                raise _Unreadable("an object that does not close")


def _assigned(src: str, name: str):
    """The literal assigned to `name` (`const NAME = …` or `NAME: …`), or
    None when the file never assigns it.

    A declaration is tried before a `NAME:` key, and each place the name is
    written in turn until one reads as a value: "// GROWTH: entries below"
    is a comment, and taking it for the assignment failed the whole import.
    When none reads, the first one's reason is raised."""
    first = None
    for pattern in (rf"\b(?:const|let|var)\s+{name}\s*=", rf"\b{name}\s*:"):
        for m in re.finditer(pattern, src):
            try:
                return _Literal(src, m.end()).value()
            except _Unreadable as exc:
                first = first or exc
    if first is not None:
        raise first
    return None


_PERSONA_TEXT_KEYS = ("persona", "personality", "text", "prompt", "description",
                      "voice", "style", "about")


def _render(value, indent: int = 0) -> list[str]:
    """A parsed object as readable lines, nothing dropped: a string as
    ``key: value``, a list as ``- item`` lines under its key, a nested
    object as its own ``key: value`` lines indented under its key."""
    pad = " " * indent
    out: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if item is None or item == "" or item == [] or item == {}:
                continue
            if isinstance(item, (dict, list)):
                out.append(f"{pad}{key}:")
                out += _render(item, indent + 2)
            else:
                out.append(f"{pad}{key}: {_scalar(item)}")
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, (dict, list)):
                inner = _render(item, indent + 2)
                if inner:
                    out.append(f"{pad}- {inner[0].strip()}")
                    out += inner[1:]
            elif item is not None and item != "":
                out.append(f"{pad}- {_scalar(item)}")
    elif value is not None and value != "":
        out.append(f"{pad}{_scalar(value)}")
    return out


def _scalar(value) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value).strip()


def parse_morph(src: str) -> dict:
    """PERSONA and GROWTH out of Morph's module, as the stored shape.

    Raises ValueError (naming what it could not read) when the file is not
    something this reader understands, or holds no personality at all.
    """
    persona_raw = _assigned(src, "PERSONA")
    growth_raw = _assigned(src, "GROWTH")
    name = ""
    persona = ""
    if isinstance(persona_raw, str):
        persona = persona_raw
    elif isinstance(persona_raw, dict):
        name = persona_raw.get("name") if isinstance(persona_raw.get("name"), str) else ""
        # The one text the object leads with, as itself; every other part
        # after it, rendered whole. Keeping only the top-level strings is
        # what reduced a house's persona to two lines: its traits, its
        # voice rules and its nested description were lists and objects.
        lead = next((k for k in _PERSONA_TEXT_KEYS
                     if isinstance(persona_raw.get(k), str)
                     and persona_raw[k].strip()), "")
        lines = [persona_raw[lead].strip()] if lead else []
        rest = {k: v for k, v in persona_raw.items() if k not in ("name", lead)}
        lines += _render(rest)
        persona = "\n".join(lines)
    elif persona_raw is not None:
        raise ValueError("PERSONA is neither text nor an object")
    if not name:
        named = _assigned(src, "NAME")
        if isinstance(named, str):
            name = named
    data = normalise({"name": name, "persona": persona, "growth": growth_raw})
    if not is_set(data) and not data["growth"]:
        raise ValueError("it holds no PERSONA and no GROWTH")
    return data


def migrate_from_morph(src_path: str | None = None, path: str | None = None) -> str:
    """Read Morph's copy into brAIn's file, once. Returns what happened, in
    a sentence for the log. Never raises and never writes to /config/morph."""
    src_path = src_path or MORPH_FILE
    target = path or STORE
    if exists(target):
        return ""
    if not os.path.isfile(src_path):
        return ""
    if not writable(target):
        return "brAIn has no config folder yet; Morph's personality was not read"
    try:
        with open(src_path, "rb") as fh:
            raw = fh.read(MORPH_READ_MAX_BYTES + 1)
        if len(raw) > MORPH_READ_MAX_BYTES:
            raise ValueError("it is larger than a personality file")
        data = parse_morph(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
        return f"could not read the personality out of {src_path} ({exc}); nothing was moved"
    data["updated_at"] = int(time.time())
    # Marked as the import, so a later repair can tell it from a file that
    # anything has written since (each write sets the mark to False).
    data["morph_import"] = data["updated_at"]
    try:
        import atomic_write  # noqa: PLC0415 — panel-local
        with atomic_write.locked(target):
            if exists(target):
                return ""
            _write(data, target)
    except (OSError, ValueError) as exc:  # ValueError: text UTF-8 cannot hold
        return f"could not save the personality read from Morph ({exc})"
    return (f"moved the personality out of {src_path} into {target} "
            f"({len(data['growth'])} growth entries); Morph's file is left as it was")


def _lines(text: str) -> list[str]:
    return [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]


def repair_from_morph(src_path: str | None = None, path: str | None = None) -> str:
    """Replace a stored personality that is exactly an earlier, poorer
    import of Morph's file with a full read of it. Returns what happened,
    in a sentence for the log, or "". Never raises.

    Only while the stored file is untouched since the import, and only when
    nothing in it is missing from a fresh read — the same name (or none),
    every persona line, every growth entry — and the fresh read holds more.
    Being a subset is not proof of no edit: a section somebody deleted in
    ⚙ leaves exactly that, and it came back on every restart. So the import
    is marked (`morph_import`, its `updated_at`) and every other write sets
    the mark to False. A file from before the mark is repaired only while
    no voice is set either. The voice and each growth entry's time and
    author are carried across."""
    src_path = src_path or MORPH_FILE
    target = path or STORE
    if not exists(target) or not os.path.isfile(src_path):
        return ""
    stored = load(target)
    mark = stored.get("morph_import")
    if mark is False:
        return ""
    if mark is None and stored.get("voice"):
        return ""
    if mark is not None and mark != stored.get("updated_at"):
        return ""
    try:
        with open(src_path, "rb") as fh:
            raw = fh.read(MORPH_READ_MAX_BYTES + 1)
        if len(raw) > MORPH_READ_MAX_BYTES:
            return ""
        fresh = parse_morph(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return ""
    if stored["name"] and stored["name"] != fresh["name"]:
        return ""
    fresh_lines = set(_lines(fresh["persona"]))
    if not set(_lines(stored["persona"])) <= fresh_lines:
        return ""
    have = {(g.get("date") or "", g["text"]) for g in fresh["growth"]}
    have_text = {g["text"] for g in fresh["growth"]}
    for g in stored["growth"]:
        if (g.get("date") or "", g["text"]) not in have and g["text"] not in have_text:
            return ""
    if (len(fresh_lines) <= len(set(_lines(stored["persona"])))
            and len(fresh["growth"]) <= len(stored["growth"])):
        return ""
    kept = {g["text"]: g for g in stored["growth"]}
    growth = []
    for g in fresh["growth"]:
        was = kept.get(g["text"]) or {}
        growth.append({**g, **{k: was[k] for k in ("at", "by") if k in was}})
    now = int(time.time())
    # A repair is an import too: marked, so a later edit is told from it.
    data = {**fresh, "name": stored["name"] or fresh["name"],
            "voice": stored.get("voice") or "", "growth": growth,
            "updated_at": now, "morph_import": now}
    try:
        import atomic_write  # noqa: PLC0415 — panel-local
        with atomic_write.locked(target):
            if load(target) != stored:
                return ""
            _write(data, target)
    except (OSError, ValueError) as exc:  # ValueError: text UTF-8 cannot hold
        return f"could not repair the personality read from Morph ({exc})"
    return (f"repaired the personality imported from {src_path}: it now holds "
            f"{len(fresh_lines)} persona lines and {len(data['growth'])} growth "
            "entries; Morph's file is left as it was")
