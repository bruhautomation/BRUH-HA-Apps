"""What a stored fact says, and how a person's words become one.

The wording half of the facts store, with no store in it: which replies
say nothing, how a guess answered Yes and a reply under a report are filed as
statements, and the few shapes Knowledge says differently from how they are
stored. `facts_store` re-exports what its readers used to find there.

Two rules hold everywhere here. A question is never stated as a fact:
`statement` turns an answered one into what was confirmed, or into nothing,
and one a person typed is kept in quotes (`facts_store._stated`). And a reply read on its own ("we leave it on for the cat") says nothing about which thing it
means, so what is filed names it.

A leaf on purpose: `hypotheses`, the facts store and the panel's areas all
import it, so it imports none of them.
"""
from __future__ import annotations

import re
import time

import textclip

# ---------------------------------------------------------------------------
# A reply that says nothing, and a note about the software, are not facts
# ---------------------------------------------------------------------------
#
# The reason box under Ignore is optional and what people type in it is
# often only "that's fine" — an acknowledgement, not a fact about the house.
# Filed as it was, it became a fact whose whole text was "That's fine" (the
# exception rule's text) and a memory line ending "because: That's fine".
# This is a small explicit set of WHOLE replies, never a word gate over
# prose: "that's fine in winter" is a reason and stays one.
ACKNOWLEDGEMENTS = frozenset({
    "that's fine", "thats fine", "that is fine", "it's fine", "its fine",
    "it is fine", "fine", "ok", "okay", "all good", "yes", "no", "thanks",
    "thank you",
})
_ACK_WORDS = max(len(a.split()) for a in ACKNOWLEDGEMENTS)


def bare_acknowledgement(text) -> bool:
    """A whole reply that only acknowledges ("ok", "that's fine"), or that is
    nothing but several of them ("yes, that's fine")."""
    body = str(text or "").lower().replace("\u2019", "'")
    words = re.sub(r"[\s.,!;:–—-]+", " ", body).split()
    if not words:
        return False
    while words:
        for n in range(min(_ACK_WORDS, len(words)), 0, -1):
            if " ".join(words[:n]) in ACKNOWLEDGEMENTS:
                words = words[n:]
                break
        else:
            return False
    return True


_WS_RE = re.compile(r"\s+")
_ENDS_ASKING = re.compile("[?\uff1f\u061f][\\s)]*$")
_QUOTED_WHOLE = re.compile("^[\"“](.*)[\"”]$", re.S)
_QUOTES_ASKING = re.compile("[?\uff1f\u061f]\\s*[\"”»」]")
# How many words a sentence that only asks for the Yes has ("Is that right?").
TAG_WORDS = 3
# How a guess asks for a Yes after it has said the thing: one word after a
# dash or a comma ("... all year — right?"). Told by its place, never by
# which word it is.
_TAG_RE = re.compile("(?:\\s*[—–]+|\\s+-+|\\s*,)\\s*[^\\s,?\uff1f\u061f]+\\s*"
                     "[?\uff1f\u061f]\\s*$")


def one_line(text) -> str:
    return _WS_RE.sub(" ", str(text or "")).strip()


def asks(text) -> bool:
    """A text that ends as a question. One that quotes a question ("... to:
    “is it on?”") is a statement."""
    body = str(text or "").strip()
    whole = _QUOTED_WHOLE.match(body)
    return bool(_ENDS_ASKING.search(whole.group(1) if whole else body))


def puts_a_question(text) -> bool:
    """A text that asks, or that quotes something asking."""
    return asks(text) or bool(_QUOTES_ASKING.search(str(text or "")))


def statement(text, fact: str = "") -> str:
    """What a guess somebody said Yes to is filed as, or "" for nothing.

    The statement its writer gave (``fact``), else the guess without its
    asking: a closing "— right?", or a last sentence of a word or three. One
    that is a question and nothing else has no statement in it, and the
    question with a date is not something brAIn knows: History keeps it with
    its answer, and memory gets no line."""
    fact = one_line(fact)
    if fact and not asks(fact):
        return fact
    said = without_asking(text)
    return "" if asks(said) else said


def states(text, fact: str = "") -> bool:
    """Whether a Yes to this guess has a statement to file. One that has none
    is not asked at all (`hypotheses.propose`)."""
    return bool(statement(text, fact))


def said_yes(text, day: str = "") -> str:
    """A question as what happened to it, on ``day`` (today unless given):
    for a Yes somebody added words to, and for what an older version stored.
    The consolidator writes the statement and the fact takes it over
    (`facts_store.reconcile`)."""
    day = str(day or "") or time.strftime("%Y-%m-%d")
    return f"The household said yes on {day} to: “{one_line(text)}”."


