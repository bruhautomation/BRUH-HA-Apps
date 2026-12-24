"""Questions and offers: curiosity, routines, scenes, playbooks, trials."""
from __future__ import annotations

import asyncio
import logging
import os
import time

import addon_options
import automation_writer
import baselines
import capture
import checks
import conditions
import curiosity
import engine
import hypotheses
import intents
import manual_ledger
import playbooks
import proposals
import rhythm
import routines
import run_queue
import scenes
import settings_store
import shadow
import trials

import areas.card_runs as card_runs_area
import areas.proposing as proposing_area
import areas.resident_look as resident_look_area
import areas.timed as timed_area
import areas.undo as undo_area
from areas.options import _answer, eff_model, log_safe
from areas.common import _claude, _findings_notify_target, _queue_memory_fact
from areas.jobs import REPLAY_DAYS

log = logging.getLogger("brain")


async def _ask_why(now: float, reason: str = "schedule") -> int:
    """Spend at most one Claude run working out why somebody did something.

    The decision is made before anything is spawned and it is arithmetic
    (`curiosity.worth_asking`), so a pass with nothing to be curious
    about costs one read of a JSON file. What a run produces goes to a
    store that already exists — a fact to the memory inbox, a guess to
    the hypothesis queue — because a new kind of knowledge would be a
    fourth store and this is not a fourth kind. It is the *why* behind
    the first one.

    Deliberately outside the findings, like every other producer here: an
    explanation is not a finding, and a curiosity run that could fail a
    checks pass would cost a house its list of what is broken to answer
    a question nobody had asked yet.
    """
    if not _curiosity_enabled():
        return 0
    # A scheduled Claude run answers to the three gates every scheduled
    # Claude run answers to, `_offer_milestones`' rule: a credential, the
    # automatic switch, and the usage budget. Without them a house whose
    # session window has passed its cap — the state whose whole promise is
    # that the rest of the account is yours — would go on spending one run
    # a day on a question nobody asked. The *pressed* route deliberately
    # skips the budget, because "asking a question by hand always runs" is
    # the other half of that promise.
    if resident_look_area._resident_gate(settings_store.load()):
        return 0
    # A guess a full queue turned away earlier is re-proposed for nothing
    # the moment there is room — before anything new is paid for.
    await asyncio.to_thread(_repropose_deferred, now)
    # And nothing is spent while the queue is full. A guess is one of the
    # three answers a run can give, and the one that needs a slot: a run
    # that answered "guess" into a full queue used to pay for the
    # reasoning, throw the guess away and close the subject for good,
    # which is the outcome worse than not asking. The other two producers
    # of guesses already asked (`brain-learn.sh`, the analyst's budget).
    if hypotheses.budget() <= 0:
        return 0
    try:
        tz, _name = await asyncio.to_thread(baselines.house_timezone)
        ledger = await asyncio.to_thread(manual_ledger.load)
        found = await asyncio.to_thread(
            manual_ledger.candidates, ledger, tz, now)
        picked = await asyncio.to_thread(curiosity.ready, found, None, now, tz)
    except Exception as exc:  # noqa: BLE001 — a question is optional; the
        # pass that would have asked it is not.
        log.warning("could not decide what to be curious about: %s", exc)
        return 0
    if not picked:
        return 0

    asked = 0
    for candidate in picked:
        subject = candidate["subject"]
        # Settled BEFORE the run. A run that crashes having spent the
        # money must not leave the identical question to be asked again
        # in six hours for ever — `_brief_loop`'s stamp, for the same
        # reason and with more at stake.
        await asyncio.to_thread(curiosity.mark_asked, candidate, now)
        asked += 1
        try:
            filed, error = await _run_curiosity(candidate, ledger, tz, now)
        except Exception as exc:  # noqa: BLE001
            log.warning("a curiosity run failed: %s", exc)
            await asyncio.to_thread(curiosity.record_answer, subject, None,
                                    "", str(exc)[:200], now)
            continue
        log.info("curiosity (%s): %s — %s", reason, candidate.get("why"),
                 filed or error or "nothing filed")
    return asked


