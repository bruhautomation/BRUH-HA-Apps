"""What a card claims, read against itself before it is stored.

`card_verdict` reads a card's judgement against its evidence; this reads
its CLAIMS. Three rules, each pure over the parsed reply so `review` and
`_generate` ask them and the tests drive them directly:

* **A blind spot is never the headline** (`blind_lead`). A house's Reports
  carried whole cards that said they had nothing to say: "no cooling in 10
  days, nothing to compare", "both doors stayed shut", "door history after
  1:00 AM is missing". A card whose main claim — its title — is missing
  data, no comparison or no event, with nothing to act on and nothing
  compared, is not news: a scheduled one keeps the last card
  (`BLIND_WHY`), and a first or pressed one is stored `blind` and folded
  into the quiet line. An ASKED card is the answer to a question and is
  never folded: "it stayed closed" is what somebody wanted to know.
* **A data gap is at most one short line, and only where it changes what
  to do** (`trim_gaps`): beside real content, one gap sentence under
  `GAP_LINE_MAX` stays on a worth-a-look or needs-action card when
  something follows it, every other goes, and a tile whose value is a gap
  ("no data", "n/a") is not a tile.
* **A card and a finding about one thing are one item**
  (`finding_twin`): a card every entity of which — or every entity its
  title names — is an open finding's entity, or on that entity's device,
  is drawn as that finding.

Nothing here invents a word: a rewrite only removes a sentence or a tile.
"""
from __future__ import annotations

import re

BLIND_WHY = ("the new card only said what brAIn could not see or that "
             "nothing happened, so the last card was kept")
# A gap line short enough to read as an aside rather than a paragraph.
GAP_LINE_MAX = 110

# A sentence saying brAIn lacks the data, or could not compare.
_GAP = re.compile(
    r"\b(?:can(?:no|['’])?t|cannot|could(?:n['’]t| not)|unable to)\s+"
    r"(?:see|tell|read|compare|confirm|know|say|check)\b"
    r"|\bnothing to compare\b|\bno\s+(?:\w+\s+){1,4}to compare\b"
    r"|\bno (?:earlier |previous |prior |older )?(?:comparison|baseline|"
    r"history|data|records?|recording|readings?|samples?)\b"
    r"|\b(?:history|data|records?|recording|readings?|log)\b[^.;]{0,40}?"
    r"\b(?:is|are|was|were|goes|go)\s+(?:missing|unavailable|incomplete|"
    r"gone|blank|empty)\b"
    r"|\bmissing (?:data|history|readings?|records?)\b"
    r"|\bgaps? in (?:the |its )?(?:data|history|record|readings)\b"
    r"|\b(?:not enough|too (?:little|few)) (?:data|history|readings|"
    r"samples|days)\b"
    r"|\bblind spot\b|\b(?:not|isn['’]t|wasn['’]t) recorded\b", re.I)

# A sentence about brAIn's OWN run rather than the house: whether the reply
# needed data, whether a check could be made (#1203). It is the run's
# process note, never a reading, so it is counted as a gap (a card made of
# only these is not news) and is never kept as a gap line beside real
# content (`trim_gaps`).
# Only a sentence whose subject IS brAIn's reply or run: it opens with the
# note ("No home data needed.", "A check could not be run.") or names the
# reply as what needs nothing. "The leak checks could not run because the
# hub is offline" and "the doorbell needed to answer" are about the house.
_RUN_NOTE = re.compile(
    r"^\W*no (?:\w+ )?data (?:is |was |were )?(?:needed|required|necessary)\b"
    r"|\bno (?:\w+ )?data (?:is |was |were )?(?:needed|required|necessary)\b"
    r"[^.;]{0,30}?\b(?:reply|answer|response|question)\b"
    r"|^\W*no checks? (?:is |are |was |were )?(?:possible|needed|required|"
    r"available|applicable)\b"
    r"|\b(?:this|the|that) (?:reply|answer|response)\b[^.;]{0,40}?"
    r"\b(?:needs? no|does(?:n['\u2019]t| not) (?:need|require))\b"
    r"|^\W*(?:a|that)?\s*checks?\s+(?:could(?:n['\u2019]t| not)|was(?:n['\u2019]t| not)|"
    r"were(?:n['\u2019]t| not))\s+(?:be\s+)?(?:possible|run|made|done|"
    r"performed)\b(?![^.]*\bbecause\b)",
    re.I)
