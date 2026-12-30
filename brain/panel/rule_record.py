"""What the household has said about a rule, read to the next look.

The scorecard (`findings_store.scorecard`) counts every ending a rule's
cards got, and a rule the household marks Wrong most of the time kept
filing, because the two things that could quiet it did not reach it:
`mute_offer` asks about a rule only past four endings and three quarters
Wrong, and is a question a person has to answer; `outcomes.candidates`
reads the Resident's own verdict log, which holds only rows a look judged
and labels only the ones it SURFACED, and then needs a model to write a
lesson that the first look meets only through the memory retrieval. A
rule at 2 right and 4 wrong reached neither.

So brAIn quiets such a rule by itself in the one way that changes no
floor: the first look is TOLD the rule's record beside the signals it
filed, and that a row from it is worth showing only with fresh, specific
evidence. A look that then answers `ignore` sets the row aside (History ›
Set aside by brAIn) instead of putting it in front of somebody; nothing
here mutes, settles or drops anything, and the never-ignore floors are
applied after the reply as they always are, so a record can never make a
safety, protected or hot signal worth less.

And a rule whose latest answers are three Wrongs in a row (`HOLD_STREAK`,
the scorecard's `streak`) is HELD BY DEFAULT (#698, #500, #501, #599):
`triage.gate` files its rows carrying `held_reason` (`record_hold`), the
look is told the streak, and a row no look keeps — the look let it go,
skipped it, failed or never came — is held with that record as its
reason (History › Set aside by brAIn) instead of being shown unjudged.
Fresh evidence is what brings one forward: a look that keeps it, its
report getting worse or naming something new
(`findings_store.refresh_details` sends a held row back to be looked at),
somebody putting it back, or the household agreeing with one of the
rule's reports, which ends the streak. Each Wrong was per entity or per
pair, so the next automation or the next forecast was news again; the
streak is the rule's own record. A critical row is never held, and
neither is anything `quietable` refuses.

brAIn's own reports stand down the same way (#577, #824, #853). The
Resident is not a rule and is never muted or quieted by `quietable` —
it is the one judge — but its record is the scorecard's `resident` row,
and nothing read it: 6 of 9 marked Wrong changed nothing about how it
filed. So `resident_stand_down` reads that row by the same arithmetic
(`HOLD_STREAK` Wrongs in a row, or a confirm share under
`RESIDENT_CONFIRM_FLOOR` with the latest answer a Wrong, the latest Wrong
recent), and while it stands the Resident files a case only when the run
read a measurement (a baseline, a room's physics, an automation's trace;
`resident.MEASURED_TOOLS`). Anything else is filed HELD with
`resident_stand_down_reason` (History › Set aside by brAIn), never
dropped. Never a signal or a case the never-ignore floors or
`never_held` keep: a smoke, leak, CO or security report is filed as ever.

Never told about: anything that is not a house check or a card a person
made (`user-…`, the household's own rule), a security check
(`check:sec.*`), a check about harm (`signals.SAFETY_FLAG_CHECKS`), and
the producers that are not rules (`cases.UNMUTABLE_SOURCES`). Those sets
are restated here, because `reports.py` reads this module and must run
with the panel down; `tests/test_rule_record.py` holds them equal.

A leaf: the standard library only.
"""
from __future__ import annotations

import re

# A record worth reading: at least this many Wrongs, and Wrong at least
# this share of the answers. The LATEST answer has to be a Wrong too — a
# rule somebody last agreed with has changed or been fixed since, the
# same rule `mute_offer` and `outcomes.candidates` keep.
MIN_WRONG = 2
WRONG_SHARE = 0.6

# `cases.UNMUTABLE_SOURCES`, restated.
UNMUTABLE_SOURCES = frozenset({"resident", "safety", "security",
                               "check:safety.tripped",
                               "check:safety.food_warm", "devloop_verify"})
# `signals.SAFETY_FLAG_CHECKS`, restated (check ids, no `check:`).
SAFETY_CHECKS = frozenset({"climate.freeze", "safety.tripped",
                           "safety.food_warm"})
# Security checks are never quieted, whatever their record.
NEVER_PREFIXES = ("check:sec.",)

MAX_LINES = 6

