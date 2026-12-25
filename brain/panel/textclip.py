"""Shortening prose for a screen without cutting a word in half.

Every store caps what a model or a check wrote, because a reply can be any
length and a card cannot. The cap used to be a bare slice, which cut where
the count ran out — "…would change the answer to t", "…none of these ent"
— with no ellipsis, so a shortened sentence read as a broken one. `clip` is
the one implementation: it keeps the whole text when it fits, and otherwise
ends at the last sentence boundary, then the last space, that leaves most
of the budget, and says it shortened with "…".

A leaf on purpose: the stores, the review and the house book all read it,
and a module they all import may import none of them.
"""

from __future__ import annotations

import re

ELLIPSIS = "…"

# How much of the budget a boundary has to keep before it is preferred over
# a plain word break. A sentence end at character 20 of 300 would throw
# away nearly everything to look tidy; a word break never costs more than
# one word.
_SENTENCE_SHARE = 0.6
_WORD_SHARE = 0.5
_SENTENCE_ENDS = (". ", "! ", "? ", "; ", ".\n", "!\n", "?\n")
_TRAILING = " \t\n,;:-–—(/"


def clip(text, limit: int) -> str:
    """`text` as a string of at most `limit` characters, cut on a boundary.

    Never longer than `limit`, the ellipsis included, so a caller's cap
    means what it meant before. A text that fits comes back unchanged
    (stripped only of what the caller already stripped).
    """
    s = "" if text is None else str(text)
    if limit <= 0:
        return ""
    if len(s) <= limit:
        return s
    if limit <= len(ELLIPSIS):
        return s[:limit]
    room = limit - len(ELLIPSIS)
    head = s[:room]
    # A sentence (or clause) that ends inside the budget is the best cut.
    best = -1
    for end in _SENTENCE_ENDS:
        best = max(best, head.rfind(end))
    if best >= int(room * _SENTENCE_SHARE):
        return head[:best + 1].rstrip() + ELLIPSIS
    # Otherwise the last whole word. A character after the cut that is
    # whitespace means `head` already ends on a whole word.
    if s[room:room + 1].isspace():
        cut = room
    else:
        cut = max(head.rfind(" "), head.rfind("\n"), head.rfind("\t"))
    if cut >= int(room * _WORD_SHARE):
        head = head[:cut]
    # A single long token (an entity id, a URL) has no word to keep whole:
    # cutting it is the only honest answer, and the ellipsis says so.
    return head.rstrip(_TRAILING) + ELLIPSIS


# ---------------------------------------------------------------------------
# Where one sentence ends and the next begins
# ---------------------------------------------------------------------------

# Words written short with a full stop, by what comes after them. A title and
# its like always have the rest of the sentence behind them; "Ms" and "Mt" are
# told from the units "ms" and "mt" by their capital.
_LEADS_ON = frozenset(
    "approx dr e.g excl i.e incl mr mrs prof st vs Ms Mt".split())
# These have it behind them when a number follows ("Jan. 3", "min. 20"), and
# may as well be a sentence's last word. `_UNITS` are the ones a number may
# also stand in front of ("30 min. 2 loads are left").
_UNITS = frozenset("max min temp".split())
_COUNTED = _UNITS | frozenset((
    "apt art ave bldg ca est ext fig nos nr tel vol "
    "jan feb mar apr jun jul aug sep sept oct nov dec "
    "mon tue tues wed thu thur thurs fri").split())
_ABBREV = _COUNTED | frozenset("co dept etc inc jr ltd misc rd sr".split())
_STOP_RE = re.compile("[.!?\uff1f\u061f\u3002]+[\"'\u201d\u2019\u00bb)\\]*_]*(?=\\s|$)")
_SPACE_RE = re.compile(r"\s*")
_BEFORE_RE = re.compile(r"[\w.]+$")
_AFTER_RE = re.compile("\\s+([\"'\u201c\u2018\u00ab(\\[*_#]*)(\\w*)")
# What stands in front of a unit: 26° C, 2 L, 3 °C/h. And in front of an initial:
# nothing, a title or another initial.
_MEASURES_RE = re.compile("(?:[\\d\u00bd\u00bc\u00be][\\s\u00b0\u02da]*|[\u00b0\u02da/\u00b7-])$")
_NAMES_RE = re.compile(r"(?:^\W*|\b(?!no\b)\w+\.\s*)$", re.I)


