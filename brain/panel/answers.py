"""Answers — which presses a case offers, decided once, for every surface.

The Home feed put the same three buttons under every card — *Do it*, *Not
now*, *Wrong, because…* — on the argument that thirteen verbs was a row
nobody could hold in their head. Three was the right number and the wrong
three: **a yes/no question wore a button called Do it**, a flat battery
that needs a person's hands led with a press that promised brAIn would do
something, the dismiss was sometimes the one control that had wrapped out
of sight, and the rare verbs behind the ⋯ included the one press that
actually fitted the card. That is the complaint, in the words it arrived
in: *"Yes/no questions have a 'do it' button. There are lots of buttons. I
don't always see a dismiss. Some items are boiled down to 'change the
batteries' but I'm getting a 'disable the integration' prompt."*

So the buttons are **derived from the case**, here, and rendered by every
surface that shows one: the feed, the shared-volume mirror that Home
Assistant's Repairs page and the notification buttons are built from. One
derivation, because a card on the panel offering *Add to to-do* while the
same finding's Repairs entry offered *I've fixed it* is the same finding
asking two different questions.

Four rules.

**Every card has one primary, then Snooze · Ignore, always those words
and that order** (docs/design/ui-redesign-2026-10.md, "One queue, one
card"), so a row of buttons can be read without reading the words. The
primary is the one press that fits the card: *Go ahead* where brAIn could
work out a change (a read-only run that changes nothing), *Apply* once a
plan is on the card, *Add to To Do* where it needs a person's hands, *Done*
on a chore check, *Send* on a house-book question. A problem also shows
*Check again* (on a check's row) and *Dismiss* between the primary and
the pair, because a card that is old or no longer true is the commonest
card there is and those are the two presses that answer it. Everything
rarer — *Ask*, *Done*, *Fix* — is behind the ⋯, at most three. The
first cut of this module gave each situation its own vocabulary
(*Replaced it*, *It's back*, *It's off on purpose*) and what it taught
was that the row changed from card to card and had to be read every
time: *"this all feels really complicated"*. What a situation decides
now is the **reason** the Ignore box offers ("It's unplugged or switched
off on purpose."), never the buttons.

**Snooze is on every answerable card, and it is a snooze.** "I just
want to ignore this and you may bring it up later" is the commonest
answer to a card. It is the case's own `not_now`: nothing is settled,
nothing is taught, and brAIn picks when it comes back — sooner the more
it matters (`cases.SNOOZE_BY_STAKES`) — which the toast and History both
say. *Ignore* is the other no, and they are different claims: one is
"not this week", the other is "never raise this again", and only the
second teaches and only the second is for good.

**A press that needs hands is never led by a press that needs a run.**
`fixable` is the row's own claim about whose sentence the fix is, and a
card whose fix is *Replace the battery* leads with the to-do list, never
with a plan run: the run costs money to work out that a person has to
open a cover. Where brAIn could act, *Fix* leads, and what it drafts
is applied only by the *Apply* you press on the plan.

**Every answer names its route and its wire action**, so the panel does
not hold a second table of what a verb does, and the HA side can carry
the same press back as a request (`request` is `finding_requests`'
action name, or None for a press only the panel can make, like a plan
run whose progress has to be watched). *Done* and *Ask* sit
behind the ⋯ (`more`), because each is right for one card in twenty and
a row is what somebody reads on every one. The wire actions never change
with a label: Home Assistant's Repairs and the notification buttons key
on them.

Stdlib only, and it imports no store: `cases.py` and `findings_store.py`
both read it, and a module both of those import may import neither.
"""
from __future__ import annotations

import re

import fact_words
import textclip

# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------

# The situations a case can be in, as the feed reads them. Every one
# maps to a set of answers below; a case with none of these is `generic`.
SITUATIONS = (
    "battery", "unplugged", "stuck", "chore_check", "automation",
    "generic", "hands", "planned", "planning", "fixing", "change",
    "question", "opportunity", "chore", "chore_done", "watching",
    "fix_failed",
    # A registry tidy-up brAIn can propose for review (`tidy.py`), and a
    # question the house book needs a person to answer (`house_book.py`).
    "tidy", "gap",
    # A note brAIn filed for a person to read (`triage.is_note`): one press.
    "acknowledge",
    # A house change a trusted grown-up asked for in Minecraft, waiting for
    # a person (`minecraft_approvals.py`): Yes does exactly it, No does not.
    "approval",
    # A question whose step is something a person goes and does or looks at
    # (`asks_for_hands`): answered with Done, never Yes or No (#1421).
    "person_check",
    # An add-on stopped or crashed (#1688): Start now, or Leave stopped.
    "addon",
    # A lock's door sensor that disagrees with the door's contact sensor
    # (#1844): go by the contact sensor, or calibrate the lock's sensor.
    "door_sensors",
)

# How a question the Resident filed is answered (`resident.CASE_SCHEMA`'s
# `answer_with`, kept on the row by `findings_store`): "yes_no" for a claim
# a person answers yes or no, "done" for a step they go and do with their
# hands — look at a door, re-seat a cable — and say when it is done. A
# typed field the run that wrote the step fills, never a reading of the
# step's words.
ANSWER_WITH = ("yes_no", "done")

# Which kind of fault a Resident case says a thing has (the schemas' `fault`,
# kept on the row and on a Wrong's ledger entry by `findings_store`). It is
# what one answer and one open card cover (`past_answers._same_fault`): a
# Wrong about a probe's odd reading is no answer about the probe falling
# silent. Coarse on purpose, so two runs give one fault one word, and typed,
# so nothing reads it out of the claim.
FAULTS = ("reading", "silent", "state", "not_run", "battery", "setup")
# The same six for the prompts.
FAULT_WORDS = (
    '"reading" (a number too high, too low or stuck), "silent" (nothing is '
    'heard from it: offline, unavailable, out of date), "state" (it is in a '
    'state it should not be in, or has been for too long: a door open, a '
    'heater left on), "not_run" (it did not do something it should have '
    'done), "battery" (its battery or its signal), "setup" (how it, or an '
    'automation, is set up).')


def clean_fault(value) -> str:
    """One of `FAULTS`, exactly, or ""."""
    return value if isinstance(value, str) and value in FAULTS else ""

# A house-book question's answer, as the run that asked it typed it
# (#2496): `answer_hint`, what kind of answer is wanted ("a company or
# person and a phone number"), and `answer_prefill`, an answer brAIn
# already holds from a fact it cited, offered in the box to confirm or
# change. Both are the run's typed fields, never a reading of the question.
BOOK_HINT_MAX = 80
BOOK_PREFILL_MAX = 160
# The step a house-book question shows where it has no hint.
BOOK_STEP = "Reply in a few words with what you know."


def clean_book_hint(raw) -> str:
    """A hint as the box shows it: one short phrase, no sentence of its
    own ("a room and where in it"), or "" for anything else."""
    hint = " ".join(str(raw or "").split()).strip(" .;:")
    if not hint or len(hint) > BOOK_HINT_MAX or re.search(r"[?!]", hint):
        return ""
    return hint[0].lower() + hint[1:]


def book_step(hint) -> str:
    """What a house-book question asks the person to do, in one line: the
    hint when there is one ("Reply with a company or person and a phone
    number."), else the plain request. Where the answer goes is said once,
    over the questions, never on every one."""
    hint = clean_book_hint(hint)
    return f"Reply with {hint}." if hint else BOOK_STEP


# The answers a question brAIn asked offers to press (a note's, `areas/notes`):
# typed by whoever asked, and each one is an answer sent as it reads.
MAX_OPTIONS = 4
MAX_OPTION = 60


def clean_options(raw) -> list[str]:
    """Up to `MAX_OPTIONS` different short answers, each on one line."""
    out: list[str] = []
    for item in raw if isinstance(raw, (list, tuple)) else ():
        said = " ".join(item.split()) if isinstance(item, str) else ""
        if said and len(said) <= MAX_OPTION and said.casefold() not in (
                x.casefold() for x in out):
            out.append(said)
    return out[:MAX_OPTIONS]


