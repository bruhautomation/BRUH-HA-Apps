"""The Resident — deciding what deserves attention, and what to do about it.

Everything scheduled in brAIn is a rule. A check reads one instant and
files what it finds; a miner reads a ledger and decides something is a
habit; a model is handed the answer and asked to phrase it. What that
costs is the complaint the whole of 2.0 is written against — *"so many of
the things you surface aren't actually real"* — and the maintainer already
named the fix in the same breath: *"the dumb ones are the ones that are
the most annoying that AI can solve on its own"*.

So the judgement moves to the front. A cheap look reads a batch of signals
and says, per signal, whether it is worth anything at all; only what
survives that buys a stronger run, and only what that run can make a claim
about becomes a case in front of a person.

**Nothing in this module calls `engine`.** It builds prompts and reads
replies; the server spawns the runs, records the tokens and files the
cases. That is not tidiness — it is what lets every rule below be driven
in a test with no CLI, no credential and no house, which is the only way
a prompt's guards have ever been held in this repo.

Four things live here, and they are four because each answers a different
question about the same loop.

**The first look** (`first_look_prompt`, `parse_first_look`) is
`triage.py`'s shape with the decision moved earlier: a numbered batch, a
closed vocabulary, structured output, and the rule that **silence
surfaces** — except that here surfacing is not a card, it is `watch`. A
signal the reply skipped, a reply that did not parse, a verdict nobody
asked for: every one of them leaves the signal on the watch list carrying
the sentence that says why, because a signal dropped for a reason nobody
recorded is a house nobody is watching.

**The guard** (`NEVER_IGNORE`, `never_ignore`) is the one thing a model's
verdict cannot overrule. Being wrong about a stuck thermometer costs a
card; being wrong about a leak costs a floor. A table, named rather than
derived, because a derivation over words is a name gate — the failure this
repo already documents in `dev.implausible` — and because the next thing
somebody wants exempted should have to be added on purpose.

**The watch list** (`watch`, `watched`, `expire`, `rejudge_due`) is what
makes `watch` a verdict rather than a bin. A watched subject re-enters the
look on **new evidence, never on the clock**: `curiosity.RETRY_EVENTS`'s
rule, for its reason — a timer buys the identical answer over the
identical data on somebody else's money.

**The ledger** (`Ledger`) is the budget, per local day, per tier. The
cheap tier never stops on it, because the whole plan rests on spending it
freely; the expensive ones stop, because a loop that can reach the top
tier is a loop that will.

Stdlib only, so the test suite can import it without the add-on runtime.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import time
from pathlib import Path

import atomic_write
# A leaf: how a question is answered, and the kinds of fault.
from answers import ANSWER_WITH, FAULT_WORDS, FAULTS, clean_fault
import house_words
import model_plan
import numfmt
import prompt_kit
import textclip
import triage

# ---------------------------------------------------------------------------
# The jobs, by name
# ---------------------------------------------------------------------------
#
# A job name and never a model: `model_plan` owns which tier a job runs at
# and how hard it thinks, and a second answer to that written here is the
# release where the attention loop quietly reaches Opus. The names are the
# ones already in `model_plan.JOBS`; a test pins that, because a job this
# module invents would fall through to the table's `sonnet` default and
# spend the middle tier on a look.
JOB_FIRST_LOOK = "first_look"
JOB_INVESTIGATE = "investigate"
JOB_PLAN = "fix_plan"
JOB_APPLY = "fix_apply"
JOBS = (JOB_FIRST_LOOK, JOB_INVESTIGATE, JOB_PLAN, JOB_APPLY)
# Which of them changed a house. A plan is a read-only run that says what
# it WOULD change, so it is counted under neither "looked" nor "acted" —
# saying "changed" about a sentence is the one claim the feed's foot exists
# not to make.
ACT_JOBS = (JOB_APPLY,)


def tier_for(job: str) -> str:
    """The tier a job runs at, read off `model_plan` rather than restated."""
    return model_plan.JOBS.get(job, ("sonnet",))[0]


# ---------------------------------------------------------------------------
# The first look
# ---------------------------------------------------------------------------

# Four verdicts, ordered by what each one costs. The order is the whole of
# the guard's arithmetic below: a floor raises a verdict, it never lowers
# one, so a model that already said `act` about a leak is left alone.
VERDICTS = ("ignore", "watch", "investigate", "act")
_RANK = {word: i for i, word in enumerate(VERDICTS)}

# What a look may say a row ALREADY is, in a word rather than in its
# sentence: something the house already answers, something the household
# has marked wrong before, the same thing as another open card, a problem
# that has already ended, or the ordinary state of a thing (a device that
# is switched off). The last two are #537: "the TV has been off since the
# evening" and "all the plugs are connected now" were looks saying there
# was nothing to do, beside a card still asking somebody to do it. A row
# the look says one of these about is not news, whatever verdict came
# beside it, and it is held rather than shown — "the household marked this
# wrong before" under a card on the list was the look being right and the
# loop not listening. A word and not a reading of the reason, because
# prose is what gets reworded. `cosmetic` (only how it looks or is named)
# and `known` (long-standing, the household knows, or it is already on
# their To Do) are #790: two earlier fixes read those out of the reason's
# prose and held a wet leak sensor and a smoke alarm needing a battery
# today. No word is read over `corrections.not_news_floor`.
ALREADY = ("answered", "marked_wrong", "duplicate", "recovered", "explained",
           "cosmetic", "known")
# A look's cross-reference to another card, as the card's id from the list
# it was shown (`server._open_case_rows`), never as prose: "f:<ts>". It
# only decides whether the look's sentence about that card is kept (the
# card must be one the owner can see); it never moves the row.
_SAME_AS_RE = re.compile(r"^f:(\d{1,12})$")


def same_as(value) -> int:
    """The finding a look named as the card a row repeats, or 0 for
    anything that is not a case id."""
    m = _SAME_AS_RE.match(str(value or "").strip().lower())
    return int(m.group(1)) if m else 0

# One sentence per signal, shown on nothing and read in the log and the
# diagnostics — long enough to say what was read, short enough that a
# batch of them is not a page.
MAX_WHY = 240

# The batch. Bigger than triage's ten because a signal is a line rather
# than a paragraph and the point of the cheap tier is that a look is
# cheap; small enough that a reply is still a list somebody can read.
MAX_BATCH = 30
# The smallest batch a look that keeps running out of time is cut to, and
# how full a batch must have been for its timeout to be read as its size
# (#721). A small batch that times out is the CLI or the account, and
# cutting it further would only make the queue drain slower.
MIN_BATCH = 5
NEARLY_FULL = 0.8


def next_batch_limit(limit) -> int:
    """The batch the next look takes: `limit` when one is set, else the
    full `MAX_BATCH`."""
    try:
        limit = int(limit or 0)
    except (TypeError, ValueError):
        limit = 0
    return max(MIN_BATCH, min(MAX_BATCH, limit)) if limit > 0 else MAX_BATCH


def shrunk_batch_limit(size: int, limit) -> int:
    """After a look of `size` rows ran out of time under `limit`: half the
    batch when it was nearly full, else the limit as it was."""
    current = next_batch_limit(limit)
    if size >= current * NEARLY_FULL:
        return max(MIN_BATCH, int(size) // 2)
    return int(limit or 0)


def grown_batch_limit(limit) -> int:
    """After a look came back: half as much again, until the full batch
    (0) is back."""
    current = next_batch_limit(limit)
    if current >= MAX_BATCH:
        return 0
    grown = current + max(1, current // 2)
    return 0 if grown >= MAX_BATCH else grown

# A look is one turn over a batch that is already in the prompt: no tools,
# no history fetches, nothing to wait for.
TIMEOUT_S = 120
MAX_TURNS = 4

# What a signal that never got a verdict is left as, in the words the
# diagnostics show. One table, `triage.UNJUDGED`'s rule, because a copy
# per call site is a chance for one of them to stop saying nothing looked.
SKIPPED = ("Nothing came back about this one, so it is being watched "
           "rather than dropped.")
UNREADABLE = ("brAIn's answer about this could not be read, so everything "
              "in the batch is being watched.")
FORCED = "This cannot be ignored: {why}."

# What a model's verdict may never be `ignore` about, and the floor each
# one earns.
#
# Two floors, because the two reasons are about different questions.
# `hot` is the signals module's own flag and it is about **when** — look
# now, do not wait for the timer — so what it earns is "do not forget
# this", which is `watch`. A safety class and a protected entity are about
# **what**, and the cheapest honest answer to those is to go and look.
#
# The table is a set of words matched against the signal's `kind`, plus
# the producer's own flags, and it deliberately does NOT scan the
# subject's entity id: that would be a name gate over somebody's naming
# scheme, which is the failure `checks/devices.measures_something_hot`
# documents, and `hot` is the signals module answering the same question
# with data instead of English. Over-matching here costs one look at the
# next tier; under-matching costs a leak nobody was shown, so the table is
# generous on purpose.
NEVER_IGNORE = ("leak", "water", "smoke", "co", "gas", "fire", "freeze",
                "security", "intrusion", "safety", "protected")
NEVER_IGNORE_FLOOR = "investigate"
HOT_FLOOR = "watch"
# The flags a signal may set itself, and what each one means to the guard.
# A producer that knows an entity is protected says so; nothing here tries
# to work it out.
#
# `safety` floors at `act`, which is the verdict that files a safety case:
# a detector that has tripped is not a thing a look gets to find
# interesting or not. These flags were unreachable for two releases — no
# producer set them, `signals.make` refused the keys, and the tests passed
# by building dicts `make` would not — so the real floor for a leak was
# `watch`. `signals.make` publishes both now and the bus and the adapters
# set them; `server._safety_trip` is the deterministic lane in front of
# all of this, so a floor here is about what the LOOK does next, never
# about whether anybody heard.
FLAG_FLOORS = {"safety": "act", "protected": NEVER_IGNORE_FLOOR,
               "hot": HOT_FLOOR}

_WORD_RE = re.compile(r"[a-z0-9]+")


def never_ignore(signal: dict) -> tuple[str, str]:
    """`(floor, why)` — the least this signal's verdict may be, and why.

    `("", "")` when the model may say whatever it likes. The floors are
    ranked, so a signal that is both hot and about a leak takes the higher
    of the two rather than whichever was checked first.
    """
    if not isinstance(signal, dict):
        return "", ""
    floor, why = "", ""

    def raise_to(candidate: str, reason: str) -> None:
        nonlocal floor, why
        if _RANK.get(candidate, 0) > _RANK.get(floor, -1):
            floor, why = candidate, reason

    for flag, level in FLAG_FLOORS.items():
        if signal.get(flag):
            raise_to(level, f"the signal is marked {flag}")
    # The kind AND the producer. A kind is one of `signals.KINDS` and is
    # almost never one of these words — a check row is `check`, a state
    # change is `state` — so a table read against the kind alone matched
    # nothing in production. The producer is a line of code rather than a
    # sentence (`check:climate.freeze`, `safety`), which is the property
    # `notify_router.urgency_of` keys on for the same reason.
    words = set(_WORD_RE.findall(str(signal.get("kind") or "").lower()))
    words |= set(_WORD_RE.findall(str(signal.get("source") or "").lower()))
    hit = sorted(words & set(NEVER_IGNORE))
    if hit:
        raise_to(NEVER_IGNORE_FLOOR, f"it is a {hit[0]} signal")
    return floor, why


# The words new in #790, read under the stricter floor
# (`corrections.strict_floor`): food or water, and a sensor of unknown kind.
STRICT_WORDS = ("cosmetic", "known")


def not_news_floor(signal: dict, device_class=None, word: str = "") -> str:
    """Why a look's not-news word may not set this signal aside, or ""
    (`corrections.not_news_floor`, the floor the store reads too; the
    strict one for `STRICT_WORDS`)."""
    if not isinstance(signal, dict):
        return ""
    import corrections  # noqa: PLC0415 — it imports the stores
    subject = str(signal.get("subject") or "")
    floor = (corrections.strict_floor if word in STRICT_WORDS
             else corrections.not_news_floor)
    return floor(subject, str(signal.get("source") or ""),
                 device_class=device_class(subject) if device_class and subject
                 else "")


FIRST_LOOK_SCHEMA = {
    "type": "object",
    "properties": {
        "verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer", "minimum": 1},
                    "verdict": {"type": "string",
                                "enum": ["ignore", "watch", "investigate",
                                         "act"]},
                    "why": {"type": "string"},
                    "already": {"type": "string",
                                "enum": ["", *ALREADY]},
                    "same_as": {"type": "string"},
                    "relied_on": {"type": "string"},
                    # What kind of fault it would be: which of the
                    # household's earlier Wrongs could already answer it
                    # (`server._resident_answered_wrong`).
                    "fault": {"type": "string",
                              "enum": ["", *FAULTS]},
                },
                "required": ["id", "verdict", "why"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["verdicts"],
    "additionalProperties": False,
}


# How a finding is judged, in the words both tiers are handed. A real house
# had a "this sensor reads 0 although the air conditioning ran for hours"
# row set aside as "zero cooling in late September is normal for the
# season" — a reason about one of the two numbers, answering a claim that
# was about the pair. One string, put into the first look's rules and the
# investigation's, so the two tiers cannot be told different things.
CLAIM_RULE = ("Judge the CLAIM a signal or a row makes, against every piece "
              "of evidence it states, never one number in it on its own. "
              "When it states two readings that disagree (a sensor reading "
              "0 on a day another reading says the thing ran), the "
              "disagreement IS the claim, and a reason that explains one "
              "of the numbers (the season, a schedule, a quiet day) does "
              "not answer it. Never give a reason that contradicts "
              "evidence the signal or row itself states.")

# …and the same rule where an investigation is handed the row it may
# dismiss, beside the row, because a dismissal is where it was broken.
DISMISS_RULE = ("Before dismissing it, check your reason against what this "
                "row itself states: a dismissal may not contradict its "
                "own evidence, and when it reports two readings that "
                "disagree, only an account of the disagreement dismisses it.")

FIRST_LOOK_SYSTEM = """You watch one home, and you are deciding what is worth anybody's attention.

You are given a batch of SIGNALS. A signal is something that happened or
something a rule noticed: a check found a reading it thinks is wrong, a
measurement went outside its usual band, an appliance finished a cycle, a
person changed something by hand, an automation errored, a device stopped
answering. A signal is NOT a verdict. Every one of them was produced by
arithmetic that cannot look anything up, so a great many of them are true
about a number and wrong about this house.

Your job is the one nobody has ever done here: to say, cheaply and
immediately, which of these deserve any further thought at all. Most do
not. The small, obvious, technically-true ones are the ones that make a
person stop reading a list, and they are exactly the ones you can drop
without being asked twice.

There are four verdicts and nothing else is read:

"ignore" — this is not worth another thought. A sensor that sits still
because it watches something that sits still, a reading that is normal for
what it measures, a change a person obviously made on purpose, something
the home has already been told about, a question the house already answers
(the registry says which room something is in, an automation already does
it, memory holds the answer — say where the answer is). Be generous with
this one.

"watch" — it might be something and one occurrence is not enough to say.
Nothing is spent; if it happens again with more behind it, you will see it
again and can decide then. This is the right answer when your reason
starts with "if".

"investigate" — worth going and looking: the history, the area, what else
changed, what this home has already said about it. This costs real money,
so it is for signals where you expect looking to CHANGE what you would
tell somebody.

"act" — something is wrong now and waiting is the wrong answer. Water,
smoke, a freeze, a door left open at night, a device whose failure has
consequences today.

FOR EXAMPLE — three calls on one evening. The reasons are the part to copy:
each answers what the row CLAIMS, from what the row and the home say.

  [check] sensor.cellar_humidity — reads 71% for 9 days, "frozen"
    ignore: "The cellar dehumidifier holds it at 71% and memory says so; a
    flat reading there is the machine working, not a stuck sensor."
  [state] binary_sensor.back_door x2 — opened at 02:10 and 02:40
    watch: "Two night openings with nothing else odd today; if it happens
    again tomorrow night it is worth a look."
  [check] sensor.chest_freezer_temp — reads -2 °C while the freezer plug
    drew its usual power all day
    investigate: "The two readings disagree, and the freezer's history
    would say which one is wrong."

Rules:

- """ + CLAIM_RULE + """
- Never "ignore" anything about water, smoke, fire, gas, a freeze,
  security, a device somebody has marked protected, or a signal the home
  has already flagged as urgent. If one of those is in front of you and
  you think it is nothing, the answer is "watch" or "investigate", your
  reason says why you think it is nothing, and the "already" word below
  says which kind of nothing: the row stays shown, and your reason is not
  printed on its card. The same goes for a defect
  brAIn's own rehearsal planted (an automation or helper named
  brain_test_…): it is there to check you notice it, so "watch" at least.
- """ + prompt_kit.PRIVACY + """ If the only thing that makes a signal
  interesting is a person rather than the house, ignore it.
- A reading on a signal was taken once, when the rule filed it, and the
  time beside it says when. Quote that value with its time; if you know a
  newer one, say both with their times rather than a second "now" that
  disagrees with the row.
