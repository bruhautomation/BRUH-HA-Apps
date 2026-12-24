"""A correction has a scope and a lifetime, and the press only had neither.

Wrong on a check's row writes one rule (`server._record_exception`): THIS
check stands down for THIS entity, for ever. That is right for the
commonest correction — "that sensor is a contact on a cupboard nobody
opens" — and wrong for the two shapes people say just as often:

* **narrower in time.** *"It's always like that in winter"* is not "never
  tell me again"; it is "not until spring". A permanent rule written off
  that sentence is a stuck sensor in July that nothing will ever report.
* **wider in space.** *"None of the plugs in the garage matter"* is a
  statement about a room, and answering it one row at a time is the loop
  the Wrong button exists to end.

So the reason a person typed gets a second, cheap look (`correct` job: a
tool-less run with a closed schema) that answers two questions — which of
four SCOPES the sentence means, and until when — and this module turns
that answer into rules the checks read through `House.should_report`.

Four rules, each a guardrail the tests drive.

**The model never names what the rule is about.** The entity, the check
and the room come off the finding that was pressed — the surface stamps
them — and the reply only picks a scope out of :data:`SCOPES` and a
lifetime out of :data:`LIFETIMES`. A model that could name an entity
could stand down a check on one nobody was talking about.

**A scope wider than one entity is OFFERED, never written.** "Every plug
in the garage" and "this rule everywhere" are questions filed as a case
(:func:`offer_row`) the person answers with Yes or No; only the Yes writes
the rule (:func:`accept_offer`). One entity — this check on it, or any
check on it — is the press's own reach and is applied directly, with the
sentence that says so (:func:`confirmation`).

**No scope covers a safety-class or protected entity.** A smoke, gas, CO
or leak sensor, a lock, an alarm panel, an id on the protected list and
the freeze check are clamped to the press's own rule — and refused again
at READ time (`House._never_covered`, fed by :func:`scope_map`'s
``never``), because a scope written in March cannot know what was fitted
in May.

**Every rule this writes carries the report's finding key**, so the toast's
Undo (`facts_store.forget_exceptions`) and "Let brAIn raise it again"
take back what this pass added as well as what the press wrote — and a
pass that finishes after an Undo writes nothing, because the press's own
rule is gone and :func:`apply_plan` checks for it first.

Stdlib plus `facts_store` and `atomic_write`. Never raises out of a
reading function: a correction that could not be read stands nothing
down, the direction in which being wrong shows a card.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

import atomic_write
import facts_store
import prompt_kit
import textclip

log = logging.getLogger("brain.corrections")

# Narrowest first. `House.withheld_by` reads them in this order.
SCOPES = ("entity_check", "entity", "check_area", "check")
# Offered as a question, never written straight from a reply.
WIDE_SCOPES = frozenset({"check_area", "check"})
LIFETIMES = ("permanent", "date", "month", "season")
# Where a Wrong's reason says the device sits (#1476), read by the second
# look rather than by words: `enclosed` and `outdoors` are the room-air mark
# on a thermometer (`server._mark_not_room_air`), `unheated_room` a fact
# that its room is not heated (`checks._util.UNHEATED_RULE`), both written
# by `server._scope_correction` under the report's key.
PLACEMENTS = ("enclosed", "outdoors", "unheated_room")
# What the second look may say the device itself is, for good (#1656,
# #1666): written as the typed answer `exception:<state>` on the entity
# (`checks._util.BROKEN_RULE` / `RETIRED_RULE`), which every check reads.
DEVICE_STATES = ("broken", "retired")
# The unit a thermometer really reports in, when the owner said it is not
# the one Home Assistant labels it with (#2239): written as the typed fact
# `reads_unit:<unit>` on the entity, beside the broken record and by the
# same second look, and read by the frost, climate, unusual-reading checks
# and the Resident's readings (`House.read_state`, `unit_rows`). Only
# temperatures: a unit nobody can convert is no answer.
READS_UNITS = ("°C", "°F")
UNIT_PREDICATE = "reads_unit:"
SEASONS = ("spring", "summer", "autumn", "winter")
# Meteorological seasons, northern; a southern house reads them swapped.
_SEASON_MONTHS = {"spring": (3, 4, 5), "summer": (6, 7, 8),
                  "autumn": (9, 10, 11), "winter": (12, 1, 2)}
_SOUTH = {"spring": "autumn", "summer": "winter", "autumn": "spring",
          "winter": "summer"}
# A resume date further out than this is a person meaning "for good" in
# a long-winded way, and is read as permanent rather than as a date
# nobody will remember setting.
MAX_DAYS = 2 * 366

# What no wide scope may ever cover. Domains and device classes are the
# ones `signals` and `checks.automations` already treat as safety; the
# freeze check is `signals.SAFETY_CHECKS` and the tripped-detector check
# `signals.TRIPPED_CHECKS`. The tests hold these equal to
# their sources rather than importing them here, because this module is
# read by the checks snapshot and must stay a leaf.
NEVER_DOMAINS = frozenset({"lock", "alarm_control_panel"})
NEVER_CLASSES = frozenset({"smoke", "gas", "carbon_monoxide", "moisture",
                           "safety"})
# `base.heater_idle` is here for a different reason from the other two: an
# answer given about a printer heater's band ("normal while it prints") was
# stored as a rule for the whole sensor, and that must not stand down the
# one case the same person asked to hear about — a heater hot while idle.
# `safety.food_warm` (`checks/safety.py`) is food going off: an answer about
# the probe's usual range must not cover it.
NEVER_CHECKS = frozenset({"climate.freeze", "safety.tripped",
                          "safety.food_warm", "base.heater_idle"})

# Who files an offer, so the ending that answers it can tell it apart from
# every other question on the feed (`server._end_finding`).
SOURCE = "correction"
SOURCE_TITLE = "A correction you gave"

OFFERS_FILE = Path(os.environ.get("BRAIN_CORRECTION_OFFERS_FILE",
                                  "/data/correction-offers.json"))
OFFERS_MAX = 60
OFFER_TTL_S = 60 * 86400
MAX_REASON = 300

_LOCK = threading.Lock()
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTHS = ("January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December")


# ---------------------------------------------------------------------------
# The second look
# ---------------------------------------------------------------------------

# Model-facing, not person-facing: code reads the scope and lifetime, and
# the sentence the homeowner sees is composed by `confirmation`, never by
# this run. `reason` is filed as a fact, which is why the privacy half is
# kept as a rule here rather than dropped. The homeowner's words are the
# outside text, so the fence stays.
SYSTEM = prompt_kit.assemble(
    "You read one correction a homeowner gave about a report from their "
    "smart home, and say two things about it: how WIDE it is meant to be "
    "and how LONG it should last. You do not name entities and you do not "
    "write the rule — the report already says what it was about.",
    inputs=(
        "You are given today's date, the report, the rule that raised it, "
        "the device and its room, and the homeowner's words."),
    tools="",
    good=(
        "The narrowest scope the words plainly say, and a lifetime only "
        "where they name an end."),
    example="""\
- "It's a dummy sensor, ignore it" → entity, permanent, reason "This
  sensor is a dummy and reports nothing real."
- "That reading is normal for this freezer" → entity_check, permanent,
  reason "This freezer normally reads like that."
- "It's always like that in winter" → entity_check, season winter,
  reason "This reads low every winter." (a season, not permanent: it
  reports again when winter ends)
- "The pump is off for repair until 3 March" → entity_check, date,
  until_date the next 3 March, reason "" (one repair is not a standing
  truth).
- "Don't remind me again" → entity_check, permanent, reason "".
- "The sensor is inside a cabinet in the garage" → entity_check,
  permanent, placement enclosed, placement_quote "inside the pump box",
  reason "This sensor sits inside the pump box."
- "The garage is not heated" → entity_check, permanent, placement
  unheated_room, placement_quote "The garage is not heated",
  reason "The garage is not heated".
- "Ignore it, that probe is broken" → entity, permanent, device_state
  broken, state_quote "that probe is broken", reason "".
- "The spare remote is not in use any more" → entity, permanent,
  device_state retired, state_quote "The spare remote is not in use",
  reason "".
- "That probe reports Fahrenheit, not Celsius" → entity_check, permanent,
  reads_unit °F, unit_quote "That probe reports Fahrenheit", reason "".""",
    rules="""\
- Scope, widest last: entity_check (this rule, this device — the
  default), entity (every rule about this device), check_area (this rule,
  every device in the room), check (this rule, the whole house). Never
  wider than the sentence plainly says; unsure is entity_check.
- Lifetime: permanent (no end mentioned or implied), date (the day
  reporting resumes), month (the month reporting resumes), season (the
  season the condition belongs to; reporting resumes when it ends).
- placement says where the device sits, only when the words say so:
  enclosed (inside a box, a cabinet, an enclosure or a machine, so it does
  not read the room's air), outdoors, unheated_room (the room it is in is
  not heated or conditioned; insulation alone is not that), else "".
- placement_quote: with a placement, the homeowner's own words that say
  it, copied exactly from what they wrote. No such words, no placement:
  "I only use that room for laundry" says nothing about its heating.
- device_state says what the device itself is, only when the words say
  so, for good: broken (it reads wrong or does not work, so its readings
  mean nothing), retired (nobody uses it any more, it was removed or
  unplugged for good), else "". Being repaired, unplugged for now, or a
  reading that is normal for it is "".
- state_quote: with a device_state, the homeowner's own words that say
  it, copied exactly from what they wrote.
- reads_unit: the temperature unit the device really reports in (°C or
  °F), only when the words say its readings are in that unit, else "".
- unit_quote: with a reads_unit, the homeowner's own words that say it,
  copied exactly from what they wrote.
- reason is the standing truth about the HOUSE the correction implies,
  under 20 words, never about a person and never about the report — or
  "" when there is none.""",
    person_facing=False,
)

SCHEMA = {
    "type": "object",
    "properties": {
        "scope": {"type": "string", "enum": list(SCOPES)},
        "lifetime": {"type": "string", "enum": list(LIFETIMES)},
        "until_date": {"type": "string", "description":
                       "For lifetime date: YYYY-MM-DD, the day reporting "
                       "resumes."},
        "until_month": {"type": "integer", "minimum": 0, "maximum": 12,
                        "description": "For lifetime month: 1-12, the "
                                       "month reporting resumes."},
        "season": {"type": "string", "enum": ["", *SEASONS],
                   "description": "For lifetime season: the season the "
                                  "condition belongs to."},
        "reason": {"type": "string", "description":
                   "The house's standing truth, under 20 words, or \"\"."},
        "placement": {"type": "string", "enum": ["", *PLACEMENTS],
                      "description": "Where the device sits, when the "
                                     "words say so."},
        "placement_quote": {"type": "string", "description":
                            "For a placement: the homeowner's own words "
                            "that say it, copied exactly, or \"\"."},
        "device_state": {"type": "string", "enum": ["", *DEVICE_STATES],
                         "description": "What the device itself is, for "
                                        "good, when the words say so."},
        "state_quote": {"type": "string", "description":
                        "For a device_state: the homeowner's own words "
                        "that say it, copied exactly, or \"\"."},
        "reads_unit": {"type": "string", "enum": ["", *READS_UNITS],
                       "description": "The temperature unit the device "
                                      "really reports in, when the words "
                                      "say so."},
        "unit_quote": {"type": "string", "description":
                       "For a reads_unit: the homeowner's own words that "
                       "say it, copied exactly, or \"\"."},
    },
    "required": ["scope", "lifetime"],
    "additionalProperties": False,
}


def prompt(finding: dict, note: str, *, entity_name: str = "",
           area_name: str = "", check_title: str = "",
           today: dt.date | None = None) -> str:
    """The run's whole input: the report, what it was about, the words."""
    today = today or dt.date.today()
    lines = [
        f"Today is {today.isoformat()}.",
        f"The report: “{str(finding.get('text') or '')[:240]}”",
    ]
    if check_title:
        lines.append(f"The rule that raised it: {check_title}")
    if entity_name:
        lines.append(f"The device it is about: {entity_name}")
    if area_name:
        lines.append(f"The room that device is in: {area_name}")
    lines.append(f"The homeowner said it is not a problem, because: "
                 f"“{str(note or '')[:MAX_REASON]}”")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Lifetime arithmetic
# ---------------------------------------------------------------------------

def _first_of(year: int, month: int) -> dt.date:
    return dt.date(year, month, 1)


def _next_first(today: dt.date, month: int) -> dt.date:
    """The next first-of-`month` strictly after today."""
    year = today.year
    candidate = _first_of(year, month)
    if candidate <= today:
        candidate = _first_of(year + 1, month)
    return candidate