def without_asking(text) -> str:
    """A guess less the part that only asks for the Yes. It still `asks` when
    it was a question and nothing else."""
    parts = textclip.sentences(_TAG_RE.sub("", one_line(text)).strip(),
                               sure=True)
    while len(parts) > 1 and asks(parts[-1]) \
            and len(parts[-1].split()) <= TAG_WORDS:
        parts.pop()
    return " ".join(parts).strip()


_SAID_YES_RE = re.compile(
    "^The household said yes on (?P<day>\\d{4}-\\d{2}-\\d{2}) to: "
    "“(?P<claim>.+?)”\\.(?P<note> .+)?$", re.S)
_CONFIRMED_LEAD = "Confirmed by the homeowner: "
_HEARD_RE = re.compile(
    "^(?P<about>.+?): the household said [“\"](?P<words>.+)[”\"]\\.$", re.S)
_HEARD_ALONE_RE = re.compile(
    "^The household said: [“\"](?P<words>.+)[”\"]\\.$", re.S)
_ANSWERED_RE = re.compile(
    "^Asked “(?P<asked>.+?)”, the homeowner answered: (?P<answer>.+)$",
    re.S)
_YES_OR_NO_RE = re.compile(
    r"(?i)^\W*(?:yes|yeah|yea|yep|yup|sure|no|nope|nah|never|ok|okay)\b")
# A question that asks for a thing, by the word its last clause opens with.
_ASKS_FOR_RE = re.compile(
    r"(?i)(?:^|.*[,:;.!]\s+)(?:what|where|when|which|who|whose|why|how)\b[^,]*$")


def _yes_or_no(asked, answer) -> bool:
    """An answer that says nothing without its question: a short one that
    opens with a yes or a no, or a word or two ("of course", "not really") to
    a question that takes one."""
    words = len(re.findall(r"\w[\w'\u2019]*", str(answer or "")))
    return bare_acknowledgement(answer) or 0 < words <= 6 and bool(
        _YES_OR_NO_RE.match(str(answer))
        or words < 3 and not _ASKS_FOR_RE.match(one_line(asked)))


def confirmed_question(text) -> str:
    """The question a stored line says somebody confirmed, or ""."""
    body = one_line(text)
    if body.startswith(_CONFIRMED_LEAD):
        body = body[len(_CONFIRMED_LEAD):]
    return body if asks(body) else ""


def agreed(text) -> tuple[str, str]:
    """The question behind a line filed from a Yes that has no statement in
    it, in either of the shapes one was stored as, and what the person added
    to their Yes. ("", "") for any other line."""
    said = _SAID_YES_RE.match(one_line(text))
    if said:
        return said.group("claim"), (said.group("note") or "").strip()
    return confirmed_question(text), ""


def claim_of(text) -> str:
    """What a line claims about the house, without the words saying how it
    was learned: the consolidator files the claim, so this is what is looked
    for in the document."""
    body = str(text or "").strip()
    said = _SAID_YES_RE.match(body)
    if said:
        return said.group("claim") + (said.group("note") or "")
    heard = _HEARD_RE.match(body)
    if heard:
        return f"{heard.group('about')}: {heard.group('words')}"
    if body.startswith(_CONFIRMED_LEAD):
        return body[len(_CONFIRMED_LEAD):]
    return body


def fold(words) -> set[str]:
    """Words with a plural or a third person's "s" off, for finding one: "when
    do the bins go out" is about "bin day", and "runs" is "run"."""
    return {w[:-1] if len(w) > 3 and w[-1] == "s" and w[-2] != "s" else w
            for w in words}


def names_one(text, names) -> bool:
    """Whether a text says one of ``names``, as whole words."""
    body = str(text or "").casefold()
    for name in names or ():
        name = one_line(name).casefold()
        if name and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", body):
            return True
    return False


def heard(words, subject: str = "") -> str:
    """Words that do not say what they are about, filed with what they were
    typed under."""
    subject, words = one_line(subject), one_line(words).rstrip(".")
    if not subject:
        return f"The household said: “{words}”."
    return (f"{subject[:1].upper()}{subject[1:]}: the household said "
            f"“{words}”.")


def taught(words, fact: str = "", names=()) -> tuple[str, str]:
    """What to file for words a person asked brAIn to remember, and the words
    themselves where the two differ (the row's ``said_words``).

    ``names`` is what they were typed under, as the house calls it (the thing
    itself first), empty when it was nothing in particular. ``fact`` is the
    sentence the interpreter wrote for them, taken only when it is a statement
    and says one of ``names``. Without one, words that say it themselves are
    filed as typed and any others under it; a question is quoted as it is
    filed (`facts_store._stated`). ("", "") for a bare "that's fine"."""
    words, fact = one_line(words), one_line(fact)
    names = [one_line(n) for n in names if one_line(n)]
    if not words or bare_acknowledgement(words):
        return "", ""
    if fact and not asks(fact) and (not names or names_one(fact, names)):
        return fact, "" if fact.casefold() == words.casefold() else words
    if not names or names_one(words, names):
        return words, ""
    return heard(words, names[0]), ""


