"""When a card is due: what it is a function of, rate limits, the scheduler, options sync."""
from __future__ import annotations

import asyncio
import json
import logging
import time

import addon_options
import baselines
import browser_reaper
import data_upkeep
import engine
import facts_store
import features
import feedback_store
import findings_store
import ideas
import instructions
import journal
import model_plan
import ownership
import permission_mode
import reports
import settings_store
import shell_link
import todo_store
import triage
import usage_pressure
import usage_store
from categories import document_lines, stores_for

import areas.card_ideas as card_ideas_area
import areas.card_runs as card_runs_area
import areas.cards as cards_area
import areas.diagnostics as diagnostics_area
import areas.jobs as jobs_area
import areas.kept_replies as kept_replies_area
import areas.notify_learn as notify_learn_area
import areas.resident_cases as resident_cases_area
import areas.resident_look as resident_look_area
import areas.settings_api as settings_api_area
import areas.status as status_area
from areas.options import (
    SHARED_MEMORY_FILE, eff_refresh_hours, insights_enabled,
)
from areas.common import _NAMES, _beat, _clock_at, _house_clock
from areas.jobs import _job_active, _set_job

log = logging.getLogger("brain")


def _journal_report_listener(row: dict) -> None:
    """Every failed run of any kind files a problem report — hooked on the
    journal rather than at each caller, so a new run path is covered by
    having recorded itself."""
    if isinstance(row, dict) and row.get("outcome") in reports.FAILURE_OUTCOMES:
        diagnostics_area._report_async(reports.file_run_failure, row)


def _parse_generated_at(generated_at: str) -> float | None:
    try:
        return time.mktime(time.strptime(generated_at[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, OverflowError):
        return None


def _made_at(stamp) -> float | None:
    """A card's `generated_at` as the moment it was. The stamp is the
    house's own clock with no zone on it, which a browser reads as the
    clock of whoever is looking: a phone away from home read a report from
    this morning as "just now" or "9 h ago"."""
    return _parse_generated_at(str(stamp or ""))


def _schedule_due(times: list[str], generated_at: str, now: float) -> bool:
    """Fixed daily run times ("HH:MM", local): due when the most recent
    scheduled instant has passed and the stored insight predates it."""
    lt = time.localtime(now)
    passed: list[float] = []
    for t in times:
        try:
            hh, mm = t.split(":")
            hh, mm = int(hh), int(mm)
        except ValueError:
            continue
        # today's and yesterday's occurrence; mktime normalizes day-1
        for day_off in (0, -1):
            stamp = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + day_off,
                                 hh, mm, 0, 0, 0, -1))
            if stamp <= now:
                passed.append(stamp)
    if not passed:
        return False
    last_scheduled = max(passed)
    gen = _parse_generated_at(generated_at) if generated_at else None
    return gen is None or gen < last_scheduled


# Why the scheduler is not scheduling, when it is not. Every gate already
# has a control surface (the auth chip, the paused chip, the pill's budget
# dot) — this is the READBACK, so "why did my cards stop updating" is a
# field in /api/status instead of one log line printed once. `checked_at`
# doubles as proof the loop itself is alive.
AUTO_STATE: dict = {"gate": None, "detail": "", "checked_at": 0.0}


def _set_gate(gate: str | None, detail: str = "") -> None:
    AUTO_STATE.update(gate=gate, detail=detail, checked_at=time.time())


def _next_due(eff: dict, generated_at: str, now: float) -> float | None:
    """When auto-refresh will next regenerate this category, epoch seconds.

    None means never (disabled, or interval 0 = manual only); a value at or
    before `now` means it is due and will queue on the next tick — the two
    read differently on a card and must not be conflated. Mirrors
    _refresh_due exactly: this is the same arithmetic asked "when" instead
    of "now?", and any drift between them makes the foot lie about the
    scheduler.
    """
    if not eff.get("enabled", True):
        return None
    # Two things that are not a clock. `never` means nothing is
    # scheduled; a HOLD means the floor has passed and the scheduler is
    # waiting for something the card reads to move, which has no date —
    # so the honest answer is "not on a clock", with the hold's own
    # sentence beside it in the payload rather than a time that will
    # keep arriving and keep not happening.
    if eff_refresh_mode() == "never" or REFRESH_HOLDS.get(eff.get("id")):
        return None
    # A failing card's next run is its backoff's end at the earliest —
    # the same question `_refresh_due` asks first, asked "when".
    backoff = _card_backoff_until(str(eff.get("id") or ""))
    if backoff > now:
        due = _next_due({**eff, "id": ""}, generated_at, backoff)
        return None if due is None else max(due, backoff)
    schedule = eff.get("schedule")
    if isinstance(schedule, list) and schedule:
        if _schedule_due(schedule, generated_at, now):
            return now
        lt = time.localtime(now)
        future: list[float] = []
        for t in schedule:
            try:
                hh, mm = t.split(":")
                hh, mm = int(hh), int(mm)
            except ValueError:
                continue
            for day_off in (0, 1):
                stamp = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + day_off,
                                     hh, mm, 0, 0, 0, -1))
                if stamp > now:
                    future.append(stamp)
        return min(future) if future else None
    hours = eff.get("refresh_hours")
    if hours is None:
        hours = eff_refresh_hours()
    if hours <= 0:
        return None
    gen = _parse_generated_at(generated_at) if generated_at else None
    if gen is None:
        return now
    return max(now, gen + hours * 3600)