def season_resume(season: str, today: dt.date, *,
                  southern: bool = False) -> dt.date | None:
    """The first day after the season ends, next time it ends.

    "It's like that every winter" is said in winter or as it comes on, so
    the answer is the next first-of-the-month after the season's last
    month: said in October or in January it is the first of March. A
    southern house names its seasons the other way round, so its "winter"
    is the months a northern one calls summer.
    """
    season = str(season or "").lower()
    if season == "fall":
        season = "autumn"
    if season not in SEASONS:
        return None
    months = _SEASON_MONTHS[_SOUTH[season] if southern else season]
    return _next_first(today, months[-1] % 12 + 1)


def resume_date(reply: dict, today: dt.date, *,
                southern: bool = False) -> dt.date | None:
    """When reporting starts again, or None for a permanent correction.

    Every answer the model can give is checked here: a date in the past,
    a month out of range or a season nobody has is no lifetime at all,
    and a resume date past :data:`MAX_DAYS` is read as permanent.
    """
    kind = str(reply.get("lifetime") or "permanent")
    when: dt.date | None = None
    if kind == "date":
        raw = str(reply.get("until_date") or "").strip()
        if _DATE_RE.match(raw):
            try:
                when = dt.date.fromisoformat(raw)
            except ValueError:
                when = None
    elif kind == "month":
        month = reply.get("until_month")
        if isinstance(month, int) and not isinstance(month, bool) \
                and 1 <= month <= 12:
            when = _next_first(today, month)
    elif kind == "season":
        when = season_resume(str(reply.get("season") or ""), today,
                             southern=southern)
    if when is None or when <= today:
        return None
    if (when - today).days > MAX_DAYS:
        return None
    return when


def expires_for(resume: dt.date | None) -> str:
    """`facts_store`'s `expires` for a resume date: the day before it.

    A fact is live through its `expires` day (`facts_store._expired` is
    `stamp < today`), so the rule stops standing the check down on the
    morning reporting is meant to resume.
    """
    if resume is None:
        return ""
    return (resume - dt.timedelta(days=1)).isoformat()


def until_words(resume: dt.date | None) -> str:
    """'until October', 'until 14 March', or '' for permanent."""
    if resume is None:
        return ""
    if resume.day == 1:
        return f"until {_MONTHS[resume.month - 1]}"
    return f"until {resume.day} {_MONTHS[resume.month - 1]}"


def house_southern(config_dir: str = "/config") -> bool:
    """Whether the house is south of the equator, read off Core's config.

    Best effort and False on anything unreadable: a season is the one
    lifetime that depends on it, and the northern reading is the one most
    houses need.
    """
    try:
        with open(os.path.join(config_dir, ".storage", "core.config"),
                  encoding="utf-8") as fh:
            data = json.load(fh).get("data") or {}
        return float(data.get("latitude") or 0.0) < 0.0
    except (OSError, ValueError, TypeError, AttributeError):
        return False


# ---------------------------------------------------------------------------
# The plan: a reply, checked
# ---------------------------------------------------------------------------

def _domain(entity_id: str) -> str:
    return entity_id.split(".", 1)[0] if "." in entity_id else ""


def _protected(given=None) -> list[str]:
    """The protected list's patterns: a caller's own, else the option's."""
    if given is not None:
        return given
    raw = os.environ.get("BRAIN_PROTECTED_ENTITIES", "").split(",")
    return [x.strip().lower() for x in raw if x.strip()]


def never_covered(entity_id: str, check_id: str, *, device_class: str = "",
                  protected=(), device_classes=()) -> bool:
    """Is this a pair no scope wider than the press may reach?

    The write-time half of `House._never_covered`; the read-time half is
    the one that cannot be walked round, this one stops a question being
    asked that could only be refused.
    """
    if check_id in NEVER_CHECKS:
        return True
    if _domain(entity_id) in NEVER_DOMAINS:
        return True
    if device_class and device_class in NEVER_CLASSES:
        return True
    # What else is on its device: a leak sensor's battery is its battery.
    if any(c in NEVER_CLASSES for c in device_classes or ()):
        return True
    target = entity_id.lower()
    return any(p in (target, f"{_domain(target)}.*", "*")
               for p in (str(x).lower() for x in protected or ()))


def check_of(finding: dict) -> str:
    source = str(finding.get("source") or "")
    return source[len("check:"):] if source.startswith("check:") else ""


# A reason that says WHEN the thing is meant to act: "it only turns on
# when the thermostat reads above 60%", "it stays off unless the room is
# damp". That is a fact about a condition, not "this is never a problem" —
# stored as a blanket rule it silenced the Resident about the unit for good,
# including on the day the condition held and the unit stayed off. So it is
# kept as a fact (`server._end_finding`), the Resident writes no rule for
# it, and a check's rule is never widened past the press's own.
# The same condition comes in other words too, and each was a whole-entity
# mute: "normal while it is running" (the shape `chores.report_while`
# already reads as a state, so the press and the check must agree it is a
# condition), "only the ecobee sensor counts" (which of several things
# matters is not "none of them do"), and "except when …".
_WHICH_COUNTS = r"\bonly\b(?:\W+\w+){1,6}?\W+(?:counts?|matters?)\b"
_WHICH_COUNTS_RE = re.compile(_WHICH_COUNTS, re.I)
_CONDITIONAL_RE = re.compile(
    r"\bonly\b(?:\W+\w+){0,8}?\W+(?:when|whenever|if|while|once|after|"
    r"above|below)\b"
    r"|\b(?:unless|as long as|provided that)\b"
    r"|\bexcept\s+(?:when|whenever|if|while|during)\b"
    r"|\b(?:normal|fine|ok|okay|expected|usual)\b(?:\W+\w+){0,6}?\W+"
    r"(?:while|when|whenever|during)\b"
    r"|" + _WHICH_COUNTS, re.I)


def conditional(note: str) -> bool:
    """Whether a reason says the thing acts only under a condition."""
    return bool(_CONDITIONAL_RE.search(str(note or "")))


# A reason that says the thing is out of use FOR NOW: being repaired,
# unplugged for now, "I need to fix this light", "I'll plug it back in
# soon". That is not "this rule is wrong here" — stored as a rule it went
# quiet for good about a light somebody meant to repair, and stored as a
# fact it went quiet about nothing and the suggestion came straight back.
# It is the snooze the person meant (`server._end_finding`): no rule, quiet
# for the period it names, and over early when the thing reports again.
# A reason that says it stays that way ("I won't fix it", "do not plan to
# replace it", "unpowered unless we're using it") is for good, and is not.
_TEMPORARY_RE = re.compile(
    r"\b(?:temporar(?:il)?y|for now|for the moment|for a (?:bit|while)|"
    r"being (?:repaired|fixed|replaced|serviced|rebuilt)|"
    r"(?:in|for|away for|out for|sent (?:off|away) for) (?:a )?repairs?|"
    r"getting (?:it |them )?(?:repaired|fixed|replaced)|"
    r"(?:need|needs|going|have|has|got) to (?:fix|repair|replace|re-?pair|"
    r"reconnect|plug)|"
    r"(?:i'?ll|i will|we'?ll|we will|i'?m going to|we'?re going to) "
    r"(?:fix|repair|replace|re-?pair|reconnect|plug|put (?:it|them) back)|"
    r"plug(?:ged)? (?:it |them )?back in|"
    r"waiting (?:for|on) (?:a |the )?(?:new |replacement )?"
    r"(?:part|parts|replacement|repair|fix|bulb|battery)|"
    r"fixing (?:it|them|this|that)|"
    r"out of (?:use|action|service|order) (?:for now|until|while|at the)|"
    r"until (?:i|we) (?:fix|repair|replace|get|plug))", re.I)
_FOR_GOOD_RE = re.compile(
    r"\b(?:won'?t|will not|not going to|never|don'?t|do not|no plans? to|"
    r"not plan(?:ning)? to|isn'?t going to|aren'?t going to)\b"
    r"(?:\W+\w+){0,4}?\W+(?:fix|repair|replace|plug|use|reconnect|"
    r"bother)\b"
    r"|\b(?:unless|most of the year|permanently|for good|seasonal)\b", re.I)
# How long a snooze a reason that names no period gets, and the most any
# reason gets: past a season it is not "for now".
TEMPORARY_DAYS = 14
TEMPORARY_MAX_DAYS = 90
_PERIOD_RE = re.compile(
    r"\b(\d{1,3}|a|an|one|two|three|four|five|six|a couple of|a few)\s+"
    r"(day|days|week|weeks|month|months|year|years)\b", re.I)
_PERIOD_NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3,
                   "four": 4, "five": 5, "six": 6, "a couple of": 2,
                   "a few": 3}
_PERIOD_UNITS = {"day": 1, "week": 7, "month": 30, "year": 365}


# A reason that says a device is normally WITHOUT POWER: "unpowered unless
# we're using it", "unplugged except when we need it", "off most of the
# year". Under `dev.unavailable` that is the state the check reports called
# normal, and the use it is excepted for is nothing any state shows — so
# it is the rule, where the same shape of condition under another check is
# kept as a fact and asked about (`server._unwatchable_condition`). "For
# now" is `temporary`'s, and is not this.
_UNPOWERED_RE = re.compile(
    r"\b(?:unpowered|unplugged|powered (?:off|down)|switched off|turned off|"
    r"off at the (?:wall|plug|socket|breaker)|no power|not powered|"
    r"not plugged in)\b", re.I)
_NORMALLY_RE = re.compile(
    r"\b(?:unless|except (?:when|while|if)|only (?:on|powered|plugged)|"
    r"until (?:we|i|someone) (?:use|need)|when (?:not|we'?re not) (?:in use|"
    r"using|needed)|most of the (?:year|time)|(?:in|during|over|for) the "
    r"(?:winter|summer|off.?season)|seasonal|normally|usually|always|"
    r"expected)\b", re.I)


def normally_unpowered(note: str) -> bool:
    """Whether a reason says the device is normally without power."""
    text = str(note or "")
    return (bool(_UNPOWERED_RE.search(text) and _NORMALLY_RE.search(text))
            and not temporary(text))


def temporary(note: str) -> bool:
    """Whether a reason says the thing is out of use for now, not for good."""
    text = str(note or "")
    return bool(_TEMPORARY_RE.search(text)) and not _FOR_GOOD_RE.search(text)


# A reason that says the device itself is finished with: nobody uses it any
# more, it was retired or thrown out, or the sensor is simply broken. That
# is about the DEVICE, so it stands down every check that would say the
# device has gone quiet or reads wrong (`House.answered_off`) — and it is
# not a deferral, nor a for-now.
# Two halves: the device is out of use (nobody uses it, it went), and the
# device is broken. Both finish it for the checks; only the first is a
# reason to offer taking it out of the automations (`asks_cleanup`).
# "Not in use at night", "not in use in summer", "not in use this week":
# a span of the day or the year after the words narrows them to it, so the
# device is not finished with (#2484). A preposition or a "this", "today",
# "right now" straight after them is that span.
_QUALIFIED = (r"\s+(?:at|during|in|on|over|overnight|when|whenever|while|"
              r"until|till|after|before|between|from|except|outside|unless|"
              r"if|this|today|tonight|right\s+now|currently|yet)\b")
_UNUSED_WORDS = (
    r"(?:no longer|never)\s+(?:use|using|used|need|needed)\b|"
    r"(?:don'?t|do not|doesn'?t|did not|didn'?t|not)\s+(?:use|using|need)\s+"
    r"(?:it|them|(?:this|that|these|those|the)(?:\s+\w+)?)\s+any ?more|"
    r"(?:don'?t|do not|doesn'?t|not)\s+(?:use|using)\s+(?:it|them|"
    r"(?:this|that|these|those|the)(?:\s+\w+)?)\b|"
    r"(?:not|no longer) in use(?!" + _QUALIFIED + r")|"
    r"not used(?! to)\b(?!" + _QUALIFIED + r")|(?<!not )(?<!n't )unused\b|retired|"
    r"decommission(?:ed)?|thrown (?:out|away)|got rid of|gave (?:it|them) "
    r"away|binned|scrapped")
_BROKEN_WORDS = (
    r"(?:is|are|it'?s)\s+(?:completely |totally |just )?"
    r"(?:broken|faulty|defective|dead for good|junk|a dud)|"
    r"(?:sensor|device|remote|unit)\s+(?:is\s+)?(?:broken|faulty)")
_UNUSED_RE = re.compile(r"\b(?:" + _UNUSED_WORDS + r")", re.I)
_GONE_RE = re.compile(r"\b(?:" + _UNUSED_WORDS + r"|" + _BROKEN_WORDS + r")",
                      re.I)


# The owner's typed answer about a device (`checks._util.RETIRED_RULE` /
# `BROKEN_RULE`, #1656, #1666), said by `known_faulty` in one of these
# sentences so every reader of its map takes it without reading the owner's
# words: the record is the answer, whatever they typed beside it.
TYPED_RETIRED = "You said it is no longer in use"
TYPED_BROKEN = "You said this sensor is broken"
# And the owner's rule leaving the thing out of everything (`exception:*`:
# Stop watching, a Wrong read as "anything about it", "ignore this
# sensor"; #2484), said the same way so the readers that only read this
# map — the Resident's first look, the activity summary — leave it out too.
TYPED_LEFT_OUT = "You asked brAIn to leave it out"
_TYPED_LEAD_RE = re.compile(
    "^(?:" + re.escape(TYPED_RETIRED) + "|" + re.escape(TYPED_BROKEN)
    + "|" + re.escape(TYPED_LEFT_OUT) + ")\\b")