# ---------------------------------------------------------------------------
# The things of the house a text names
# ---------------------------------------------------------------------------

_NAME_WORD_RE = re.compile(r"\w+")


def name_index(names: dict, rooms=()) -> dict:
    """``{first word: [(words, entity id)]}``, longest first, for `named_in`.

    Only a name of two words or more that one thing alone has and no room is
    called: "Lamp", or a name two devices share, says nothing about which."""
    held: dict[tuple, list[str]] = {}
    for eid, name in (names or {}).items():
        words = tuple(_NAME_WORD_RE.findall(str(name or "").casefold()))
        if len(words) > 1:
            held.setdefault(words, []).append(str(eid))
    for room in rooms or ():
        held.pop(tuple(_NAME_WORD_RE.findall(str(room or "").casefold())), None)
    index: dict[str, list] = {}
    for words, ids in held.items():
        if len(ids) == 1:
            index.setdefault(words[0], []).append((words, ids[0]))
    for rows in index.values():
        rows.sort(key=lambda row: (-len(row[0]), row[1]))
    return index


def named_in(text, index: dict) -> list[str]:
    """The entities a text calls by name, in its order, the longest name at
    each place ("Pantry freezer door" is not also "Pantry freezer")."""
    words = _NAME_WORD_RE.findall(str(text or "").casefold()) if index else []
    out: list[str] = []
    at = 0
    while at < len(words):
        hit = next(((name, eid) for name, eid in index.get(words[at]) or ()
                    if tuple(words[at:at + len(name)]) == name), None)
        if hit and hit[1] not in out:
            out.append(hit[1])
        at += len(hit[0]) if hit else 1
    return out


# The sentence a Wrong with a reason files (server's `FINDING_VERBS`), read
# back so a stored one whose reason was only an acknowledgement is known.
_NOTED_WRONG_RE = re.compile(
    r'^brAIn reported: ".*"\. The homeowner says that is not a problem '
    r"here, because:\s*(.*)$", re.S)


# What Knowledge shows for a stored fact (`shown_text`, #1870). The stored
# text is never changed — it is the fact's key, and memory.md's reader
# reads it whole — and only these shapes, each one brAIn's own or Home
# Assistant's own and identified exactly, are said differently on screen;
# every other sentence is shown as written.
#
# 1. The two endings' templates (`server.FINDING_VERBS["wrong"]["noted"]`,
#    and the hypothesis Wrong / `brain-memory.sh`'s guessed line): the claim
#    and the household's reason, without the scaffolding round them.
_TEMPLATE_RE = re.compile(
    r'^brAIn (?P<how>reported|guessed): "(?P<claim>.+)"\. The homeowner says '
    r"that is (?:not a problem here|wrong), because:\s*(?P<why>.*)$", re.S)
# 2. A sentence that carries one of brAIn's own commands in backticks
#    (`brain undo`, `ha reload`): it is about brAIn's tooling, not the house,
#    and is left out when the fact has another sentence to show.
_COMMAND_RE = re.compile(r"`(?:brain|ha)\s+[a-z][\w-]*[^`]*`")
# 3. Home Assistant's own configuration files by name, said as what they
#    hold ("the automations file"). Any other file name is left as written.
_HA_FILES = {"automations": "the automations file", "scripts": "the scripts file",
             "scenes": "the scenes file", "configuration": "Home Assistant's configuration",
             "customize": "the customisation file", "groups": "the groups file",
             "secrets": "the secrets file"}
_HA_FILE_RE = re.compile(
    r"(?:\b(?:the|in|from|to)\s+)?`?(?:/config/)?\b(" + "|".join(_HA_FILES)
    + r")\.ya?ml\b`?(?:\s+file\b)?", re.I)
# 4. The record a fix files when it worked (`server`'s "brAIn fixed this on
#    <date>: <finding> — <changed>"): the part after the dash is the fix
#    run's `changed` list, developer lines by the `fixer` contract (an
#    entity id, a file, the edit), so the screen says the date and what was
#    fixed, and Details-level lines stay in the stored record.
_FIXED_RE = re.compile(
    r"^brAIn fixed this on (?P<date>\d{4}-\d{2}-\d{2}): (?P<what>.+?) — .+$", re.S)
# 5. A Wrong with no reason (server's `FINDING_VERBS["wrong"]["memory"]`):
#    "Not a problem in this home: <the whole report>". What was learned is
#    that the household asked not to hear about it, not the report's alarm
#    (#2441), so it is said as that request, by what it was about.
_QUIET_RE = re.compile(r"^Not a problem in this home: (?P<claim>.+)$", re.S)