# ---------------------------------------------------------------------------
# What a card is a function of, and whether any of it has moved
# ---------------------------------------------------------------------------
# A card used to regenerate because a clock said so, which on a quiet
# house means a full-price Claude run producing the same card it produced
# yesterday — and a dashboard that changes on a timer rather than because
# something happened is one people stop reading, since nothing on it is
# ever news.
#
# So the interval is the FLOOR and the second condition is that something
# the card reads has actually changed since the stored run. Five inputs,
# hashed separately so the answer can say WHICH one moved — a card whose
# foot says "3 more findings on the list" is telling you why it is there,
# where "inputs changed" is a mechanism talking about itself.
#
# `findings` is the whole prompt block rather than a per-domain slice:
# there is no per-domain view of a finding, and inventing one here would
# be a second answer to "what is this finding about" living beside
# `findings_store`'s own. The cost is that a new finding anywhere lets
# every card past the floor, which is the conservative direction.
CARD_INPUT_PARTS = ("findings", "memory", "stores", "feedback", "focus")


def _sha1(text: str) -> str:
    import hashlib  # noqa: PLC0415 — one caller, and not on the hot path

    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16]


def _memory_stamp(domains=()) -> str:
    """What this card would be TOLD about the house — as a digest.

    It used to be memory.md's mtime and size, and the consolidator rewrites
    the document on every pass that had anything queued — including the
    card's OWN learned facts — so the stamp moved daily whatever the
    document now said, and the gate was a 24-hour timer with extra steps.
    So: the facts store's retrieval for this card's domains (the set of
    facts, by id — `facts_store.retrieval_fingerprint`), and where the
    store has nothing to retrieve, the document's content, which is what
    the run is handed instead. A digest either way; nothing of the house
    leaves this function.
    """
    try:
        facts = facts_store.retrieval_fingerprint(domains=domains)
    except Exception:  # noqa: BLE001 — the document is the floor
        facts = ""
    if facts:
        return "facts:" + facts
    try:
        text = SHARED_MEMORY_FILE.read_text(encoding="utf-8",
                                            errors="replace")
    except OSError:
        # A missing document is a state, and a stable one: "none" is not
        # the same string as any real stamp, so writing the first fact
        # counts as a change.
        return "none"
    return "doc:" + _sha1("\n".join(document_lines(text)))


def _store_stamp(cat_id: str, snapshot: dict | None) -> str:
    """What this card's measurements SAY, never when they were last built.

    It hashed each store's `updated_at`, which is a build stamp: baselines,
    closures, appliances and thermal are rebuilt every night and rhythm is
    re-stamped on every checks pass, so a card past its floor had always
    "moved" — on a rebuild that changed nothing. Now a ready store is its
    state and the sentence the prompt's house block reads
    (`house_block`), and any other store is its state alone, because the
    prompt reads nothing else of it.
    """
    wanted = stores_for(cat_id)
    stores = (snapshot or {}).get("stores") or {}
    rows = {}
    for name, entry in sorted(stores.items()):
        if not isinstance(entry, dict) or (wanted is not None
                                           and name not in wanted):
            continue
        state = entry.get("state")
        rows[name] = ([state, " ".join(str(entry.get("summary") or "").split())]
                      if state == "ready" else [state])
    return json.dumps(rows, sort_keys=True)


def _card_inputs(cat_id: str, eff: dict, findings_text: str,
                 snapshot: dict | None, now: float | None = None) -> dict:
    """Everything the next run of this card would read, as a fingerprint.

    `findings_text` and `snapshot` are passed in rather than fetched,
    because the scheduler asks this of every category on one tick and
    both are whole-house reads: computing them per card would be the
    same answer fetched nine times.
    """
    feedback = [] if cat_id.startswith("custom-") else [
        f["text"] for f in feedback_store.list_feedback(cat_id)]
    parts = {
        "findings": _sha1(findings_text or ""),
        "memory": _memory_stamp(eff.get("domains") or ()),
        "stores": _sha1(_store_stamp(cat_id, snapshot)),
        "feedback": _sha1("\n".join(feedback)),
        "focus": _sha1(str(eff.get("focus") or "")),
    }
    return {
        "parts": parts,
        "hash": _sha1(json.dumps(parts, sort_keys=True)),
        # One number the sentence can be built from. Not part of the
        # hash — it is derived from the same text the `findings` part
        # already covers, and counting it twice would let a re-worded
        # finding read as a new one. The live rows another producer filed,
        # for the `findings` part's own reason.
        "open_findings": len([
            f for f in findings_store.list_all("live")
            if f.get("source") != cat_id]),
        "at": int(time.time() if now is None else now),
    }