def typed_reason(kind: str, words: str = "") -> str:
    """The sentence `known_faulty` keeps for a typed answer of ``kind``
    (`retired` or `broken`), with the owner's words when there are any."""
    lead = TYPED_RETIRED if kind == "retired" else TYPED_BROKEN
    words = " ".join(str(words or "").split())
    return f"{lead}: “{textclip.clip(words, 200)}”" if words else lead + "."


def is_typed_reason(text: str) -> bool:
    """Whether a `known_faulty` reason is a typed answer's sentence."""
    return bool(_TYPED_LEAD_RE.match(str(text or "")))


def gone_for_good(note: str) -> bool:
    """Whether a reason says the device is retired, unused or broken."""
    text = str(note or "")
    if _TYPED_LEAD_RE.match(text):
        return True
    return bool(_GONE_RE.search(text)) and not temporary(text)


def out_of_use(note: str) -> bool:
    """Whether a reason says, for good, that nobody uses the device any
    more — the half of `gone_for_good` that is not "broken". Never a
    question, a condition or a for-now."""
    text = " ".join(str(note or "").split())
    return (bool(text) and "?" not in text and bool(_UNUSED_RE.search(text))
            and not temporary(text) and not conditional(text))


# What `facts_store.exception_text` writes when the Wrong carried no reason
# of its own: the report's words, never the owner's.
_REPORT_ECHO_RE = re.compile(
    r'^(?:".*" was reported and marked wrong|A report was marked wrong)$',
    re.S)


# How many of the owner's corrections a proposal quotes (`owner_words`).
OWNER_WORDS_MAX = 2


def owner_said_map(now: float | None = None) -> dict[str, str]:
    """``{entity_id: the owner's newest words about it}`` over every live
    correction (`owner_words`' rows), for the checks snapshot: a check's row
    about the entity quotes them (`checks._cite_owner`, #1675). Unreadable
    is empty."""
    now = time.time() if now is None else float(now)
    try:
        rows = facts_store.export_rows()
    except Exception as exc:  # noqa: BLE001
        log.debug("owner_said_map: %s", exc)
        return {}
    best: dict[str, tuple[int, str]] = {}
    for row in rows:
        if str(row.get("source") or "") != SOURCE:
            continue
        if facts_store._expired(row, now):  # noqa: SLF001
            continue
        text = " ".join(str(row.get("text") or "").split())
        if not text or is_report_echo(text):
            continue
        named = row.get("subjects") if isinstance(row.get("subjects"), list) \
            else [row.get("subject")]
        stamp = int(row.get("ts") or 0)
        for subject in named or ():
            subject = str(subject or "")
            if facts_store.subject_kind(subject) != "entity":
                continue
            if subject not in best or stamp > best[subject][0]:
                best[subject] = (stamp, text)
    return {eid: text for eid, (_ts, text) in best.items()}


def owner_words(subjects, now: float | None = None,
                limit: int = OWNER_WORDS_MAX) -> list[tuple[str, str]]:
    """``[(subject, the owner's words)]``: the corrections the household
    gave about these entities or rooms (``area:<id>``), newest first (#1665,
    #1675) — every live fact a correction wrote (a Wrong's rule or its
    reason, a typed answer, a room said to be unheated) that carries the
    owner's own words, never a report echoed back. Read before a proposal
    about them is raised, so it is said beside what they told brAIn.
    Unreadable is none."""
    wanted = {str(s) for s in subjects or () if s}
    if not wanted:
        return []
    now = time.time() if now is None else float(now)
    try:
        rows = facts_store.export_rows()
    except Exception as exc:  # noqa: BLE001
        log.debug("owner_words: %s", exc)
        return []
    found = []
    for row in rows:
        if str(row.get("source") or "") != SOURCE:
            continue
        if facts_store._expired(row, now):  # noqa: SLF001
            continue
        named = row.get("subjects") if isinstance(row.get("subjects"), list) \
            else [row.get("subject")]
        hit = next((str(n) for n in named or () if str(n) in wanted), "")
        text = " ".join(str(row.get("text") or "").split())
        if not hit or not text or is_report_echo(text):
            continue
        found.append((int(row.get("ts") or 0), hit, text))
    found.sort(key=lambda r: -r[0])
    out: list[tuple[str, str]] = []
    for _ts, hit, text in found:
        if any(text == t for _h, t in out):
            continue
        out.append((hit, text))
        if len(out) >= max(1, int(limit)):
            break
    return out


def is_report_echo(text: str) -> bool:
    """Whether a rule's text is the report's words a bare Wrong stored
    (`facts_store.exception_text`), not the owner's."""
    return bool(_REPORT_ECHO_RE.match(str(text or "").strip()))


def known_faulty(now: float | None = None) -> dict[str, str]:
    """``{entity_id: reason}`` for every entity somebody said is broken or
    finished with (`gone_for_good`), or asked to have left out of everything
    (`exception:*`), read off the rules a Wrong wrote.

    A Wrong's rule is keyed on the row it ended: "this sensor is broken" on a
    case about a pump stood only that case down. This tells every look, in
    code, that the sensor is not evidence.
    """
    out: dict[str, str] = {}
    try:
        # The owner's typed answer first (`typed_rows`): no words read.
        out = {eid: typed_reason(*row) for eid, row in typed_rows(now).items()}
    except Exception as exc:  # noqa: BLE001 — unread holds nothing back
        log.debug("known_faulty typed: %s", exc)
    try:
        for eid, texts in facts_store.exception_reasons(now).items():
            if eid in out:
                continue
            for text in texts:
                # A bare Wrong stores the REPORT's words (`facts_store.
                # exception_text`), and a report that said "the sensor is
                # broken", marked wrong, is the owner saying it is not.
                if _REPORT_ECHO_RE.match(text.strip()):
                    continue
                if gone_for_good(text):
                    out[eid] = text
                    break
    except Exception as exc:  # noqa: BLE001 — unread holds nothing back
        log.debug("known_faulty: %s", exc)
    try:
        for check, row in _ruled(now):
            eid = str(row.get("subject") or "")
            if check != "*" or eid in out or facts_store.subject_kind(eid) != "entity":
                continue
            words = " ".join(str(row.get("text") or "").split())
            if is_report_echo(words) or words.startswith("Stop watching "):
                words = ""
            out[eid] = (f"{TYPED_LEFT_OUT}: “{textclip.clip(words, 200)}”"
                        if words else TYPED_LEFT_OUT + ".")
    except Exception as exc:  # noqa: BLE001 — unread holds nothing back
        log.debug("known_faulty left out: %s", exc)
    return out


def _ruled(now: float | None):
    """``(check, row)`` for each rule a Wrong wrote that is in force."""
    at = time.time() if now is None else float(now)
    for row in facts_store.export_rows():
        rule = str(row.get("predicate") or "")
        if (rule.startswith(facts_store.EXCEPTION_PREFIX)
                and not facts_store._expired(row, at)):  # noqa: SLF001
            yield rule[len(facts_store.EXCEPTION_PREFIX):], row


def asked_left_out(now: float | None = None) -> list[tuple[str, str]]:
    """``[(entity_id, check)]`` for each older answer that asks for the thing
    to be left out (`leaves_out`), kept as one check's or one case's rule:
    never a guess between two things. The floors are `stop_watching.set_aside`'s."""
    asked: dict[tuple, set[str]] = {}
    for check, row in _ruled(now):
        text = str(row.get("text") or "")
        if check != "*" and leaves_out(text):
            report = (check, text, row.get("finding_key") or row.get("about"))
            asked.setdefault(report, set()).update(
                s for s in facts_store._subjects_of(row)  # noqa: SLF001
                if facts_store.subject_kind(s) == "entity")
    return [(min(ids), key[0]) for key, ids in asked.items() if len(ids) == 1]


# The typed answers' rule ids (`checks._util.RETIRED_RULE`, `BROKEN_RULE`),
# spelled here because this module is read by the checks snapshot and must
# stay a leaf.
SET_ASIDE_KINDS = ("retired", "broken")


def typed_rows(now: float | None = None) -> dict[str, tuple[str, str]]:
    """``{entity_id: (kind, the owner's words)}`` for every live typed
    answer (`exception:retired`, `exception:broken`) — on the entity it was
    written about, never fanned out: one such fact names one entity. Retired
    wins over broken where both stand."""
    now = time.time() if now is None else float(now)
    out: dict[str, tuple[str, str]] = {}
    for row in facts_store.export_rows():
        predicate = str(row.get("predicate") or "")
        kind = predicate[len(facts_store.EXCEPTION_PREFIX):] \
            if predicate.startswith(facts_store.EXCEPTION_PREFIX) else ""
        if kind not in SET_ASIDE_KINDS or facts_store._expired(row, now):  # noqa: SLF001
            continue
        eid = str(row.get("subject") or "")
        if facts_store.subject_kind(eid) != "entity":
            continue
        if eid in out and out[eid][0] == "retired":
            continue
        out[eid] = (kind, str(row.get("text") or ""))
    return out


def unit_rows(now: float | None = None) -> dict[str, dict]:
    """``{entity_id: {"unit", "text"}}``: the unit each thermometer really
    reports in, by the owner's newest live `reads_unit:` correction about
    it (#2239, written by the second look only), on the entity it was
    written about."""
    now = time.time() if now is None else float(now)
    best: dict[str, tuple[int, dict]] = {}
    for row in facts_store.export_rows():
        predicate = str(row.get("predicate") or "")
        unit = predicate[len(UNIT_PREDICATE):] \
            if predicate.startswith(UNIT_PREDICATE) else ""
        if (unit not in READS_UNITS or row.get("source") != SOURCE
                or facts_store._expired(row, now)):  # noqa: SLF001
            # Only the owner's own correction: a unit some other writer
            # put down is not what they said.
            continue
        eid = str(row.get("subject") or "")
        if facts_store.subject_kind(eid) != "entity":
            continue
        stamp = int(row.get("ts") or 0)
        if eid not in best or stamp >= best[eid][0]:
            best[eid] = (stamp, {"unit": unit,
                                 "text": str(row.get("text") or "")})
    return {eid: entry for eid, (_ts, entry) in best.items()}


# "This sensor is broken", strictly (#1202): the one reason that takes a
# thermometer out of the freeze check and the heat model. `gone_for_good`
# reads "the heater is broken" or "no longer used" as the device finished
# with, which is fine for a battery reminder and a frozen pipe here. So a
# reason counts only when EVERY clause of it is one of these, and at least
# one says the sensor is broken: the subject is a sensor, a thermometer, a
# probe or a reading (with at most three words naming which), or a bare
# "it / this / that" or nothing at all. Anything else in the sentence — a
# heater, a window, "sensor fine", "not broken", "retired" — and it is not.
_SENSOR_HEAD = (r"(?:(?:temperature|temp)\s+)?(?:sensors?|thermometers?|"
                r"probes?|readings?|thermostat\s+sensor)")
_BROKEN_WORD = (r"(?:completely\s+|totally\s+|just\s+|really\s+|clearly\s+)?"
                r"(?:broken|faulty|defective|dead|junk|a\s+dud|bust|busted)")
_COPULA = r"(?:\s+(?:is|are|was|were|has\s+been|have\s+been)|'s)?"
_OPENER = r"(?:(?:yes|yeah|no|nope|sorry|actually|fyi|well)\s+)*"
# the (kitchen) sensor is broken / broken sensor
_NAMED_BROKEN_RE = re.compile(
    _OPENER + r"(?:(?:(?:the|this|that|my|our|its|that\s+one|this\s+one)\s+)?"
    r"(?:[a-z0-9]+\s+){0,3}?" + _SENSOR_HEAD + _COPULA + r"\s+" + _BROKEN_WORD
    + r"|" + _BROKEN_WORD + r"\s+" + _SENSOR_HEAD + r")", re.I)
# it / this / that (one) is broken, or just "broken"
_BARE_BROKEN_RE = re.compile(
    _OPENER + r"(?:(?:it|this|that|this\s+one|that\s+one)" + _COPULA
    + r"\s+)?" + _BROKEN_WORD, re.I)
_SENSOR_FILLER_RE = re.compile(
    r"(?:please\s+)?(?:ignore|disregard)(?:\s+(?:it|this|that|this\s+one|"
    r"(?:the|this|that|its)\s+(?:" + _SENSOR_HEAD + r")))?(?:\s+please)?"
    r"|(?:it|this|that)\s+(?:reads|is\s+reading)\s+wrong", re.I)
_CLAUSE_SPLIT_RE = re.compile(r"[.,;:!?()\n—–-]+\s*|\s+(?:and|but|so|or)\s+",
                              re.I)