async def _run_curiosity(candidate: dict, ledger: dict, tz,
                         now: float) -> tuple[str, str]:
    """One asking, end to end. Returns `(what was filed, error)`."""
    rows = manual_ledger.by_subject(ledger.get("rows") or []).get(
        candidate["subject"], [])
    prompt = curiosity.frame(
        candidate,
        house=await card_runs_area._house_prompt_block(now),
        # The load-bearing half: without it a run happily rediscovers
        # something the document already says and spends a question
        # asking somebody to confirm what they told brAIn once.
        memory=await asyncio.to_thread(
            card_runs_area._memory_block,
            entities=[r.get("entity_id") for r in rows if r.get("entity_id")]),
        recent=list(reversed(rows)),
    )
    result = await _claude(
        engine.run_analyst, prompt, curiosity.SYSTEM, eff_model(),
        curiosity.TIMEOUT_S, curiosity.MAX_TURNS, "curiosity",
        job="curiosity", schema=curiosity.SCHEMA)
    if not result.get("ok"):
        error = str(result.get("error") or "no reply")
        await asyncio.to_thread(curiosity.record_answer, candidate["subject"],
                                None, "", error, now)
        return "", error

    answer = curiosity.parse(_answer(result))
    if answer is None:
        await asyncio.to_thread(
            curiosity.record_answer, candidate["subject"], None, "",
            "the reply was not the shape the contract asked for", now)
        return "", "unparseable"

    filed = await asyncio.to_thread(
        _file_curiosity, candidate, answer,
        capture.run_id_from(result.get("meta") or {}))
    await asyncio.to_thread(curiosity.record_answer, candidate["subject"],
                            answer, filed, "", now)
    return filed, ""


def _repropose_deferred(now: float) -> int:
    """Put guesses a full queue turned away onto it, while there is room.

    Free: the run that wrote them has already been paid for, and the claim
    is on the entry (`curiosity.record_answer` keeps `because` and `ask`).
    Never raises — this sits in front of a scheduled run and an empty
    answer here must not stop it.
    """
    moved = 0
    try:
        for entry in curiosity.deferred():
            if hypotheses.budget() <= 0:
                break
            if _propose_curiosity(entry, entry):
                curiosity.mark_reproposed(entry["subject"], now)
                moved += 1
    except Exception as exc:  # noqa: BLE001
        log.debug("could not re-propose a deferred guess: %s", exc)
    return moved


def _propose_curiosity(candidate: dict, answer: dict) -> dict | None:
    """One guess onto the hypothesis queue, carrying what it is about.

    The claim reads as it always has — the reason and the question
    together, because a question with no reasoning under it is one nobody
    can answer well — and `fact` is the reason alone, which is what a yes
    files: "the sprinklers run at seven because the lawn is in full sun
    until six", not the same sentence with a question mark on the end.
    """
    name = candidate.get("name") or candidate.get("entity_id") or ""
    claim = f"{answer['because']} — {answer['ask']}"
    return hypotheses.propose(
        claim[:hypotheses.MAX_TEXT_CHARS], topic=f"why: {name}",
        subject=str(candidate.get("entity_id") or ""),
        fact=str(answer.get("because") or ""))


def _file_curiosity(candidate: dict, answer: dict, run_id: str = "") -> str:
    """Put one answer where it belongs, and say where that was.

    Three answers, three places that already exist, and no new surface:

    * **explained** — a durable fact, queued to the memory inbox. Never
      to `memory.md`: one writer owns that document, which is what lets
      the terminal, voice, insights and study sessions all feed the same
      memory without a lock between them.
    * **guess** — a hypothesis, which is exactly what that queue is for:
      a claim brAIn believes and wants confirmed, capped at three open,
      expiring in a fortnight, riding down `/api/findings` as work
      waiting on a person, and becoming a plain memory line the moment
      somebody ticks it. The reason travels in the claim, because a
      question with no reasoning under it is one nobody can answer well.
    * **unknown** — nothing. A run that could not tell has learned
      nothing about the house, and filing "brAIn could not work out why"
      would be filing a fact about brAIn into a document about a home.
    """
    if answer["confidence"] == "explained" and answer["fact"]:
        # Filed under the entity the run was asked about, with the run that
        # worked it out: tagged by scanning the sentence, "the sprinklers
        # run late because the lawn is in sun until six" names no id and no
        # room, and became a fact about the whole house.
        _queue_memory_fact(answer["fact"], source="curiosity",
                           confidence="medium",
                           subject=str(candidate.get("entity_id") or ""),
                           run_id=run_id)
        return "memory"
    if answer["confidence"] == "guess" and answer["ask"]:
        if _propose_curiosity(candidate, answer):
            return "hypothesis"
        # The cap, the TTL or a near-duplicate refused it. Not an error:
        # three open questions is the whole design of that queue, and a
        # fourth waiting behind them is what it exists to prevent. Kept on
        # the curiosity entry as `deferred` and re-proposed when a slot
        # frees (`_repropose_deferred`), rather than settled as asked.
        return curiosity.REFUSED
    return ""


