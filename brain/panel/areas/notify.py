"""Notifications: who hears what, quiet hours, and a phone that stopped answering."""
from __future__ import annotations

import asyncio
import logging
import re
import time

import addon_options
import answers
import baselines
import brief
import budget_lane
import checks
import decision_trail
import deliveries
import finding_requests
import findings_store
import last_message
import night_jobs
import notify_kinds
import notify_router
import push_check
import reports
import rhythm
import settings_store
import textclip

import areas.briefs as briefs_area
import areas.diagnostics as diagnostics_area
import areas.dispatch as dispatch_area
import areas.look_context as look_context_area
import areas.signals_in as signals_in_area
from areas.common import (
    _NAMES, _device_class, _findings_notify_target, _house_asleep,
    _house_clock, _local_now, _notify_route, _quiet_hours, _quiet_now,
)

log = logging.getLogger("brain")


def _model_findings(value, max_items: int = 3) -> list[dict]:
    """The model's ``findings`` array, ready for ``findings_store.add_many``.

    Only the shape the store can't be expected to know about is handled
    here — a list, capped, tolerating a bare string per finding (a model
    that drops to the simpler form should still get its problem onto the
    work list). Every field's validation belongs to the store, which owns
    the constants and applies them to the study-session path too.
    """
    if not isinstance(value, list):
        return []
    out: list[dict] = []
    for item in value[:max_items]:
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            continue
        out.append(item)
    return out


# The flush loop is a clock-watcher rather than a poller: it sleeps until
# the quiet window closes. The ceiling is what makes a Configuration-tab
# edit land without a restart — a loop that had committed to a nine-hour
# sleep would honour last night's bedtime all of today.
NOTIFY_FLUSH_POLL_S = 15 * 60
NOTIFY_FLUSH_FIRST_DELAY_S = 120


def _kind_of(row: dict) -> str:
    """Which kind of message a row is (`notify_kinds`): safety for what is
    urgent, what a rule sends by itself and what its card calls Safety or
    Security; a chore for the chore checks; everything else is info."""
    if row.get("notify_kind") in notify_kinds.KINDS:
        return row["notify_kind"]
    if row.get("source") is None and row.get("ts"):
        # A queued copy from before it said who it is for.
        row = {**(findings_store.get(int(row["ts"])) or {}), **row}
    source = str(row.get("source") or "")
    if row.get("severity") == "critical" or source in checks.DIRECT_SOURCES \
            or look_context_area._importance_of(row) in ("safety", "security"):
        return "safety"
    return "chores" if source.startswith("check:chore.") else "info"


def _by_route(rows: list[dict]) -> list[list[dict]]:
    """``rows`` in batches that can each be one message, safety first: the
    kinds that go to the same phones, sound the same and keep the same hours
    stay together. With nothing set in the table that is one batch."""
    batches: dict = {}
    for row in rows:
        batches.setdefault(_notify_route(_kind_of(row)), []).append(row)
    return sorted(batches.values(),
                  key=lambda batch: _kind_of(batch[0]) != "safety")


async def _send_notification(rows: list[dict], held: bool = False,
                             message: tuple[str, str] | None = None,
                             buttons: list[dict] | None = None, *,
                             kind: str = "", dispatched: bool = False,
                             delivery: str = "",
                             link: str | None = None,
                             service: str = "", only: tuple = (),
                             heard: dict | None = None) -> bool | None:
    """Deliver one message. A failure is a log line, never an exception.

    To the phones the table names for its kind of message (`_kind_of`; the
    rows of one message share a route, `_by_route`), unless a message for
    one person names `service`, their own phone. `only` narrows it to the
    phones that missed it before, and `heard` is filled with how each one
    went.

    True once a phone was sent it, False when Home Assistant or the push
    service refused it everywhere, and None when Home Assistant never
    answered: that message may have arrived, so a caller that tries a
    failed one again must not try that one.

    The finding is already safe on the list before this is called, so a
    bad service name must not be able to fail the run that filed it.

    Every message, sent or failed, is a line in the delivery ledger
    (`deliveries.py`), one for each phone: `kind` says what it was where the
    caller knows better than the rows can (a reminder, the brief), and
    `dispatched` that the dispatcher chose its timing and words.
    """
    if not rows:
        return False
    route = _notify_route(_kind_of(rows[0]))
    phones = (service,) if service else tuple(
        p for p in route.phones if not only or p in only)
    if not phones:
        return False
    kind = kind or dispatch_area._delivery_kind(
        rows, held, _findings_notify_target()[1])
    # An answer to what somebody just typed is not an alert, whatever it is
    # about: loud is for the alert.
    sound = "" if service or (kind == "reply" and route.sound == "loud") \
        else route.sound
    went = heard if heard is not None else {}
    # One at a time, the chosen phone first: a refusal is read off the time
    # of its line in Home Assistant's log, and most lines name no phone.
    for phone in phones:
        went[phone] = await _send_to(
            phone, rows, held, message, buttons, kind=kind,
            dispatched=dispatched, delivery=delivery, link=link, sound=sound,
            alone=len(phones) == 1)
    said = set(went.values())
    return True if True in said else None if None in said else False