_GAP = re.compile(_GAP.pattern + "|" + _RUN_NOTE.pattern, re.I)

# A headline about nothing having happened.
_NON_EVENT = re.compile(
    r"\bno (?:cooling|heating|runs?|cycles?|openings?|"
    r"activity|events?|use|usage|motion|change|alerts?|visits?|deliveries)\b"
    r"|\bnothing (?:happened|ran|moved|changed|opened|to report)\b"
    r"|\bstayed (?:shut|closed|off|locked|dry|quiet|idle|dark|empty)\b"
    r"|\b(?:never|didn['’]t|did not|hasn['’]t|has not|haven['’]t|have not|"
    r"wasn['’]t|was not) (?:\w+ )?(?:open(?:ed)?|run|ran|cycled?|come on|"
    r"came on|fired|triggered|used|moved)\b"
    r"|\b(?:zero|0) (?:runs?|cycles?|openings?|events?|times)\b", re.I)

# A headline that compares or moves is news, whatever else it says.
_NEWS = re.compile(
    r"→|->|\bvs\.?\b|\bversus\b|\busual(?:ly)?\b|\bmore than\b|\bless than\b|"
    r"\bfewer\b|\bhigher\b|\blower\b|\brose\b|\bfell\b|\brising\b|"
    r"\bfalling\b|\bdoubled\b|\btwice\b|%", re.I)

# A tile whose value says there is no value.
_GAP_VALUE = re.compile(
    r"\s*(?:no data|no reading|no readings|missing|n/?a|unknown|"
    r"not recorded|none recorded|can['’]?t see|unavailable|[—–-]+|\?)\s*",
    re.I)