def _curiosity_enabled() -> bool:
    """The `ask_why` option: live from the Supervisor, the run.sh export
    otherwise. On by default — it is the feature, and the budget rather
    than the switch is what bounds it."""
    snap = addon_options.snapshot() or {}
    value = snap.get("ask_why")
    if value is None:
        raw = os.environ.get("BRAIN_ASK_WHY", "true").strip().lower()
        return raw not in ("false", "0", "no", "")
    return bool(value)


async def _offer_routines(now: float) -> int:
    """Turn what the ledger can prove into proposals. Returns how many landed.

    Deliberately after the checks have been applied and deliberately not
    part of them: a proposal is not a finding, it goes to a different
    store and a different tab, and a habit miner that could fail a checks
    pass would be an offer costing a house its list of what is broken.

    Each one is replayed over the same history before it is offered,
    because a suggestion arrives with its evidence or it deserves a no —
    and a replay that refuses is not a reason to withhold the proposal,
    only to show what could not be answered. `proposals.add` dedupes
    against the live rows and the settled ledger, so a habit that is
    still a habit is not offered again every six hours.
    """
    import aiohttp

    try:
        tz, _name = await asyncio.to_thread(baselines.house_timezone)
        # The option is read here rather than in the miner, which stays
        # pure — and it is applied at the producer as well as at the
        # writer, because a card offering something brAIn will refuse to
        # write is a wasted no.
        protected = automation_writer.protected_patterns()
        found = await asyncio.to_thread(routines.mine, None, tz, now, None,
                                        protected)
    except Exception as exc:  # noqa: BLE001 — an offer is optional; the
        # pass that would have made it is not.
        log.warning("could not mine routines: %s", exc)
        return 0
    if not found:
        return 0

    offered = 0
    async with aiohttp.ClientSession() as session:
        for routine in found:
            obj = routines.as_proposal(routine)
            if not obj:
                continue
            # Asked before the replay rather than after: a habit that is
            # still a habit is mined every six hours, and the store would
            # refuse it anyway — this is what stops a producer whose
            # config watches entities paying for a month of history to be
            # told so.
            if await asyncio.to_thread(proposals.knows, obj):
                continue
            obj["replay"] = await undo_area._replay_config(
                session, obj["config"], now - REPLAY_DAYS * 86400, now, tz)
            row = await asyncio.to_thread(proposals.add, obj)
            if row:
                offered += 1
    if offered:
        log.info("proposed %d change%s from what you do by hand",
                 offered, "" if offered == 1 else "s")
    return offered


# What the condition miner saw and would not act on, kept for the
# diagnostics bundle. A pattern brAIn can see and will not touch — an
# automation with no id, one that already stands down over those hours —
# is not a card, because every card on the Proposals tab can be answered
# and that one cannot; but "brAIn found nothing" and "brAIn found this and
# named the thing to change" are different reports, and an empty tab reads
# the same either way.
CONDITIONS_STATE: dict = {"refused": [], "seen": 0, "at": 0}


async def _offer_conditions(snapshot: dict, now: float) -> int:
    """Offer the condition each overridden automation lacks. Returns how many.

    The evidence is `override_ledger.pattern`'s and is never re-derived
    here — every floor that makes a band mean something already lives in
    the ledger, and a second answer to "is this a pattern" is the one
    nobody can see.

    Both replays are run, and that pair is the whole case on the card:
    what the automation does over the last thirty days, and what it would
    do with the condition on it. One number on its own is a fact about an
    automation rather than an argument for changing it.
    """
    import aiohttp  # noqa: PLC0415 — as `_offer_routines` does

    try:
        tz, _name = await asyncio.to_thread(baselines.house_timezone)
        protected = automation_writer.protected_patterns()
        found = await asyncio.to_thread(
            conditions.build, snapshot, None, tz, now, protected)
    except Exception as exc:  # noqa: BLE001 — an offer is optional; the
        # pass that would have made it is not.
        log.warning("could not read the overrides for conditions: %s", exc)
        return 0
    CONDITIONS_STATE["seen"] = len(found)
    CONDITIONS_STATE["at"] = int(now)
    CONDITIONS_STATE["refused"] = [
        {"automation": (r.get("automation") or {}).get("alias") or "",
         "why": r["refused"]} for r in found if r.get("refused")]

    offered = 0
    async with aiohttp.ClientSession() as session:
        for obj in found:
            if obj.get("refused") or not obj.get("config"):
                continue
            if await asyncio.to_thread(proposals.knows, obj):
                continue
            before = obj.pop("before_config", None)
            # What the edit was built from, so the nightly step can tell an
            # automation changed since from the one it was offered against.
            obj["built_from"] = proposals.config_digest(before) if before else ""
            window = (now - REPLAY_DAYS * 86400, now)
            if before:
                obj["replay_before"] = await undo_area._replay_config(
                    session, before, window[0], window[1], tz)
            obj["replay"] = await undo_area._replay_config(
                session, obj["config"], window[0], window[1], tz)
            if await asyncio.to_thread(proposals.add, obj):
                offered += 1
    if offered:
        log.info("proposed %d condition%s from what you keep undoing",
                 offered, "" if offered == 1 else "s")
    return offered