async def _send_to(service: str, rows: list[dict], held: bool,
                   message: tuple[str, str] | None,
                   buttons: list[dict] | None, *, kind: str,
                   dispatched: bool, delivery: str, link: str | None,
                   sound: str, alone: bool) -> bool | None:
    """One phone's copy of `_send_notification`'s message, `alone` when no
    other phone gets one."""
    # A reminder composes its own sentence (which repeat, since when) and
    # otherwise rides this path unchanged: the buttons, the panel link and
    # the failure reporting are the same three questions either way.
    # In the card's plain words, never an id or a code name (#774, #791).
    said = await asyncio.to_thread(findings_store.outbound, rows)
    title, body = message or notify_router.compose(said, held=held)
    # Buttons, but only where they can be answered and only when the
    # message is about one finding — see `notify_router.actions_for`.
    # A caller with its own (a confirmation's Undo) replaces them: the
    # card's answers under "Got it — brAIn will stop flagging it" would offer to
    # end a case that has just been ended. Gated the same way.
    if buttons is None:
        buttons = notify_router.actions_for(rows, service)
    elif not notify_router.can_answer(service):
        buttons = []
    # And where a tap lands: the panel, rather than Home Assistant's front
    # page with the row three taps away. Only where the notifier reads the
    # keys (`open_link`), and only once the Supervisor has said what this
    # add-on's slug is — a made-up path opens the wrong add-on or nothing.
    # The delivery's own id rides as the companion app's `tag`, which the
    # app hands back on every event about the message — the one thread
    # from a swipe on a phone to the line that sent it (`deliveries.tag_of`).
    # A caller that must know the line it is about to write (the presence
    # loop's touch history) names it; everybody else gets a fresh one.
    delivery = delivery or deliveries.new_id()
    data = {**({"actions": buttons} if buttons else {}),
            **notify_kinds.sound_data(service, sound),
            **notify_router.open_link(service, link or addon_options.panel_path()),
            **({"tag": deliveries.tag_for(delivery)}
               if notify_router.can_answer(service) else {})}
    import ha_data
    try:
        await ha_data.send_notification(
            service, title, body, data=data or None)
    except Exception as exc:  # noqa: BLE001 — a bad target can't fail the run
        await asyncio.to_thread(
            deliveries.record, kind, delivery_id=delivery, service=service,
            title=title, body=body, rows=rows, ok=False, error=str(exc),
            dispatched=dispatched, about=_missed_titles(said, title))
        await _not_arrived(service, str(exc), f"{len(rows)} finding(s)"
                           + (", held overnight" if held else ""))
        return None if isinstance(exc, TimeoutError) else False
    NOTIFY_LAST.update(error="", at=int(time.time()), service=service)
    await asyncio.to_thread(
        deliveries.record, kind, delivery_id=delivery, service=service,
        title=title, body=body, rows=rows, dispatched=dispatched)
    await _push_failing_after_send()
    _look_again(delivery, service, _missed_titles(said, title),
                rows if kind in ("escalate", "reminder") else [], alone)
    log.info("notified %s of %d finding(s)%s", service, len(rows),
             " held overnight" if held else "")
    return True