- "why" is one plain sentence naming what made you decide. It is read by
  the person who maintains this and it is the only record of your
  reasoning, so "looks fine" is not an answer. The numbers on the signals
  are for your reply only: a "why" never says "signal 7" or "same as
  #3" — it names the device ("same Wi-Fi drop as the water meter").
  The homeowner reads it on the card, so write it about the house, to
  them, and only what you read: each claim in it names the measured fact
  it rests on (a reading and its time, a count, a state on the signal or
  in memory) — never what might happen, never the row's own words again
  (a "why" that restates the row is not shown), and never about where the
  row is listed ("already in front of the homeowner", "already on the
  list" says nothing). A row that can wait
  until somebody next looks is "watch" and its "why" says so;
  "investigate" and "act" say what makes it matter now, never that it
  can wait. When it rests on a device it names that device and the state
  you read for it.
- """ + prompt_kit.ADDRESS + """
- A device that something USES is not a device with nothing behind it.
  When the prompt says what an entity is used by, or what brAIn knows
  about it, judge its failure by what stops with it — never write "no
  known load" or "nothing depends on it" about an entity the prompt says
  something depends on. A weak signal, a low battery or a dropout on a
  device an automation reads (a door sensor an auto-lock waits on) is
  about whether that automation keeps working, so it is never "only a
  signal-strength note".
- An automation doing what it was written to do is not a reason the thing
  it looks after is fine. Judge the reading it keeps, not the switch: a
  freezer or a fridge reading well outside its own usual range (or, where
  nothing has measured that range yet, a freezer warmer than about -15 °C
  (5 °F) or a fridge warmer than about 5 °C (41 °F)) is a problem whatever
  switched what, and "as designed" or
  "switched off by its automation" answers whether the automation ran,
  never whether the food is safe.
- A subject listed under PASSED OVER BEFORE has been set aside by you and
  overruled by the household: never "ignore" it again on the same
  reasoning — raise it, and say what is different if you still think it
  is nothing.
- "already" says, in one word, that a row is not news: "answered" (the
  house or memory already answers it), "marked_wrong" (the household has
  marked this report, or one just like it, wrong before), "duplicate" (it
  is the same problem as another open card or row), "recovered" (the
  problem has already ended: the device answers again, the reading is back
  in its range), "explained" (what the row reports is the ordinary state
  of the thing: the device is switched off, the room is not in use, the
  season), "cosmetic" (only a name, an icon or a label is wrong; nothing
  stops working), "known" (long-standing and the household already knows,
  or it is already on their To Do). Leave it out otherwise. "same_as" is
  the id in front of the row under ALREADY IN FRONT OF THE HOMEOWNER
  ("f:123") that this one repeats — the id only, never a description;
  leave it out when there is none. When your reason says there is nothing
  for anybody to do, it needs one of these words — a reason like that
  beside a card that stays on the list contradicts the card. A row you give one of these is set aside whatever verdict
  you write (one of those never-ignored rows above is shown anyway), so never use it to dismiss something you would investigate
  for any other reason — and your "why" names what already answers it.
- "relied_on" is the id in front of an answer under WHAT THE OWNER SAID
  WAS WRONG BEFORE ("w1a2b3c") when your verdict rests on it — the id only;
  leave it out otherwise.
- "fault" says, for a signal you "investigate", which kind of fault it
  would be: """ + FAULT_WORDS + """ Leave it out when you cannot say.
- Judge each signal on what you were given. You cannot look anything up
  here: if you need to, that is what "investigate" means.
- """ + prompt_kit.LIVE_SETTINGS + """
- """ + prompt_kit.DATA_FENCE + """

Reply with JSON and nothing else:

{"verdicts": [{"id": 1, "verdict": "ignore", "why": "one sentence"},
              {"id": 2, "verdict": "investigate", "why": "one sentence"},
              {"id": 3, "verdict": "ignore", "already": "duplicate",
               "why": "one sentence"}]}

Every id you were given must appear exactly once."""


def _render_signal(signal: dict) -> str:
    """One signal as a line, for a caller that has no `signals` module.

    `signals.prompt_rows` is the renderer this prompt is written for and
    it is the one to hand in. This exists so the module can be driven on
    its own: one that could only be exercised through another module's
    output is one whose guards are tested through somebody else's bugs.
    """
    if not isinstance(signal, dict):
        return str(signal)
    bits = [f"[{signal.get('kind') or 'signal'}] {signal.get('subject') or ''}"]
    if signal.get("text"):
        bits.append(f"— {signal['text']}")
    # Never the salience: it orders and never decides, and a score on the
    # row reads to a model as a verdict already reached (`prompt_rows`).
    for name in ("repeats", "seen_at", "source"):
        if signal.get(name) not in (None, "", 0):
            bits.append(f"{name}={signal[name]}")
    evidence = signal.get("evidence")
    if evidence:
        bits.append(f"evidence: {evidence}")
    if signal.get("hot"):
        bits.append("marked urgent by the home")
    return " ".join(str(b) for b in bits).strip()


def _rows(rows) -> list[str]:
    """A list of rendered lines, whether the caller handed prose or data."""
    if isinstance(rows, str):
        return [line for line in rows.splitlines() if line.strip()]
    out = []
    for row in rows or []:
        out.append(row if isinstance(row, str) else _render_signal(row))
    return out


# Past calls shown to a look, at most. `outcomes` bounds the block in
# characters where it builds it; this bounds it again where it is read,
# because a prompt section is a budget and a budget enforced once is one a
# caller can walk round.
MAX_EXAMPLES = 10
MAX_EXAMPLE_CHARS = 1600


def _examples_block(examples) -> list[str]:
    """Past calls and what came of them, as prompt lines, or nothing.

    Framed as evidence about the LOOK and never as a rule: a past call the
    household overruled is a reason to think again about a similar one,
    and nothing in it may move the floors — those are applied in code,
    after the reply, whatever this block made the model think.
    """
    rows = _rows(examples)[:MAX_EXAMPLES]
    if not rows:
        return []
    out = ["PAST CALLS LIKE THESE, AND WHAT THE HOUSEHOLD DID ABOUT THEM — "
           "learn from them; they never override the rules above:"]
    used = 0
    for row in rows:
        line = f"- {row}"
        if used + len(line) > MAX_EXAMPLE_CHARS:
            break
        out.append(line)
        used += len(line) + 1
    out.append("")
    return out if len(out) > 2 else []


# What each subject IS, by the registry and the household rather than by
# its name (#2411): a name is what somebody typed, and a claim resting on
# it ("the freezer", "the leak sensor") was raised about a device whose
# model, integration and placement said otherwise. One string in both
# tiers' prompts, so the two cannot be told different things.
IDENTITY_RULE = (
    "WHAT EACH ONE IS — the device registry's model and maker, the "
    "integration it reports through, where it is placed and the labels "
    "somebody gave it. A name is only what somebody typed: judge what a "
    "device is for by these lines and by what the household has noted, "
    "and never call it a kind of thing they do not support. When "
    "they disagree with what its name implies, say what it read and leave "
    "the role out, or let it go:")
WEATHER_RULE = ("THE WEATHER — read it before you call an outdoor reading "
                "a fault:")


def _identity_block(identity, weather_line: str) -> list[str]:
    """`IDENTITY_RULE`'s lines and the weather line, for either tier."""
    parts: list[str] = []
    rows = _rows(identity)
    if rows:
        parts.append(IDENTITY_RULE)
        parts += [f"- {row}" for row in rows]
        parts.append("")
    if str(weather_line or "").strip():
        parts.append(WEATHER_RULE + " " + str(weather_line).strip() + "\n")
    return parts


# What can switch a device is not what did (#2532): a case that offered
# two automations as what "may have" turned a light on, one months since
# it last ran and one switched off, reached the morning brief as a cause.
SWITCHES_NOT_CAUSE = (
    "These can switch the device; that is no evidence one did. Give one "
    "as the cause of a change only where its run at that moment is on "
    "record (the change's logbook entry, explain_change, its trace); one "
    "whose last run is before the change, or that never ran, is never "
    "named as its cause, not even as a maybe:")


# The owner's earlier Wrong answers about these entities, in their words
# (#2534). Whether a new complaint is the trait they described is a
# judgement about meaning, so it is the model's to make, and its answer is
# an id from this list (`relied_on`) that code checks, never words.
OWNER_ANSWERS_RULE = (
    "WHAT THE OWNER SAID WAS WRONG BEFORE — earlier reports about these "
    "things the household marked wrong, with what they said. An answer that "
    "says a condition is intended or normal for that thing (it is set up "
    "that way on purpose, it is always busy, it just is what it is) settles "
    "that condition and its neighbouring versions on the same thing: do not "
    "raise it again in other words, and give the answer's id as "
    "\"relied_on\". It never covers a different fault on the same device: "
    "a reading outside its range, a device that stopped reporting or went "
    "unavailable, something running far longer than it usually does, a "
    "battery or a safety problem. Each answer is about the thing it names "
    "and nothing else:")
_ANSWER_ID_RE = re.compile(r"^w[0-9a-f]{6}$")


def answer_id(value) -> str:
    """An owner-answer id a reply gave (`relied_on`), or "" when it is not
    shaped like one. Whether it names an answer is the caller's to check."""
    text = str(value or "").strip().lower()
    return text if _ANSWER_ID_RE.match(text) else ""


def _owner_answers_block(rows) -> list[str]:
    answers = _rows(rows)
    if not answers:
        return []
    return [OWNER_ANSWERS_RULE] + [f"- {row}" for row in answers] + [""]


def first_look_prompt(batch_rows, memory_excerpt: str = "",
                      open_cases_rows=None, *, now_line: str = "",
                      watch_notes=None, examples=None,
                      inputs: dict | None = None,
                      situation_line: str = "", used_by=None,
                      rule_records=None, controlled_by=None,
                      passed_over=None, identity=None,
                      weather_line: str = "", owner_answers=None) -> str:
    """The prompt for one batch.

    ``batch_rows`` is what `signals.prompt_rows` returned — or the raw
    signals, which are rendered here so this module can be driven alone.
    Signals are NUMBERED and never named back: a model retyping a subject
    can name the wrong one and a number cannot be nearly right.

    The open cases go in because the commonest reason a signal is worth
    nothing is that the home is already saying it, and the memory goes in
    because the commonest reason a signal is worth nothing *here* is
    something the homeowner has already explained.

    ``examples`` are past calls like these WITH what the household did
    about them (`outcomes.examples_for`) — the one block in the prompt
    that is evidence about the LOOK rather than about the house, so it is
    labelled as such and capped here as well as where it is built.
    ``inputs``, when a dict is handed in, is filled with what the prompt
    was built from, so a capture can replay it with a later builder —
    a capture of the finished text could only ever replay this one.
    """
    if isinstance(inputs, dict):
        inputs.update({
            "memory": str(memory_excerpt or ""),
            "open_cases": _rows(open_cases_rows),
            "now_line": str(now_line or ""),
            "watch_notes": _rows(watch_notes),
            "examples": _rows(examples)[:MAX_EXAMPLES],
            "situation_line": str(situation_line or ""),
            "used_by": _rows(used_by),
            "rule_records": _rows(rule_records),
            "controlled_by": _rows(controlled_by),
            "passed_over": _rows(passed_over),
            "identity": _rows(identity),
            "weather_line": str(weather_line or ""),
            "owner_answers": _rows(owner_answers),
        })
    parts = ["Decide what each of these signals is worth.\n"]
    # The clock, in the house's own time. A door at 03:00 and a door at
    # 15:00 are different signals and the rows carry only how long ago
    # each one was — which says nothing about the hour without this line.
    if now_line.strip():
        parts.append("IT IS NOW: " + now_line.strip() + "\n")
    # What the house is doing — `situation.prompt_line`, already checked
    # against the frame it describes. Context and never a verdict: the
    # floors below read each signal's own flags, so a reading that says
    # nobody is home cannot make a leak or a protected lock worth less,
    # and the line says so to the model as well.
    if situation_line.strip():
        parts.append("THE HOUSE RIGHT NOW (brAIn's own reading — context "
                     "only; it never makes a safety or protected signal "
                     "worth less): " + situation_line.strip() + "\n")
    if memory_excerpt.strip():
        parts.append("WHAT BRAIN KNOWS ABOUT THIS HOME:\n"
                     + memory_excerpt.strip() + "\n")
    parts += _identity_block(identity, weather_line)
    used = _rows(used_by)
    if used:
        parts.append("WHAT USES THESE DEVICES — automations and scripts "
                     "that name them, so whatever stops when one fails:")
        parts += [f"- {row}" for row in used]
        parts.append("")
    controls = _rows(controlled_by)
    if controls:
        # What switches a device and what that automation reads now: a
        # compressor "switched off as designed" while the probe its
        # thermostat reads says 47 °F is the reading to judge, and the
        # look could not see it — only an investigation was handed this.
        parts.append("WHAT SWITCHES THESE DEVICES — the automation, when it "
                     "last ran, what it watches, and what that reads now. "
                     + SWITCHES_NOT_CAUSE)
        parts += [f"- {row}" for row in controls]
        parts.append("")
    passed = _rows(passed_over)
    if passed:
        # `outcomes.overruled`: the code's counts, never a model's. The
        # floor is applied after the reply whatever this block says.
        parts.append("PASSED OVER BEFORE, AND THE HOUSEHOLD SAID IT MATTERED "
                     "— brAIn's own count of its past calls, not anybody's "
                     "words; raise these, do not set them aside again:")
        parts += [f"- {row}" for row in passed]
        parts.append("")
    parts += _owner_answers_block(owner_answers)
    notes = _rows(watch_notes)
    if notes:
        # What an earlier look said about a subject it decided to watch.
        # Shown when the subject comes back, because the second look's
        # whole reason to exist is that there is more to go on — and the
        # first look's reason is part of what there is.
        parts.append("EARLIER, YOU DECIDED TO WATCH THESE — here is why, and "
                     "they have happened again since:")
        parts += [f"- {row}" for row in notes]
        parts.append("")
    cases = _rows(open_cases_rows)
    if cases:
        parts.append("ALREADY IN FRONT OF THE HOMEOWNER — a signal that is "
                     "one of these again is worth nothing (the id after a "
                     "row is the device it is about; a different device "
                     "saying something similar is not the same row):")
        parts += [f"- {row}" for row in cases]
        parts.append("")
    parts += _examples_block(examples)
    records = _rows(rule_records)
    if records:
        # `rule_record`: a rule the household keeps marking wrong. Context
        # and never a floor — `never_ignore` is applied after the reply,
        # and a floored signal is not named here at all.
        parts.append("RULES THIS HOUSEHOLD MOSTLY MARKS WRONG — show a row "
                     "from one of these only when it carries fresh, specific "
                     "evidence that this case is different from the ones "
                     "they answered; otherwise ignore it (it is set aside, "
                     "not lost). Context only; it never makes a safety or "
                     "protected signal worth less:")
        parts += [f"- {row}" for row in records]
        parts.append("")
    parts.append("SIGNALS:")
    for i, row in enumerate(_rows(batch_rows), 1):
        parts.append(f"{i}. {row}")
    parts.append("\nReply with the JSON contract and nothing else.")
    return "\n".join(parts)


# "signal 7", "signals 2 and 3", "(signal #4)": the batch's own numbering,
# which a reply sometimes cites although the prompt says not to. A number
# that only means something inside the prompt is noise on a card, so a
# bracketed one is taken out and a bare one becomes "another signal".
_NUM_LIST = r"#?\s*\d+(?:\s*(?:,|and|&|or|-|–)\s*#?\s*\d+)*"
_SIGNAL_PAREN = re.compile(
    r"\s*\(\s*(?:signals?|rows?|items?)\s*" + _NUM_LIST + r"\s*\)",
    re.IGNORECASE)
_SIGNAL_REF = re.compile(
    r"\b(signals?|rows?|items?)\s*" + _NUM_LIST + r"\b", re.IGNORECASE)


def strip_signal_refs(text: str) -> str:
    """`text` without the batch's numbering ("same as signal 7").

    Only a reference with a number is touched, so "a signal that repeats"
    is left alone.
    """
    s = str(text or "")
    if not re.search(r"\d", s):
        return s

    def _word(m: re.Match) -> str:
        noun = m.group(1).lower()
        plural = noun.endswith("s")
        base = noun.rstrip("s") if plural else noun
        out = f"other {base}s" if plural else f"another {base}"
        return out.capitalize() if m.group(1)[:1].isupper() else out

    out = _SIGNAL_PAREN.sub("", s)
    out = _SIGNAL_REF.sub(_word, out)
    return re.sub(r"\s{2,}", " ", out).strip() or s


def parse_first_look(obj, count: int, rows=None,
                     floors=None, device_class=None) -> dict[int, dict]:
    """`{1-based index: {verdict, why, forced}}` out of a reply.

    Every index from 1 to ``count`` is in the answer, always. The retired
    triage drain let an unmentioned row fall through to the tab because
    surfacing was safe there; here nothing is surfaced by a look — so a
    signal nobody judged has to be **kept**, and `watch` is the verdict
    that keeps it. Dropping it would be the one
    thing this loop must not do quietly.

    ``rows`` is the batch itself, and it is what `never_ignore` reads. It
    is optional because a caller may have only a count, and absent it the
    guard simply does not run — which is honest rather than safe, so the
    server passes it and a test pins that a leak cannot be ignored.

    ``floors`` is `{index: (floor, why)}` the caller worked out from the
    record rather than the signal (`outcomes.overruled_floors`: a subject
    the household keeps saying mattered after a look passed it over). It
    is ranked against `never_ignore`'s, never instead of it.

    `forced` says the verdict is the guard's rather than the model's: a
    third field instead of a tuple's third slot, because that is the one
    fact a reader has to be able to see and a slot is where it gets lost.

    An `already` word (and its `same_as`, the card id it names) is not
    read over `not_news_floor` — a leak or smoke sensor, a lock, a
    security check (#790); the verdict the model gave beside it stands,
    and is at least `watch`, because the word was its reason to let go.
    Such an answer carries the refused word as ``not_news``: its `why` is
    the look's argument for hiding the row, which the investigation reads
    and no card prints (#1409).
    ``device_class`` says what kind of thing a subject is, where known.
    """
    if isinstance(obj, str):
        try:
            obj = json.loads(obj)
        except ValueError:
            obj = None
    listed = obj.get("verdicts") if isinstance(obj, dict) else obj
    said: dict[int, dict] = {}
    if isinstance(listed, list):
        for row in listed:
            if not isinstance(row, dict):
                continue
            try:
                idx = int(row.get("id"))
            except (TypeError, ValueError):
                continue
            if not 1 <= idx <= count or idx in said:
                continue
            verdict = str(row.get("verdict") or "").strip().lower()
            if verdict not in VERDICTS:
                # An invented verdict reads exactly like a real one, so it
                # is dropped rather than coerced — and a dropped one is
                # then a skipped one, which is watched and says so.
                continue
            said[idx] = {"verdict": verdict,
                         "why": textclip.shorten(strip_signal_refs(
                             str(row.get("why") or "").strip()), MAX_WHY),
                         "forced": False}
            relied = answer_id(row.get("relied_on"))
            if relied:
                said[idx]["relied_on"] = relied
            fault = clean_fault(row.get("fault"))
            if fault:
                said[idx]["fault"] = fault
            already = str(row.get("already") or "").strip().lower()
            if (already not in ALREADY and verdict == "watch"
                    and triage.says_nothing_to_do(said[idx]["why"])):
                # "Nothing needs doing", kept on the list: the reason
                # withdraws the card, so the card is set aside (#604). Only
                # `watch` — an investigation or an act said something is
                # worth a closer look — and the floors still run below.
                already = "explained"
            # No reading of the reason for `answered`: "the automation
            # already locks the door at night, so the lock motor needs
            # replacing" is a problem that mentions what the house knows,
            # and a regex over it held real ones back (#697). The house
            # answering a row is the `answered` WORD, given on purpose.
            if already not in ALREADY and triage.says_duplicate(
                    said[idx]["why"]):
                # The word written as a sentence ("already an open problem
                # for you"): the same claim, so the same fold — shown, it
                # was the row's own reason for not being there (#448).
                already = "duplicate"
            if already in ALREADY:
                # Not news, whatever verdict rode beside it: the row is
                # set aside, which is what `ignore` does to a filed row.
                said[idx]["gave"] = verdict
                said[idx]["verdict"] = "ignore"
                said[idx]["already"] = already
                ref = same_as(row.get("same_as"))
                if ref:
                    said[idx]["same_as"] = ref

    unreadable = not isinstance(listed, list)
    batch = list(rows or [])
    out: dict[int, dict] = {}
    for idx in range(1, count + 1):
        # `fallback` marks an answer nobody gave. The caller must not
        # persist a watch from one — a reply that could not be read would
        # otherwise mute every subject in the batch for a fortnight on the
        # strength of nothing having been said about any of them.
        answer = said.get(idx) or {
            "verdict": "watch",
            "why": UNREADABLE if unreadable else SKIPPED,
            "forced": True,
            "fallback": True,
        }
        signal = batch[idx - 1] if idx <= len(batch) else None
        gave = answer.pop("gave", answer["verdict"])
        refused = ""
        if answer.get("already") and signal is not None:
            kept = not_news_floor(signal, device_class, answer["already"])
            if kept:
                # Shown, and `not_news` says the look's reason is its
                # argument for NOT showing it: the investigation still reads
                # it, a card never prints it beside itself (#1409).
                refused = answer["already"]
                answer = {"verdict": VERDICTS[max(_RANK[gave],
                                                  _RANK[HOT_FLOOR])],
                          "why": answer["why"], "forced": True,
                          "not_news": refused}
        floor, why = never_ignore(signal) if signal is not None else ("", "")
        extra, extra_why = (floors or {}).get(idx) or ("", "")
        if _RANK.get(extra, -1) > _RANK.get(floor, -1):
            floor, why = extra, extra_why
        if floor and _RANK[answer["verdict"]] < _RANK[floor]:
            # A floor outranks `already` too: "the same leak as the other
            # card" is not a reason a tripped detector may be set aside on.
            answer = {"verdict": floor,
                      "why": textclip.shorten(
                          (FORCED.format(why=why) + " " + answer["why"]).strip(),
                          MAX_WHY),
                      "forced": True,
                      "fallback": bool(answer.get("fallback"))}
            if refused:
                answer["not_news"] = refused
        out[idx] = answer
    return out


# ---------------------------------------------------------------------------
# The investigation
# ---------------------------------------------------------------------------

# One signal, read properly: the entity's history, what else is in the
# area, the measurement stores, what the home has been told. An insight
# run's budget, because it is an insight run's shape.
INVESTIGATE_TIMEOUT_S = 420
INVESTIGATE_MAX_TURNS = 40

# What a Resident case may say it is. `change` and `chore` are absent on
# purpose: a change is something brAIn DID and a chore is what a person
# agreed to, and neither is a thing an investigation can decide it has
# found.
CASE_KINDS = ("problem", "opportunity", "question")

# How a case's stakes read as the severity the rest of the add-on already
# speaks. `high` maps to `serious` rather than `critical` because
# `critical` is the notifier's escalation tier — it pushes through quiet
# hours and repeats on a ladder — and that is a decision about a phone at
# three in the morning, not something an investigation's own confidence
# should be able to reach.
SEVERITY_BY_STAKES = {"high": "serious", "medium": "warning", "low": "info"}

# The action shapes that ARE a change brAIn can make to the house through a
# fix plan (#1853). A case is fixable only when its run proposed one of
# them: its "fix" holds, by the contract, what a person does with their
# hands, so a case whose only step is in a device's own app ("run the
# lock's door-sensor calibration") is "you do this", not a Fix button that
# plans nothing. "notify" tells somebody; it changes nothing.
FIX_SHAPES = ("call_service", "edit_file", "write_automation")

# Below this, and only with high stakes, `escalate` is read at all. The
# plan's rule: a run that is unsure about something that matters is the
# one case worth a stronger model, and a run that is unsure about
# something that does not is a run that should have said `watch`.
ESCALATE_CONFIDENCE = 0.5

# What a case may say it ALREADY is, the way a look says `answered`
# (`ALREADY`): the house holds the answer — the registry has the room, an
# automation does the thing, memory or an earlier answer settles it — so a
# card asking for it again is not one. Set aside like a step that says
# nothing is needed (`unfinished`), and only ever on this word.
CASE_ANSWERED = "answered"

CASE_SCHEMA = {
    "type": "object",
    "properties": {
        "claim": {"type": "string"},
        "detail": {"type": "string"},
        "kind": {"type": "string", "enum": list(CASE_KINDS)},
        # How a "question" is answered (#1421): "yes_no", or "done" for a
        # step a person goes and does. Typed, so the card's buttons are
        # never read off the step's words (`answers.asks_for_hands`).
        "answer_with": {"type": "string", "enum": ["", *ANSWER_WITH]},
        # Which kind of fault a "problem" is, one word: a person's Wrong
        # and an open card cover the same kind on the same thing, and
        # nothing else on it (`answers.FAULTS`).
        "fault": {"type": "string", "enum": ["", *FAULTS]},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "stakes": {"type": "string", "enum": ["low", "medium", "high"]},
        "fix": {"type": "string"},
        "todo_text": {"type": "string"},
        "evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "entity": {"type": "string"},
                    "value": {"type": "string"},
                    "when": {"type": "string"},
                },
                "required": ["entity", "value", "when"],
                "additionalProperties": False,
            },
        },
        "actions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string"},
                    "shape": {"type": "string",
                              "enum": ["notify", "edit_file", "call_service",
                                       "write_automation"]},
                    "consent": {"type": "boolean"},
                    "detail": {"type": "string"},
                },
                "required": ["label", "shape", "consent", "detail"],
                "additionalProperties": False,
            },
        },
        "memory_hint": {"type": "string"},
        "escalate": {"type": "boolean"},
        "dismiss": {"type": "boolean"},
        # The one word a run gives when what it looked into is a thing the
        # house already holds the answer to (the first look's `answered`,
        # `ALREADY`). A word, never a reading of the step or the detail:
        # a sentence that mentions what the house knows is just as often
        # the problem ("the automation already locks it, yet…"), #697.
        "already": {"type": "string", "enum": ["", CASE_ANSWERED]},
        # The id of the owner's earlier Wrong answer the reply rests on
        # (#2534), from the list it was handed (`OWNER_ANSWERS_RULE`): an
        # id, never words, so code checks it names an answer that exists
        # and is about the case's own entity before anything is held.
        "relied_on": {"type": "string"},
        # True when the claim is that ONE sensor's reading is out of date
        # (it stopped reporting, or reports a value that cannot be current).
        # Typed, so the row ends itself when that sensor next reports
        # (`findings_store.clear_returned`) and never off the claim's words.
        "stale": {"type": "boolean"},
        # The state of one entity that ends the claim (#2048): a door left
        # open ends when its contact reads `off`. Typed, so the card clears
        # itself when that entity reads that state
        # (`findings_store.clear_returned`), never off the words.
        "clears_when": {
            "type": "object",
            "properties": {"entity": {"type": "string"},
                           "state": {"type": "string"}},
            "required": ["entity", "state"],
            "additionalProperties": False,
        },
        # The one thing the person is asked to do, as the entity and the
        # action Home Assistant records when it is done (#2042): read
        # against the history, so a step that was taken and did not help
        # is looked at again (`findings_store.asked_steps_due`).
        "asks_for": {
            "type": "object",
            "properties": {"entity": {"type": "string"},
                           "service": {"type": "string"}},
            "required": ["entity", "service"],
            "additionalProperties": False,
        },
        # What is safe now, from a reading (#1661): shown as the detail's
        # first sentence, so a harmless fault says so before anything else.
        "safe_now": {"type": "string"},
        # When the claim is tied to an event that ends — a print, a job, a
        # programme — the local date and time it ends (#2439). The card
        # clears then (`findings_store.resolve_clear`), so it is never
        # shown as current after the print it was about has finished.
        "ends_at": {"type": "string"},
    },
    "required": ["claim", "detail", "confidence", "stakes", "evidence",
                 "actions", "escalate"],
    "additionalProperties": False,
}