async def _offer_routine_joins(snapshot: dict, now: float) -> int:
    """Offer each week-long habit as a step added to the routine already
    running at that time (`routines.joins`). Returns how many landed.

    Always a proposal: whether brAIn may accept it on its own is the
    nightly step's question (`run_own_work`), asked through the same
    floors and house rules as everything else it does unattended."""
    import aiohttp  # noqa: PLC0415 — as `_offer_routines` does

    try:
        tz, _name = await asyncio.to_thread(baselines.house_timezone)
        protected = automation_writer.protected_patterns()
        found = await asyncio.to_thread(routines.joins, snapshot, None, tz,
                                        now, protected)
    except Exception as exc:  # noqa: BLE001 — an offer is optional
        log.warning("could not read habits for routines: %s", exc)
        return 0
    offered = 0
    async with aiohttp.ClientSession() as session:
        for obj in found:
            if await asyncio.to_thread(proposals.knows, obj):
                continue
            before = obj.pop("before_config", None)
            # What the edit was built from, so the nightly step can tell an
            # automation changed since from the one it was offered against.
            obj["built_from"] = proposals.config_digest(before) if before else ""
            window = (now - REPLAY_DAYS * 86400, now)
            if before:
                obj["replay_before"] = await undo_area._replay_config(
                    session, before, window[0], window[1], tz)
            obj["replay"] = await undo_area._replay_config(
                session, obj["config"], window[0], window[1], tz)
            if await asyncio.to_thread(proposals.add, obj):
                offered += 1
    if offered:
        log.info("proposed %d routine addition%s from what you do by hand",
                 offered, "" if offered == 1 else "s")
    return offered


# The last thing the ask bar can start, and the only producer a person
# addresses by name. It is kept here beside the others because it files
# through the same store and answers to the same rules; what is different
# is that somebody is waiting for it, which is why the refusal is
# synchronous and only the naming run is not.
SCENES_STATE: dict = {"designed": 0, "refused": 0, "last": "", "at": 0}

# Which areas have a naming run in flight. Flipped SYNCHRONOUSLY, before the
# first await in `_design_scenes` — `start_auth_check`'s rule and
# `h_baselines_run`'s: `asyncio.create_task` only SCHEDULES, so a guard read
# from inside the coroutine is a guard two presses in one tick both walk
# past. The press here is a button on the ask bar, and pressing it twice is
# what people do while a thing looks like it is doing nothing: without this,
# two Claude naming runs go out for one room, and both come back to compose
# the same four scenes — `proposals.knows` cannot tell them apart, because
# neither has been added yet when the other is checked.
SCENES_INFLIGHT: set[str] = set()


async def _name_and_offer_once(obj: dict, area: str, key: str) -> None:
    """`_name_and_offer`, releasing the area's claim however it ends.

    A separate wrapper rather than a try/finally inside the run, so the
    claim is taken and given back in one place and the run itself stays a
    function about naming four scenes.
    """
    try:
        await _name_and_offer(obj, area)
    finally:
        SCENES_INFLIGHT.discard(key)