# A reason or an answer of nothing but these says nothing, and is not quoted.
_NO_WORDS = " \t\n.,;:!?\u2026-\u2013\u2014\"'`\u201c\u201d\u2018\u2019"


def _why_said(why: str) -> str:
    why = why.strip()
    if not why.strip(_NO_WORDS):
        return ""
    if not why.startswith("brAIn"):
        why = why[:1].upper() + why[1:]
    return _stop(why)


def _stop(words: str) -> str:
    words = words.strip()
    return words if words.endswith((".", "!", "?")) else words + "."


def shown_text(text, about: str = "", reported: str = "",
               room: str = "", asked: str = "", words: str = "",
               turned_down: str = "") -> str:
    """A stored fact as Knowledge says it (see the shapes above): one of the
    endings' templates as what was learned, a fix's
    record as its date and what was fixed, a sentence holding a backticked
    brAIn command dropped when another remains, and Home Assistant's own
    configuration files by what they hold. Anything else is returned exactly
    as stored.

    ``about`` is the thing the fact is about as the house names it, or "", and
    ``room`` the room when it is about no one thing. What a person typed under
    a report or a question seldom names it, and a name in front of it ("Furnace:
    we do it ourselves") is no sentence: a reason given with a Wrong is said as
    what the household said about it, and an answer with the question it
    answered (``asked`` and ``words``, for one stored without them). A rule's
    text (``reported`` is the report it answered) is led by the name, because
    brAIn words some of those itself.

    A dismissed report (#2441) is said as what was learned: the household's
    own reason where it names the thing, else that what was reported is not a
    problem here (`_no_problem`, #3253: their words are the line under it,
    `shown_behind`), and with no reason "You asked not to hear about
    <``about``>", or, with no subject, the report's first sentence quoted as
    what was asked about. ``turned_down`` is the report behind words that were
    filed without it, where the record of the answer has it. The report's
    alarm is never stated as the fact."""
    raw = str(text or "")
    body = raw.strip()
    found = _TEMPLATE_RE.match(body)
    if found and found.group("how") == "reported":
        why = found.group("why")
        if bare_acknowledgement(why) or not _why_said(why):
            return _asked_quiet(found.group("claim"), about)
        return _no_problem(found.group("claim"), why, about or room)
    if found:
        # What the household said is what is known; the guess it put right is
        # under it (`shown_behind`). Read first, a rejected guess is taken for
        # something brAIn believes. With no answer in it, the guess is all.
        why = found.group("why")
        if not bare_acknowledgement(why) and _why_said(why):
            if not (about or room) or names_one(why, [about or room]):
                return _why_said(why)
            return _said_about(why, about or room)
        claim = without_asking(found.group("claim"))
        if asks(claim):
            return f"You said no to “{_unquoted(claim)}”."
        return f"Not true here: {claim.rstrip('.')}."
    quiet = _QUIET_RE.match(body)
    if quiet:
        return _asked_quiet(quiet.group("claim"), about)
    if reported:
        # The rule a Wrong set, or the reason kept with one: stored as typed,
        # or as this module's own words when none was given.
        if body in (exception_text(reported, ""), exception_text("", "")):
            return _asked_quiet(reported, about)
        return _led_by(body, about or room, reported)
    question, answer = question_of(body, asked, words)
    if question and answer.strip(_NO_WORDS):
        # An answer says little without its question, so both are in it.
        return (f"The household said “{_unquoted(answer).rstrip('.')}” when brAIn asked "
                f"“{_unquoted(question)}”.")
    heard_as = _HEARD_RE.match(body)
    if turned_down and heard_words(body):
        return _no_problem(turned_down, heard_words(body), about or room)
    if heard_as and heard_as.group("words").strip(_NO_WORDS):
        # What they were answering is the line under it (`shown_behind`):
        # "All good" about a lamp does not say what is.
        return _said_about(heard_as.group("words"), heard_as.group("about"))
    if body.startswith(_CONFIRMED_LEAD) and body[len(_CONFIRMED_LEAD):].strip():
        return body[len(_CONFIRMED_LEAD):].strip()
    said_yes = _SAID_YES_RE.match(body)
    if said_yes:
        import numfmt  # noqa: PLC0415 — leaf, lazy
        return (f"The household said yes on {numfmt.said_dates(said_yes.group('day'))} "
                f"to: “{_unquoted(said_yes.group('claim'))}”.{said_yes.group('note') or ''}")
    fixed = _FIXED_RE.match(body)
    if fixed:
        import numfmt  # noqa: PLC0415 — leaf, lazy
        what = fixed.group("what").strip().rstrip(".")
        return f"brAIn fixed this on {numfmt.said_dates(fixed.group('date'))}: {what}."
    out = body
    if _COMMAND_RE.search(out):
        keep = [p for p in _clauses(out) if not _COMMAND_RE.search(p)]
        if keep:
            out = " ".join(keep).rstrip(";,")
            if out and out[-1] not in ".!?":
                out += "."
    if _HA_FILE_RE.search(out):
        def said(m: re.Match) -> str:
            lead = m.group(0)[:len(m.group(0)) - len(m.group(0).lstrip())]
            pre = re.match(r"(?i)(the|in|from|to)\s+", m.group(0).strip())
            word = _HA_FILES[m.group(1).lower()]
            if pre and pre.group(1).lower() != "the":
                return f"{lead}{pre.group(1)} {word}"
            return lead + word
        opens = _HA_FILE_RE.match(out) is not None
        out = _HA_FILE_RE.sub(said, out)
        if opens:
            out = out[:1].upper() + out[1:]
    return out if out != body else raw