# Any word that says it is NOT broken, anywhere in the reason, and it is
# not read as broken: "sensor fine, heater broken", "it isn't broken".
_NEGATION_RE = re.compile(r"\b(?:not|never|fine|ok|okay|works|working|"
                          r"accurate|correct|right)\b|n't\b", re.I)


def says_sensor_broken(note: str, *, bare: bool = True) -> bool:
    """Whether a reason says, about nothing but the sensor, that it is
    broken. Strict on purpose: in doubt it is not. ``bare=False`` takes
    only a reason that names the sensor ("it is broken" under a row about
    a room's heat could mean the heating)."""
    text = str(note or "").replace("’", "'").strip().lower()
    if not text or _REPORT_ECHO_RE.match(text) or _NEGATION_RE.search(text):
        return False
    if temporary(text):
        return False
    said = False
    for clause in _CLAUSE_SPLIT_RE.split(text):
        clause = clause.strip()
        if not clause:
            continue
        if _NAMED_BROKEN_RE.fullmatch(clause) or (
                bare and _BARE_BROKEN_RE.fullmatch(clause)):
            said = True
        elif not _SENSOR_FILLER_RE.fullmatch(clause):
            return False
    return said


def about_one_sensor(entity_id: str, reason: str) -> bool:
    """Whether a `known_faulty` reason is about this one sensor and not the
    device it is on: the typed "Sensor is broken", or words that say so.
    What else the device has (its battery, its link, its other probe) still
    reports, where "we got rid of it" is about all of it."""
    text = str(reason or "")
    if text.startswith(TYPED_BROKEN):
        return True
    if text.startswith(TYPED_LEFT_OUT):
        text = text[len(TYPED_LEFT_OUT):].strip(" :.“”")
    # "It is broken" under a sensor's report is the sensor; under a pump's,
    # the pump.
    return says_sensor_broken(
        text, bare=_domain(entity_id) in ("sensor", "binary_sensor"))


# "Ignore this sensor", "it isn't worth tracking", "not in use", "broken,
# ignore" (#2484): the owner asking brAIn to leave the THING out, read the
# way `says_sensor_broken` reads "broken" — every clause one of these
# shapes, at least one of them naming the thing or saying it is not used or
# not worth watching, and nothing else in the reason. "Ignore the noise,
# it's fine now" and "not in use at night" are not it.
_THING = (r"(?:it|this|that|this\s+one|that\s+one|(?:the|this|that)\s+"
          r"(?:" + _SENSOR_HEAD + r"|device|entity|thing))")
_IGNORE_THING_RE = re.compile(
    r"(?:please\s+)?(?:just\s+)?(?:ignore|disregard)\s+(?:the|this|that)\s+"
    r"(?:" + _SENSOR_HEAD + r"|device|entity)(?:\s+please)?", re.I)
_NOT_WORTH_RE = re.compile(
    r"(?:" + _THING + r"(?:\s+is|'s)?\s+|is\s+)?not\s+worth\s+(?:tracking|"
    r"watching|monitoring|checking|following)(?:\s+any\s?more)?", re.I)
_NOT_IN_USE_RE = re.compile(
    r"(?:" + _THING + _COPULA + r"\s+)?(?:(?:not|no\s+longer)\s+in\s+use|"
    r"no\s+longer\s+used|not\s+used)(?:\s+any\s?more)?", re.I)


def leaves_out(note: str) -> bool:
    """Whether a reason asks brAIn to leave the thing out altogether, and
    says nothing else. Strict on purpose: in doubt it is not, and the
    answer stays the rule on the one check it was given on."""
    text = str(note or "").replace("’", "'").strip().lower()
    text = re.sub(r"\bisn't\b", "is not", text)
    # A question ("broken?") or a condition is not the owner deciding.
    if (not text or "?" in text or _REPORT_ECHO_RE.match(text)
            or temporary(text) or conditional(text)):
        return False
    said = False
    for clause in _CLAUSE_SPLIT_RE.split(text):
        clause = clause.strip()
        if not clause:
            continue
        if (_IGNORE_THING_RE.fullmatch(clause)
                or _NOT_WORTH_RE.fullmatch(clause)
                or _NOT_IN_USE_RE.fullmatch(clause)
                or _NAMED_BROKEN_RE.fullmatch(clause)
                or _BARE_BROKEN_RE.fullmatch(clause)):
            said = True
        elif not _SENSOR_FILLER_RE.fullmatch(clause):
            return False
    return said


def sensor_said_broken(now: float | None = None) -> dict[str, str]:
    """``{entity_id: the owner's words}`` for every sensor the owner said,
    in a reason of their own, is broken (#1202) — the freeze check's and the
    heat model's answer, stricter than `known_faulty` by structure:

    * a live exception rule (what a Wrong wrote) whose ONLY subject is that
      entity — never one fanned out over every entity a case or a row
      cited (another rule under the same report, `finding_key`, or the same
      words and report, under a different subject, is a fan-out too);
    * whose words pass `says_sensor_broken` (naming the sensor, on a
      climate check's row).
    Unreadable is none: a missed exemption is a warning they can dismiss.
    """
    now = time.time() if now is None else float(now)
    out: dict[str, str] = {}
    try:
        rows = [r for r in facts_store.export_rows()
                if str(r.get("predicate") or "").startswith(
                    facts_store.EXCEPTION_PREFIX)
                and not facts_store._expired(r, now)]  # noqa: SLF001
    except Exception as exc:  # noqa: BLE001
        log.debug("sensor_said_broken: %s", exc)
        return {}

    subjects = facts_store._subjects_of  # noqa: SLF001
    by_key: dict[str, set[str]] = {}
    by_words: dict[tuple[str, str], set[str]] = {}
    for row in rows:
        names = set(subjects(row))
        key = str(row.get("finding_key") or "")
        if key:
            by_key.setdefault(key, set()).update(names)
        words = (str(row.get("text") or ""), str(row.get("about") or ""))
        by_words.setdefault(words, set()).update(names)
    for row in rows:
        names = subjects(row)
        if (str(row.get("predicate") or "")
                == facts_store.EXCEPTION_PREFIX + "broken" and names[:1]
                and facts_store.subject_kind(names[0]) == "entity"):
            # The owner's typed answer (`checks._util.BROKEN_RULE`): one
            # entity, no words to read.
            out[names[0]] = str(row.get("text") or "") or TYPED_BROKEN
            continue
    for row in rows:
        names = subjects(row)
        if len(names) != 1 or not names[0] or names[0] in out:
            continue
        eid = names[0]
        if facts_store.subject_kind(eid) != "entity":
            continue
        key = str(row.get("finding_key") or "")
        if key and by_key.get(key, set()) != {eid}:
            continue
        words = (str(row.get("text") or ""), str(row.get("about") or ""))
        if by_words.get(words, set()) != {eid}:
            continue
        # On a climate check's row (a room cooling, a window, the heating)
        # "it is broken" may be the heating or the window: the sensor named.
        check = str(row.get("predicate") or "")[
            len(facts_store.EXCEPTION_PREFIX):]
        if says_sensor_broken(words[0], bare=not check.startswith("climate.")):
            out[eid] = words[0]
    return out


# The security checks' prefix: never stood down by an answer about a device.
SECURITY_PREFIX = "sec."


def broken_answer(entity_id: str, check_id: str = "", *, faulty,
                  never=None, device_class: str = "", protected=None,
                  note=None, now: float | None = None) -> str:
    """The household's own words calling ``entity_id`` broken, when they
    cover a row from ``check_id`` about it; "" when they do not (#701).

    The ONE answer every reader shares — the device checks
    (`House.answered_off`), the first look (`resident.set_aside_broken`)
    and the investigation gate (`server._settled_devices`). In order:

    * the floors first: a security check (`SECURITY_PREFIX`), and a pair
      `never_covered` names — a leak, smoke or gas sensor, a lock, an
      alarm, the protected list — is reasoned about whatever was said.
      ``never`` is the caller's own reading of those floors
      (`House._never_covered`, over the snapshot's table) when it has one;
    * only the wording that already finishes a device (`gone_for_good`,
      as `known_faulty` keeps it) — never words of its own;
    * a decision trail entry for the row it drops, through ``note`` (a
      check's pass collects them) or straight onto the trail.
    """
    eid = str(entity_id or "")
    check = str(check_id or "")
    if not eid or not isinstance(faulty, dict):
        return ""
    reason = str(faulty.get(eid) or "")
    if not reason or not gone_for_good(reason):
        return ""
    if check.startswith(SECURITY_PREFIX):
        return ""
    if is_typed_reason(reason) and food_floor(eid, device_class=device_class):
        # A typed answer never sets aside a thing that keeps food, water or
        # the home safe (`food_floor`, #1656 review).
        return ""
    if never is not None:
        if never(eid, check):
            return ""
    else:
        if never_covered(eid, check, device_class=device_class,
                         protected=_protected(protected)):
            return ""
    row = {"kind": "exception", "subject": eid, "check": check,
           "reason": reason,
           "text": ("you asked brAIn to leave it out"
                    if reason.startswith(TYPED_LEFT_OUT)
                    else "you said this sensor is broken")}
    try:
        if note is not None:
            note(row)
        else:
            import decision_trail  # noqa: PLC0415 — a leaf, read lazily
            decision_trail.note_many([row], now)
    except Exception as exc:  # noqa: BLE001 — the trail never costs the answer
        log.debug("broken_answer: %s", exc)
    return reason


# What a look's not-news word (`resident.ALREADY`: cosmetic, already known,
# already answered, a duplicate…) may never set aside, whatever it says
# (#790). Two attempts read "can wait" and "needs nothing" out of a look's
# prose and held a wet leak sensor and a smoke alarm whose battery needed
# replacing that day; the word is a field now, and this is the floor under
# it: the harm producers, a security check, a critical row, high stakes,
# and every pair `never_covered` names (a leak, smoke or gas sensor, a
# lock, an alarm, the protected list) — plus a lock or tamper class on a
# binary sensor, which is a lock however it is wired.
NOT_NEWS_SOURCES = frozenset({"safety", "security", "correction"})
NOT_NEWS_CLASSES = NEVER_CLASSES | {"lock", "tamper", "co"}


def not_news_floor(entity_id: str = "", source: str = "", *,
                   severity: str = "", stakes: str = "",
                   device_class: str = "", protected=None) -> str:
    """Why a look's not-news word may NOT set this row aside, or "" when
    it may. The one floor both tiers and the store read."""
    src = str(source or "")
    check = src[len("check:"):] if src.startswith("check:") else ""
    if src in NOT_NEWS_SOURCES:
        return "it is a safety or security report"
    if check.startswith(SECURITY_PREFIX):
        return "it is a security check"
    if str(severity or "") == "critical":
        return "it is critical"
    if str(stakes or "") == "high":
        return "its stakes are high"
    if str(device_class or "") in NOT_NEWS_CLASSES or never_covered(
            str(entity_id or ""), check, device_class=device_class,
            protected=_protected(protected)):
        return ("it is about a leak, smoke or gas sensor, a lock, an alarm "
                "or a protected device")
    return ""


# The stricter floor for the first look's new words, `cosmetic` and
# `known` (#790), and it is an ALLOW-list: default-deny. Three reviews in a
# row found a real problem a deny-list let through — a freezer reading, a
# water row no class names, a sensor of unknown kind, then a siren, a
# camera, a sump-pump switch, a row with no entity at all and a sump level
# sensor — and a list of what is dangerous cannot be made complete. So the
# two words may set a row aside only when it is about ONE entity whose
# domain is on this short list of things whose being wrong harms nothing,
# it passes `not_news_floor` (protected, critical, high stakes…), and its
# id or name says nothing of food, water or a leak (a name read only ever
# to KEEP a row shown). Everything else — no entity, a sensor, a switch, a
# lock, a camera, a siren, a climate, a cover, a valve — stays shown. The
# older words (`answered`, `duplicate`, …) keep `not_news_floor` alone.
# Only domains harmless by KIND, never one whose meaning is the name a
# person gave it: an `input_boolean.alarm_armed`, a `script.unlock_door`,
# a `button.siren_test`, a `select.alarm_mode` or an
# `update.front_door_lock_firmware` is whatever its name says, and a name
# is not something a floor can read safely (review of #790). A scene is out
# for the same reason: it can set a lock or an alarm.
HARMLESS_DOMAINS = frozenset({"light", "media_player", "weather", "sun",
                              "zone", "tts"})
# One entity id, exactly: "light.a, lock.b" or "light.a lock.b" is two
# things, and the other one may be anything.
_ONE_ENTITY_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
_FOOD_WORDS = r"freez|fridge|refrigerat|chiller|cooler|food"
_FOOD_WORDS_RE = re.compile(f"(?:{_FOOD_WORDS})", re.I)
_WARY_WORDS_RE = re.compile(
    rf"(?:{_FOOD_WORDS}|water|flood|leak|smoke|moist)", re.I)


