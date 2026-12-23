"""A finding's words held to the household's, decided from structure.

Four readings every surface that shows a finding shares, so a check, the
overnight check and a model's row are held to one rule rather than each
writer keeping its own (#1640, #1661, #1670, #1671):

* `log_words` — the lint. What in a title or a detail is log or
  integration language rather than the house's: an id (`house_words.lint`),
  an automation named by its whole quoted alias, the bare word "entity",
  and the short closed list of phrases brAIn's own writers emitted ("Errors
  in the log from …", "… logged an error …", the dashboard's
  "'entity not available' tile"). Never a growing list of other people's
  words: what a model writes is held by its prompt (`prompt_kit`).
* `household` — what the display pass says instead, for exactly those
  shapes: the writer's own phrase by its household words, a quoted alias
  by its short name (or "An automation" when the alias is a sentence).
  Every other sentence comes back as written.
* `without_menu_paths` — an app's menu path a model wrote
  ("Lock › Settings › DoorSense") said generically, because nothing brAIn
  reads confirms it.
* `paraphrases` — whether a look's conclusion only says the row again: by
  how many of its words the row already holds, and whether it carries a
  measured fact (a figure, a time, a state) the row does not.

Pure and stdlib-only (plus two leaves), so the probes drive it directly.
"""
from __future__ import annotations

import re

import consequence
import house_words

# ---------------------------------------------------------------------------
# The lint
# ---------------------------------------------------------------------------

# An automation or script named by its alias in quotes, the way
# `checks.automations._label` writes a row's key ("Automation 'X' failed …").
# The alias ends at a quote followed by a space and a lower-case word, a
# punctuation mark or the end, so an apostrophe inside it ("it's") is part
# of the name. A model writes the word before it too ("The automation 'X'",
# "your script 'Y'"), which the words said instead already hold.
_QUOTED_ALIAS_RE = re.compile(
    r"\b(?:(?P<det>[Tt]he|[Aa]n?|[Yy]our|[Tt]his|[Tt]hat)\s+)?"
    r"(?P<kind>Automation|Script|automation|script) '(?P<alias>.+?)'"
    r"(?=\s+[a-z]|[.,:;]|$)")
# The closed list of phrases brAIn's own writers emitted, each with the
# household words the display says instead. First match wins; anchored
# ones are a whole title.
_WRITER_PHRASES = (
    (re.compile(r"^Errors in the log from Automation about (?P<t>.+)$"),
     "{t} keeps failing"),
    (re.compile(r"^Errors in the log from (?P<w>.+?) about (?P<t>.+)$"),
     "{w} keeps reporting errors about {t}"),
    (re.compile(r"^Errors in the log about (?P<t>.+)$"),
     "{t} keeps reporting errors"),
    (re.compile(r"^Errors in the log from (?P<w>.+)$"),
     "{w} keeps reporting errors"),
    (re.compile(r"\bAutomation logged an error about (?P<t>.+?)"
                r"(?= once\b| \d+ times\b|, most recently|[:.]|$)"),
     "{t} failed"),
    (re.compile(r"\blogged an error\b"), "reported an error"),
    (re.compile(r"as a red 'entity not available' tile"),
     "as a red “not available” tile"),
)
_ENTITY_WORD_RE = re.compile(r"\b(?:entity|entities)\b", re.I)
# An alias up to this long is the household's name for the automation; a
# longer one is a sentence about what it does, and a title holding it ran
# seven lines on a phone (#1640).
ALIAS_NAME_MAX = 40


def log_words(text) -> list[str]:
    """Every fragment of ``text`` that is log or integration language: the
    lint a finding's title and detail are held to. [] when it reads as the
    house's own words."""
    text = str(text or "")
    if not text:
        return []
    out = [m.group(0) for m in _QUOTED_ALIAS_RE.finditer(text)]
    for pattern, _said in _WRITER_PHRASES:
        out += [m.group(0) for m in pattern.finditer(text)]
    out += [m.group(0) for m in _ENTITY_WORD_RE.finditer(text)]
    out += house_words.lint(text, figures=False)
    seen: list[str] = []
    for frag in out:
        if frag and frag not in seen:
            seen.append(frag)
    return seen


# What an automation or script without an alias is filed under in its
# alias's place: its entity id ("automation.lock_up"), its config id (a bare
# number) or an id-style slug ("lock_up_at_night"). None is a name anybody
# gave it (#1739: a card titled by its id).
_ALIAS_ENTITY_RE = re.compile(r"(?:automation|script)\.(?P<obj>[a-z0-9_]+)")
_ALIAS_SLUG_RE = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)+")
_ALIAS_NUMBER_RE = re.compile(r"\d+")


