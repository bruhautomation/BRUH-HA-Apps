"""Whose fact it is: one key for every way somebody's name was written.

A fact about a person is filed under ``person:<their Home Assistant id>``,
and what writes one has only a name, as somebody said it or a run spelled
it. A leaf on purpose: `facts_store` imports it, and it imports no store.
"""
from __future__ import annotations

import re
import unicodedata

# What the memory pass writes for the person who was talking
# (`brain-memory-extract.py`'s prompt): it means the conversation's
# speaker, and is kept as written when the panel could not tell who.
SPEAKER_SUBJECT = "person:me"


def _person_slug(value: str) -> str:
    """A person's key as the person registry spells it: lower case, words
    joined by `_`, accents off ("Zoë Smith" and "zoe-smith" are `zoe_smith`)."""
    plain = unicodedata.normalize("NFKD", str(value or "").lower())
    return "_".join(re.findall(r"[a-z0-9]+", re.sub("[\u0300-\u036f]", "", plain)))


def _without_accents(value: str) -> str:
    """A name's key as it was made until 5.9.2, an accented letter left out
    ("Zoë" was `zo`), and as it still is for one with no plain letter in it
    ("Søren" is `s_ren` here and `soren` in Home Assistant)."""
    return "_".join(re.findall(r"[a-z0-9]+", str(value or "").lower()))


def _spelt_with_accents(slug: str, names: dict | None) -> list[str]:
    """The registered people whose name (or first name) made this key."""
    out = []
    for eid, name in (names or {}).items():
        if not str(eid).startswith("person.") or str(name or "").isascii():
            continue
        for said in (str(name), str(name).split(" ", 1)[0]):
            if not said.isascii() and slug in (_person_slug(said),
                                               _without_accents(said)):
                out.append(str(eid)[len("person."):])
                break
    return out


def resolve_person(subject: str, known_entities=frozenset(),
                   speaker: str = "", names: dict | None = None) -> str:
    """One `person:<slug>` per spelling of one person, or "" for nothing.

    Writers spell a person three ways — the person entity's object id
    (`person:alex`), the name a run wrote (`person:Alex`), and the memory
    pass's `person:me` — and Knowledge listed each spelling as a person of
    its own (#2280). Only the SAME slug is folded: case and separators
    ("Sam", "sam" → `sam`). A single-word slug the registry does not list
    is the one registered person whose first word it is, when exactly one
    is; a multi-word slug the registry does not list stays as written,
    because "alex_jones" is not "alex_smith". A key that lost an accent is
    the one registered person whose name has it (``names``, what each entity
    is called). `person:me` is the speaker (`speaker`, a `person.<slug>`
    entity id) when one is known, and stays `person:me` otherwise: a personal
    fact whose person was not recorded, which no rule may guess
    (`subject_word` names it so).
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
    if people and slug not in people:
        near = [p for p in people if p.split("_", 1)[0] == slug] \
            or [p for p in _spelt_with_accents(slug, names) if p in people]
        if len(near) == 1:
            slug = near[0]
    return f"person:{slug}"
