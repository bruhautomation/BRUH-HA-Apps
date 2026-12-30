"""The morning brief: one message, at the hour this house actually gets up.

Everything brAIn reports lives on a tab somebody has to open. The
Findings tab fills up overnight and is read at the weekend; the health
verdict is answered by a sensor nobody has on a dashboard. What is
missing is the one place people already are — a phone, once, in the
morning — and the reason it has not existed is that the two obvious ways
to build it are both worse than nothing.

**A brief on a timer is not a rhythm.** 07:00 is early on a Sunday and
late on a Tuesday in the same house, and somebody who has to keep
correcting when it arrives stops reading it. `panel/rhythm.py` measures
when this house actually stirs, weekdays and weekends apart, and says
nothing rather than guessing until it has a fortnight of days.

**And a brief that arrives every day says nothing every day.** "All
quiet" each morning is the message people mute, and it costs a Claude
turn — the most expensive thing this add-on does — to produce. So the
decision to send is made *before* any model is asked, out of things that
are already known: findings filed since the last one, a serious one still
unanswered, a health verdict that is not `ok`, a door open that is
normally shut, a light somebody left on all night. `worth_saying` is that
decision, it is deterministic, and an empty answer costs nothing at all.

**And a reason has to be something a person would act on.** The first
cut counted the night — "40 changes overnight, 31 with no recorded
cause" — and that is the logbook read aloud: nobody can do anything with
it, and it arrived on exactly the mornings nothing was wrong. So nothing
here is a count of activity. A reason names a thing (a door, a light, a
freezer, an add-on), says what is true of it now, and carries the fix
the finding already knows — and a light an automation turned on is not a
light somebody forgot, which is the one thing the night's causes are
still read for.

What the model is for is the sentence. Given the reasons, it says them
the way a person would in under eighty words, and it can look anything
up that it needs (read-only tools, the same set an insight card gets).
It is not handed the house.
"""
from __future__ import annotations

import re
import time

import numfmt
import prompt_kit

# Under eighty words, because this is read on a lock screen. A brief that
# has to be opened to be read is a notification that failed.
MAX_WORDS = 80
# The floor under it too: a model that answers in four words has not
# answered, and sending that is worse than the silence it replaced.
MIN_CHARS = 40
# A short run. The reasons are already gathered; what is left is a
# paragraph, and a brief that takes eight minutes to write has missed the
# morning it was for — so the timeout is the budget, and the turn cap is
# only the runaway guard behind it.
TIMEOUT_S = 180
MAX_TURNS = 24

# A finding at `info` is a note, not news: it is on the tab for whoever
# looks, and a brief that reads notes aloud is the boilerplate this
# replaced. New rows at warning and above are reasons; `info` never is.
NEWS_SEVERITIES = ("critical", "serious", "warning")
# A problem still open from before the last brief is mentioned again only
# when it is serious and has waited this long — a critical row nobody has
# answered is worth one more line; a warning from Tuesday is not.
STILL_OPEN_SEVERITIES = ("critical", "serious")
STILL_OPEN_AFTER_S = 24 * 3600
MAX_NEW = 4
MAX_STILL_OPEN = 2
# A light on this long at wake-up was left on overnight. One on for longer
# than LEFT_ON_MAX_HOURS is a light somebody keeps on (a porch lamp, a
# fish tank), and telling them about it every morning is a message they
# mute.
LEFT_ON_HOURS = 6
LEFT_ON_MAX_HOURS = 36
# How far back a light's own history is read for whether it is ever off.
LIGHT_HISTORY_HOURS = 10 * 24
# A light an automation, a script, a scene or brAIn turned on was turned
# on on purpose: whatever put it there knows it is on. Who switched a
# light on is `actions.said_cause`'s answer, and "by a person" is said
# only on its evidence (#2044).
MAX_NAMED = 4
# Share of an hour a closure is normally open, under which "open now" is
# odd. The same bar the bedtime check (`checks/evening.RARE_OPEN`) uses,
# named here because the brief is not a check and must not import one.
RARE_OPEN = 0.05

# Person-facing and free text (no schema): the household reads it on a
# lock screen. The incident patches this prompt used to carry that were
# really shared rules — never invent a number, names not ids, local time,
# nothing about people — are prompt_kit's blocks now, so the weekly report
# and the phone reply get them too; what is left here is the brief's own.
SYSTEM = prompt_kit.assemble(
    "You write one short morning message about one home, read on a lock "
    "screen by the people who live there.",
    inputs=(
        "You are given the things already established as worth mentioning, "
        "what those things are (their names and the labels the homeowner "
        "put on them), and what brAIn has measured and been told."),
    tools="read",
    good=(
        "One paragraph under 80 words that leads with what somebody would "
        "act on first, names each thing, says what is true of it and, in a "
        "few words, what to do. Two or three things is a message; six is a "
        "report, and a report is what this replaces."),
    example=(
        "\"The garage freezer is at -12°C; it usually holds -18, so check "
        "the door is shut. The back door lock's battery is at 8% — swap it "
        "this week.\""),
    rules="""\
- Every sentence names a specific thing (a device, a door, a room, an
  add-on). If a sentence could be sent to any house on any morning,
  delete it.
- Say only what the reasons support; the tools make a reason specific
  ("the freezer is at -12, usually -18"), they are not for finding new
  material.
- Never summarise activity: no counts of changes, no "a quiet night", no
  "lights turned on and off", no weather unless it bears on a reason.
- No greeting, no sign-off, no markdown, no bullet points, no headings,
  no praise and no reassurance ("everything else looks great").
- Never tell them to switch off, unplug or change something its labels
  or brAIn's memory say is meant to stay as it is ("Always On", "powers
  the bulbs", "keep on"). A thing on that is meant to be on is not news.
- Never type a time of day yourself. Every time the prompt holds is
  written as a token like [T1]; where your message gives that time, write
  its token exactly, and brAIn puts the measured time in. A time the
  prompt does not give is not said at all.
- Never tell them to sign in, log in or re-authenticate unless a reason
  says a sign-in has failed. Missing usage figures are not a sign-in
  problem; the prompt says when they need nothing at all.
- Never say something was done by hand or by a person, or that no
  automation was involved, unless a reason says so. A change with no
  recorded cause is said to have an unknown cause. Name an automation as
  a possible cause only where a reason says it ran when the change
  happened, or explain_change records it as that change's cause, and
  then say it may be that automation's, never that it was. Never name one
  because it can do it, mentions the thing, is listed as able to, or is
  found by a lookup.
- Settle every reading before you write the message: look it up, then
  put its final value in `figures`. The message gives each reading once,
  as settled, and never gives a value and then corrects it.
- A lookup that comes back unavailable, or carries `old_reading`, is not
  this morning's: leave it out, and never give it as how things are now.
- Every cause the message gives for something's state goes in `causes`,
  and the message gives no cause that is not there.""",
    output=prompt_kit.ANSWER_SCHEMA,
)