def named_for_food(entity_id: str = "", name: str = "") -> bool:
    """Whether a thing is called a freezer or a fridge: the food half of
    `_WARY_WORDS_RE`, for the one rule that has to tell cold storage from
    any other cold place (`checks.safety.food_lines`)."""
    return bool(_FOOD_WORDS_RE.search(f"{entity_id or ''} {name or ''}"))


# What brAIn's own record (`rule_record.resident_stand_down`) never holds
# back, on top of `not_news_floor` (#1320): food, water, heat or security.
# The record is about how brAIn's other reports were answered, and a fridge
# warming was set aside on Wrongs about humidity. Read from the registry's
# kind first (a temperature, moisture or door sensor, a climate, a valve,
# a camera); the name is read only to KEEP a case shown, `strict_floor`'s
# trade, because a fridge's plug carries no class that says food.
RECORD_NEVER_DOMAINS = frozenset({
    "lock", "alarm_control_panel", "camera", "siren", "climate",
    "water_heater", "valve"})
RECORD_NEVER_CLASSES = NOT_NEWS_CLASSES | {
    "temperature", "moisture", "water", "door", "window", "garage_door",
    "opening", "safety"}


def record_floor(entity_id: str = "", *, device_class: str = "",
                 name: str = "") -> str:
    """Why brAIn's own record may NOT hold a case about this entity back,
    or "" when it may (above)."""
    eid = str(entity_id or "")
    if (_domain(eid) in RECORD_NEVER_DOMAINS
            or str(device_class or "") in RECORD_NEVER_CLASSES
            or _WARY_WORDS_RE.search(f"{eid} {name or ''}")):
        return "it is about food, water, heat or security"
    return ""


# What an owner's typed answer (`checks._util.BROKEN_RULE` / `RETIRED_RULE`)
# never sets aside: a device that keeps food, water or a home safe — a
# freezer or fridge probe, a water heater, a leak, smoke or gas sensor, a
# lock (#1656 review). Narrower than `record_floor` on purpose: that floor
# takes every thermometer, and a pipe probe the owner calls broken is
# exactly what the typed answer is for. The checks add a temperature whose
# own measured usual is cold (`House._food_floor`), which a name may not say.
FOOD_FLOOR_CLASSES = frozenset({"moisture", "water", "smoke", "gas",
                                "carbon_monoxide", "co", "safety", "lock",
                                "tamper"})
FOOD_FLOOR_DOMAINS = frozenset({"lock", "alarm_control_panel", "siren",
                                "water_heater", "valve"})


def food_floor(entity_id: str = "", *, device_class: str = "",
               name: str = "") -> str:
    """Why an owner's typed answer may NOT set this entity aside, or ""."""
    eid = str(entity_id or "")
    if (_domain(eid) in FOOD_FLOOR_DOMAINS
            or str(device_class or "") in FOOD_FLOOR_CLASSES
            or _WARY_WORDS_RE.search(f"{eid} {name or ''}")):
        return "it keeps food, water or the home safe"
    return ""


def strict_floor(entity_id: str = "", source: str = "", *,
                 severity: str = "", stakes: str = "",
                 device_class: str = "", name: str = "",
                 protected=None) -> str:
    """Why `cosmetic`/`known` may NOT set this row aside, or "" only when
    it is one entity of a `HARMLESS_DOMAINS` domain that passes
    `not_news_floor` and names no food or water."""
    eid = str(entity_id or "")
    if not _ONE_ENTITY_RE.match(eid) or _domain(eid) not in HARMLESS_DOMAINS:
        return "only a light or a speaker may be set aside so"
    said = not_news_floor(entity_id, source, severity=severity,
                          stakes=stakes, device_class=device_class,
                          protected=protected)
    if said:
        return said
    if _WARY_WORDS_RE.search(f"{eid} {name or ''}"):
        return "it may be about food, water or a leak"
    return ""


# A reason that asks not to be reminded: "don't remind me", "it's on my to
# do list, stop reminding me", "I am aware, don't bring this up again". It is
# not a statement that the report is wrong (a rule would be for ever) and
# not a statement the thing is out of use (that is `temporary`): it is a
# request to be left alone about it for a while.
#
# The words after "stop" are about being TOLD ("stop telling me", "stop
# bringing up wifi dropping out issues", "quit flagging it"); a verb the
# house itself does ("stop raising the blinds") is not one of them.
#
# Two shapes. `_ASKS_QUIET_RE` asks in as many words ("don't remind me",
# "it's on my list", "I'll deal with it"). `_AWARE_RE` only says the
# person knows ("I'm aware", "I know about it"), which is a request to be
# left alone when that is all it says, and a statement when a fault
# follows it ("I'm aware, the pump is leaking", `_FAULT_RE`): the second
# tells brAIn what is wrong, and asks for nothing.
# The branch that is an instruction to stop being told ("don't remind me",
# "stop telling me about this", "no more reminders about it"), apart from
# the ones that only say the person has it in hand ("I'll deal with it",
# "it's on my list") or knows (`_AWARE_RE`). Only this one, with no time
# named, is the pair rule on a house check's row (`stops_telling`, #1479):
# the others stay holds that lift when the report changes, because "I'll
# replace it" is a promise about the device, not a wish never to hear of
# it again.
_STOP_TELLING = (
    r"(?:don'?t|do not|stop|quit|no need to|please don'?t|no more)\s+"
    r"(?:\w+\s+){0,2}?(?:remind(?:ing)?|nag(?:ging)?|bother(?:ing)?|"
    r"bring(?:ing)? (?:\w+\s+){0,3}?up|mention(?:ing)?|"
    r"flag(?:ging)?|tell(?:ing)? me about|"
    r"rais(?:e|ing) (?:this|it|that|these)|ask(?:ing)? me about)")
_STOP_TELLING_RE = re.compile(r"\b" + _STOP_TELLING + r"\b", re.I)
_ASKS_QUIET_RE = re.compile(
    r"\b(?:" + _STOP_TELLING +
    r"|(?:on|in) (?:my|our|the) (?:to[- ]?do|todo|task) list|"
    r"already (?:on|in) (?:my|our) (?:list|plan)|"
    r"i'?ll (?:deal with|handle|take care of|sort) (?:it|this|that)|"
    r"leave (?:it|this|that) (?:with|to) me)\b", re.I)
_AWARE_RE = re.compile(
    r"\b(?:(?:i'?m|i am|we'?re|we are|already)\s+(?:well\s+)?aware|"
    r"i know about (?:it|this|that))\b", re.I)
_FAULT_RE = re.compile(
    r"\b(?:is|are|it'?s|they'?re|was|were|keeps?|has been|have been|"
    r"still)\s+(?:\w+\s+){0,2}?(?:leaking|dripping|broken|faulty|dead|flat|"
    r"stuck|jammed|offline|down|failing|failed|overheating|not working|"
    r"playing up|on the blink|unavailable|disconnected|dropping out|"
    r"cracked|low|weak|empty|wet|tripped)\b"
    r"|\b(?:leaking|dripping|overheating)\b", re.I)
# How long a deferral keeps a card closed when the reason names no period,
# on a row no rule reads again (a Resident case, a Morph suggestion). A
# house check's row is HELD instead (`HOLD_DAYS`): it has a rule that
# re-reads the fact every pass, so the fact changing is what ends it.
DEFERRAL_DAYS = 30
# A hold has no period (#602): this is only the horizon its snooze is
# stamped with, so every reader of `snoozed_until` keeps the card away.
# What ends a hold is the check's report changing
# (`findings_store.refresh_details` / `wake_worse` / `clear_resolved`).
HOLD_DAYS = 3650


# A reason that asks for the thing to be dealt with, or says what is wrong
# with it, is not "leave me alone about it" even when it says "I'm aware"
# or "don't tell me" ("I'm aware, fix it now"; "don't tell me it's
# offline, it's reporting wrong"): it is a request or a correction.
_NOT_A_DEFERRAL_RE = re.compile(
    r"\b(?:please\s+)?(?:fix|repair|sort)\s+(?:it|this|that)\s+"
    r"(?:now|today|asap|please)\b|\bplease\s+(?:fix|repair)\b|"
    r"\bcan you\s+(?:fix|repair|sort)\b|"
    r"\b(?:reporting|reading|showing)\s+(?:it\s+)?wrong\b|"
    r"\bit'?s\s+(?:offline|broken|not working)\b|\bnot working\b", re.I)
# "Stop flagging this, it's a bad sensor": a request to be left alone that
# also says the REPORT is wrong — a bad sensor, a false alarm, a replaced
# device, "it isn't low", "there's no leak" — is the Wrong it always was
# (a correction, or the device finished with), never a hold: a hold would
# keep a wrong report on the books until the wrong sensor changed.
_FALSE_REPORT_RE = re.compile(
    r"\b(?:bad|faulty|dodgy|dud|flaky|wrong|false|incorrect|misreading|"
    r"unreliable)\s+(?:sensor|reading|report|alarm|alert|device|detector|"
    r"value|figure|number|data)\b|\bfalse (?:alarm|positive|reading)s?\b|"
    r"\b(?:sensor|device|reading|report|detector|value|figure|number|"
    r"this|it|that|which)\s+(?:is|was|'s|are|were)\s+(?:wrong|false|bad|"
    r"faulty|not real|incorrect|mistaken|misreading|a mistake|a false "
    r"alarm)\b|"
    r"\b(?:was|has been|got|been|were|'ve been|already)\s+(?:replaced|"
    r"swapped(?: out)?|changed out)\b|"
    r"\b(?:is|it'?s|they'?re|are|was)\s*n[o']t\s+(?:actually |really )?"
    r"(?:low|offline|weak|leaking|open|on|off|dead|flat|stuck|unavailable|"
    r"real|true|right|the case)\b|\bisn'?t\s+(?:actually |really )?"
    r"(?:low|offline|weak|leaking|open|on|off|dead|flat|stuck|unavailable|"
    r"real|true|right|the case)\b|"
    r"\b(?:there'?s|there is|there was|it'?s)\s+no\s+(?:leak|problem|issue|"
    r"fault|such thing)\b|\bnot real\b|\bnever (?:was|has been|happened)\b",
    re.I)


def deferral(note: str) -> bool:
    """Whether a reason asks not to be reminded for a while."""
    text = str(note or "")
    asked = bool(_ASKS_QUIET_RE.search(text)) or (
        bool(_AWARE_RE.search(text)) and not _FAULT_RE.search(text))
    return (asked and not temporary(text) and not gone_for_good(text)
            and not _NOT_A_DEFERRAL_RE.search(text)
            and not _FALSE_REPORT_RE.search(text))


def puts_off(note: str) -> bool:
    """A reason that is a snooze however it was worded: out of use for now,
    or "don't remind me"."""
    return temporary(note) or deferral(note)


# A deferral that names WHEN — a time, a day, a season, an occasion — asked
# for a period, however vague ("until tomorrow", "next week", "till
# spring", "after the holidays", "later"), and a period is what it gets
# (`named_time_days`, else the deferral's month). Only an answer that names
# no time at all is the hold. "Until it changes" and "unless it gets
# worse" name no time: they are the hold in the household's own words.
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday",
             "saturday", "sunday")
# "May" is a verb far more often than a month ("it may be the router"),
# so it counts only after a word that puts a date on it.
_MONTH_RE = re.compile(
    r"\b(?:(?:in|until|till|til|after|before|next|by|from)\s+(may)|("
    + "|".join(m for m in _MONTHS if m != "May") + r"))\b", re.I)
_NAMED_TIME_RE = re.compile(
    r"\b(?:until|till|til|after|next|tomorrow|tonight|later|soon|"
    r"this (?:evening|afternoon|week|weekend|month|year)|"
    r"(?:at|on|over) the weekend|another time|some other time|"
    r"in a (?:bit|while)|holidays?|christmas|easter|new year|"
    r"spring|summer|autumn|fall|winter|"
    + "|".join(_WEEKDAYS) + r")\b", re.I)
_UNTIL_CHANGE_RE = re.compile(
    r"\b(?:until|till|til|unless)\s+(?:it|this|that|something|things|"
    r"the \w+)\s+(?:changes?|moves?|is (?:any )?(?:worse|different)|"
    r"gets? (?:any )?worse|get (?:any )?worse)\b", re.I)
_SEASON_FIRST = {"spring": 3, "summer": 6, "autumn": 9, "fall": 9,
                 "winter": 12}


def names_a_time(note: str) -> bool:
    """Whether a reason names when to be reminded, however vaguely."""
    text = str(note or "")
    if _PERIOD_RE.search(text):
        return True
    stripped = _UNTIL_CHANGE_RE.sub(" ", text)
    return bool(_NAMED_TIME_RE.search(stripped) or _MONTH_RE.search(stripped))


