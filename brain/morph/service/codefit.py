"""Whether this house's copies of Morph's modules still fit the Morph beside them.

The panel is plain ES modules that import each other by name, so an update
can break a copy it never touched in one way a file can show: a name one
side takes is not given by the other side any more. The browser refuses the
whole panel for that. ``names`` reads what a module gives and takes, and
``misfits`` says which copies cannot run in the set of modules the page
would load.

The reading errs toward pausing: a form of export it does not know is a name
it does not find, and a copy that takes it is paused, as every copy used to
be. What names cannot show (a function that takes something else now) is
what boot.js is for, which runs Morph's own when a copy does not load.
"""
from __future__ import annotations

import re

_WORD = r"[A-Za-z_$][\w$]*"
_FROM = r"""from\s*['"]\./([\w-]+\.js)[^'"]*['"]"""
_DECLARES = re.compile(rf"^[ \t]*export\s+(?:(?:async\s+)?function\s*\*?|class)\s+({_WORD})", re.M)
_VALUES = re.compile(rf"^[ \t]*export\s+(?:const|let|var)\s+({_WORD})([^\n]*)", re.M)
_AND_ALSO = re.compile(rf",\s*({_WORD})\s*=(?![=>])")  # export const A = 1, B = 2;
_BRACKETS = re.compile(r"\([^()]*\)")
_DEFAULT = re.compile(r"^[ \t]*export\s+default\b", re.M)
_LISTED = re.compile(rf"^[ \t]*export\s*\{{([^}}]*)\}}(?:\s*{_FROM})?", re.M)
_NAMED = re.compile(rf"^[ \t]*import\s+(?:({_WORD})\s*,\s*)?\{{([^}}]*)\}}\s*{_FROM}", re.M)
_WHOLE = re.compile(rf"^[ \t]*import\s+\*\s+as\s+({_WORD})\s+{_FROM}", re.M)
_ONE = re.compile(rf"^[ \t]*import\s+{_WORD}\s+{_FROM}", re.M)
_BARE = re.compile(r"""^[ \t]*import\s*['"]\./([\w-]+\.js)""", re.M)
_COMMENT = re.compile(r"/\*.*?\*/|(?:^|(?<=\s))//[^\n]*", re.S | re.M)

# (the names a module gives, {module it imports: the names it takes})
Names = tuple[set, dict]


def code(text: str) -> str:
    """The text without its comments, whose words are nobody's code."""
    return _COMMENT.sub("", text)


def _list(text: str) -> list[tuple[str, str]]:
    """``a, b as c`` as (its name there, its name here)."""
    out = []
    for part in code(text).split(","):
        words = part.split()
        if words:
            out.append((words[0], words[-1]))
    return out


def names(text: str) -> Names:
    gives = set(_DECLARES.findall(text))
    takes: dict = {}
    for name, rest in _VALUES.findall(text):
        gives.add(name)
        gives.update(_AND_ALSO.findall(_BRACKETS.sub("", rest)))
    if _DEFAULT.search(text):
        gives.add("default")
    for listed, module in _LISTED.findall(text):
        pairs = _list(listed)
        gives.update(here for _, here in pairs)
        if module:
            takes.setdefault(module, set()).update(there for there, _ in pairs)
    for whole, listed, module in _NAMED.findall(text):
        takes.setdefault(module, set()).update(there for there, _ in _list(listed))
        if whole:
            takes[module].add("default")
    for module in _ONE.findall(text):
        takes.setdefault(module, set()).add("default")
    for module in _BARE.findall(text):
        takes.setdefault(module, set())
    said = code(text)
    for name, module in _WHOLE.findall(text):
        # `history.block(…)` takes `block`; `./history.js` in a sentence is a file.
        used = re.findall(rf"(?<![\w$./]){re.escape(name)}\??\.({_WORD})", said)
        takes.setdefault(module, set()).update(n for n in used if n != "js")
    return gives, takes


def misfits(house: dict[str, Names], own: dict[str, Names]) -> dict[str, list[str]]:
    """The copies in ``house`` that cannot run beside each other and the
    modules in ``own``, each with what does not fit, in words for brAIn.
    ``own`` is what runs in a copy's place once it is left out, which is why
    leaving one out can put another one out too."""
    left, out = dict(house), {}
    while True:
        served = {**own, **left}
        bad: dict[str, list[str]] = {}
        for name, (_, takes) in served.items():
            for module, wanted in takes.items():
                if module not in served:
                    if name in left:
                        bad.setdefault(name, []).append(f"it imports {module}, which is not there any more")
                    continue
                for word in sorted(wanted - served[module][0]):
                    if module in left and module in own and word in own[module][0]:
                        bad.setdefault(module, []).append(f"{name} takes `{word}` from it, which Morph's own has and it does not")
                    elif name in left:
                        bad.setdefault(name, []).append(f"it takes `{word}` from {module}, which does not export it")
        if not bad:
            return out
        for name, why in bad.items():
            out[name] = why
            del left[name]