def _ends_nothing(said: str, stop: str, after, sure: bool) -> bool:
    """Whether the mark after ``said`` belongs to a word rather than ends a
    sentence. ``after`` is `_AFTER_RE`'s match on what follows, or None.
    ``sure``: also when it only may."""
    if not any(c.isalpha() for c in said):
        return True                                   # "2." before an item
    if after is None:
        return False
    nxt = after.group(2)
    if nxt[:1].islower() and nxt == nxt.lower():      # brAIn starts one
        return True
    if not stop.startswith(".") or stop.startswith(".."):
        return False
    found = _BEFORE_RE.search(said)
    word = found.group(0) if found else ""
    before = said[:found.start()] if found else said
    low, number = word.lower(), nxt[:1].isdigit()
    if low in _LEADS_ON or word in _LEADS_ON:
        return True
    if low == "no":
        # "No. 4" and "gate No. A" number something; "No." alone answers.
        return any(c.isdigit() for c in nxt) or (
            any(c.isalpha() for c in before)
            and (sure or word == "No" and len(nxt) == 1))
    letters = word.split(".")
    if not all(len(c) == 1 and c.isalpha() for c in letters):
        letters = []
    if _MEASURES_RE.search(before) and len(letters) < 2 \
            and (letters or low in _UNITS or not number):
        return False                                  # "26°C.", "30 min."
    if number and low in _COUNTED:
        return True
    if letters and word.isupper() and _NAMES_RE.search(before):
        return True                                   # "J. Hart", "Dr. J. Hart"
    return sure and bool(letters or low in _ABBREV)   # "Zone B.", "9 p.m."


def sentence_ends(text: str, start: int = 0, sure: bool = False):
    """``(end, next)`` for each sentence of ``text`` from ``start``: where it
    ends, its closing quote with it, and where the next one begins.

    The one place that says so. A full stop after "Dr" or "approx", after "No"
    before a number, after the initial a name opens with, and any mark with a
    small letter after it, stands inside a sentence. A stop after a unit ends
    one ("26°C.", "30 min."). A few may do either ("Zone B.", "9 p.m.",
    "etc."): they end one, because a text is shown or left out by the sentence
    and a joined one takes its neighbour with it. ``sure`` keeps those whole,
    for a text about to be stored, where half a sentence would be kept."""
    begin = start
    for m in _STOP_RE.finditer(text, start):
        after = _AFTER_RE.match(text, m.end())
        if _ends_nothing(text[begin:m.start()], m.group(0), after, sure):
            continue
        begin = _SPACE_RE.match(text, m.end()).end()
        yield m.end(), begin


def sentences(text: str, sure: bool = False) -> list[str]:
    """The sentences of ``text`` in order, each without the space after it."""
    out, begin = [], 0
    for end, after in sentence_ends(text, sure=sure):
        out.append(text[begin:end])
        begin = after
    return out + ([text[begin:]] if text[begin:].strip() else [])


# A sentence's own end, which `shorten` cuts after and never marks: a whole
# sentence is not a cut one. "; " is not among them — inside a list it is
# where an item ends, and `_listed` says how many more there were.
_FULL_STOPS = (". ", "! ", "? ", ".\n", "!\n", "?\n")
# "…" straight after a sentence's end ("…malformed-event errors.…") says
# a whole sentence was cut, which it was not.
_STOP_ELLIPSIS = re.compile(r"([.!?][\"'”’)]?)\s*…(?=\s|$)")
# A list needs this many items before "and N more" reads as one.
_LIST_MIN = 3