# Three Wrongs in a row, the latest answers, and the rule is held (above).
HOLD_STREAK = 3
# Or a record this one-sided, the latest answer a Wrong (#811, #812): a
# streak is ended by any agreement, so a rule Wrong four times in five with
# its one agreement among the latest answers was never held however often
# the household went on saying Wrong.
HOLD_WRONG = 3
HOLD_SHARE = 0.75
# brAIn's own reports (above): stand down below this share confirmed, past
# this many answers, while the latest Wrong is newer than this.
RESIDENT_SOURCE = "resident"
RESIDENT_CONFIRM_FLOOR = 0.4
RESIDENT_MIN_ANSWERS = 5
RESIDENT_RECENT_S = 14 * 86400
# A card somebody made is a rule they wrote (`user_categories.ID_PREFIX`).
PERSON_RULE_PREFIX = "user-"


def quietable(source: str) -> bool:
    """Whether a producer is one brAIn may quiet by its record at all."""
    source = str(source or "")
    if source.startswith(PERSON_RULE_PREFIX) and len(source) > len(
            PERSON_RULE_PREFIX):
        return True
    if not source.startswith("check:") or source in UNMUTABLE_SOURCES:
        return False
    if source.startswith(NEVER_PREFIXES):
        return False
    return source[len("check:"):] not in SAFETY_CHECKS


def qualifies(row: dict) -> bool:
    """A scorecard row lopsided enough to be read to the look."""
    if (not isinstance(row, dict) or not quietable(row.get("source"))
            or lifted(row)):
        return False
    try:
        wrong = int(row.get("wrong") or 0)
        total = int(row.get("total") or 0)
    except (TypeError, ValueError):
        return False
    return holds(row) or (wrong >= MIN_WRONG and total > 0
                          and wrong >= WRONG_SHARE * total
                          and row.get("last") == "wrong")


def mostly_wrong(row) -> bool:
    """Whether a rule's reports here were mostly marked Wrong, whatever the
    latest answer was: what turning it back on would bring more of."""
    if not isinstance(row, dict):
        return False
    wrong, total = int(row.get("wrong") or 0), int(row.get("total") or 0)
    return wrong >= MIN_WRONG and wrong >= WRONG_SHARE * total


def lifted(row) -> bool:
    """Whether the household pressed "Let it report" on this rule's hold
    in ⚙ › Diagnostics and has not marked another of its reports Wrong
    since (`findings_store.scorecard`'s `hold_lifted`, 1577). A lifted
    record holds nothing back and is not read to the look."""
    return isinstance(row, dict) and bool(row.get("hold_lifted"))


def holds(row: dict) -> bool:
    """A scorecard row whose latest `HOLD_STREAK` answers were all Wrong,
    or which is Wrong at least `HOLD_WRONG` times and `HOLD_SHARE` of its
    answers with the latest a Wrong: its rule's rows are filed held
    (above)."""
    if (not isinstance(row, dict) or not quietable(row.get("source"))
            or lifted(row)):
        return False
    try:
        if int(row.get("streak") or 0) >= HOLD_STREAK:
            return True
        wrong = int(row.get("wrong") or 0)
        total = int(row.get("total") or 0)
    except (TypeError, ValueError):
        return False
    return (wrong >= HOLD_WRONG and total > 0
            and wrong >= HOLD_SHARE * total and row.get("last") == "wrong")


def unconfirmed(row) -> bool:
    """A held rule nobody here has ever agreed with: Wrong at least
    `HOLD_WRONG` times and confirmed never (1577). A look keeping one of
    its rows is not fresh evidence for it — the look's opinion is the one
    the household has answered Wrong every time — so a row from it is
    shown only when the investigation that looked READ a measurement (a
    baseline, what is normal, a room's physics, a trace:
    `resident.read_a_measurement`, the Resident's own stand-down rule),
    or when its report gets worse or names something new
    (`findings_store.refresh_details`). Everything `holds` refuses (a
    safety or security check, a lifted record) is refused here too."""
    if not holds(row):
        return False
    try:
        return (int(row.get("confirmed") or 0) == 0
                and int(row.get("wrong") or 0) >= HOLD_WRONG)
    except (TypeError, ValueError):
        return False


