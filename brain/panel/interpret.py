"""One reading of what a person typed, whichever box they typed it into.

brAIn has four places a person writes to it in their own words — the ask
bar, a Reply on a notification, the reason box on a Repairs dialog, and
the `brain.intent` service — and until 2.12 each one decided what the
words were by itself. The ask bar matched four regular expressions on the
first word ("learn …", "when …", "design … for …"); a Reply was always a
question for the Resident, so *"it's always like that in winter"* typed
under a frozen-sensor notification got an essay back and ended nothing;
the Repairs box was always a reason for Wrong, so *"remind me tomorrow"*
typed there became a permanent rule; and the service always meant an
automation. Each was right for the commonest sentence and wrong for the
second, and a person cannot see which box reads words which way.

So there is one reader, and it is cheap by contract: the `interpret` job
(a tool-less run on the cheap tier with a closed schema) maps the words
and the SURFACE they arrived on to one or more routes out of
:data:`KINDS`. Five rules.

**The model never names a case.** On a Reply or a Repairs dialog the case
is the one the person was looking at; the surface stamps it, and a route
only says what to DO with it (:data:`ENDINGS`). A model that could name a
case could end the wrong one.

**The vocabulary is closed and a surface narrows it** (:data:`ALLOWED`).
There is no case on the ask bar to end, and nothing on a lock screen to
draw a card on, so a route a surface cannot carry is dropped here rather
than half-executed there; a reply that leaves nothing a surface can carry
is read as no answer at all.

**No answer is the old behaviour, exactly.** Offline, no credential, the
day's runaway cap, a failed run, an unreadable reply: :func:`parse`
returns None and every caller runs the code it ran before 2.12 — the
regexes on the ask bar, the Resident's conversation on a Reply, a Wrong
with a note on Repairs, the intent drop on the service. The interpreter
can only ever make a box read words better; it cannot make one stop
working.

**Pressed surfaces skip the budget and nothing else** (:data:`PRESSED`).
The ask bar and a Reply are a person waiting on an answer, which is the
promise "asking by hand always runs" makes; they still need a credential,
because there is nothing to run without one.

**Nothing here changes the house.** Every route is handed to code that
already exists — a card question to the card queue, a sentence to the
intent drop, an ending to `_end_finding` — so what a route may do is what
that code may do, and the interpreter adds no new reach.

The explain path lives here too (:data:`EXPLAIN_SYSTEM`): *why did that
happen*, *why didn't it*, *why didn't you tell me* are read with the
decision trail, the traces and the logbook, and its contract is that "no
record of seeing it" and "decided not to" are different answers.

Stdlib only.
"""
from __future__ import annotations

import time

import prompt_kit

KINDS = ("card_question", "timed", "one_off", "standing_rule",
         "automation_edit", "case_ending", "defer", "remember", "study",
         "explain", "scenes", "chat")
ENDINGS = ("wrong", "done", "todo", "not_now")
SURFACES = ("ask_bar", "reply", "repairs", "service", "morph", "panel")

# Morph, the dashboard (`morph/`), is the fifth box and the one that is
# also a Tell: what it carries is the ask bar's vocabulary and every case
# ending, plus two kinds no other surface has — `dashboard` (a change to the
# dashboard's layout or look, which Morph makes itself) and `code` (a change
# to Morph's own code). They are kept OUT of `KINDS` and `SCHEMA`, which
# every other surface's run is still validated against byte for byte, and
# live in `MORPH_SCHEMA` (`schema_for`). So are the two endings only a case
# card in Morph offers: `consent` ("yes", "do it" — the card's own primary
# ending, with any instruction that came with it as `change`) and
# `not_applicable` (a question that does not fit this house).
MORPH_KINDS = KINDS + ("dashboard", "code")
MORPH_ENDINGS = ENDINGS + ("consent", "not_applicable")
MAX_CHANGE = 300

# The panel's Respond box (`panel`) is the sixth: one line typed under a
# card on Today, read exactly the way Morph's reply line is — every case
# ending, `consent` and `not_applicable` included, and the words that
# carry a fix's instruction — but never `dashboard` or `code`, which only
# Morph can make. Its run is validated against `PANEL_SCHEMA`.
CASE_SURFACES = frozenset({"morph", "panel"})