def _inputs_change(stored: dict | None, current: dict) -> dict:
    """Has anything moved, and what would you tell somebody it was.

    A card with no stored fingerprint has moved by definition: it was
    made before this existed, or it has never been made, and both mean
    the next run is the first that can be compared against anything.
    """
    if not isinstance(stored, dict) or not stored.get("parts"):
        return {"moved": True, "why": "first refresh",
                "fingerprint": current}
    was, now_parts = stored["parts"], current["parts"]
    if was == now_parts:
        return {"moved": False, "why": "nothing it reads has changed",
                "fingerprint": current}
    changed = [p for p in CARD_INPUT_PARTS if was.get(p) != now_parts.get(p)]
    # One short phrase for a card's foot. It used to be a clause per part
    # joined with semicolons ("the findings list changed; memory was
    # updated; a measurement was rebuilt"), which is the pipeline talking.
    nouns = []
    lead = ""
    if "findings" in changed:
        delta = int(current.get("open_findings") or 0) - \
            int(stored.get("open_findings") or 0)
        if delta > 0:
            lead = f"{delta} new finding{'' if delta == 1 else 's'}"
        else:
            nouns.append("findings")
    nouns += [word for part, word in (
        ("memory", "memory"), ("stores", "measurements"),
        ("feedback", "your feedback"), ("focus", "its focus"))
        if part in changed]
    said = ""
    if nouns:
        said = (nouns[0] if len(nouns) == 1
                else ", ".join(nouns[:-1]) + " and " + nouns[-1]) + " changed"
    why = "; ".join(p for p in (lead, said) if p) or "something it reads changed"
    return {"moved": True, "why": why, "fingerprint": current}


# A card whose last scheduled run FAILED, per category id: how many times
# in a row, when, and how. A failing card used to be due again on the very
# next tick — no stamp, no backoff — so a card that fails fast failed every
# minute and one that fails slowly (an eight-minute search timeout, then
# the snapshot fallback) held the generation queue sixteen minutes in every
# seventeen, both spending each session window's budget until every other
# automatic run, the Resident included, paused behind it. So a scheduled
# run backs off exponentially from its last failure; a press is never held
# by this (`_refresh_due` is the scheduler's question, not the button's),
# and the first success clears it. In memory on purpose: a restart is a
# person acting, and the thing they most often did first is fix the cause.
CARD_FAILURES: dict[str, dict] = {}
CARD_BACKOFF_BASE_S = 15 * 60
CARD_BACKOFF_MAX_S = 12 * 3600


def _card_backoff_until(card_id: str) -> float:
    """When a failing card may next be run by the scheduler, or 0.0."""
    row = CARD_FAILURES.get(card_id)
    if not row:
        return 0.0
    count = max(1, int(row.get("count") or 1))
    wait = min(CARD_BACKOFF_BASE_S * 2 ** (count - 1), CARD_BACKOFF_MAX_S)
    return float(row.get("at") or 0) + wait


def _note_card_failure(card_id: str, error: str, now: float | None = None) -> None:
    now = time.time() if now is None else now
    row = CARD_FAILURES.get(card_id) or {"count": 0}
    CARD_FAILURES[card_id] = {
        "count": int(row.get("count") or 0) + 1, "at": now,
        "outcome": journal.classify({"ok": False, "error": error}),
        "error": journal.scrub(error)[:200]}


# The account said "not now". Every scheduled card run waits this out
# rather than asking again on the next tick: a usage limit is a window that
# resets, and a card queued into it spends nothing and answers nothing —
# but it does write a failure, ask again a minute later, and keep the
# window from ever looking quiet. It escalates 30 min, 1 h, 2 h, 4 h across
# a streak, and the first Claude run of any kind that succeeds ends it,
# because that is the account answering again. Fed by the journal (every
# run records itself there), so the chat or voice meeting the limit holds
# the cards too.
#
# Two things it had wrong, and together they let the cards past it all day
# (168 refused card runs against 17 that worked, on a house whose Opus
# window was spent while its Haiku looks went on succeeding):
#
# **A success ends the pause only on the TIER that was refused.** A plan's
# limits are per model as well as per account — the weekly Opus allowance
# runs out while Haiku and Sonnet go on answering — and the Resident's
# first look is a Haiku run every ten minutes. "Any run that works ends
# it" let every one of those looks reopen the gate for the Opus cards,
# which then queued, were refused, paused thirty minutes, and were let
# through again by the next look. A success on another tier says nothing
# about this window; one whose tier cannot be read on either side still
# ends it, the direction in which being wrong costs a run, not a day.
#
# **The pause runs to the account's own reset when the tracker knows it.**
# A window at 100% does not reopen in thirty minutes because the ladder
# says so; asking into it is exactly the refused run this exists to stop.
RATE_LIMIT_STATE: dict = {"until": 0.0, "streak": 0, "detail": "", "tier": ""}
RATE_LIMIT_PAUSE_S = 30 * 60
RATE_LIMIT_MAX_S = 4 * 3600