def unconfirmed_reason(row: dict) -> str:
    """Why a row from an `unconfirmed` rule was set aside after a look."""
    wrong = int((row or {}).get("wrong") or 0)
    return (f"You marked every one of this rule's {wrong} reports you "
            "answered wrong, so brAIn shows one only when a "
            "measurement backs it (its own readings outside what is usual "
            "for it, a room's physics or an automation's trace) or it gets "
            "worse. This one had neither, so brAIn set it aside. Restore in "
            "History puts it back; Let it report in Settings › Diagnostics "
            "lifts the hold.")


# A figure in an evidence row's value: "7.9", "-2", "14", "3,600".
_FIGURE_RE = re.compile(r"(?<![\w.])-?\d+(?:[.,]\d+)?")
_ENTITY_RE = re.compile(r"^[a-z_][a-z0-9_]*\.[a-z0-9_]+$")
# How many figures about its own entity make a row measurement-backed: a
# reading and what it is compared with (its usual, a mean, a limit), or
# two readings over time. One figure is a reading, not a history.
OWN_FIGURES_MIN = 2


def own_figures(row, own=None) -> str:
    """Why a row is backed by a measurement of its own entity, or "" (#1836).

    Read from the row's typed `evidence` (``[{entity, value, when}]``), never
    its prose: the rows that name the row's own entity (``own``, else its
    `entity_id` and the entity ids in its `items`, else the one entity its
    evidence names) and carry at least `OWN_FIGURES_MIN` figures between
    them — history, statistics or a baseline beside the reading. Numbers in
    `when` are dates and are not counted. Such a row is not held on a
    rule's record of Wrongs, which was given about other reports."""
    if not isinstance(row, dict):
        return ""
    evidence = [ev for ev in row.get("evidence") or ()
                if isinstance(ev, dict)
                and _ENTITY_RE.match(str(ev.get("entity") or ""))]
    if own is None:
        own = {str(row.get("entity_id") or "")} | {
            str(x) for x in row.get("items") or () if isinstance(x, str)}
        own = {e for e in own if _ENTITY_RE.match(e)}
        if not own:
            named = {str(ev["entity"]) for ev in evidence}
            own = named if len(named) == 1 else set()
    own = {str(e) for e in own or () if e}
    figures = sum(len(_FIGURE_RE.findall(str(ev.get("value") or "")))
                  for ev in evidence if str(ev.get("entity")) in own)
    if figures < OWN_FIGURES_MIN:
        return ""
    return ("its own readings back it: the report cites the history of the "
            "thing it is about")


def held_rules(scorecard) -> dict[str, dict]:
    """The rules held by their record, by source."""
    return {str(r["source"]): r for r in (scorecard or [])
            if isinstance(r, dict) and holds(r)}


def held_reason(row: dict) -> str:
    """The verdict a held row carries: the record, in the household's words,
    and what brings it back."""
    row = row or {}
    streak = int(row.get("streak") or 0)
    if streak >= HOLD_STREAK:
        said = f"You marked this rule's last {streak} reports wrong"
    else:
        # Held by its share (`holds`): a streak an agreement ended.
        said = (f"You marked {int(row.get('wrong') or 0)} of this rule's "
                f"{int(row.get('total') or 0)} reports wrong, the latest "
                "among them")
    return (said + ", so brAIn set this one aside. It comes back when a "
            "measurement backs it (its own readings outside what is usual "
            "for it), if it gets worse or names something new, or once you "
            "agree with one of this rule's reports.")


def held_words(row: dict) -> str:
    """A rule held by its record (`holds`), said where producer health is
    shown (⚙ › Diagnostics, `get_health`): the record and what brAIn now
    does with the rule's reports (#1477)."""
    wrong = int((row or {}).get("wrong") or 0)
    total = int((row or {}).get("total") or 0)
    if unconfirmed(row):
        return (f"{wrong} of {total} marked wrong and none agreed with, so "
                "brAIn shows this rule's reports only when a measurement "
                "backs one or it gets worse, and raises each thing it names "
                "only once; the rest wait in History under Set aside by "
                "brAIn. Let it report lifts this.")
    return (f"{wrong} of {total} marked wrong, so brAIn holds this rule's "
            "new reports back unless one carries fresh evidence, and raises "
            "each thing it names only once; they wait in History under Set "
            "aside by brAIn. Agreeing with one of its reports, or Let it "
            "report, lifts this.")