# A sentence starts with a capital, a figure or a quote — or with brAIn,
# whose name opens lower case: "brAIn could not read the float." was
# glued to the sentence before it and kept as content (#1328).
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+(?=[A-Z0-9“\"']|brAIn\b)")

_ATTENTION = ("warning", "serious", "critical")


# The colon after a title's subject; a clock time's ("since 18:46") is
# not one.
_SUBJECT_COLON = re.compile(r"(?<!\d):|:(?!\d)")


def subject_split(title: str) -> tuple[str, str, str]:
    """`str.partition(":")` on a title, at the colon that ends its subject
    rather than one inside a clock time: "Back door open since 18:46" has
    no subject, and cut there its "46" read as a bare figure (#1589)."""
    title = str(title or "")
    m = _SUBJECT_COLON.search(title)
    if not m:
        return title, "", ""
    return title[:m.start()], ":", title[m.end():]


def _claim(title: str) -> str:
    """The title's claim: what follows "Subject:", else the whole title."""
    subject, sep, rest = subject_split(title)
    return rest.strip() if sep and rest.strip() else str(title or "")


def is_gap(sentence: str) -> bool:
    """Whether a sentence is about data brAIn lacks."""
    return bool(_GAP.search(str(sentence or "")))


def _acts(obj: dict) -> bool:
    obj = obj or {}
    if obj.get("findings") or obj.get("opportunities"):
        return True
    return any(str(h.get("status") or "") in _ATTENTION
               for h in obj.get("highlights") or [] if isinstance(h, dict))


NOT_FROM_HOUSE_WHY = ("the answer carried nothing read from the house, so no "
                      "card was made from it")


# Tools that read brAIn itself (its memory, its list, its health, its own
# decisions): a run that called only these read nothing about the house.
SELF_TOOLS = frozenset({"recall", "get_findings", "get_health",
                        "explain_decision", "notification_history"})


def read_nothing(tools, house=None) -> bool:
    """Whether a run called no tool that reads the house. The names are the
    run's own transcript (`conversations.tool_reads`); the CLI's structured
    reply is a tool call too and is not a read, and neither is a tool that
    reads brAIn itself (`SELF_TOOLS`) or one outside ``house``, the bare
    names of the analyst's reads. A routing note from a chat turn ("no data
    needed") is this: it is judged by what the run did, never by how the
    reply is worded."""
    for t in tools or ():
        bare = str(t).rsplit("__", 1)[-1]
        if bare.lower().endswith("structuredoutput") or bare in SELF_TOOLS:
            continue
        if house is not None and bare not in house:
            continue
        return False
    return True


def not_an_insight(card: dict, run_reads, names_house,
                   legacy_search: bool = True) -> bool:
    """Whether a stored card is a run that read nothing of the house — a
    routing note ("no data needed for this reply"), not an insight — so
    Reports does not show it (#1464). Decided from what the run did:
    ``run_reads(card)`` is the card's typed `reads_house`, or for a card
    stored before that field its run's transcript (True/False/None).

    A card that offers something is about the house whatever its run read.
    A card stored before the field is judged by its transcript only when it
    was asked and the house runs in search mode (``legacy_search``): a
    snapshot run calls no tool either, and a card made that way was handed
    the house.

    Where nobody can tell what the run read (a transcript that is gone),
    an asked card is judged by what it holds: ``names_house(card)``, True
    when anything of this house is in it, False when nothing is, and None
    while the house's own names are not known, which hides nothing."""
    card = card or {}
    if card.get("opportunities"):
        return False
    known = isinstance(card.get("reads_house"), bool) or bool(card.get("gather"))
    if known or (legacy_search and card.get("question")):
        reads = run_reads(card)
        if reads is not None:
            return not reads
    return bool(card.get("question")) and names_house(card) is False


def blind_lead(obj: dict, verdict: str = "") -> str:
    """Why the card's main claim is not news — "a data gap", "no
    comparison" or "nothing happened" — or "" when it is."""
    obj = obj or {}
    if verdict in ("worth a look", "needs action") or _acts(obj):
        return ""
    claim = _claim(str(obj.get("title") or ""))
    parts = [p for p in _SENTENCE_END.split(str(obj.get("summary") or "")
                                            .strip()) if p.strip()]
    if (parts and all(_RUN_NOTE.search(p) for p in parts)
            and not obj.get("highlights")):
        # A card whose whole body is brAIn's note about its own run (#1203)
        # has read nothing, whatever its title says.
        return "a data gap"
    if not claim.strip() or _NEWS.search(claim):
        return ""
    if re.search(r"\bnothing to compare\b|\bno comparison\b", claim, re.I):
        return "no comparison"
    if _GAP.search(claim) or _only_gaps(obj):
        return "a data gap"
    if _NON_EVENT.search(claim):
        return "nothing happened"
    # A claim that IS a "no …" phrase with no figure before it ("no aux
    # heat or defrost cycles"), whatever words sit inside the phrase.
    if re.match(r"\s*no\b", claim, re.I) and not re.search(r"\d", claim):
        return "nothing happened"
    if _ALL_FINE.search(claim) and (_only_absence(obj) or _NOTHING_NEWS.search(claim)):
        return "nothing happened"
    return ""


# A headline that only says all is well ("All quiet", "Nothing unusual").
# Never "nothing new since <date>": that is the line the contract asks for
# when no reading is newer than the last card, and it is kept.
# News when the card under it compares something; "nothing happened" when
# every sentence below it is an absence or a gap and no tile compares (#726).
_ALL_FINE = re.compile(
    r"^\s*(?:all (?:quiet|fine|normal|clear|good|calm)"
    r"|nothing (?:unusual|of note|to report)"
    r"|everything (?:is |was |looks )?(?:fine|normal|quiet|ok|okay)"
    r"|(?:a )?quiet (?:day|night|week|morning|evening))\b", re.I)


# "Nothing unusual" is the whole conclusion, not a verdict with news under
# it: tiles that compare only show the normal being normal. The contract
# gives "all normal" in one short sentence for a card worth keeping; a
# long card under this headline is not that one.
_NOTHING_NEWS = re.compile(r"^\s*nothing (?:unusual|of note|to report)\b", re.I)


def _only_absence(obj: dict) -> bool:
    """Whether the card's body says only that nothing happened or what
    brAIn could not see: no sentence that compares or reports an event,
    and no tile with a comparison."""
    if any(isinstance(h, dict) and str(h.get("delta") or "").strip()
           for h in obj.get("highlights") or []):
        return False
    parts = [p for p in _SENTENCE_END.split(str(obj.get("summary") or "")
                                            .strip()) if p.strip()]
    return bool(parts) and all(
        (_NON_EVENT.search(p) or _GAP.search(p)) and not _NEWS.search(p)
        for p in parts)


def _only_gaps(obj: dict) -> bool:
    """Whether the card says only what brAIn could not check: every summary
    sentence a gap, and no tile with a reading in it (#793). Such a card is
    a check that was not done, not a card."""
    parts = [p for p in _SENTENCE_END.split(str(obj.get("summary") or "")
                                            .strip()) if p.strip()]
    if not parts or not all(_GAP.search(p) and not _NEWS.search(p)
                            for p in parts):
        return False
    return all(isinstance(h, dict) and _GAP_VALUE.fullmatch(
        str(h.get("value") or "")) for h in obj.get("highlights") or [])


def trim_gaps(out: dict, changed: list[str], verdict: str = "") -> None:
    """No gap line the household cannot act on, and no gap tiles.

    Beside anything else the card says, a sentence about what brAIn could
    not see stays only on a card that asks for something (``verdict`` worth
    a look or needs action), where a limit can change what to do, and only
    when something follows it: one short line, never the card's last word
    (#1311, #1328). On an all-fine card, or one with no verdict, a limit
    changes nothing anybody does, and it went. A card that is ONLY gaps is
    left whole: `blind_lead` decides what it is."""
    summary = str(out.get("summary") or "")
    parts = [p for p in _SENTENCE_END.split(summary.strip()) if p]
    kept, gaps = [], 0
    content = [p for p in parts if not _RUN_NOTE.search(p)]
    news = [p for p in content if not is_gap(p)]
    asks = verdict in ("worth a look", "needs action")
    for i, part in enumerate(parts):
        if _RUN_NOTE.search(part) and content:
            continue                    # brAIn's own process, never kept
        if is_gap(part) and news:
            last = not any(not is_gap(p) for p in parts[i + 1:])
            if not asks or last or gaps or len(part) > GAP_LINE_MAX:
                continue
            gaps += 1
        elif is_gap(part):
            if gaps or len(part) > GAP_LINE_MAX:
                continue
            gaps += 1
        kept.append(part)
    if kept and len(kept) != len(parts):
        out["summary"] = " ".join(kept)
        changed.append("a data gap said more than once")
    tiles = out.get("highlights")
    if isinstance(tiles, list):
        real = [h for h in tiles if not (isinstance(h, dict) and _GAP_VALUE
                                        .fullmatch(str(h.get("value") or "")))]
        if len(real) != len(tiles):
            out["highlights"] = real
            changed.append("a tile with no value")


def finding_twin(card_entities: set, rows, device_of=None,
                 headline=None) -> dict | None:
    """The open finding a card is about: every entity the card names — or,
    given ``headline``, every entity its TITLE names (#759: a side remark
    about another sensor kept a card about a finding's sensor a second
    item) — is that row's entity (or one in its evidence), or on its
    device."""
    device_of = device_of or (lambda _e: None)
    sets = [{str(e) for e in card_entities or () if e},
            {str(e) for e in headline or () if e}]
    sets = [s for s in sets if s]
    if not sets:
        return None
    for row in rows or ():
        if not isinstance(row, dict) or not row.get("entity_id"):
            continue
        theirs = {str(row["entity_id"])}
        for ev in row.get("evidence") or []:
            if isinstance(ev, dict) and ev.get("entity"):
                theirs.add(str(ev["entity"]))
        theirs |= {str(e) for e in row.get("about") or [] if e}
        devices = {device_of(e) for e in theirs} - {None, ""}
        if any(all(e in theirs or (device_of(e) or None) in devices
                   for e in ents) for ents in sets):
            return row
    return None


# ---------------------------------------------------------------------------
# A title's figures, stood behind by its body
# ---------------------------------------------------------------------------
#
# "0 kWh over the last 8 days" over a body that said "all 11 days", "no
# cooling at 73 °F" over one whose afternoon "passed 65 °F", and "flipped
# from 43 to clear" with nothing saying what 43 was. Every figure in a
# title has to be in the summary or a tile with the same value and unit;
# one that is not, or a bare number, is taken out of the title.

# A measurement's unit, as written → one spelling. A figure in one of these
# must be said in the same unit; a counted noun ("14 openings") must only be
# said with the same value.
_UNITS = (
    (r"°\s?f\b|℉|fahrenheit", "°F"), (r"°\s?c\b|℃|celsius", "°C"),
    (r"degrees?|°", "°"), (r"kwh\b", "kWh"), (r"wh\b", "Wh"),
    (r"kw\b", "kW"), (r"w\b|watts?\b", "W"), (r"%|percent\b", "%"),
    (r"psi\b", "psi"), (r"bar\b", "bar"), (r"gal(?:lons?)?\b|gal\b", "gal"),
    (r"(?:litres?|liters?|l)\b", "L"), (r"mm\b", "mm"),
    (r"(?:inch(?:es)?|in)\b(?=\s*(?:of|$|[,.;]))", "in"),
    (r"mph\b", "mph"), (r"km/h\b", "km/h"),
    (r"(?:h|hrs?|hours?)\b", "h"), (r"(?:min(?:ute)?s?)\b", "min"),
    (r"(?:s|secs?|seconds?)\b", "s"), (r"days?\b", "day"),
    (r"weeks?\b", "week"), (r"months?\b", "month"), (r"ppm\b", "ppm"),
    (r"(?:lux|lx)\b", "lux"), (r"db\b", "dB"), (r"v\b|volts?\b", "V"),
    (r"(?:a|amps?)\b(?!\s+\w)", "A"), (r"(?:am|pm|a\.m\.|p\.m\.)", "clock"),
    (r"(?:times|x|×)\b", "times"),
)
_UNIT_RE = re.compile(r"\s?(?:" + "|".join(f"({p})" for p, _ in _UNITS) + ")",
                      re.I)
_MONTH = re.compile(r"\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
                    r"[a-z]*\b", re.I)
_WEEKDAY = re.compile(r"\b(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\s+$", re.I)
_NUMBER = re.compile(r"(?<![\w.:/])(-?\d[\d,]*(?:\.\d+)?)(?![\d:])")
_CLOCK_RE = re.compile(r"(?<![\w.])(\d{1,2}):(\d{2})(?:\s?(am|pm))?\b", re.I)
_DURATION_RE = re.compile(
    r"(?<![\w.])(\d+(?:\.\d+)?)\s?h(?:ours?|rs?)?\s+(\d+)\s?min\b", re.I)
# Words that frame a figure without saying what it is.
_STOP = frozenset((
    "a an the of to in on at for from by over since until till after before "
    "and or but with within during across per vs versus about around than "
    "this that last past next its it is was are were be been only just "
    "all every each some no not nearly almost roughly up down into out off "
    "then so as").split())
_LEAD = re.compile(
    r"(?:\b(?:over|in|for|at|from|since|of|after|before|by|on|within|"
    r"during|across|around|about|to)\b(?:\s+(?:the|last|past|this|a|an|"
    r"its|first|nearly|about|almost)\b){0,3}\s*)$", re.I)
_RANGE_DAY = re.compile(r"\s?[–-]\s?\d{1,2}(?=\s+(?:jan|feb|mar|apr|may|jun|"
                        r"jul|aug|sep|oct|nov|dec))", re.I)
_PAIR = re.compile(r"^\s*(?:→|->|–|to)\s*$", re.I)
_TOL_INT = 0.5


def _unit_at(text: str, pos: int) -> tuple[str, int]:
    m = _UNIT_RE.match(text, pos)
    if not m:
        return "", pos
    for i, (_p, unit) in enumerate(_UNITS, start=1):
        if m.group(i) is not None:
            return unit, m.end()
    return "", pos


def _word_after(text: str, pos: int) -> tuple[str, int]:
    m = re.match(r"\s+([A-Za-z][A-Za-z'-]*)", text[pos:])
    if not m:
        return "", pos
    return m.group(1), pos + m.end()


def _word_before(text: str, pos: int) -> str:
    m = re.search(r"([A-Za-z][A-Za-z'-]*)\s*$", text[:pos])
    return m.group(1) if m else ""


def _figures_in(text: str) -> list[dict]:
    """Every figure in ``text``: `{value, unit, noun, start, end, bare}`.
    A clock time and an hours-and-minutes duration are one figure each; a
    date's day and a year are not figures."""
    text = str(text or "")
    out: list[dict] = []
    taken: list[tuple[int, int]] = []
    for m in _CLOCK_RE.finditer(text):
        hour = int(m.group(1)) % 12 if m.group(3) else int(m.group(1))
        if m.group(3) and m.group(3).lower() == "pm":
            hour += 12
        out.append({"value": hour * 60.0 + int(m.group(2)), "unit": "clock",
                    "noun": "", "start": m.start(), "end": m.end(),
                    "bare": False})
        taken.append((m.start(), m.end()))
    for m in _DURATION_RE.finditer(text):
        out.append({"value": float(m.group(1)) + int(m.group(2)) / 60.0,
                    "unit": "h", "noun": "", "start": m.start(),
                    "end": m.end(), "bare": False})
        taken.append((m.start(), m.end()))
    for m in _NUMBER.finditer(text):
        if any(a <= m.start() < b for a, b in taken):
            continue
        raw = m.group(1).replace(",", "")
        try:
            value = float(raw)
        except ValueError:
            continue
        if (_MONTH.match(text, m.end()) or _WEEKDAY.search(text[:m.start()])
                or _RANGE_DAY.match(text, m.end())
                or re.search(r"\d\s?[–-]\s?$", text[:m.start()])
                and _MONTH.match(text, m.end())):
            continue  # a date's day, or the first day of a range of them
        if re.fullmatch(r"(?:19|20)\d\d", raw):
            continue  # a year
        if re.match(r"(?:st|nd|rd|th)\b", text[m.end():]):
            continue  # an ordinal
        unit, end = _unit_at(text, m.end())
        if unit == "clock":
            hour = int(value) % 12 + (12 if re.match(
                r"\s?p", text[m.end():], re.I) else 0)
            value = hour * 60.0
        noun = ""
        if not unit:
            after, after_end = _word_after(text, m.end())
            if after and after.lower() not in _STOP:
                noun, end = after.lower().rstrip("s"), after_end
            else:
                before = _word_before(text, m.start())
                if before and before.lower() not in _STOP:
                    noun = before.lower().rstrip("s")
        out.append({"value": value, "unit": unit, "noun": noun,
                    "start": m.start(), "end": end,
                    "bare": not unit and not noun})
    out.sort(key=lambda f: f["start"])
    # "1.2 kWh, down from 49.3": a bare number after a figure with a unit
    # is said in that unit.
    for prev, f in zip(out, out[1:]):
        if f["bare"] and not prev["bare"] and prev["unit"] not in ("", "clock"):
            f["bare"], f["unit"] = False, prev["unit"]
    # "openings 14 → 5": the second side of a pair means what the first does.
    for a, b in zip(out, out[1:]):
        if _PAIR.match(text[a["end"]:b["start"]]):
            a["pair"] = b["pair"] = True
            if a["bare"] != b["bare"]:
                for f in (a, b):
                    if f["bare"]:
                        f["bare"] = False
                        f["unit"] = f["unit"] or (a["unit"] or b["unit"])
                        f["noun"] = f["noun"] or (a["noun"] or b["noun"])
    return out


def title_figures(title: str) -> list[dict]:
    """The figures in a title's claim (its subject is a name: "Bedroom 2"
    is not a figure), with positions in the WHOLE title."""
    title = str(title or "")
    subject, sep, rest = subject_split(title)
    offset = len(subject) + 1 if sep and rest.strip() else 0
    claim = title[offset:]
    figs = []
    for f in _figures_in(claim):
        before = _word_before(claim, f["start"])
        if (not offset and not f["unit"] and before[:1].isupper()
                and f["noun"] == before.lower().rstrip("s")):
            continue  # "Plug 3", "Zone 2": a name
        figs.append({**f, "start": f["start"] + offset,
                     "end": f["end"] + offset})
    return figs


def _same_unit(a: str, b: str) -> bool:
    if a == b:
        return True
    return {a, b} in ({"°", "°F"}, {"°", "°C"})


def _close(title_value: float, body_value: float) -> bool:
    diff = abs(title_value - body_value)
    if float(title_value).is_integer():
        # A whole number in the title is the body's figure rounded.
        return diff < _TOL_INT or diff <= 0.005 * abs(body_value)
    return diff <= 0.02 * max(abs(title_value), abs(body_value), 1.0)


def _stood_behind(fig: dict, body: list[dict], body_text: str) -> bool:
    for other in body:
        if not _close(fig["value"], other["value"]):
            continue
        if not fig["unit"] or _same_unit(fig["unit"], other["unit"]):
            return True
        # A tile's bare value under a label that names the unit.
        if not other["unit"] and re.search(re.escape(fig["unit"]),
                                           body_text, re.I):
            return True
    return False


def _without(title: str, start: int, end: int) -> str:
    head = title[:start]
    lead = _LEAD.search(head)
    if lead:
        head = head[:lead.start()]
    out = re.sub(r"\s{2,}", " ", head + title[end:])
    out = re.sub(r"\s+([,.;])", r"\1", out)
    out = re.sub(r"([,;:])\s*(?=[,;]|$)", "", out)
    return re.sub(r"(?:[,;—–-]\s*)+$", "", out).strip()


_PREP = frozenset("of to in on at for from by over since until after before "
                  "with within during across per vs than".split())


def _tidy_title(title: str) -> str:
    subject, sep, rest = subject_split(title)
    if not sep:
        return title.strip()
    words = rest.split()
    if len(words) < 2 or words[0].lower() in _PREP:
        return subject.strip()
    return f"{subject.strip()}: {rest.strip()}"


def title_figures_agree(out: dict, changed: list[str]) -> None:
    """Take out of the title every figure the summary and tiles do not
    state with the same value and unit, and every bare number."""
    title = str(out.get("title") or "")
    figs = title_figures(title)
    if not figs:
        return
    texts = [str(out.get("summary") or "")]
    for h in out.get("highlights") or []:
        if isinstance(h, dict):
            texts.append(" ".join(str(h.get(k) or "") for k in
                                  ("label", "value", "delta")))
    body_text = " ".join(texts)
    body = [f for t in texts for f in _figures_in(t)]
    # A pair goes as a pair: "from 68 to 74" says nothing with one side.
    drop = [f for f in figs if f["bare"]
            or not _stood_behind(f, body, body_text)]
    if not drop:
        return
    spans = []
    for f in drop:
        start, end = f["start"], f["end"]
        if f.get("pair"):
            mates = [g for g in figs if g.get("pair")
                     and abs(g["start"] - f["start"]) < 24]
            start = min(start, *(g["start"] for g in mates))
            end = max(end, *(g["end"] for g in mates))
        spans.append((start, end))
    for start, end in sorted(set(spans), reverse=True):
        if any(s < start < e for s, e in spans if (s, e) != (start, end)):
            continue
        title = _without(title, start, end)
    title = _tidy_title(title)
    if title and title != out.get("title"):
        out["title"] = title[:120]
        changed.append("a title figure the card does not stand behind")


__all__ = ["BLIND_WHY", "GAP_LINE_MAX", "blind_lead", "finding_twin",
           "is_gap", "subject_split", "title_figures", "title_figures_agree", "trim_gaps"]