def held_until_changed(note: str) -> bool:
    """A deferral that names no time. "Remind me in 3 weeks", "until
    tomorrow" and "till spring" asked for a period and get one
    (`snooze_days`). On a house check's row about one thing that brAIn may
    quiet, a plain "don't remind me (again)" is the pair rule
    (`server._asks_to_stop`, #1479); the hold is what is left for the
    words that say "until it changes" (`until_it_changes`) and for a row
    no rule can be written on."""
    text = str(note or "")
    return (deferral(text) and not temporary(text)
            and not names_a_time(text))


def stops_telling(note: str) -> bool:
    """A timeless deferral that is an instruction to stop being told about
    it (`_STOP_TELLING_RE`), not "I'm aware", "I'll deal with it" or "it's
    on my list" alone."""
    text = str(note or "")
    return (held_until_changed(text) and not until_it_changes(text)
            and bool(_STOP_TELLING_RE.search(text)))


# "Stop telling me about it now" is from here on and names no time; "for
# now" asks for a while (`temporary`).
_FOR_NOW_RE = re.compile(r"\s+for (?:right )?now\W*$", re.I)
# And the words that do mean for ever. Read only to take away an ending
# brAIn would otherwise give the answer (`advice_expires`).
_FOR_EVER_RE = re.compile(
    r"\b(?:never|ever|always|for good|for ?ever|permanently|"
    r"(?:every|any|each) (?:year|winter|season))\b", re.I)


def stops_advice(note: str) -> bool:
    """`stops_telling` for advice about the house: "for now" said of advice
    that comes with a season is the same answer, not two quiet weeks and
    the next cold night all over again, and so is "never remind me", which
    on any other card is a plain Wrong and no deferral."""
    said = _FOR_NOW_RE.sub("", str(note or ""))
    return stops_telling(re.sub(r"\bnever\b", "don't", said, flags=re.I))


def advice_resume(note: str, season: str, today: dt.date | None = None, *,
                  southern: bool = False) -> dt.date | None:
    """When advice that comes with a season may be given again after "stop
    telling me": the day after ``season`` (the last one it is about) ends,
    or None when the words say for good, or the advice has no season."""
    if not season or _FOR_EVER_RE.search(str(note or "")):
        return None
    return season_resume(season, today or dt.date.today(), southern=southern)


def until_it_changes(note: str) -> bool:
    """Whether a reason names the hold in the household's own words: "until
    it changes", "unless it gets worse"."""
    return bool(_UNTIL_CHANGE_RE.search(str(note or "")))


def named_time_days(note: str, today: dt.date | None = None, *,
                    southern: bool = False) -> int | None:
    """The period a plain named time asks for, in days, or None when the
    reason names none or one with no date ("after the holidays", "later").

    Tomorrow and tonight are a day; a weekday is the next one of those
    (a week when it is today); the weekend is the next Saturday; next
    week, month and year are those; a month name is the first of that
    month, next time it comes; a season is the day it starts (swapped
    south of the equator, `_SOUTH`).
    """
    text = str(note or "").lower()
    today = today or dt.date.today()
    if re.search(r"\b(?:tomorrow|tonight|this (?:evening|afternoon))\b", text):
        return 1
    m = re.search(r"\bnext (week|month|year)\b", text)
    if m:
        return {"week": 7, "month": 30, "year": 365}[m.group(1)]
    if re.search(r"\b(?:this|the|at the|on the|over the) weekend\b", text):
        return (5 - today.weekday()) % 7 or 7
    m = re.search(r"\b(" + "|".join(_WEEKDAYS) + r")\b", text)
    if m:
        return (_WEEKDAYS.index(m.group(1)) - today.weekday()) % 7 or 7
    m = _MONTH_RE.search(text)
    if m:
        month = [x.lower() for x in _MONTHS].index(
            (m.group(1) or m.group(2)).lower()) + 1
        return (_next_first(today, month) - today).days
    m = re.search(r"\b(spring|summer|autumn|fall|winter)\b", text)
    if m:
        season = "autumn" if m.group(1) == "fall" else m.group(1)
        first = _SEASON_FIRST[_SOUTH[season] if southern else season]
        return (_next_first(today, first) - today).days
    return None


def snooze_days(note: str, today: dt.date | None = None, *,
                southern: bool = False) -> int:
    """How long a `puts_off` reason keeps the card closed: the period it
    names, the time it names (`named_time_days`), else the repair's two
    weeks or a deferral's month."""
    if temporary(note) or _PERIOD_RE.search(str(note or "")):
        return temporary_days(note)
    named = named_time_days(note, today, southern=southern)
    return named if named else DEFERRAL_DAYS


def temporary_days(note: str) -> int:
    """The quiet a 'for now' reason asks for: the period it names, clamped
    to `TEMPORARY_MAX_DAYS`, else `TEMPORARY_DAYS`."""
    m = _PERIOD_RE.search(str(note or ""))
    if not m:
        return TEMPORARY_DAYS
    raw = m.group(1).lower()
    count = int(raw) if raw.isdigit() else _PERIOD_NUMBERS.get(raw, 1)
    unit = _PERIOD_UNITS[m.group(2).lower().rstrip("s")]
    return max(1, min(TEMPORARY_MAX_DAYS, count * unit))


def conditional_confirmation(entity_name: str = "", *,
                             rule_written: bool = False,
                             note: str = "") -> str:
    """What a person is told when their reason was a condition."""
    name = entity_name or "it"
    if not rule_written and _WHICH_COUNTS_RE.search(str(note or "")):
        # "Only the ecobee counts" names which thing matters, not when.
        return (f"Got it — brAIn kept that as a fact about {name} and will "
                "read it the next time it looks, rather than going quiet "
                "about all of them.")
    if rule_written:
        return (f"Got it — brAIn won't flag that for {name}, and it will "
                "remember when it is meant to run.")
    return (f"Got it — brAIn will remember when {name} is meant to run, "
            "and will only raise it again if that holds and it still "
            "doesn't.")


def quoted_from(quote: str, note: str) -> bool:
    """Whether ``quote`` is the household's own words: three words or more,
    found in ``note`` with case, spacing and punctuation folded."""
    def fold(text: str) -> str:
        return " ".join(re.sub(r"[^\w\s]", " ", str(text or "").lower())
                        .split())
    q = fold(quote)
    return len(q.split()) >= 3 and q in fold(note)


def plan(reply: dict | None, finding: dict, *, today: dt.date | None = None,
         area_id: str = "", device_class: str = "", protected=(),
         southern: bool = False, note: str = "",
         subject: str = "") -> dict:
    """What a reply may do to this finding's rule. Never raises.

    ``{"scope", "resume", "expires", "until", "reason", "check",
    "entity_id", "area_id", "offer", "clamped"}`` — `offer` is True for a
    scope only a Yes may write, and `clamped` names why a wider scope was
    brought back to the press's own (a safety device, a non-check row, a
    room nobody knows).

    ``subject`` is the entity the answer is about when the row carries no
    `entity_id` of its own (a Resident case's `case_subject`), and
    ``area_id`` the room the row is about, read from its entity or its one
    `area:` item (#1833): a placement is kept on what the FINDING names,
    never on a room or sensor read out of the words.
    """
    today = today or dt.date.today()
    reply = reply if isinstance(reply, dict) else {}
    check_id = check_of(finding)
    entity_id = str(finding.get("entity_id") or "")
    scope = str(reply.get("scope") or "entity_check")
    clamped = ""
    if scope not in SCOPES:
        scope, clamped = "entity_check", "the reply named no scope brAIn knows"
    if scope != "entity_check" and not (check_id and entity_id):
        scope, clamped = "entity_check", "only a rule's report can be widened"
    if scope != "entity_check" and never_covered(
            entity_id, check_id, device_class=device_class,
            protected=protected):
        scope = "entity_check"
        clamped = ("a safety device or a protected one is never covered by "
                   "a wider correction")
    if scope == "check_area" and not area_id:
        scope, clamped = "entity_check", "brAIn does not know which room it is in"
    if scope != "entity_check" and str(finding.get("cause") or ""):
        # A report about one cause (#1664): the answer is about that cause,
        # and another failure of the same thing is still news.
        scope, clamped = "entity_check", "the report was about one cause"
    is_conditional = conditional(note)
    if is_conditional and scope != "entity_check":
        scope = "entity_check"
        clamped = ("a reason that holds only under a condition is never "
                   "widened past this report")
    resume = resume_date(reply, today, southern=southern)
    reason = " ".join(str(reply.get("reason") or "").split())[:MAX_REASON]
    placement = str(reply.get("placement") or "")
    quote = " ".join(str(reply.get("placement_quote") or "").split())
    placed_on = entity_id or str(subject or "")
    target = (area_id or placed_on) if placement == "unheated_room" \
        else placed_on
    if (placement not in PLACEMENTS or not target
            or not quoted_from(quote, note)):
        # A placement stands only on the household's own words, found in
        # what they wrote (#1476): the model may not infer one.
        placement, quote = "", ""
    state = str(reply.get("device_state") or "")
    state_quote = " ".join(str(reply.get("state_quote") or "").split())
    if (state not in DEVICE_STATES or not entity_id
            or not quoted_from(state_quote, note) or temporary(note)
            or is_conditional):
        # The same rule as a placement: the household's own words, found
        # in what they wrote, for good and unconditionally.
        state, state_quote = "", ""
    unit = str(reply.get("reads_unit") or "")
    unit_quote = " ".join(str(reply.get("unit_quote") or "").split())
    if (unit not in READS_UNITS or not (entity_id or subject)
            or not quoted_from(unit_quote, note) or temporary(note)
            or is_conditional):
        # The same rule again: the owner's own words, for good (#2239).
        unit, unit_quote = "", ""
    return {
        "device_state": state,
        "state_quote": state_quote,
        "reads_unit": unit,
        "unit_quote": unit_quote,
        "placement": placement,
        "placement_quote": quote,
        "placement_entity": placed_on if placement else "",
        "scope": scope,
        "resume": resume.isoformat() if resume else "",
        "expires": expires_for(resume),
        "until": until_words(resume),
        "reason": reason,
        "check": check_id,
        "entity_id": entity_id,
        "area_id": area_id if scope == "check_area" else "",
        "offer": scope in WIDE_SCOPES,
        "clamped": clamped,
        "conditional": is_conditional,
    }


# ---------------------------------------------------------------------------
# Writing it
# ---------------------------------------------------------------------------

def _rows_by_id(ids) -> list[dict]:
    wanted = {str(i) for i in ids or () if i}
    if not wanted:
        return []
    return [r for r in facts_store.export_rows() if str(r.get("id")) in wanted]


def apply_plan(the_plan: dict, finding: dict, base_ids, note: str, *,
               finding_key: str, about: str = "") -> dict:
    """Write what the plan may write. Returns ``{"ids", "written", "why"}``.

    Only the press's reach: a lifetime on the rules the press already
    wrote, and the whole-entity rule beside them. A wide scope writes
    nothing here — :func:`offer_row` files the question. A press whose
    own rule is gone (the toast's Undo landed first) writes nothing at
    all, because the person has taken the correction back.
    """
    rows = _rows_by_id(base_ids)
    if not rows:
        return {"ids": [], "written": False,
                "why": "the correction was taken back before it was scoped"}
    ids: list[str] = []
    expires = the_plan.get("expires") or ""
    if expires:
        for row in rows:
            got, _ = facts_store.add(
                str(row.get("text") or note), subject=str(row.get("subject")),
                extra_subjects=[s for s in row.get("subjects") or ()
                                if s != row.get("subject")],
                source=str(row.get("source") or "correction"),
                predicate=str(row.get("predicate") or ""),
                expires=expires, run_id=str(row.get("run_id") or ""),
                about=str(row.get("about") or about),
                finding_key=finding_key, explained=row.get("explained"),
                cause=str(row.get("cause") or ""))
            if got:
                ids.append(got["id"])
    # The reading the press explained bounds the wider rule too: "that's
    # normal for this sensor" said about one reading is not every reading.
    explained = next((r.get("explained") for r in rows
                      if r.get("explained")), None)
    if the_plan.get("scope") == "entity" and the_plan.get("entity_id"):
        got, _ = facts_store.add(
            note.strip()[:MAX_REASON] or the_plan.get("reason")
            or "Not a problem here", subject=the_plan["entity_id"],
            source="correction",
            predicate=facts_store.EXCEPTION_PREFIX + "*",
            expires=expires, confidence=0.95,
            about=about or str(finding.get("text") or ""),
            finding_key=finding_key, explained=explained)
        if got:
            ids.append(got["id"])
    return {"ids": ids, "written": bool(ids), "why": ""}


def _friendly_scope(the_plan: dict, *, entity_name: str, area_name: str,
                    check_title: str) -> str:
    rule = f"“{check_title}”" if check_title else "that"
    scope = the_plan.get("scope")
    if scope == "entity":
        return f"anything about {entity_name or 'it'}"
    if scope == "check_area":
        return f"{rule} for anything in the {area_name or 'room'}"
    if scope == "check":
        return f"{rule} for anything in the house"
    return f"{rule} for {entity_name}" if entity_name else "it"