# Which check ids read as which situation. Keyed on the id and never on
# the sentence, for the reason given in the module docstring; a new check
# lands in `generic` until somebody adds it here on purpose.
CHECK_SITUATIONS = {
    "dev.battery_low": "battery",
    "forecast.battery": "battery",
    "dev.unavailable": "unplugged",
    "dev.zwave_dead": "unplugged",
    "dev.zha_unseen": "unplugged",
    # A device gone quiet on its network is the same answer as one gone
    # unavailable: somebody may have unplugged it on purpose.
    "net.wifi_hung": "unplugged",
    "net.zwave_silent": "unplugged",
    "net.zigbee_silent": "unplugged",
    "dev.frozen": "stuck",
    "dev.implausible": "stuck",
    "base.unusual": "stuck",
    "chore.waiting": "chore_check",
    "chore.job_done": "chore_check",
    "chore.dehumidifier": "chore_check",
    "chore.water_low": "chore_check",
    "evening.left_open": "chore_check",
    # Names and rooms are what `tidy` proposes, so "Fix it" on these two is
    # the tidy run — a table to tick through — rather than a plan run that
    # would rename forty entities one tool call at a time.
    "reg.hardware_name": "tidy",
    "reg.no_area": "tidy",
    "reg.new_device": "tidy",
    "sys.addon_down": "addon",
    "addon.needed_stopped": "addon",
    "dev.door_disagree": "door_sensors",
}
# The house book files its gap questions under this source; their answer is
# typed, never a bare Yes.
HOUSE_BOOK_SOURCE = "house_book"
# A house change asked for in Minecraft that waits for approval
# (`minecraft_approvals.SOURCE`, spelled here because answers imports no
# panel module).
APPROVAL_SOURCE = "minecraft_approval"
# Every `auto.*` check is an automation problem, whatever its id.
AUTOMATION_PREFIX = "auto."

# The wire actions Home Assistant can carry back as a request
# (`finding_requests.ACTIONS`, minus `reply`, which is a turn and not an
# ending). Spelled here as well because the mirror is built from this
# module and the integration reads the mirror.
REQUEST_ACTIONS = ("todo", "fixed", "wrong", "snooze", "ack", "confirm")
# What each of those presses is CALLED, wherever it is offered — Needs you,
# Home Assistant's Repairs dialog and a phone's buttons. One table: the
# dialog said "I've fixed it" and "Not a problem here" while the card said
# Done and Ignore, which is one decision asked in two vocabularies.
# `notify_router.ACTION_LABELS` and the Repairs menu are read off this.
REQUEST_LABELS = {"todo": "Add to To Do", "fixed": "Done", "wrong": "Ignore",
                  "snooze": "Snooze", "ack": "Done", "confirm": "Yes",
                  "dismiss": "Dismiss", "reply": "Reply"}

# Morph files its dashboard suggestions here (`server._apply_morph_case`),
# and a suggestion is a yes/no question only the person can answer. Spelled
# here because this module is a leaf; `findings_store.MORPH_SOURCE` is the
# same word and the test holds the two equal.
MORPH_SOURCE = "morph"
# The Resident's own reports (`findings_store.RESIDENT_SOURCE`, the same
# word, held equal by `tests/test_resident_ignore_chips.py`).
RESIDENT_SOURCE = "resident"
# What a suggestion asks when it says nothing of its own.
MORPH_ASK = "Should Morph make this change to the dashboard?"
# A Morph question's words are Morph's, and Morph is not "I": the ask it
# sends names the speaker, and the card says who will make the change.
_MORPH_SPEAKER = "Should I "


def morph_question(claim, ask="") -> str:
    """The card's question for one of Morph's suggestions: the change, and
    the question it asks — "Move Kitchen above Dining — should Morph make
    this change to the dashboard?"."""
    claim = " ".join(str(claim or "").split())
    ask = " ".join(str(ask or "").split())
    if not ask.endswith("?"):
        ask = MORPH_ASK
    if ask.startswith(_MORPH_SPEAKER):
        ask = "Should Morph " + ask[len(_MORPH_SPEAKER):]
    if not claim:
        return ask
    if claim.endswith("?"):
        return claim
    return f"{claim.rstrip(' .!;:')} — {ask[0].lower()}{ask[1:]}"


def as_morph_question(row: dict) -> dict:
    """``row`` (a store row or a case) read as the question it is, when it
    is one of Morph's suggestions; any other row unchanged.

    Filed as an `opportunity` with the question in its `fix` and
    `fixable: False`, a suggestion read as a pair of hands — *Add to To Do ·
    Snooze · Ignore* — with no way to say yes, and *Add to To Do* told
    Morph `todo` rather than `accepted`. New rows are filed as questions;
    this is what makes a row stored the old way read the same, so its card,
    the mirror's answers and a notification's buttons all carry the Yes.
    A change brAIn made is not a suggestion any more."""
    if not isinstance(row, dict) or row.get("source") != MORPH_SOURCE:
        return row
    if row.get("status") == "fixed" or row.get("kind") == "change":
        return row
    fix = " ".join(str(row.get("fix") or "").split())
    asked = fix if fix.endswith("?") else ""
    claim = str(row.get("claim") or row.get("text") or "")
    if row.get("kind") != "question" or asked:
        claim = morph_question(claim, asked)
    return {**row, "kind": "question", "claim": claim,
            "fix": "" if asked else fix}

# How many presses a card shows before the ⋯. Five, on a problem: the
# primary, *Check again*, *Dismiss*, then *Snooze · Ignore*. The redesign
# cut it to three and put Check again behind the ⋯ and Dismiss nowhere,
# and the commonest card on a real house is one that is old or no longer
# true — so the two presses that answer that were the two missing ("the
# dismiss and check again buttons are useful"). Every other kind of card
# still shows three. On a phone the row wraps to two lines.
MAX_VISIBLE = 5

# The situations whose Ignore box opens with a reason already in
# it — the commonest correction for that kind of row, offered so the press
# that fits is one tap and still edits. Every other situation opens empty.
PREFILL = {
    "unplugged": "It's unplugged or switched off on purpose.",
    "stuck": "That is normal for this sensor.",
}
# The situations on which brAIn is never offered as the one to fix it,
# whatever the row claims: each is a thing a person does with their hands,
# and a plan run that concludes "open the cover" is money spent to say so.
HANDS = ("battery", "unplugged", "stuck", "chore_check", "hands")


def _answer(verb: str, label: str, hint: str, *, route: str, words: str = "",
            request: str | None = None, primary: bool = False,
            note: bool = False, prefill: str = "", done: str = "",
            method: str = "POST") -> dict:
    """One press. `note` says the press opens the reason box first;
    `prefill` is the reason it offers when the situation already knows
    the commonest one (a device switched off on purpose). `words` is a
    reason already given, sent with the press and with no box."""
    out = {
        "verb": verb, "label": label, "hint": hint, "route": route,
        "method": method, "request": request, "primary": primary,
        "note": note, "prefill": prefill, "done": done or label,
    }
    return out | {"words": words} if words else out


# ---------------------------------------------------------------------------
# The situation
# ---------------------------------------------------------------------------

def asks_for_hands(case: dict) -> bool:
    """Whether a findings-store question is a step for a person rather than
    a yes/no question: "look at the door sensor once; if it is shut, replace
    the battery" is answered by doing it ("okay, did that, we good" — the
    owner, #1421), and Yes or No answers nothing it asked.

    Read off typed fields only: the run's own `answer_with`, and for a row
    filed before that field existed, whether the run that wrote its step
    (`fix_by: resident`) also wrote an errand (`todo_text`), which its
    contract leaves empty when nothing needs doing — and the step is an
    instruction. Decided on the step alone: every `question` claim is
    phrased as a question, the owner's own row included ("is the door
    sensor reading right?" over "look at it once: if it is shut, replace
    the battery"), so the claim's "?" tells nothing. A step asked as a
    question (ending "?", the test `as_morph_question` and
    `morph_bridge.ask_line` read a question by) is a yes/no question that
    happens to carry a `todo_text`, and keeps Yes and No (#1427). A
    legacy row with no step is not read as an errand at all: where the
    fields cannot tell, it stays a question."""
    if case.get("kind") != "question":
        return False
    if (case.get("origin") or {}).get("store") != "findings":
        return False
    said = case.get("answer_with")
    if said in ANSWER_WITH:
        return said == "done"
    step = str(case.get("fix") or "").strip()
    return (case.get("fix_by") == "resident"
            and bool(str(case.get("todo_text") or "").strip())
            and bool(step) and not step.endswith("?"))