async def _not_arrived(service: str, error: str, context: str) -> None:
    """What every message that did not arrive leaves behind, beside its
    line in the ledger."""
    log.warning("notification via %s did not arrive: %s", service, error)
    NOTIFY_LAST.update(error=error[:200], at=int(time.time()),
                       service=service)
    diagnostics_area._report_async(reports.notify_failure, service, error,
                                   context=context)
    await _push_failing_after_send()


# A phone on the local push channel is given its time to confirm before the
# push service is asked, so a refusal can come after the message was written
# down as sent. One look, once that time has passed.
_LATE_LOOKS: set = set()


def _look_again(delivery: str, service: str, about: list[str],
                urgent: list[dict], alone: bool = True,
                sent_at: float = 0.0) -> None:
    """Start the late look at a message a phone's push service may still
    refuse. `urgent` are the rows that need somebody whatever happens, and
    `alone` is whether this was the only phone they were sent to."""
    if not push_check.sends_push(service):
        return
    try:
        task = asyncio.get_running_loop().create_task(
            _late_look(delivery, service, about, urgent,
                       sent_at or time.time(), alone))
    except RuntimeError:        # no loop: nothing is running to look
        return
    _LATE_LOOKS.add(task)
    task.add_done_callback(_LATE_LOOKS.discard)


async def _late_look(delivery: str, service: str, about: list[str],
                     urgent: list[dict], sent_at: float,
                     alone: bool = True) -> None:
    """Never raises: the message was sent, whatever this finds."""
    try:
        why = await push_check.refused_later(service, sent_at)
        if not why:
            return
        await asyncio.to_thread(deliveries.note_refused, delivery, why, about)
        await _not_arrived(service, why, "refused after it was sent")
        for row in urgent:
            if notify_router.record_failed(
                    int(row.get("ts") or 0), time.time(), sent=sent_at - 1,
                    phones=() if alone else (service,)):
                await signals_in_area._safety_fallback_notice(row)
    except Exception as exc:  # noqa: BLE001
        log.warning("could not follow up a refused message: %s", exc)


def _brief_takes_held(now: float) -> bool:
    """Whether a held message due now waits for the morning brief: the
    brief is on with somewhere to send it, it is running, or its window
    opens within `brief.FOLD_LEAD_MIN` and brAIn has not looked yet. Only held
    rows wait; an escalating row never reaches the queue."""
    if BRIEF_STATE.get("running"):
        return True
    try:
        on, fallback = briefs_area._brief_enabled()
        if not (on and _notify_route().phones) \
                or night_jobs.skipped("brief", now):
            return False
        local = _local_now(now)
        return brief.folds_held(
            now, local.hour * 60 + local.minute,
            rhythm.wake_minute(rhythm.profile(), local), fallback,
            BRIEF_STATE["last_checked"], up_at=_house_asleep(now)["up_at"])
    except Exception as exc:  # noqa: BLE001 — not knowing sends as before
        log.debug("could not tell whether the brief takes the held: %s", exc)
        return False


def _with_detail(row: dict) -> dict:
    """A queued row with its stored finding's detail and fix beside it."""
    try:
        stored = findings_store.get(int(row.get("ts") or 0)) or {}
    except Exception:  # noqa: BLE001 — a row without them is still sent
        return row
    extra = {k: textclip.clip(str(stored.get(k) or "").strip(), 240)
             for k in ("detail", "fix") if str(stored.get(k) or "").strip()}
    return {**row, **extra}


def _never_minor(f: dict) -> bool:
    """Whether a card is serious, or about safety, a lock, a door or a
    protected thing."""
    eid = str(f.get("entity_id") or "")
    return bool(f.get("severity") in brief.STILL_OPEN_SEVERITIES
                or _kind_of(f) == "safety" or findings_store.not_news_floor(f)
                or eid and budget_lane.on_safety_lane(eid, _device_class(eid)))


def _replied_under(f: dict) -> bool:
    """Whether a minor card is no news because somebody has written under
    it and brAIn read it: they know of it. A reply nobody read is not one.
    Never a card that asked or failed since, or that is `_never_minor`."""
    return ((f.get("status") or "open") == "open" and answers.replied(f)
            and not answers.unread_reply(f) and not _never_minor(f))