async def _name_and_offer(obj: dict, area: str) -> None:
    """Ask Claude for four names, then offer the set. Never raises.

    The **one** optional model run in this feature, and it names things.
    Everything about which bulb takes which kelvin is composed from the
    registries, because a model choosing that is a guess wearing a config
    and one nobody can check by looking at the card. A failed run leaves
    the plain names, which are a perfectly good answer. ``obj["_act"]``
    (set by `_design_scenes`) writes them straight away instead.
    """
    act = bool(obj.pop("_act", False))
    try:
        result = await _claude(
            engine.run_claude, scenes.name_prompt(area), scenes.SYSTEM,
            eff_model(), scenes.NAME_TIMEOUT_S, scenes.NAME_MAX_TURNS,
            "scene", job="scene_names", priority=run_queue.PRESS)
        names = scenes.read_names(result.get("text")
                                  or result.get("raw") or "")
    except Exception as exc:  # noqa: BLE001 — the card renders from the
        # deterministic names, which is why there are some.
        log.info("could not name the %s scenes: %s",
                 log_safe(area), exc)
        names = {}
    if names:
        # Re-composed rather than renamed in place: the name is inside the
        # scene's `name`, which is what the entity id comes from, and
        # patching one of the two would leave a schedule calling a scene
        # that is not there.
        obj = await asyncio.to_thread(
            scenes.build, obj.pop("_snapshot"), area,
            automation_writer.protected_patterns(), names)
        if obj.get("refused"):
            return
    else:
        obj.pop("_snapshot", None)
    row = await asyncio.to_thread(proposals.add, obj)
    if not row:
        return
    SCENES_STATE["designed"] += 1
    log.info("proposed scenes for the %s", log_safe(area))
    if act and row.get("status") in proposals.OPEN_STATUSES:
        # Asked for by somebody who has said brAIn may act without asking
        # (or with YOLO on): the card would be a second press for what they
        # already said. The ordinary accept — written into scenes.yaml with
        # its snapshot, reloaded, verified, settled, with its Undo — and on
        # a refusal the card stays, carrying why.
        payload, status = await proposing_area._decide_proposal(row["ts"], "accept")
        if status == 200:
            names = [str(c.get("name") or "") for c in obj.get("config") or []]
            SCENES_STATE["written"] = {"area": area, "names": names,
                                       "at": int(time.time())}
            log.info("wrote %d scene(s) for the %s straight away: %s",
                     len(names), log_safe(area), log_safe(", ".join(names)))
        else:
            log.info("could not write the %s scenes at once, so they stay a "
                     "card: %s", log_safe(area),
                     log_safe(payload.get("error") or ""))


async def _design_scenes(area: str, act: bool | None = None) -> dict:
    """Compose four scenes for one area. Returns what to tell the person.

    Two phases on purpose. Composing is deterministic and takes one fetch,
    so a **refusal comes back on the request** — *"the box room has one
    light in it"* is an answer somebody should have before they wonder
    whether anything is happening. Naming them is a Claude run, so the
    offer lands on the tab afterwards: a request that waited on a model
    is a request ingress cuts.

    ``act`` is whether the scenes are written straight away rather than
    offered. Every caller is a person asking (the ask bar, Morph's Ask,
    a reply, the picker), so by default it is "Let brAIn act without
    asking" (or YOLO mode), read now.
    """
    if act is None:
        act = timed_area._acts_without_asking()
    area = str(area or "").strip()[:60]
    SCENES_STATE["last"] = area
    SCENES_STATE["at"] = int(time.time())
    if not area:
        return {"refused": "brAIn could not tell which room that was."}
    # Before the first await, because that is the only place it can be:
    # everything below yields, and a second press lands in the gap.
    key = area.casefold()
    if key in SCENES_INFLIGHT:
        return {"refused": (f"brAIn is already composing four scenes for "
                            f"the {area} — they land on Needs you "
                            "when the naming run comes back."), "area": area}
    SCENES_INFLIGHT.add(key)
    spawned = False
    try:
        try:
            snap = await checks.snapshot.collect_rooms()
        except Exception as exc:  # noqa: BLE001 — "I could not look" is its
            # own answer, and it is about brAIn rather than about the room.
            log.warning("could not read the house for scenes: %s", exc)
            return {"refused": f"brAIn could not read the house just now: {exc}"}

        protected = automation_writer.protected_patterns()
        obj = await asyncio.to_thread(scenes.build, snap, area, protected, None)
        if obj.get("refused"):
            SCENES_STATE["refused"] += 1
            return {"refused": obj["refused"], "area": area}
        if await asyncio.to_thread(proposals.knows, obj):
            return {"refused": (f"brAIn has already offered these four scenes "
                                f"for the {area} — the answer is on "
                                "Needs you."), "area": area}
        obj["_snapshot"] = snap
        obj["_act"] = bool(act)
        task = asyncio.create_task(_name_and_offer_once(obj, area, key))
        _SCENE_TASKS.add(task)
        task.add_done_callback(_SCENE_TASKS.discard)
        spawned = True
        count = len(obj.get("config") or [])
        return {"scenes": area, "lights": len(obj["scene"]["lights"]),
                "count": count, "acts": bool(act),
                "say": _scenes_say(area, count, bool(act))}
    finally:
        # The run that was started owns the claim from here; every other
        # ending — a refusal, a house we could not read, a raise — gives it
        # straight back, or one bad press locks the room out for good.
        if not spawned:
            SCENES_INFLIGHT.discard(key)


# The naming-and-writing runs in flight, held so the loop cannot collect
# one while it waits on Claude (the loop keeps only a weak reference).
_SCENE_TASKS: set = set()


def _scenes_say(area: str, count: int, act: bool) -> str:
    """What the person is told when they ask for scenes."""
    many = f"{count} lighting mood{'' if count == 1 else 's'}"
    if act:
        return (f"brAIn is writing {many} for the {area} into your scenes "
                "now.")
    return (f"brAIn is designing {many} for the {area} — they will be "
            "offered for you to accept.")