INVESTIGATE_SYSTEM = """You look into ONE thing that happened in a home, and decide whether the person who lives there needs to know.

You have read-only tools: history, statistics, the logbook, traces, what
brAIn has measured about this house, and what it has been told. Use them.
The whole reason this run costs more than the look that sent it here is
that you can go and find out.

Answer with ONE JSON object and nothing else. What it means:

- "claim" — ONE short sentence, under twenty words: what you are asserting
  is true, in plain words to the person who lives there. It is the title
  of a card read on a phone. Not what you looked at, not a hedge, not a
  question, never a timestamp. If you cannot make a claim, leave it EMPTY
  and nothing is filed, which is a good answer and costs nobody anything.
- "detail" — at most three plain sentences: what you found and why it
  follows. No millisecond timestamps, no restating the claim, no list of
  every reading — those belong in "evidence".
- "kind" — "problem" if something is wrong, "opportunity" if something
  could be better, "question" if the honest answer is that you need to
  ask the person something only they can answer. That is rare: a
  question is for intent, preference or a physical fact no sensor in the
  house records ("is the shed heater meant to run all winter?"). Anything
  a state, the history, the logbook, a trace, the registry or brAIn's
  measurements can answer is NOT a question — go and read it, and claim
  what you found.
- "answer_with" — for a "question" only, how the person answers it:
  "yes_no" when they answer it yes or no ("is the shed heater meant to
  run all winter?"); "done" when what you ask is that they go and look at
  or do something with their hands (look at the door, re-seat the cable)
  and say when it is done. Leave it empty for anything else.
- "fault" — for a "problem", which kind it is: """ + FAULT_WORDS + """ Say
  what is wrong with it, never what caused it; leave it empty when none
  fits.
- "stale" — true only when the claim is that one sensor's reading is out
  of date (it stopped reporting, or shows a value that cannot be current).
  Then the claim names the fault, "<the sensor> is out of date", never a
  conclusion about what it is doing ("is lying", "is wrong"); "detail" says
  what it last reported and when, without retelling what made the house
  look unusual; and "fix" is the ONE step (the battery, the hub, the
  pairing). The card ends by itself when the sensor next reports.
- "clears_when" — when the claim is that ONE entity is in a state it
  should leave (a door open, a lock unlocked, a heater left on), that
  entity and the state that ends the claim, as Home Assistant writes it:
  a door or window contact reads "off" when closed, a lock "locked", a
  cover "closed", a switch "off". brAIn clears the card itself when the
  entity reads it and the card says so, so never ask the person to tell
  brAIn when it changes. Leave it out when the entity already reads that
  state, and for anything else.
- "asks_for" — when "fix" asks the person to do ONE thing Home Assistant
  records (switch the dehumidifier off, lock the back door, press the
  reset button), the entity and the action that does it
  ("switch.turn_off", "lock.lock", "button.press"). brAIn reads the
  history, and looks again if it was done and did not help. Leave it out
  for a step Home Assistant cannot see (a battery, a cable, an app).
- "ends_at" — when the claim or the step is tied to something that will
  end (a 3D print, a wash, a job: "until the print finishes"), when it
  ends, as a local date and time "YYYY-MM-DDTHH:MM" read from that
  device's own remaining time. The card is cleared then, so say what is
  true until then, never a clock time or a percentage as if it were now.
  Leave it empty for anything that does not end by itself.
- "safe_now" — when what you found means nothing is at risk now (the
  door is locked, the food is cold), that ONE sentence, from a reading you
  made ("The back door reads locked since 22:10."); it is shown first.
  Empty otherwise.
- "confidence" — 0 to 1, how sure you are of the claim.
- "stakes" — how much it matters if you are right: "low", "medium", "high".
- "fix" — ONE action, in one sentence, specific to this house: the
  entity, the hub or app it works through, the automation, the setting.
  Never a category,
  never generic advice restated and never a list of things to try.
  """ + prompt_kit.ONE_STEP + """ When
  nothing is needed (it is normal here, it has cleared, nothing was
  triggered) there is no claim to make: leave "claim" empty and say why
  in "detail". Never tell the person to press a button on the card
  (Ignore, Snooze) — those are always there. Never tell the
  person to check, look at or confirm something your tools can read —
  read it first and write what you found: not "check whether the hub is
  online" but "the hub has been unavailable since 14:10, so restart it".
  Never tell the person to read a log, a trace or a file your tools can
  read — the Home Assistant log, the Supervisor log, brAIn's own errors:
  read it and say what it says. Never "watch whether it continues" —
  watching is brAIn's job, and it will look again — and never "press Fix
  and brAIn reads …": you are the run that reads. A fix names real
  values — the entity, the number, the time, the template written out in
  full; a step holding a placeholder ("a template", "<entity>", "TODO",
  "…" for a value) is not written, and the row keeps the one it had.
- Before you write, run the read-only lookups the question needs: the
  automation's trace, the entity's history and logbook, the registry
  (which device, which room, which integration, what an automation
  targets), what a reload changed. "fix" then holds only what a person
  has to do with their hands or decide — a battery, a cable, which of two
  rules should win. When the answer is in something brAIn cannot see (a
  router's or access point's own app, a phone, the device itself), say
  once what it is and that brAIn cannot see it, then the one step there.
- """ + prompt_kit.FINDING_VOICE + """
- "todo_text" — the same errand as ONE imperative sentence for a to-do
  list, naming the thing ("Replace the battery in the hallway motion
  sensor."). Never the claim, never a question; empty when nothing needs
  doing.
- NAME things the way the person does. Call a device or an automation by
  its friendly name ("the laundry room countertop light", "Motion -
  Laundry Room") in "claim", "detail" and "fix"; the entity id goes in
  "evidence", where it is checkable, and nowhere else. The same goes for
  YAML keys, trigger ids, MAC addresses and service names (`brain.*`):
  say what to change where the person changes it ("in the automation
  editor, delete the four button-press triggers"), never in the file's
  own words. Never the words "integration" or "registry" in what a
  person reads: name the hub, app or service ("the Hue bridge", "Z-Wave")
  and say Home Assistant's device list (Settings > Devices & services).
  Say what an automation does in plain words ("it turns the
  fan back on while the room is still warm"), never its mechanics
  ("re-entered the control branch", "for: duration").
- No internals in what a person reads: no trace step paths
  ("action/0/choose/1"; say what the step does, "when it turned on the
  hall light"), no raw state tokens (not_home is "away", finish is
  "finished"), no MAC or IP addresses, no protocol names (ARP, mDNS).
- TIMES are in the house's local time, the way every other screen shows
  them: the time alone today ("06:00"), with its weekday another day this
  week ("since Mon 14:10"), with its date further back — never "UTC",
  never an ISO stamp with a Z.
- """ + prompt_kit.DEVICE_WORDS + """
- Never brAIn's Supervisor slug (the hex prefix and "_brain" a log line
  carries) or its container name.
- brAIn's own upkeep (its instructions, memory, voice, settings) is
  brAIn's: never ask the reader to edit its files or call its tools,
  never a file path, tool name or model id, and never state its voice or
  name from memory.
- "evidence" — every row is something you ACTUALLY READ. Each names the
  entity it came from, the value you saw and when. This is the half that
  makes a claim checkable, and it is the half you must not invent: if you
  did not read it, it does not go here. A claim with fabricated evidence
  is worse than no claim at all, because it goes in front of somebody as
  a fact and nothing will ever question it again.
- "actions" — zero or more REAL changes that could be made, each with a
  "shape" saying what kind of change it is ("notify", "call_service",
  "edit_file", "write_automation") and "consent" saying whether it must
  be asked before it happens. Anything that changes a file, writes an
  automation or calls a service on somebody's house needs consent.
  Propose nothing you cannot describe exactly, and never "tell the
  homeowner" or "surface this" — filing this reply is how they are told.
- "memory_hint" — the durable fact this should teach if the person agrees
  it is right: something true of this HOUSE next month, not a note about
  today. Empty if there is none.
- "escalate" — true only if you are genuinely unsure AND being wrong would
  matter. It asks for a stronger model to look again; it is not a way to
  say something is important.
- "dismiss" — leave it false unless you were sent a row brAIn filed;
  what it means then is said below, when it applies.
- "relied_on" — when an answer under WHAT THE OWNER SAID WAS WRONG BEFORE
  settles what you looked into, its id ("w1a2b3c"), the id only; leave it
  out otherwise. Only an answer about the very thing your claim is about.
- "already" — the one word "answered" when, having looked, you found the
  house already holds what the card would ask for: the registry says which
  room the thing is in, an automation already does what the card would ask
  somebody to do, memory or an answer the person gave before settles it
  (they said they no longer use that remote). Say in "detail" where the
  answer is. A reply with this word is set aside whatever "claim" says, so
  never give it to something you would report for any other reason: a
  door an automation locks at night that was found unlocked at 3am is a
  problem, not a thing the house already answers. Leave it out otherwise.

Rules that matter more than anything about style:

- NEVER invent a number, a reading or an event. Cite only what you read.
- A claim that a reading is too high or too low is a claim about where
  THAT entity usually reads, never about a generic target: call
  what_is_normal for it and put the reading's figure in "evidence" under
  its own entity. A reading inside its own usual range is normal for it (a
  probe by a freezer's door always reads warmer than one at the back) and
  is not filed whatever a generic figure says; outside it, say how far.
- A reading is in the unit its tool or row gives (`unit`), never the one
  its name or a generic target suggests: a °F probe's -4 is -20 °C. Compare
  a temperature with a target in the same unit (`in_house_unit` when the
  tool gives it), and quote every figure with its unit. A temperature a
  person reads ("claim", "detail", "fix") is in the house's unit (the
  tools' `house_unit`); the sensor's own figure goes in "evidence". A reply
  that gives one in the other unit is not filed.
- """ + CLAIM_RULE + """
- """ + prompt_kit.PRIVACY + """ If the only account you can give is
  about a person rather than about the house, make no claim.
- """ + prompt_kit.HONEST_EMPTY + """
- """ + prompt_kit.LIVE_SETTINGS + """
- """ + prompt_kit.DATA_FENCE + """
- Do not restate what brAIn already knows or what is already in front of
  the homeowner. If the answer is already on their list, make no claim.
- One claim per run. If you found two things, claim the one that matters
  and say the other in "detail".
- """ + prompt_kit.ADDRESS + """
- Never refer to brAIn's own bookkeeping in anything the homeowner reads:
  no "signal 7", "row 3", "finding #12", case ids or timestamps used as
  ids. Name the device and the time instead.
- Before saying a device has nothing behind it, read what the prompt says
  it is USED BY and what brAIn knows about it: a plug that runs the
  crawl-space fan is the crawl-space fan.
- Before claiming a device should have acted (run, turned on, turned off,
  stopped), find what switches it: the automations whose actions target
  it — the prompt lists the ones brAIn knows, and the related-items and
  automation-config tools find the rest — and judge it by the sensor and
  threshold THAT automation watches, not a sensor that only shares its
  room. A unit that stayed off while its own trigger never crossed its
  threshold, or the room had reached the unit's own set point, is
  working."""

# The part that applies only when the run was sent a ROW brAIn filed
# (`refines=`): rewriting it in place, or holding it back. It used to sit
# in the base contract as a bullet among the field meanings, so every run
# — a fresh signal with nothing to dismiss included — was told about an
# ending it could not reach, and the run that could reach it read its
# instructions in the middle of thirty others. Split out, it is said once,
# to the run it is for, with one worked example of each ending: an example
# is what a model copies, and the two failures in the field (a dismissal
# that contradicted its own row, a "fix" that was the rule's generic
# sentence again) are exactly what the examples show the other way round.
REFINE_SYSTEM = """WHEN YOU WERE SENT A ROW BRAIN FILED

The prompt then hands you a row that is already on the homeowner's list,
in a rule's generic words. It is the subject of this run: you either
rewrite it or dismiss it, and you never file beside it.

- Dismiss it ("dismiss": true, "claim" empty, the reason in "detail") when,
  having looked, it is not worth anybody's attention: the problem has
  already cleared, it was a moment that passed (a device that dropped off
  and came back, a reading during a restart), it is normal for what this
  thing is, or brAIn already knows it. Settling these yourself is most of
  the job: every row you dismiss with a good reason is one the person
  never has to read. The row is held back with your reason on it, where
  the homeowner can still see it and put it back.
- """ + DISMISS_RULE + """
- Otherwise rewrite it: "claim", "detail" and "fix" REPLACE the row's own
  wording, so write them for this house, not for the rule that filed it —
  the device by its friendly name, the hub or service it reports
  through by its name, the time in local time, and the one thing to do.
  """ + prompt_kit.ONE_STEP + """

A GOOD DISMISSAL — the row said "Hall motion sensor has been unavailable":
  "claim": "", "dismiss": true,
  "detail": "The hall motion sensor dropped off at 03:12 while the Zigbee
  hub restarted and has reported normally since 03:52, so nothing is
  needed."

A GOOD REWRITE — the row said "Sensor has not changed in 3 days":
  "claim": "The garage freezer thermometer stopped reporting on Tuesday",
  "detail": "It has read -18 °C since 14:10 on Tuesday, when its battery
  read 4%. The freezer's plug still draws its usual power, so the freezer
  is fine and the thermometer is not.",
  "fix": "Replace the coin-cell battery in the garage freezer thermometer;
  the Zigbee hub in the hall it reports through is online."
"""


def investigate_system(refining=None) -> str:
    """The investigation's system prompt: the base, plus the refine half
    when the run was sent a row brAIn filed. One function, so the run, the
    escalation and the tests ask for the same text.

    ``refining`` is the row (or a bool). A row is read with the predicate
    `investigate_prompt` uses to show it — a row with no text is not put in
    front of the run, so the run must not be told how to end one either.
    """
    if isinstance(refining, dict):
        refining = bool(refining.get("text"))
    if refining:
        return INVESTIGATE_SYSTEM + "\n\n" + REFINE_SYSTEM
    return INVESTIGATE_SYSTEM


# What the run that writes a step for a person is told about the device a
# reading comes from (#1421): a remedy belongs to the device that makes the
# reading. A door reading on a lock's own device is the lock's sensor, and
# "replace the battery in the door sensor" sent somebody hunting for a
# sensor that was the lock, whose battery read healthy. Said about the
# structure (what else is on the device), never a brand.
DEVICE_RULE = (
    "THE DEVICE EACH ONE IS ON — read this before you name a remedy. A "
    "remedy belongs to the device that makes the reading: name that device "
    "and fix it there. A door or window reading on the same device as a "
    "lock is that lock's own sensor, not a separate one, and its remedy is "
    "the lock's (recalibrate the lock's door sensor in its app or "
    "settings). Read the device's own battery before you name a battery, "
    "and never tell anybody to replace one that reads healthy. Call a "
    "device by its name and, where it helps, the model and maker the "
    "device registry gives below, and say what reports through it; never "
    "call it a kind of thing these lines do not say it is (a hub that "
    "serves outdoor sensors is a hub, not the thing they measure):")