def _led_by(words: str, about: str, reported: str = "") -> str:
    """A person's words after the thing they are about, unless they name it.
    With nothing to name, after what was reported, quoted."""
    about = one_line(about)
    if about and not names_one(words, [about]):
        return f"{about[:1].upper()}{about[1:]}: {_stop(words)}"
    if reported and not about:
        return f"About “{_first_sentence(reported)}”: {_stop(words)}"
    return _why_said(words)


def _said_about(words: str, about: str) -> str:
    """A person's words quoted in a sentence that says what they are about."""
    return (f"The household said “{_unquoted(words).rstrip('.')}” about "
            f"{one_line(about)}.")


def _no_problem(claim: str, why: str, about: str) -> str:
    """What an Ignore with a reason taught (#3253): the reason where it says
    what it is about ("The dryer only reports while it runs"), else what the
    press itself said, that the thing reported is no problem here. "It only
    reports while it runs" on its own never says what "it" is."""
    if names_one(why, [about]):
        return _why_said(why)
    return f"Not a problem here: {_first_sentence(claim)}."


def heard_words(text) -> str:
    """The words in a line filed as "<thing>: the household said “…”." or
    "The household said: “…”.", or ""."""
    body = one_line(text)
    found = _HEARD_RE.match(body) or _HEARD_ALONE_RE.match(body)
    words = found.group("words") if found else ""
    return words if words.strip(_NO_WORDS) else ""


def own_record(text) -> bool:
    """A sentence brAIn writes around a person's answer: a report or a guess
    with their reason, or a question with their answer. It is a statement even
    where their words end in a question mark."""
    body = one_line(text)
    return bool(_TEMPLATE_RE.match(body) or _ANSWERED_RE.match(body))


def _unwrapped(text: str) -> str:
    """brAIn's own record without a second "the household said" round it,
    which older versions put there when the reason ended as a question."""
    words = heard_words(text)
    return words if own_record(words) else text


# A quoted name or phrase inside a sentence that is itself put in quotes. The
# mark for inches ("a 19\" rack") opens after a figure, so it is not one.
_PAIR_RE = re.compile("(?<!\\w)[\"“]([^\"“”]+)[\"”](?!\\w)")


def _unquoted(text) -> str:
    """A text without the marks round what it quotes, for putting it in quotes
    itself. Every word stays."""
    out, was = one_line(text), None
    while out != was:       # the inner pair of two goes first
        out, was = _PAIR_RE.sub(r"\1", out), out
    return out


def question_of(text, asked: str = "", words: str = "") -> tuple[str, str]:
    """brAIn's question behind a fact that is an answer to it, and the answer:
    out of the line, or as its row holds them (``asked``, ``words``) for a
    line that is only "<what it is about>: <the answer>". ("", "") for any
    other line."""
    body = one_line(text)
    found = _ANSWERED_RE.match(body)
    if found:
        return one_line(found.group("asked")), one_line(found.group("answer"))
    words, asked = one_line(words), one_line(asked)
    if words and asks(asked) and body.rstrip(".").endswith(": " + words.rstrip(".")):
        return asked, words
    return "", ""


def subject_of(text, asked: str = "") -> tuple[str, bool]:
    """What a person's reply on file is about, for telling a statement made of
    it from another: the name it is filed under (True), else the question or
    report it answered (False)."""
    body = one_line(text)
    found = _ANSWERED_RE.match(body) or _TEMPLATE_RE.match(body)
    if found:
        return found.group("asked" if found.re is _ANSWERED_RE else "claim"), False
    head, sep, _words = body.partition(": ")
    return (head, True) if sep else (one_line(asked), False)


def yes_or_no(text, asked: str = "", words: str = "") -> bool:
    """An answer that is only a yes or a no to its question."""
    question, answer = question_of(text, asked, words)
    return bool(answer) and _yes_or_no(question, answer)


def _clauses(text) -> list[str]:
    """The sentences of a text, each split at its ";" as well."""
    return [p for s in textclip.sentences(text)
            for p in re.split(r"(?<=;)\s+", s) if p.strip()]