def _account_reset_after(now: float) -> float:
    """When the account's own spent window reopens, or 0.0 when nothing
    says one is spent. Read off the usage tracker's figures; never raises."""
    try:
        state = usage_store.budget_state(settings_store.load(), now=now)
    except Exception:  # noqa: BLE001 — no figure is no extension
        return 0.0
    if state.get("source") != "account":
        return 0.0
    out = 0.0
    if float(state.get("used_percent") or 0) >= 100:
        out = max(out, float(state.get("resets_at") or 0))
    if float(state.get("week_percent") or 0) >= 100:
        out = max(out, float(state.get("week_resets_at") or 0))
    return out if out > now else 0.0


def _journal_rate_listener(row: dict) -> None:
    # Only rows a model actually ran for: `_generate` writes a second,
    # summary row about the same failure, and counting both would make
    # every limit a streak of two.
    if not isinstance(row, dict) or not journal.is_claude_run(row):
        return
    tier = model_plan.tier_of(str(row.get("model") or "")) or ""
    # `outcome_of`, not the stored word: a row a caller wrote as `error`
    # whose text is the account's limit is counted as one everywhere else.
    if journal.outcome_of(row) == "rate_limited":
        streak = int(RATE_LIMIT_STATE.get("streak") or 0) + 1
        ts = float(row.get("ts") or time.time())
        # The refusal's own "resets 11:20pm" is the answer when it says
        # one: the pause runs to it and no further, so runs resume when
        # the account does rather than on the ladder's next rung. The
        # ladder is for a refusal that names no time.
        try:
            house_tz = baselines.house_timezone()[0]
        except Exception:  # noqa: BLE001 — the process's zone, then
            house_tz = None
        said = journal.limit_resets_at(str(row.get("error") or ""), now=ts,
                                       house_tz=house_tz)
        wait = min(RATE_LIMIT_PAUSE_S * 2 ** (streak - 1), RATE_LIMIT_MAX_S)
        until = max(said or ts + wait, _account_reset_after(ts))
        RATE_LIMIT_STATE.update(
            streak=streak, until=until, tier=tier,
            detail=str(row.get("error") or "")[:160])
        _publish_rate_pause()
    elif row.get("ok"):
        refused = str(RATE_LIMIT_STATE.get("tier") or "")
        if refused and tier and tier != refused:
            return
        was = float(RATE_LIMIT_STATE.get("until") or 0)
        RATE_LIMIT_STATE.update(streak=0, until=0.0, detail="", tier="")
        if was:
            _publish_rate_pause()


def _note_pause() -> None:
    """What holds automatic work now, onto the record `get_health` and
    diagnostics read (`usage_pressure.note_pause`): the account's usage
    limit first, as in `_spend_hold`, then the owner's budget. Never
    raises."""
    try:
        why, until = "", _rate_limit_health()["until"] or 0
        if until:
            why = usage_pressure.BY_LIMIT
        else:
            state = usage_store.budget_state(settings_store.load())
            if state["blocked"]:
                # With "No limit" only the account's own figure blocks.
                why = (usage_pressure.BY_LIMIT if state["no_limit"]
                       else usage_pressure.BY_BUDGET)
                until = state["resets_at"] or 0
        usage_pressure.note_pause(why, until)
    except Exception as exc:  # noqa: BLE001 — a record never stops the work
        log.debug("could not note the usage pause: %s", exc)


def _publish_rate_pause() -> None:
    """The pause, where a run started outside this process can read it
    (`usage_store.PAUSE_FILE`): the automation listener holds every task
    nobody is waiting on to it. Never raises."""
    until = float(RATE_LIMIT_STATE.get("until") or 0)
    try:
        said = _house_clock(until) if until else ""
    except Exception:  # noqa: BLE001 — the time unformatted, not no pause
        said = ""
    usage_store.write_pause(until, said)
    _note_pause()


def _journal_limit_listener(row: dict) -> None:
    """Every Claude run onto its house day, and a refused one with what did
    not run, for the weekly report's line about the usage limit
    (`usage_pressure`). Never raises."""
    if not isinstance(row, dict) or not journal.is_claude_run(row):
        return
    try:
        refused = journal.outcome_of(row) == "rate_limited"
        missed = _run_words(str(row.get("source") or "")) if refused else ""
        tz, _name = baselines.house_timezone()
        usage_pressure.note_run(float(row.get("ts") or time.time()),
                                refused, missed, tz=tz)
    except Exception as exc:  # noqa: BLE001 — a tally never fails a run
        log.debug("could not count the run: %s", exc)


def _run_words(source: str) -> str:
    """A run's source as a person knows it: a card by its title, anything
    else by the name the usage breakdown spends it under."""
    try:
        cat = cards_area.resolve_category(source)
    except Exception:  # noqa: BLE001
        cat = None
    if isinstance(cat, dict) and cat.get("title"):
        return f"the {cat['title']} card"
    label = usage_store.SPEND_GROUPS.get(usage_store.spend_group(source), "")
    return label.lower() if label else ""


def _restore_rate_pause() -> None:
    """A pause the previous process published, back after a restart. It was
    in memory only, so a restart inside a refused window opened the gate
    and the next unattended run met the refusal again."""
    held = usage_store.pause_state()
    if held and not float(RATE_LIMIT_STATE.get("until") or 0):
        RATE_LIMIT_STATE.update(until=held["until"], streak=1)