def alias_name(alias) -> str:
    """An automation's or script's alias as a name a person would read:
    the alias as written when it is one, the words of its id when the
    alias is only an id ("automation.lock_up" and "lock_up" both read "lock
    up"), and "" for a bare config id, which holds no words. Decided from
    the id shapes Home Assistant files, never from what the words say."""
    alias = " ".join(str(alias or "").split())
    m = _ALIAS_ENTITY_RE.fullmatch(alias)
    if m:
        alias = m.group("obj")
    if _ALIAS_NUMBER_RE.fullmatch(alias):
        return ""
    if m or _ALIAS_SLUG_RE.fullmatch(alias):
        return " ".join(w for w in alias.split("_") if w)
    return alias


def _alias_said(m: re.Match) -> str:
    kind = m.group("kind").lower()
    alias = alias_name(m.group("alias"))
    det = (m.group("det") or "").lower()
    own = det if det in ("your", "this", "that") else ""
    if alias and len(alias) <= ALIAS_NAME_MAX:
        return f"{own or 'the'} “{alias}” {kind}"
    return f"{own or ('an' if kind == 'automation' else 'a')} {kind}"


def household(text) -> str:
    """``text`` with the lint's shapes said in household words: a quoted
    alias as its short name (or "an automation" for a sentence-long one),
    each of the writers' own phrases by its household words. Anything the
    lint does not read comes back exactly as written."""
    if not isinstance(text, str) or not text:
        return text
    out = _QUOTED_ALIAS_RE.sub(_alias_said, text)
    for pattern, said in _WRITER_PHRASES:
        out = pattern.sub(lambda m, s=said: s.format(**m.groupdict()), out)
    if out != text and not out.startswith("brAIn"):
        out = out[:1].upper() + out[1:]
    return out


# ---------------------------------------------------------------------------
# An app's menu path
# ---------------------------------------------------------------------------

# Three or more short parts joined by a menu arrow ("A > B > C", "A → B →
# C", "A › B › C"), optionally quoted: a model's guess at a screen inside
# somebody else's app that nothing here has read (#1661). Only the path is
# matched: each part is one or two Title-case words, so a verb before it
# and the words after it are never part of it.
_WORD = r"[A-Z][A-Za-z0-9-]*"
_PART = _WORD + r"(?: " + _WORD + r")?"
_ARROW = r"\s*(?:>|›|→|»)\s*"
_MENU_PATH_RE = re.compile(
    r"(?P<q>[“\"'‘]?)(?P<path>" + _PART + r"(?:" + _ARROW + _PART
    + r"){2,})(?P=q)(?![\w&])")
_SPLIT_ARROW_RE = re.compile(_ARROW)
_SENTENCE_START_RE = re.compile(r"(?:^|[.!?:;]\s+)$")
# Home Assistant's own top-level screens: a path that starts at one is a
# screen brAIn's steps name and Home Assistant documents, never rewritten.
HA_SCREENS = frozenset({
    "settings", "developer tools", "devices & services", "devices",
    "automations & scenes", "automations", "overview", "energy", "map",
    "logbook", "history", "media", "to-do lists", "calendar", "areas",
    "add-ons", "apps", "system", "dashboards", "people", "profile",
    "home assistant", "notifications", "integrations"})
# A number with a unit or a percentage: a reading ("Battery > 20% low"),
# never a menu.
_MEASURE_RE = re.compile(r"\d\s*(?:%|[A-Za-z°]+\b)")
MENU_SAID = "the setting for it"


def _menu_path(m: re.Match, text: str) -> str:
    whole = m.group(0)
    parts = _SPLIT_ARROW_RE.split(m.group("path"))
    lead = ""
    first = parts[0].split(" ")
    # "Open Lock > …" at a sentence's start: the first word is the verb.
    if len(first) == 2 and not m.group("q") \
            and _SENTENCE_START_RE.search(text[:m.start()]):
        lead, parts[0] = first[0] + " ", first[1]
    if parts[0].lower() in HA_SCREENS or parts[0].split(" ")[0].lower() \
            in HA_SCREENS:
        return whole
    return lead + MENU_SAID


def without_menu_paths(text) -> str:
    """``text`` with every third-party app menu path three parts deep said
    as "the setting for it". A path from Home Assistant's own screens, a
    sentence with a reading in it, and every word around a path are left as
    written."""
    if not isinstance(text, str) or not text or _MEASURE_RE.search(text):
        return text
    return _MENU_PATH_RE.sub(lambda m: _menu_path(m, text), text)


# ---------------------------------------------------------------------------
# A look that only says the row again
# ---------------------------------------------------------------------------

_WORD_RE = re.compile(r"[a-z][a-z'’]{2,}")
_FIGURE_RE = re.compile(r"\d+(?:[.:]\d+)?")
# Words that carry no claim of their own in any sentence: articles,
# pronouns, auxiliaries, conjunctions. Grammar, not a vocabulary of the
# house.
_GRAMMAR = frozenset(
    "the and for that this these those with from was were has have had its "
    "it's are but not you your they them their then than when what which "
    "who will would could should there here about into over only also been "
    "being does did just more most some such very can may might must shall "
    "our out all any each every one both".split())