def _first_sentence(text) -> str:
    return next(iter(_clauses(_unquoted(text))), "").strip().rstrip(".;")


def _asked_quiet(claim: str, about: str) -> str:
    """"You asked not to hear about <about>.", or with no subject the
    report's first sentence quoted as what was asked about."""
    about = " ".join(str(about or "").split())
    if about:
        return f"You asked not to hear about {about}."
    return (f"You asked not to hear about this again: "
            f"“{_first_sentence(claim)}”.")


def shown_behind(text, shown: str, asked: str = "", words: str = "",
                 turned_down: str = "") -> dict:
    """What a fact came from, for its row in Knowledge: brAIn's question
    (``question``) or report (``report``), and what is said under the fact
    itself: the guess somebody put right (``guess``), the household's own
    words (``source``), or the report that quoted words answered
    (``answered``). Less what ``shown`` says already. ``asked`` and ``words``
    are the row's own."""
    body = one_line(text)
    found, heard_as = _TEMPLATE_RE.match(body), _HEARD_RE.match(body)
    question, answer = question_of(body, asked, words)
    if found:
        out = {"report": found.group("claim")} \
            if found.group("how") == "reported" \
            else {"guess": without_asking(found.group("claim"))}
        out["source"] = _why_said(found.group("why"))
    elif question:
        out = {"question": question, "source": answer}
    else:
        report = turned_down or asked
        quoted = heard_as and not turned_down \
            and _unquoted(heard_as.group("words")).rstrip(".") in one_line(shown)
        out = {"question" if asks(report) else "answered" if quoted
               else "report": one_line(report),
               "source": words or heard_words(body)}
    def bare(t) -> str:
        return re.sub("[\"“”]", "", one_line(t)).rstrip(".").casefold()
    return {k: v for k, v in out.items() if v and bare(v) not in bare(shown)}


# A sentence a run wrote for the store, as a person reads it. Each shape is one
# that is identified exactly, and everything else in the text stays.
_ID_RE = re.compile(r"`?\b([a-z_]+\.[a-z0-9_]+)\b`?")
# One or more ids on their own in brackets: said after what they are the id of.
_IDS_ASIDE_RE = re.compile(
    r"\s*\((`?\b[a-z_]+\.[a-z0-9_]+\b`?(?:\s*(?:,|/|&|and)\s*"
    r"`?\b[a-z_]+\.[a-z0-9_]+\b`?)*)\)")
# In brackets, and holding an underscore, one of a thing with no actions is an
# id whether or not the house still has it: `light.turn_on` is an action, and
# "weather.com" a website.
_GONE_RE = re.compile(r"(?:binary_sensor|sensor|device_tracker|person|weather|zone)"
                      r"\.[a-z0-9]+_[a-z0-9_]+|(?:binary_sensor|device_tracker)"
                      r"\.[a-z0-9_]+")
# Cut only where nothing is left unfinished: after a full stop, "not a problem"
# or "do not raise it". "The fan is preset to (low)" is the fan's setting.
_SURE_RE = re.compile(
    r"(?:(?<=[.!?])|(?<=not a problem)|(?<=do not raise it)"
    r"|(?<=don['\u2019]t raise it))"
    r"\s*\((high|medium|low)\)\s*\.?$|\s*\((?:high|medium|low) confidence\)\s*\.?$",
    re.I)
_SURE = {"high": 0.9, "medium": 0.7, "low": 0.4}
# One shape: a sentence that something does not matter to them, then the
# instruction. After any other clause ("When the dog is home, do not raise
# it") the instruction is what the fact says, or is about the thing itself.
_LEAVE_IT_RE = re.compile(
    r"(?P<says>(?:^|(?<=[.!?]\s))"
    r"(?:(?!\b(?:if|when\w*|unless|until|while|because|since|as|though|although"
    r"|wh(?:at|o|ich|ere)\w*|that|but|except|only|once|before|after)\b)[^.;!?])*"
    r"\b(?:does not|doesn['\u2019]t|do not|don['\u2019]t) matter"
    r" to the (?:homeowners?|household))"
    r"(?P<end>[;,.])\s+(?:do not|don['\u2019]t) raise it(?P<again> again)?\.?$", re.I)
_THE_HOMEOWNER_RE = re.compile(r"\b(to|by|for|from|with) the homeowner(?=[.,;:)]|$)")


def without_ids(text, names=None, about=()) -> str:
    """A text without the entity ids it is known to hold: one in brackets left
    out, any other as the name the house has for it. Known are the ones in
    ``names`` and in ``about`` (what the fact is filed under, so a device that
    is gone is still known), and in brackets also `_GONE_RE`. A word is never
    taken for one because it has a dot in it."""
    names = names or {}

    def known(eid: str) -> bool:
        return eid in names or eid in about

    def aside(m: re.Match) -> str:
        return "" if all(known(e) or _GONE_RE.fullmatch(e)
                         for e in _ID_RE.findall(m.group(1))) else m.group(0)

    def named(m: re.Match) -> str:
        eid = m.group(1)
        if not known(eid):
            return m.group(0)
        name = str(names.get(eid) or "")
        return name if name and name != eid \
            else eid.partition(".")[2].replace("_", " ")
    return _ID_RE.sub(named, _IDS_ASIDE_RE.sub(aside, str(text or "")))