def _listed(s: str, begin: int, limit: int) -> str:
    """``s`` up to the sentence starting at ``begin``, with that sentence's
    list kept to whole items and the rest counted ("A; B; and 6 more."),
    within ``limit`` — or "" when that sentence is no list or no item fits.
    A list is three or more items split by "; ", or by ", " after a colon."""
    rest = s[begin:]
    body_at = begin + len(rest) - len(rest.lstrip())
    body = s[body_at:]
    ends = [i for i in (body.find(e) for e in _FULL_STOPS) if i >= 0]
    if ends:
        body = body[:min(ends) + 1]
    body = body.rstrip(" .!?\n")
    lead, sep, items = "", "; ", body.split("; ")
    if len(items) < _LIST_MIN and ": " in body:
        intro, tail = body.split(": ", 1)
        lead, sep, items = intro + ": ", ", ", tail.split(", ")
    if len(items) < _LIST_MIN:
        return ""
    for keep in range(len(items) - 1, 0, -1):
        more = len(items) - keep
        out = (s[:body_at] + lead + sep.join(items[:keep]).rstrip(" ,;:")
               + f"{sep}and {more} {'other' if more == 1 else 'others'}.")
        if len(out) <= limit:
            return out
    return ""


def shorten(text, limit: int) -> str:
    """``text`` within ``limit`` characters for a card, cut by WHOLE
    sentence or WHOLE list item, never mid-clause where it can be helped.

    A finding's detail, what-to-do and a look's conclusion ended "…from its
    device page.…", "…last 29 Oct;…" and "…will be settled by your…" (#560):
    `clip` keeps most of the budget, and a card would rather lose a sentence
    than end in half of one. So the cut is the last whole sentence that
    fits (unmarked: it is a whole sentence), or — when the sentence being
    cut is a list — its whole items and how many more ("and 6 more."),
    whichever keeps more. Only text with neither (one sentence longer than
    the budget) falls back to `clip`'s word and "…". A "…" left after a
    full stop by an older cut is taken off. Text that fits is unchanged.
    """
    s = "" if text is None else str(text)
    if limit <= 0:
        return ""
    if "…" in s:
        s = _STOP_ELLIPSIS.sub(r"\1", s)
    if len(s) <= limit:
        return s
    head = s[:limit + 1]
    stop = max(head.rfind(e) for e in _FULL_STOPS)
    whole = s[:stop + 1].rstrip() if stop >= 0 else ""
    listed = _listed(s, stop + 1 if stop >= 0 else 0, limit)
    best = _quote_closed(s, max(whole, listed, key=len))
    return best if best else finished(clip(s, limit))


def _quote_closed(s: str, cut: str) -> str:
    """``cut`` (a prefix of ``s``), or — when it ends inside a quote it
    opened (more “ than ”) — the whole sentences of ``s`` before that quote
    began, so the quote and the words that introduced it go together
    (#1852: 'You told brAIn: “In the 7:30 automation, and 2 others.' was a
    remembered sentence cut as a list, and read as nothing). "" when no
    whole sentence comes before it."""
    if cut.count("“") <= cut.count("”"):
        return cut
    head = s[:cut.rfind("“")]
    stop = max(head.rfind(e) for e in _FULL_STOPS)
    return head[:stop + 1].rstrip() if stop >= 0 else ""


def whole_sentences(text, limit: int) -> str:
    """``text`` when it fits in ``limit``, else its leading WHOLE sentences
    that do, else "" — for quoting what somebody said (#1852): a remembered
    sentence is quoted whole or not at all, never cut to a word and "…"."""
    s = " ".join(str(text or "").split())
    if limit <= 0 or not s:
        return ""
    if len(s) <= limit:
        return s
    head = s[:limit + 1]
    stop = max(head.rfind(e) for e in _FULL_STOPS)
    return head[:stop + 1].rstrip() if stop >= 0 else ""


_TRAILING_MORE = re.compile(r"(?:\s*\u2026)?\s+and (\d+) more\.?$")
# Words a cut must not end on: a joining word, a preposition, an article
# or a possessive ("settled by your…" is not a sentence, #867).
_DANGLING = (" and", " or", " but", " to", " the", " a", " an", " of", " with",
             " then", " so", " near", " at", " in", " on", " for", " by",
             " your", " its", " their", " his", " her", " my", " our",
             " this", " that", " these", " those", " from", " into")