def _held_sayable(now: float) -> set[int]:
    """The findings a held message may still announce: the ones waiting on
    somebody. One that was fixed, set aside or snoozed while it waited has
    been answered, whether or not its row is still in the store, and so has
    one somebody wrote under (`_replied_under`)."""
    if not findings_store.readable():
        raise OSError("the findings file cannot be read")
    return {int(f.get("ts") or 0) for f in findings_store.list_all()
            if f.get("status") in ("open", "planned", "needs_you", "failed")
            and not findings_store.is_snoozed(f, now)
            and not _replied_under(f)}


# When the last flush could not be sent: since when, and when to try again
# (`notify_router.retry_wait`). In memory: a restart tries once more.
HELD_RETRY: dict = {"since": 0.0, "at": 0.0}
# When each queued row was first seen with nothing holding it. The flush
# sends such a row in the same pass, so one that stays here longer than
# `HELD_OVERDUE_S` (three polls) is a message that did not go.
HELD_FREE: dict[int, float] = {}
HELD_OVERDUE_S = 3 * NOTIFY_FLUSH_POLL_S


def _held_free(rows: list[dict], now: float) -> list[dict]:
    """The queued rows nothing holds any more: past their own time, outside
    their kind's quiet hours, and not waiting for the morning brief to say
    them. The flush sends these; the self-check asks here too, so a message
    that is rightly waiting is never reported as one that was not sent."""
    quiet = {kind: _quiet_now(now, kind) for kind in notify_kinds.KINDS}
    brief_next = _brief_takes_held(now)
    free = [r for r in rows if notify_router.held_until(r) <= now
            and not quiet[_kind_of(r)]
            and not (brief_next and _in_the_brief(r))]
    ids = {int(r.get("ts") or 0) for r in free}
    for ts in [t for t in list(HELD_FREE) if t not in ids]:
        HELD_FREE.pop(ts, None)
    for ts in ids:
        HELD_FREE.setdefault(ts, now)
    return free


def _note_unsent(rows: list[dict], live: set[int] | None, now: float) -> None:
    """Why each held row is not sent after all, on the decision trail."""
    for row in rows:
        ts = int(row.get("ts") or 0)
        kind, stored = "hold_over", None
        if not _notify_route(_kind_of(row)).phones:
            kind, why = "no_target", "there was no phone to send it to"
        elif notify_router.is_message(row):
            why = "it could not be sent for a day"
        else:
            stored = findings_store.get(ts) if live is not None else None
            if not stored:
                why = "it was over, or answered, before the message was due"
            elif findings_store.is_snoozed(stored, now):
                why = "it was snoozed before the message was due"
            elif _replied_under(stored):
                why = "you had written under it before the message was due"
            elif stored.get("status") == "held":
                why = ("brAIn looked again and set it aside before the message "
                       "was due")
            else:
                why = ("it was no longer waiting on you when the message "
                       "was due")
        # The message by name: one no longer stored has no device to go by,
        # and two would read as one decision.
        said = textclip.clip(str(row.get("text") or "").strip(), 120)
        decision_trail.note_many(decision_trail.rows_for(
            [stored or row], kind,
            f"{why}: \u201c{said}\u201d" if said else why), now)


async def _urgent_missed(rows: list[dict], heard: dict) -> None:
    """An urgent message that some phone did not get: tried again on those
    that refused it, and said in Home Assistant's own notifications, which
    is where a leak is said with no phone set. `heard` is how it went on
    each phone (`_send_notification`)."""
    if heard and all(heard.values()):
        return
    refused = tuple(p for p, ok in heard.items() if ok is False)
    for row in rows:
        if refused:
            notify_router.record_failed(
                int(row.get("ts") or 0), time.time(),
                phones=refused if len(refused) < len(heard) else ())
        await signals_in_area._safety_fallback_notice(row)


def _in_the_brief(row: dict) -> bool:
    """Whether a held row is the morning brief's to say: a finding whose
    kind shares the brief's route, its sound too (`_by_route`'s rule)."""
    return not notify_router.is_message(row) \
        and _notify_route(_kind_of(row)) == _notify_route()