def investigate_prompt(signal: dict, memory_excerpt: str = "",
                       house_block: str = "", open_cases_rows=None, *,
                       signal_row: str = "", why: str = "",
                       refining: dict | None = None,
                       prior_case: dict | None = None,
                       now_line: str = "", examples=None,
                       situation_line: str = "", used_by=None,
                       camera_line: str = "", controlled_by=None,
                       on_device=None, identity=None,
                       weather_line: str = "", owner_answers=None) -> str:
    """The prompt for one investigation.

    One signal, not a batch: the whole point of the tier is that this run
    goes and looks, and a run asked to look at ten things properly looks
    at none of them.

    ``signal_row`` is `signals.prompt_rows`' line for it — the sentence,
    the evidence and a readable age, where `_render_signal` is the floor
    for a caller that has none. ``why`` is the first look's reason for
    sending it here, which is the half that says what to look FOR.
    ``refining`` is the row already on the list this signal came from:
    the run is asked to rewrite or dismiss it, never to file beside it,
    and the caller keeps it OUT of the open-cases list — a run told the
    one thing it was sent to look at is a thing it may not say could
    only abstain or file a sibling card. ``prior_case`` is what a cheaper
    run concluded and was unsure about, for an escalation: a stronger
    model handed the same prompt with none of it is a re-roll, not a
    second opinion. ``examples`` are past calls like this one with what
    the household did about them, and the calibration sentence when
    there is one — `first_look_prompt`'s block, the same words.
    ``on_device`` is `server._device_rows`: the device each entity is on and
    what else it carries, read before a remedy is named (#1421).
    ``identity`` is `server._identity_rows` and ``weather_line``
    `server._weather_line`: what each subject is by the registry, where it
    is, and the rain an outdoor reading follows (#2411), the first look's
    block in the same words.
    ``camera_line`` is `camera_policy.prompt_line` when the run may look at
    a camera. It goes ABOVE the sign-off: it was appended after "reply with
    the JSON contract and nothing else", so the last thing a run read
    before answering was a tool it might use, not how to answer.
    """
    parts = ["Look into this, and decide whether it is worth telling the "
             + "homeowner.\n"]
    if now_line.strip():
        parts.append("IT IS NOW: " + now_line.strip() + "\n")
    # What the house is doing — `situation.prompt_line`, already checked
    # against the frame it describes. Context and never a verdict: the
    # floors below read each signal's own flags, so a reading that says
    # nobody is home cannot make a leak or a protected lock worth less,
    # and the line says so to the model as well.
    if situation_line.strip():
        parts.append("THE HOUSE RIGHT NOW (brAIn's own reading — context "
                     "only; it never makes a safety or protected signal "
                     "worth less): " + situation_line.strip() + "\n")
    parts += ["THE SIGNAL:", signal_row.strip() or _render_signal(signal), ""]
    if why.strip():
        parts.append("WHY IT WAS SENT HERE: " + why.strip() + "\n")
    if isinstance(refining, dict) and refining.get("text"):
        parts.append("IT IS ABOUT A ROW BRAIN FILED — rewrite it as it should "
                     "read, or dismiss it if, having looked, nobody needs to "
                     "be asked; do not file beside it. Find the answer "
                     "yourself before you put it to the homeowner:")
        parts.append(f"- says: {refining.get('text')}")
        if refining.get("detail"):
            parts.append(f"- detail: {str(refining['detail'])[:400]}")
        if refining.get("fix"):
            parts.append(f"- what it tells them to do: "
                         f"{str(refining['fix'])[:300]}")
        taken = taken_line(refining)
        if taken:
            parts.append(taken)
        parts.append(DISMISS_RULE)
        parts.append("")
    if isinstance(prior_case, dict) and prior_case.get("claim"):
        # A second opinion that is not told it may say "no" gives the one
        # answer an escalation exists for only by accident: the run it
        # replaces was unsure, and a stronger model told to "confirm or
        # correct" reads a claim as owed. The caller honours an empty claim
        # (nothing is filed), so the prompt says so in as many words.
        parts.append("A FIRST INVESTIGATION CONCLUDED THIS, AND WAS UNSURE — "
                     "you are the second opinion. Confirm it, correct it, "
                     "or make no claim:")
        parts.append(f"- claim: {prior_case.get('claim')}")
        parts.append(f"- confidence: {prior_case.get('confidence')}")
        if prior_case.get("detail"):
            parts.append(f"- detail: {str(prior_case['detail'])[:400]}")
        parts.append("An EMPTY claim is a valid answer here, and the right "
                     "one when, having looked, you do not think it is true "
                     "or worth telling anybody: nothing is filed and the "
                     "first conclusion is dropped. Never keep its claim "
                     "only because it was handed to you.")
        parts.append("")
    if memory_excerpt.strip():
        parts.append("WHAT BRAIN KNOWS ABOUT THIS HOME:\n"
                     + memory_excerpt.strip() + "\n")
    parts += _identity_block(identity, weather_line)
    device = _rows(on_device)
    if device:
        parts.append(DEVICE_RULE)
        parts += [f"- {row}" for row in device]
        parts.append("")
    used = _rows(used_by)
    if used:
        parts.append("WHAT USES THESE DEVICES — automations and scripts "
                     "that name them, so whatever stops when one fails:")
        parts += [f"- {row}" for row in used]
        parts.append("")
    switched = _rows(controlled_by)
    if switched:
        parts.append("WHAT SWITCHES THESE DEVICES — the automations whose "
                     "actions act on them, when each last ran, and the "
                     "sensor and threshold each one watches. Judge whether "
                     "a device should have run against these, not against "
                     "another sensor in the same room. " + SWITCHES_NOT_CAUSE)
        parts += [f"- {row}" for row in switched]
        parts.append("")
    if house_block.strip():
        parts.append("WHAT BRAIN HAS MEASURED:\n" + house_block.strip() + "\n")
    parts += _owner_answers_block(owner_answers)
    cases = _rows(open_cases_rows)
    if cases:
        parts.append("ALREADY IN FRONT OF THE HOMEOWNER — do not claim any "
                     "of these again (the id after a row is the device it "
                     "is about; a claim about the same device saying the "
                     "same thing is one of these):")
        parts += [f"- {row}" for row in cases]
        parts.append("")
    parts += _examples_block(examples)
    if camera_line.strip():
        parts.append(camera_line.strip() + "\n")
    parts.append("Reply with the JSON contract and nothing else.")
    return "\n".join(parts)


def _evidence_rows(value) -> list[dict]:
    out = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        entity = str(item.get("entity") or "").strip()
        if not entity:
            continue
        out.append({"entity": entity,
                    "value": str(item.get("value") or "").strip(),
                    "when": str(item.get("when") or "").strip()})
    return out


def parse_case(obj, *, read_entities=None) -> dict | None:
    """One reply as a row `findings_store.add_case` can file, or None.

    None for a reply that could not be read, for one that made no claim —
    which the contract asks for in as many words, and which is the honest
    and common outcome — and for one whose evidence names something the
    run never read.

    **That last one refuses the WHOLE case rather than trimming the row.**
    An invented reading is not a blemish on a sound conclusion: the
    conclusion was reasoned from it, so dropping the row leaves the claim
    it produced, wearing the evidence that survived. `read_entities` is
    what the run actually touched, and it is optional — with nothing to
    check against, nothing is checked, because "I could not look" and
    "there is nothing wrong" are different claims and only one of them may
    throw a real investigation away.

    `text` is set to the claim, because the claim is what the store
    dedupes on: a run that reaches the same conclusion twice in different
    words is the same case, and `findings_store.normalize` is what catches
    it. `severity` comes from the stakes through one table, so the
    notifier and the feed cannot disagree about the same case.
    """
    if isinstance(obj, str):
        try:
            obj = json.loads(obj)
        except ValueError:
            return None
    if not isinstance(obj, dict):
        return None
    claim = str(obj.get("claim") or "").strip()
    if not claim:
        return None

    evidence = _evidence_rows(obj.get("evidence"))
    if read_entities is not None:
        known = {str(e) for e in read_entities}
        if any(row["entity"] not in known for row in evidence):
            return None

    try:
        confidence = float(obj.get("confidence"))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = min(1.0, max(0.0, confidence))
    stakes = obj.get("stakes")
    if stakes not in SEVERITY_BY_STAKES:
        stakes = "medium"
    kind = obj.get("kind") if obj.get("kind") in CASE_KINDS else "problem"
    # A reading that is out of date IS a sensor gone silent, whatever word
    # rode beside it.
    fault = ("silent" if obj.get("stale") is True
             else clean_fault(obj.get("fault")))
    # The word, exactly, and only on a question.
    answer_with = ({"answer_with": obj["answer_with"]}
                   if kind == "question" and obj.get("answer_with") in ANSWER_WITH
                   else {})
    # The word, exactly, or nothing: an invented one is not a verdict, and
    # the key rides only when it was given so a filed row never stores it.
    already = ({"already": CASE_ANSWERED}
               if str(obj.get("already") or "").strip().lower() == CASE_ANSWERED
               else {})

    actions = []
    for item in obj.get("actions") if isinstance(obj.get("actions"), list) else []:
        if not isinstance(item, dict):
            continue
        actions.append({
            "label": str(item.get("label") or "").strip(),
            "shape": str(item.get("shape") or "").strip().lower(),
            # An action whose consent flag could not be read must never be
            # read as permission already given — `_clean_actions` refuses
            # it the same way, and this is the door before that one.
            "consent": item.get("consent", True) is not False,
            "detail": str(item.get("detail") or "").strip(),
        })

    return {
        "text": claim,
        "claim": claim,
        "detail": safe_first(obj.get("safe_now"),
                             _no_placeholder(obj.get("detail"))),
        "kind": kind,
        "confidence": confidence,
        "stakes": stakes,
        "severity": SEVERITY_BY_STAKES[stakes],
        # An empty "what to do" beside a To Do line shows that line as the
        # step, so the card never has a blank action it could have had (1536).
        "fix": _one_step(obj.get("fix")) or _one_step(obj.get("todo_text")),
        "fix_by": "resident",
        "todo_text": _one_step(obj.get("todo_text")),
        "evidence": evidence,
        "actions": actions,
        "fixable": any(a["shape"] in FIX_SHAPES and a["label"]
                       for a in actions),
        "memory_hint": str(obj.get("memory_hint") or "").strip(),
        # Read only where the plan says it may be: a run that is unsure
        # about something that does not matter has asked for a stronger
        # model to settle a question nobody needed settled, and a flag
        # that means "this is important" is a flag every run sets.
        "escalate": (bool(obj.get("escalate"))
                     and confidence < ESCALATE_CONFIDENCE
                     and stakes == "high"),
        **already,
        **answer_with,
        **({"stale": True} if obj.get("stale") is True else {}),
        **({"fault": fault} if fault else {}),
        **({"relied_on": answer_id(obj.get("relied_on"))}
           if answer_id(obj.get("relied_on")) else {}),
        **typed_endings(obj, read_entities),
    }


# ---------------------------------------------------------------------------
# What ends a case, and what it asks a person to do, as structure
# ---------------------------------------------------------------------------

ENTITY_ID_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
STATE_TOKEN_RE = re.compile(r"^[a-z0-9_]{1,32}$")
SERVICE_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
# The states each domain can be in that a case may name as its ending.
# Any other domain takes any token; these are the ones whose words a run
# translates ("closed" is `off` on a door contact).
DOMAIN_STATES = {
    "binary_sensor": ("on", "off"),
    "lock": ("locked", "unlocked", "open", "jammed"),
    "cover": ("open", "closed"),
    "switch": ("on", "off"), "light": ("on", "off"), "fan": ("on", "off"),
    "input_boolean": ("on", "off"),
    "alarm_control_panel": ("disarmed", "armed_home", "armed_away",
                            "armed_night", "armed_vacation",
                            "armed_custom_bypass"),
}
# What an action leaves its entity reading, where it leaves one state.
# Any other action (a toggle, a press, a restart) is seen as a change.
SERVICE_RESULT = {
    "turn_on": "on", "turn_off": "off", "lock": "locked",
    "unlock": "unlocked", "open": "open", "open_cover": "open",
    "close_cover": "closed",
}


def _typed_entity(raw, known) -> str:
    eid = str(raw or "").strip().lower()
    if not ENTITY_ID_RE.match(eid):
        return ""
    if known is not None and eid not in {str(e) for e in known}:
        return ""
    return eid


def typed_endings(obj, read_entities=None) -> dict:
    """``clears_when`` and ``asks_for`` off a reply, each only when it is
    well formed and about an entity the run read (#2042, #2048). One that
    is not is left off — the case still stands, it just does not end or get
    looked at again by itself."""
    out: dict = {}
    if not isinstance(obj, dict):
        return out
    clears = obj.get("clears_when")
    if isinstance(clears, dict):
        eid = _typed_entity(clears.get("entity"), read_entities)
        state = str(clears.get("state") or "").strip().lower()
        allowed = DOMAIN_STATES.get(eid.split(".", 1)[0]) if eid else None
        if (eid and STATE_TOKEN_RE.match(state)
                and (allowed is None or state in allowed)):
            out["clears_when"] = {"entity_id": eid, "state": state}
    asks = obj.get("asks_for")
    if isinstance(asks, dict):
        eid = _typed_entity(asks.get("entity"), read_entities)
        service = str(asks.get("service") or "").strip().lower()
        if (eid and SERVICE_RE.match(service)
                and service.split(".", 1)[0] in (eid.split(".", 1)[0],
                                                 "homeassistant")):
            out["asks_for"] = {"entity_id": eid, "service": service}
    ends = _ends_at(obj.get("ends_at"))
    if ends:
        out["event_ends"] = ends
    return out


# How far ahead an event's end may be (#2439): a print or a job, not a
# season. Further than this is not the kind of end this field is for.
ENDS_AT_MAX_S = 3 * 86400


def _ends_at(value, now: float | None = None) -> int:
    """A reply's ``ends_at`` ("YYYY-MM-DDTHH:MM", the house's local time,
    or with an offset) as epoch seconds, or 0. One already past is kept:
    the event is over, and the card is cleared on the next pass."""
    raw = str(value or "").strip()
    if not raw or len(raw) > 40:
        return 0
    try:
        when = dt.datetime.fromisoformat(raw)
    except ValueError:
        return 0
    if when.tzinfo is None:
        try:
            import baselines  # noqa: PLC0415 — the house's zone, one answer
            when = when.replace(tzinfo=baselines.house_timezone()[0])
        except Exception:  # noqa: BLE001 — the process's zone stands in
            pass
    try:
        stamp = when.timestamp()
    except (OverflowError, OSError, ValueError):
        return 0
    now = time.time() if now is None else float(now)
    if not (now - 86400 <= stamp <= now + ENDS_AT_MAX_S):
        return 0
    return int(stamp)


def step_taken(series, since: float, service: str
               ) -> tuple[float, str] | None:
    """``(when, state)``: the first change in ``series`` (raw history rows
    ``[[stamp, state], ...]``) after ``since`` that is the step a row asked
    for — the state ``service`` leaves its entity in, or any real change
    for an action that leaves none (a toggle, a press). None when the
    history shows no such change (#2042)."""
    want = service_result(service)
    for when, state in _points(series):
        if when <= since or state in ("", "unavailable", "unknown"):
            continue
        if not want or state == want:
            return when, state
    return None


def taken_line(row: dict) -> str:
    """What a re-look is told when the step its row asked for was taken
    (#2042): the step, when, and that it is now judged again — over, or
    rewritten to say the step did not help, with the next step."""
    asks = row.get("asks_for") if isinstance(row, dict) else None
    taken = row.get("asks_taken") if isinstance(row, dict) else None
    if not isinstance(asks, dict) or not isinstance(taken, dict):
        return ""
    import numfmt  # noqa: PLC0415 — a leaf
    when = numfmt.moment(float(taken.get("at") or 0))
    state = str(taken.get("state") or "")
    return ("THE STEP IT ASKED FOR WAS TAKEN — Home Assistant's history shows "
            f"{asks.get('entity_id')} {asks.get('service')}"
            + (f" (it read {state})" if state else "")
            + (f" at {when}" if when else "") + ". Read whether the problem "
            "is still there now. If it is over, dismiss the row and say so. "
            "If it is not, rewrite it: the detail says the step was taken and "
            "did not help, and \"fix\" is the NEXT step — never the same one "
            "again.")


def service_result(service: str) -> str:
    """The state ``service`` leaves its entity in, or "" for an action
    that is seen only as a change (a toggle, a press)."""
    return SERVICE_RESULT.get(str(service or "").partition(".")[2], "")


# A temperature written as a figure and its unit: "-4 °F", "−20°C", "4 ℉".
# The degree sign (or the one-glyph unit) is required, so "4 F" and a bare
# "F" are never read as one.
_TEMPERATURE_RE = re.compile(
    r"(?<![\w.])(?P<n>[-−+]?\d+(?:\.\d+)?)\s?(?P<u>°\s?[CF]|℃|℉)(?![A-Za-z])")
# How far a figure said in the house's unit may sit from the exact
# conversion and still be the same figure, rounded the way people round:
# to a whole degree, to the nearest 5 past 50 and to the nearest 10 past
# 150 ("400 °F (200 °C)"). A freezer's -4 °F is −20 °C, never −15 °C.
_ROUNDED_TO = ((50.0, 0.6), (150.0, 2.6), (math.inf, 5.1))
# The fields of a case a person reads.
_SHOWN_FIELDS = ("claim", "text", "detail", "fix", "todo_text",
                 "memory_hint")


def _temperatures(text: str) -> list[tuple[re.Match, float, str]]:
    import numfmt  # noqa: PLC0415 — a leaf
    return [(m, float(m.group("n").replace("−", "-")),
             numfmt.temperature_unit(m.group("u").replace(" ", "")))
            for m in _TEMPERATURE_RE.finditer(text)]


def _same_figure(a: tuple, b: tuple) -> bool:
    """Whether two written temperatures are one figure in two units, as a
    reading or as a difference."""
    import numfmt  # noqa: PLC0415
    (_, n, unit), (_, there, want) = a, b
    for delta in (False, True):
        exact = float(numfmt.in_unit(n, unit, want, delta=delta)[0])
        within = next(t for top, t in _ROUNDED_TO if abs(exact) < top)
        if abs(exact - there) <= within:
            return True
    return False


def foreign_temperature(case: dict, house: str) -> str:
    """Why a case is refused for stating a temperature in a unit other than
    the house's (#2046), or "".

    Every reading a look is handed carries the house's figure (a row's
    ``u``, a tool's ``in_house_unit``), so a figure a person would read in
    the other unit is one the look compared in a unit the house does not
    use: a °F freezer probe's -4 set beside a -15 °C target made a cold
    freezer a warm one. Decided from the unit written on each figure and
    Home Assistant's own unit system, never from what the words say. A
    figure the same field also gives in the house's unit, anywhere in it
    and rounded as people round (`_ROUNDED_TO`: "-4 °F (about −20 °C)",
    "68 °F, which is 20 °C", "400 °F (200 °C)"), is said in the house's
    unit and passes. With no house unit known nothing is refused, as
    nothing is converted."""
    import numfmt  # noqa: PLC0415
    house = numfmt.temperature_unit(house)
    if not house or not isinstance(case, dict):
        return ""
    texts = [str(case.get(k) or "") for k in _SHOWN_FIELDS]
    texts += [str(a.get(k) or "") for a in case.get("actions") or []
              if isinstance(a, dict) for k in ("label", "detail")]
    for text in texts:
        figures = _temperatures(text)
        said = [f for f in figures if f[2] == house]
        for fig in figures:
            if not fig[2] or fig[2] == house:
                continue
            if not any(_same_figure(fig, other) for other in said):
                return (f"It gave {fig[0].group(0).strip()} in a house that "
                        f"reads temperatures in {house}, so the comparison "
                        "it drew was not made in the house's unit.")
    return ""


def case_readings(case: dict, live, unit_of) -> dict[str, tuple[float, str]]:
    """``{entity: (recorded reading, the sensor's own unit)}`` for each
    temperature entity a case names (its own, its subject, its evidence
    rows'), off the live readings brAIn keeps (``live``) and the unit each
    sensor declares (``unit_of``). One with no reading is left out."""
    import numfmt  # noqa: PLC0415
    ids = [str(case.get(k) or "") for k in ("entity_id", "subject")]
    ids += [str(ev.get("entity") or "") for ev in case.get("evidence") or ()
            if isinstance(ev, dict)]
    out: dict[str, tuple[float, str]] = {}
    for eid in ids:
        if "." not in eid or eid in out:
            continue
        unit = str(unit_of(eid) or "")
        value = live(eid)
        if value is None or not numfmt.temperature_unit(unit):
            continue
        try:
            out[eid] = (float(value), unit)
        except (TypeError, ValueError):
            continue
    return out


# The recorded reading written back as a figure: as the sensor gives it,
# to the precision a person writes (#2410).
_READING_SLACK = 0.05


# The one shape a figure is positively a reading in (#2410 review): what
# a thing reads, is or reached, said right before the figure, and nothing
# after it that makes it a change, a rate or a difference, or a figure
# already given in the other unit beside it. Everything else ("up 5 °F",
# "a 5 °F drop", "2 °F an hour", "5 °F colder") is left exactly as written,
# for `foreign_temperature` to judge.
_READING_BEFORE_RE = re.compile(
    r"\b(?:reads|reading|read|reached|reaches|showed|shows|is|was|at|"
    r"now)\s+(?:about\s+|around\s+|roughly\s+)?$", re.I)
_CHANGE_AFTER_RE = re.compile(
    r"^\s*(?:\(|/|per\b|an?\s+(?:hour|day|minute|night|week)\b|"
    r"(?:colder|warmer|higher|lower|more|less|above|below|over|under|"
    r"drop|rise|change|difference|swing)\b)", re.I)


def _absolute_reading(text: str, m: re.Match) -> bool:
    """Whether a written temperature is in the reading shape above."""
    return bool(_READING_BEFORE_RE.search(text[max(0, m.start() - 40):m.start()])
                and not _CHANGE_AFTER_RE.match(text[m.end():]))


# A figure with no unit after it, read only where it is in the reading shape
# and IS a sensor's recorded reading ("reads -4 and is warmer than …").
_BARE_FIGURE_RE = re.compile(
    r"(?<![\w.:/−-])[-−+]?\d+(?:\.\d+)?(?![\w.:/]|\s?(?:°|℃|℉|%))")


def _a_change(text: str, m: re.Match) -> bool:
    """Whether a written temperature is a change, a rate or a difference
    ("3 °C above", "a 3 °C rise", "2 °C/h") by what follows it: never a
    line a reading is compared with. A figure paired with its other unit
    ("-15 °C (5 °F)") is still a level."""
    after = text[m.end():]
    return (bool(_CHANGE_AFTER_RE.match(after))
            and not after.lstrip().startswith("("))