def _rate_limited_now(now: float | None = None) -> float:
    """When the usage-limit pause ends, or 0.0 when there is none."""
    until = float(RATE_LIMIT_STATE.get("until") or 0)
    now = time.time() if now is None else now
    return until if until > now else 0.0


def _rate_limit_health(now: float | None = None) -> dict:
    """The usage limit as health and diagnostics say it (#2237): when
    brAIn's runs resume and why. The pause this process holds, else the
    account's own spent window off the usage figures the usage sensors
    show (`_account_reset_after`): a limit met by runs started outside this
    process (an automation's task) left the pause unset, and health read
    ``until: null`` while every one of those runs was refused."""
    now = time.time() if now is None else now
    held = _rate_limited_now(now)
    source = "refused" if held else ""
    if not held:
        held = _account_reset_after(now)
        source = "account" if held else ""
    return {
        "until": int(held) or None,
        # The same time the status line says, for the health verdict's
        # "resting until" line (`health` has no clock).
        "until_clock": _house_clock(held) if held else "",
        # What says so: a refused run ("refused") or the account's own
        # usage figure at its limit ("account"); "" when nothing holds.
        "source": source,
        "streak": int(RATE_LIMIT_STATE.get("streak") or 0),
        "detail": journal.scrub(RATE_LIMIT_STATE.get("detail") or ""),
    }


def _usage_for_panel(settings: dict) -> dict:
    """`budget_state` plus when the rate-limit pause lifts, for the panel.

    The pause lives in this process and the budget in `usage_store`, and
    the usage popover and ⚙ have to say both: with "No limit" chosen the
    pause is the only thing that stops automatic work, so a screen that
    could not say when it ends would leave brAIn looking stuck.
    """
    usage = usage_store.budget_state(settings)
    until = _rate_limited_now()
    usage["rate_limited_until"] = int(until) if until else None
    return usage


def _book_shell_usage(row: dict) -> None:
    """A shell run's tokens, into the ledger the budget estimate and the
    usage popover's breakdown read — the same `record_run` every panel run
    passes through, under the row's own time."""
    tokens = row.get("tokens")
    if isinstance(tokens, int) and tokens > 0:
        usage_store.record_run(tokens, str(row.get("source") or "shell"),
                               now=float(row.get("ts") or time.time()))


# What an in-process row meets on `journal.record`, less the nudge the
# command line already sent from the process that ran the model.
_SHELL_HANDLERS = (_book_shell_usage, _journal_report_listener,
                   _journal_rate_listener, _journal_limit_listener)


# Why the scheduler last held a card back, per category id. In memory
# and written by the tick, because computing a fingerprint for nine
# categories on every /api/status poll would be nine whole-house reads
# for an answer that changes when the house does. It is a READBACK of
# what the scheduler decided, which is exactly what "why did this card
# stop updating" is asking.
REFRESH_HOLDS: dict[str, dict] = {}


def eff_refresh_mode() -> str:
    mode = settings_store.load().get("refresh_mode")
    return mode if mode in settings_store.REFRESH_MODES else "changed"


def _refresh_due(eff: dict, generated_at: str, now: float,
                 change=None, mode: str | None = None) -> bool:
    """True when a category's stored insight should regenerate.

    Two conditions, and the first is a floor. A non-empty per-category
    schedule (fixed daily times) takes precedence; otherwise the age-based
    interval applies (per-category refresh_hours override, else global
    REFRESH_HOURS; 0 disables). A missing or unparseable timestamp counts
    as ancient, so first boot generates every enabled category.

    The second is `refresh_mode` (see settings_store.REFRESH_MODES): in
    the default `changed`, the floor having passed is not enough — one of
    the five things the card reads has to have moved too. `change` is
    that answer and may be a CALLABLE, evaluated only once the floor has
    passed: on most ticks no card has aged out, and computing a
    fingerprint for one that has not is a whole-house read for a question
    nobody asked.
    """
    if not eff.get("enabled", True):
        return False
    mode = mode or eff_refresh_mode()
    if mode == "never":
        return False
    # A card that failed last time waits out its backoff before the
    # scheduler tries it again (see CARD_FAILURES). Asked first, because
    # it is the cheapest question and the one that is about the run
    # rather than about the card.
    if now < _card_backoff_until(str(eff.get("id") or "")):
        return False
    schedule = eff.get("schedule")
    if isinstance(schedule, list) and schedule:
        if not _schedule_due(schedule, generated_at, now):
            return False
    else:
        hours = eff.get("refresh_hours")
        if hours is None:
            hours = eff_refresh_hours()
        if hours <= 0:
            return False
        gen = _parse_generated_at(generated_at) if generated_at else None
        if gen is not None and now - gen < hours * 3600:
            return False
    if mode == "always" or change is None:
        return True
    if callable(change):
        change = change()
    return bool((change or {}).get("moved"))


# The daily pass over brAIn's own folder, while one is running.
_DATA_UPKEEP: set = set()