async def _flush_held_findings() -> int:
    """Send whatever the quiet hours held and may go now, as one message for
    each set of phones. Returns the count.

    A row waits while its own kind's hours last, and while the morning brief
    is about to say it. Anything settled, cleared or snoozed while it waited
    is dropped, with the reason on the decision trail, rather than
    announced: a problem that went away at four in
    the morning is not news at seven, and being told about one is what
    teaches somebody these messages are not about anything. The rows leave
    the queue once the message has gone: one that could not be sent is tried
    again.
    """
    now = time.time()
    if now < HELD_RETRY["at"]:
        return 0
    due = _held_free(notify_router.load_queue(), now)
    if not due:
        return 0
    try:
        live = _held_sayable(now)
    except Exception as exc:  # noqa: BLE001 — an unreadable store is not
        # evidence that a problem is over, so everything held goes out.
        log.info("could not read the findings store before a flush: %s", exc)
        live = None

    def sayable(row: dict) -> bool:
        if not _notify_route(_kind_of(row)).phones:
            return False        # nothing to send to, so nothing to wait for
        if notify_router.is_message(row):
            return now - float(row.get("held_at") or 0) \
                < notify_router.MESSAGE_KEEP_S
        return live is None or int(row.get("ts") or 0) in live

    rows = [r for r in due if sayable(r)]
    over = [r for r in due if r not in rows]
    if over:
        try:
            await asyncio.to_thread(_note_unsent, over, live, now)
        except Exception as exc:  # noqa: BLE001 — a reason nobody could keep
            # must not hold up the messages that are still to go.
            log.warning("could not note why %d held message(s) are not sent: %s",
                        len(over), exc)
        notify_router.drop(int(r.get("ts") or 0) for r in over)
    gone, failed = 0, 0
    for batch in _by_route([r for r in rows
                            if not notify_router.is_message(r)]):
        ids = [int(r.get("ts") or 0) for r in batch]
        if len(batch) == 1:
            # Sent on its own, its sentence is the title (`held_title`), so
            # the body carries what it found and what to do, from the stored
            # row.
            batch = [await asyncio.to_thread(_with_detail, batch[0])]
        sent = await _send_notification(
            batch, held=True, message=notify_router.compose_released(
                await asyncio.to_thread(findings_store.outbound, batch)))
        if sent is False:
            failed += len(ids)
            continue
        notify_router.drop(ids)
        gone += len(ids)
    for batch in _by_route([r for r in rows if notify_router.is_message(r)]):
        sent = await _send_message(_kind_of(batch[0]),
                                   *notify_router.compose_messages(batch))
        if sent is False:
            failed += len(batch)
            continue
        notify_router.drop(int(r["ts"]) for r in batch)
        gone += len(batch)
    if failed:
        since = HELD_RETRY["since"] or now
        HELD_RETRY.update(since=since,
                          at=now + notify_router.retry_wait(since, now))
        log.info("%d held message(s) could not be sent; trying again later",
                 failed)
    else:
        HELD_RETRY.update(since=0.0, at=0.0)
    return gone


async def _send_message(kind: str, title: str, body: str) -> bool | None:
    """An automation's own message, as it was written."""
    return await _send_notification(
        [{"text": title or body, "severity": "info", "source": "automation",
          "notify_kind": kind}],
        message=(title, body), buttons=[], kind="automation")


def _published_kinds() -> dict:
    """The table for the `brain.notify` action, which sends by it in Home
    Assistant and so still sends while brAIn is stopped."""
    return notify_kinds.published(
        settings_store.load().get(notify_kinds.SETTING) or {},
        _findings_notify_target()[0], _quiet_hours())


async def _automation_message(req: dict) -> dict:
    """What an automation gave `brain.notify`: kept for the end of its
    kind's quiet hours, or already sent and to be followed up."""
    if req["action"] == "hold":
        await asyncio.to_thread(
            notify_router.hold_message, req["notify_kind"], req["title"],
            req["message"], req["at"])
    else:
        task = asyncio.create_task(_automation_sent(req))
        _LATE_LOOKS.add(task)
        task.add_done_callback(_LATE_LOOKS.discard)
    return {"kind": finding_requests.NOTIFY_KIND, "action": req["action"],
            "via": req["via"], "ok": True, "why": ""}