def _scene_room_slugs(configs) -> set[str]:
    """The rooms brAIn's mood scenes were written for, by slug.

    An id is `brain_scene_<scenes.room_id(room)>_<mood>`, and that may have
    any number of underscores in it — `living_room`, `master_bedroom` — so
    the mood is what comes off the END. Splitting on `_` and taking the
    third piece cut every multi-word room to its first word, found none of
    its four moods under that, and offered the commonest rooms nothing,
    silently.
    """
    out: set[str] = set()
    for cfg in configs or []:
        if not isinstance(cfg, dict):
            continue
        cid = str(cfg.get("id") or "")
        if not cid.startswith(scenes.ID_PREFIX):
            continue
        slug, _, mood = cid[len(scenes.ID_PREFIX):].rpartition("_")
        if slug and mood in scenes.MOODS:
            out.add(slug)
    return out


async def _offer_scene_schedule(snapshot: dict, now: float) -> int:
    """Offer the schedule for any room whose four scenes really exist.

    Read off `scenes.yaml` rather than off the proposals ledger, because
    what makes the schedule sayable is the scenes being *there* — somebody
    who copied the card's YAML in by hand has earned it exactly as much as
    somebody who pressed the button. And it is an ordinary automation, so
    it goes through 1.44.0's path unchanged and can be tried for a week.
    """
    if snapshot.get("scenes") is None:
        return 0                     # scenes.yaml unreadable: not "no scenes"
    try:
        payload = await asyncio.to_thread(rhythm.load)
        tz, _name = await asyncio.to_thread(baselines.house_timezone)
    except Exception as exc:  # noqa: BLE001
        log.info("could not read the rhythm for a scene schedule: %s", exc)
        payload, tz = {}, None

    import datetime as dt  # noqa: PLC0415 — one call, once a pass
    import aiohttp  # noqa: PLC0415 — as `_offer_routines` does

    when = dt.datetime.fromtimestamp(now, tz or dt.timezone.utc)
    wake = rhythm.wake_minute(payload, when) if payload else None
    settle = rhythm.settle_minute(payload, when) if payload else None

    areas = _scene_room_slugs(snapshot.get("scenes") or [])
    house = scenes._house(snapshot)
    known = set(house.areas.values()) | {
        house.area_of(e) for e in (snapshot.get("states") or {})}
    offered = 0
    async with aiohttp.ClientSession() as session:
        for slug in sorted(areas):
            # The area's own name, as the registries have it — the slug in
            # the id is what survives a rename and the name is what a card
            # says. A room renamed since the scenes were written keeps its
            # slug, and the slug alone finds the same four scenes
            # (`room_id` gives back an id it is handed), so the schedule
            # is still offered under the old name rather than not at all.
            name = next((a for a in sorted(known)
                         if a and scenes.room_id(a) == slug), slug)
            # Scenes from before an id kept a mark of a room's other letters
            # carry the plain slug, which that room's `room_id` no longer is.
            called = next((a for a in sorted(known)
                           if a and scenes._slug(a) == slug), "")
            obj = await asyncio.to_thread(scenes.schedule, snapshot, name,
                                          wake, settle, called)
            if not obj:
                continue
            if await asyncio.to_thread(proposals.knows, obj):
                await asyncio.to_thread(proposals.refresh_schedule, obj)
                continue
            # Four `time` triggers replay like any habit's, and the card
            # owes the same line the routine miner's does — "would have
            # fired 28 times last month" is the sanity check on the two
            # measured times. Asked after `knows`, as `_offer_routines`
            # does, so a schedule already answered costs no history.
            obj["replay"] = await undo_area._replay_config(
                session, obj["config"], now - REPLAY_DAYS * 86400, now, tz)
            if await asyncio.to_thread(proposals.add, obj):
                offered += 1
    if offered:
        log.info("proposed %d scene schedule%s", offered,
                 "" if offered == 1 else "s")
    return offered