def confirmation(the_plan: dict, *, entity_name: str = "",
                 area_name: str = "", check_title: str = "") -> str:
    """The one sentence a person is told, built by code and never a model.

    "Got it — brAIn will stop flagging it until October." A wide scope is a
    question rather than a promise, so its sentence asks.
    """
    until = the_plan.get("until") or ""
    if the_plan.get("conditional"):
        return conditional_confirmation(entity_name, rule_written=True)
    what = _friendly_scope(the_plan, entity_name=entity_name,
                           area_name=area_name, check_title=check_title)
    if the_plan.get("offer"):
        return (f"Got it — brAIn will stop flagging it for "
                f"{entity_name or 'this one'}"
                + (f" {until}" if until else "")
                + f". Should brAIn stop flagging {what} too? It's on "
                "Needs you to answer.")
    if the_plan.get("scope") == "entity":
        return (f"Got it — brAIn will stop flagging {what}"
                + (f" {until}." if until else "."))
    if until:
        return f"Got it — brAIn will stop flagging it {until}."
    return "Got it — brAIn won't flag that again."


# ---------------------------------------------------------------------------
# A wide scope is a question
# ---------------------------------------------------------------------------

def _offer_key(text: str) -> str:
    return hashlib.sha256(
        facts_store.normalize(text).encode("utf-8", "replace")).hexdigest()[:16]


def offer_row(the_plan: dict, note: str, *, entity_name: str = "",
              area_name: str = "", check_title: str = "",
              finding_key: str = "", about: str = "",
              now: float | None = None) -> dict | None:
    """The case that asks, and the offer it carries. None when not wide.

    The case goes through `findings_store.add_case` (the caller files it)
    as a `question` with `source` :data:`SOURCE`, so the feed renders Yes
    and No and the settled ledger stops it being asked twice; the offer
    itself — what Yes writes — is kept here, keyed by the case's text,
    because a findings row is not a place to keep a rule half-written.
    """
    if not the_plan.get("offer"):
        return None
    now = time.time() if now is None else float(now)
    check_id = the_plan.get("check") or ""
    until = the_plan.get("until") or ""
    what = _friendly_scope(the_plan, entity_name=entity_name,
                           area_name=area_name, check_title=check_title)
    text = f"Stop flagging {what}?"
    claim = (f"You said {entity_name or 'one of these'} is not a problem; "
             f"should the same go for {what.split(' for ', 1)[-1]}"
             + (f" {until}" if until else "") + "?")
    detail = (f"Your words: “{textclip.clip(note.strip(), MAX_REASON)}”. "
              "brAIn only stood the rule down for the one device you were "
              "looking at; Yes widens it, No leaves it there.")
    hint = (the_plan.get("reason") or
            f"The homeowner says {what.split(' for ', 1)[-1]} is not a "
            f"problem for {check_title or 'that rule'}")
    offer = {
        "key": _offer_key(text),
        "scope": the_plan.get("scope"),
        "check": check_id,
        "area_id": the_plan.get("area_id") or "",
        "expires": the_plan.get("expires") or "",
        "until": until,
        "text": note.strip()[:MAX_REASON] or hint,
        "about": about,
        "finding_key": finding_key,
        "created": int(now),
    }
    _save_offer(offer, now)
    return {
        "text": text,
        "claim": textclip.clip(claim, 240),
        "detail": detail,
        "kind": "question",
        "severity": "info",
        "stakes": "low",
        "source": SOURCE,
        "source_title": SOURCE_TITLE,
        "fixable": False,
        "memory_hint": hint[:240],
        "entity_id": the_plan.get("entity_id") or "",
    }


def condition_offer_row(finding: dict, note: str, *, entity_name: str = "",
                        check_title: str = "", finding_key: str = "",
                        about: str = "", now: float | None = None
                        ) -> dict | None:
    """The question asked when a reason names a condition brAIn cannot read.

    "Only a problem when the heating is on" said about a device with no
    status for brAIn to watch: a plain rule would stand the check down in
    both states, the one the person asked to hear about included, so no
    rule is written and they are asked instead whether to stop flagging it
    for this device at all. Yes writes the press's own rule
    (:func:`accept_offer`, scope ``entity_check``); No leaves the check
    raising it.
    """
    check_id = check_of(finding)
    entity_id = str(finding.get("entity_id") or "")
    if not check_id or not entity_id or check_id in NEVER_CHECKS:
        return None
    now = time.time() if now is None else float(now)
    name = entity_name or "this device"
    rule = f"“{check_title}”" if check_title else "this"
    text = f"Stop flagging {rule} for {name} at all?"
    offer = {
        "key": _offer_key(text), "scope": "entity_check", "check": check_id,
        "entity_id": entity_id, "area_id": "", "expires": "", "until": "",
        "text": note.strip()[:MAX_REASON] or "Not a problem here",
        "about": about, "finding_key": finding_key, "created": int(now),
    }
    _save_offer(offer, now)
    return {
        "text": text,
        "claim": textclip.clip(
            f"You said this is only a problem some of the time, and brAIn "
            f"cannot tell from {name} when that is. Should it stop "
            "flagging it altogether?", 240),
        "detail": (f"Your words: “{textclip.clip(note.strip(), MAX_REASON)}”. "
                   "brAIn kept them as a fact and wrote no rule, so it will "
                   "go on raising this; Yes stops it for this device, No "
                   "keeps it."),
        "kind": "question", "severity": "info", "stakes": "low",
        "source": SOURCE, "source_title": SOURCE_TITLE, "fixable": False,
        "memory_hint": textclip.clip(note.strip(), 240),
        "entity_id": entity_id,
    }


# A reason that is an INSTRUCTION about the device's place in the house:
# "remove it from automations", "take it out of the scenes", "stop caring
# about it". Read only to ASK (`cleanup_offer_row`): it files a question the
# person answers, it never stands anything down and never edits an
# automation. A sentence is not permission (a "broken" read as retired
# once); Yes is the only thing that writes.
_CLEANUP_RE = re.compile(
    r"^\W*(?:(?:please|pls|just)\s+)?(?:"
    r"(?:remove|delete|take|pull|drop)\s+(?:it|them|this|that)\s+"
    r"(?:from|out of)\s+(?:all\s+|the\s+|my\s+|our\s+|any\s+)*"
    r"(?:automations?|scripts?|scenes?|dashboards?)"
    # "(it) should be dropped from automations" (1582).
    r"|(?:(?:it|they|this|that)\s+)?(?:should|can|must|needs? to)\s+be\s+"
    r"(?:removed|dropped|deleted|pulled|taken)\s+(?:from|out of)\s+"
    r"(?:all\s+|the\s+|my\s+|our\s+|any\s+)*"
    r"(?:automations?|scripts?|scenes?|dashboards?)"
    r"|(?:stop|quit)\s+caring\s+about\s+(?:it|them|this|that)"
    r")\W*$", re.I)


def asks_cleanup(note: str) -> bool:
    """Whether a reason IS the instruction to remove the device from the
    automations or to stop caring about it: that sentence, alone or beside
    clauses that only say the device is out of use ("Knob 1 is not in use,
    remove it from automations", #1315). A negation, a question or a
    clause with anything else in it ("don't remove it, it's needed", "we
    stop watching TV at 10") is a reason, not an instruction, and is stored
    as one."""
    text = " ".join(str(note or "").split())
    if not text or "?" in text or conditional(text) or temporary(text):
        return False
    if _CLEANUP_RE.match(text):
        return True
    asked = False
    for clause in _CLAUSE_SPLIT_RE.split(text):
        clause = clause.strip()
        if not clause:
            continue
        if _CLEANUP_RE.match(clause):
            asked = True
        elif not _UNUSED_RE.search(clause):
            return False
    return asked


def _referencing(named, entity_ids, device_ids=()) -> list[str]:
    """The names of the ``(name, config)`` pairs whose config mentions any
    of ``entity_ids`` or ``device_ids`` (exact ids; a device trigger or
    action names the device, not the entity), in order, without repeats."""
    wanted = list(dict.fromkeys(
        str(x) for x in [*(entity_ids or ()), *(device_ids or ())] if x))
    if not wanted:
        return []
    pattern = re.compile(r"(?<![\w.])(?:" + "|".join(
        re.escape(e) for e in wanted) + r")(?![\w])")
    names: list[str] = []
    for name, cfg in named:
        if not isinstance(cfg, dict):
            continue
        if pattern.search(json.dumps(cfg, default=str)):
            name = " ".join(str(name).split())
            if name and name not in names:
                names.append(name)
    return names


def automations_referencing(configs, entity_ids, device_ids=()) -> list[str]:
    """The names of the automations whose config mentions any of
    ``entity_ids`` or ``device_ids``, in file order, without repeats."""
    return _referencing(
        ((cfg.get("alias") or cfg.get("id") or "an automation", cfg)
         for cfg in configs or () if isinstance(cfg, dict)),
        entity_ids, device_ids)


def scripts_referencing(scripts, entity_ids, device_ids=()) -> list[str]:
    """The names of the scripts (``scripts.yaml``'s mapping of key to
    config) that mention any of ``entity_ids`` or ``device_ids``: a device
    set aside is as much in a script's steps as in an automation's
    (#1841)."""
    if not isinstance(scripts, dict):
        return []
    return _referencing(
        ((cfg.get("alias") or key, cfg) for key, cfg in scripts.items()
         if isinstance(cfg, dict)),
        entity_ids, device_ids)


def _quoted(names) -> str:
    """At most eight names in quotes, and how many more."""
    names = list(names)
    shown = ", ".join(f"“{a}”" for a in names[:8])
    more = f" and {len(names) - 8} more" if len(names) > 8 else ""
    return shown + more


def _mentioned_by(automations, scripts) -> str:
    """"These automations mention it: … These scripts mention it: …",
    or "" when nothing does."""
    said = []
    if automations:
        said.append(f"These automations mention it: {_quoted(automations)}.")
    if scripts:
        said.append(f"These scripts mention it: {_quoted(scripts)}.")
    return " ".join(said)


def _what_mentions(automations, scripts) -> str:
    """"those automations", "those scripts" or "those automations and
    scripts"."""
    kinds = [w for w, have in (("automations", automations),
                               ("scripts", scripts)) if have]
    return "those " + " and ".join(kinds)


def cleanup_offer_row(finding: dict, note: str, *, entity_name: str = "",
                      automations=(), finding_key: str = "",
                      about: str = "", now: float | None = None,
                      device_classes=(), protected=(),
                      rule: str = "", scripts=()) -> dict | None:
    """The question asked when a Wrong says to remove the device or stop
    caring about it: it lists the automations that mention the device and
    asks whether to treat it as expected-unused, which stands every check
    down for it (:func:`accept_offer`, scope ``entity``). Yes edits no
    automation: where some mention it, Yes also puts a card on the list to
    take it out of them (:func:`cleanup_edit_row`), whose change is planned
    and shown before anything is applied. None for a rule that is never
    stood down. ``rule`` names the producer when the row is not a check's
    (the overnight check's, whose entity code chose).
    """
    check_id = check_of(finding) or str(rule or "")
    entity_id = str(finding.get("entity_id") or "")
    if not check_id or not entity_id or never_covered(
            entity_id, check_id, device_classes=device_classes,
            protected=protected):
        return None
    now = time.time() if now is None else float(now)
    name = entity_name or "this device"
    text = f"Treat {name} as no longer in use?"
    listed = list(automations)
    in_scripts = list(scripts or ())
    if listed or in_scripts:
        used = _mentioned_by(listed, in_scripts) + " "
        then = ("Yes stops every check raising it and puts a card on your "
                "list to take it out of "
                + _what_mentions(listed, in_scripts) + ": brAIn shows the "
                "change first and makes it only when you approve it. ")
    else:
        used = "No automation or script mentions it. "
        then = "Yes stops every check raising it. "
    offer = {
        # Keyed by the device, not the question: two devices with one name
        # ask the same words (`find_offer` matches the case's entity).
        "key": _offer_key(f"cleanup {entity_id}"), "question": text,
        "scope": "entity", "check": check_id,
        "entity_id": entity_id, "area_id": "", "expires": "", "until": "",
        "text": note.strip()[:MAX_REASON] or "No longer in use",
        "about": about, "finding_key": finding_key, "created": int(now),
        "classes": sorted({str(c) for c in device_classes or () if c}),
        "name": name if entity_name else "",
        "automations": [str(a) for a in listed[:MAX_CLEANUP_AUTOMATIONS]],
        "scripts": [str(a) for a in in_scripts[:MAX_CLEANUP_AUTOMATIONS]],
    }
    _save_offer(offer, now)
    return {
        "text": text,
        "claim": textclip.clip(
            f"You asked brAIn to take {name} out or stop caring about it. "
            + used + "Should brAIn stop raising it from every check?", 240),
        "detail": (f"Your words: “{textclip.clip(note.strip(), MAX_REASON)}”. "
                   + used + then + "No keeps things as they are."),
        "kind": "question", "severity": "info", "stakes": "low",
        "source": SOURCE, "source_title": SOURCE_TITLE, "fixable": False,
        "memory_hint": textclip.clip(note.strip(), 240),
        "entity_id": entity_id,
    }