async def _automation_sent(req: dict) -> None:
    """A line in the ledger for each phone an automation's message went to,
    and the same look brAIn's own messages get at whether it arrived. One
    that reached no phone, or a safety message that missed one, is said in
    Home Assistant's own notifications. Never raises."""
    title, message = req["title"], req["message"]
    # Below zero, so it is never taken for a finding, and to the thousandth,
    # so two messages in one second are two.
    urgent = [{"ts": -int(req["at"] * 1000), "text": title or message,
               "detail": message if title else "", "severity": "critical",
               "source": "automation"}]
    safety = req["notify_kind"] == "safety"
    missed = 0
    try:
        for leg in req["went"]:
            service, delivery = leg["service"], deliveries.new_id()
            why = leg["error"] or await push_check.refused_now(
                service, leg["since"], leg["until"],
                [(o["since"], o["until"]) for o in req["went"] if o is not leg])
            await asyncio.to_thread(
                deliveries.record, "automation", delivery_id=delivery,
                service=service, title=title, body=message,
                rows=[{"source": "automation", "severity": "info"}],
                ok=not why, error=why, about=[title or message],
                when=leg["until"])
            if why:
                missed += 1
                await _not_arrived(service, why, "an automation's message")
                continue
            await _push_failing_after_send()
            _look_again(delivery, service, [title or message],
                        urgent if safety or len(req["went"]) == 1 else [],
                        sent_at=leg["until"])
        if missed and not req["told"] and (
                safety or missed == len(req["went"])):
            await signals_in_area._safety_fallback_notice(urgent[0])
    except Exception as exc:  # noqa: BLE001 — it was sent, whatever this finds
        log.warning("could not follow up an automation's message: %s", exc)


# The last delivery's outcome, cleared by the next one that works: a stale
# error beside a working notifier is the "a reading nothing can correct"
# failure the usage sensors already paid for.
NOTIFY_LAST: dict = {"error": "", "at": 0, "service": ""}


# Alerts that stopped reaching the notify target (#1837). It is the one
# route brAIn's alerts have, so when `deliveries.FAIL_STREAK` sends to it
# fail in a row (counted off the delivery ledger, so a restart keeps it)
# brAIn says so where nobody needs that target to see it: a finding that is
# never sent to it (`notify_router.tier_of` keeps the source quiet), Home
# Assistant's own persistent notification, and `push_failing` on
# `/api/status`, drawn at the top of Today. All three list what did not
# arrive, by title; the next send that works clears all three.
PUSH_FAILING_SOURCE = notify_router.PUSH_FAILING_SOURCE
PUSH_FAILING_NOTICE_ID = "brain_alerts_not_arriving"
_PUSH_FAILING_CACHE: list = [None, None]   # [(mtime, size, names), answer]
# Whether that notification may be up in Home Assistant. None since this
# start: one an earlier run raised is still there, so the first good send
# takes it back once without knowing.
PUSH_NOTICE: dict = {"up": None}


def _missed_titles(said: list[dict], title: str) -> list[str]:
    """What a message was about, by title: each finding's card title (in
    `findings_store.outbound`'s plain words), else the message's own title
    (a brief, a note). Never a body."""
    out = [str(r.get("text") or "").strip() for r in said or ()
           if isinstance(r, dict) and r.get("ts")]
    return [t for t in out if t] or [str(title or "").strip()]


def _target_name(service: str) -> str:
    """A notify target by the name the household gave it: the companion
    app's device ("Sam's iPhone") or its tracker's friendly name, never
    the service id. Something plain where the house has no name for it."""
    name = str(service or "").strip().removeprefix("notify.")
    if not name.startswith("mobile_app_"):
        return "the notification service"
    slug = name[len("mobile_app_"):]
    row = _NAMES.get(f"device_tracker.{slug}") or {}
    said = str(row.get("device_name") or row.get("name") or "").strip()
    if said:
        return said
    # A tracker renamed away from the app's slug: the app's device whose
    # name Core slugged into this service's name.
    for other in _NAMES.values():
        if not isinstance(other, dict) or other.get("platform") != "mobile_app":
            continue
        dev = str(other.get("device_name") or "").strip()
        if dev and re.sub(r"[^a-z0-9]+", "_", dev.lower()).strip("_") == slug:
            return dev
    return "your phone"