def plainly(text, confidence=None) -> str:
    """A run's own sentence without what it wrote for the store: how sure it
    was, in brackets at the end (`_SURE_RE`, and only the word this fact is
    filed with), the instruction not to raise what does not matter to them
    (`_LEAVE_IT_RE`), and "the homeowner" where that is who is reading."""
    out = str(text or "")
    sure = _SURE_RE.search(out)
    if sure and (sure.group(1) is None
                 or _SURE[sure.group(1).lower()] == confidence):
        out = _stop(out[:sure.start()]) if out.endswith(".") \
            else out[:sure.start()]
    out = _LEAVE_IT_RE.sub(
        lambda m: m.group("says")
        + (". brAIn" if m.group("end") == "." else ", so brAIn")
        + f" won't raise it{m.group('again') or ''}.", out)
    return _THE_HOMEOWNER_RE.sub(r"\1 you", out)


# Whose words a fact is stored in when a person typed it.
_TYPED = frozenset({"correction", "person", "panel", "you", "user", "person-edit"})


def shown_row(row: dict, names: dict, asked: str = "", words: str = "",
              turned_down: str = "") -> dict:
    """What Knowledge says for a stored row, where that differs from its text
    (``shown``), and what is behind it (``shown_guess`` and the rest,
    `shown_behind`). ``names`` is what the house calls each subject, and
    ``turned_down`` the report the record says these words turned down."""
    import personality  # noqa: PLC0415 — only here, and it reads a file
    text, subj = str(row.get("text") or ""), str(row.get("subject") or "")
    every = {subj, *map(str, row.get("subjects") or ())}
    # What it is about, as the house names it: only a name the names map
    # holds, never a word made up for it.
    name = str(names.get(subj) or "")
    plain = without_ids(_unwrapped(text), names, every)
    turned_down, asked, words = (without_ids(t, names, every)
                                 for t in (turned_down, asked, words))
    said = without_ids(row.get("stated"), names, every) or shown_text(
        plain, name if "." in subj else "",
        room=name if subj.startswith("area:") else "", asked=asked, words=words,
        turned_down=turned_down, reported=without_ids(row.get("about"), names, every))
    if said != plain or str(row.get("source") or "") not in _TYPED:
        said = personality.speak(plainly(said, row.get("confidence")))
    out = {} if said == text else {"shown": said}
    behind = shown_behind(plain, said, asked or str(row.get("about") or ""), words,
                          turned_down)
    # A person's own words are never reworded, only read without the ids.
    out.update({f"shown_{k}": without_ids(v, names, every) if k == "source"
                else personality.speak(plainly(without_ids(v, names, every),
                                               row.get("confidence")))
                for k, v in behind.items()})
    return out


def acknowledged_correction(text) -> bool:
    """A filed Wrong whose whole reason was an acknowledgement."""
    found = _NOTED_WRONG_RE.match(str(text or "").strip())
    return bool(found) and bare_acknowledgement(found.group(1))


# How Morph's or brAIn's own screens behave — full screen in the companion
# app, pull-to-refresh, safe-area insets — is a note about software, and it
# was filed under "The house". Both halves are needed, `about_brain`'s
# rule: the text names one of the two panels (or the companion app), AND it
# describes how a screen behaves. "The kitchen tablet shows the Morph
# dashboard" names Morph and says nothing about a screen's behaviour, and
# "brAIn reads the hall sensor" names brAIn and no screen at all.
_NAMES_PANEL_RE = re.compile(
    r"\bmorph\b|\bbrain'?s? (?:own )?(?:panel|dashboard|ui|interface|"
    r"screen|page|app)\b|\bcompanion app\b", re.I)
_SCREEN_RE = re.compile(
    r"\bfull[- ]?screen\b|\bpull[- ]to[- ]refresh\b|\bsafe[- ]?area\b|"
    r"\binsets?\b|\bviewport\b|\biframe\b|\bscroll(?:s|ing|bar)?\b|"
    r"\bswipe\b|\bzoom(?:s|ed|ing)?\b|\bnotch\b|\bstatus bar\b|"
    r"\b(?:header|sidebar|toolbar)\b|\blayout\b|\brenders?\b", re.I)


def about_software(text) -> bool:
    """A note about how Morph's or brAIn's own screens behave."""
    body = str(text or "")
    return bool(_NAMES_PANEL_RE.search(body)) and bool(_SCREEN_RE.search(body))


