"""Is brAIn working — one verdict, and the sentence that goes with it.

`brain doctor` answers this when somebody runs it. Nothing answered it
the rest of the time, which is the whole gap: the failures this add-on
has actually shipped were quiet ones — a listener that died, a credential
that expired on a Tuesday, a consolidator running and landing nothing —
and every one of them was visible from inside the add-on hours before
anybody noticed from outside it.

Four rules shape what is here.

**A verdict is a state and a sentence, never a score.** One number over a
house hides its worst problem inside an average, and an average that
moves from 92 to 88 is not something anybody can act on. The state is the
worst thing found, the reason names that thing, and the whole list rides
along underneath.

**Every problem names the switch, not the symptom.** "degraded" on its
own sends somebody to the log; "the automation listener is not running —
turn on `enable_automations`, or its exit is in the add-on log" sends
them to the thing that fixes it.

**Optional is not broken.** The daemon roll-call is deliberately
descriptive — a house with the terminal switched off has no ttyd and
nothing is wrong — so the interpretation happens here, against the
options, and a daemon nothing asked for is never a fault.

**"I could not look" is its own answer.** A missing figure is reported as
unknown rather than folded in as healthy; the same rule the checks
snapshot applies to every key it fetches. The one exception is the panel
itself: whoever is reading this verdict got it from the panel, so a
verdict that could not be built at all is `failed` by construction, and
that is what the mirror's own age answers for a reader who is not the
panel.
"""
from __future__ import annotations

import time

import house_tools
import numfmt

# The three states, worst last. `sensor.brain_health` carries one of these
# as its state, so they are a closed vocabulary and an automation may key
# on them.
STATES = ("ok", "degraded", "failed")

# A checks pass this far past its own interval has stopped happening.
# Three intervals rather than one: a pass takes minutes, a Pi under load
# takes longer, and a health sensor that cries wolf on a slow morning is a
# health sensor people disable.
CHECKS_OVERDUE_FACTOR = 3.0
# The consolidator runs every five minutes and files when there is
# something to file. A day and a bit with nothing landing is the same
# threshold the stale-queue warning uses.
CONSOLIDATION_STALE_H = 26.0
# Below this many runs, a failure rate is an anecdote.
MIN_RUNS_FOR_RATE = 6
FAILURE_RATE_DEGRADED = 0.5
# Refused-credential runs from ONE face before that face is a problem.
# One is a blip — an access token lapsing between refreshes can cost the
# run that meets it — and two is the same press retried. Three separate
# runs of one runner refused, with the latest of them still refused, is a
# credential that is not working for that runner, which the sign-in check
# cannot see when every other face authenticates another way.
AUTH_RUNS_DEGRADED = 3
# Tasks that failed one after another, with none that worked since, before
# that is a problem. One is that task's own story and two can be the same
# request made twice.
TASKS_FAILED_DEGRADED = 3
# What the automation listener journals its tasks under, and what each is.
# A listener that answers none of them is still running, so the roll-call
# has nothing to say about it.
TASK_SOURCES = {
    "task": "tasks for automations, reports and other apps",
    "morph": "requests from the Morph dashboard",
}
# The mirror is rewritten after every checks pass and hourly in between.
# Twice that is a panel that has stopped writing.
MIRROR_STALE_H = 2.5
# A quiet window is hours, not days. Past this the flush is not running:
# generous enough that a 22->7 hold plus a long weekend of nobody looking
# is not accused, tight enough that a dead loop is caught the same day.
HELD_TOO_LONG_H = 30.0
# The voice worker pool rewrites its heartbeat file every 30s from its main
# loop (and after every answered turn). A heartbeat older than this on a
# pool whose PROCESS is still in the roll-call is a pool that has stopped
# going round: the process table says "running", nothing is claiming the
# requests HA drops, and voice is down with every other surface saying so
# nowhere. The integration's "Assist healthy" sensor reads the same file
# with the same window (`assist_health.HEARTBEAT_FRESH_S`, held equal by a
# test), so the two cannot disagree about which pool is alive.
POOL_HEARTBEAT_STALE_S = 150