# What each surface can carry. A case ending needs a case, which only a
# reply and a Repairs dialog have; a card needs a screen to land on.
ALLOWED = {
    "ask_bar": frozenset({"card_question", "timed", "one_off", "standing_rule",
                          "automation_edit", "remember", "study", "explain",
                          "scenes", "chat"}),
    "reply": frozenset({"case_ending", "defer", "remember", "explain",
                        "timed", "one_off", "standing_rule", "chat"}),
    "repairs": frozenset({"case_ending", "defer", "remember"}),
    "service": frozenset({"timed", "one_off", "standing_rule",
                          "automation_edit", "remember", "study"}),
    # The ask bar's kinds, every case ending, and the Tell's two. A case
    # ending needs a case, which a reply under a card has and Morph's Ask
    # line does not — the server drops what the request cannot carry
    # (`server._morph_reply` / `_answer_morph_ask`), exactly as it drops a
    # route a surface cannot carry here.
    "morph": frozenset({"card_question", "timed", "one_off", "standing_rule",
                        "automation_edit", "remember", "study", "explain",
                        "scenes", "chat", "case_ending", "defer",
                        "dashboard", "code"}),
    # Morph's reply line without the Tell: there is no dashboard under a
    # card in the panel.
    "panel": frozenset({"card_question", "timed", "one_off", "standing_rule",
                        "automation_edit", "remember", "study", "explain",
                        "scenes", "chat", "case_ending", "defer"}),
}
# The endings a surface's words may give. The Repairs reason box sits under
# "Not a problem", and the same dialog's own step for "I've fixed it" is
# beside it, so the words in that box never need to carry a fix. Read as
# `done`, a sentence explaining why the report is WRONG ("it's mains
# powered, there is no battery") settled the row as fixed: no exception on
# the rule, the decision trail saying "you said you had fixed it" every
# pass, and the fixed answer lapsing back into a recurrence while the check
# still reported it. The words there decide how wide and how long the
# correction is, or that it is really "later" — never that the press meant
# the opposite of what was pressed.
SURFACE_ENDINGS = {
    "repairs": frozenset({"wrong", "todo", "not_now"}),
    "morph": frozenset(MORPH_ENDINGS),
    "panel": frozenset(MORPH_ENDINGS),
}
# A person is waiting on these: the budget does not stop them.
PRESSED = frozenset({"ask_bar", "reply", "repairs", "morph", "panel"})

# The kinds that end as a draft to approve. With ⚙'s "Talk it through in
# chat" on (`talk_first`), each becomes `chat` on a surface that has a
# conversation, so the chat does it directly; a surface with no chat (an
# automation's service call, a Repairs box) keeps what it had.
DRAFT_KINDS = frozenset({"timed", "one_off", "standing_rule",
                         "automation_edit", "scenes"})

MAX_ROUTES = 3
MAX_WORDS = 500
MAX_TEXT = 500
MAX_NOTE = 300
MAX_DEFER_H = 24 * 30
TIMEOUT_S = 45
# A runaway guard and not a budget, `triage.MAX_PER_DAY`'s kind: in
# memory, per local day, and past it every box reads words the old way.
MAX_PER_DAY = 400

STATE: dict = {"day": "", "runs": 0, "fallbacks": 0, "last_error": "",
               "last": 0.0, "routed": {}}