def _phones_in_use() -> tuple[str, ...]:
    """Every phone the table sends to, while that is more than one. One
    phone is followed by the last message sent, as before the table."""
    phones = {p: None for kind in notify_kinds.KINDS
              for p in _notify_route(kind).phones}
    return tuple(phones) if len(phones) > 1 else ()


def _push_failing_now() -> dict | None:
    """`deliveries.failing`, worded, read again only when the ledger (or
    the house's names) changed: `/api/status` asks on every poll."""
    try:
        st = deliveries.DELIVERIES_FILE.stat()
    except OSError:
        return None
    phones = _phones_in_use()
    key = (st.st_mtime_ns, st.st_size, len(_NAMES), phones)
    if _PUSH_FAILING_CACHE[0] == key:
        return _PUSH_FAILING_CACHE[1]
    found = deliveries.failing(phones=phones)
    out = None
    if found:
        phone = _target_name(found["service"])
        out = {"count": found["count"], "since": found["since"],
               "last_at": found["last_at"], "phone": phone,
               "missed": found["missed"],
               "missed_more": found["missed_more"],
               "sentence": (f"brAIn's alerts are not reaching {phone}: the "
                            f"last {found['count']} did not go through, "
                            f"since {_house_clock(found['since'])}.")}
    _PUSH_FAILING_CACHE[:] = [key, out]
    return out


def _push_failing_safe() -> dict | None:
    try:
        return _push_failing_now()
    except Exception as exc:  # noqa: BLE001 — a status line, never the poll
        log.debug("could not read the delivery ledger: %s", exc)
        return None


def _push_failing_row(state: dict) -> dict:
    """The finding: stable text per target, the run and what did not
    arrive in its detail."""
    phone = state["phone"]
    listed = "; ".join(f"“{t}”" for t in state["missed"])
    if state.get("missed_more"):
        listed += f"; and {state['missed_more']} more"
    text = f"brAIn's alerts are not reaching {phone}"
    return {
        "text": text,
        "claim": text,
        "detail": (f"The last {state['count']} alerts brAIn sent to {phone} "
                   "did not go through, the first at "
                   f"{_house_clock(state['since'])}. What did not arrive: "
                   f"{listed}. This goes away by itself once an alert gets "
                   "through."),
        "fix": (f"Check that the Home Assistant app on {phone} is signed in "
                "and allowed to show notifications, that the phone is "
                "online, and that ⚙ › Notifications names the right "
                "target."),
        "kind": "problem",
        "severity": "serious",
        "confidence": 1.0,
        "fixable": False,
        "source": PUSH_FAILING_SOURCE,
        "source_title": "Alerts to your phone",
    }


def _push_failing_sync() -> dict:
    """After a send: file or refresh the finding while the run lasts, clear
    it once a send works. Returns what to do in Home Assistant:
    ``{"notify": row}`` or ``{"dismiss": True}`` or ``{}``."""
    state = _push_failing_now()
    live = [f for f in findings_store.list_all("live")
            if f.get("source") == PUSH_FAILING_SOURCE]
    if state is None:
        # Whether or not its card is still here: a card somebody marked
        # Done left the notification up, and its answer (which ends here,
        # with the outage) kept the next outage's card off the list.
        if not live and PUSH_NOTICE["up"] is False:
            return {}
        findings_store.clear_resolved({PUSH_FAILING_SOURCE}, set())
        return {"dismiss": True}
    row = _push_failing_row(state)
    # Filed open, as the safety lane files: it is read off the ledger by
    # rule, and a look has nothing to judge. A row already there takes the
    # longer list (`refresh_details`).
    if findings_store.add_case(row) is None:
        findings_store.refresh_details([row])
    # A different target's row is over.
    findings_store.clear_resolved({PUSH_FAILING_SOURCE},
                                  {findings_store.normalize(row["text"])})
    return {"notify": row}