def situation(case: dict) -> str:
    """Which of `SITUATIONS` this case is in.

    Reads the case as `cases.py` builds it: `kind`, `status` (the case's
    four words), `origin.store`, `source`, `fixable`, and — for a finding
    — `finding_status`, the store's own word, because `planned`, `fixing`
    and `planning` are three different screens and the case status folds
    two of them into `acting`.
    """
    kind = case.get("kind")
    status = case.get("status") or "open"
    store = (case.get("origin") or {}).get("store") or ""
    fstatus = case.get("finding_status") or ""

    if store == "todo":
        return "chore_done" if status == "done" else "chore"
    if case.get("informational") is True and fstatus != "fixed":
        return "acknowledge"
    if case.get("source") == APPROVAL_SOURCE and store == "findings":
        return "approval"
    if kind == "question" and (case.get("source") == HOUSE_BOOK_SOURCE
                               or case.get("asked") is True):
        return "gap"
    if asks_for_hands(case):
        return "person_check"
    if kind == "question" or store == "hypotheses":
        return "question"
    # An opportunity is a PROPOSAL — a config brAIn wrote and Accept puts
    # into Home Assistant — only when it lives in that store. One the
    # Resident filed into the findings store has no config behind it, so
    # *Make the change* and *Try it for a week* were presses with nothing
    # to write or replay; it gets a finding's row instead (Fix it where
    # brAIn could, Add to To Do, Dismiss, Not a problem).
    if store == "proposals" or (kind == "opportunity" and store != "findings"):
        return "opportunity"
    if kind == "change" or fstatus == "fixed":
        return "change"
    if fstatus == "planned":
        return "planned"
    if fstatus == "planning":
        return "planning"
    if fstatus == "fixing":
        return "fixing"
    if status == "watching":
        return "watching"

    source = str(case.get("source") or "")
    check = source[len("check:"):] if source.startswith("check:") else ""
    if check in CHECK_SITUATIONS:
        base = CHECK_SITUATIONS[check]
        # A tidy-up a person said needs their own hands is theirs.
        if base == "tidy" and not case.get("fixable"):
            base = "hands"
    elif check.startswith(AUTOMATION_PREFIX):
        base = "automation"
    else:
        base = "generic" if case.get("fixable") else "hands"
    # A fix run has already been here, and what it concluded decides the
    # first press more than the rule's own `fixable` does. `needs_you` is
    # the fixer saying a person has to do this — `fixable` is the row's
    # claim from before anybody looked, and leading with *Fix it* on it
    # bought another plan run to reach the same conclusion — so it is a
    # pair of hands, keeping the check's own situation (and the reason
    # its box opens with) where that already was one. `failed` is a run
    # that did not finish: trying again is a fair press, and it is behind
    # the ⋯ rather than leading, because the second attempt is the one
    # that should be read about first.
    if fstatus == "needs_you":
        return base if base in HANDS else "hands"
    if fstatus == "failed" and base not in HANDS:
        return "fix_failed"
    return base


# ---------------------------------------------------------------------------
# The answers
# ---------------------------------------------------------------------------

# The start of `plan_ops.LEGACY_PLAN`, the one refusal whose own remedy is
# to press Fix it again. Spelled here because this module is a leaf and may
# not import `plan_ops`; a test holds the two together.
LEGACY_PLAN_MARK = "this plan was written before brAIn checked"


def plan_refused(plan) -> bool:
    """Whether a plan run already concluded brAIn will not make this change.

    A plan on an open row is what a Cancel left behind, or a run that said
    "this needs you" or could not turn the fix into operations. Offering
    *Fix it* over it buys another plan run to reach the same sentence that
    is printed on the card — so the press goes, and the ⋯'s *Work out what
    to change* stays for somebody who thinks the house has moved since.
    A plan written before plans were operations is the exception: its own
    sentence says to press Fix it again.
    """
    if not isinstance(plan, dict) or not plan:
        return False
    if plan.get("can_fix") and plan.get("ops"):
        return False
    if not (plan.get("summary") or plan.get("steps") or plan.get("at")
            or plan.get("ops_refused") or plan.get("needs_you")):
        return False
    return not str(plan.get("ops_refused") or "").startswith(LEGACY_PLAN_MARK)


def _finding_key(case: dict):
    return (case.get("origin") or {}).get("key")


def plan_is_legacy(plan) -> bool:
    """A plan written before plans were operations: nothing in it can be
    approved, and its remedy is to plan again (`plan_ops.LEGACY_PLAN`)."""
    return isinstance(plan, dict) and str(
        plan.get("ops_refused") or "").startswith(LEGACY_PLAN_MARK)


# What a card's ⋯ may hold at most. The design doc's own number: a menu
# longer than three is a second button row nobody reads.
MAX_MORE = 3


def _wrong(case_id: str, prefill: str = "", label: str = REQUEST_LABELS["wrong"],
           hint: str = "") -> dict:
    """The correction. It is `wrong` on every card, always opens the reason
    box (optional — the reason is the half that teaches), and settles the
    row for good. Called **Ignore**: "never raise this again" is what the
    press does, whatever brought somebody to it."""
    return _answer(
        "wrong", label,
        hint or "Never raise this again. Say why if you like — brAIn learns "
        "from the reason, not just the press.",
        route=f"/api/case/{case_id}/wrong", request="wrong", note=True,
        prefill=prefill, done="Ignored — brAIn won't raise this again")


def _snooze(case_id: str, question: bool = False) -> dict:
    """The snooze. Off the list for now, nothing settled, nothing taught,
    and brAIn picks when it comes back.

    A question says so in its own words, because what it does is
    different in one way that matters: a guess is not "still true or
    not", it is asked again — and while it is away it stops holding up
    the next one (`hypotheses.snooze`)."""
    if question:
        return _answer(
            "not_now", REQUEST_LABELS["snooze"],
            "Hide it for now. brAIn asks again later, and asks something "
            "else meanwhile — nothing is recorded either way.",
            route=f"/api/case/{case_id}/not_now", request="snooze",
            done="Snoozed")
    return _answer(
        "not_now", REQUEST_LABELS["snooze"],
        "Hide it for now. Nothing is recorded — it comes back later if it's "
        "still true, sooner the more it matters.",
        route=f"/api/case/{case_id}/not_now", request="snooze",
        done="Snoozed")


# Dismiss on the repair of a broken dashboard card (`dismiss_waits`).
_WAITS = ("Close this for now. Nothing is recorded, and brAIn asks again in a "
          "week if the card is still broken. No ends it.")


# What the two answers to a question about a rule's reports do, so each says
# its result: "Yes" to "hear about these again?" beside "Yes" to "stop these?"
# is one word for opposite things. ``mute`` on the case says which it asks
# (`mute_asks`). (Yes, what it does, No, what it does)
MUTE_ANSWERS = {
    "again": ("Tell me again", "Let this rule report again, starting with "
              "what it is holding back now.",
              "Keep it quiet", "Go on ignoring this rule. brAIn will not ask "
              "again."),
    "stop": ("Stop these", "Stop raising reports like this, and take what is "
             "open off the list.",
             "Keep them coming", "Go on raising them. brAIn asks again only if "
             "many more are marked wrong."),
}


def mute_asks(source, text) -> str:
    """Whether a question about a rule's reports asks to hear them "again" or
    to "stop" them, by the text it was filed under (`mutes.AGAIN`), or ""."""
    if source != "mute_offer":
        return ""
    return "again" if str(text or "").startswith("Hear about ") else "stop"


def _yes(case_id: str, case: dict) -> dict:
    """**Yes** to a question. It says it goes into memory only where there is
    something to file: a finding that is a question and nothing else, with no
    word on what a Yes would teach, is kept in History alone."""
    guess = (case.get("origin") or {}).get("store") == "hypotheses"
    files = guess or fact_words.states(case.get("claim"),
                                       case.get("memory_hint") or "")
    return _answer(
        "yes", "Yes", "That's right. " + (
            "It becomes a plain fact in memory." if files
            else "Your answer is kept in History."),
        route=f"/api/case/{case_id}/do",
        request=("confirm" if (case.get("origin") or {}).get("store")
                 == "findings" else None),
        done="Filed into memory" if files else "Answered")


def _dismiss_question(case_id: str, hint: str = "") -> dict:
    """**Dismiss** on a question, and every question has it: the card closes
    and nothing is recorded as an answer — no memory line, nothing on the
    producer's scorecard, nothing about other questions — and the same
    question is not asked again.

    Yes, No and Snooze are three answers to a question that makes sense;
    this is "never mind", for one that does not or that nobody cares to
    answer. The verb is `not_applicable`, the ending's own name, because a
    problem's `dismiss` drops the row and keeps no key: a question dropped
    that way was asked again by the next pass. It carries no `request`:
    Repairs adds its own Dismiss, which ends a question the same way
    (`requests._apply_finding_requests`)."""
    return _answer(
        "not_applicable", "Dismiss",
        hint or "Close this question without answering it. Nothing is "
        "recorded, and brAIn won't ask it again.",
        route=f"/api/case/{case_id}/not_applicable", done="Dismissed")


def _todo(case_id: str, primary: bool = False) -> dict:
    return _answer(
        "todo", REQUEST_LABELS["todo"],
        "You'll handle it. It goes on To Do, and brAIn won't raise it "
        "again while it's there.",
        route=f"/api/case/{case_id}/do", request="todo", primary=primary,
        done="Added to To Do")


def _done(key, primary: bool = False, note: bool = False) -> dict:
    """*Done*: a person dealt with it. ``note`` opens the box first, for a
    check somebody went and did, where what they found ("it was shut; the
    lock's sensor was off") is worth more than that they did it. The box
    is optional: an empty one sends the press as it is."""
    answer = _answer(
        "done", REQUEST_LABELS["fixed"],
        "It's handled. brAIn records that and stops raising it.",
        route=f"/api/finding/{key}/done", request="fixed", primary=primary,
        note=note, done="Done — recorded")
    if note:
        answer["hint"] = ("You checked it and it's dealt with. Say what you "
                          "found if you like — it goes into memory.")
        answer["ask"] = "What did you find? Optional — it goes into memory."
        answer["placeholder"] = "It was shut. The lock's door sensor was off."
    return answer