async def _offer_playbooks(snapshot: dict, now: float) -> int:
    """Offer the emergency playbooks this house can have. Returns how many.

    Deterministic all the way through: the registries in the snapshot the
    checks already collected say which detectors exist and which lights,
    thermostats, blinds, valves and water heaters they would act on. No
    model chooses any of that — a model picking which valve closes is a
    guess wearing a config, and one nobody can check afterwards because
    the automation looks the same either way.

    The one optional Claude run is the **paragraph on the card**, and a
    run that fails leaves the deterministic sentence exactly where it
    was. It happens at most once per class per sensor set, because
    `proposals.knows` is asked first — a house whose playbooks are all
    answered costs nothing on every later pass.

    **It stands down when the services list could not be fetched, and
    that is what stops a declined playbook coming back.** A playbook's
    identity is the hash of its config (`proposals.key_for`), and the
    config ends in one notify step per target — which, with no
    `findings_notify_service` set, is every `notify.mobile_app_*` the
    snapshot could see. `snap["services"]` is a best-effort REST fetch
    that degrades to an empty set and flags itself unavailable, so a pass
    where `/services` timed out composed the same three playbooks with
    their notify steps missing, hashed them to three different keys, and
    offered every one the homeowner had already declined — buying a
    Claude paragraph for each. Both passes look successful in the log,
    which is why it read as "I keep dismissing it and it keeps coming
    back" with nothing to point at. Measured: flipping only that field
    moves all three keys and drops `freeze` entirely.

    This is `clear_resolved`'s rule in the half that OFFERS: "I could not
    look" and "there are no notifiers here" are different claims, and
    only one of them may change what this house is asked. Its sibling
    producers already carry it — `_offer_scene_schedule` returns on an
    unreadable `scenes.yaml`, `conditions.propose` on unreadable
    automations — and this one did not.
    """
    if not (snapshot.get("available") or {}).get("services"):
        log.info("not offering playbooks: the services list was not "
                 "available this pass, and a playbook keyed on a notifier "
                 "set we could not read is one that comes back declined")
        return 0
    service, _sev = _findings_notify_target()
    try:
        protected = automation_writer.protected_patterns()
        found = await asyncio.to_thread(
            playbooks.build, snapshot, protected, service)
        fixes = await asyncio.to_thread(
            playbooks.repairs, snapshot, protected)
    except Exception as exc:  # noqa: BLE001 — an offer is optional; the
        # pass that would have made it is not.
        log.warning("could not compose playbooks: %s", exc)
        return 0

    # The paragraph is a Claude run, so it answers to the three gates
    # every scheduled run answers to (`_offer_milestones`' rule): this is
    # reached from the checks pass on a timer, and "automatic insights
    # pause" is a promise a paused or over-budget house was still paying
    # for here. The PROPOSAL is not gated — it is deterministic and costs
    # nothing — so a gated pass offers the card with the sentence it was
    # composed with, which is exactly what a failed run leaves.
    may_describe = not resident_look_area._resident_gate(settings_store.load())
    offered = 0
    for obj in fixes:
        obj["built_from"] = proposals.config_digest(obj.pop("before_config"))
        if await asyncio.to_thread(proposals.add, obj):
            offered += 1
    for obj in found:
        if await asyncio.to_thread(proposals.knows, obj):
            await asyncio.to_thread(proposals.refresh_playbook, obj)
            continue
        if not may_describe:
            if await asyncio.to_thread(proposals.add, obj):
                offered += 1
            continue
        try:
            result = await _claude(
                engine.run_claude, playbooks.describe_prompt(obj),
                playbooks.SYSTEM, eff_model(),
                playbooks.DESCRIBE_TIMEOUT_S, playbooks.DESCRIBE_MAX_TURNS,
                "playbook", job="playbook_text")
            obj["why"] = playbooks.tidy_description(
                result.get("text") or result.get("raw") or "", obj["why"])
        except Exception as exc:  # noqa: BLE001 — the card renders from the
            # deterministic sentence, which is why there is one.
            log.info("could not describe the %s playbook: %s",
                     (obj.get("playbook") or {}).get("class"), exc)
        if await asyncio.to_thread(proposals.add, obj):
            offered += 1
    if offered:
        log.info("proposed %d emergency playbook%s",
                 offered, "" if offered == 1 else "s")
    return offered


async def _poll_intents(now: float) -> int:
    """Ask Home Assistant whether each armed one-off has fired. Returns how
    many moved.

    `last_triggered` off the automation itself, not "the automation is
    off": somebody switching it off by hand is not it having fired, and
    the difference is the whole of what the card claims. The stamp has to
    be **after** the accept, or an automation sharing a slug with one that
    ran last month reads as done the moment it is armed.

    An entity Core has no state for is left exactly as it is. "I could
    not look" and "it has not happened" are different answers, and only
    the second one belongs on a card.
    """
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    # One that fired is asked about again until it is seen to be off: a
    # one-off still switched on runs every time, and the card must say so.
    rows = [r for r in await asyncio.to_thread(intents.listing)
            if r.get("entity_id") and (r.get("status") == "armed" or (
                r.get("status") == "fired" and r.get("still_on", True)))]
    moved = 0
    for row in rows:
        try:
            state = await ha_data.entity_state(row["entity_id"])
        except Exception as exc:  # noqa: BLE001 — one unreadable entity is
            # not a reason to stop asking about the next.
            log.info("could not read %s: %s", row["entity_id"], exc)
            continue
        when = intents.fired_from_state(row, state)
        if when and await asyncio.to_thread(
                intents.mark_fired, row["ts"], when, intents.still_on(state)):
            moved += 1
            log.info("the one-off %s fired",
                     log_safe(row.get("title") or row["ts"]))
    return moved