def _compared_across_units(text: str, foreign, house: str) -> str:
    """Why a field is refused for setting a sensor's own figure beside a
    figure in the house's unit when the comparison comes out the other way
    round once the reading is converted, or "".

    A °F freezer probe's "reads -4 °F" (or a bare "reads -4") beside a
    "-15 °C" target was filed as a warm freezer: the reading is −20 °C, and
    putting it in the house's unit afterwards left the conclusion drawn
    from -4. Decided by arithmetic, never by the words between: a recorded
    reading in the reading shape (`_absolute_reading`), in its sensor's own
    unit or with none, and every figure in the house's unit that is neither
    that reading converted nor itself in the reading shape nor a change
    (`_a_change`: a line, a target, a limit, never "was at -18 °C
    yesterday" or "3 °C above"). When the raw figure and the converted one
    fall on opposite sides of such a figure, no wording of the comparison
    is right in both units."""
    import numfmt  # noqa: PLC0415
    if not text:
        return ""
    figures = _temperatures(text)
    raw: list[tuple[str, float, float]] = []
    spans = [(m.start(), m.end()) for m, _n, _u in figures]
    bare = [(m, float(m.group(0).replace("−", "-")), "")
            for m in _BARE_FIGURE_RE.finditer(text)
            if not any(a <= m.start() < b for a, b in spans)]
    for m, n, unit in figures + bare:
        if not _absolute_reading(text, m):
            continue
        for value, own in foreign:
            if unit in ("", own) and abs(n - value) <= _READING_SLACK:
                raw.append((m.group(0).strip(), n,
                            float(numfmt.in_unit(value, own, house)[0])))
                break
    if not raw:
        return ""
    for said, n, conv in raw:
        for m, t, unit in figures:
            if (unit != house or abs(t - conv) <= 0.6
                    or _absolute_reading(text, m) or _a_change(text, m)):
                continue
            if (n - t) * (conv - t) < 0:
                return (f"It set {said} beside {m.group(0).strip()}, but "
                        f"that reading is {numfmt.number(conv)}"
                        f"{numfmt.unit_text(house)}, so the comparison it "
                        "drew is the other way round.")
    return ""


def settle_readings(case: dict, readings: dict, house: str) -> tuple[dict, str]:
    """A case whose temperatures a person reads are put in the house's unit
    by code, from each sensor's own declared unit (#2410), and why it is
    refused, or "".

    One shape is rewritten, the one this can positively identify: a figure
    in the reading shape (`_absolute_reading`: "reads -4 °F", never a change
    or a rate) that IS a recorded reading in its sensor's own unit, which
    becomes the house's figure ("−20 °C"). The refusal below reads the same
    shape only. Every other figure is left exactly as written, for
    `foreign_temperature` to judge. And a figure written in the house's unit
    that is a sensor's own number under the wrong unit ("-4 °C" for that
    probe, which is −20 °C) disagrees with the recorded reading: refused,
    since every comparison drawn from it was made with the wrong figure."""
    import numfmt  # noqa: PLC0415
    house = numfmt.temperature_unit(house)
    if not house or not isinstance(case, dict) or not readings:
        return case, ""
    foreign = [(v, numfmt.temperature_unit(u)) for v, u in readings.values()
               if numfmt.temperature_unit(u) != house]
    if not foreign:
        return case, ""
    for key in _SHOWN_FIELDS:
        why = _compared_across_units(str(case.get(key) or ""), foreign, house)
        if why:
            return case, why
    out = dict(case)
    for key in _SHOWN_FIELDS:
        text = out.get(key)
        if not isinstance(text, str) or not text:
            continue
        pieces, last = [], 0
        for m, n, unit in _temperatures(text):
            if not _absolute_reading(text, m):
                continue
            for value, own in foreign:
                if abs(n - value) > _READING_SLACK:
                    continue
                if unit == own:
                    pieces.append(text[last:m.start()])
                    pieces.append(numfmt.temperature(value, own))
                    last = m.end()
                    break
                if unit == house and abs(float(numfmt.in_unit(
                        value, own, house)[0]) - n) > _READING_SLACK:
                    said = numfmt.number(value) + numfmt.unit_text(own)
                    return case, (
                        f"It gave {m.group(0).strip()} for a sensor that "
                        f"reads {said} ({numfmt.temperature(value, own)}), "
                        "so its figure disagrees with the recorded reading.")
        if pieces:
            out[key] = "".join(pieces) + text[last:]
    return out, ""


def evidence_reading(value: str, unit: str) -> str:
    """An evidence row's figure with its entity's unit, and a temperature
    in the house's too (#2046, `numfmt.reading`): a bare figure, or one
    written in the entity's own unit and nothing else ("-4", "-4 °F").
    Anything else (a range, a rate, a sentence) is left as written."""
    import numfmt  # noqa: PLC0415
    text = str(value or "").strip()
    bare = re.fullmatch(r"[-−+]?\d+(?:\.\d+)?", text)
    if not bare:
        figures = _temperatures(text)
        if not (len(figures) == 1 and figures[0][0].group(0) == text
                and figures[0][2] == numfmt.temperature_unit(unit)):
            return str(value or "")
    number = text.replace("−", "-")
    m = re.match(r"[-+]?\d+(?:\.\d+)?", number)
    return numfmt.reading(m.group(0), unit) if unit and m else str(value or "")


def safe_first(safe, detail) -> str:
    """``detail`` opening with the run's ``safe_now`` sentence (#1661): a
    finding whose look found nothing at risk says so first, and the same
    sentence later in the detail is not said twice."""
    safe = " ".join(str(safe or "").split())
    detail = str(detail or "").strip()
    if not safe:
        return detail
    if not safe.endswith((".", "!", "?")):
        safe += "."
    rest = [x for x in re.split(r"(?<=[.!?])\s+", detail)
            if x.strip() and x.strip().rstrip(".") != safe.rstrip(".")]
    return " ".join([safe, *rest]).strip()


# ---------------------------------------------------------------------------
# "It did not run" is a claim about the rule that runs it
# ---------------------------------------------------------------------------
#
# A case said the basement dehumidifier "hasn't run" while the house was
# damp, from the dehumidifier's state history and whichever humidity
# reading the run found — and the automation that drives it triggers on one
# sensor, not that one. "Should have run" is a claim about what runs the
# device, so it is grounded only when the reading the claim compares it with
# is one the device's own automations read (a trigger or a condition). A
# gate in code, after the case is parsed, because a prompt line asking the
# run to read the automation is a line a run can skip.

_DID_NOT_RUN_RE = re.compile(
    r"\b(?:has(?:n'?t| not)|did(?:n'?t| not)|never|failed to|was(?:n'?t| not)|"
    r"is(?:n'?t| not)|does(?:n'?t| not)|wo(?:n'?t|uld not))\s+"
    r"(?:been\s+)?(?:run|ran|running|turn(?:ed)?\s+on|turning\s+on|"
    r"c[ao]me\s+on|coming\s+on|start(?:ed)?|kick(?:ed)?\s+in|"
    r"activated?|switch(?:ed)?\s+on|cycled?)\b"
    r"|\bshould\s+have\s+(?:run|turned\s+on|come\s+on|started|kicked\s+in|"
    r"switched\s+on)\b"
    r"|\bstayed\s+off\b|\bnot\s+running\b"
    # Idle, standby and broken are the same claim in a power reading's
    # words: "it sat idle", "it drew only standby power", "may be broken".
    r"|\b(?:been|is|was|sat|sitting|stayed|remain(?:ed|s)?|went|gone)\s+idle\b(?!-)"
    r"|\bstopped\s+(?:running|working)\b"
    r"|\b(?:drew|drawn|drawing|draws?)\s+(?:only\s+)?(?:no|standby)\s+power\b"
    r"|\b(?:is|was|may\s+be|might\s+be|seems|looks|appears)\s+"
    r"(?:to\s+be\s+)?broken\b", re.I)
_ENTITY_IN_WORDS_RE = re.compile(r"\b([a-z_]+)\.([a-z0-9_]+)\b")
# What a claim may compare an actuator with: a reading.
READING_DOMAINS = frozenset({"sensor", "binary_sensor", "weather"})


def drivers_of(automations, house) -> dict[str, list[dict]]:
    """``{actuator: [{"alias", "reads"}]}`` — every automation that acts on
    an entity, with the entities its triggers and conditions read.

    ``automations`` is the checks snapshot's list of automation configs and
    ``house`` its `checks._util.House` (for `entity_refs`, which knows a
    template's references from a service name). Pure over what it is given.
    """
    import shadow  # noqa: PLC0415 — panel-local, a leaf

    out: dict[str, list[dict]] = {}
    for cfg in automations or ():
        if not isinstance(cfg, dict):
            continue
        acts: set[str] = set()
        for call in shadow.would_do(cfg):
            acts.update(str(e) for e in call.get("entity_id") or ())
        if not acts:
            continue
        conditions = cfg.get("conditions", cfg.get("condition"))
        reads = set(house.entity_refs(shadow.triggers_of(cfg)))
        if conditions:
            reads |= set(house.entity_refs(conditions))
        alias = str(cfg.get("alias") or cfg.get("id") or "an automation")[:80]
        # What starts it, as bounds a reading can be held against
        # (`not_due`): None where a time, a state or an event can also.
        trig, cond = shadow.bounds_of(cfg)
        for eid in sorted(acts):
            out.setdefault(eid, []).append({
                "alias": alias, "reads": sorted(reads - acts),
                "starts": shadow.starts(cfg, eid),
                "trigger_bounds": trig, "condition_bounds": cond})
    return out


# What an automation holds a temperature or a humidity with, by kind of
# entity. A lamp or a siren it turns on at a limit is an alarm.
CONTROL_DOMAINS = frozenset({"switch", "climate", "fan", "humidifier",
                             "water_heater"})


def controllers_of(automations, house) -> dict[str, list[dict]]:
    """``{sensor: [{"alias", "rule", "limit", "acts"}]}`` — `drivers_of`
    read from the sensor's side: the limits an automation compares it with
    (`shadow.limits_in`: a number, or the helper holding one), the
    automation's own entity, and what it switches when one is crossed."""
    import shadow  # noqa: PLC0415 — panel-local, a leaf

    real = {str(r.get("id")): str(r.get("entity_id"))
            for r in house.entities if r.get("id") and r.get("entity_id")}
    on_device: dict[str, list[str]] = {}
    for r in house.entities:
        if r.get("device_id") and r.get("entity_id"):
            on_device.setdefault(str(r["device_id"]), []).append(
                str(r["entity_id"]))
    out: dict[str, list[dict]] = {}
    for cfg in automations or ():
        if not isinstance(cfg, dict):
            continue
        limits = shadow.limits_in(cfg, real)
        if not limits:
            continue
        acts: set[str] = set()
        for call in shadow.would_do(cfg):
            domain = str(call.get("service") or "").split(".", 1)[0]
            found = [real.get(str(e), str(e))
                     for e in call.get("entity_id") or ()]
            if not found:
                named = call.get("device_id") or ()
                found = [e for d in ([named] if isinstance(named, str)
                                     else named)
                         for e in on_device.get(str(d), ())
                         if e.startswith(f"{domain}.")]
            acts.update(e for e in found
                        if e.split(".", 1)[0] in CONTROL_DOMAINS)
        if not acts:
            continue
        rule = house.automation_entity(str(cfg.get("id") or ""))
        alias = str(cfg.get("alias") or cfg.get("id") or "an automation")[:80]
        for sensor, held_to in limits:
            out.setdefault(sensor, []).append({
                "alias": alias, "rule": rule, "limit": held_to,
                "acts": sorted(acts)})
    return out


def device_aliases(drivers: dict, house) -> dict[str, str]:
    """``{entity: actuator}`` for the other entities on a driven device —
    the plug's power sensor is how a claim about the plug is usually
    worded, so a claim naming it is a claim about what the plug runs."""
    out: dict[str, str] = {}
    for actuator in sorted(drivers or ()):
        for sib in house.siblings(actuator):
            if sib not in drivers and sib not in out:
                out[sib] = actuator
    return out


def not_due(case: dict, drivers: dict, value_of, aliases=None,
            unit_of=None) -> str:
    """Why a "not running" claim is about a machine that is not due, or "".

    The claim says a device is not running (idle, at standby, did not
    turn on); it names a device some automation starts — or another
    entity on its device; and EVERY rule that starts it is waiting on a
    numeric trigger or condition whose sensor reads on the wrong side of
    its bound now. Then idle is the rule working, and nothing is filed.
    A reading nobody could read never holds, and neither does a rule a
    time, a state or an event can start. ``unit_of(entity)`` is the unit
    its bound and its reading are in, said beside both (#2046).
    """
    import numfmt  # noqa: PLC0415 — a leaf
    import shadow  # noqa: PLC0415 — panel-local, a leaf

    if not isinstance(case, dict) or not drivers:
        return ""
    words = " ".join(str(case.get(k) or "") for k in ("claim", "text",
                                                       "detail"))
    if not _DID_NOT_RUN_RE.search(words):
        return ""
    aliases = aliases or {}
    named: list[str] = []
    seen: dict[str, list[float]] = {}
    evidence = [r for r in case.get("evidence") or () if isinstance(r, dict)]
    for row in evidence:
        found = re.search(r"-?\d+(?:\.\d+)?", str(row.get("value") or ""))
        if found:
            seen.setdefault(str(row.get("entity") or ""), []).append(
                float(found.group(0)))
    for eid in ([str(case.get("entity_id") or "")]
                + [str(r.get("entity") or "") for r in evidence]
                + [m.group(0) for m in _ENTITY_IN_WORDS_RE.finditer(words)]):
        actuator = eid if drivers.get(eid) else aliases.get(eid, "")
        if actuator and actuator not in named:
            named.append(actuator)
    said = []
    for actuator in named:
        rules = [r for r in drivers[actuator] if r.get("starts")]
        if not rules:
            continue
        held = [(r, shadow.waiting(r.get("trigger_bounds"),
                                   r.get("condition_bounds"), value_of, seen))
                for r in rules]
        if not all(bounds for _r, bounds in held):
            return ""
        for rule, bounds in held:
            bits = []
            for b in bounds[:2]:
                now = value_of(b["entity"])
                unit = str((unit_of or (lambda _e: ""))(b["entity"]) or "")
                side = (f"above {numfmt.reading(b['above'], unit)}"
                        if b.get("above") not in (None, "")
                        else f"below {numfmt.reading(b['below'], unit)}")
                bits.append(f"{b['entity']} {side}, and it reads "
                            + (numfmt.reading(float(now), unit)
                               if isinstance(now, (int, float))
                               else "otherwise"))
            said.append(f"{actuator} is started by “{rule['alias']}” when "
                        + "; ".join(bits))
    if not said:
        return ""
    return textclip.clip("; ".join(said) + " — so it is not due to run",
                         MAX_WHY)


# The reads that are a MEASUREMENT of this house rather than a reading of
# it: what is normal here, a room's physics, a machine by its own
# thresholds, the house's and a door's rhythm, a habit, an automation
# replayed or its trace. While the household's record stands brAIn's own
# reports down (`rule_record.resident_stand_down`), a case is filed only
# when its run called one of these (#577, #824, #853).
MEASURED_TOOLS = frozenset({
    "get_baseline", "what_is_normal", "room_physics", "appliance_status",
    "house_rhythm", "door_habits", "habits", "get_house_model",
    "simulate_automation", "get_automation_trace"})


def read_a_measurement(tools) -> bool:
    """Whether a run's tool calls include a measurement (above). ``tools``
    is `conversations.tool_reads`' names, MCP-prefixed or not; None (the
    transcript could not be read) is no measurement shown."""
    return any(str(name).rsplit("__", 1)[-1] in MEASURED_TOOLS
               for name in tools or ())


# ---------------------------------------------------------------------------
# A reading is judged against what THIS entity usually reads
# ---------------------------------------------------------------------------
#
# A case warned that a freezer probe was too warm from its raw readings and
# a generic freezer target, and the probe reads that every day: it sits by
# the door. A claim that a number is wrong is a claim about where the number
# usually is, so a problem filed about a measured entity is read against its
# own band (`baselines.deviation`, the figure `what_is_normal` gives a run)
# in code, after the case is parsed. What is judged is what the house
# recorded (the entity's hourly means over the last day, the same measure
# its band is built from, and its reading now), never the figures in the
# case's own words: those can be a generic target as easily as a reading.

# How many of its own spreads a reading may sit from its usual before it is
# outside its usual range. The bar a sub-threshold reading is first offered
# to the look at (`server.MEASURED_SPREADS` reads this), so "inside its
# usual range" here and "not worth a line in a batch" there are one bar.
USUAL_SPREADS = 3.0
# The recorded hours a case is read over: an excursion overnight is still
# filed in the morning, after the reading has come back.
USUAL_HOURS = 24
# A reading that has not changed for this long is not judged by its band:
# a stuck or silent sensor reads its last, ordinary value, and "it stopped
# changing" is the claim then, which the band cannot answer.
USUAL_FRESH_S = 3 * 3600.0
# A drift this far along widens the band it drifts through
# (`checks.baseline.DRIFT_SPREADS`, `baselines.trend`): the band no longer
# says what is usual, so it refuses nothing.
USUAL_DRIFT_SPREADS = 4.0
# How many entities one case is read against.
USUAL_MAX_ENTITIES = 3
_FIGURE_RE = re.compile(r"\d")


def usual_entities(case: dict, subject: str) -> list[str]:
    """The entities a case is read against, before anything is fetched:
    ``subject`` (the one it is about) and each entity its evidence cites a
    figure for, in that order."""
    out = [subject] if subject else []
    for row in (case or {}).get("evidence") or ():
        if isinstance(row, dict) and row.get("entity") \
                and _FIGURE_RE.search(str(row.get("value") or "")):
            out.append(str(row["entity"]))
    return list(dict.fromkeys(out))[:USUAL_MAX_ENTITIES]


def _judged(reading: float, baseline: dict, bucket: int) -> dict | None:
    """One reading against the entity's whole history AND its hour of the
    week: outside only when it is outside both (a reading inside either is
    one this entity gives). None when the band cannot say."""
    import baselines  # noqa: PLC0415 — the one deviation, read lazily

    overall = baselines.deviation(reading, {"overall": baseline.get("overall")},
                                  bucket)
    hourly = baselines.deviation(reading, baseline, bucket)
    if overall is None or hourly is None:
        return None
    return {**overall, "outside": (abs(overall["sigmas"]) >= USUAL_SPREADS
                                   and abs(hourly["sigmas"]) >= USUAL_SPREADS)}


def against_usual(case: dict, judged: list[dict], tz, now: float
                  ) -> tuple[str, dict]:
    """``(why, case)``: why a problem about a measured entity is not filed
    because what the house recorded is inside the entity's own usual range,
    or "" with the case as it is filed — carrying, per entity, that range
    and how far outside it the worst reading was.

    ``judged`` is one dict per entity of `usual_entities` that has a band:
    ``entity``, ``name``, ``unit``, ``baseline`` (its baseline store entry),
    ``hours`` (its hourly means over `USUAL_HOURS`, `baselines.fetch_hourly`
    rows, or None when the recorder did not answer), ``live`` (its reading
    now, or None) and ``fresh`` (whether it changed within
    `USUAL_FRESH_S`). The range is cited whatever the answer. A case is
    refused only when its evidence cites a figure for one of them and every
    one was read and is inside: hours recorded and a fresh reading now. So a
    stuck or silent sensor, one the recorder or Core did not answer for, or
    an entity whose band a drift has widened is never refused by it.
    """
    if (not isinstance(case, dict) or case.get("kind", "problem") != "problem"
            or not judged):
        return "", case
    import baselines  # noqa: PLC0415
    import numfmt  # noqa: PLC0415

    cited = set(usual_entities(case, ""))
    rows: list[dict] = []
    refusable = bool(cited & {str(j.get("entity") or "") for j in judged})
    inside_said: list[str] = []
    for j in judged:
        entity = str(j.get("entity") or "")
        baseline = j.get("baseline")
        if not entity or not isinstance(baseline, dict):
            refusable = False
            continue
        moved = baseline.get("trend") or {}
        if (moved.get("consistent")
                and abs(moved.get("spreads") or 0.0) >= USUAL_DRIFT_SPREADS):
            refusable = False
            continue
        unit = str(j.get("unit") or baseline.get("unit") or "")
        name = str(j.get("name") or entity)
        hours = j.get("hours")
        live = j.get("live")
        readings: list[tuple[float, int, str]] = []
        for h in hours if isinstance(hours, list) else ():
            mean, start = (h or {}).get("mean"), (h or {}).get("start")
            if isinstance(mean, (int, float)) and isinstance(start, (int, float)) \
                    and now - start <= USUAL_HOURS * 3600 + 3600:
                hour = dt.datetime.fromtimestamp(start, tz).hour
                at = numfmt.house_clock(hour, 0)
                readings.append((float(mean), baselines.hour_of_week(start, tz),
                                 f"the hour from {at}"))
        if isinstance(live, (int, float)):
            readings.append((float(live), baselines.hour_of_week(now, tz),
                             "now"))
        verdicts = [(v, when) for v, bucket, when in readings
                    for v in [_judged(v, baseline, bucket)] if v is not None]
        overall = baselines.deviation(0.0, {"overall": baseline.get("overall")},
                                      0)
        if overall is None or not verdicts:
            refusable = False
            continue
        centre, spread = overall["median"], overall["spread"]
        low = numfmt.quantity(centre - USUAL_SPREADS * spread, unit)
        high = numfmt.quantity(centre + USUAL_SPREADS * spread, unit)
        outside = [(v, when) for v, when in verdicts if v["outside"]]
        if outside:
            refusable = False
            worst, when = max(outside, key=lambda vw: abs(vw[0]["sigmas"]))
            side = "above" if worst["sigmas"] > 0 else "below"
            # A difference: converted without the offset (#1901), or 5 °F
            # off its usual read as −15 °C in a °C house.
            far = numfmt.quantity(abs(worst["value"] - centre), unit,
                                  delta=True)
            rows.append({"entity": entity,
                         "value": (f"{numfmt.quantity(worst['value'], unit)}, "
                                   f"{far} {side} its usual "
                                   f"{numfmt.quantity(centre, unit)} "
                                   f"(usually {low} to {high})"),
                         "when": when})
            continue
        recorded = isinstance(hours, list) and bool(hours)
        if not (recorded and j.get("fresh") and isinstance(live, (int, float))):
            # Not judged by its band (stuck, silent, or not read), but the
            # band is still what the reader weighs the figures by.
            refusable = False
        said = ("what it recorded over the last day is inside that"
                if recorded else
                f"it reads {numfmt.quantity(live, unit)} now, inside that"
                if isinstance(live, (int, float)) else "")
        rows.append({"entity": entity,
                     "value": f"usually {low} to {high}"
                              + (f"; {said}" if said else ""),
                     "when": "against what it has read over the last weeks"})
        if isinstance(live, (int, float)):
            inside_said.append(f"{name} reads {numfmt.quantity(live, unit)}, "
                               f"inside its own usual range of {low} to "
                               f"{high}")
    if refusable and inside_said:
        return textclip.clip("; ".join(inside_said) + ", so the reading is "
                             "normal for it", MAX_WHY), case
    if not rows:
        return "", case
    return "", {**case, "evidence": [*(case.get("evidence") or []), *rows]}