# The press that lets brAIn make the change itself (#451): "hey I can fix
# this, go ahead?" in the owner's words. Behind the ⋯, where a plan run
# already concluded a person's hands are needed, the same press is "Fix" —
# a second try, never the card's answer.
GO_AHEAD = "Go ahead"


def _plan(key, primary: bool = False, fix: str = "",
          label: str = GO_AHEAD) -> dict:
    """**Fix**: a short box holding the card's own suggested change, which
    the person may edit or replace, then the read-only plan run with what
    they sent as the agreed change (`_run_plan`'s `change`, the same brief
    a discussion's `plan` resolution hands it). Never Apply: it changes
    nothing, and Apply is the press that consents to what it drafts.

    It was a bare press called **Plan**, which bought a plan nobody had
    said anything about and was the button nobody pressed. `instruct`
    tells the panel to open the box; the wire id stays `fix`, because the
    HA mirror, Repairs and the notification actions read it."""
    answer = _answer(
        "fix", label,
        "Say what to change — brAIn's suggestion is already in the box. It "
        "shows exactly what it will change, and nothing changes until you "
        "press Apply.",
        route=f"/api/finding/{key}/fix", primary=primary,
        prefill=" ".join(str(fix or "").split()),
        done="Working out the change — nothing has changed yet")
    answer["instruct"] = True
    answer["ask"] = ("What should brAIn change? Edit its suggestion or write "
                     "your own.")
    answer["placeholder"] = "Turn the hall light off at 23:00 instead."
    return answer


def _ask(key) -> dict:
    return _answer(
        "discuss", "Ask",
        "Talk it through with brAIn, in a chat about this card. Any change "
        "it suggests still asks you first.",
        route=f"/api/finding/{key}/discuss", done="Opened a chat about it")


def _recheck(key) -> dict:
    return _answer(
        "recheck", "Check again", "Run the check that found this again, "
        "now. If the problem has gone, the card goes with it.",
        route=f"/api/finding/{key}/recheck", done="Checked again")


def _dismiss(key) -> dict:
    """Off the list, nothing recorded. For a card that is old or no longer
    relevant: it is neither right nor wrong, so it teaches nothing and
    comes back only if something reports it again."""
    return _answer(
        "dismiss", "Dismiss",
        "Clear it off — it's old or no longer relevant. Nothing is "
        "recorded, and it comes back only if it's reported again.",
        route=f"/api/finding/{key}", method="DELETE", done="Dismissed")


def _problem_row(case: dict, lead: dict, prefill: str = "",
                 second: dict | None = None) -> list[dict]:
    """A problem's row: the primary, then *Check again* (a check's row —
    it is free and answers "is this still true" on the spot), *Dismiss*
    (old or no longer relevant), then *Snooze · Ignore*. A ``second``
    answer to the same question (*No, remove* beside *Yes, use it*) takes
    Check again's place, which `more` then puts behind the ⋯."""
    cid = str(case.get("id") or "")
    key = _finding_key(case)
    out = [lead]
    if second:
        out.append(second)
    elif str(case.get("source") or "").startswith("check:"):
        out.append(_recheck(key))
    out += [_dismiss(key), _snooze(cid), _wrong(cid, prefill=prefill)]
    return out[:MAX_VISIBLE]


def replied(case: dict) -> bool:
    """Whether somebody replied under this card and brAIn answered: the
    thread's last turn is brAIn's, after one of theirs (#1990). Read off
    who said each turn, never off the words."""
    turns = [t for t in case.get("thread") or [] if isinstance(t, dict)]
    return (len(turns) >= 2 and turns[-1].get("who") == "brain"
            and any(t.get("who") == "you" for t in turns[:-1]))


# How brAIn's turn starts under a reply it could not read, where it was
# written before such a turn carried its mark.
COULD_NOT_READ = "brAIn could not read that just now."
# `findings_store.MAX_NOTE`, spelled here because this module is a leaf.
MAX_REASON = 400


def _not_read(turn: dict) -> bool:
    """Whether this turn of brAIn's says the reply above it was not read
    (`unread`, `areas/kept_replies`)."""
    return turn.get("who") == "brain" and (
        turn.get("unread") is True
        or str(turn.get("text")).startswith(COULD_NOT_READ))


def unread_reply(case: dict) -> str:
    """What the person wrote since brAIn last answered, on a card whose
    last turn says nobody read it, or "". Several replies are one reason,
    in the order they were typed: one said again is there once, and the
    oldest go first where a reason has no room for them all."""
    turns = [t for t in case.get("thread") or [] if isinstance(t, dict)]
    if not turns or not _not_read(turns[-1]):
        return ""
    words, had = "", set()
    for turn in reversed(turns):
        if turn.get("who") == "brain":
            if _not_read(turn):
                continue
            break
        said = " ".join(str(turn.get("text") or "").split())
        key = said.casefold().rstrip(" .!")
        if not said or key in had:
            continue
        had.add(key)
        if words:
            said += (" " if said[-1] in ".!?" else ". ") + words
            if len(said) > MAX_REASON:
                break
        words = said
    return textclip.clip(words, MAX_REASON)


# What a card says under a reply brAIn did not answer: one it will read again
# by itself (`waiting`), and one it leaves to a press of Try again.
# The third is where brAIn had begun on what they asked, or cannot tell, and the
# last a reply somebody wrote again after.
KEPT_SAID = "I have your reply and will get to it."
AGAIN_SAID = ("I could not finish answering that. I still have your words: "
              "press Try again in brAIn.")
PARTLY_SAID = ("I stopped partway through that, so some of it may already be "
               "done. I still have your words: if it is not, press Try again "
               "in brAIn.")

OVER_SAID = ("You wrote again before I got to this, so I left it. If you still "
             "want it, press Try again in brAIn.")


def shown_thread(thread) -> list[dict]:
    """A card's conversation for a page, which draws every reply since
    brAIn last read one: `unread` is on each turn that says a reply was not
    read, the ones written before that mark existed too. Those asked for the
    words again, and nobody is asked for words the card still holds."""
    def shown(turn):
        if not isinstance(turn, dict) or not _not_read(turn):
            return turn
        text = str(turn.get("text"))
        if text not in (KEPT_SAID, AGAIN_SAID, PARTLY_SAID, OVER_SAID):
            text = AGAIN_SAID if text.startswith(COULD_NOT_READ) else PARTLY_SAID
        return turn | {"unread": True, "text": text}
    return [shown(t) for t in thread or []]


def one_press(case: dict, rows=()) -> bool:
    """Whether the words of a reply nobody read may ignore this card in one
    press, beside the plain Ignore. The one rule, for a case's row (``rows``)
    and for a card no case covers: only on a card known not to be serious
    (`serious` is False, `stop_watching._serious`; where nothing says so it
    is), never on a question, and only where the row has room for one more.
    Check again takes no room: the page keeps it behind the ⋯. Anywhere else
    the words wait in the box the plain Ignore opens."""
    return (case.get("serious") is False
            and as_morph_question(case).get("kind") != "question"
            and sum(a["verb"] != "recheck" for a in rows) < MAX_VISIBLE)


def answers(case: dict) -> list[dict]:
    """The visible presses for this case (`_answers`), and, where a reply
    was not read, its words as a reason to ignore the card (`one_press`): a
    press of its own after the lead, or already in the box that Ignore (No
    on a question) opens. The press never leads, because nobody knows yet
    that the words were a no, and it never takes another press's place."""
    rows = _answers(case)
    words = unread_reply(case)
    at = next((i for i, a in enumerate(rows) if a["note"]
               and a["route"].endswith("/wrong")), None) if words else None
    if at is None:
        return rows
    ignore = rows[at]
    if ignore["primary"] or not one_press(case, rows):
        rows[at] = ignore | {"prefill": words}
        return rows
    rows.insert(1, _answer(
        ignore["verb"], f"{ignore['label']} for that reason",
        "Ignore this, and keep what you wrote as the reason.",
        route=ignore["route"], words=words, done=ignore["done"]))
    return rows


