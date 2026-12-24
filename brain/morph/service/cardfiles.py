"""This house's card files as the dashboard's page needs to know them.

``/config/morph/cards`` holds the house's own cards and the ones other apps
put there, used or not, and a page that fetches every one of them opens
slower for cards nobody looks at. So each file is published with the custom
elements it is there for (``tags``), and the page fetches a file when one of
them is drawn (``util.cardNeeded`` in the frontend).

A card wrongly left out is a blank tile, so the reading errs toward loading.
A name written where it is defined is certain. One handed there by a loop or
a helper is read off the names beside a class, and the file is marked
``guess``: the page fetches it too when an element stays undefined. ``tags``
holds what a file defines and every element whose code or config
names one of those: another card file, a card type (``morph-type-<slug>``),
and so on through them. A file is ``always`` loaded when the names it
defines cannot be read, or when this house's own copy of Morph's code names
one. A file that defines nothing and is imported by another comes in with
that one.
"""
from __future__ import annotations

import re

import codefit
import morphcode
import paths

NAME_RE = re.compile(r"[A-Za-z0-9_.-]{1,80}\.js")
MAX_IDS = 60
_ELEMENT = r"[a-z][^'\"`$\s-]*-[^'\"`$\s]*"
_DEFINES = re.compile(rf"\.\s*define\(\s*(?:(['\"`])({_ELEMENT})\1\s*,|([A-Za-z_$][\w$]*)\s*,)?")
# A name beside its class: `['a-card', CardA]`, `{'a-card': CardA}`.
_LISTED = re.compile(rf"[\[{{,(]\s*(['\"`])({_ELEMENT})\1\s*[,:]\s*[A-Za-z_$]")
# A name put together: `'house-' + kind`, `house-${kind}`.
_BUILT = re.compile(r"(['\"])[a-z][a-z0-9]*-[a-z0-9-]*\1\s*\+|`[a-z][a-z0-9]*-[a-z0-9-]*\$\{")


def defines(text: str, handed: bool = False) -> tuple[set[str], bool] | None:
    """The custom elements a card file defines and whether that is a guess,
    or None when it cannot be read off it. ``handed``: it imports a file that
    defines what it is given."""
    code = codefit.code(text)
    listed = {m[1] for m in _LISTED.findall(code)}
    # Off the text as it is too: what reads as a comment may be a string.
    tags = {literal for _, literal, _ in _DEFINES.findall(text) if literal} | (listed if handed else set())
    guess = handed
    for m in _DEFINES.finditer(code):
        _, literal, name = m.groups()
        if literal:
            tags.add(literal)
            continue
        if not name:
            return None
        # What holds the name where it is defined: the nearest one before it.
        held = list(re.finditer(rf"\b(?:const|let|var)\s+{re.escape(name)}\s*=(?!=)\s*(?:(['\"`])({_ELEMENT})\1\s*[;,\n])?"
                                rf"|[\[(]\s*{re.escape(name)}\s*,", code[:m.start()]))
        tags.update(h.group(2) for h in held if h.group(2))
        if held and not held[-1].group(0).startswith(("[", "(")):
            if not held[-1].group(2):
                return None
            continue
        # A loop over the cards, or a helper given each one.
        if not listed or _BUILT.search(code):
            return None
        tags, guess = tags | listed, True
    return (tags, guess) if tags else None


def _uses(text: str, tag: str) -> bool:
    return tag in text and re.search(rf"(?:custom:|<|['\"`]){re.escape(tag)}(?![\w-])", text) is not None


def _texts(folder, pattern: str) -> dict:
    out = {}
    try:
        for f in sorted(folder.glob(pattern)):
            try:
                out[f] = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                out[f] = ""  # it is there, and what it holds cannot be told
    except OSError:
        pass  # no such folder yet
    return out


def rows(quoted_id: re.Pattern) -> list[dict]:
    """Every card file: ``{name, v, ids, tags, always, guess}``. ``ids`` are
    the entity ids it quotes, for the panel to check against Home Assistant
    (util.missingIds)."""
    files = {f: text for f, text in _texts(paths.CARDS_DIR, "*.js").items() if NAME_RE.fullmatch(f.name)}
    own = {f: defines(text) for f, text in files.items()}
    imports = {f: set(codefit.names(text)[1]) - {f.name} for f, text in files.items()}
    imported = set().union(*imports.values())
    helpers = {f.name for f, got in own.items() if got is None and f.name in imported}
    own.update({f: defines(files[f], True) for f, those in imports.items() if those & helpers})
    always = {f for f, got in own.items() if got is None and f.name not in imported}
    # What may name a card: the other card files, the card types, and this
    # house's copies of Morph's modules, which the page always runs.
    drawn_as = {f: set(got[0]) if got else set() for f, got in own.items()}
    namers = dict(files)
    for pattern in ("*.yaml", "*.js"):
        for f, text in _texts(paths.TYPES_DIR, pattern).items():
            namers[f], drawn_as[f] = text, {f"morph-type-{f.stem}"}
    for f in morphcode.copies():
        namers.update(_texts(f.parent, f.name))
        drawn_as[f] = set()
        always.add(f)
    named_by = {f: [g for g, text in namers.items() if g != f and any(_uses(text, t) for t in drawn_as[f])]
                for f in drawn_as if drawn_as[f]}
    moved = True
    while moved:
        moved = False
        for f, by in named_by.items():
            tags = drawn_as[f].union(*(drawn_as[g] for g in by))
            if tags != drawn_as[f] or (f not in always and any(g in always for g in by)):
                drawn_as[f], moved = tags, True
                if any(g in always for g in by):
                    always.add(f)
    out = []
    for f, text in files.items():
        try:
            v = int(f.stat().st_mtime)
        except OSError:
            continue
        ids = sorted({m.group(2) for m in quoted_id.finditer(text)})
        out.append({"name": f.name, "v": v, "ids": ids[:MAX_IDS], "tags": sorted(drawn_as[f]), "always": f in always,
                    "guess": bool(own[f] and own[f][1])})
    return out