def _last_stop(body: str) -> int:
    """Index of the last character of the last whole sentence in ``body``
    that has another after it (`sentence_ends`), or -1."""
    return max((end - 1 for end, after in sentence_ends(body)
                if after < len(body)), default=-1)


def finished(text, step: bool = False) -> str:
    """``text`` as a sentence a person can read to its end (#867): never
    ending in "…" and never in "and N more.".

    A cut that stopped mid-sentence ("…none of these ent…") goes back to
    the last whole sentence it holds (never at a decimal point or an
    abbreviation); a single sentence with none is ended at its last whole
    word, less any "and"/"the" left hanging, with a full stop. A list
    counted as "and 6 more." is said "and 6 others." — the count of what
    is left out stays, it just no longer reads as a cut. Text that ends
    properly comes back as it was. A ``step`` (what to do) with no whole
    sentence is ended on a word only when two words or more are left:
    "Check the A…" is not made the step "Check."."""
    s = "" if text is None else str(text)
    out = s.rstrip()
    if out.endswith(ELLIPSIS):
        body = out[:-len(ELLIPSIS)].rstrip()
        # A "…" after a full stop says nothing was cut mid-sentence.
        if body[-1:] in ".!?":
            out = body
        else:
            stop = _last_stop(body)
            if stop > 0:
                out = body[:stop + 1].rstrip()
            else:
                body = body.rstrip(_TRAILING)
                while body.lower().endswith(_DANGLING):
                    body = body.rsplit(" ", 1)[0].rstrip(_TRAILING)
                if step and len(body.split()) < 2:
                    return s
                out = body + "." if body else ""
    m = _TRAILING_MORE.search(out)
    if m:
        n = int(m.group(1))
        out = out[:m.start()] + f" and {n} {'other' if n == 1 else 'others'}."
    return out if out != s.rstrip() else s


# Below this budget a display copy is one line — a button's label, a chip's
# summary, an option's description — and a second line saying how much was
# hidden would be longer than what it describes. Above it the copy is a
# block (a tool's input, a tool's result, a message), and the line under it
# is what tells a reader the cut is the screen's and not the model's.
NOTE_FROM = 400
# How much of the budget a line break has to keep before it is preferred
# over a plain word break. A block of JSON cut mid-line reads as broken.
_LINE_SHARE = 0.5


def shown(text, limit: int) -> str:
    """``text`` shortened for the SCREEN, saying so.

    The chat and the conversation replay draw a copy of what the CLI
    already has — a tool's input, a tool's result, a message — and nothing
    shortened here is ever sent back to Claude. "… (truncated)" cut
    mid-word said none of that, and read as Claude cutting off its own
    context. So a block is cut on a line break, else on a word, and the
    line under it says how much is shown and that Claude has the full text;
    a short one-line budget is ``clip``'s plain ellipsis. Text that fits
    comes back unchanged.
    """
    s = "" if text is None else str(text)
    if limit <= 0 or len(s) <= limit:
        return s if limit > 0 else ""
    if limit < NOTE_FROM:
        return clip(s, limit)
    head = s[:limit]
    nl = head.rfind("\n")
    if s[limit:limit + 1] == "\n":
        cut = limit
    elif nl >= int(limit * _LINE_SHARE):
        cut = nl
    elif s[limit:limit + 1].isspace():
        cut = limit
    else:
        sp = max(head.rfind(" "), head.rfind("\t"))
        cut = sp if sp >= int(limit * _WORD_SHARE) else limit
    head = head[:cut].rstrip()
    return (f"{head}\n{ELLIPSIS} display truncated: {len(head):,} of "
            f"{len(s):,} characters shown here — Claude has the full text.")


def said(exc: BaseException) -> str:
    """An exception as words for an error line: its own text, or its type's
    name when it has none. A timeout's text is empty, and "could not be
    captured: " with nothing after the colon told the owner nothing (#890).
    ``f"{exc or …}"`` is not this: an exception is always truthy."""
    return str(exc) or type(exc).__name__


__all__ = ["ELLIPSIS", "NOTE_FROM", "clip", "finished", "said", "sentence_ends",
           "sentences", "shorten", "shown"]