def _answers(case: dict) -> list[dict]:
    """The visible presses for this case, in order, primary first.

    One primary, then the **Snooze · Ignore** pair wherever a card can be
    put off or waved away — always those words, always that order, so a
    row can be read without reading the words. Empty for a case nothing
    can be pressed on — a run in flight — and the caller renders the
    phase line instead. Never more than `MAX_VISIBLE`.
    """
    sit = situation(case)
    cid = str(case.get("id") or "")
    key = _finding_key(case)
    plan = case.get("plan") or {}
    # Statistics that were cleaned up (`old_statistics`) do not come back, and
    # a button that says they do is worse than none.
    for_good = any(o.get("op") == "clean_statistics"
                   for o in plan.get("ops") or [])

    if sit in ("planning", "fixing"):
        return []

    if sit == "planned":
        if plan.get("can_fix") and not plan_is_legacy(plan):
            lead = _answer(
                "apply", "Apply", "brAIn makes exactly these changes now, "
                "then reports back. " + ("This cannot be undone." if for_good
                                         else "Undo puts them back."),
                route=f"/api/finding/{key}/apply", primary=True,
                done="Applying — brAIn is making the change")
        elif plan_is_legacy(plan):
            # "This plan is out of date." The remedy is to plan again.
            lead = _plan(key, primary=True, fix=case.get("fix"))
        else:
            # brAIn will not make this change: a person's hands.
            lead = _todo(cid, primary=True)
        return _problem_row(case, lead)

    if sit == "acknowledge":
        return [_answer(
            # "Done", the action vocabulary's word for an acknowledgement
            # (a change brAIn made carries the same press).
            "ack", "Done", "Clear it off the list — it is something "
            "brAIn wanted you to know, not something to fix.",
            route=f"/api/case/{cid}/do", request="ack", primary=True,
            done="Got it")]

    if sit == "addon":
        # One add-on per row (#1688). Leave stopped is the Ignore: the row's
        # text is the add-on's, shared by the row about what needs it, so
        # one answer settles both.
        return [
            _answer("start", "Start now", "Start the add-on now through the "
                    "Supervisor. Nothing else changes.",
                    route=f"/api/finding/{key}/start_addon", primary=True,
                    done="Starting it"),
            _wrong(cid, label="Leave stopped",
                   prefill="I stopped it on purpose.",
                   hint="It stays stopped, and brAIn stops raising it and "
                        "the integration that needs it."),
            _snooze(cid)]

    if sit == "door_sensors":
        # The answer the house can give on the spot comes first, the errand
        # in the lock's own app second (#1844). It is the Ignore, worded as
        # what it means here: brAIn already goes by the sensor on the frame,
        # and the press stops the report (`checks.doors._corrected`). The row
        # is about the one at fault, and the frame's is the second one read.
        seen = [e.get("entity") for e in case.get("evidence") or ()
                if isinstance(e, dict)]
        frame = str(case.get("entity_id") or "") in seen[1:2]
        return [
            _wrong(cid, label="Ignore the sensor on the frame" if frame
                   else "Ignore the lock's door sensor",
                   prefill="The sensor on the door frame is off." if frame
                   else "The lock's door sensor is off; the sensor on the "
                        "door frame is right.",
                   hint="brAIn stops raising this. Say why if you like."
                   if frame else
                   "brAIn keeps going by the sensor on the door frame and "
                   "stops raising this. Say why if you like.") | {
                "primary": True},
            _todo(cid), _dismiss(key), _snooze(cid)]

    if sit == "change":
        out = [_answer(
            "ack", "Done", "Clear it off the list — what brAIn changed is "
            "already in memory.", route=f"/api/case/{cid}/do",
            request="ack", primary=True, done="Done")]
        if case.get("fix_started") and case.get("fix_ended") and not for_good:
            out.append(_answer(
                "unfix", "Undo", "Put back every file brAIn changed and "
                "reload Home Assistant. Service calls it made are listed, "
                "not reversed.", route=f"/api/finding/{key}/unfix",
                done="Put back — read what it says"))
        return out

    if sit == "gap" and case.get("asked") is True:
        # A question brAIn asked about the house (`findings_store.as_asked`):
        # the answer is typed, and it goes into memory beside the question.
        answer = _answer(
            "answer", "Send", "Say what you know. It goes into memory with "
            "the question, in your words.",
            route=f"/api/question/{key}/answer", primary=True, note=True,
            done="Filed into memory")
        answer["ask"] = ("Your answer goes into memory exactly as you write "
                         "it — never type a code or a password here.")
        answer["placeholder"] = "The dog goes out then."
        answer["options"] = clean_options(case.get("answer_options"))
        return [answer, _snooze(cid), _dismiss_question(cid)]

    if sit == "gap":
        # What to type, from the question's own typed hint, and what brAIn
        # already holds as the box's first text (#2496). What the house
        # book is is said once over the questions (Needs you), not here.
        hint = clean_book_hint(case.get("answer_hint"))
        answer = _answer(
            "answer", "Send", "Say what you know. It goes into memory, and "
            "the house book uses it next time.",
            route=f"/api/house_book/question/{key}/answer", primary=True,
            note=True, done="Filed into memory for the house book",
            prefill=" ".join(str(case.get("answer_prefill") or "").split())
            [:BOOK_PREFILL_MAX])
        answer["ask"] = (book_step(hint)
                         + " Never type a code or a password here.")
        answer["placeholder"] = (hint[0].upper() + hint[1:] if hint
                                 else "Behind the boiler, the red lever.")
        # Dismiss rather than Ignore: Ignore is a Wrong, and a Wrong
        # files "Not a problem in this home: House book: where is…" into
        # memory and a mark against the house book on the scorecard, for a
        # question that was simply irrelevant.
        return [answer, _snooze(cid), _dismiss_question(cid)]

    if sit == "tidy":
        # A new device's card is about that device, and so is its table.
        one = case.get("source") == "check:reg.new_device"
        return _problem_row(case, _answer(
            "fix", GO_AHEAD, "brAIn suggests "
            + ("a name and a room for it" if one
               else "names, rooms and aliases")
            + " in this house's own style, as one card to review. Nothing "
            "changes until you press Apply on it.",
            route=f"/api/tidy/run/{key}" if one else "/api/tidy/run",
            primary=True, done="Suggesting — they arrive as one card here"))

    if sit == "approval":
        return [
            _answer("yes", "Yes", "Approve it: brAIn does exactly this now, and tells "
                    "them in the game when it is done.", route=f"/api/case/{cid}/do",
                    request="confirm", primary=True, done="Approved"),
            _snooze(cid),
            _answer("no", "No", "Don't do it. They are told in the game that it "
                    "wasn't approved.", route=f"/api/case/{cid}/wrong",
                    request="wrong", done="Not approved"),
            _dismiss_question(cid, "Close this question without answering "
                              "it. Nothing is done, and they are told in the "
                              "game that it wasn't approved."),
        ]

    if sit == "person_check":
        # A step for a person's hands, asked as a question (#1421): Done is
        # the answer, with what they found if they want to say; To Do is
        # "later"; Ignore is the way to say the step is wrong; Dismiss
        # says nothing at all.
        return [_done(key, primary=True, note=True), _todo(cid),
                _snooze(cid), _wrong(cid), _dismiss_question(cid)]

    if sit == "question" and isinstance(case.get("checks"), list) and case["checks"]:
        # *Updates to check* (#1944): every line carries its own Yes and
        # No, so the card's row is what is left — put it off, or say none
        # of it fits — and once every line has an answer, Done closes it.
        if all(c.get("answer") for c in case["checks"]):
            return [_answer("ack", "Done", "Close this card. The answers "
                            "stand; each line's Undo goes with it.",
                            route=f"/api/case/{cid}/do", primary=True,
                            done="Closed")]
        return [_snooze(cid), _dismiss_question(cid)]

    if sit == "question" and replied(case):
        # Somebody replied and brAIn answered without settling it (#1990):
        # Yes is no longer the one press the card leads with, because the
        # reply did not confirm it, and the rest of the row moves behind
        # the ⋯ — Yes · No · Respond, the reply above them.
        # A question about a rule's reports keeps the names its text uses.
        yes, does, no, keeps = MUTE_ANSWERS.get(case.get("mute")) or (
            "", "", "No", "Not right — say why if you can.")
        return [
            _yes(cid, case) | ({"label": yes, "hint": does,
                                "done": "Answered"} if yes else {}),
            _answer("no", no, keeps,
                    route=f"/api/case/{cid}/wrong", request="wrong",
                    note=True, done="Noted"),
        ]

    if sit == "question" and case.get("mute") in MUTE_ANSWERS:
        yes, does, no, keeps = MUTE_ANSWERS[case["mute"]]
        return [
            _yes(cid, case) | {"label": yes, "hint": does, "primary": True,
                               "done": "Answered"},
            _answer("no", no, keeps, route=f"/api/case/{cid}/wrong",
                    request="wrong", note=True, done="Noted"),
            _snooze(cid), _dismiss_question(cid),
        ]

    if sit == "question":
        return [
            # Yes and No are the answer, not a verb: a guess is a yes/no
            # question and a button called anything else asks somebody to
            # translate.
            _yes(cid, case) | {"primary": True},
            # `request="wrong"`: a question the Resident filed is a finding
            # row, so Home Assistant's Repairs and a notification can carry
            # *No* back as the same correction the tab makes.
            _answer("no", "No", "Not right — say why if you can, and the "
                    "reason retires every guess built on the same "
                    "misreading.", route=f"/api/case/{cid}/wrong",
                    request="wrong", note=True, done="Noted"),
            _snooze(cid, question=(case.get("origin") or {}).get("store")
                     == "hypotheses"),
            # "Sometimes the question it asks is irrelevant": neither Yes,
            # No nor later — the card closes and nothing is recorded.
            _dismiss_question(cid, _WAITS if case.get("dismiss_waits") else ""),
        ]

    if sit == "opportunity":
        return [
            _answer("accept", "Apply", "Write it into Home Assistant and "
                    "reload. Undo takes it straight back out.",
                    route=f"/api/case/{cid}/do", primary=True,
                    done="Applied — Undo puts it back"),
            _snooze(cid),
            _answer("decline", "Ignore", "Not for this house. Say why if "
                    "you like, and the reason reaches every future "
                    "suggestion.", route=f"/api/case/{cid}/wrong", note=True,
                    done="Ignored"),
        ]

    if sit == "chore":
        return [
            _answer("complete", "Done", "Tick it off. This is the moment "
                    "the fact goes into memory.", route=f"/api/case/{cid}/do",
                    primary=True, done="Done — written into memory"),
            _snooze(cid),
            _answer("drop", "Ignore", "Take it off the list for good: "
                    "brAIn will not raise it again.",
                    route=f"/api/case/{cid}/wrong", done="Ignored"),
        ]

    if sit == "chore_done":
        return [_answer("reopen", "Restore", "Back onto To Do, "
                        "undone.", route=f"/api/todo/{key}/reopen",
                        primary=True, done="Back on To Do")]

    if sit == "watching":
        return [
            _answer("elevate", "Restore", "brAIn looked and decided not to "
                    "bother you. This puts it back in the queue as the check "
                    "filed it.", route=f"/api/finding/{key}/elevate",
                    primary=True, done="Back in the queue"),
            _wrong(cid),
        ]

    # -- problems: one primary, then Snooze · Ignore -------------------------
    # A chore check (empty the dishwasher, shut the back door) is the one
    # problem whose honest first press is "Done": the work is minutes and
    # putting it on a list is sillier than doing it. Everything else leads
    # with Fix where brAIn could act and the list where it could not.
    if sit == "chore_check":
        return _problem_row(case, _done(key, primary=True))
    if (sit not in HANDS and sit != "fix_failed" and case.get("fixable")
            and not plan_refused(plan)):
        # The button names the change where the check worked one out
        # ("Remove the step", #1640); otherwise Go ahead.
        offered = _fix_choices(case)
        if offered:
            # A replacement the check found is a yes/no on the card (#1838):
            # each press opens the Fix box holding its own change.
            first, other = offered
            return _problem_row(
                case, _plan(key, primary=True, fix=first["change"],
                            label=first["label"]),
                prefill=PREFILL.get(sit, ""),
                second=_plan(key, fix=other["change"], label=other["label"]))
        lead = _plan(key, primary=True, fix=case.get("fix"),
                     label=str(case.get("fix_label") or "") or GO_AHEAD)
    else:
        lead = _todo(cid, primary=True)
    return _problem_row(case, lead, prefill=PREFILL.get(sit, ""))