async def _scheduler() -> None:
    """Per-category auto-refresh: each tick, queue any enabled category whose
    stored insight has outlived its effective refresh interval (or whose
    scheduled run time has passed). Respects the ⚙ master switch and the
    session token budget — manual generation is never gated here."""
    budget_logged = False
    started = time.time()
    while True:
        await asyncio.sleep(60)
        _beat("scheduler")
        # The status line and the counts, for the integration's sensors —
        # before every gate below, because "paused" and "signed out" are
        # exactly the answers the gates are about.
        await asyncio.to_thread(status_area.publish_status)
        # And the health verdict behind it, here as well as from the checks
        # loop, so the checks getting stuck cannot keep their own fault quiet.
        await diagnostics_area.publish_if_due(started)
        await asyncio.to_thread(_note_pause)
        kept_replies_area.tick()
        # Fold in what the CLI side found. This belongs on the tick rather
        # than on the Findings tab's own request: study sessions are the
        # other producer, and the badge that tells you to go look is served
        # by /api/status. Sweeping only on tab open made that circular — the
        # badge couldn't count a finding until you'd already visited.
        try:
            swept = await asyncio.to_thread(findings_store.sweep_inbox,
                                            triage.gate)
            if swept:
                log.info("swept %d finding(s) from study sessions", len(swept))
        except Exception as exc:  # never let this kill the loop
            log.debug("findings sweep failed: %s", exc)
        # And the memory inbox into the facts store — a READER of that
        # queue, never a second drain of it (the consolidator goes on
        # moving what it files). Every writer already goes through the
        # inbox, which is what makes one sweep cover voice, the chat, the
        # terminal, study, a correction and another add-on's line alike.
        await asyncio.to_thread(resident_look_area._ingest_facts)
        # The shell half's runs — study, the consolidator, the automation
        # listener, the memory extractor — wrote their journal rows from
        # their own processes, where none of the panel's listeners are.
        # They are booked here, through the same listeners, before any gate:
        # a failed consolidation is a report whatever the insights face says.
        try:
            await asyncio.to_thread(journal.book_shell_rows, _SHELL_HANDLERS)
        except Exception as exc:  # noqa: BLE001 — bookkeeping, never the tick
            log.debug("booking shell runs failed: %s", exc)
        # Home Assistant's UI editors save automations.yaml, scripts.yaml
        # and scenes.yaml as root, and the Supervisor makes a new add-on's
        # /addon_configs folder root's; hand them back to the claude user
        # about once a minute so the next edit never meets a permission
        # error. `maybe_sweep` gates itself and never raises.
        await asyncio.to_thread(ownership.maybe_sweep)
        await asyncio.to_thread(notify_learn_area._name_damaged_files)
        await asyncio.to_thread(resident_cases_area._keep_counts)
        # A headless browser a Claude session started (Playwright from a
        # Bash tool) and left behind when the session ended is reparented
        # to PID 1 and goes on spending CPU for ever (report #355). End an
        # orphaned one past its grace period; one whose parent is alive is
        # somebody's run. Gated, inside the add-on only, never raises.
        await asyncio.to_thread(browser_reaper.maybe_reap)
        # And once a day brAIn's own folder: leftovers removed, what is left
        # measured. Reading a large folder takes minutes on a slow card, so
        # the tick starts it and goes on. Gated, never raises.
        if not _DATA_UPKEEP:
            pass_ = asyncio.create_task(asyncio.to_thread(data_upkeep.maybe_run))
            _DATA_UPKEEP.add(pass_)
            pass_.add_done_callback(_DATA_UPKEEP.discard)
        # An instruction edited in the terminal (an override file under
        # /config/.brain/instructions) reaches the next run without a restart.
        try:
            await asyncio.to_thread(instructions.sync)
        except Exception as exc:  # noqa: BLE001 — a prompt that could not
            # be re-read is the one already in force.
            log.debug("instructions sync failed: %s", exc)
        # The to-do mirror lists what To Do shows — open and not snoozed —
        # and a snooze starts and lapses without the to-do store being
        # written, so the tick republishes it; it writes only when what it
        # would say moved.
        # And its own housekeeping first: a chore about a night that is
        # over is done, and two about one device are one (#1824).
        try:
            device_of = {eid: str(row.get("device"))
                         for eid, row in _NAMES.items()
                         if isinstance(row, dict) and row.get("device")}
            items_of = {str(e.get("key") or ""): e["items"]
                        for e in await asyncio.to_thread(findings_store.settled_listing)
                        if e.get("kind") == "accepted" and e.get("items")}
            await asyncio.to_thread(todo_store.upkeep, None, device_of, items_of)
        except Exception as exc:  # noqa: BLE001 — a tidy, never the tick
            log.debug("to-do upkeep failed: %s", exc)
        try:
            await asyncio.to_thread(todo_store.publish_state, True)
        except Exception as exc:  # noqa: BLE001 — a mirror, never the tick
            log.debug("could not republish the to-do mirror: %s", exc)
        # The memory extractions the Stop hook could not sign in (reports
        # #81): it cannot read the credential its CLI was handed, and the
        # panel holds the one every other run uses. Before the gates, as the
        # hook's own pass always was — a person typed it.
        await asyncio.to_thread(resident_look_area._drain_extract_requests)
        # The drain that used to live here is the Resident's first look
        # now (`_resident_loop`), which reads the same `awaiting_triage()`
        # queue on its own five-second tick — so a row a study session just
        # filed reaches a judgement in seconds rather than at the top of
        # the next minute, and the one run that judges it also judges the
        # state changes and the overrides beside it. The triage drain itself
        # is gone: nothing scheduled it once the Resident took its queue,
        # and a second judge kept only for its own tests is a second
        # vocabulary for one decision.
        # The face is off: nothing is queued, ever. Checked before the
        # auth gate on purpose — a switched-off face is the answer to "why
        # are my cards not updating" whatever the sign-in says.
        if not insights_enabled():
            _set_gate("insights_off")
            continue
        if not engine.get_auth():
            _set_gate("no_auth")
            continue
        settings = settings_store.load()
        if not settings["auto_enabled"]:
            _set_gate("paused")
            continue
        # Nothing is scheduled before onboarding: there are no cards, and
        # generating one would be the canned-defaults behaviour this
        # replaced.
        if not settings.get("onboarded"):
            _set_gate("not_onboarded")
            continue
        budget = usage_store.budget_state(settings)
        if budget["blocked"]:
            # With "No limit" chosen only the account's own 100% blocks.
            cap = 100 if budget.get("no_limit") else budget["budget_percent"]
            _set_gate("budget",
                      f"session usage {budget['used_percent']:.0f}% ≥ "
                      + ("Claude's own limit" if budget.get("no_limit")
                         else f"budget {cap}%"))
            if not budget_logged:
                log.info(
                    "auto-refresh paused: session usage %.0f%% ≥ budget %d%% (%s)",
                    budget["used_percent"], cap, budget["source"])
                budget_logged = True
            continue
        budget_logged = False
        if time.time() < float(RATE_LIMIT_STATE.get("until") or 0):
            _set_gate("rate_limited",
                      "the account's usage limit said wait; cards resume at "
                      + _clock_at(RATE_LIMIT_STATE["until"]))
            continue
        _set_gate(None)
        # The weekly top-up, past every gate above on purpose: proposing
        # cards for a house whose insights are switched off, whose
        # account is not connected or whose budget is spent is the rule
        # this loop already keeps for every other scheduled run. The
        # press skips the budget and this does not — "automatic
        # insights pause; asking by hand always runs" is one promise with
        # two halves, and `h_ideas_run` is the other.
        try:
            if ideas.due() and card_ideas_area._start_ideas():
                log.info("ideas: weekly top-up started")
        except Exception as exc:  # noqa: BLE001 — a top-up must never
            # take the refresh loop down with it.
            log.debug("ideas top-up did not start: %s", exc)
        cards = {i["id"]: i for i in cards_area.load_insights()}
        now = time.time()
        mode = eff_refresh_mode()
        # Fetched once per tick, not once per card: both are whole-house
        # reads and nine categories asking separately would be the same
        # answer nine times. Lazy, because on most ticks no card has
        # aged out and neither is needed at all.
        shared: dict = {}

        async def _inputs_for(cat_id: str, eff: dict) -> dict:
            if "house" not in shared:
                shared["house"] = await card_runs_area._house_snapshot(now)
            # Per card rather than shared: each one leaves its OWN rows
            # out, or a card's findings promoted by the Resident read as
            # news to the card that filed them (`prompt_block`).
            findings_text = await asyncio.to_thread(
                findings_store.prompt_block, (cat_id,))
            return await asyncio.to_thread(
                _card_inputs, cat_id, eff, findings_text,
                shared["house"], now)

        for cat in cards_area.all_categories():
            eff = cards_area.resolve_category(cat["id"]) or cat
            stored = cards.get(cat["id"]) or {}
            if not _refresh_due(eff, card_runs_area._due_stamp(stored), now, mode=mode):
                continue
            change = {"moved": True, "why": "on its refresh interval",
                      "fingerprint": None}
            if mode == "changed":
                try:
                    change = _inputs_change(
                        stored.get("inputs_fingerprint"),
                        await _inputs_for(cat["id"], eff))
                except Exception as exc:  # noqa: BLE001 — a gate that cannot
                    # read its inputs must not become a card that never
                    # refreshes: "I could not tell" falls through to the
                    # old behaviour, which is the interval alone.
                    log.debug("could not fingerprint %s: %s", cat["id"], exc)
                    change = {"moved": True,
                              "why": "its inputs could not be read",
                              "fingerprint": None}
            if not change["moved"]:
                REFRESH_HOLDS[cat["id"]] = {
                    "why": change["why"], "at": int(now)}
                continue
            REFRESH_HOLDS.pop(cat["id"], None)
            if _enqueue(cat["id"], because=change["why"], scheduled=True):
                log.info("auto-refresh: queued %s (%s)",
                         cat["id"], change["why"])