def resident_stand_down(scorecard, now: float) -> dict | None:
    """The Resident's own scorecard row while its record stands it down,
    else None (above). Unreadable is None: a record nobody can read holds
    nothing back."""
    row = next((r for r in scorecard or () if isinstance(r, dict)
                and r.get("source") == RESIDENT_SOURCE), None)
    return measured_only(row, now)


def measured_only(row, now: float) -> dict | None:
    """``row`` while its record says the producer should file only what a
    measurement backs, else None: the Resident's arithmetic (above), read
    for any producer's scorecard row. A house check that names a thing the
    household keeps answering Wrong about (`checks._util.STAND_DOWN_MEASURED`)
    reads it too (#1078). Unreadable is None."""
    if not isinstance(row, dict) or lifted(row):
        return None
    try:
        streak = int(row.get("streak") or 0)
        wrong = int(row.get("wrong") or 0)
        total = int(row.get("total") or 0)
        last_wrong = float(row.get("last_wrong_ts") or 0)
    except (TypeError, ValueError):
        return None
    if not last_wrong or now - last_wrong > RESIDENT_RECENT_S:
        return None
    if streak >= HOLD_STREAK:
        return row
    if (total >= RESIDENT_MIN_ANSWERS and row.get("last") == "wrong"
            and total - wrong < RESIDENT_CONFIRM_FLOOR * total):
        return row
    return None


def resident_stand_down_reason(row: dict, about: str = "") -> str:
    """Why a Resident case was set aside, in the household's words.
    ``about`` is the entity or topic the household marked Wrong that this
    case shares (#1320), and ``row`` is the record counted over the reports
    about it alone (#1478): the hold is said as being about that, and says
    the way out that does not need agreeing with some other report."""
    wrong = int((row or {}).get("wrong") or 0)
    total = int((row or {}).get("total") or 0)
    streak = int((row or {}).get("streak") or 0)
    like = " like this one" if about else ""
    record = (f"You marked brAIn's last {streak} reports{like} wrong"
              if streak >= HOLD_STREAK else
              f"You marked {wrong} of the {total} brAIn reports{like} you "
              "answered wrong")
    if about:
        record += f", among them one about {about}"
    return (f"{record}, so brAIn now raises one{' like it' if about else ''}"
            " only when a measurement backs it (what is normal here, a "
            "room's physics or an automation's trace). This one had none, so "
            "brAIn set it aside. Restore in History puts it back, and "
            f"agreeing with a report{' like it' if about else ''} lifts this.")


def resident_stand_down_words(row: dict) -> str:
    """The same stand-down said where producer health is shown."""
    wrong = int((row or {}).get("wrong") or 0)
    total = int((row or {}).get("total") or 0)
    return (f"{wrong} of {total} marked wrong. Where three or more of the "
            "reports about the same thing or kind of reading were wrong, "
            "brAIn raises another about it only when a measurement backs "
            "it, and sets the rest aside in History. Food, water, heat, "
            "safety and security reports are raised as always.")


def never_held(row: dict, patterns: list[str] | None = None) -> bool:
    """A row no record holds back: critical, flagged as harm, from a check
    about harm, or about a protected entity.

    A check's row carries no `safety`/`protected`/`hot` flag — those live
    on the SIGNAL (`signals.make`), built later from the row — so a row
    read here is judged off what it does carry: its severity, its check
    and its entities. Protection is matched by the one matcher
    (`automation_writer.is_protected` over `protected_patterns`, the
    option parsed in one place), on the row's own entity and every item
    it names that is one; a list that cannot be read is read as
    protected, the direction that shows a card.
    """
    if not isinstance(row, dict):
        return True
    if str(row.get("severity") or "") == "critical":
        return True
    if any(row.get(flag) for flag in ("safety", "protected", "hot")):
        return True
    source = str(row.get("source") or "")
    if source.removeprefix("check:") in SAFETY_CHECKS:
        return True
    entities = [str(row.get("entity_id") or "")] + [
        str(x) for x in (row.get("items") or []) if isinstance(x, str)]
    entities = [e for e in entities if "." in e and " " not in e]
    if not entities:
        return False
    try:
        import automation_writer  # noqa: PLC0415 — a leaf's one matcher
        if patterns is None:
            patterns = automation_writer.protected_patterns()
        return any(automation_writer.is_protected(e, patterns)
                   for e in entities)
    except Exception:  # noqa: BLE001 — unreadable is not "nothing is
        # protected": the record holds nothing it cannot see.
        return True