_STATE_SAID_RE = re.compile(
    r"\b(?:is|was|are|were|reads?|reading|shows?|showed|stays?|stayed|"
    r"stuck|still|now|went|goes|turned)\s+(?:still\s+|now\s+)?([a-z_]+)")
# A paraphrase holds at most this share of words the row does not.
PARAPHRASE_NEW_SHARE = 0.5


def _stem(word: str) -> str:
    w = word.replace("’", "'").rstrip("'s") if word.endswith(("'s", "’s")) \
        else word
    for suffix, repl in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""),
                         ("s", "")):
        if w.endswith(suffix) and len(w) - len(suffix) >= 3:
            w = w[:-len(suffix)] + repl
            break
    if len(w) > 3 and w[-1] == w[-2]:
        w = w[:-1]
    return w


def _content(text: str) -> set[str]:
    return {_stem(w) for w in _WORD_RE.findall(str(text or "").lower())
            if w not in _GRAMMAR}


def _facts(text: str) -> set[str]:
    """The measured facts a sentence carries: its figures and times, and
    the states Home Assistant reports from a closed vocabulary."""
    low = str(text or "").lower()
    out = set(_FIGURE_RE.findall(low))
    # A state only where the sentence says something IS in it ("reads
    # locked", "is off"): "on" and "open" are prepositions and verbs too.
    out |= {m.group(1) for m in _STATE_SAID_RE.finditer(low)
            if m.group(1) in consequence.CLOSED_STATES}
    return out


def paraphrases(reason, *texts) -> bool:
    """Whether a look's ``reason`` only says ``texts`` (the row's title,
    claim and detail) again: no figure, time or state they do not already
    carry, and at most `PARAPHRASE_NEW_SHARE` of its words new. A reason
    with a measured fact of its own is never one."""
    said = str(reason or "").strip()
    if not said:
        return False
    own = " ".join(str(t or "") for t in texts if t)
    if not own.strip():
        return False
    if _facts(said) - _facts(own):
        return False
    words = _content(said)
    if not words:
        return True
    new = words - _content(own)
    return len(new) / len(words) <= PARAPHRASE_NEW_SHARE


# ---------------------------------------------------------------------------
# One fact once: title, detail and step each have their own job (#1845)
# ---------------------------------------------------------------------------

# A sentence is a restatement only with at least this many words of its own
# that carry a claim (a short step, "Check the hall sensor.", never is one),
# no figure, time or state the earlier fields lack, and at most this share
# of its words new. Stricter than `paraphrases`, because what it drops is
# stored: a step or a detail sentence that adds anything stays.
RESTATE_MIN_WORDS = 4
RESTATE_NEW_SHARE = 0.25
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9“\"'(])")
# Grammar's negation: a sentence that turns the earlier one round ("is not
# open" after "is open") says something new whatever its words.
_NEGATION_RE = re.compile(r"\b(?:not|no|never|none|nothing)\b|n[’']t\b", re.I)


def _negated(text: str) -> bool:
    return bool(_NEGATION_RE.search(str(text or "")))


def restates(sentence, *texts) -> bool:
    """Whether ``sentence`` only says ``texts`` again."""
    said = str(sentence or "").strip()
    own = " ".join(str(t or "") for t in texts if t)
    if not said or not own.strip():
        return False
    words = _content(said)
    if len(words) < RESTATE_MIN_WORDS:
        return False
    if _facts(said) - _facts(own):
        return False
    if _negated(said) and not _negated(own):
        return False
    return len(words - _content(own)) / len(words) <= RESTATE_NEW_SHARE


def _without_restated(text: str, *earlier) -> str:
    """``text`` without the sentences that restate ``earlier``, or ``text``
    as it was when every sentence would go (a field is never emptied)."""
    parts = [p for p in _SENTENCE_SPLIT_RE.split(str(text or "").strip()) if p]
    kept = [p for p in parts if not restates(p, *earlier)]
    if not kept or len(kept) == len(parts):
        return text
    return " ".join(kept)


def said_once(row: dict) -> dict:
    """A model-written finding with each fact said once, at filing (#1845):
    a detail sentence that only restates the title (``text``, ``claim``) is
    dropped, and so is a step sentence that only restates the title or the
    detail. Decided by overlap and measured facts, never by a list of
    words; `text`, the dedupe key, is never touched, and a stored row is
    never rewritten (this runs where a model's row is filed)."""
    if not isinstance(row, dict):
        return row
    title = [row.get("text"), row.get("claim")]
    out = dict(row)
    if isinstance(out.get("detail"), str) and out["detail"]:
        out["detail"] = _without_restated(out["detail"], *title)
    if isinstance(out.get("fix"), str) and out["fix"]:
        out["fix"] = _without_restated(out["fix"], *title, out.get("detail"))
    return out