def _enqueue(job_id: str, question: str | None = None, **fields) -> bool:
    """Queue one unit of Claude work. ``fields`` carries per-kind state
    (``kind="fix"`` plus its ``finding_ts``); everything else is a card."""
    if _job_active(job_id):
        return False
    # A job dict outlives the run it described (`_set_job` merges), so the
    # per-run reasons are reset here: a refine note, or the scheduler's
    # sentence, left over from last time would otherwise be told to the
    # next plain Regenerate and written onto the card as why it happened.
    fields.setdefault("refine", "")
    fields.setdefault("because", "")
    # Whether the scheduler queued this rather than a person: a scheduled
    # card still waiting when the account says "not now" is let go
    # (`_generate`), a pressed one is not. Reset on every queue for the
    # reason the two above are.
    fields.setdefault("scheduled", False)
    # Whether a person asked this card for a change ("automation_edit"),
    # which makes the rule it offers theirs; reset for the same reason.
    fields.setdefault("asked_change", "")
    # Whether the question came from Ask's "Save as report", and where a
    # question that was not about the house was answered instead (#1135),
    # or that Ask did not open for it; reset for the same reason.
    fields.setdefault("from_chat", False)
    fields.setdefault("to_chat", "")
    fields.setdefault("unanswered", "")
    _set_job(job_id, state="queued", error="", question=question,
             started_at=time.time(), kind=fields.pop("kind", "insight"), **fields)
    jobs_area.QUEUE.put_nowait(job_id)
    return True