# Model-facing: code reads every route and decides what each one does; the
# person never sees this run's words. Their message is the outside text,
# so it is fenced. A tool-less schema run — the shape is SCHEMA's.
SYSTEM = prompt_kit.assemble(
    "You read one message a homeowner typed to their smart home's "
    "assistant, brAIn, and say what they want done with it. You do not "
    "answer it and you do not act on it: you route it.",
    inputs=(
        "You are given where they typed it, the report they are looking at "
        "when there is one, and the message."),
    tools="",
    good=(
        "A route for each thing the message holds — usually one, sometimes "
        "two or three — with `text` the part it is about, in their words. "
        "Never a device, a report or a room the message does not mention."),
    example=(
        "Under a battery report: \"it's mains powered, there is no battery\" "
        "→ case_ending, ending wrong, note \"It is mains powered, there is "
        "no battery\". \"Why did the porch light come on at 3am? And remind "
        "me tomorrow\" → explain (subject \"porch light\") and defer "
        "(hours 24)."),
    rules="""\
Routes (use only these words):
- card_question: a question about the house to answer with data ("how
  much power did the heating use this week?").
- timed: something to do now or after a delay, for a set time or at a
  time, with nothing to wait for ("water the garden for 90 minutes", "in
  an hour turn on the porch light", "turn the fan off at 11pm"). brAIn
  does these itself, with no automation.
- one_off: something that should happen ONCE when a condition is met
  ("when the guests leave, turn the porch light off").
- standing_rule: something that should happen EVERY time ("turn the hall
  light on whenever the front door opens after dark").
- automation_edit: change an automation that already exists ("make the
  landing light stay on longer").
- case_ending: about the report they are looking at. ending is "wrong"
  (the report is mistaken or does not apply here — no battery, mains
  powered, that reading is normal in this house — with their reason as
  note), "done" (they repaired, replaced or changed something, so the
  problem is over), "todo" (they will do it later) or "not_now" (dismiss
  for now). Why a report does not apply is the note of a "wrong", never a
  "done".
- defer: remind them about that report later; hours if they said when.
- remember: a fact about the house to keep ("the garage freezer is
  switched off in winter"). fact is that as one full sentence that makes
  sense on its own: it names the thing or room it is about (the report's,
  when their words only say "it"), and is never a question.
- study: go and learn about something in depth ("figure out the boiler").
- explain: WHY something happened, why it did not happen, or why brAIn
  did not tell them ("why didn't you tell me the garage was open?");
  subject is the device they mean, as they named it.
- scenes: design lighting moods for a room; subject is the room.
- chat: anything else — a conversation, or a question back about the
  report ("which sensor is that?", "why?").
Under a report, saying it is intentional, expected or normal here, or
asking brAIn to remember why it is so ("it's off on purpose for the Task
Manager, remember that"), is case_ending "wrong" with their reason as note
— that is how brAIn keeps the reason and stops raising it. Never only
remember. Saying they do not care about it, or do not want to be told
about it ("that one doesn't bother us, leave it out"), is the same "wrong",
with their words as note. With "for now" or a time in it, it is
defer or "not_now"; a question about the report, or a request to fix it,
is never a "wrong".
Only when they typed it under a report in Morph, the dashboard, or into
the Respond box under a report in brAIn's panel:
- case_ending may also be "consent" (yes, ok, do it, sure — agreeing to
  what the report asks; an instruction that comes with it, "yes, but call
  it Sump Pump Current" or "fix it by turning the schedule off", goes in
  change) or "not_applicable" (the question does not fit this house).
Only when they typed it into Morph, the dashboard:
- dashboard: a change to how the dashboard looks or is laid out ("move
  the kitchen above the dining room", "make the kitchen warmer-looking").
- code: a change to Morph itself ("the kitchen header is too tall").
- Never guess between a house change and a dashboard change: "make the
  kitchen warmer" is the thermostat (chat or standing_rule); "make the
  kitchen warmer-looking" is dashboard.""",
    person_facing=False,
)