def exception_text(report: str, note: str) -> str:
    """What a Wrong's rule says: the reason, unless it was only an
    acknowledgement — then which report was marked wrong."""
    note = str(note or "").strip()
    if note and not bare_acknowledgement(note):
        return note
    if report:
        return f'"{report}" was reported and marked wrong'
    return "A report was marked wrong"


def not_a_fact(text) -> bool:
    """Text the store does not file as a plain fact (see above)."""
    return (bare_acknowledgement(text) or acknowledged_correction(text)
            or about_software(text))


# ---------------------------------------------------------------------------
# A claim about now
# ---------------------------------------------------------------------------

# What a device-health observation sounds like. A gate on the SHAPE of a
# health claim rather than on a word: "spare batteries are in the kitchen
# drawer" mentions a battery and is a durable fact about a house, where
# "the hall sensor's battery is low" is a snapshot of one afternoon.
_TRANSIENT_RE = re.compile(
    r"\b(?:batter(?:y|ies)\s+(?:is|are|was|were|has been|have been|went|"
    r"running)\s+(?:low|dead|flat|empty|out)|"
    r"(?:is|are|was|were|has been|have been|went|keeps going|goes)\s+"
    r"(?:unavailable|offline|unresponsive|unreachable|dead)|"
    r"stopped\s+(?:reporting|responding|checking in|updating)|"
    r"(?:is|was|has been)\s+(?:frozen|stuck)\b|"
    r"(?:low|dead|flat)\s+batter(?:y|ies))", re.I)
# What makes a line durable even though it describes health: a reason, a
# habit, an interval. "Replaced the CR2032 — it's a 3-monthly job on that
# sensor" is the maintenance fact the `done` ending exists to capture.
_DURABLE_RE = re.compile(
    r"\b(?:because|always|every|usually|by design|on purpose|wired|"
    r"monthly|weekly|yearly|annual|normal|expected|they said)\b", re.I)


def is_transient(text: str) -> bool:
    """A device-health snapshot rather than a fact about the house."""
    body = str(text or "")
    return bool(_TRANSIENT_RE.search(body)) and not _DURABLE_RE.search(body)


# A newer READING of the same state is not a second fact. "The freezer
# sensor is frozen at -18" followed a week later by "the freezer sensor is
# live again" is one entity's state twice, and keeping both tells every run
# the sensor is stuck. `is_transient` already names the shape of a health
# snapshot; this is its other half — the recovery — so a state reading of
# either kind supersedes an older one about the same entities.
_RECOVERED_RE = re.compile(
    r"\b(?:(?:is|are|was|were|has been|have been|came|come|is now|are now)"
    r"\s+(?:back|live|online|working|responding|reporting|available)"
    r"(?:\s+again)?|live again|back online|working again|reporting again|"
    r"responding again|available again|recovered|no longer "
    r"(?:frozen|stuck|offline|unavailable|dead))\b", re.I)


def is_state_reading(text: str) -> bool:
    """A snapshot of how a device is doing: stuck, offline, back again."""
    body = str(text or "")
    if _DURABLE_RE.search(body):
        return False
    return bool(_TRANSIENT_RE.search(body) or _RECOVERED_RE.search(body))


def is_recovery(text: str) -> bool:
    """A state reading saying the thing is working again."""
    return is_state_reading(text) and bool(_RECOVERED_RE.search(str(text or "")))


# What a sentence about a recent window or the present moment sounds like.
# On the words that pin a claim to WHEN it was said, never on a subject:
# "the boiler is in the utility room" names no moment and is durable.
_MOMENT_RE = re.compile(
    r"\b(?:in|over|during|for)\s+the\s+(?:last|past)\s+(?:\d+|few|several|"
    r"couple of)\s*(?:minutes?|mins?|hours?|hrs?|h|days?)\b|"
    r"\b(?:right now|currently|at the moment|at present|as of now|"
    r"so far today|today|tonight|this (?:morning|afternoon|evening|hour|"
    r"week))\b", re.I)


def is_moment(text: str) -> bool:
    """A reading of a recent window or of now, rather than a standing fact.

    `_DURABLE_RE` wins here as it does in `is_transient`: "the heating
    always comes on this early in winter" says when, and is still a habit.
    """
    body = str(text or "")
    return bool(_MOMENT_RE.search(body)) and not _DURABLE_RE.search(body)


if __name__ == "__main__":
    # The two scripts with no panel to ask, each with a guess and then the
    # statement it carries when it has one: what `brain memory confirm`
    # files (nothing, for a question that states nothing), and whether a
    # study's guess may be asked (3 when it may not).
    import sys

    if sys.argv[1:2] == ["--states"]:
        sys.exit(0 if states(*sys.argv[2:4]) else 3)
    print(statement(*sys.argv[1:3]))