def _fix_choices(case: dict) -> list[dict]:
    """A check's two answers to a change it found (`fix_choices`, #1838),
    each with words and a change, or []."""
    offered = case.get("fix_choices")
    if not isinstance(offered, list) or len(offered) != 2:
        return []
    if not all(isinstance(c, dict) and c.get("label") and c.get("change")
               for c in offered):
        return []
    return offered


# ---------------------------------------------------------------------------
# Who acts
# ---------------------------------------------------------------------------
#
# "It's kind of unclear when I need to do something vs it": every card on
# Needs you says, on its face and in one line, whose move it is — and the
# line is READ OFF the card's own primary press rather than decided a second
# time, so the sentence and the button under it can never disagree. Where
# brAIn can make the change itself the card says so and leads with *Go
# ahead*; where a person's hands are needed it says "This needs you." and
# leads with *Add to To Do* (or *Done*); a question says brAIn needs an
# answer. Never both and never neither: one primary is one line.
WHO = ("brain", "you", "answer", "told")
# Which primary press means which of `WHO`. A verb that is in none of these
# is a card nothing can be pressed on, which carries no line.
WHO_OF_VERB = {
    "fix": "brain", "apply": "brain", "accept": "brain",
    "todo": "you", "done": "you", "complete": "you",
    "yes": "answer", "confirm": "answer", "answer": "answer",
    "ack": "told", "elevate": "told", "reopen": "told",
}
# The words, with the household's chosen name for the assistant in place of
# `{name}` (`personality.assistant_name`, which the caller passes: this
# module is a leaf and reads no file). A suggestion is set up rather than
# fixed, and a change brAIn already made is news rather than a request.
WHO_LINES = {
    "brain": "{name} can fix this.",
    "you": "This needs you.",
    "answer": "{name} needs an answer.",
}
WHO_SPECIAL = {
    "opportunity": "{name} can set this up.",
    "change": "{name} made this change.",
    "acknowledge": "Nothing to do — {name} is letting you know.",
    "watching": "{name} set this aside.",
    "chore_done": "You finished this.",
}
DEFAULT_NAME = "brAIn"
# The stock lines that say only that the card waits on the person. Needs
# you's own heading ("3 things need you") and its section titles
# ("Questions for you") already say that, so the panel does not draw them
# there: three question cards each saying "brAIn needs an answer." under
# "Questions for you" is one sentence shown four times. Every other line
# (brAIn can fix it, a reply, a change made) says something the headings
# do not, and stays. Repairs and Morph have no such heading and keep it.
RESTATES_HEADING = ("you", "answer")


def restates_heading(who: str, situation_: str = "") -> bool:
    """Whether `who_line(who, …, situation_)` is a stock line that only
    repeats Needs you's heading."""
    return who in RESTATES_HEADING and not (
        situation_ and situation_ in WHO_SPECIAL)


def who_line(who: str, name: str = DEFAULT_NAME, situation_: str = "") -> str:
    """The sentence for one of `WHO`, or "" for none."""
    name = " ".join(str(name or "").split()) or DEFAULT_NAME
    words = WHO_SPECIAL.get(situation_) if situation_ else None
    if words is None:
        words = WHO_LINES.get(who, "")
    return words.replace("{name}", name)


def who_acts(case: dict, name: str = DEFAULT_NAME,
             visible: list[dict] | None = None) -> dict | None:
    """`{"who", "line"}` for this case, or None when nothing can be pressed
    on it (a run in flight, whose phase line is what the card says).

    Decided from the primary press `answers` already chose, never from the
    case a second time."""
    rows = answers(case) if visible is None else visible
    if situation(case) == "question" and case.get("checks"):
        # *Updates to check*: the lines are the answers (#1944, #1948).
        name = " ".join(str(name or "").split()) or DEFAULT_NAME
        if all(c.get("answer") for c in case["checks"]):
            return {"who": "told", "line": "Every change has an answer.",
                    "press": "Done"}
        return {"who": "answer", "line": "Try each change and answer it.",
                "press": ""}
    if situation(case) == "question" and replied(case):
        name = " ".join(str(name or "").split()) or DEFAULT_NAME
        said = "has not read your reply" if unread_reply(case) else "replied"
        return {"who": "answer",
                "line": f"{name} {said}. Yes or No still settles it.",
                "press": ""}
    lead = next((a for a in rows if a.get("primary")), rows[0] if rows else None)
    if not lead:
        return None
    who = WHO_OF_VERB.get(str(lead.get("verb") or ""))
    if who is None:
        return None
    sit = situation(case)
    return {"who": who, "line": who_line(who, name, sit),
            "press": str(lead.get("label") or ""),
            "restates": restates_heading(who, sit)}


# The one status chip on a card (docs/design/ui-redesign-2026-10.md,
# "Visual standard"): a dot and one word, four kinds and no fifth.
# How soon a row wants a person to act, from what is at stake (#1327): food,
# water, heat or security first, then what is broken, then what can wait. A
# word on every case and finding row and the first key of the list's order
# inside each group; it hides nothing. Not `urgency.urgency_of`, which is
# when a PHONE may hear a producer (quiet hours), keyed per producer.
ACT_TIERS = ("today", "soon", "whenever")
ACT_WORDS = {"today": "Act today", "soon": "Soon",
             "whenever": "When convenient"}
# The check families whose subject is heat or safety by what they measure.
AT_STAKE_FAMILIES = ("check:climate.", "check:safety.")


def at_stake_source(case: dict) -> bool:
    """Whether the producer alone says food, water, heat or security is at
    stake: the safety lane, the tripwire, a `sec.*` check, a climate or
    safety check. The server adds the subject's own kind
    (`corrections.record_floor`), which this leaf does not hold."""
    src = str((case or {}).get("source") or "")
    return is_security(case or {}) or src.startswith(AT_STAKE_FAMILIES)