SCHEMA = {
    "type": "object",
    "properties": {
        "routes": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_ROUTES,
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": list(KINDS)},
                    "text": {"type": "string", "description":
                             "The part of the message this route is "
                             "about, in their words."},
                    "ending": {"type": "string", "enum": ["", *ENDINGS],
                               "description": "Only for case_ending."},
                    "note": {"type": "string", "description":
                             "A wrong's reason, in their words."},
                    "hours": {"type": "number", "minimum": 0,
                              "description": "Only for defer, when they "
                                             "said when."},
                    "subject": {"type": "string", "description":
                                "explain: the device; scenes: the room."},
                    "fact": {"type": "string", "description":
                             "Only for remember: the fact as one full "
                             "sentence that names what it is about."},
                },
                "required": ["kind"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["routes"],
    "additionalProperties": False,
}


# Morph's run is validated against its own vocabulary; every other
# surface's against `SCHEMA`, unchanged.
MORPH_SCHEMA = {
    "type": "object",
    "properties": {
        "routes": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_ROUTES,
            "items": {
                "type": "object",
                "properties": {
                    **SCHEMA["properties"]["routes"]["items"]["properties"],
                    "kind": {"type": "string", "enum": list(MORPH_KINDS)},
                    "ending": {"type": "string", "enum": ["", *MORPH_ENDINGS],
                               "description": "Only for case_ending."},
                    "change": {"type": "string", "description":
                               "consent only: the instruction that came "
                               "with the yes, in their words."},
                },
                "required": ["kind"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["routes"],
    "additionalProperties": False,
}


# The panel's Respond box: Morph's endings and `change`, the shared kinds.
PANEL_SCHEMA = {
    "type": "object",
    "properties": {
        "routes": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_ROUTES,
            "items": {
                "type": "object",
                "properties": {
                    **MORPH_SCHEMA["properties"]["routes"]["items"][
                        "properties"],
                    "kind": {"type": "string", "enum": list(KINDS)},
                },
                "required": ["kind"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["routes"],
    "additionalProperties": False,
}


def schema_for(surface: str) -> dict:
    """The schema a surface's run is validated against."""
    if surface == "morph":
        return MORPH_SCHEMA
    return PANEL_SCHEMA if surface == "panel" else SCHEMA


def _day(now: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(now))


def gate(surface: str, *, has_auth: bool, auto_enabled: bool = True,
         budget_ok: bool = True, now: float | None = None) -> str:
    """Why this surface may not spend an interpreter run now, or ''.

    The reasons are sentences for the log, and every one of them means
    the caller runs its old code — the interpreter's refusal is never a
    person's refusal.
    """
    now = time.time() if now is None else float(now)
    if surface not in SURFACES:
        return f"unknown surface {surface!r}"
    if not has_auth:
        return "no Claude credential"
    if STATE["day"] != _day(now):
        STATE.update(day=_day(now), runs=0)
    if STATE["runs"] >= MAX_PER_DAY:
        return f"the interpreter has run {MAX_PER_DAY} times today"
    if surface not in PRESSED:
        if not auto_enabled:
            return "automatic runs are paused"
        if not budget_ok:
            return "the usage budget is spent"
    return ""


def note_run(now: float | None = None) -> None:
    now = time.time() if now is None else float(now)
    if STATE["day"] != _day(now):
        STATE.update(day=_day(now), runs=0)
    STATE["runs"] += 1
    STATE["last"] = now


def note_fallback(reason: str) -> None:
    STATE["fallbacks"] += 1
    STATE["last_error"] = str(reason or "")[:200]


def prompt(words: str, surface: str, case: dict | None = None) -> str:
    """The run's input: the surface, the case it is under, the words."""
    lines = [{
        "ask_bar": "They typed this into the question bar of the panel.",
        "reply": "They typed this as a reply to a notification about a report.",
        "repairs": "They typed this into the reason box under “Not a "
                   "problem” on a report.",
        "service": "Home Assistant sent this sentence: a button somebody "
                   "pressed, or an automation.",
        "morph": ("They typed this into Morph, their dashboard — under the "
                  "report below when there is one, otherwise into its Ask "
                  "line."),
        "panel": ("They typed this into the Respond box under the report "
                  "below, in brAIn's panel."),
    }.get(surface, "They typed this.")]
    if case:
        lines.append("The report they are looking at: “"
                     + str(case.get("claim") or case.get("text") or "")[:240]
                     + "”")
        detail = str(case.get("detail") or "").strip()
        if detail:
            lines.append(f"Its detail: {detail[:300]}")
    lines.append(f"Message: “{str(words or '')[:MAX_WORDS]}”")
    return "\n".join(lines)


def _clean_route(item, surface: str, words: str) -> dict | None:
    if not isinstance(item, dict):
        return None
    kind = str(item.get("kind") or "")
    vocabulary = MORPH_KINDS if surface == "morph" else KINDS
    if kind not in vocabulary or kind not in ALLOWED.get(surface, ()):
        return None
    text = " ".join(str(item.get("text") or "").split())[:MAX_TEXT] or words
    route: dict = {"kind": kind, "text": text}
    if kind == "case_ending":
        ending = str(item.get("ending") or "")
        if ending not in SURFACE_ENDINGS.get(surface, ENDINGS):
            return None
        route["ending"] = ending
        route["note"] = " ".join(str(item.get("note") or "").split())[:MAX_NOTE]
        if surface in CASE_SURFACES and ending == "consent":
            # The instruction that came with the yes, which the fix route
            # takes as the agreed change (`_run_plan`'s `change`).
            change = " ".join(str(item.get("change") or "").split())
            if change:
                route["change"] = change[:MAX_CHANGE]
    elif kind == "defer":
        hours = item.get("hours")
        if isinstance(hours, (int, float)) and not isinstance(hours, bool) \
                and 0 < hours <= MAX_DEFER_H:
            route["hours"] = float(hours)
    elif kind in ("explain", "scenes"):
        subject = " ".join(str(item.get("subject") or "").split())[:120]
        if kind == "scenes" and not subject:
            return None
        route["subject"] = subject
    elif kind == "remember":
        fact = " ".join(str(item.get("fact") or "").split())[:MAX_TEXT]
        if fact:
            route["fact"] = fact
    return route


def parse(data, surface: str, words: str, *, talk_first: bool = False) -> list[dict] | None:
    """The routes a reply may take on this surface, or None.

    None — the caller's old path — for a reply that is not an object, has
    no route list, or leaves nothing this surface can carry. Routes past
    :data:`MAX_ROUTES` are dropped, and so is a second ending: one press
    ends a case once, and two endings in one message would be the later
    one silently overwriting the first.
    """
    if not isinstance(data, dict):
        return None
    items = data.get("routes")
    if not isinstance(items, list):
        return None
    words = " ".join(str(words or "").split())[:MAX_WORDS]
    out: list[dict] = []
    ended = False
    chatty = talk_first and "chat" in ALLOWED.get(surface, ())
    for item in items[:MAX_ROUTES * 2]:
        route = _clean_route(item, surface, words)
        if route is None:
            continue
        if chatty and route["kind"] in DRAFT_KINDS:
            route = {"kind": "chat", "text": words or route["text"]}  # the whole message
            if any(r["kind"] == "chat" for r in out):
                continue  # one conversation carries them all
        if route["kind"] in ("case_ending", "defer"):
            if ended:
                continue
            ended = True
        out.append(route)
        if len(out) >= MAX_ROUTES:
            break
    if not out:
        return None
    for route in out:
        STATE["routed"][route["kind"]] = STATE["routed"].get(route["kind"], 0) + 1
    return out


# ---------------------------------------------------------------------------
# The explain path
# ---------------------------------------------------------------------------

EXPLAIN_KINDS = ("why_happened", "why_not_happened", "why_not_told")

# Person-facing: `answer` and `offer` are read by the person who asked. A
# schema run with reading tools; EXPLAIN_SCHEMA holds the shape.
EXPLAIN_SYSTEM = prompt_kit.assemble(
    "You answer one WHY question a homeowner asked about their smart home. "
    "There are three kinds and you say which: why something happened (an "
    "automation, a person, a device); why something did NOT happen (an "
    "automation that did not run, a condition that stopped it); why brAIn "
    "did NOT tell them about something.",
    inputs=(
        "You are given their question, the device they mean, the report "
        "they asked it about, and what brAIn's decision trail holds about "
        "it."),
    tools=(
        "You have Home Assistant's reading tools, including "
        "explain_decision (what brAIn decided not to say, and why), "
        "get_automation_config, get_automation_trace, search_related, "
        "explain_change and get_logbook. Look before you answer; you can "
        "change nothing."),
    good=(
        "Answers the question in its first sentence, from something read, "
        "and names in `cited` the trace, logbook row or decision row each "
        "claim came from."),
    example=(
        "\"Why did the porch light come on at 3am?\" → kind happened; "
        "answer \"The Porch motion automation turned it on at 03:02 when "
        "the porch camera saw motion; its trace shows the trigger and no "
        "condition stopped it.\"; offer \"Only turn the porch light on for "
        "motion before midnight\"."),
    rules="""\
- "brAIn has no record of seeing it" and "brAIn saw it and decided not to
  say" are different answers. A decision row is the second; no row at
  all is the first — say so in those words, and never guess a reason for
  a silence nothing recorded.
- Under 120 words, no markdown.
- offer is one change brAIn could make about it next, phrased as
  something they could ask for ("Raise these again for the garage
  freezer"), or "" when none fits.""",
)

EXPLAIN_SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": list(EXPLAIN_KINDS)},
        "answer": {"type": "string", "description":
                   "Under 120 words, no markdown, for the person who asked."},
        "cited": {"type": "array", "maxItems": 8,
                  "items": {"type": "string"},
                  "description": "The trace, logbook row or decision row "
                                 "each claim came from."},
        "offer": {"type": "string", "description":
                  "One change brAIn could make next, or \"\"."},
        "no_record": {"type": "boolean", "description":
                      "true when nothing recorded the silence asked about."},
    },
    "required": ["kind", "answer"],
    "additionalProperties": False,
}

MAX_ANSWER = 900
MAX_CITED = 8


def explain_prompt(question: str, *, subject: str = "", trail: dict | None = None,
                   case: dict | None = None) -> str:
    """The question, the subject, and what the decision trail holds."""
    lines = [f"The homeowner asks: “{str(question or '')[:MAX_WORDS]}”"]
    if subject:
        lines.append(f"The device they mean: {subject}")
    if case:
        lines.append("They asked it about this report: “"
                     + str(case.get("claim") or case.get("text") or "")[:240]
                     + "”")
    if trail is not None:
        if not trail.get("readable", True):
            lines.append("brAIn's decision trail could not be read, so whether "
                         "it decided not to say something is unknown — say so.")
        elif trail.get("rows"):
            lines.append("What brAIn decided not to say about it (newest "
                         "first; cite these by their time):")
            for row in trail["rows"][:12]:
                stamp, last = (time.strftime("%Y-%m-%d %H:%M",
                                             time.localtime(int(at or 0)))
                               for at in (row.get("since") or row.get("ts"),
                                          row.get("last_seen")))
                if row.get("last_seen") and last != stamp:
                    stamp += f" to {last}"
                lines.append(f"- {stamp} {row.get('kind')}: "
                             f"{row.get('meaning', '')}"
                             + (f" — {row['reason']}" if row.get("reason") else "")
                             + (f" ({row['check']})" if row.get("check") else "")
                             + (f", {row['entity_count']} entities of "
                                f"{row.get('device') or 'one device'}"
                                if row.get("entity_count") else ""))
        else:
            lines.append("brAIn's decision trail holds NO decision about it: "
                         "if they ask why they were not told, brAIn has no "
                         "record of deciding not to — it may never have seen it.")
    return "\n".join(lines)


def parse_explain(data) -> dict | None:
    """A checked explanation, or None. The words are the model's; the
    shape and the caps are this module's."""
    if not isinstance(data, dict):
        return None
    kind = str(data.get("kind") or "")
    answer = " ".join(str(data.get("answer") or "").split())[:MAX_ANSWER]
    if kind not in EXPLAIN_KINDS or not answer:
        return None
    cited = [" ".join(str(c).split())[:200] for c in data.get("cited") or []
             if isinstance(c, str) and c.strip()][:MAX_CITED]
    offer = " ".join(str(data.get("offer") or "").split())[:200]
    return {"kind": kind, "answer": answer, "cited": cited, "offer": offer,
            "no_record": bool(data.get("no_record") is True)}


def summary() -> dict:
    return {"day": STATE["day"], "runs": STATE["runs"],
            "fallbacks": STATE["fallbacks"], "last_error": STATE["last_error"],
            "last": int(STATE["last"]), "routed": dict(STATE["routed"])}


__all__ = ["ALLOWED", "CASE_SURFACES", "PANEL_SCHEMA", "ENDINGS", "MORPH_ENDINGS", "MORPH_KINDS",
           "MORPH_SCHEMA", "schema_for", "EXPLAIN_KINDS", "EXPLAIN_SCHEMA",
           "EXPLAIN_SYSTEM", "KINDS", "MAX_PER_DAY", "MAX_ROUTES", "PRESSED",
           "SCHEMA", "STATE", "SURFACES", "SURFACE_ENDINGS", "SYSTEM",
           "explain_prompt", "gate", "note_fallback", "note_run", "parse",
           "parse_explain", "prompt", "summary"]