async def _evaluate_trials(now: float) -> int:
    """Re-grade every running trial against the week so far. Returns how many.

    1.42.0 set `trialling` and a `trial_ends_at` and never looked again,
    so the one step that separates a suggestion from a change reported
    nothing — which from the tab is indistinguishable from a trial that
    is not running. There is no live-event subscription behind this and
    there does not need to be: `shadow.replay` says when the automation
    would have fired over a window the recorder already holds, and
    `routines.load()` says what a person did in it.

    It runs on **every** pass rather than once at the end, because a
    replay costs one history fetch and a card that says *"three days in,
    it would have fired three times and you did the same twice"* is worth
    more than a blank one until Sunday. When the week is up the row stays
    `trialling` with its result attached: ending a trial is a person's
    press, which is the same reason `proposals.record_trial` refuses to.
    """
    import aiohttp  # noqa: PLC0415 — as `_offer_routines` does

    rows = [r for r in await asyncio.to_thread(proposals.listing)
            if r.get("status") == "trialling"]
    if not rows:
        return 0
    tz, _name = await asyncio.to_thread(baselines.house_timezone)
    ledger = await asyncio.to_thread(routines.load)
    person_rows = ledger.get("rows") or []

    graded = 0
    async with aiohttp.ClientSession() as session:
        for row in rows:
            try:
                result = await _trial_result(session, row, person_rows,
                                             now, tz)
            except Exception as exc:  # noqa: BLE001 — a trial is a report;
                # the pass that would have written it is not optional.
                log.warning("could not evaluate the trial on %s: %s",
                            row.get("ts"), exc)
                continue
            if result is None:
                continue
            if await asyncio.to_thread(
                    proposals.record_trial, row["ts"], result):
                graded += 1
    return graded


async def _trial_result(session, row: dict, person_rows: list[dict],
                        now: float, tz) -> dict | None:
    """One trial's report, or None when the row is not one yet.

    The window is the trial's own — from when it started to now, or to
    when it ended, whichever came first. Reading it to `now` past the end
    would go on re-grading a finished week with days it was never
    watching, which is a report that quietly changes after it is read.
    """
    config = row.get("config")
    started = float(row.get("trial_started_at") or 0)
    if not isinstance(config, dict) or not started:
        return None
    end = min(now, float(row.get("trial_ends_at") or now))
    if end <= started:
        return None

    watched = sorted(shadow.entities_watched(config))
    if len(watched) > shadow.MAX_ENTITIES:
        return {"refused": True,
                "error": f"this reads {len(watched)} entities, more than a "
                         "replay can honestly rebuild",
                "window": {"start": int(started), "end": int(end)}}
    history = {}
    if watched:
        history = await shadow.fetch_history(session, watched, started, end)
    return await asyncio.to_thread(
        trials.evaluate, config, history, person_rows, started, end, tz, now)


# The names of the brAIn automations the last checks pass set aside for
# failing while the usage limit refused brAIn's runs (`checks.automations.
# LIMIT_REASON`): the usage-limit fault names them as what it affects.
LIMIT_AFFECTED: list[str] = []
# And the ones the overnight check found failing on the limit's refusals in
# Home Assistant's log (`sre.digest`'s `limit_held`, #2237): kept apart,
# because every checks pass rewrites the list above.
SRE_LIMIT_AFFECTED: list[str] = []


def _note_limit_affected(result: dict, snapshot: dict) -> None:
    """``LIMIT_AFFECTED`` from this pass's withheld trail. Never raises."""
    try:
        from checks import automations as _autos  # noqa: PLC0415
        states = snapshot.get("states") or {}
        names = []
        for row in result.get("withheld") or []:
            if row.get("reason") != _autos.LIMIT_REASON:
                continue
            eid = str(row.get("subject") or "")
            name = str(((states.get(eid) or {}).get("attributes") or {})
                       .get("friendly_name") or "an automation")
            if name not in names:
                names.append(name)
        LIMIT_AFFECTED[:] = names[:6]
    except Exception as exc:  # noqa: BLE001 — a sentence on a fault row
        log.debug("could not note what the usage limit affects: %s", exc)