# The most automations a clean-up offer carries to the card it files.
MAX_CLEANUP_AUTOMATIONS = 20
# Who files the card that takes a device out of the automations, on a Yes
# to the clean-up question. Its own producer: no pass re-reads it, so
# nothing clears it but the person, and it is never an offer.
CLEANUP_SOURCE = "cleanup"
CLEANUP_TITLE = "Clean-up you asked for"


def cleanup_edit_row(offer: dict) -> dict | None:
    """The card a Yes to a clean-up question files when automations or
    scripts mention the device: take it out of them. A finding like any
    other: Fix it asks for the plan (read-only, the changes shown on the
    card), and only Apply on that plan changes an automation or a script,
    through the action gate. None when nothing was listed or the offer
    names no device."""
    entity_id = str((offer or {}).get("entity_id") or "")
    listed = [str(a) for a in (offer or {}).get("automations") or () if a]
    in_scripts = [str(a) for a in (offer or {}).get("scripts") or () if a]
    if not entity_id or not (listed or in_scripts):
        return None
    name = str(offer.get("name") or "") or "this device"
    if len(listed) + len(in_scripts) == 1:
        many = _quoted(listed or in_scripts)
    else:
        many = " and ".join(
            f"{n} {word}{'' if n == 1 else 's'}"
            for n, word in ((len(listed), "automation"),
                            (len(in_scripts), "script")) if n)
    text = f"Take {name} out of {many}"
    targets = " and ".join(
        f"{word} {_quoted(names)}"
        for word, names in (("automations" if len(listed) > 1 else
                             "automation", listed),
                            ("scripts" if len(in_scripts) > 1 else
                             "script", in_scripts)) if names)
    return {
        "text": text,
        "claim": textclip.clip(
            f"You said {name} is no longer in use. "
            + _mentioned_by(listed, in_scripts).replace(
                " mention it: ", " still mention it: "), 240),
        "detail": (f"Your words: “{textclip.clip(str(offer.get('text') or ''), MAX_REASON)}”. "
                   "Fix it shows exactly what brAIn would change in each "
                   "one; nothing changes until you press Apply on that "
                   "plan."),
        "fix": textclip.clip(
            f"Remove {name} ({entity_id}) from {targets}: delete the "
            "triggers, conditions and steps that only use it and keep "
            "the rest of each as it is. Where one does nothing without "
            "it, say so rather than deleting it.", 600),
        "kind": "problem", "severity": "info", "stakes": "low",
        "source": CLEANUP_SOURCE, "source_title": CLEANUP_TITLE,
        "fixable": True, "entity_id": entity_id,
    }


def _load_offers() -> list[dict]:
    try:
        with open(OFFERS_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    rows = data.get("offers") if isinstance(data, dict) else None
    return [r for r in rows or [] if isinstance(r, dict)]


def _write_offers(rows: list[dict]) -> None:
    if not OFFERS_FILE.parent.is_dir():
        return
    atomic_write.write_json(OFFERS_FILE, {"offers": rows[-OFFERS_MAX:]})


def _save_offer(offer: dict, now: float) -> None:
    with _LOCK:
        rows = [r for r in _load_offers()
                if r.get("key") != offer["key"]
                and now - float(r.get("created") or 0) < OFFER_TTL_S]
        rows.append(offer)
        try:
            _write_offers(rows)
        except OSError as exc:
            log.warning("could not keep a correction offer: %s", exc)


def is_offer(finding: dict) -> bool:
    return str(finding.get("source") or "") == SOURCE


def find_offer(case_text: str, now: float | None = None,
               entity_id: str = "") -> dict | None:
    """The live offer a case asked. A widening offer is keyed by its
    question; a clean-up offer by its device (`cleanup_offer_row`), found
    by its question AND the case's entity, so two devices with one name
    never answer for each other."""
    now = time.time() if now is None else float(now)
    key = _offer_key(case_text)
    wanted = facts_store.normalize(case_text)
    rows = [r for r in _load_offers()
            if now - float(r.get("created") or 0) < OFFER_TTL_S]
    for row in rows:
        if row.get("key") == key:
            return dict(row)
    for row in reversed(rows):
        if (row.get("question")
                and facts_store.normalize(row["question"]) == wanted
                and (not entity_id
                     or str(row.get("entity_id") or "") == entity_id)):
            return dict(row)
    return None


def accept_offer(case_text: str, *, protected=(),
                 now: float | None = None, device_classes=(),
                 entity_id: str = "") -> dict:
    """Yes to a wide correction: write the rule it offered.

    ``{"ids", "why"}``. An offer that has lapsed or names a never-covered
    rule writes nothing and says so. The rule carries the ORIGINAL
    report's finding key, so "Let brAIn raise it again" on that report
    takes the wide rule back with the narrow one.
    """
    offer = find_offer(case_text, now, entity_id)
    if offer is None:
        return {"ids": [], "why": "that offer has lapsed — mark the next "
                                  "report Not a problem to ask again"}
    check_id = str(offer.get("check") or "")
    if not check_id or check_id in NEVER_CHECKS:
        return {"ids": [], "why": "that rule is never stood down widely"}
    scope = offer.get("scope")
    if scope == "check_area" and offer.get("area_id"):
        subject = f"area:{offer['area_id']}"
    elif scope == "check":
        subject = f"check:{check_id}"
    elif scope == "entity_check" and offer.get("entity_id"):
        subject = str(offer["entity_id"])
    elif scope == "entity" and offer.get("entity_id"):
        # Expected-unused: every check stands down for it, except what
        # nothing wide may cover (a safety device, a protected id).
        if never_covered(str(offer["entity_id"]), check_id,
                         protected=protected, device_classes=[
                             *(offer.get("classes") or ()),
                             *(device_classes or ())]):
            return {"ids": [], "why": "a safety device is never stood down "
                                      "for every check"}
        got, _ = facts_store.add(
            str(offer.get("text") or "No longer in use"),
            subject=str(offer["entity_id"]), source="correction",
            predicate=facts_store.EXCEPTION_PREFIX + "*",
            expires="", confidence=0.95, about=str(offer.get("about") or ""),
            finding_key=str(offer.get("finding_key") or ""))
        # And the typed answer every reader shares (#1666): the device is
        # retired, so the Resident, the overnight check and the mesh
        # records leave it out too (`known_faulty`).
        retired, _ = facts_store.add(
            str(offer.get("text") or "No longer in use"),
            subject=str(offer["entity_id"]), source="correction",
            predicate=facts_store.EXCEPTION_PREFIX + "retired",
            expires="", confidence=0.95, about=str(offer.get("about") or ""),
            finding_key=str(offer.get("finding_key") or ""))
        ids = [r["id"] for r in (got, retired) if r]
        return ({"ids": ids, "why": "", "offer": offer} if got else
                {"ids": [], "why": "the facts store could not take it"})
    else:
        return {"ids": [], "why": "that offer is not one brAIn can widen"}
    got, _ = facts_store.add(
        str(offer.get("text") or "Not a problem here"), subject=subject,
        source="correction", predicate=facts_store.EXCEPTION_PREFIX + check_id,
        expires=str(offer.get("expires") or ""), confidence=0.95,
        about=str(offer.get("about") or ""),
        finding_key=str(offer.get("finding_key") or ""))
    if not got:
        return {"ids": [], "why": "the facts store could not take it"}
    return {"ids": [got["id"]], "why": ""}


def withdraw(finding_key: str) -> list[str]:
    """Drop every offer made off this report. Returns the case texts.

    The toast's Undo on the press that made them: a question about
    widening a correction the person has taken back is a question about
    nothing.
    """
    key = str(finding_key or "")
    if not key:
        return []
    with _LOCK:
        rows = _load_offers()
        gone = [r for r in rows if r.get("finding_key") == key]
        if not gone:
            return []
        try:
            _write_offers([r for r in rows if r.get("finding_key") != key])
        except OSError as exc:
            log.warning("could not withdraw a correction offer: %s", exc)
    return [str(r.get("key")) for r in gone]


def offer_key_for(case_text: str) -> str:
    return _offer_key(case_text)


# ---------------------------------------------------------------------------
# What the checks read
# ---------------------------------------------------------------------------

def _resume_of(expires: str) -> str:
    if not expires:
        return ""
    try:
        return (dt.date.fromisoformat(expires)
                + dt.timedelta(days=1)).isoformat()
    except ValueError:
        return ""


def never_table(protected=None) -> dict:
    """The floors `House._never_covered` reads, as `scope_map` carries them
    under `never`: for a reader that builds a `House` with no snapshot
    (the nightly heat model) and must hold the same floors."""
    return {"checks": sorted(NEVER_CHECKS), "domains": sorted(NEVER_DOMAINS),
            "classes": sorted(NEVER_CLASSES),
            "protected": list(_protected(protected))}


def scope_map(now: float | None = None, *, protected=None) -> dict:
    """Every live correction, by scope, for `House.should_report`.

    ``{"entity": {eid: {check|*: rule}}, "area": {area_id: {check: rule}},
    "check": {check: rule}, "never": {checks, domains, classes,
    protected}}`` where a rule is ``{"text", "until", "id"}``. The entity
    table holds exactly what `facts_store.exception_map` holds (same rows,
    same expiry), so a snapshot built with this answers every legacy rule
    the way it always did. Raises on an unreadable store — the collector
    leaves the key out then, and `House` falls back to `snap["facts"]`.
    """
    now = time.time() if now is None else float(now)
    table = {"entity": {}, "area": {}, "check": {},
             "never": never_table(protected)}
    for row in facts_store.export_rows():
        predicate = str(row.get("predicate") or "")
        if not predicate.startswith(facts_store.EXCEPTION_PREFIX):
            continue
        if facts_store._expired(row, now):  # noqa: SLF001 — the store's own rule
            continue
        check_id = predicate[len(facts_store.EXCEPTION_PREFIX):].strip()
        if not check_id:
            continue
        rule = {"text": str(row.get("text") or "")[:MAX_REASON],
                "until": _resume_of(str(row.get("expires") or "")),
                "id": str(row.get("id") or "")}
        explained = row.get("explained")
        if isinstance(explained, list) and len(explained) == 2:
            rule["explained"] = explained
        cause = str(row.get("cause") or "")
        if cause:
            # About one cause (#1664): `House._for_cause`.
            rule["causes"] = [cause]
        subjects = row.get("subjects")
        if not isinstance(subjects, list) or not subjects:
            subjects = [row.get("subject") or ""]
        for subject in subjects:
            subject = str(subject or "")
            kind = facts_store.subject_kind(subject)
            if kind == "entity" and subject != "house":
                held = table["entity"].setdefault(subject, {})
                prior = held.get(check_id)
                if isinstance(prior, dict) and ("causes" in prior
                                                or "causes" in rule):
                    # Two rules on one pair: about the causes each named,
                    # and about every cause once either named none.
                    both = (prior.get("causes"), rule.get("causes"))
                    merged = {**prior, **rule}
                    if None in both:
                        merged.pop("causes", None)
                    else:
                        merged["causes"] = sorted({*both[0], *both[1]})
                    held[check_id] = merged
                else:
                    held[check_id] = rule
            elif kind == "area" and check_id != "*":
                area = subject.split(":", 1)[1]
                table["area"].setdefault(area, {})[check_id] = rule
            elif kind == "check" and check_id != "*" \
                    and subject.split(":", 1)[1] == check_id:
                table["check"][check_id] = rule
    return table


def summary(now: float | None = None) -> dict:
    """What `/api/diagnostics` carries: how many of each scope are live."""
    try:
        table = scope_map(now)
    except Exception as exc:  # noqa: BLE001 — diagnostics never fail
        return {"readable": False, "error": str(exc)[:200]}
    return {"readable": True,
            "entity": sum(len(v) for v in table["entity"].values()),
            "area": sum(len(v) for v in table["area"].values()),
            "check": len(table["check"]),
            "offers": len(_load_offers())}


__all__ = [
    "conditional", "conditional_confirmation","LIFETIMES", "NEVER_CHECKS", "NEVER_CLASSES", "NEVER_DOMAINS",
           "SCHEMA", "SCOPES", "SEASONS", "SOURCE", "SYSTEM", "WIDE_SCOPES",
           "accept_offer", "apply_plan", "check_of", "condition_offer_row",
           "confirmation", "DEFERRAL_DAYS", "HOLD_DAYS", "held_until_changed",
           "named_time_days", "names_a_time",
           "expires_for", "find_offer", "house_southern", "is_offer",
           "never_covered", "offer_key_for", "offer_row", "plan", "prompt",
           "resume_date", "scope_map", "season_resume", "summary",
           "until_words", "withdraw"]