# How a case's prose is cut into sentences for `leave_out_settled`: after a
# full stop, a question or an exclamation mark followed by a space, so a
# reading such as 21.5 stays whole.
_SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+")
# A name shorter than this is not matched in prose ("TV" is in too many
# words' company); the entity id still is.
SETTLED_NAME_MIN = 3


def _names_any(text: str, words) -> bool:
    low = str(text or "").lower()
    return any(re.search(r"(?<![\w.])" + re.escape(w) + r"(?![\w])", low)
               for w in words)


def leave_out_settled(case: dict, subject: str, settled: dict,
                      names: dict | None = None) -> tuple[dict, str]:
    """``(case, why)``: the case with every mention of a device the owner
    has settled left out, and ``why`` non-empty when nothing can be left
    of it (#1132).

    ``settled`` is ``{entity_id: what the owner said}`` for every entity of
    a device the household called finished with or broken, or asked brAIn
    to stop watching (the caller reads the stored answers, extends them to
    the device's other entities and applies the floors); ``names`` is
    ``{entity_id: [the names a person reads for it]}``. Read off the case's
    structure, never off the household's words:

    * a case about a settled device — the signal's subject, the case's own
      entity, or a claim that names it — is refused with the owner's words;
    * an evidence row on one is dropped, and a case whose every evidence
      row was one is refused (it rested on nothing else);
    * a sentence of the detail, the fix or the To Do line that names one
      is left out, so "Knob 1 has been silent for nine days" is not said
      beside a repeater the owner did not answer about.

    The case returned carries ``left_out``, the names it dropped, for the
    caller's trail entry.
    """
    if not isinstance(case, dict) or not settled:
        return case, ""
    names = names or {}
    own = [e for e in (str(subject or ""), str(case.get("entity_id") or ""))
           if e]
    for eid in own:
        if eid in settled:
            return case, textclip.clip(
                f"{eid} is a device the owner has settled "
                f"({settled[eid]})", MAX_WHY)
    words: dict[str, list[str]] = {}
    for eid in settled:
        said = [eid.lower()] + [
            str(n).strip().lower() for n in names.get(eid) or ()
            if len(str(n).strip()) >= SETTLED_NAME_MIN]
        words[eid] = list(dict.fromkeys(said))
    every = [w for ws in words.values() for w in ws]
    claim = " ".join(str(case.get(k) or "") for k in ("claim", "text"))
    for eid, ws in words.items():
        if _names_any(claim, ws):
            return case, textclip.clip(
                f"the report is about {eid}, a device the owner has settled "
                f"({settled[eid]})", MAX_WHY)
    out = dict(case)
    left: list[str] = []
    evidence = [r for r in case.get("evidence") or () if isinstance(r, dict)]
    kept = [r for r in evidence if str(r.get("entity") or "") not in settled]
    if evidence and not kept:
        eid = str(evidence[0].get("entity") or "")
        return case, textclip.clip(
            f"every reading it rests on is from {eid}, a device the owner "
            f"has settled ({settled.get(eid, '')})", MAX_WHY)
    if len(kept) != len(evidence):
        out["evidence"] = kept
        left += [str(r.get("entity") or "") for r in evidence if r not in kept]
    for key in ("detail", "fix", "todo_text"):
        text = str(case.get(key) or "")
        if not text or not _names_any(text, every):
            continue
        parts = [p for p in _SENTENCE_END_RE.split(text) if p.strip()]
        keep = [p for p in parts if not _names_any(p, every)]
        out[key] = " ".join(keep).strip()
        left += [eid for eid, ws in words.items()
                 if any(_names_any(p, ws) for p in parts if p not in keep)]
    if left:
        out["left_out"] = sorted(set(left))
    return out, ""


def set_aside_broken(batch: list[dict], verdicts: dict[int, dict],
                     faulty: dict, *, device_class=None, protected=None,
                     note=None) -> dict[int, dict]:
    """``verdicts`` with every signal about a sensor the household called
    broken set to ``ignore`` (#701): the look may read what was said, and
    nothing it concludes about that sensor's readings goes further — no
    watch, no investigation, no case.

    Through the one helper every reader shares (`corrections.
    broken_answer`): a signal on a never-ignore floor (`never_ignore`: a
    leak, smoke, a safety or protected flag) keeps its verdict before the
    answer is read, the helper's own floors keep a leak or smoke sensor, a
    lock, an alarm and the protected list, and every signal set aside
    leaves a decision trail entry. A row a rule already filed
    (``finding_ts``) keeps its verdict: its check answers for it."""
    out = dict(verdicts or {})
    if not faulty:
        return out
    import corrections  # noqa: PLC0415 — it imports the stores
    for idx, sig in enumerate(batch or [], 1):
        subject = str(sig.get("subject") or "")
        if sig.get("finding_ts") or never_ignore(sig)[0] or not subject:
            continue
        answer = out.get(idx) or {}
        if answer.get("verdict") == "ignore":
            continue
        source = str(sig.get("source") or "")
        check = source.split(":", 1)[1] if source.startswith("check:") \
            else "resident"
        said = corrections.broken_answer(
            subject, check, faulty=faulty,
            device_class=device_class(subject) if device_class else "",
            protected=protected, note=note)
        if said:
            # A typed answer's sentence says what was said (no longer in
            # use, left out); a reason in the owner's words is "broken".
            why = (said if corrections.is_typed_reason(said)
                   else f"You said this sensor is broken ({said}).")
            out[idx] = {"verdict": "ignore", "forced": True,
                        "why": textclip.shorten(why, MAX_WHY)}
    return out


def ungrounded_did_not_run(case: dict, drivers: dict) -> str:
    """Why a "did not run" case is not grounded, or "" when it is (or when
    it is not that kind of claim).

    The claim (its title or detail) has to say a device did not run, the
    case has to name a device some automation drives and a reading beside
    it, and NONE of the readings may be anything those automations read.
    A device nothing drives, or a claim that compares it with no reading,
    is left alone: there is no rule to read it against.
    """
    if not isinstance(case, dict) or not drivers:
        return ""
    words = " ".join(str(case.get(k) or "") for k in ("claim", "text",
                                                       "detail"))
    if not _DID_NOT_RUN_RE.search(words):
        return ""
    named: list[str] = []
    for eid in ([str(case.get("entity_id") or "")]
                + [str(r.get("entity") or "") for r in case.get("evidence") or ()
                   if isinstance(r, dict)]
                + [m.group(0) for m in _ENTITY_IN_WORDS_RE.finditer(words)]):
        if "." in eid and eid not in named:
            named.append(eid)
    actuators = [e for e in named if drivers.get(e)]
    if not actuators:
        return ""
    readings = [e for e in named if e not in actuators
                and e.split(".", 1)[0] in READING_DOMAINS]
    if not readings:
        return ""
    rules = [r for a in actuators for r in drivers[a]]
    watched = {e for r in rules for e in r.get("reads") or ()}
    if any(e in watched for e in readings):
        return ""
    by = "; ".join(
        f"“{r['alias']}” reads " + (", ".join(r.get("reads") or ()) or
                                    "no entity")
        for r in rules[:3])
    return textclip.clip(
        f"{', '.join(actuators)} is run by {by} — the claim compares it with "
        f"{', '.join(readings)}, which none of them reads", MAX_WHY)

def _points(series) -> list[tuple[float, str]]:
    """Raw history rows ``[[stamp, state], ...]`` as ``(epoch, state)``,
    oldest first; rows that will not read are dropped."""
    out = []
    for row in series or ():
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        stamp = row[0]
        if isinstance(stamp, (int, float)) and not isinstance(stamp, bool):
            ts = float(stamp)
        else:
            try:
                when = dt.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
            except ValueError:
                continue
            if when.tzinfo is None:
                when = when.replace(tzinfo=dt.timezone.utc)
            ts = when.timestamp()
        out.append((ts, str(row[1] if row[1] is not None else "")))
    out.sort(key=lambda p: p[0])
    return out



# A stated "open for 70 minutes" about a door, a gate or a cover (#580).
_OPEN_FOR_RE = re.compile(
    r"\bopen(?:ed)?\s+(?:for\s+)?(?:about\s+|around\s+|roughly\s+|over\s+|"
    r"nearly\s+|almost\s+|more\s+than\s+|at\s+least\s+)?"
    r"(?P<n>\d+(?:\.\d+)?)\s*(?P<unit>minutes?|mins?|hours?|hrs?)\b", re.I)
_CLOSURE_DOMAINS = ("cover", "binary_sensor", "lock")
# The binary sensors that ARE a door, a window or a gate. A motion or an
# occupancy sensor beside the door in a case's evidence is not the thing
# whose open time the claim states, and read as one it refused "the patio
# door has been open 40 minutes" from the hall motion sensor's six.
DOOR_CLASSES = frozenset({"door", "window", "garage_door", "opening", "gate"})
_OPEN_WORDS = frozenset({"on", "open", "opening", "unlocked"})
_SHUT_WORDS = frozenset({"off", "closed", "closing", "locked"})
# How far a stated duration may be from the history before it is wrong.
OPEN_TOLERANCE_MIN = 5.0


def stated_open(case: dict, device_class=None) -> tuple[float, list[str]] | None:
    """``(minutes, [closure entities])`` for a case that says how long a
    door or cover has been open, or None. The entities are the case's own
    and its evidence's, in that order, of a domain a closure can be: every
    cover and lock, and a binary sensor whose class (``device_class(eid)``,
    the registry's word) is one of `DOOR_CLASSES`. A binary sensor whose
    class is known and is not a door is left out; one nobody classed is
    kept, because the history, not the name, then says what it is."""
    if not isinstance(case, dict):
        return None
    words = " ".join(str(case.get(k) or "") for k in ("claim", "text",
                                                       "detail"))
    m = _OPEN_FOR_RE.search(words)
    if not m:
        return None
    minutes = float(m.group("n")) * (60.0 if m.group("unit").lower()
                                     .startswith("h") else 1.0)
    ents = []
    for eid in ([str(case.get("entity_id") or "")]
                + [str(r.get("entity") or "") for r in case.get("evidence") or ()
                   if isinstance(r, dict)]
                + [e.group(0) for e in _ENTITY_IN_WORDS_RE.finditer(words)]):
        domain = eid.split(".", 1)[0]
        if domain not in _CLOSURE_DOMAINS or eid in ents:
            continue
        if domain == "binary_sensor" and device_class is not None:
            klass = str(device_class(eid) or "").strip().lower()
            if klass and klass not in DOOR_CLASSES:
                continue
        ents.append(eid)
    return (minutes, ents) if ents else None


def _clock(ts: float) -> str:
    """A moment in the house's one clock, with its day when not today
    (`numfmt.moment`, #2497)."""
    return numfmt.moment(ts) or time.strftime("%H:%M", time.localtime(ts))


def _minutes_words(minutes: float) -> str:
    n = max(1, int(round(minutes)))
    if n >= 120:
        hours = round(n / 60.0, 1)
        return f"{hours:g} hours"
    return f"{n} minute" + ("" if n == 1 else "s")


def _one_door(eid: str, pts: list, minutes: float, case: dict,
              now: float) -> tuple[str, dict, str] | None:
    """`open_duration`'s reading of ONE door's history, or None when it
    holds nothing to read."""
    opened = closed = None
    from_start = False
    for i, (ts, word) in enumerate(pts):
        low = word.lower()
        if low in _OPEN_WORDS and (i == 0 or pts[i - 1][1].lower()
                                   not in _OPEN_WORDS):
            opened, closed, from_start = ts, None, i == 0
        elif low in _SHUT_WORDS and opened is not None and closed is None:
            closed = ts
    if opened is None:
        if pts[-1][1].lower() in _SHUT_WORDS:
            return "refuse", case, textclip.clip(
                f"{eid}'s history shows it closed throughout the time the "
                f"case says it was open {_minutes_words(minutes)}", MAX_WHY)
        return None
    actual = ((closed if closed is not None else now) - opened) / 60.0
    if closed is not None:
        if from_start:
            # Open at the window's first row: when it opened is before
            # what was read, and the one thing the history says is that
            # it has closed since.
            return "refuse", case, textclip.clip(
                f"{eid} was open before {_clock(opened)} and closed at "
                f"{_clock(closed)} — it is not open now", MAX_WHY)
        if abs(actual - minutes) <= OPEN_TOLERANCE_MIN:
            return "refuse", case, textclip.clip(
                f"{eid} opened at {_clock(opened)} and closed at "
                f"{_clock(closed)}, so it is not open now", MAX_WHY)
        return "refuse", case, textclip.clip(
            f"{eid} opened at {_clock(opened)} and closed at "
            f"{_clock(closed)}, {_minutes_words(actual)} later — not "
            f"{_minutes_words(minutes)}", MAX_WHY)
    if from_start or abs(actual - minutes) <= OPEN_TOLERANCE_MIN:
        # Still open, and either the history agrees or it was already
        # open when the window began — a door open longer than the
        # window has no open time to correct the case to (#580).
        return "ok", case, ""
    fixed = dict(case)
    for key in ("claim", "text", "detail"):
        if fixed.get(key):
            fixed[key] = _OPEN_FOR_RE.sub(
                lambda m: m.group(0)[:m.start("n") - m.start(0)]
                + _minutes_words(actual), str(fixed[key]))
    return "correct", fixed, textclip.clip(
        f"{eid} has been open since {_clock(opened)}, "
        f"{_minutes_words(actual)} — the case said "
        f"{_minutes_words(minutes)}", MAX_WHY)


def open_duration(case: dict, history: dict | None, now: float,
                  device_class=None) -> tuple[str, dict, str]:
    """``(verdict, case, why)`` for a case that says how long a door has
    been open, read against that door's own history (#580).

    ``ok``: the history agrees within `OPEN_TOLERANCE_MIN`, or there is no
    such claim, or nothing could be read. ``refuse``: the door has closed
    since it opened (or never opened in the window), so "has been open N
    minutes" is not true of it. ``correct``: it is still open, for a time
    the history says — the case comes back with that duration in place of
    the stated one, and ``why`` says what was read.

    Every door the case names is read (`stated_open`, ``device_class`` as
    there), and ONE door that agrees with the claim, or is open for a time
    of its own, is the door the claim is about: a case is refused only
    when every door with a history refuses it. A second sensor in the
    evidence that never opened is not the door the claim states.
    """
    stated = stated_open(case, device_class)
    if stated is None or not isinstance(history, dict):
        return "ok", case, ""
    minutes, ents = stated
    readings = []
    for eid in ents:
        pts = _points(history.get(eid))
        if not pts:
            continue
        read = _one_door(eid, pts, minutes, case, now)
        if read is not None:
            readings.append(read)
    for verdict in ("ok", "correct"):
        for read in readings:
            if read[0] == verdict:
                return read
    return readings[0] if readings else ("ok", case, "")


# A stated count of changes over a span: "flipped about 150 times in 8
# hours", "40 state changes in the last hour" (#2487). The count with a
# span is the shape; whether that is a lot is the entity's own week's to
# say (`changes_against_week`), never the run's.
_CHANGES_RE = re.compile(
    r"\b(?:about\s+|around\s+|roughly\s+|over\s+|nearly\s+|almost\s+|"
    r"more\s+than\s+|at\s+least\s+|some\s+)?(?P<n>\d[\d,]*)\s+"
    r"(?:times|(?:state\s+)?changes|flips|toggles|switches)\s+"
    r"(?:in|over|during|within)\s+(?:the\s+(?:last|past)\s+)?"
    r"(?:(?P<span>\d+(?:\.\d+)?|an?|one)\s+)?"
    r"(?P<unit>minutes?|mins?|hours?|hrs?|days?)\b", re.I)
# What can flip: an entity with a few states, whose history is a list of
# switches rather than a stream of readings.
FLIP_DOMAINS = ("binary_sensor", "switch", "light", "input_boolean", "fan",
                "cover", "lock", "siren", "valve")
# The week a stated rate is read against, and the fewest stretches of the
# same length in it that make a usual.
FLIP_WEEK_S = 7 * 86400
FLIP_MIN_WINDOWS = 3
# How far past the week's quietest and busiest stretch a count must be to
# be outside it: a share of its usual, and never fewer than two changes.
FLIP_SLACK_SHARE = 0.2
FLIP_SLACK_MIN = 2


def stated_changes(case: dict) -> tuple[int, float, list[str]] | None:
    """``(count, span in seconds, [entities])`` for a case that says how
    many times something changed over a span, or None. The entities are
    the case's own, its evidence's and those its words name, of a domain
    that flips (`FLIP_DOMAINS`)."""
    if not isinstance(case, dict):
        return None
    words = " ".join(str(case.get(k) or "") for k in ("claim", "text",
                                                       "detail"))
    m = _CHANGES_RE.search(words)
    if not m:
        return None
    try:
        count = int(m.group("n").replace(",", ""))
    except ValueError:
        return None
    raw = (m.group("span") or "1").lower()
    span = 1.0 if raw in ("a", "an", "one") else float(raw)
    unit = m.group("unit").lower()
    span *= (86400.0 if unit.startswith("d") else
             3600.0 if unit.startswith("h") else 60.0)
    if span <= 0 or span * FLIP_MIN_WINDOWS > FLIP_WEEK_S:
        return None
    ents: list[str] = []
    for eid in ([str(case.get("entity_id") or "")]
                + [str(r.get("entity") or "") for r in case.get("evidence") or ()
                   if isinstance(r, dict)]
                + [e.group(0) for e in _ENTITY_IN_WORDS_RE.finditer(words)]):
        if eid.split(".", 1)[0] in FLIP_DOMAINS and eid not in ents:
            ents.append(eid)
    return (count, span, ents) if ents else None