def act_tier(case: dict, urgent: bool = False, at_stake: bool = False) -> str:
    """Which of `ACT_TIERS` this row is.

    Act today: urgent, critical, high stakes a Resident run weighed, or a
    problem (warning or worse) about food, water, heat or security. Soon:
    any other warning or worse, and anything at stake filed as information
    or asked as a question. When convenient: the rest — information, a
    guess or house-book question, a suggestion, a chore, a change brAIn
    already made (Undo is on it), a notice with nothing to do. Read off the
    severity a rule chose and the subject's kind, never the row's words."""
    case = case if isinstance(case, dict) else {}
    severity = str(case.get("severity") or "warning")
    at_stake = bool(at_stake) or at_stake_source(case)
    if urgent or case.get("urgent") or severity == "critical":
        return "today"
    if (str(case.get("source") or "") == RESIDENT_SOURCE
            and case.get("stakes") == "high"):
        return "today"
    kind = case.get("kind")
    done = (kind == "change" or case.get("finding_status") == "fixed"
            or case.get("informational") is True)
    asks = kind in ("question", "opportunity", "chore") or done
    if asks:
        return "soon" if at_stake and not done else "whenever"
    if at_stake:
        return "today" if severity != "info" else "soon"
    return "whenever" if severity == "info" else "soon"


CHIPS = ("urgent", "problem", "tidy", "suggestion", "question")
# The situations that are a chore rather than a fault: the machine has
# finished, the door is open at bedtime — real, and nothing is broken.
CHORE_SITUATIONS = frozenset({"chore_check", "chore", "chore_done",
                              "opportunity"})
CHIP_WORDS = {"urgent": "Urgent", "problem": "Problem", "tidy": "Tidy-up",
              "suggestion": "Suggestion", "question": "Question"}


def chip(case: dict, urgent: bool = False) -> str:
    """Which of `CHIPS` this case wears. `urgent` is the caller's, because
    it is `notify_router.is_urgent`'s rule and this module is a leaf.

    A question wears its own word: it rode as a suggestion, and a card
    asking Yes / No under the same chip as one asking for an Apply was two
    different asks a person had to tell apart by the buttons."""
    if urgent:
        return "urgent"
    kind = case.get("kind")
    if kind == "question":
        return "question"
    if kind == "opportunity":
        return "suggestion"
    # A report about who can reach the house is never housekeeping, whatever
    # its severity: two `sec.*` checks file at `info`, and read that way
    # they sat folded under Tidy-ups beside an unused helper. Nor is one
    # about food, water or heat (`act_tier` above `whenever`, #1327).
    if is_security(case) or case.get("act") in ("today", "soon"):
        return "problem"
    # A chore (the machine has finished, a door to close at bedtime) is
    # read with the suggestions and wears their word, so the chip and the
    # heading it is listed under are one rule (`group`, #2284).
    sit = situation(case)
    if kind == "chore" or sit in CHORE_SITUATIONS:
        return "suggestion"
    if sit in ("tidy", "acknowledge") or case.get("severity") == "info":
        return "tidy"
    return "problem"


# The producers whose rows are about safety or security: the deterministic
# safety lane, the tripwire, and every `sec.*` check.
SECURITY_SOURCES = frozenset({"safety", "security"})
SECURITY_PREFIX = "check:sec."


def is_security(case: dict) -> bool:
    src = str(case.get("source") or "")
    return src in SECURITY_SOURCES or src.startswith(SECURITY_PREFIX)


# The short reasons a Resident report's Ignore offers as chips. A chip only
# writes its words into the reason box — it is a typed reason one tap
# away, saved by the same press through the same route, and read by the
# same readers: "Sensor is broken" is `corrections.gone_for_good`'s own
# reading of a typed reason, so it reaches `known_faulty` and the next
# investigation refuses a conclusion drawn from that sensor.
REASON_CHIPS = ("Already know", "Sensor is broken", "Not an issue here")
# The chip that is about a DEVICE, offered only where the report names one.
BROKEN_CHIP = "Sensor is broken"
# Words that make a report one a chip must not wave off: the classes the
# Resident's own floors never ignore (`resident.NEVER_IGNORE`, kept a
# subset of this by a test — this module imports no other), plus a lock
# and an alarm. Matched against the producer, the entity's domain and the
# report's own words: over-matching costs three chips on one card, which
# still has Ignore and its box; under-matching is "Sensor is broken" one
# tap away on a leak.
CHIP_NEVER_WORDS = frozenset({
    "leak", "leaking", "water", "flood", "smoke", "co", "carbon", "monoxide",
    "gas", "fire", "freeze", "freezing", "frost", "security", "intrusion",
    "safety", "protected", "lock", "locks", "unlocked", "alarm", "siren",
    "burglar", "tamper"})
CHIP_NEVER_DOMAINS = frozenset({"lock", "alarm_control_panel", "siren"})
# The domains "Sensor is broken" is offered for on a house check's report:
# a thing that measures, never one that acts.
SENSOR_DOMAINS = frozenset({"sensor", "binary_sensor"})
_CHIP_WORD_RE = re.compile(r"[a-z0-9]+")


def safety_words(text: str) -> bool:
    """Whether a thing's name is a safety device's: a gas or fire alarm that
    has no device class. A lock's words are not asked: its own door sensor
    is a door sensor."""
    return bool(set(_CHIP_WORD_RE.findall(str(text or "").lower()))
                & (CHIP_NEVER_WORDS - {"lock", "locks", "unlocked"}))


def never_quick(case: dict, urgent: bool = False) -> bool:
    """A report no quick reason is offered on: an urgent or critical one,
    one about safety or security, a protected entity, a lock, an alarm or a
    siren, or one whose words are about leaks, smoke, gas, freezing or
    intrusion."""
    if (urgent or case.get("urgent") or case.get("protected")
            or case.get("safety") or is_security(case)
            or str(case.get("severity") or "") == "critical"):
        return True
    if str(case.get("entity_id") or "").split(".", 1)[0] in CHIP_NEVER_DOMAINS:
        return True
    words = " ".join(str(case.get(k) or "") for k in (
        "claim", "text", "detail", "entity_id", "source_title")).lower()
    return bool(set(_CHIP_WORD_RE.findall(words)) & CHIP_NEVER_WORDS)


def reason_chips(case: dict, urgent: bool = False) -> list[str]:
    """The reason chips Ignore offers on this card, or [].

    On the Resident's own reports — a check's Ignore already has its
    rule's mute beside it, and the Resident's had nothing — and never on a
    report about safety or security, an urgent or critical one, or a
    protected entity: the never-ignore floors stand, and a chip must not
    make waving one of those off easier than typing it.

    And "Sensor is broken" alone on a house check's report about one
    sensor, where "Stop watching" may be offered (#1861): the typed answer
    every check reads (`exception:broken`), so a broken sensor stops
    feeding the climate, baseline and reading checks, chosen by a tap
    rather than read off typed words. The other two chips say what a
    check's own Wrong and mute already say.
    """
    if not isinstance(case, dict):
        return []
    source = str(case.get("source") or "")
    if source.startswith("check:"):
        entity = str(case.get("entity_id") or "")
        return ([BROKEN_CHIP] if entity.split(".", 1)[0] in SENSOR_DOMAINS
                and can_stop_watching(case, urgent) else [])
    if source != RESIDENT_SOURCE or never_quick(case, urgent):
        return []
    return [c for c in REASON_CHIPS
            if c != BROKEN_CHIP or case.get("entity_id")]


def can_stop_watching(case: dict, urgent: bool = False) -> bool:
    """Whether Ignore's box may offer "Stop watching" on this card.

    Only on a house check's report about one entity (a rule about every
    check on a thing needs a thing), and never where the quick reasons
    are never offered (`never_quick`). The server adds the device's classes
    and the protected list (`server._cannot_stop_watching`), which this
    module does not hold.
    """
    if not isinstance(case, dict):
        return False
    if not str(case.get("source") or "").startswith("check:"):
        return False
    entity = str(case.get("entity_id") or "")
    return ("." in entity and " " not in entity
            and not never_quick(case, urgent))


# The groups Needs you is read in, top first. What is broken or at risk
# comes first and is read worst-first; the decisions that cost a tap (a
# guess, a house-book gap, "stop raising these?"), the chores and ideas, and
# the tidy-ups follow, each under its own heading. A real house had a
# serious broken integration seventh in one list, under a finished print
# and a mute question, because a band over stakes then "newest" was the
# whole order — and a chore or a question is often newer than a fault.
GROUPS = ("problems", "questions", "chores", "tidy")
GROUP_WORDS = {"problems": "Problems", "questions": "Questions for you",
               "chores": "Chores and suggestions", "tidy": "Tidy-ups"}
# Worst first inside a group. An unknown severity reads as a warning,
# which is what `cases._base` defaults a row to.
SEVERITY_RANK = {"critical": 0, "serious": 1, "warning": 2, "info": 3}