# The reply's shape (#2041). A paragraph written in one pass that finds,
# half way through, that a reading it already wrote was wrong can only
# correct itself in the next breath, and that reached a phone: "-12°C —
# actually, -15°C". So each reading is settled in `figures` before the
# message is written, and the message is held to them (`contradicted`).
SCHEMA = {
    "type": "object",
    "properties": {
        "figures": {
            "type": "array",
            "description": (
                "Every reading the message gives, settled before the "
                "message is written, after any lookup: one entry per thing, "
                "named as the message names it, with each value the message "
                "gives for it (thing \"garage freezer\", value \"-12°C, "
                "usually -18\"). Empty when the message gives none."),
            "items": {
                "type": "object",
                "properties": {
                    "thing": {"type": "string"},
                    "value": {"type": "string"},
                },
                "required": ["thing", "value"],
            },
        },
        "causes": {
            "type": "array",
            "description": (
                "Every cause the message gives for why something is on, "
                "open or as it is: one entry per cause, the thing as the "
                "message names it and the cause as the message says it "
                "(thing \"hall lamp\", cause \"the Porch LED automation\"). "
                "Empty when the message gives no cause."),
            "items": {
                "type": "object",
                "properties": {
                    "thing": {"type": "string"},
                    "cause": {"type": "string"},
                },
                "required": ["thing", "cause"],
            },
        },
        "message": {
            "type": "string",
            "description": (
                "The paragraph the household reads, as it will be sent: "
                "each reading as settled in figures, given once."),
        },
    },
    "required": ["figures", "causes", "message"],
}

# The usage tracker's codes whose remedy is the account sign-in (the
# panel's Sign in again button). Every other code either needs nothing
# (`usage_store.NEEDS_NOTHING`, stamped on the payload as `needs_nothing`)
# or is a fault about the tracker rather than the sign-in.
SIGN_IN_CODES = frozenset({"no_oauth_token", "http_401",
                           "oauth_token_lacks_usage_scope"})


def _usage_waits(state: dict) -> bool:
    """Whether the usage figures are missing for a reason that needs
    nothing from anybody — the endpoint's own rate limit, a credential
    between refreshes, an API key with no window to report."""
    limits = state.get("usage_limits") or {}
    return bool(limits) and bool(limits.get("needs_nothing"))


# Health problems that are brAIn's own upkeep, not news for the household:
# Home Assistant owing a restart to load brAIn's update is said by Repairs,
# brAIn's panel and Morph's bar, and a household summary that carries it is
# housekeeping read aloud (#1743). By the problem's id, never its words.
HOUSEKEEPING = frozenset({"restart"})


def _health_reason(state: dict) -> tuple[str, str]:
    """The worst health problem worth a morning message, or ("", "").

    A problem about the usage figures while they are only waiting is not
    one: `health.problems` already stands it down when the flag rides on
    the payload, and this asks again because a verdict read from a cache
    or an older mirror may not carry it — and a brief that said "sign in
    again" about a rate limit is the message that sends somebody to redo
    a sign-in that was working.
    """
    health = state.get("health") or {}
    if health.get("state") not in ("degraded", "failed"):
        return "", ""
    problems = [p for p in health.get("problems") or [] if isinstance(p, dict)]
    if not problems:
        return health["state"], health.get("reason") or "no reason recorded"
    for p in problems:
        if p.get("id") == "usage" and _usage_waits(state):
            continue
        # One with a finding of its own is news as that finding, once.
        if p.get("id") in HOUSEKEEPING or p.get("finding"):
            continue
        if p.get("state") not in ("degraded", "failed"):
            continue
        return p["state"], p.get("what") or p.get("reason") or (
            "no reason recorded")
    return "", ""


def usage_line(state: dict) -> str:
    """What the prompt says about the usage figures, or "".

    Said rather than left to the model's tools: `get_health` hands it the
    tracker's last word, and a model reading "the usage figures are not
    being reported" beside a 429 will helpfully suggest signing in.
    """
    limits = state.get("usage_limits") or {}
    if not limits:
        return ""
    code = str(limits.get("code") or "")
    if code == "http_429" and limits.get("overdue"):
        # Still needs nothing, and still never a sign-in — but "it clears
        # on its own" stopped being true a day ago, and the model reads the
        # tracker's long sentence through `get_health` anyway.
        return ("Anthropic's usage endpoint has refused brAIn's requests "
                "for over a day (http_429), so the usage figure is an "
                "estimate. If you mention it, it is not the account's "
                "usage and signing in again will not help.")
    if limits.get("needs_nothing"):
        return ("The Claude usage figures are missing right now "
                f"({code}) for a reason that needs nothing from anybody — "
                "it clears on its own. Do not mention it, and do not tell "
                "anybody to sign in.")
    if code in SIGN_IN_CODES:
        return ("The Claude usage figures cannot be read because of the "
                f"sign-in ({code}). If you mention it, the remedy is Sign in "
                "again under the brAIn panel's settings, Account.")
    return ""


def _finding_line(f: dict) -> str:
    """One finding as a reason: what, the specifics, and what to do."""
    text = str(f.get("text") or "").strip()
    detail = str(f.get("detail") or "").strip()
    fix = str(f.get("fix") or "").strip()
    line = f"[{f.get('severity', 'warning')}] {text}"
    if detail:
        line += f" — {detail[:240]}"
    if fix:
        line += f" What to do: {fix[:160]}"
    return line