OPTIONS_POLL_SECONDS = 15


async def _options_sync() -> None:
    """Adopt the add-on's own options as the single source of truth.

    One-time migration: any override the ⚙ dialog stored back when the panel
    kept its own copy is promoted into the add-on's options (it was the
    winning value, so behaviour doesn't change) and then dropped locally.
    After that there is exactly one place each option lives, and editing it
    on the Configuration tab or in the panel is the same edit.
    """
    if not addon_options.available():
        log.info("no Supervisor API — generation options stay panel-local")
        return
    if await addon_options.refresh(force=True) is None:
        log.warning("could not read add-on options — using panel-local values")
        return
    overrides = settings_store.option_overrides()
    if overrides.get(permission_mode.OPTION) is True:
        # A local "act" is promoted nowhere: it is a ⚙ press whose write
        # failed, and the Configuration tab may have said "ask" since. A
        # local "ask" is promoted like any other value, because that one
        # failing open is not a risk.
        log.info("not promoting a panel-local %s=true into the add-on's "
                 "options", permission_mode.OPTION)
        del overrides[permission_mode.OPTION]
        if not overrides:
            settings_store.clear_option_overrides()
    if overrides:
        try:
            await addon_options.write(
                {k: ("" if k == "model" and v is None else v)
                 for k, v in overrides.items()})
        except addon_options.OptionsError as exc:
            log.warning("could not migrate panel settings into add-on "
                        "options (%s) — keeping them panel-local", exc)
            return
        settings_store.clear_option_overrides()
        log.info("migrated %d panel setting(s) into the add-on's options: %s",
                 len(overrides), ", ".join(sorted(overrides)))
    log.info("generation options synced with the add-on Configuration tab")


async def _options_poller() -> None:
    """Pick up Configuration-tab edits without waiting for a restart."""
    while True:
        _beat("options")
        await asyncio.sleep(OPTIONS_POLL_SECONDS)
        try:
            await addon_options.refresh(force=True)
            settings_api_area._publish_permission_mode()
        except Exception as exc:  # never let a transient blip kill the loop
            log.debug("add-on options poll failed: %s", exc)
        await _shell_sync()


async def _thread_to_the_end(func, /, *args, **kwargs):
    """`asyncio.to_thread`, except that a cancel waits for the thread.

    A thread cannot be stopped, so cancelling the coroutine that awaits
    `to_thread` returns at once while the work carries on writing. The
    start's steps run this way because `on_cleanup` cancels a start that
    has not finished: a panel stopped seconds after it bound returned from
    cleanup with `instructions.apply_all` (or the mirror, or the prompt)
    still writing into the directories it owns, and whatever removed them
    next — a test's temporary directory, "Directory not empty" — raced it.
    Here the cancel still lands, but only once the step it interrupted is
    over, so nothing the start began outlives the app.
    """
    fut = asyncio.ensure_future(asyncio.to_thread(func, *args, **kwargs))
    try:
        return await asyncio.shield(fut)
    except asyncio.CancelledError:
        while not fut.done():
            try:
                await asyncio.wait({fut})
            except asyncio.CancelledError:
                # A second cancel changes nothing: the thread still runs.
                continue
        if not fut.cancelled():
            fut.exception()  # retrieved: the step's own fault is moot now
        raise


async def _shell_sync() -> None:
    """The switches' file, the address of this page for the shell, and
    which sidebar entry shows (shell_link.py). Never raises: the panel is
    the ingress target, and a sidebar entry is not worth its loop."""
    try:
        await _thread_to_the_end(features.publish)
        await shell_link.sync(addon_options)
    except Exception as exc:  # noqa: BLE001
        log.debug("shell sync failed: %s", exc)