def lopsided(scorecard) -> dict[str, dict]:
    """The qualifying rows of a scorecard, by source."""
    return {str(r["source"]): r for r in (scorecard or [])
            if isinstance(r, dict) and qualifies(r)}


# What about the device itself makes a row marked CHECKED harmless.
DEVICE_SAYS = ("unused", "not_in_use", "asleep", "covered")


def settle_look(batch, verdicts: dict, used, neutral: str) -> list[dict]:
    """Take back, in place, each verdict that lets a row go which passed its
    rule's own test (`passed_record`) and says nothing about the device: it
    needs one of `DEVICE_SAYS`, an answer of the owner's about that thing, or
    a repeat or a recovery. It becomes a closer look, forced, so the row stays
    whatever that finds. "unused" is not taken where ``used(entity)`` names
    something that uses it. Returns trail rows."""
    trail = []
    for i, signal in enumerate(batch, 1):
        answer = verdicts.get(i) or {}
        if (not signal.get("passed_record") or answer.get("fallback")
                or answer.get("verdict") not in ("ignore", "watch")):
            continue
        says = answer.get("device")
        subject = str(signal.get("subject") or "")
        if (answer.get("already") in ("duplicate", "recovered")
                or answer.get("relied_on")
                or says and not (says == "unused" and used(subject))):
            continue
        why = ("something uses it, so its being offline is not harmless"
               if says else "it said nothing about the device itself")
        verdicts[i] = {"verdict": "investigate", "why": neutral,
                       "forced": True}
        trail.append({"kind": "look_refused", "subject": subject,
                      "check": str(signal.get("source") or "")
                      .removeprefix("check:"),
                      "reason": f"brAIn's first answer was not used: {why}",
                      "text": str(signal.get("text") or "")})
    return trail


def lines(batch, scorecard, floor=None) -> list[str]:
    """One line per lopsided rule with signals in this batch.

    Signals are named by their 1-based position, as the prompt numbers
    them. ``floor`` is `resident.never_ignore`: a signal it floors is left
    out, because a record is no argument about a signal the code will not
    let be ignored anyway, and saying it there would only invite a reply
    the floor then overrules.
    """
    rules = lopsided(scorecard)
    if not rules:
        return []
    found: dict[str, list[int]] = {}
    for i, sig in enumerate(batch or [], 1):
        if not isinstance(sig, dict):
            continue
        source = str(sig.get("source") or "")
        if source not in rules:
            continue
        # A row that passed the test the record set is not argued with it again.
        if any(sig.get(flag) for flag in ("safety", "protected", "hot",
                                          "passed_record")):
            continue
        if floor is not None:
            try:
                if (floor(sig) or ("", ""))[0]:
                    continue
            except Exception:  # noqa: BLE001 — a floor that cannot be read
                continue      # is a floor: say nothing about the signal
        found.setdefault(source, []).append(i)
    out = []
    for source, idx in found.items():
        row = rules[source]
        title = str(row.get("title") or "").strip() or source
        which = ("Signal " + str(idx[0]) if len(idx) == 1 else
                 "Signals " + ", ".join(str(n) for n in idx[:-1])
                 + f" and {idx[-1]}")
        line = (f"{which} came from the rule “{title}”: the household "
                f"has marked {int(row['wrong'])} of its "
                f"{int(row['total'])} answered reports wrong, the latest "
                "included.")
        if holds(row):
            # Held by default (#698): only a look that keeps it shows it.
            line += (" The last "
                     + (f"{int(row['streak'])} in a row were wrong"
                        if int(row.get("streak") or 0) >= HOLD_STREAK
                        else "answer was wrong and so were most before it")
                     + ", so brAIn holds this rule's rows unless you keep "
                     "one for fresh, specific evidence the others did not "
                     "have.")
        out.append(line)
    return out[:MAX_LINES]