def _span_words(seconds: float, last: bool = False) -> str:
    """A span as "8 hours" / "an hour", or after "the last" as "hour"."""
    if seconds >= 86400 and seconds % 86400 == 0:
        n, one = int(seconds // 86400), ("day", "a day")
    elif seconds >= 3600:
        n, one = round(seconds / 3600.0, 1), ("hour", "an hour")
        if n != 1:
            return f"{n:g} hours"
    else:
        n, one = max(1, int(round(seconds / 60.0))), ("minute", "a minute")
    if n == 1:
        return one[0] if last else one[1]
    return f"{n:g} {one[0]}s"


# The states a device is in when it has stopped answering.
_GONE = ("unavailable", "unknown")


def _flip_times(pts: list, gone: bool = False) -> list[float]:
    """When the state changed, off raw history points; with ``gone``, only
    when it stopped answering. Going unavailable and coming back are
    changes too, but "went unavailable 4 times" is not a rate of changes:
    a sensor that flips all day and dropped out four times is inside its
    week by the one and far outside it by the other."""
    out, last = [], None
    for ts, state in pts:
        state = str(state or "").strip().lower()
        if not state:
            continue
        if (last is not None and state != last
                and (not gone or (state in _GONE and last not in _GONE))):
            out.append(ts)
        last = state
    return out


def _week_of_changes(pts: list, span: float, now: float,
                     gone: bool = False):
    """``(count in the last span, [count in each earlier span of the week
    before])`` off raw history (`_flip_times`), or None when the record
    does not cover `FLIP_MIN_WINDOWS` earlier spans."""
    if not pts:
        return None
    first = pts[0][0]
    flips = _flip_times(pts, gone)
    current = sum(1 for t in flips if now - span < t <= now)
    windows = []
    k = 1
    while k * span <= FLIP_WEEK_S:
        start, end = now - (k + 1) * span, now - k * span
        if start < first:
            break
        windows.append(sum(1 for t in flips if start < t <= end))
        k += 1
    if len(windows) < FLIP_MIN_WINDOWS:
        return None
    return current, windows


def _usual(windows: list[int]) -> int:
    return int(round(sorted(windows)[len(windows) // 2]))


def _inside_week(current: int, windows: list[int]) -> bool:
    """Whether a count is inside its week's quietest-to-busiest range. A
    count a little past it is still its range: a stretch of exactly the
    same length is never counted twice alike."""
    slack = max(FLIP_SLACK_MIN, math.ceil(FLIP_SLACK_SHARE * _usual(windows)))
    return min(windows) - slack <= current <= max(windows) + slack


def changes_against_week(case: dict, history: dict | None, now: float,
                         name=None) -> tuple[str, dict, str]:
    """``(verdict, case, why)`` for a case that says how often something
    changed, read against that entity's own week (#2487).

    The count that is judged is the one the house recorded over the stated
    span up to now, never the case's figure, and it is read against every
    earlier span of the same length in the week before: between its
    quietest and its busiest one is that entity's usual (``refuse``, with
    the figures), so neither "too often" nor "too seldom" is said of a
    rate it keeps every week. Outside it is ``ok``. Either way the case
    comes back with a sentence that sets the usual beside the current count and an evidence row saying
    the same (a refused one is filed only over a never-ignore floor).
    Of several entities the case names, and of every change or only the
    times it stopped answering (`_flip_times`), it is refused only when
    every count read is inside its week; otherwise the one outside nearest
    the stated count is the one said. No such claim,
    no history, or a record shorter than `FLIP_MIN_WINDOWS` spans:
    ``ok`` with the case as it was — nothing read refuses nothing."""
    stated = stated_changes(case)
    if stated is None or not isinstance(history, dict):
        return "ok", case, ""
    count, span, ents = stated
    read = []
    for eid in ents:
        pts = _points(history.get(eid))
        for gone in (False, True):
            week = _week_of_changes(pts, span, now, gone)
            if week is not None:
                read.append((not _inside_week(*week), abs(week[0] - count),
                             gone, eid, week))
    if not read:
        return "ok", case, ""
    # Refused only when nothing read is outside its week: a measure that
    # is outside is the one said, nearest the stated count first.
    read.sort(key=lambda r: (not r[0], r[1], r[2]))
    outside, _gap, gone, eid, (current, windows) = read[0]
    usual = _usual(windows)
    least, most = min(windows), max(windows)
    label = (name(eid) if callable(name) else "") or "it"
    did = "stopped answering" if gone else "changed"
    each, last = _span_words(span), _span_words(span, last=True)
    said = (f"In the last {last} {label} {did} {current} times; over the "
            + (f"week before it usually {did} about {usual} times in "
               f"{each}, never fewer than {least} or more than {most}."
               if least != most else
               f"week before it {did} {most} times in each {last}."))
    out = dict(case)
    detail = str(out.get("detail") or "").strip()
    out["detail"] = f"{detail} {said}".strip() if detail else said
    out["evidence"] = list(out.get("evidence") or []) + [{
        "entity": eid,
        "value": f"{current} {'times stopped answering' if gone else 'changes'}"
                 f" in {each}; usually {usual}"
                 + (f" ({least} to {most})" if least != most else ""),
        "when": "the past week"}]
    if not outside:
        return "refuse", out, textclip.clip(
            f"{label[:1].upper()}{label[1:]} {did} {current} times in the "
            f"last {last}; in the "
            f"week before it {did} "
            f"{f'{least} to {most}' if least != most else most} times in {each} "
            f"(usually {usual}), so this is its usual rate", MAX_WHY)
    return "ok", out, ""


def _no_placeholder(value) -> str:
    """A reply's sentence, or "" when it holds a hole where a value belongs
    (#446) — the row then keeps the sentence it had."""
    text = str(value or "").strip()
    return "" if house_words.placeholder(text) else text


def unfinished(case: dict, floor: str = "") -> tuple[str, str]:
    """``(code, why)`` for a reply that is not a finding yet, or ``("", "")``.

    ``already_known``: the reply gave the ``answered`` word (`CASE_ANSWERED`):
    having looked, the house already holds the answer or the owner already
    gave it (#697); held like ``nothing_needed``, with the detail (where
    the answer is) as the reason. The word only, a question case included
    — never a reading of the step or the detail, because "the automation
    already locks the door at night, so the lock motor needs replacing" is
    a problem that mentions what the house knows, and a regex over such
    sentences held real problems back. **Never over a floor**: ``floor``
    is `never_ignore`'s for the signal (a leak, smoke, a protected lock),
    and with one set, or with ``stakes`` high, the word is not read — a
    tripped detector is not a thing the house "already answers", whatever
    a run says, the same rule the first look's floors hold over its words.

    ``nothing_needed``: its own step or detail says nothing is needed, so
    the claim above it is a headline withdrawn by its own text (#604) — the
    honest answer is no claim, or a held row. ``no_step``: a problem or an
    opportunity with no step, no errand and no action, which leaves the
    reader unable to tell whether to do, answer or ignore (#616). A
    high-stakes reply is never dropped for the second: silence there costs
    more than a card without a step.
    """
    if not isinstance(case, dict):
        return "", ""
    fix = str(case.get("fix") or "").strip()
    if (case.get("already") == CASE_ANSWERED and not floor
            and case.get("stakes") != "high"):
        said = next((s.strip() for s in re.split(
            r"(?<=[.!?])\s+", str(case.get("detail") or "")) if s.strip()),
            "") or fix or "brAIn already holds the answer to this."
        return "already_known", textclip.shorten(said, MAX_WHY)
    if case.get("kind") == "question":
        return "", ""
    said = fix if triage.NOTHING_RE.match(fix) else ""
    if not said and not fix:
        for sentence in re.split(r"(?<=[.!?])\s+",
                                 str(case.get("detail") or "")):
            if triage.NOTHING_RE.match(sentence.strip()):
                said = sentence.strip()
                break
    if said:
        return "nothing_needed", textclip.shorten(said, MAX_WHY)
    # A To Do line is the same errand as a step: `parse_case` shows it as
    # the step when the reply left "fix" empty (1536), so it still counts.
    if (not fix and not str(case.get("todo_text") or "").strip()
            and not case.get("actions") and case.get("stakes") != "high"):
        return "no_step", ""
    return "", ""


def _one_step(value) -> str:
    """A reply's step, or "" when it holds a placeholder or hands the
    choice back to the person ("either … or", "also confirm", #536)."""
    text = _no_placeholder(value)
    return "" if house_words.fork(text) else text


def parse_dismissal(obj) -> str | None:
    """The reason a refining run gave for holding its row back, or None.

    Only a reply that left the claim EMPTY and said ``dismiss`` counts: a
    run that both claimed something and asked to dismiss it has said two
    things, and the claim is the one that may reach a person — so the
    caller files the claim and this answers None.
    """
    if isinstance(obj, str):
        try:
            obj = json.loads(obj)
        except ValueError:
            return None
    if not isinstance(obj, dict) or not obj.get("dismiss"):
        return None
    if str(obj.get("claim") or "").strip():
        return None
    why = textclip.shorten(str(obj.get("detail") or "").strip(), MAX_WHY)
    return why or "An investigation looked and found nothing worth showing."


# ---------------------------------------------------------------------------
# The watch list
# ---------------------------------------------------------------------------

WATCH_FILE = Path(os.environ.get("BRAIN_RESIDENT_WATCH_FILE",
                                 "/data/resident-watch.json"))
# How long a subject stays watched with nothing further happening. A
# fortnight is the hypothesis queue's own answer to the same question and
# it is the right one here too: past it, the thing that was going to
# happen again has not, and re-judging the next occurrence from scratch
# costs one cheap look.
WATCH_TTL_S = 14 * 86400
# What re-opens a watched subject, besides the fortnight (#2531). A watch
# holds the SHAPE the look judged — the states it moved between, the range
# its numbers stayed in, the pace it kept — and counts every further move
# of that shape without a look, until one of three things is true:
#
# * a different shape: a state the watch has not seen it move to, or a
#   number outside the range it kept (`_off_shape`);
# * a faster pace: more moves in the last hour than `WATCH_RATE_FACTOR`
#   times the hourly pace it kept before that hour, and at least
#   `WATCH_RATE_MIN` (`_faster`);
# * `WATCH_RETRY_REPEATS` separate runs of it: moves less than
#   `WATCH_EPISODE_GAP_S` apart are one run, so three nights of a door at
#   03:00 are three, and an evening of a sensor flapping in bursts is one.
#
# Occurrences and never days, for `curiosity.RETRY_EVENTS`' reason: what
# makes the second look different from the first is that there is more to
# look at. It counted bare moves until #2531, and a sensor that flaps in
# bursts reached three within one look's window, so a watch on it was a
# fresh look every ten minutes reaching the same conclusion.
WATCH_RETRY_REPEATS = 3
WATCH_EPISODE_GAP_S = 3600
WATCH_RATE_FACTOR = 2.0
WATCH_RATE_MIN = 6
# How long after a watch its shape is still learnt from the run it judged.
WATCH_LEARN_S = 3600
# The moves kept by time, for the pace (the last day's, newest last).
MAX_WATCH_MOVES = 400
MAX_WATCH_STATES = 12
MAX_WATCHED = 500
MAX_WATCH_WHY = 240
# A state a device gives when it stops answering is never learnt as part of
# the pattern a look watched: dropping out is a different thing to look at.
_GONE_STATES = frozenset({"unavailable", "unknown"})


def _load_watch() -> dict[str, dict]:
    """Every way of failing to read answers "nothing is watched", which
    puts the next signal about that subject back into the look. That costs
    one cheap run; the other direction silently stops the loop looking at
    the thing it had decided to keep an eye on."""
    try:
        data = json.loads(WATCH_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    rows = data.get("watching") if isinstance(data, dict) else None
    if not isinstance(rows, dict):
        return {}
    return {str(k): v for k, v in rows.items() if isinstance(v, dict)}


def _save_watch(rows: dict[str, dict]) -> None:
    if len(rows) > MAX_WATCHED:
        rows = dict(sorted(rows.items(),
                           key=lambda kv: kv[1].get("at") or 0)[-MAX_WATCHED:])
    WATCH_FILE.parent.mkdir(parents=True, exist_ok=True)
    atomic_write.write_json(WATCH_FILE, {"watching": rows})


def move_of(signal: dict) -> tuple[str, float | None]:
    """``(state, number)`` a signal moved its subject to, off its own
    evidence row for its subject: ``("", n)`` for a number, ``(s, None)``
    for a state that is not one, ``("", None)`` when it says neither."""
    subject = str((signal or {}).get("subject") or "")
    for ev in (signal or {}).get("evidence") or ():
        if not isinstance(ev, dict) or ev.get("entity") != subject:
            continue
        value = str(ev.get("value") or "").strip()
        head = value.split(" ", 1)[0]
        try:
            number = float(head)
        except ValueError:
            return value.lower()[:40], None
        return ("", number) if math.isfinite(number) else ("", None)
    return "", None


def _repeats(signal: dict) -> int:
    try:
        return max(1, int((signal or {}).get("repeats") or 1))
    except (TypeError, ValueError):
        return 1


def _learn(entry: dict, signal: dict) -> None:
    """Widen the shape a watch holds with this signal's move."""
    state, number = move_of(signal)
    if state and state not in _GONE_STATES:
        states = [str(s) for s in entry.get("states") or ()]
        if state not in states:
            entry["states"] = (states + [state])[-MAX_WATCH_STATES:]
    if number is not None:
        lo, hi = entry.get("lo"), entry.get("hi")
        entry["lo"] = number if lo is None else min(float(lo), number)
        entry["hi"] = number if hi is None else max(float(hi), number)


def _off_shape(entry: dict, signal: dict) -> bool:
    """A move the watch has not seen this subject make: a state outside
    the ones it learnt, or a number outside the range it kept by more than
    half that range's width. A watch that learnt nothing of the kind
    holds every move of it."""
    state, number = move_of(signal)
    if state:
        states = entry.get("states") or ()
        if state in states:
            return False
        return bool(states) or state in _GONE_STATES
    if number is not None and entry.get("lo") is not None:
        lo = float(entry["lo"])
        hi = float(entry.get("hi", lo))
        slack = (hi - lo) / 2
        return number < lo - slack or number > hi + slack
    return False


def _learning(entry: dict, now: float) -> bool:
    """Still inside the run of moves the look watched, and within its first
    hour: the shape is learnt from it, because the look judged the burst
    and not only its last move. A sensor that never goes quiet for an hour
    is one run all evening, so the hour bounds what is learnt."""
    at = float(entry.get("at") or 0)
    last = float(entry.get("last_seen") or at)
    return (not int(entry.get("seen") or 0) and now - at <= WATCH_LEARN_S
            and now - last <= WATCH_EPISODE_GAP_S)


def _faster(entry: dict, signal: dict, now: float) -> bool:
    """More moves in the last hour than `WATCH_RATE_FACTOR` times the pace
    the watch kept before that hour (and at least `WATCH_RATE_MIN`). Needs
    an hour of record before the last one: a pace read off one look's
    window is a guess."""
    at = float(entry.get("at") or now)
    before = (now - 3600) - at
    if before < 3600:
        return False
    times = [float(t) for t in entry.get("moves_at") or ()]
    recent = sum(1 for t in times if t > now - 3600) + _repeats(signal)
    earlier = (int(entry.get("moves") or 0) + int(entry.get("first") or 1)
               - (recent - _repeats(signal)))
    pace = max(0, earlier) * 3600 / before
    return recent >= WATCH_RATE_MIN and recent > WATCH_RATE_FACTOR * pace


def watch(signal: dict, why: str = "", now: float | None = None) -> dict:
    """Keep an eye on this subject. Returns the entry as it now stands.

    `seen` starts at zero and counts the separate runs WITHHELD afterwards
    (`note_withheld`), `moves` every move in them. The entry learns the
    shape of what the look watched — the states, the range — from this
    signal and the rest of its run, and keeps what an earlier watch on the
    same subject learnt: the look that watches it again has seen that too.
    """
    now = time.time() if now is None else now
    subject = str((signal or {}).get("subject") or "")
    if not subject:
        return {}
    rows = _load_watch()
    old = rows.get(subject) or {}
    if (now - float(old.get("at") or 0)) > WATCH_TTL_S:
        old = {}
    entry = {
        "subject": subject,
        "kind": str((signal or {}).get("kind") or ""),
        "why": textclip.shorten(str(why or "").strip(), MAX_WATCH_WHY),
        "at": int(now),
        "seen": 0,
        "moves": 0,
        "first": _repeats(signal),
    }
    for key in ("states", "lo", "hi"):
        if old.get(key) is not None:
            entry[key] = old[key]
    _learn(entry, signal)
    rows[subject] = entry
    _save_watch(rows)
    return rows[subject]


def note_withheld(signals_held, now: float | None = None) -> int:
    """Count what a watch held back. Returns how many entries moved.

    One write for the whole batch, because a look withholds several at
    once and this is a file. Each signal counts its own `repeats` as moves
    (a burst of five is five), and starts a new run when it comes more
    than `WATCH_EPISODE_GAP_S` after the last thing the watch saw, so
    three nights of a door at 03:00 are three runs — which is what
    `rejudge_due` is waiting for.
    """
    now = time.time() if now is None else now
    rows = _load_watch()
    moved = 0
    for signal in signals_held or []:
        entry = rows.get(str((signal or {}).get("subject") or ""))
        if entry is None:
            continue
        if _learning(entry, now):
            _learn(entry, signal)
        elif now - float(entry.get("last_seen") or entry.get("at") or 0) \
                > WATCH_EPISODE_GAP_S:
            entry["seen"] = int(entry.get("seen") or 0) + 1
        count = _repeats(signal)
        entry["moves"] = int(entry.get("moves") or 0) + count
        times = [float(t) for t in entry.get("moves_at") or ()
                 if now - float(t) <= 86400]
        entry["moves_at"] = (times + [int(now)] * min(count, MAX_WATCH_MOVES)
                             )[-MAX_WATCH_MOVES:]
        entry["last_seen"] = int(now)
        moved += 1
    if moved:
        _save_watch(rows)
    return moved


def _shape_words(entry: dict) -> str:
    states = [str(s) for s in entry.get("states") or ()]
    if states:
        return "moving to " + ", ".join(states)
    if entry.get("lo") is not None:
        lo, hi = float(entry["lo"]), float(entry.get("hi", entry["lo"]))
        return (f"reading {numfmt.number(lo)}" if lo == hi else
                f"reading {numfmt.number(lo)} to {numfmt.number(hi)}")
    return ""


def watch_note(subject: str) -> str:
    """One line about why a subject was watched, for the next look, or "":
    the look's reason, how much of the same it held back since, and what
    the watch holds it until."""
    entry = _load_watch().get(str(subject or ""))
    if not entry or not entry.get("why"):
        return ""
    moves = int(entry.get("moves") or 0)
    shape = _shape_words(entry)
    held = f"{moves} more {'move' if moves == 1 else 'moves'} like it since"
    if shape:
        held += f" ({shape})"
    return (f"{subject}: watched because \"{entry['why']}\"; {held}. "
            f"Held without a look until it moves a way it has not, moves "
            f"more than twice as often, or comes back "
            f"{WATCH_RETRY_REPEATS} separate times")


def watched() -> dict[str, dict]:
    """`{subject: entry}` — what is being kept an eye on."""
    return _load_watch()


def expire(now: float | None = None) -> int:
    """Drop what has been watched longer than `WATCH_TTL_S`. Returns how
    many went, so a caller can say so rather than guess."""
    now = time.time() if now is None else now
    rows = _load_watch()
    kept = {k: v for k, v in rows.items()
            if (now - float(v.get("at") or 0)) <= WATCH_TTL_S}
    if len(kept) != len(rows):
        _save_watch(kept)
    return len(rows) - len(kept)


def rejudge_due(signal: dict, now: float | None = None,
                watching: dict[str, dict] | None = None) -> bool:
    """May this signal go into the next look?

    True for a subject nothing is watching, for one whose watch has aged
    out, and for a move the watch was not holding: a different shape, a
    faster pace, or the `WATCH_RETRY_REPEATS`th separate run since
    (`WATCH_RETRY_REPEATS`' comment) — **never** simply because time has
    passed, and never for more of the same run the look watched. A signal
    the guard will not let anybody ignore always passes, because a watch
    must not be able to hold a leak back.

    ``watching`` is `_load_watch()` read once by a caller asking about a
    whole pending list, which otherwise re-read the file once per signal.
    """
    now = time.time() if now is None else now
    if never_ignore(signal)[0]:
        return True
    subject = str((signal or {}).get("subject") or "")
    entry = (_load_watch() if watching is None else watching).get(subject)
    if entry is None:
        return True
    if (now - float(entry.get("at") or 0)) > WATCH_TTL_S:
        return True
    if str((signal or {}).get("kind") or "") != str(entry.get("kind") or ""):
        return True
    if _learning(entry, now):
        state, _number = move_of(signal)
        # Inside the run the look watched, only dropping out is news.
        return state in _GONE_STATES and state not in (
            entry.get("states") or ())
    if _off_shape(entry, signal) or _faster(entry, signal, now):
        return True
    # Separate runs, cumulative, so three nights reach the bar the way one
    # burst of three used to.
    last = float(entry.get("last_seen") or entry.get("at") or 0)
    runs = int(entry.get("seen") or 0) + (
        1 if now - last > WATCH_EPISODE_GAP_S else 0)
    return runs >= WATCH_RETRY_REPEATS


# How many earlier looks must have let a move at least this far from usual
# go before the same move is held back without a look (#2043).
DISMISSED_REPEATS = 2


def settled_move(signal: dict, sigmas: float | None, *, noted: bool = False,
                 dismissed=(), slack: float = 0.0, small: bool = False,
                 to: str = "", dismissed_to=(),
                 repeats: int = DISMISSED_REPEATS) -> str:
    """Why a live reading needs no look, or "" (#2043): the decision trail's
    kind for it.

    ``sigmas`` is the reading now, in its entity's own spreads from usual
    (`baselines.deviation`), or None when its band cannot say. ``noted`` is
    a house rule standing `base.unusual` down for the entity, and
    ``dismissed`` the moves (in spreads) earlier looks let go for this
    subject since one last kept it (`outcomes.dismissed_moves`).

    * ``"usual"``: inside its usual range, the bar a reading is offered to
      the look at (`USUAL_SPREADS`, `server.MEASURED_SPREADS`).
    * ``"exception"``: the household said its swings are normal.
    * ``"dismissed"``: at least ``repeats`` looks let go a move on the same
      side at least this far out, give or take ``slack`` (the
      smallest move a person would notice, in spreads); a reading further
      out than that is looked at again. For a change that is not a number,
      ``to`` is the state it moved to and ``dismissed_to`` the states
      earlier looks let it move to: the same move let go that often is
      settled the same way.

    ``small`` is a reading nearer its usual than the smallest move a
    person would notice (`checks.baseline.min_move`): inside its range
    whatever a tight band's arithmetic says, so ``"usual"``.

    Never for a row a rule filed or for a signal the never-ignore guard
    floors (safety, protected, hot, a leak or freeze producer). The caller
    keeps food storage, the freezing limit, a drifting band and a subject
    whose passing-over was overruled out before asking.
    """
    if not isinstance(signal, dict) or signal.get("finding_ts"):
        return ""
    if never_ignore(signal)[0]:
        return ""
    if noted:
        return "exception"
    if sigmas is None:
        if to and sum(1 for s in dismissed_to or ()
                      if s == to) >= repeats:
            return "dismissed"
        return ""
    if small or abs(sigmas) < USUAL_SPREADS:
        return "usual"
    covered = sum(1 for s in dismissed or ()
                  if s * sigmas > 0
                  and abs(s) + max(0.0, slack) >= abs(sigmas))
    return "dismissed" if covered >= repeats else ""


# A food fridge or freezer climbing this long without once falling is not
# its compressor's swing: a cycle's warm half is shorter, and a door left
# open or a compressor that stopped is longer (#2407).
CLIMB_S = 45 * 60


def sustained_climb(readings, now: float, move: float) -> bool:
    """Whether ``readings`` (``(epoch seconds, value)``, oldest first: what
    this entity read as its changes reached brAIn) have risen without once
    falling for at least `CLIMB_S` up to ``now``, by at least ``move`` (the
    smallest move a person would notice, in their unit). Too few readings
    to say is False: the alarm line and the band still stand."""
    rows = [(float(t), float(v)) for t, v in readings or ()
            if now - float(t) <= 2 * CLIMB_S]
    if len(rows) < 3:
        return False
    # The run of readings up to now that never fell.
    start = len(rows) - 1
    while start > 0 and rows[start - 1][1] <= rows[start][1]:
        start -= 1
    first_t, first_v = rows[start]
    return (now - first_t >= CLIMB_S
            and rows[-1][1] - first_v >= max(0.0, move))


def held_for(series, holds, now: float) -> float:
    """How long, in seconds, a reading has been ``holds(value)`` without a
    break up to ``now``, over its raw history (`_points`' rows, the state
    at the window's start first). A row that is not a number is a gap in
    the record, not the reading going back."""
    since = None
    for stamp, state in _points(series):
        try:
            value = float(state)
        except ValueError:
            continue
        if not math.isfinite(value):
            continue
        since = (stamp if since is None else since) if holds(value) else None
    return max(0.0, now - since) if since is not None else 0.0


# A reading is cycling around a limit when it crossed it both ways inside
# this long: a fridge does in an hour or two, a fermenting tank in several.
CYCLE_S = 12 * 3600.0


def cycles(series, limit: float) -> bool:
    """Whether a reading went over ``limit`` and back (or under and back)
    in its raw history: what being held there looks like. One on its way
    past a limit for the first time has crossed it once or not at all."""
    sides = []
    for _stamp, state in _points(series):
        try:
            value = float(state)
        except ValueError:
            continue
        if math.isfinite(value) and (not sides or sides[-1] != (value > limit)):
            sides.append(value > limit)
    return len(sides) >= 3


# ---------------------------------------------------------------------------
# The budget ledger
# ---------------------------------------------------------------------------

LEDGER_FILE = Path(os.environ.get("BRAIN_RESIDENT_LEDGER_FILE",
                                  "/data/resident-ledger.json"))

# What the thinking dial buys, per local day. The cheap tier is absent
# because it has no ceiling: the whole plan rests on looking being cheap
# enough to do freely, and a look that stops because a counter filled is a
# house nobody is watching for the rest of the day.
#
# Doubled in 2.16 when filed rows began to be looked into BEFORE they are
# shown: an investigation that sets a row aside is a card nobody has to
# read, so the allowance is the difference between brAIn answering what it
# can and handing it over. The usage budget still gates every run.
SONNET_PER_DAY = {"light": 6, "normal": 16, "generous": 32}
# And what may never be reached on a timer past. `fable` shares this
# ceiling and is additionally never allowed unattended at all, which is
# `model_plan.PRESS_ONLY` read from the budget's side.
OPUS_PER_DAY = {"light": 0, "normal": 2, "generous": 4}
# Days kept: what a look comes to is read over a fortnight
# (`Ledger.ordinary`), and today is not over.
LEDGER_DAYS = 15


def _day_key(now: float, tz) -> str:
    """The LOCAL day. A budget whose day turns at midnight UTC gives half
    the world two evenings' worth in one — `curiosity.spent`'s reason."""
    return dt.datetime.fromtimestamp(now, tz or dt.timezone.utc).date().isoformat()


class Ledger:
    """What the Resident has spent today, per tier, across restarts.

    Held on disk rather than in memory for `schedule_store`'s reason: a
    restart is the first thing anybody does after changing an option, so
    an in-memory count makes "twice a day" mean "twice per restart" — and
    the shape of the mistake is the same one the usage tracker's backoff
    made before `_resume_backoff`.

    **Every way of failing to read reads as nothing spent.** For the cheap
    tier that is exactly right and costs nothing. For the expensive ones
    it costs at most one day's allowance, once, where the other direction
    — an unreadable file read as *spent* — would stop the Resident
    investigating anything, for good, the first time a write was torn, and
    would look from every surface like a quiet house. `curiosity.load`
    makes the same trade for the same reason.
    """

    def __init__(self, path=None, tz=None):
        self.path = Path(path) if path else LEDGER_FILE
        # A zone, or a CALLABLE returning one. The server's ledger is built
        # at import, before anything has read the house's timezone cache —
        # and a zone frozen then is UTC for the life of the process, which
        # is the day this class's own docstring says it does not keep. So
        # the server hands over the reader and the day is asked each time.
        self.tz = tz or dt.timezone.utc

    def _zone(self):
        """The zone the day is kept in. A reader that fails is UTC — the
        same fallback `baselines.house_timezone` takes and says out loud."""
        if callable(self.tz):
            try:
                return self.tz() or dt.timezone.utc
            except Exception:  # noqa: BLE001 — a clock must not fail a run
                return dt.timezone.utc
        return self.tz

    # -- storage ---------------------------------------------------------
    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        days = data.get("days") if isinstance(data, dict) else None
        return {str(k): v for k, v in days.items()
                if isinstance(v, dict)} if isinstance(days, dict) else {}

    def _save(self, days: dict) -> None:
        if len(days) > LEDGER_DAYS:
            days = dict(sorted(days.items())[-LEDGER_DAYS:])
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write.write_json(self.path, {"days": days})

    # -- writing ---------------------------------------------------------
    def record(self, job: str, tokens: int = 0, now: float | None = None,
               tier: str = "", ordinary: bool = False) -> None:
        """Charge one run to today. Never raises: accounting must not be
        able to fail the run it is accounting for — `journal.record`'s
        rule, and this one is read by a budget rather than by a report.

        `tier` is the tier the run actually RAN on, which the server reads
        off the model the engine sent (`model_plan.tier_of`). The job's
        table tier is only the fallback: charging by it let a `generous`
        dial put investigations on Opus against the Sonnet allowance and
        a typed Opus put first looks on Opus against nothing at all.
        ``ordinary`` is a look that had nothing in it but ordinary changes
        (`server._ordinary`)."""
        now = time.time() if now is None else now
        try:
            tier = tier or tier_for(job)
            days = self._load()
            day = days.setdefault(_day_key(now, self._zone()),
                                  {"jobs": {}, "tiers": {}})
            jobs = day.setdefault("jobs", {})
            jobs[job] = int(jobs.get(job) or 0) + 1
            row = day.setdefault("tiers", {}).setdefault(
                tier, {"runs": 0, "tokens": 0})
            row["runs"] = int(row.get("runs") or 0) + 1
            row["tokens"] = int(row.get("tokens") or 0) + max(0, int(tokens))
            if ordinary:
                day["ordinary"] = int(day.get("ordinary") or 0) + 1
            self._save(days)
        except (OSError, TypeError, ValueError):
            # See the class docstring: a ledger that could not be written
            # is one day's allowance, and a ledger that took the run down
            # with it is the feature.
            pass

    def note_card(self, key: str, now: float | None = None) -> None:
        """A card a look at an ordinary change led to, on today's row, by
        the key its answer is settled under. Never raises."""
        try:
            days = self._load()
            day = days.setdefault(_day_key(
                time.time() if now is None else now, self._zone()),
                {"jobs": {}, "tiers": {}})
            day["cards"] = [*(day.get("cards") or ()), str(key)]
            self._save(days)
        except (OSError, TypeError, ValueError):
            pass

    # -- reading ---------------------------------------------------------
    def ordinary(self, right=frozenset(), now: float | None = None) -> dict:
        """What the looks at ordinary changes came to, over the days kept:
        ``{"days", "looks", "cards", "confirmed"}``. ``right`` is the keys
        the household has said were right."""
        today = _day_key(time.time() if now is None else now, self._zone())
        rows = [v for k, v in self._load().items()
                if "ordinary" in v and k <= today]
        cards = {str(key) for r in rows for key in r.get("cards") or ()}
        return {"days": len(rows),
                "looks": sum(int(r.get("ordinary") or 0) for r in rows),
                "cards": len(cards), "confirmed": len(cards & set(right))}

    def investigations_left(self, cap: int, now: float | None = None,
                            ahead: int = 0) -> int:
        """How many ordinary investigations may still start in this quarter
        of the day (`paced_share`)."""
        now = time.time() if now is None else now
        hour = dt.datetime.fromtimestamp(now, self._zone()).hour
        ran = int((self.today(now).get("jobs") or {})
                  .get(JOB_INVESTIGATE) or 0)
        return max(0, paced_share(cap, hour, ahead) - ran)

    def today(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        return self._load().get(_day_key(now, self._zone()),
                                {"jobs": {}, "tiers": {}})

    def spent(self, tier: str, now: float | None = None) -> int:
        return int((self.today(now).get("tiers") or {})
                   .get(tier, {}).get("runs") or 0)

    @staticmethod
    def cap(tier: str, thinking: str = model_plan.DEFAULT_THINKING) -> int | None:
        """Runs a tier may make in a day on this dial, or None for no
        ceiling (the cheap tier, which is never counted out)."""
        if thinking not in model_plan.THINKING:
            thinking = model_plan.DEFAULT_THINKING
        if tier == "sonnet":
            return SONNET_PER_DAY[thinking]
        if tier in ("opus", "fable"):
            return OPUS_PER_DAY[thinking]
        return None

    def allows(self, tier: str, thinking: str = model_plan.DEFAULT_THINKING,
               blocked: bool = False, *, pressed: bool = False,
               now: float | None = None,
               reserve: int = 0) -> tuple[bool, str]:
        """`(may it run, why not)` — a sentence rather than a bare bool,
        because both halves of this are read on the diagnostics screen and
        "the budget is spent" and "the account is out" send somebody to
        two different places. `curiosity.may_ask`'s shape.

        `blocked` is the usage tracker's own answer about the account's
        real window, and it stops **everything**, the cheap tier included:
        a look that cannot be paid for is not a look. It is the one stop
        a press does not get past either, because a press cannot conjure
        a window that is spent.

        `reserve` is how many of the tier's runs this caller must leave for
        somebody else: a first look on the tier investigations are paid
        from may spend only what they do not need (`look_tier`).
        """
        if blocked:
            return False, ("the account's usage window is spent, so nothing "
                           + "is being run")
        if tier not in model_plan.TIERS:
            return False, f"there is no {tier} tier"
        if thinking not in model_plan.THINKING:
            thinking = model_plan.DEFAULT_THINKING
        if tier == "haiku":
            # Never stopped by the ledger. Looking is the cheap half and
            # the whole plan rests on spending it freely; a counter that
            # can switch it off is a house nobody is watching.
            return True, ""
        if pressed:
            # "Automatic runs pause; asking by hand always runs" — one
            # promise with two halves, and this is the second.
            return True, ""
        if tier == "fable":
            return False, ("the deep review is only ever run by a person's "
                           + "press")
        cap = self.cap(tier, thinking) or 0
        reserve = max(0, min(int(reserve or 0), cap))
        used = self.spent(tier, now)
        if used >= cap - reserve:
            if reserve:
                return False, (f"the {tier} allowance left for looks today is "
                               + f"spent ({used} of {cap - reserve}; the other "
                               + f"{reserve} are kept for investigations)")
            return False, (f"the {tier} allowance for today is spent "
                           + f"({used} of {cap} on the {thinking} thinking "
                           + "setting)")
        return True, ""

    def summary(self, now: float | None = None) -> dict:
        """What the feed's foot says, and what `/api/diagnostics` carries.

        "Looked 96 times, investigated 3, changed nothing" is the line, and
        the third number is deliberately about CHANGES: a plan is a
        read-only run that says what it would do, so counting one as an
        act would make the sentence claim something about somebody's house
        that never happened.
        """
        now = time.time() if now is None else now
        day = self.today(now)
        jobs = day.get("jobs") or {}
        tiers = day.get("tiers") or {}
        return {
            "day": _day_key(now, self._zone()),
            "looked": int(jobs.get(JOB_FIRST_LOOK) or 0),
            "investigated": int(jobs.get(JOB_INVESTIGATE) or 0),
            "acted": sum(int(jobs.get(job) or 0) for job in ACT_JOBS),
            "tokens": {tier: int((row or {}).get("tokens") or 0)
                       for tier, row in tiers.items()},
        }


def paced_share(cap: int, hour: int, ahead: int = 0) -> int:
    """How many of a day's ``cap`` investigations may have run by this hour
    before an ordinary one waits: a quarter of the day at a time, so a noisy
    night cannot spend the afternoon's, and never the last eighth, which is
    kept for what is not paced (`server._pressing`). ``ahead`` lets a kind
    of work run that many quarters early."""
    part = min(4, int(hour) // 6 + 1 + ahead)
    return max(1, min(cap * part // 4, cap - max(1, cap // 8)))


# How often a look at ordinary changes is made, from what those looks came
# to over the ledger's days: every `RESIDENT_LOOK_S` while they lead to
# `LOOKS_FULL_YIELD` confirmed cards per hundred, down to `LOOKS_FLOOR` a day
# when they lead to none. Not before there is a week of them to read.
LOOKS_FLOOR = 40
LOOKS_FULL_YIELD = 2.0
LOOKS_MIN_DAYS = 7
LOOKS_MIN = 100


def look_every(interval_s: float, came_to: dict) -> float:
    """Seconds between looks at ordinary changes (`Ledger.ordinary`)."""
    interval_s = max(1.0, float(interval_s))
    looks = int(came_to.get("looks") or 0)
    if looks < LOOKS_MIN or int(came_to.get("days") or 0) < LOOKS_MIN_DAYS:
        return interval_s
    earned = min(1.0, 100.0 * int(came_to.get("confirmed") or 0) / looks
                 / LOOKS_FULL_YIELD)
    a_day = max(LOOKS_FLOOR, earned * 86400.0 / interval_s)
    return max(interval_s, 86400.0 / a_day)


def _or_planned(ledger: "Ledger", job: str, tier: str, thinking: str, *,
                reserve: int = 0, now: float | None = None) -> tuple[str, str]:
    """`(tier, "")` while that tier's allowance lasts, `(the job's planned
    tier, why)` once it is spent, `("", why)` when neither may run.

    The dial and a typed model put a job above its planned tier, and the
    dearer tier's allowance is small on purpose. Spent, it says which model
    does the next run and never that the run is not made: held there, a
    house on the strongest settings got the fewest."""
    ok, why = ledger.allows(tier, thinking, now=now, reserve=reserve)
    if ok:
        return tier, ""
    planned = tier_for(job)
    if tier != planned and ledger.allows(planned, thinking, now=now)[0]:
        return planned, why
    return "", why


def _looks_share(tier: str, thinking: str, investigate_tier: str) -> int:
    """How much of ``tier``'s day a look must leave: half of it, when the
    tier is above the looks' own and investigations may be paid from it (the
    one they start on, or the one they go on at)."""
    if tier == tier_for(JOB_FIRST_LOOK) or tier not in (
            investigate_tier, tier_for(JOB_INVESTIGATE)):
        return 0
    return (Ledger.cap(tier, thinking) or 0) // 2


def look_tier(ledger: "Ledger", tier: str, thinking: str, *,
              investigate_tier: str = "",
              now: float | None = None) -> tuple[str, str]:
    """`(tier the first look runs on, why it is not the one planned)`, or
    `("", why)` when no look may run.

    `tier` is what the dial and a typed model put the look on
    (`model_plan.run_tier`). The look's own tier in the table is the cheap
    one, which the ledger never stops, and the whole plan rests on that:
    a house nobody looks at is not watched. `generous` steps the look up
    to Sonnet, and a look every ten minutes is 144 a day against an
    allowance of 32 — so from early morning the stepped-up look was HELD,
    and nothing looked at the house until midnight. A typed model
    the ledger bounds did the same. Now the stepped-up tier is used while
    its allowance lasts and the look then runs on its planned tier.

    And a look on a tier investigations are paid from spends at most half
    of it (`_looks_share`): a typed Sonnet put both on one allowance, and
    looks every ten minutes spent every investigation's share by breakfast.
    """
    return _or_planned(ledger, JOB_FIRST_LOOK, tier, thinking, now=now,
                       reserve=_looks_share(tier, thinking, investigate_tier))


def investigation_tier(ledger: "Ledger", tier: str, thinking: str, *,
                       now: float | None = None) -> tuple[str, str]:
    """`look_tier` for an investigation: the tier the dial or a typed model
    chose while its allowance lasts, then the planned one. `("", why)` when
    both are spent, and what is left waits for tomorrow (parked)."""
    return _or_planned(ledger, JOB_INVESTIGATE, tier, thinking, now=now)


def investigations_a_day(tier: str, thinking: str, *,
                         looks_on: str = "") -> list[dict]:
    """`[{"tier", "runs"}]`: how many investigations a day holds, by the
    model they run on and in the order they are spent, for ⚙'s model
    picker. `runs` None is no daily limit. ``looks_on`` is the tier looks
    are charged to: the half they may spend is left out."""
    out = []
    for name in dict.fromkeys((tier, tier_for(JOB_INVESTIGATE))):
        runs = Ledger.cap(name, thinking)
        if runs is None:
            return [{"tier": name, "runs": None}]
        if name == looks_on:
            runs = _looks_share(name, thinking, tier) or runs
        if runs:
            out.append({"tier": name, "runs": runs})
    return out


__all__ = [
    "ACT_JOBS", "CASE_KINDS", "CASE_SCHEMA", "DEVICE_RULE", "ESCALATE_CONFIDENCE",
    "ALREADY", "FIRST_LOOK_SCHEMA", "FIRST_LOOK_SYSTEM", "FORCED",
    "HOT_FLOOR",
    "INVESTIGATE_MAX_TURNS", "INVESTIGATE_SYSTEM", "INVESTIGATE_TIMEOUT_S",
    "JOBS", "JOB_APPLY", "JOB_FIRST_LOOK", "JOB_INVESTIGATE", "JOB_PLAN",
    "LEDGER_FILE", "MAX_BATCH", "MIN_BATCH", "NEARLY_FULL",
    "MAX_EXAMPLES", "MAX_EXAMPLE_CHARS",
    "MAX_TURNS", "MAX_WHY", "NEVER_IGNORE",
    "NEVER_IGNORE_FLOOR", "OPUS_PER_DAY", "SEVERITY_BY_STAKES", "SKIPPED",
    "SONNET_PER_DAY", "TIMEOUT_S", "UNREADABLE", "VERDICTS", "WATCH_FILE",
    "WATCH_RETRY_REPEATS", "WATCH_TTL_S", "Ledger", "expire",
    "first_look_prompt", "investigate_prompt", "never_ignore",
    "CASE_ANSWERED", "CLAIM_RULE", "DISMISS_RULE", "REFINE_SYSTEM",
    "investigate_system",
    "OWNER_ANSWERS_RULE", "answer_id",
    "note_withheld", "parse_case", "parse_dismissal", "parse_first_look",
    "rejudge_due", "tier_for", "watch", "watch_note", "watched",
    "DOOR_CLASSES", "READING_DOMAINS", "drivers_of", "leave_out_settled",
    "open_duration", "stated_open", "ungrounded_did_not_run",
    "device_aliases", "not_due", "look_tier",
    "investigation_tier", "investigations_a_day",
    "next_batch_limit", "shrunk_batch_limit", "grown_batch_limit",
]