# The heading each chip is listed under: the chip decides, so a card
# labelled Problem is never filed and counted with the suggestions (#2284:
# an open car lock, a security warning on a chore's situation, read
# "Problem" under "Chores and suggestions" and was counted as a suggestion).
CHIP_GROUP = {"urgent": "problems", "problem": "problems",
              "question": "questions", "suggestion": "chores", "tidy": "tidy"}


def group(case: dict, urgent: bool = False) -> str:
    """Which of `GROUPS` this case is read under: the one its `chip` says.
    Urgent is a problem whatever it was filed as; a change brAIn made is
    read with the problems, because it is the end of one and Undo is on
    it. A notice is filed as `kind: change` too, and is no problem's end:
    the situation tells them apart, never the kind."""
    worn = chip(case, bool(urgent or case.get("urgent")))
    if worn not in ("urgent", "question", "suggestion") and (
            case.get("situation") or situation(case)) == "change":
        return "problems"
    return CHIP_GROUP.get(worn, "problems")


# `importance.RANK`, spelled here because this module imports no other.
IMPORTANCE_RANK = {"security": 0, "safety": 1, "feature": 2, "cosmetic": 3}


def feed_key(case: dict) -> tuple:
    """The feed's sort key: group, then urgent, then what it costs the
    household (`importance`), then how soon to act
    (`act_tier`, #1327), then safety and security, then a change after the
    faults it ended, then severity worst first. `sorted` is stable, so
    cases equal on all of them keep the order they were handed in (newest
    first, `cases._sort`)."""
    g = case.get("group") or group(case)
    is_change = case.get("kind") == "change" or case.get(
        "finding_status") == "fixed"
    act = case.get("act") or act_tier(case)
    return (GROUPS.index(g) if g in GROUPS else len(GROUPS),
            0 if case.get("urgent") else 1,
            # What it costs the household (`importance`, #1691).
            IMPORTANCE_RANK.get(str(case.get("importance") or ""), 2),
            ACT_TIERS.index(act) if act in ACT_TIERS else 1,
            0 if is_security(case) else 1,
            1 if is_change else 0,
            SEVERITY_RANK.get(case.get("severity") or "warning", 2))


def moved(case: dict) -> list[dict]:
    """Snooze and Dismiss on a question somebody replied to, which its row
    gave up for Yes and No (#1990). The panel puts them behind the ⋯; a
    screen with no ⋯ (Morph's card) draws them on the row."""
    if situation(case) != "question" or not replied(case) or case.get("checks"):
        return []
    cid = str(case.get("id") or "")
    store = (case.get("origin") or {}).get("store")
    return [_snooze(cid, question=store == "hypotheses"),
            _dismiss_question(cid, _WAITS if case.get("dismiss_waits") else "")]


def more(case: dict, visible: list[dict], overflow: list[dict]) -> list[dict]:
    """What goes behind the ⋯: at most `MAX_MORE` of Ask, Check again
    (where the row has no room for it), Done and Fix — the design doc's four, chosen per kind — never one already
    on the row.

    `overflow` (`cases.overflow`'s whole list) is read only for the verb
    no finding has: a proposal's week-long trial. Everything else is built
    here, so the two lists cannot name one press twice under two words.
    """
    shown = {a["verb"] for a in visible}
    out: list[dict] = []

    def add(item: dict) -> None:
        if item["verb"] not in shown and len(out) < MAX_MORE:
            shown.add(item["verb"])
            out.append(item)

    sit = situation(case)
    store = (case.get("origin") or {}).get("store")
    key = _finding_key(case)
    kind = case.get("kind")
    cid = str(case.get("id") or "")
    for item in moved(case):
        add(item)
    if store == "findings":
        if sit in ("planning", "fixing", "change"):
            add(_ask(key))
            return out
        if sit == "chore_check":
            add(_todo(cid))
        add(_ask(key))
        if str(case.get("source") or "").startswith("check:"):
            add(_recheck(key))
        if kind in ("problem", "opportunity") and sit != "watching":
            add(_done(key))
        plan = case.get("plan") or {}
        if (case.get("fixable") and sit not in HANDS and sit != "watching"
                and (plan_refused(plan) or sit == "fix_failed")):
            add(_plan(key, fix=case.get("fix"), label="Fix"))
        return out
    for item in overflow or []:
        if item.get("verb") == "trial":
            add(_answer("trial", "Run", "Try it for a week first: replay it "
                        "over the days since and grade each firing against "
                        "what you did. Nothing is switched on.",
                        route=item["route"], done="Trial started"))
    return out


def request_answers(row: dict) -> list[dict]:
    """The answers a FINDING row can be given from outside the panel, as
    `[{action, label}]` — what the mirror carries and what Repairs and a
    notification render.

    A Morph suggestion stored before it was filed as a question is read as
    one first (`as_morph_question`), so a phone and Repairs offer its Yes.

    Built from a bare store row rather than a case, because the mirror is
    written by the store and the store cannot import `cases`. The
    situation is read the same way; only the presses HA can carry back as
    a request survive. A phone cannot start a plan run, so a problem whose
    card leads with *Fix* is offered *Add to To Do* in its place — the
    lock screen's way of saying "I'll handle it" — and *Snooze* rides at
    the end of any row that somehow left it off, because "not this
    minute" is the lock-screen answer.
    """
    case = _request_case(row)
    if case["finding_status"] in ("planning", "fixing"):
        return []
    out = [{"action": a["request"], "label": a["label"]}
           for a in answers(case) if a.get("request")]
    actions = {a["action"] for a in out}
    if (out and "todo" not in actions and case["kind"] == "problem"
            and situation(case) != "chore_check"):
        out.insert(0, {"action": "todo", "label": REQUEST_LABELS["todo"]})
        actions.add("todo")
    if out and "snooze" not in actions and case["kind"] != "change" \
            and situation(case) != "acknowledge":
        out.append({"action": "snooze", "label": REQUEST_LABELS["snooze"]})
    return out


def _request_case(row: dict) -> dict:
    """A bare store row read as the case `cases.py` would build of it."""
    row = as_morph_question(row)
    return {
        "id": f"f:{int(row.get('ts') or 0)}",
        "kind": "change" if row.get("status") == "fixed" else (
            row.get("kind") or "problem"),
        "status": "open",
        "finding_status": row.get("status") or "open",
        "origin": {"store": "findings", "key": int(row.get("ts") or 0)},
        "source": row.get("source") or "",
        "fixable": row.get("fixable", True) is not False,
        "plan": row.get("plan") or {},
        "informational": row.get("informational") is True,
        "claim": row.get("claim") or row.get("text") or "",
        "mute": mute_asks(row.get("source"), row.get("text")),
        # Answered in words, as on its card, so no Yes or No is offered: a
        # Yes to "which of the two?" would be filed as one.
        "asked": row.get("asked") is True,
        # What `asks_for_hands` reads, so Repairs and a phone offer the
        # Done the card does.
        "answer_with": row.get("answer_with") or "",
        "fix_by": row.get("fix_by") or "",
        "fix": row.get("fix") or "",
        "todo_text": row.get("todo_text") or "",
    }


def request_view(row: dict, name: str = DEFAULT_NAME) -> dict:
    """What another surface shows of a finding row so it reads as the card
    on Needs you: the card's own title, its who-acts line and its presses.

    `who` is the PANEL card's line (`who_acts` over the panel's own row of
    answers), because the dialog and the card are about one decision; where
    brAIn could act, the press that lets it is on Needs you, where it shows
    the change first — so the line carries where to press it."""
    case = _request_case(row)
    acts = who_acts(case, name) if case["finding_status"] not in (
        "planning", "fixing") else None
    return {"title": str(case.get("claim") or "")[:255],
            "who": (acts or {}).get("line", ""),
            "who_kind": (acts or {}).get("who", ""),
            "answers": request_answers(row)}


__all__ = ["AUTOMATION_PREFIX", "CHECK_SITUATIONS", "CHIPS", "CHIP_WORDS",
           "CHORE_SITUATIONS", "GROUPS", "GROUP_WORDS", "HANDS", "LEGACY_PLAN_MARK",
           "GO_AHEAD", "MAX_MORE", "MAX_VISIBLE", "MORPH_ASK", "MORPH_SOURCE", "PREFILL", "REASON_CHIPS", "REQUEST_ACTIONS", "RESIDENT_SOURCE", "SEVERITY_RANK",
           "ANSWER_WITH", "FAULTS", "FAULT_WORDS", "clean_fault", "SITUATIONS", "WHO", "asks_for_hands", "WHO_LINES", "WHO_OF_VERB", "REQUEST_LABELS", "restates_heading",
           "answers", "can_stop_watching", "request_view", "who_acts", "who_line", "as_morph_question", "chip", "is_security", "feed_key", "group", "more",
           "morph_question", "plan_is_legacy", "plan_refused", "reason_chips", "request_answers",
           "never_quick", "one_press", "replied", "safety_words", "shown_thread", "situation", "unread_reply"]