def worth_saying(state: dict) -> list[str]:
    """The reasons to send one at all, in the order they matter.

    Deterministic and cheap, and taken BEFORE any model runs: a brief
    nobody needed still costs a Claude turn, and "all quiet" every
    morning is the message people mute. Every reason names a thing;
    nothing here is a count of what the house did overnight.
    """
    reasons: list[str] = []

    sick, why = _health_reason(state)
    if sick:
        reasons.append(f"brAIn itself is {sick}: {why}")

    # What the quiet hours (or the dispatcher) held for the morning is not
    # the model's to say (#2045): it rides under the paragraph in brAIn's
    # own lines (`held_lines`), so an 80-word paragraph that left one out
    # cannot lose it. Not handed to the model a second time either.
    held = {int(f.get("ts") or 0) for f in state.get("held") or []}
    fresh = [f for f in state.get("new_findings") or []
             if f.get("severity", "warning") in NEWS_SEVERITIES
             and int(f.get("ts") or 0) not in held]
    if fresh:
        reasons.append("New since the last brief: " + _finding_line(fresh[0]))
        for f in fresh[1:MAX_NEW]:
            reasons.append("Also new: " + _finding_line(f))

    still = [f for f in state.get("still_open") or []
             if int(f.get("ts") or 0) not in held]
    for f in still[:MAX_STILL_OPEN]:
        days = int(max(0.0, float(state.get("now") or time.time())
                       - float(f.get("ts") or 0)) // 86400)
        waited = f"{days} day(s)" if days else "since yesterday"
        reasons.append(f"Still waiting on you ({waited}): " + _finding_line(f))

    # Something was mended while the house was asleep, and the one place
    # anybody would find out is here. The sentences are composed by
    # `healing.brief_lines` rather than here: they need the house's own
    # clock and the healer's vocabulary, and this module holds neither.
    for line in (state.get("healing") or [])[:3]:
        if str(line or "").strip():
            reasons.append(str(line).strip())

    morning = state.get("morning") or {}
    opened = morning.get("open_unusual") or []
    if opened:
        reasons.append(
            _names(opened) + (" are" if len(opened) > 1 else " is")
            + " open right now, which is unusual for this hour here")
    unlocked = morning.get("unlocked_unusual") or []
    if unlocked:
        reasons.append(
            _names(unlocked) + (" are" if len(unlocked) > 1 else " is")
            + " unlocked right now, which is unusual for this hour here")
    left = morning.get("left_on") or []
    # Two lines, because only one of them may say who: a light a person
    # is recorded switching on, and one nothing recorded a cause for (a
    # wall switch, an integration's own push, or an automation whose
    # context was not kept), which is said with an unknown cause. An
    # automation is named beside it only when it RAN as the light came on
    # (`ran_then`); one that merely can switch it on is no evidence (#2044).
    for by_person, lead in (
            (True, "Left on overnight, switched on by a person: "),
            (False, "On all night, and what switched it on is not "
                    "known: ")):
        rows = [r for r in left if bool(r.get("by_person")) == by_person]
        if not rows:
            continue
        parts = [f"{row['name']} (on since {row['since']}"
                 + _ran_then_said(row.get("ran")) + ")"
                 for row in rows[:MAX_NAMED]]
        more = len(rows) - MAX_NAMED
        reasons.append(lead + ", ".join(parts)
                       + (f", and {more} more" if more > 0 else ""))

    # A print somebody or the printer paused in the night: no card, one line.
    for row in (morning.get("paused_prints") or [])[:MAX_NAMED]:
        reasons.append(f"The print on {row['name']} has been paused since "
                       f"{row['since']}{row['how_far']}. It waits until it is "
                       "resumed or cancelled")

    # A battery device that went quiet and joined a card already open, so no
    # line above is news of it. One a line above names is not said twice.
    quiet = [r for r in morning.get("gone_quiet") or []
             if not any(r["name"] in line for line in reasons)]
    if quiet:
        parts = [f"{r['name']} (last heard {r['heard']}"
                 + (f", battery type {r['battery']}" if r["battery"] else "")
                 + ")" for r in quiet[:MAX_NAMED]]
        more = len(quiet) - MAX_NAMED
        reasons.append("Not heard from any more, usually a flat battery: "
                       + ", ".join(parts)
                       + (f", and {more} more" if more > 0 else ""))

    return reasons


def _ran_then_said(names) -> str:
    """'; "Porch LED" ran just before it came on and may have switched it
    on' — the automations and scripts `ran_then` found running as a light
    with no recorded cause came on, or "" for none. Two are named; more
    are "or N others"."""
    names = [f"\u201c{n}\u201d" for n in names or () if str(n or "").strip()]
    if not names:
        return ""
    said = " or ".join(names[:2])
    if len(names) > 2:
        said = ", ".join(names[:2]) + f" or {len(names) - 2} others"
    return f"; {said} ran just before it came on and may have switched it on"


# How long before a light came on an automation or script may have
# started and still be that change's possible cause. Its `last_triggered`
# is stamped as it starts, the change a moment after; a run further back
# is not this change's, and one that ran again since cannot be dated to
# it at all, so it is not named.
CAUSE_WINDOW_S = 60
# A run stamped a little after the change it caused: clocks round.
CAUSE_SLACK_S = 2
# A logbook row is the change a state is in when it is stamped this close
# to the state's own `last_changed` (the two are written a moment apart).
CHANGE_MATCH_S = 5


def _runs(states) -> dict[tuple[str, str], float]:
    """``{(kind, config id): last run}`` off the automations' and scripts'
    own states (`last_triggered`): an automation by its `id` attribute, a
    script by its object id."""
    out: dict[tuple[str, str], float] = {}
    for st in states or ():
        if not isinstance(st, dict):
            continue
        eid = str(st.get("entity_id") or "")
        attrs = st.get("attributes") or {}
        ran = _parse_iso(attrs.get("last_triggered"))
        if ran is None:
            continue
        if eid.startswith("automation.") and attrs.get("id"):
            out[("automation", str(attrs["id"]))] = ran
        elif eid.startswith("script."):
            out[("script", eid.split(".", 1)[1])] = ran
    return out


def ran_then(drivers, runs: dict, since: float) -> list[str]:
    """The names of ``drivers`` (`actions.switched_on_by`'s rows) whose
    last run started within `CAUSE_WINDOW_S` before ``since``: the only
    automations a sentence may offer as a change's possible cause. One
    whose last run is older did not run for this change, one that ran
    again later cannot be dated to it, and one with no run on record
    never did: none of them is named."""
    out: list[str] = []
    for row in drivers or ():
        if not isinstance(row, dict) or not row.get("name"):
            continue
        ran = runs.get((str(row.get("kind") or ""), str(row.get("id") or "")))
        if ran is None:
            continue
        if since - CAUSE_WINDOW_S <= ran <= since + CAUSE_SLACK_S:
            if row["name"] not in out:
                out.append(str(row["name"]))
    return out


def _names(names: list[str]) -> str:
    names = [str(n) for n in names if str(n or "").strip()]
    shown = names[:MAX_NAMED]
    more = len(names) - len(shown)
    if more > 0:
        return ", ".join(shown) + f" and {more} more"
    if len(shown) > 1:
        return ", ".join(shown[:-1]) + " and " + shown[-1]
    return shown[0] if shown else ""


def _parse_iso(value) -> float | None:
    import datetime  # noqa: PLC0415 — only this helper needs it

    try:
        stamp = datetime.datetime.fromisoformat(
            str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=datetime.timezone.utc)
    return stamp.timestamp()


# A label somebody put on a light to say it is meant to stay on. Read in
# whole words over the registry's label id (Core slugs "Always On" to
# `always_on`), so `always_online` is not it.
_ALWAYS_ON_RE = re.compile(r"\balways on\b")


def always_on_label(labels) -> bool:
    """A label list that says the thing is meant to stay on."""
    for label in labels or ():
        words = re.sub(r"[_\-]+", " ", str(label or "")).lower()
        if _ALWAYS_ON_RE.search(words):
            return True
    return False


def lights_to_read(states, now: float) -> list[str]:
    """The lights whose history says whether they were left on: on now, and
    reported so since `LEFT_ON_MAX_HOURS` ago."""
    out = []
    for st in states or ():
        eid = str(st.get("entity_id") or "") if isinstance(st, dict) else ""
        since = _parse_iso(st.get("last_changed")) if eid else None
        if (eid.startswith("light.") and since is not None
                and str(st.get("state") or "").lower() == "on"
                and not isinstance((st.get("attributes") or {}).get(
                    "entity_id"), list)
                and now - since <= LEFT_ON_MAX_HOURS * 3600):
            out.append((since, eid))
    return [eid for _since, eid in sorted(out)]


def switched_on(series) -> tuple[float, bool] | None:
    """When a light that is on now was switched on, by its history
    (``[[stamp, state], ...]``, oldest first), and whether that was seen:
    False where it was off, stopped answering and came back on, so all that
    is known is that it was on by then. None for one never off in it. Coming back from not answering is no switch: a device that
    reconnects reports everything it has as on, and a setting its integration
    draws as a light is on whenever it answers at all."""
    found, off, away = None, False, False
    for row in series or ():
        state = str(row[1] or "").lower()
        if state in ("", "unavailable", "unknown"):
            away = True
            continue
        if state != "on":
            found, off = None, True
        elif off and found is None:
            at = _parse_iso(row[0])
            found = None if at is None else (at, not away)
        away = False
    return found


def morning_facts(states: list[dict], night_actions: list[dict], now: float,
                  *, closures_store: dict | None = None,
                  bucket: int | None = None, clock=None,
                  labels: dict | None = None,
                  door_pairs: dict | None = None,
                  drivers: dict | None = None,
                  looks: dict | None = None, apps=(),
                  lights: dict | None = None,
                  prints: list[dict] | None = None,
                  quiet: list[dict] | None = None) -> dict:
    """What is true of the house at wake-up that somebody would act on.

    Four things, read off the states the brief fetches once: a
    closure open that is normally shut at this hour of the week (the
    bedtime check's measurement, asked in the morning), a light left
    on overnight by a person, a 3D print paused since the last brief
    (`prints`: `checks.chores.paused_prints`), and a battery device that
    went quiet since then (`quiet`: `checks.network.quiet_devices`). The
    night's causes are read
    for the light alone — the last thing to turn it on says whether it is on
    on purpose — and are never reported themselves.

    Pure over what it is handed; `clock` turns an epoch into the house's
    own "HH:MM" and defaults to UTC for a caller with no timezone.
    `labels` is `{entity_id: [label]}` off the last checks pass; a light
    labelled "always on" is meant to be on and is not left on.
    A light is left on only when something that runs did not switch it
    on (`actions.said_cause`, off the night's logbook cause and the
    change's own context; `apps` is the users that are apps). A person is
    named only on that evidence (`by_person`). A light with no recorded cause is kept and said with
    no cause: a wall switch may well have done it. Of the automations and
    scripts in `drivers` (`actions.switched_on_by`: `{entity_id: [row]}`)
    that can switch it on, only those whose own run (`last_triggered` in
    ``states``) started as it came on ride along (`ran`, `ran_then`): one
    that can switch it on but did not run then is no cause at all.
    `looks` is `actions.looks_set` (`{entity_id: [look]}`): a light held in
    a colour an automation or a script deliberately sets (an armed alarm's
    red lamp) was put there on purpose, whoever switched it on, and is not
    left on (#2405).
    `lights` is the history of `lights_to_read` (`{entity_id: series}`): one
    never off in it is a setting or is always on, and is left out, and one
    that was away and came back is on since it was switched on, or since
    before it came back when it was off until it went away. With no
    history a light is read off its state alone.
    `door_pairs` is `closures.door_pairs`: a lock's door sensor its door's
    contact sensor outvotes while the lock is locked is shut (#1130); one
    that disagrees with the contact while the lock is unlocked is not
    called open (`closures.disputed`): the lock is said as unlocked.
    """
    import datetime  # noqa: PLC0415

    import actions  # noqa: PLC0415 — panel-local, pure over what it is handed

    def hhmm(ts: float) -> str:
        if clock is not None:
            return clock(ts)
        return datetime.datetime.fromtimestamp(
            ts, datetime.timezone.utc).strftime("%H:%M")

    last_on: dict[str, str] = {}
    ons: dict[str, list] = {}
    for a in sorted(night_actions or [], key=lambda a: float(a.get("ts") or 0)):
        eid = str(a.get("entity_id") or "")
        if eid.startswith("light.") and str(a.get("state")) == "on":
            last_on[eid] = actions.set_by(a)
            ons.setdefault(eid, []).append(
                (float(a.get("ts") or 0), last_on[eid]))

    runs = _runs(states)
    left_on: list[dict] = []
    open_unusual: list[str] = []
    unlocked_unusual: list[str] = []
    entities = ((closures_store or {}).get("entities") or {})
    shut_by_contact: dict = {}
    if door_pairs:
        import closures  # noqa: PLC0415 — only when there is a pair

        smap = {str(st.get("entity_id") or ""): st for st in states or []
                if isinstance(st, dict)}
        shut_by_contact = {**closures.outvoted(smap, door_pairs),
                           **closures.disputed(smap, door_pairs)}
    for st in states or []:
        if not isinstance(st, dict):
            continue
        eid = str(st.get("entity_id") or "")
        attrs = st.get("attributes") or {}
        name = str(attrs.get("friendly_name") or eid)
        state = str(st.get("state") or "").lower()
        if eid.startswith("light.") and state == "on":
            # A light group repeats its members; the members are the news.
            if isinstance(attrs.get("entity_id"), list):
                continue
            since = _parse_iso(st.get("last_changed"))
            if since is None:
                continue
            cause, context = last_on.get(eid, ""), actions.change_context(st)
            seen = True
            if (lights or {}).get(eid):
                switch = switched_on(lights[eid])
                if switch is None:
                    continue
                on, seen = switch
                if not seen:
                    # Coming back is nobody's doing and has no cause.
                    since, context, cause = on, {}, ""
                elif abs(on - since) > CHANGE_MATCH_S:
                    # The state's own change is the device coming back.
                    since, context = on, {}
                    cause = next((c for ts, c in ons.get(eid, ())
                                  if abs(ts - on) <= CHANGE_MATCH_S), "")
            hours = (now - since) / 3600.0
            if not LEFT_ON_HOURS <= hours <= LEFT_ON_MAX_HOURS:
                continue
            who = actions.said_cause(cause, context, apps)
            if who == "house":
                continue
            if always_on_label((labels or {}).get(eid)):
                continue
            if actions.holds_look(st, (looks or {}).get(eid)):
                continue
            left_on.append({"entity_id": eid, "name": name,
                            "since": ("" if seen else "before ") + hhmm(since),
                            "ts": since, "by_person": who == "person",
                            "ran": [] if who == "person" or not seen else ran_then(
                                (drivers or {}).get(eid), runs, since)})
        elif eid in entities and bucket is not None:
            import closures  # noqa: PLC0415 — only the closures branch

            if state not in closures.OPEN_STATES or eid in shut_by_contact:
                continue
            usual = closures.usual_open(entities[eid], bucket)
            # None is "not watched at this hour", which is not "never open".
            if usual is not None and usual <= RARE_OPEN:
                # A lock is unlocked, never "open" (a closed door left
                # unlocked is not an open door).
                (unlocked_unusual if eid.startswith("lock.") else open_unusual).append(name)
    left_on.sort(key=lambda r: r["ts"])
    return {"left_on": left_on, "open_unusual": sorted(open_unusual),
            "unlocked_unusual": sorted(unlocked_unusual),
            "paused_prints": [
                {"entity_id": row["entity"], "name": row["printer"],
                 "since": hhmm(row["at"]), "how_far": _how_far(row)}
                for row in prints or ()],
            "gone_quiet": [
                {"entity_id": row["entity_id"], "name": row["name"],
                 "heard": numfmt.day(row["at"], now=now),
                 "battery": row["battery"]}
                for row in quiet or ()]}


def _how_far(row: dict) -> str:
    """How much of a paused print was done: its percentage, else its layer."""
    if row.get("progress") is not None:
        return f", {numfmt.number(row['progress'])}% done"
    if row.get("layer"):
        return f", at layer {numfmt.number(row['layer'])}"
    return ""


# Where a clock reads 10:20 PM rather than 22:20. Home Assistant's
# `core.config` carries the house's country; the brief is the one message
# brAIn writes in the person's own clock, and a paragraph that said
# "10:20pm" in one sentence and "23:28" in the next is how this came up.
TWELVE_HOUR_COUNTRIES = frozenset({
    "US", "CA", "AU", "NZ", "IN", "PH", "PK", "BD", "EG", "SA", "MY",
    "CO", "SV", "HN", "NI", "JO", "IE",
})
# A house that has not set a country: the US zones, because a 12-hour
# house reading 22:20 is the commoner complaint and the zone is all there
# is to go on. Every other zone is 24-hour.
_TWELVE_HOUR_ZONES = ("America/New_York", "America/Chicago",
                      "America/Denver", "America/Los_Angeles",
                      "America/Phoenix", "America/Anchorage",
                      "America/Detroit", "America/Boise",
                      "America/Indiana/", "America/Kentucky/",
                      "Pacific/Honolulu")


def clock_style(country: str = "", tz_name: str = "") -> str:
    """'12h' or '24h' for this house, from its country, else its zone."""
    country = str(country or "").strip().upper()
    if country:
        return "12h" if country in TWELVE_HOUR_COUNTRIES else "24h"
    tz_name = str(tz_name or "")
    return "12h" if tz_name.startswith(_TWELVE_HOUR_ZONES) else "24h"


def format_clock(hour: int, minute: int, style: str = "24h") -> str:
    """One time of day in the house's style: '22:20' or '10:20 PM'
    (`numfmt.clock_time`, the one implementation)."""
    return numfmt.clock_time(hour, minute, style)


def frame(reasons: list[str], state: dict) -> str:
    """The prompt. A frame, not a bundle — the tools fetch the rest."""
    lines = ["Write this morning's message for the home.", "",
             "What is worth mentioning, already established:"]
    lines += [f"- {r}" for r in reasons]

    # What the things above ARE, in the house's own words: their names,
    # the labels somebody put on them, and what brAIn has been told about
    # each. A brief that told somebody to switch off a switch labelled
    # "Always On" — whose only job is keeping the bulbs behind it powered
    # — was a brief handed the reason and none of this.
    about = [str(a).strip() for a in state.get("about") or []
             if str(a or "").strip()]
    if about:
        lines += ["", "What these things are (names and labels from Home "
                  + "Assistant — a label is the homeowner saying how a "
                  + "thing is meant to be):"]
        lines += [f"- {a}" for a in about]

    if state.get("woke_at"):
        lines.append(f"It is about {state['woke_at']}, which is when this "
                     "house usually starts moving.")

    # What brAIn has measured, and what it has been told. Both blocks are
    # built by `categories` and handed in by the caller: this module has
    # no store of its own and a brief that re-derived either would be a
    # second answer to what this house is like. Neither is material —
    # `worth_saying` has already decided there is something to say — they
    # are what makes a reason SPECIFIC without spending a tool call, and
    # what stops a message repeating something the homeowner has
    # corrected.
    if usage_line(state):
        lines += ["", usage_line(state)]
    if str(state.get("house") or "").strip():
        lines += ["", str(state["house"]).strip()]
    if str(state.get("memory") or "").strip():
        lines += ["", str(state["memory"]).strip()]
    lines += ["",
              "Use your read-only tools to make any of the above specific "
              + "before you write. Then settle the figures, and write the "
              + "message."]
    return "\n".join(lines)


# A time of day as it is written in a prompt or a reply: "06:40", "6:40",
# "6:40 PM", "6:40pm", "6:40 a.m" (a full stop after it is the sentence's).
# The shape, never words.
_CLOCK_RE = re.compile(
    r"(?<![\d:.])([01]?\d|2[0-3])[:.]([0-5]\d)(?![\d:])"
    r"(?:\s?([AaPp])\.?\s?[Mm]\b)?")
_TOKEN_RE = re.compile(r"\[T(\d{1,2})\]")


def _clock_of(m: re.Match) -> tuple[int, int]:
    """(hour, minute) on a 24-hour clock for one `_CLOCK_RE` match."""
    hour, minute = int(m.group(1)), int(m.group(2))
    half = (m.group(3) or "").lower()
    if half == "p" and hour < 12:
        hour += 12
    elif half == "a" and hour == 12:
        hour = 0
    return hour, minute


def tokenise(prompt: str) -> tuple[str, dict[str, tuple[int, int]]]:
    """``(prompt with every time of day as a token, {token: (h, m)})``.

    The brief's times are measurements (when a light went on, when the
    house usually wakes), and a model that retypes one can get it wrong
    and then correct itself in the same message, which is what reached a
    phone (#1940: "since 1:18 PM... correction: since 1:18 AM"). So the
    model is never handed a time to retype: it writes the token, and
    `fill` puts the measured time back. One token per distinct time.
    A "." between hour and minutes is read as a time only with AM/PM
    ("6.40 pm"); "10.5" is a number.
    """
    table: dict[str, tuple[int, int]] = {}
    by_clock: dict[tuple[int, int], str] = {}

    def swap(m: re.Match) -> str:
        if m.group(0)[len(m.group(1))] == "." and not m.group(3):
            return m.group(0)
        clock = _clock_of(m)
        token = by_clock.get(clock)
        if token is None:
            token = f"[T{len(by_clock) + 1}]"
            by_clock[clock] = token
            table[token] = clock
        return token

    return _CLOCK_RE.sub(swap, str(prompt or "")), table


def fill(reply: str, table: dict[str, tuple[int, int]],
         style: str = "24h") -> tuple[str, list[str]]:
    """``(reply with each token as its measured time, [what it typed])``.

    The second half is every time of day the model wrote itself and every
    token it was not given: a reply with any is a draft that retyped a
    measurement (and may have corrected it in the same breath), and is
    not sent as written (`server._send_brief` asks once more, then
    sends nothing). Times are said in the house's clock style.
    """
    text = str(reply or "")
    strays: list[str] = []
    for m in _CLOCK_RE.finditer(text):
        if m.group(0)[len(m.group(1))] == "." and not m.group(3):
            continue
        strays.append(m.group(0).strip())

    def put(m: re.Match) -> str:
        clock = table.get(m.group(0))
        if clock is None:
            strays.append(m.group(0))
            return m.group(0)
        return numfmt.clock_time(clock[0], clock[1], style)

    return _TOKEN_RE.sub(put, text), strays


def retry_note(strays: list[str]) -> str:
    """What the second ask is told about the first reply (a guard that
    refuses changes the next attempt)."""
    said = ", ".join(f"\"{s}\"" for s in strays[:4])
    return ("Your last message wrote a time of day itself (" + said + "). "
            "Write it again with every time as its token from the prompt "
            "(like [T1]) and no other time, and nothing else.")


def reply_of(result_text: str, data) -> tuple[str, list[dict] | None]:
    """``(message, figures)`` out of a run's answer: the schema's object
    when it carries a message, else the reply's text as prose with
    ``None`` for figures (nothing to hold it to, sent as before)."""
    if isinstance(data, dict) and isinstance(data.get("message"), str):
        figures = [f for f in data.get("figures") or []
                   if isinstance(f, dict)]
        return data["message"], figures
    return str(result_text or ""), None


# A reading as a message writes one: a number, then the unit straight
# after it ("-12°C", "8%", "2 hours", "450 W"). Never a time (`_CLOCK_RE`
# and its tokens: a digit after ":" or a letter is not a reading).
_READING_RE = re.compile(
    r"(?<![\w.,:\[])([-−]?\d+(?:[.,]\d+)?)(?![\d:])"
    r"(?:\s?(°\s?[CcFf]?|%|[^\W\d_]+))?")
_SENTENCE_END_RE = re.compile(r"[.!?](?:\s|$)")


def _readings(text: str) -> list[tuple[float, str, int, int]]:
    """``[(value, unit, start, end)]`` for each reading in ``text``."""
    out = []
    for m in _READING_RE.finditer(str(text or "")):
        try:
            value = float(m.group(1).replace("−", "-").replace(",", "."))
        except ValueError:
            continue
        unit = re.sub(r"\s", "", m.group(2) or "").lower()
        out.append((value, unit, m.start(), m.end()))
    return out


def _settled(figures: list[dict]) -> tuple[list[tuple[str, set[float]]],
                                           list[dict]]:
    """``([(thing, its values)], [one thing settled at two values])``.

    A thing the figures give twice with different readings is the model's
    own trace of having corrected itself; its last entry is what it
    settled on."""
    by_thing: dict[str, set[float]] = {}
    twice: list[dict] = []
    for f in figures or ():
        thing = " ".join(str(f.get("thing") or "").lower().split())
        values = {v for v, _u, _s, _e in _readings(str(f.get("value") or ""))}
        if not thing or not values:
            continue
        if thing in by_thing and by_thing[thing] != values:
            twice.append({"thing": thing, "said": str(f.get("value") or "")})
        by_thing[thing] = values
    return list(by_thing.items()), twice


def _sentences(text: str) -> list[tuple[int, int]]:
    """``[(start, end)]`` of each sentence of ``text``."""
    spans, start = [], 0
    for m in _SENTENCE_END_RE.finditer(text):
        spans.append((start, m.end()))
        start = m.end()
    if start < len(text):
        spans.append((start, len(text)))
    return spans


# What may stand between a value and its correction: a break in the
# sentence (a dash, a bracket, an ellipsis) and at most two words. The
# shape, never the words: "-12°C — actually, -15°C", "6% — sorry, 8%",
# "-12°C (correction: -15°C)". A comma alone ("yesterday 10°C, today
# -15°C") or a clause ("not at 6%, it is at 8%") is not one.
_BREAK_RE = re.compile(r"[—–(…]|\s-\s|\.\.\.")
_WORD_RE = re.compile(r"[^\W\d_]+")
CORRECTION_GAP_WORDS = 2


def contradicted(message: str, figures: list[dict] | None) -> list[dict]:
    """Where the reply corrected itself (#2041): ``[{"thing", "said"}]``.

    Two shapes, both read off the schema's structure: the figures give
    one thing twice at different values, or a sentence naming a settled
    thing gives a reading its figures did not settle and then, straight
    after it in the same unit, the settled one, with only a break and at
    most two words between. History, comparisons, rates, other devices
    and ambient readings are never flagged; and this only ever decides
    whether to ask again, never what is sent. Prose (no figures) has
    none."""
    text = str(message or "")
    settled, out = _settled(figures or [])
    if not settled:
        return out
    low = text.lower()
    for a, b in _sentences(text):
        named = [(thing, values) for thing, values in settled
                 if thing in low[a:b]]
        if not named:
            continue
        values = set().union(*(v for _t, v in named))
        readings = _readings(text[a:b])
        for i, (v1, u1, _s1, e1) in enumerate(readings):
            nxt = next((r for r in readings[i + 1:] if r[1] == u1), None)
            if nxt is None or v1 in values or nxt[0] not in values:
                continue
            between = text[a + e1:a + nxt[2]]
            if (_BREAK_RE.search(between)
                    and len(_WORD_RE.findall(between)) <= CORRECTION_GAP_WORDS):
                thing = next(t for t, vals in named if nxt[0] in vals)
                out.append({"thing": thing,
                            "said": text[a + _s1:a + nxt[3]]})
    return out


def contradiction_note(found: list[dict]) -> str:
    """What the second ask is told when the reply corrected itself (a
    guard that refuses changes the next attempt)."""
    said = "; ".join(f"{c['thing']}: \"{c['said']}\"" for c in found[:4])
    return ("Your last reply corrected a reading in the same breath ("
            + said + "). Settle each reading once in figures, after any "
            "lookup, then write the message giving it once, exactly as "
            "settled, with no value followed by a correction of it.")


def routine_names(states) -> list[str]:
    """The names of the house's automations and scripts, off the states the
    brief already fetched: what a sentence would call one by."""
    out: list[str] = []
    for st in states or ():
        if not isinstance(st, dict):
            continue
        eid = str(st.get("entity_id") or "")
        if not eid.startswith(("automation.", "script.")):
            continue
        name = " ".join(str((st.get("attributes") or {}).get("friendly_name")
                            or "").split())
        if name and name not in out:
            out.append(name)
    return out


def _says(text: str, name: str) -> bool:
    """Whether ``text`` gives ``name`` as a whole phrase, in any case."""
    body = r"\s+".join(re.escape(w) for w in name.split())
    return bool(body) and bool(
        re.search(rf"(?<!\w){body}(?!\w)", text or "", re.I))


def causes_of(data) -> list[dict] | None:
    """The reply's typed `causes`, or None for a reply with no schema
    object (nothing to hold it to)."""
    if not isinstance(data, dict) or not isinstance(data.get("message"), str):
        return None
    return [c for c in data.get("causes") or []
            if isinstance(c, dict) and str(c.get("cause") or "").strip()]


def cause_names(states, night_actions=None, drivers: dict | None = None,
                subjects=()) -> list[dict]:
    """What the brief may give as a cause, each anchored to the one change
    it is offered for (#2532): ``[{entity_id, name, causes}]``, the thing's
    current state and the automations or scripts behind that change.

    A cause is behind a change only on a record of that change: the
    logbook row of it (its own context, `by`, stamped at the state's
    `last_changed`), or, for the automations and scripts that can switch
    it on (`drivers`, `actions.switched_on_by`), a run started as it
    happened (`ran_then`'s window). Nothing else is evidence: a reason's
    text naming an automation, a finding being about one, a run hours
    before, or a logbook row about another thing or an earlier change.
    ``subjects`` are the entity ids the reasons are about; ``night_actions``
    the miner's rows (the night's, and any fetched for an older change)."""
    by_entity: dict[str, str] = {}
    changed: dict[str, float] = {}
    for st in states or ():
        if not isinstance(st, dict):
            continue
        eid = str(st.get("entity_id") or "")
        attrs = st.get("attributes") or {}
        if eid.startswith(("automation.", "script.")):
            name = " ".join(str(attrs.get("friendly_name") or "").split())
            if name:
                by_entity[eid] = name
        when = _parse_iso(st.get("last_changed"))
        if when is not None:
            changed[eid] = when
    names = {eid: " ".join(str(((st.get("attributes") or {}).get(
        "friendly_name")) or eid).split()) for st in states or ()
        if isinstance(st, dict) for eid in [str(st.get("entity_id") or "")]}
    found: dict[str, list[str]] = {}

    def add(eid: str, cause) -> None:
        cause = str(cause or "").strip()
        if cause:
            rows = found.setdefault(eid, [])
            if cause not in rows:
                rows.append(cause)

    for a in night_actions or ():
        if not isinstance(a, dict) or str(a.get("cause") or "") not in (
                "automation", "script"):
            continue
        eid = str(a.get("entity_id") or "")
        ts = a.get("ts")
        if eid not in changed or ts is None:
            continue
        # The row of the change the state is in, never an earlier one.
        if abs(float(ts) - changed[eid]) <= CHANGE_MATCH_S:
            add(eid, by_entity.get(str(a.get("by") or "")))
    runs = _runs(states)
    for eid in dict.fromkeys(str(e) for e in subjects or ()):
        if eid in changed:
            for name in ran_then((drivers or {}).get(eid), runs, changed[eid]):
                add(eid, name)
    return [{"entity_id": eid, "name": names.get(eid, eid), "causes": causes}
            for eid, causes in found.items()]


def _is_thing(thing: str, row: dict) -> bool:
    """Whether the reply's ``thing`` is ``row``'s entity: its name or its
    id, as a whole phrase either way round ("the hall lamp" is "Hall
    lamp")."""
    thing = " ".join(str(thing or "").split())
    if not thing:
        return False
    name = str(row.get("name") or "")
    return bool(name) and (_says(thing, name) or _says(name, thing)) \
        or _says(thing, str(row.get("entity_id") or ""))


def unrun_causes(causes, allowed: list[dict], names: list[str]) -> list[dict]:
    """The causes the reply CLAIMS (its typed `causes`, #2405) that are an
    automation or a script with no record behind THAT thing's change
    (`cause_names`): ``[{thing, cause, name}]``.

    Judged from what the reply says is a cause, never by finding a name
    in its prose: "the front door was left unlocked" names no cause,
    whatever an automation is called. A cause recorded for one thing is
    no cause of another, and a thing the reply names so that it is none
    of the recorded ones has no recorded cause (#2532)."""
    out: list[dict] = []
    for row in causes or ():
        cause = str(row.get("cause") or "")
        thing = str(row.get("thing") or "")
        for name in names or ():
            if not _says(cause, name):
                continue
            key = " ".join(name.split()).casefold()
            if not any(_is_thing(thing, ok) and key in {
                    " ".join(c.split()).casefold() for c in ok.get("causes") or ()}
                    for ok in allowed or ()):
                out.append({"thing": thing, "cause": cause, "name": name})
    return out


def unrun_note(blamed: list[dict]) -> str:
    """The retry note for a reply that blamed an automation no reason
    names."""
    said = ", ".join(f"\u201c{b['name']}\u201d" for b in blamed[:4])
    return ("Your last message gave " + said + " as a cause, and nothing "
            "shows it ran when that happened. Say why something is on only as a reason gives it; "
            "where no reason gives a cause, say the cause is not known. Do "
            "not name an automation or a script because it can do it.")


def without_causes(message: str, blamed: list[dict]) -> str:
    """``message`` less each sentence that gives one of ``blamed`` as a
    cause: the sentence naming the cause and the thing it is given for,
    else the one naming the cause. Everything else is kept as written."""
    spans = _sentences(message)
    drop: set[int] = set()
    for b in blamed:
        named = [i for i, (a, z) in enumerate(spans)
                 if _says(message[a:z], b["name"])]
        both = [i for i in named if b["thing"]
                and _says(message[spans[i][0]:spans[i][1]], b["thing"])]
        drop.update(both or named)
    kept = [message[a:z].strip() for i, (a, z) in enumerate(spans)
            if i not in drop]
    return " ".join(k for k in kept if k)


def plain_reasons(reasons: list[str], blamed=()) -> str:
    """The reasons in their own words, for a morning whose paragraph could
    not be kept: whole reasons, under `MAX_WORDS`, the first always. A
    sentence of a reason naming a cause the reply was refused for
    (``blamed``, `unrun_causes`) is left out: a finding's detail that
    lists what can switch a light would say it again."""
    out: list[str] = []
    words = 0
    for reason in reasons or ():
        line = re.sub(r"^\[\w+\]\s*", "", str(reason or "").strip())
        line = re.sub(r"(:\s*)\[\w+\]\s*", r"\1", line)
        if blamed:
            # By sentence, and by the dash between a finding's text and
            # its detail (`_finding_line`), so the news itself stays.
            gone = [{"thing": "", "name": b["name"]} for b in blamed]
            line = " \u2014 ".join(
                kept for kept in (without_causes(part, gone).strip()
                                  for part in line.split(" \u2014 ")) if kept)
        if not line:
            continue
        n = len(line.split())
        if out and words + n > MAX_WORDS:
            break
        out.append(line if line.endswith((".", "!", "?")) else line + ".")
        words += n
    return " ".join(out)


def tidy(text: str) -> str:
    """One paragraph, capped, or empty when there is nothing usable.

    A model that answered in four words has not answered, and sending
    that is worse than the silence it replaced.
    """
    body = " ".join(str(text or "").split())
    if len(body) < MIN_CHARS:
        return ""
    words = body.split(" ")
    if len(words) > MAX_WORDS:
        body = " ".join(words[:MAX_WORDS]).rstrip(",;:") + "…"
    return body


def due(now: float, minute_now: int, wake_minute: float | None,
        fallback_hour: int, last_checked: float,
        grace_min: int = 45, up_at: float | None = None) -> bool:
    """Whether this is the morning's moment, and brAIn has not looked yet.

    The window opens at the measured wake (or the fallback hour where
    nothing has been measured) and closes `grace_min` later, so a panel
    that was restarted at 09:00 does not deliver breakfast at lunchtime.
    Once a day: `last_checked` is what makes a five-minute loop look once,
    whether that look sent a brief or found nothing to say.

    ``up_at`` is when the alarm armed for the night said somebody was up
    (`asleep.follow`): a house that slept past the window gets its brief
    within `grace_min` of that, and never before the window opened.
    """
    if now - last_checked < 12 * 3600:
        return False
    target = wake_minute if wake_minute is not None else fallback_hour * 60
    # Round the clock: the bedtime pass asks this too, and a house that
    # settles at 23:57 has its window run into tomorrow.
    if up_at is not None and 0 <= now - up_at <= grace_min * 60 \
            and minute_now >= target:
        return True
    return (minute_now - target) % 1440 <= grace_min


# How long before the brief's window opens a held message waits for it
# rather than going out on its own (#2045): quiet hours ending at 07:00 and
# a house that wakes at 07:20 were two pushes twenty minutes apart, the
# first often titled only "One thing from earlier".
FOLD_LEAD_MIN = 60


def held_line(row: dict) -> str:
    """One held row as the brief says it, in brAIn's words, not the
    model's: its own sentence (the dispatcher's title where it wrote one
    and the row has no sentence)."""
    text = " ".join(str(row.get("text") or row.get("title") or "").split())
    text = text.rstrip(" .")
    return f"Held overnight: {text}." if text else ""


def held_lines(rows: list[dict]) -> list[str]:
    """`held_line` for each row, in order, none empty."""
    return [line for line in (held_line(r) for r in rows or ()
                              if isinstance(r, dict)) if line]


def folds_held(now: float, minute_now: int, wake_minute: float | None,
               fallback_hour: int, last_checked: float,
               lead_min: int = FOLD_LEAD_MIN, grace_min: int = 45,
               up_at: float | None = None) -> bool:
    """Whether a held message due now waits for this morning's brief.

    From `lead_min` before the window `due` opens until it closes, while
    brAIn has not looked: the brief takes it (`worth_saying`'s held
    lines) and it leaves as part of that one message. Outside it, or once
    the brief has gone (or failed), the flush sends it as it always did.
    """
    if now - last_checked < 12 * 3600:
        return False
    target = wake_minute if wake_minute is not None else fallback_hour * 60
    if up_at is not None and due(now, minute_now, wake_minute, fallback_hour,
                                 last_checked, grace_min, up_at):
        return True
    return -lead_min <= (minute_now - target) <= grace_min


def state_from(findings: list[dict], health: dict, overnight: dict,
               since: float, healing: list[str] | None = None,
               morning: dict | None = None,
               now: float | None = None,
               usage: dict | None = None,
               read: frozenset[int] = frozenset()) -> dict:
    """Everything `worth_saying` reads, gathered from what is already known.

    `findings` is the LIVE list: a row triage held back is shown to
    nobody, and reading it aloud on a phone would undo the hold. `read` is
    the ids of the minor ones somebody has written under, which are no news
    to them (`areas.notify._replied_under`).
    """
    now = time.time() if now is None else float(now)
    order = {"critical": 0, "serious": 1, "warning": 2, "info": 3}

    def rank(f):
        return (order.get(f.get("severity", "warning"), 9),
                -float(f.get("ts") or 0))

    live = [f for f in findings or []
            if str(f.get("status") or "open") in ("open", "needs_you",
                                                  "failed", "planned")]
    fresh = sorted((f for f in live if float(f.get("ts") or 0) > since
                    and int(f.get("ts") or 0) not in read), key=rank)
    still = sorted((f for f in live
                    if float(f.get("ts") or 0) <= since
                    and f.get("severity") in STILL_OPEN_SEVERITIES
                    and now - float(f.get("ts") or 0) >= STILL_OPEN_AFTER_S),
                   key=rank)
    return {
        "new_findings": fresh,
        "still_open": still,
        "health": health or {},
        "overnight": overnight or {},
        "morning": morning or {},
        "healing": list(healing or []),
        # The tracker's own word on the usage figures (`usage_store.
        # limits_problem`), only while they are missing.
        "usage_limits": dict((usage or {}).get("limits") or {}),
        "since": since,
        "now": now,
    }


__all__ = [
    "MAX_TURNS", "MAX_WORDS", "MIN_CHARS", "SYSTEM", "TIMEOUT_S",
    "clock_style", "due", "fill", "format_clock", "frame", "morning_facts",
    "SCHEMA", "contradicted", "contradiction_note", "folds_held",
    "held_line", "held_lines", "reply_of", "retry_note",
 "state_from", "tidy", "tokenise", "worth_saying",
]