# Which daemons matter, and what turns each one on. A daemon whose option
# is off is not missing; it was not asked for.
#
# **The option names are `config.yaml`'s, and two of them were not.** This
# table asked after `enable_assist` and `enable_automations`, which the
# add-on has never had — they are `enable_assist_integration` and
# `enable_automation_integration`, which is what `run.sh` reads when it
# decides whether to start either. `options.get()` answered `None` on
# every real install, so both entries were skipped every time: the
# automation listener dying was reported by nothing, and `_assist_daemon`
# — the one `failed` verdict about voice — returned on its first line and
# could never fire. A guard keyed on a name that does not exist is a
# guard that is off, and it is off silently, which is why
# `tests/test_health.py` now pins every name here against the add-on's
# own schema rather than writing them down from the same guess the code
# did. (`enable_terminal` and `learning` were right, which is exactly
# what made the other two invisible.)
DAEMONS = {
    "usage_tracker": {
        "always": True,
        "what": "the usage tracker",
        "fix": "It reports your Claude usage. Restart the add-on; if it "
               "stays down, its error is in the add-on log.",
        "severity": "degraded",
    },
    "memory_consolidator": {
        # run.sh starts neither of these when `learning` is off, so a
        # house that switched learning off is not a house with two dead
        # daemons — that was a permanent `degraded` about a choice.
        "option": "learning",
        "what": "the filing of facts into memory",
        "fix": "Nothing is filing what brAIn learns into memory.md. "
               "Restart the add-on.",
        "severity": "degraded",
    },
    "study_watcher": {
        "option": "learning",
        "what": "the pick-up of study requests",
        "fix": "Study requests from the ask bar will not be picked up. "
               "Restart the add-on.",
        "severity": "degraded",
    },
    "automation_listener": {
        "option": "enable_automation_integration",
        "what": "the listener for tasks from automations",
        "fix": "brain.run_task, brain.ask, AI tasks and insight reports "
               "will time out with nothing reading them. Restart the "
               "add-on; if it stays down, its exit is in the add-on log.",
        "severity": "failed",
    },
    "ttyd": {
        "option": "enable_terminal",
        "what": "the terminal",
        "fix": "The classic terminal on the Ask tab has nothing behind it. "
               "Restart the add-on.",
        "severity": "degraded",
    },
}


# The panel's own loops (`server._loop_health`), in the words a person
# would use, with their verb: every screen says "<what> stopped". A loop's
# NAME is an implementation detail; what stopped is the thing it does. The
# generation worker is the one `failed`: with it gone, every card, fix and
# plan queues for ever while every other surface says "queued" — the panel is
# up and the part of it that does the work is not.
LOOPS = {
    "worker": ("the queue that makes cards and runs fixes has", "failed"),
    "scheduler": ("the automatic card updates have", "degraded"),
    "checks": ("the house checks have", "degraded"),
    "devloop": ("the reports about brAIn itself have", "degraded"),
    "baselines": ("the nightly measurements have", "degraded"),
    "notify_flush": ("the queue of held notifications has", "degraded"),
    "brief": ("the morning brief has", "degraded"),
    "evening": ("the bedtime checks have", "degraded"),
    "healing": ("overnight healing has", "degraded"),
    "weekly": ("the weekly report has", "degraded"),
    "maintainer": ("the tidy-ups, update notes and house book have",
                   "degraded"),
    "requests": ("the reading of answers given in Home Assistant has",
                 "degraded"),
    "transcripts": ("the sorting of the terminal's past chats has",
                    "degraded"),
    "morph": ("Morph's Ask line and the list it draws have", "degraded"),
    "notify_learn": ("the weekly notification suggestions have", "degraded"),
    "presence": ("the greetings and the record of how brAIn grows have",
                 "degraded"),
    "followups": ("the follow-up looks at what brAIn changed have",
                  "degraded"),
    "timed": ("the scheduled events have", "degraded"),
    "resident": ("brAIn's own looks at the house have", "degraded"),
    "situation": ("the reading of what the house is doing now has",
                  "degraded"),
    "options": ("the reading of the add-on's options has", "degraded"),
    "house_tools": ("the look at brAIn's own Home Assistant tools has",
                    "degraded"),
}


# The Resident's looks held by an allowance this long is a house nobody is
# watching, not a pause (#631); and a queue this full is one about to drop.
RESIDENT_HELD_DEGRADED_S = 3600
RESIDENT_QUEUE_FULL = 0.8
# Looks in a row that ran out of time before health says so (#721).
RESIDENT_TIMEOUTS_DEGRADED = 2
# Questions in a row that Minecraft never showed to the player.
MINECRAFT_UNSHOWN_DEGRADED = 3


# The learning loops (`server._learning_diagnostics`): a loop that had
# something to do and has produced nothing for this long is stalled,
# whatever its process says. One with nothing to do is not (#1925, #1926).
LEARNING_STALL_DAYS = 14
LEARNING_LOOPS = {
    "study": ("brAIn's study sessions",
              "study session that finished",
              "One is asked for each week, at night; each session's own "
              "words are in the add-on log."),
    "consolidator": ("the memory consolidator",
                     "change it made to memory",
                     "Nothing it was handed was worth keeping, or every pass "
                     "is failing; the add-on log says which."),
}


# What ends nearly every stopped part, as the one step a status line gives.
RESTART = "Restart the brAIn add-on"


def _problem(state: str, what: str, fix: str, key: str, step: str = "") -> dict:
    """One row. ``step`` is only for a part of brAIn that should be running
    and is not: the one thing that puts it right, in a few words. Its being
    there is what makes a problem one that a pause or a pending restart must
    not hide (`stopped`), so a figure that is missing, a job that is late, a
    loop that learned nothing or one failed pass that brAIn runs again by
    itself carries none."""
    return {"state": state, "what": what, "fix": fix, "id": key,
            **({"step": step} if step else {})}


def stopped(rows) -> dict | None:
    """The worst of ``rows`` that is a part of brAIn that has stopped."""
    return next((p for p in rows or [] if isinstance(p, dict)
                 and p.get("step")), None)