async def _push_failing_after_send() -> None:
    """`_push_failing_sync`, and Home Assistant's own notification, which
    does not go through the failing target. Never raises: this runs on
    the send path."""
    import ha_data  # noqa: PLC0415 — deferred, as `_send_notification`
    try:
        todo = await asyncio.to_thread(_push_failing_sync)
        if todo.get("notify"):
            row = todo["notify"]
            await ha_data.call_core_service(
                "persistent_notification", "create",
                {"title": row["text"],
                 "message": row["detail"] + "\n\n" + row["fix"],
                 "notification_id": PUSH_FAILING_NOTICE_ID}, timeout=15)
            PUSH_NOTICE["up"] = True
        elif todo.get("dismiss"):
            await ha_data.call_core_service(
                "persistent_notification", "dismiss",
                {"notification_id": PUSH_FAILING_NOTICE_ID}, timeout=15)
            PUSH_NOTICE["up"] = False
    except Exception as exc:  # noqa: BLE001
        log.info("could not say that alerts are failing: %s", exc)


def _notify_diagnostics() -> dict:
    """What the router is holding, and what window it is holding it for."""
    start, end = _quiet_hours()
    queued = notify_router.load_queue()
    _tz, tz_name = baselines.house_timezone()
    oldest = min((int(r.get("held_at") or 0) for r in queued), default=0)
    service, severity = _findings_notify_target()
    now = time.time()
    _held_free(queued, now)
    overdue = [at for at in list(HELD_FREE.values()) if now - at > HELD_OVERDUE_S]
    return {
        "service": bool(service),
        "kinds": sorted(settings_store.load().get(notify_kinds.SETTING) or {}),
        "min_severity": severity,
        "quiet_start": start,
        "quiet_end": end,
        "tz": tz_name,
        # Whether what is held is held by its hours: a kind may have its own.
        "quiet_now": bool(_quiet_now(time.time())) or any(
            _quiet_now(time.time(), _kind_of(r)) for r in queued),
        "quiet_why": "" if notify_router.in_quiet_hours(
            time.time(), start, end, _tz) else _quiet_now(time.time()),
        "held": len(queued),
        "held_since": oldest,
        # And how many of those nothing holds any more, yet have not gone.
        "overdue": len(overdue),
        "overdue_since": int(min(overdue, default=0)),
        "retrying": bool(HELD_RETRY["since"]),
        # And what the ladder is holding. A queue nobody can see is a
        # queue that silently swallows, and this one can fail in two
        # directions — a house reminded about nothing, or not reminded
        # about a leak — so both ends are on the payload.
        **notify_router.escalation_state(),
        # What happened to the last message that went out. A delivery that
        # failed already files an incident, which is the right producer —
        # but a notifier that cannot deliver is the answer to "what is
        # wrong right now" and that question is asked of this payload, so
        # the fact has to be IN it. A failure whose only trace is a log
        # line scrolls off, and its whole symptom is silence on a phone.
        "last_error": str(NOTIFY_LAST.get("error") or "")[:200],
        "last_error_at": int(NOTIFY_LAST.get("at") or 0),
        "last_service": str(NOTIFY_LAST.get("service") or ""),
        # The dispatcher, the delivery ledger and the learned suggestions.
        **dispatch_area._dispatch_diagnostics(),
    }



# The brief is checked for often and sent at most once a day; the loop is
# cheap because `brief.due` is arithmetic and `worth_saying` reads what is
# already in memory. Nothing asks Claude until both have said yes.
BRIEF_POLL_S = 5 * 60
BRIEF_FIRST_DELAY_S = 300
# Its record is on disk (`last_message`), or a restart would send a second
# brief on the same morning and lose the text nobody else keeps.
BRIEF = "brief"
BRIEF_STATE: dict = {**last_message.load(BRIEF),
                     # When the morning window last became a signal. In
                     # memory only: a lost stamp costs one extra line in
                     # one batch, where persisting it would be a second
                     # store for a fact the loop re-derives every minute.
                     "signalled": 0.0}
# What "overnight" means for the summary that rides in the prompt.
BRIEF_NIGHT_HOURS = 12