def _loop_problems(diag: dict) -> list[dict]:
    """A loop that stopped, one that stopped going round, and a worker on
    one job for longer than any job may take.

    A loop that was CANCELLED is a shutdown and says nothing. An absent
    `loops` block is a mirror from before this existed, or a panel that
    could not say — "I could not look", never "nothing is wrong", and
    never a fault either.
    """
    found: list[dict] = []
    loops = diag.get("loops")
    if not isinstance(loops, dict):
        return found
    for name, row in loops.items():
        if not isinstance(row, dict) or row.get("stopped"):
            continue
        what, severity = LOOPS.get(name, (f"the {name} loop has", "degraded"))
        if row.get("alive") is False:
            reason = str(row.get("error") or "").strip()
            found.append(_problem(
                severity, f"{what} stopped",
                "It will not start again by itself. Restart the add-on"
                + (f"; it stopped with: {reason}" if reason else
                   "; the reason is in the add-on log") + ".",
                f"loop:{name}", RESTART))
            continue
        age, limit = _num(row.get("beat_age_s")), _num(row.get("stall_after_s"))
        if age is not None and limit and age > limit:
            found.append(_problem(
                "degraded", f"{what} stopped",
                f"brAIn last heard from this part {int(age // 60)} minutes "
                "ago: it is stuck on something. Restart the add-on.",
                f"loop:{name}", RESTART))
        busy, cap = _num(row.get("busy_s")), _num(row.get("busy_limit_s"))
        if busy is not None and cap and busy > cap:
            found.append(_problem(
                "degraded", f"{what} stopped on one job",
                f"It has been on it for {int(busy // 60)} minutes, longer than "
                "any card or fix is allowed to take, so everything queued "
                "behind it is waiting. Restart the add-on.",
                f"loop:{name}:busy", RESTART))
    return found


def _learning_problems(diag: dict, now: float) -> list[dict]:
    """A learning loop that has produced nothing for `LEARNING_STALL_DAYS`.

    Each row of `learning` says when the loop last produced something
    (`last`), whether the household switched it off (`off`, never
    flagged), and since when brAIn has been learning at all (`since`), so
    a loop that never produced anything is flagged only once it has had
    the fortnight. No `learning` block is "I could not look".

    A row that also says whether the loop had anything to do (`idle`) is
    judged on that first (#1925, #1926): no study due and a
    question there was nothing to ask are silence, not a stall. A loop
    that had work and produced nothing past the limit is flagged, with
    what is holding it when that is known (`holding`: a failed session, a
    request nothing picked up, a full guess queue) and saying nothing
    known holds it when it is not. A row without `idle` (the
    consolidator) keeps the plain rule."""
    found: list[dict] = []
    rows = diag.get("learning")
    if not isinstance(rows, dict):
        return found
    limit = LEARNING_STALL_DAYS * 86400
    for name, (what, unit, fix) in LEARNING_LOOPS.items():
        row = rows.get(name)
        if not isinstance(row, dict) or row.get("off"):
            continue
        holding = str(row.get("holding") or "").strip().rstrip(".")
        if row.get("idle"):
            continue
        last, since = _num(row.get("last")), _num(row.get("since"))
        if last:
            if now - last <= limit:
                continue
            days = int((now - last) // 86400)
            said = (f"{what} have produced nothing in {days} days"
                    if what.endswith(("questions", "sessions")) else
                    f"{what} has produced nothing in {days} days")
            reason = f"The last {unit} was on {numfmt.day(last, now=now)}. "
        elif since and now - since > limit:
            said = (f"{what} have never produced anything"
                    if what.endswith(("questions", "sessions")) else
                    f"{what} has never produced anything")
            reason = (f"brAIn has been learning since {numfmt.day(since, now=now)}, and "
                      "nothing has come of this yet. ")
        else:
            continue
        if holding:
            reason += f"It had work and is held: {holding}. "
        elif "idle" in row:
            # Due, and nothing brAIn knows of holds it: the loop that went
            # quiet without saying why is the one this rule is for.
            reason += ("It had work to do and nothing brAIn knows of is "
                       "holding it. ")
        found.append(_problem("degraded", said, reason + fix,
                              f"learning:{name}"))
    return found


def _late_jobs(diag: dict) -> list[dict]:
    """A regular job that has stopped coming, as `on_time.late` judged it
    for the finding too, so the two cannot disagree. A measurement with no
    answer yet has its finding and is not brAIn failing. ``finding``: each
    has a card of its own, so the brief says it once."""
    late = (diag.get("on_time") or {}).get("late") or []
    return [{**_problem("degraded", job["text"][:1].lower() + job["text"][1:],
                        f"{job['detail']} {job['fix']}", f"late:{job['id']}"),
             "finding": True}
            for job in late if not job.get("measured")]


def _resident_problems(diag: dict, now: float) -> list[dict]:
    """A Resident whose looks have been held by an allowance for more than
    an hour, and one whose queue is nearly full. Both read "everything is
    running" from every other rule: the loop is alive and beating."""
    res = diag.get("resident")
    if not isinstance(res, dict):
        return []
    found = []
    since = _num(res.get("held_since"))
    # Held by the account's usage limit is resting, and the verdict says
    # that instead, with when it ends (`resting`): an hour of it is not a
    # fault and has nothing for anybody to do.
    if since and now - since > RESIDENT_HELD_DEGRADED_S and not resting(diag, now):
        why = str(res.get("last_error") or "").strip() or "an allowance is spent"
        found.append(_problem(
            "degraded",
            f"brAIn has not looked at the house for {int((now - since) // 3600)} "
            "hour(s)",
            f"Its looks are held: {why}. Nothing new is being looked at until "
            "that resets; what it has already filed is still on Needs you.",
            "resident:held"))
    # A look that ran out of time hands its whole batch back unreviewed; it
    # stays queued and the next look takes a smaller batch. One is a slow
    # minute and says nothing here; two in a row is a loop not keeping up.
    left = _num(res.get("left_unreviewed"))
    if left and (_num(res.get("timeouts")) or 0) >= RESIDENT_TIMEOUTS_DEGRADED:
        found.append(_problem(
            "degraded",
            f"brAIn's last {int(_num(res.get('timeouts')) or 0)} looks ran out "
            f"of time, leaving {int(left)} new finding(s) unreviewed",
            "They stay queued, and each look now takes a smaller batch until "
            "one comes back. If it keeps happening, the add-on log says what "
            "the look was waiting on.",
            "resident:timed_out"))
    queued, cap = _num(res.get("queue_len")), _num(res.get("queue_max"))
    if queued is not None and cap and queued / cap > RESIDENT_QUEUE_FULL:
        found.append(_problem(
            "degraded",
            f"brAIn's queue of things to look at is nearly full ({int(queued)} "
            f"of {int(cap)})",
            "It is taking in more than it looks at; past the limit the oldest "
            "are dropped unlooked-at. The add-on log says what is holding it.",
            "resident:queue"))
    return found


def _minecraft_problems(diag: dict) -> list[dict]:
    """The Minecraft companion's questions going unseen: one is a player in
    the middle of something, several in a row is the game not showing them."""
    row = diag.get("minecraft")
    unshown = _num(row.get("unshown")) if isinstance(row, dict) else None
    if not unshown or unshown < MINECRAFT_UNSHOWN_DEGRADED:
        return []
    return [_problem(
        "degraded",
        f"the last {int(unshown)} choices brAIn offered in Minecraft never showed",
        "A player who was still there was told them by number instead. "
        "⚙ › Minecraft, under Talked with, says why.",
        "minecraft:unshown")]


def expected_daemons(options: dict | None = None) -> frozenset[str]:
    """Which daemons this configuration actually asked to have running.

    The roll-call in `/api/diagnostics` is deliberately descriptive — it
    reports every daemon by name, running or not — and a reader that
    takes it literally reports a choice as a fault. Two kinds of daemon
    are absent on purpose. One whose **option is off** was not asked for.
    And the assist channel is one JOB with two implementations: either
    the worker pool or the classic listener answers voice and
    `assist_fast_mode` picks, so whichever one is not chosen is correctly
    absent — asking after both by name is how `not running:
    assist_listener` ended up at the top of the fault list on every
    fast-mode install.

    Returned as a set rather than as a verdict because the two callers
    want different loudness from the same fact: :func:`problems` turns a
    missing one into a state and a sentence, while `reports.faults` only
    needs to know it was wanted. Two answers to *was this asked for* is
    the drift a second copy always produces.
    """
    options = options or {}
    out = {name for name, spec in DAEMONS.items()
           if spec.get("always") or options.get(spec["option"])}
    if options.get("enable_assist_integration"):
        out.add("assist_worker_pool" if options.get("assist_fast_mode", True)
                else "assist_listener")
    return frozenset(out)


# The two assist implementations are one job (`_assist_daemon`), so they
# carry no entry in DAEMONS; their words for the Diagnostics list are here.
_ASSIST_WORDS = {"assist_listener": "the voice listener",
                 "assist_worker_pool": "the voice workers"}


def daemon_words(name: str) -> str:
    """A background process by what it does, for the Diagnostics list:
    "the usage tracker", never `usage_tracker`."""
    spec = DAEMONS.get(name) or {}
    return spec.get("what") or _ASSIST_WORDS.get(name) or name.replace("_", " ")


def not_used_reason(name: str, options: dict | None = None) -> str:
    """Why a daemon is correctly absent on this configuration, in the words
    the Diagnostics roll-call shows, or "" when it was asked for.

    The roll-call printed `assist_listener — not running` on every
    fast-mode install while every verdict said fine — two true statements
    that read as a contradiction, because the list did not say the classic
    listener is the implementation fast mode does not use. Same answer as
    :func:`expected_daemons`, worded for a person.
    """
    options = options or {}
    if name in expected_daemons(options):
        return ""
    if name in ("assist_listener", "assist_worker_pool"):
        if not options.get("enable_assist_integration"):
            return "not used (Assist is switched off)"
        return ("not used (fast mode)" if name == "assist_listener"
                else "not used (classic mode)")
    spec = DAEMONS.get(name) or {}
    if spec.get("option"):
        return f"not used ({spec['option']} is off)"
    return "not used here"


def _assist_daemon(diag: dict, options: dict) -> list[dict]:
    """The assist channel is one job with two implementations.

    Either the worker pool or the classic listener answers voice, and
    which one depends on `assist_fast_mode` — so asking after both by
    name would report the one that is correctly absent. What matters is
    that *something* is listening.
    """
    if not options.get("enable_assist_integration"):
        return []
    daemons = diag.get("daemons") or {}
    if not daemons:
        return []
    listener = (daemons.get("assist_listener") or {}).get("running")
    pool = daemons.get("assist_worker_pool") or {}
    if listener:
        return []
    if pool.get("running"):
        # A process in the table is not a pool answering. The heartbeat is
        # written from the pool's main loop, so one that has stopped moving
        # is a pool that has stopped claiming requests. No figure at all is
        # a mirror from before this existed — "I could not look", never a
        # fault.
        age = _num(pool.get("heartbeat_age_s"))
        if age is None or age <= POOL_HEARTBEAT_STALE_S:
            return []
        return [_problem(
            "failed", "voice has stopped answering",
            f"Its process is running but its heartbeat is {int(age // 60)} "
            "minutes old, so nothing is picking up what Assist asks. "
            "Restart the add-on; what it was stuck on is in the add-on log.",
            "assist_pool", RESTART)]
    return [_problem(
        "failed", "nothing is listening for voice",
        "Assist is switched on and neither the worker pool nor the classic "
        "listener is running. Restart the add-on; the reason it exited is "
        "in the add-on log.", "assist", RESTART)]


def _house_tools(diag: dict) -> list[dict]:
    """Places Claude Code runs without brAIn's Home Assistant tools
    (`house_tools.report`). One problem a cause, naming every place it
    reaches: one switch in the terminal takes them from three at once.
    `surfaces` is how "Assist healthy" tells voice's from the rest."""
    groups: dict[tuple, list[dict]] = {}
    for row in diag.get("house_tools") or []:
        if isinstance(row, dict) and row.get("state") in house_tools.NONE_THERE:
            said = str(row.get("error") or "").strip().rstrip(".")
            groups.setdefault((row["state"], said), []).append(row)
    found: list[dict] = []
    for (state, said), rows in groups.items():
        where = [house_tools.SAID.get(r.get("id"), "one place") for r in rows]
        where = (", ".join(where[:-1]) + " and " if where[1:] else "") + where[-1]
        if state == house_tools.OFF:
            what = f"brAIn's Home Assistant tools are switched off for {where}"
            fix = ("They were disabled with /mcp in the terminal. In brAIn, "
                   "open Settings › Diagnostics and select Switch on.")
            step = "Open Settings › Diagnostics and select Switch on"
        else:
            what = f"brAIn's Home Assistant tools are missing for {where}"
            fix = ("Claude answers there and can neither read nor change "
                   "anything in the house. Restart the add-on, which sets the "
                   "tools up again."
                   + (f" What Claude Code said: {said}." if said else ""))
            step = RESTART
        found.append({**_problem("failed", what, fix, f"house-tools:{state}",
                                 step),
                      "surfaces": [r.get("id") for r in rows]})
    return found


def _restart_owed(diag: dict) -> list[dict]:
    """Home Assistant is still running an older brAIn integration.

    run.sh deploys the new integration at every start and Core runs the one
    it loaded until it restarts, so until then the HA half — the sensors,
    the services, Assist's entity — is last release's. That is something a
    person has to do, and `sensor.brain_status` already says `needs_restart`
    about it: a health sensor reading `ok` beside it was two surfaces
    disagreeing about one install. `degraded`, not `failed`: everything
    still works, just not the version that was installed.
    """
    versions = diag.get("versions") if isinstance(diag.get("versions"), dict) else {}
    integ = versions.get("integration") if isinstance(
        versions.get("integration"), dict) else {}
    if not integ.get("restart_pending"):
        return []
    wanted = integ.get("required") or versions.get("addon")
    return [_problem(
        "degraded", "Home Assistant needs a restart to load brAIn's update",
        "Home Assistant is running older brAIn code than the version installed"
        + (f" (v{wanted})" if wanted else "") + ". Restart it from the card in "
        "brAIn's Needs you, or under Settings → System → Repairs.",
        "restart")]


def resting(diag: dict, now: float | None = None) -> str:
    """"brAIn is resting until 11:20 pm …" while the account's usage limit
    holds its runs, or "" when it does not.

    A usage limit is not a problem (`journal.FAILURE_OUTCOMES` leaves it
    out) and the verdict stays `ok` over it, but "everything brAIn runs is
    running" while nothing can run is not true either. The pause and its
    end are the panel's (`server.RATE_LIMIT_STATE`, the refusal's own
    "resets" time where it named one); the time comes pre-formatted
    because this module has no clock of its own."""
    now = time.time() if now is None else now
    held = ((diag.get("usage") or {}).get("rate_limit") or {}) \
        if isinstance(diag.get("usage"), dict) else {}
    if not isinstance(held, dict):
        return ""
    until = _num(held.get("until"))
    if not until or until <= now:
        return ""
    when = str(held.get("until_clock") or "").strip()
    return ((f"brAIn is resting until {when}" if when else "brAIn is resting")
            + ": Claude's usage limit is reached, and its runs resume by "
              "themselves")


def deferred(diag: dict) -> str:
    """The checks waiting for the next usage window, in a sentence, or ""
    (`usage_pressure.order`): not a fault, said so nobody wonders why a
    check went quiet while the account's usage was nearly spent."""
    usage = diag.get("usage") if isinstance(diag.get("usage"), dict) else {}
    names = [str(n) for n in usage.get("deferred_checks") or [] if n]
    if not names:
        return ""
    return ("Waiting for the next usage window: " + ", ".join(names[:6])
            + (f" and {len(names) - 6} more" if len(names) > 6 else "")
            + ". These checks have no confirmed finding yet, so they wait "
              "up to five hours while Claude's usage is nearly spent; safety "
              "checks never wait.")


def _quiet_reason(diag: dict, options: dict) -> str:
    """The sentence for a verdict with nothing wrong, and it has to be true.

    "Everything brAIn runs is running" is a claim about the roll-call, so it
    is said only when the roll-call was read. An empty one is /proc
    unreadable — nobody is accused, and nobody is vouched for either.
    """
    if not (diag.get("daemons") or {}):
        return ("nothing wrong found, but brAIn could not see which of its "
                "processes are running")
    return "everything brAIn runs is running"


def problems(diag: dict, options: dict | None = None,
             now: float | None = None) -> list[dict]:
    """Everything wrong, worst first. Empty is a healthy add-on."""
    now = time.time() if now is None else now
    options = options or diag.get("options") or {}
    found: list[dict] = []

    auth = diag.get("auth") or {}
    if auth.get("state") == "unreachable":
        # The check never got an answer: the network or Claude, not the
        # sign-in. Telling somebody to sign in again here sends them to
        # redo something that works.
        found.append(_problem(
            "degraded", "brAIn could not reach Claude",
            "The last sign-in check got no answer, which is the network or "
            "Claude being slow, not the sign-in. brAIn checks again by "
            "itself within a few minutes." + (
                f" ({auth['error']})" if auth.get("error") else ""),
            "auth"))
    elif auth.get("state") not in (None, "ok", "checking"):
        found.append(_problem(
            "failed", "Claude is not signed in",
            "Nothing that needs a Claude turn can run — insights, the chat, "
            "voice and the consolidator all stop. Open Settings and sign in "
            "again." + (f" ({auth['error']})" if auth.get("error") else ""),
            "auth"))

    daemons = diag.get("daemons") or {}
    if daemons:
        for name, spec in DAEMONS.items():
            if not spec.get("always") and not options.get(spec["option"]):
                continue
            if (daemons.get(name) or {}).get("running"):
                continue
            found.append(_problem(spec["severity"], spec["what"] + " is not running",
                                  spec["fix"], f"daemon:{name}", RESTART))
    found.extend(_assist_daemon(diag, options))
    found.extend(_loop_problems(diag))
    found.extend(_resident_problems(diag, now))
    found.extend(_restart_owed(diag))
    found.extend(_house_tools(diag))
    found.extend(_learning_problems(diag, now))
    found.extend(_late_jobs(diag))
    found.extend(_minecraft_problems(diag))

    consol = (daemons.get("memory_consolidator") or {})
    age = consol.get("last_pass_hours_ago")
    # A missing marker is a fresh install, not a stale one — reported by
    # the field's absence rather than by a made-up number. And with
    # `learning` off nothing is meant to be filing, so the age of the last
    # pass is the age of a decision rather than of a fault.
    if (options.get("learning") and isinstance(age, (int, float))
            and age > CONSOLIDATION_STALE_H):
        found.append(_problem(
            "degraded", "nothing has been filed into memory recently",
            f"The last consolidation pass landed {int(age)} hours ago. The "
            "consolidator is running, so it is finding nothing to file or "
            "failing every pass — the add-on log says which.",
            "consolidation"))

    # A hold queue is meant to empty every morning. One that has not is a
    # flush loop that died holding somebody's findings, and the whole point
    # of holding rather than dropping was that nothing is lost — so a hold
    # that never ends is the one failure that makes the feature a lie.
    notify = diag.get("notify") or {}
    since = notify.get("held_since") or 0
    if notify.get("held") and since:
        waited = (now - since) / 3600.0
        if waited > HELD_TOO_LONG_H:
            found.append(_problem(
                "degraded",
                f"{notify['held']} finding(s) have been held for "
                f"{int(waited)} hours",
                "Quiet hours hold notifications until morning and then send "
                "them. These have been waiting far longer than that, so the "
                "flush is not running — the findings are safe on the tab, "
                "but nothing is reaching your phone. Restart the add-on.",
                "notify-hold"))

    last = diag.get("checks") or {}
    if last.get("error"):
        found.append(_problem(
            "degraded", "the last house checks failed",
            f"{last['error']} Needs you still shows what the "
            "last good pass found. brAIn tries again on its own at the next "
            "pass, or when you select Recheck in Needs you.",
            "checks"))
    interval = _num(options.get("checks_interval_hours"))
    finished = _num(last.get("finished_at"))
    if interval and finished:
        overdue_h = (now - finished) / 3600.0
        if overdue_h > interval * CHECKS_OVERDUE_FACTOR:
            found.append(_problem(
                "degraded", "the house checks have stopped",
                f"The last pass was {int(overdue_h)} hours ago on a "
                f"{interval:g}-hour interval. Nothing is watching for a flat "
                "battery or a dead automation. Restart the add-on.",
                "checks_overdue", RESTART))

    journal = diag.get("journal") or {}
    runs = _num(journal.get("runs")) or 0
    # Claude runs over Claude runs when the payload carries both: the
    # sentence says "runs", the status strip and ⚙ count `claude_runs`,
    # and a rate whose numerator and denominator are two different sets
    # is how a brief came to say 677 of 721 beside a Diagnostics count of
    # 224 ok.
    if (isinstance(journal.get("claude_runs"), (int, float))
            and isinstance(journal.get("claude_failed"), (int, float))):
        journal = {**journal, "runs": journal["claude_runs"],
                   "failed": journal["claude_failed"],
                   "failed_by_outcome":
                       journal.get("claude_failed_by_outcome") or {}}
        runs = _num(journal.get("runs")) or 0
    # `failed` is `journal.is_failure`'s count: a `fallback` still produced
    # a card and a `rate_limited` run is the account saying wait, and
    # counting either as a failure is how one evening's session limit read
    # as "most Claude runs are failing" for a whole day. A payload from
    # before the count existed keeps the old arithmetic.
    if isinstance(journal.get("failed"), (int, float)):
        failures = journal["failed"]
        failed_by = journal.get("failed_by_outcome") or {}
    else:
        failed_by = {o: n for o, n in (journal.get("by_outcome") or {}).items()
                     if o != "ok"}
        failures = sum(failed_by.values())
    if runs >= MIN_RUNS_FOR_RATE and failures / runs >= FAILURE_RATE_DEGRADED:
        worst = max(failed_by, key=lambda o: failed_by[o], default="error")
        found.append(_problem(
            "degraded", "most Claude runs are failing",
            f"{failures} of {int(runs)} runs in the last day did not "
            f"succeed, most often '{worst.replace('_', ' ')}'. Settings › "
            "Diagnostics lists the last few with their reasons.",
            "runs"))

    found.extend(_auth_runs(diag, auth))
    found.extend(_task_runs(diag, options, now))

    usage = diag.get("usage") or {}
    # Not every missing figure is a fault. `usage_store.NEEDS_NOTHING` is
    # the set whose remedy is to do nothing — a credential between
    # refreshes, an API key that has no window to report, the endpoint's
    # own rate limit — and a verdict that fires on those is a health
    # sensor people stop reading. The pill still says the number is an
    # estimate and why; that is a different question from this one.
    limits = usage.get("limits") or {}
    if limits and not limits.get("needs_nothing"):
        found.append(_problem(
            "degraded", "usage figures are not being reported",
            "The pill is showing brAIn's own local estimate rather than "
            "your account's real usage. Press the pill for what the tracker "
            "last said and when it tries again.",
            "usage"))

    return _ranked(found)


def _ranked(found: list[dict]) -> list[dict]:
    """Worst first, and the checks said once: a loop that is stuck is why
    its last pass is overdue, not a second problem."""
    if any(p.get("id") == "loop:checks" for p in found):
        found = [p for p in found if p.get("id") != "checks_overdue"]
    return sorted(found, key=lambda p: -STATES.index(p["state"]))


def refreshed(last: dict | None, loops: dict, integration: dict) -> dict | None:
    """The last verdict with the two things memory can answer read again:
    which loops go round, and whether a restart is owed.

    The whole verdict is worked out once an hour and after a checks pass, by
    loops that can themselves stop, so a verdict taken as it was written said
    all was well over a part that had stopped since, and asked for a restart
    that had already happened. None before there is a verdict, unless a loop
    has stopped already: nothing known yet is not nothing wrong."""
    live = _loop_problems({"loops": loops})
    if last is None and not live:
        return None
    kept = [p for p in (last or {}).get("problems") or []
            if not str(p.get("id") or "").startswith("loop:")
            and p.get("id") != "restart"]
    found = _ranked(kept + live + _restart_owed(
        {"versions": {"integration": integration}}))
    return {**(last or {}), "problems": found,
            "state": found[0]["state"] if found else "ok",
            "reason": found[0]["what"] if found else "",
            "fix": found[0]["fix"] if found else ""}


def _auth_runs(diag: dict, auth: dict) -> list[dict]:
    """A runner whose credential keeps being refused while the sign-in
    check says ok.

    The check asks one question — does the panel's credential work — and
    a face that authenticates some other way can be refused all day under
    it: the memory extractor did, run after run, while the chat, the cards
    and voice all worked and the verdict said ok. Counted per source,
    because three different faces each refused once is three blips and
    one face refused three times is a fault; and only while that face's
    newest run was refused too, because once a run of it works the
    remedy has already happened. A payload from before the newest-outcome
    map keeps the count alone. Stands down when the sign-in check has
    itself failed: that is the sentence, and a second about the same
    credential is noise.
    """
    if auth.get("state") not in (None, "ok", "checking"):
        return []
    journal = diag.get("journal") or {}
    by_source = journal.get("by_source") or {}
    last = journal.get("last_by_source")
    failing = []
    for source, outcomes in sorted(by_source.items()):
        if not isinstance(outcomes, dict):
            continue
        refused = _num(outcomes.get("auth")) or 0
        if refused < AUTH_RUNS_DEGRADED:
            continue
        if isinstance(last, dict) and last.get(source) != "auth":
            continue
        failing.append((source, int(refused)))
    if not failing:
        return []
    names = ", ".join(f"{src} ({n} runs)" for src, n in failing)
    return [_problem(
        "degraded", "Claude refused the sign-in for " + names,
        "These runs keep being told the sign-in has expired while the rest "
        "of brAIn works. Open Settings (Account) and press Sign in again; if it keeps "
        "happening, the failing runs are listed under Diagnostics.",
        "auth_runs")]


def _task_runs(diag: dict, options: dict, now: float) -> list[dict]:
    """Tasks that keep failing while the listener that takes them runs
    (`journal._failed_in_a_row` says what counts). Only one that works ends
    it, so what a person has since switched off is left out: nothing of it
    will run again to end it."""
    rows = (diag.get("journal") or {}).get("failed_in_a_row") or {}
    off = {"morph"} if (diag.get("morph") or {}).get("on") is False else set()
    if options.get("enable_automation_integration") is False:
        off = set(TASK_SOURCES)
    found = []
    for source, words in TASK_SOURCES.items():
        if source in off:
            continue
        row = rows.get(source) or {}
        n = int(_num(row.get("n")) or 0)
        if n < TASKS_FAILED_DEGRADED:
            continue
        found.append(_problem(
            "degraded", f"the last {n} {words} all failed",
            f"The newest was at {numfmt.moment(row.get('last'), now=now)}. "
            "Settings › Diagnostics lists those from the last day with their "
            "reasons, and the add-on log may go back further. This goes away "
            "by itself when the next one works.", f"task_runs:{source}"))
    return found


def verdict(diag: dict, options: dict | None = None,
            now: float | None = None) -> dict:
    """The whole answer: a state, the sentence for the worst thing, and
    everything else underneath.

    ``ok`` really means ok. A verdict that hedges — "mostly fine" — is one
    nobody reads twice, and this is the entity somebody puts on a
    dashboard precisely so they can stop checking.
    """
    found = problems(diag, options, now)
    state = found[0]["state"] if found else "ok"
    rest = resting(diag, now)
    return {
        "state": state,
        "reason": found[0]["what"] if found else rest or _quiet_reason(
            diag, options or diag.get("options") or {}),
        "fix": found[0]["fix"] if found else "",
        "problems": found,
        "resting": rest,
        "deferred": deferred(diag),
        "checked_at": int(time.time() if now is None else now),
        # How long this answer is good for, published rather than agreed:
        # the integration reads it out of a file and has to know when to
        # stop believing it, and a second copy of the number on that side
        # is a second copy that drifts.
        "stale_after_h": MIRROR_STALE_H,
    }


def from_mirror(diag: dict | None, mirror_age_h: float | None,
                now: float | None = None) -> dict:
    """The verdict a reader OUTSIDE the panel gets, mirror age included.

    The integration reads a file the panel writes, so it has one question
    the panel does not: is this still true? A stale mirror is not a
    healthy add-on with old numbers — it is a panel that has stopped
    writing, and reporting the last good verdict would be a reading
    nothing can correct. Same failure the usage sensors had.
    """
    if not diag:
        return {"state": "failed",
                "reason": "brAIn has not published its state",
                "fix": "The add-on may be starting, stopped, or unable to "
                       "write to /config/.brain. Check that it is running.",
                "problems": [], "checked_at": int(time.time() if now is None else now)}
    out = verdict(diag, None, now)
    if mirror_age_h is not None and mirror_age_h > MIRROR_STALE_H:
        stale = _problem(
            "failed", "brAIn has stopped publishing its state",
            f"The last update was {mirror_age_h:.1f} hours ago. The panel "
            "writes this after every checks pass and hourly in between, so "
            "it is not running. Check the add-on is started.", "mirror")
        out["problems"] = [stale] + out["problems"]
        out["state"] = "failed"
        out["reason"] = stale["what"]
        out["fix"] = stale["fix"]
    return out


def _num(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
