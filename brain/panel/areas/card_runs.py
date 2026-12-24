"""Generating a card: what the run is handed, what it answers, and what becomes of it."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time

import atomic_write
import capture
import card_claims
import card_figures
import card_tags
import card_verdict
import checks
import conversations
import engine
import facts_store
import feedback_store
import findings_store
import house
import house_words
import hypotheses
import intents
import journal
import knowledge_store
import numfmt
import personality
import resident
import settings_store
import textclip
import thermal
import triage
import user_categories
from categories import (
    ANALYST_SYSTEM, CARD_SCHEMA, SYSTEM_PROMPT, build_orientation_prompt,
    build_prompt, house_block, inject_styles, memory_excerpt,
)

import areas.card_mirror as card_mirror_area
import areas.cards as cards_area
import areas.closed_text as closed_text_area
import areas.insights as insights_area
import areas.look_context as look_context_area
import areas.loops as loops_area
import areas.notify as notify_area
import areas.prompts as prompts_area
import areas.replies as replies_area
import areas.resident_look as resident_look_area
import areas.schedule as schedule_area
import areas.timed as timed_area
from areas.options import (
    ANALYST_MAX_TURNS, CHARS_PER_TOKEN, MAX_HTML_BYTES, MAX_LIVE_ENTITIES,
    _answer, eff_gather_mode, eff_history_days, eff_model, eff_timeout_s,
    log_safe,
)
from areas.common import (
    _NAMES, _claude, _clean_entity_ids, _clean_strings, _clock_at,
    _clock_style, _house_clock, _read_json, _read_shared_memory, _record_usage,
    _submit_memory, _tok,
)
from areas.jobs import (
    DELETED_RUNS, JOBS, _insight_path, _job_priority, _set_job,
)

log = logging.getLogger("brain")

# What a run is told the house is like, and how much of the document that
# costs. Until 2.2 every reader took `memory_excerpt` — the top 2 KB of
# the document, whatever the run was about — and the card bundle took the
# WHOLE document, which on a house with a real memory sent thirty
# kilobytes of standing facts to a run about one room. The facts store
# is what makes a smaller answer honest: the core facts (the house, the
# people) plus the facts about the entities and areas THIS run is
# reading, with the document's head behind them for the nicknames the
# consolidator keeps there. A fresh install has no facts, and falls back
# to exactly the excerpt it always got.
MEMORY_HEAD_CHARS = 800


def _memory_block(*, entities=(), areas=(), domains=(), query: str = "",
                  head_chars: int = MEMORY_HEAD_CHARS) -> str:
    """The retrieval block for these subjects, over the document's head.

    The entities' own rooms are added here, once, for every caller: a
    fact about a room is filed `area:<id>`, and a run about the lounge
    thermometer that was never handed the lounge never saw it.
    """
    facts = ""
    areas = list(areas or ()) + [a for a in resident_look_area._areas_of(entities)
                                 if a not in (areas or ())]
    try:
        facts = facts_store.retrieval_block(
            entities=entities, areas=areas, domains=domains, query=query)
    except Exception as exc:  # noqa: BLE001 — a store that will not read
        log.debug("facts retrieval failed: %s", exc)   # costs the excerpt
    document = _read_shared_memory()
    if not facts:
        return memory_excerpt(document)
    head = memory_excerpt(document, limit=head_chars)
    if head:
        # One header. The excerpt's own is the same sentence the block
        # opens with, so the document's lines ride under the block's.
        head = head.split("\n", 1)[1] if "\n" in head else ""
    return facts + ("\n" + head if head else "")


async def _search_run(insight_id: str, cat: dict, framing: dict):
    """Give Claude a map of the home and read-only tools, and let it look.

    The cheap path, and the only one that can afford history on a typed
    question. The map is a few hundred characters — domain counts, area
    counts, a handful of anchors — where the snapshot is tens of thousands,
    so what a run costs finally tracks what it actually needed rather than
    being the same number whatever was asked.

    Returns ``(result, cost, sent)``, or ``(None, None, None)`` when the map
    itself could not be collected — the caller then runs the snapshot path,
    which is the floor under every mode. ``sent`` is what the analyst was
    given, handed back rather than re-collected: `capture` files exactly the
    payload this run used, and a second fetch would file a different house.
    """
    import ha_data
    try:
        # The card's domains go in so memory retrieval can find the facts
        # about its kind of device — and the question's words, which
        # `collect_orientation` passes on as the retrieval query.
        orientation = await ha_data.collect_orientation(
            question=framing["question"], domains=cat.get("domains") or ())
    except Exception as exc:  # noqa: BLE001 — a failed map is a fallback, not an error
        log.warning("%s: could not collect the orientation map (%s)", insight_id, exc)
        return None, None, None
    prompt = build_orientation_prompt(cat, orientation, **framing)
    # `entities` is what the run has been GIVEN, and a search run is given
    # none — the spinner says "searching" rather than claiming a number the
    # snapshot path would have meant literally.
    _set_job(insight_id, state="searching", prompt_chars=len(prompt), entities=0)
    log.info("map for %s: %d entities exist across %d domains, %d prompt chars "
             "(~%s tokens in) — searching", insight_id,
             orientation.get("entity_count", 0), len(orientation.get("domains") or {}),
             len(prompt), _tok(len(prompt) // CHARS_PER_TOKEN))
    result = await _claude(
        engine.run_analyst, prompt, ANALYST_SYSTEM, eff_model(),
        eff_timeout_s(), ANALYST_MAX_TURNS, "card",
        job="card", schema=CARD_SCHEMA, priority=_job_priority(insight_id),
    )
    return result, _record_usage(result, insight_id), {
        "gather_mode": "search", "bundle": orientation,
        "prompt_chars": len(prompt)}


async def _snapshot_run(insight_id: str, cat: dict, framing: dict):
    """Post the whole slimmed home in one turn, with no tools at all.

    Deterministic by construction: one prompt, one answer, nothing the model
    can decide to go and read. That is why it is the fallback — a search run
    depends on tools resolving and on the model choosing to stop, and a card
    must still appear when either of those goes wrong.
    """
    import ha_data
    bundle = await ha_data.collect_bundle(
        cat, eff_history_days(), question=framing["question"])
    n_entities = len(bundle.get("entities", []))
    prompt = build_prompt(cat, bundle, **framing)
    # What this run is about to cost, before it costs it. The bundle is the
    # bulk of the prompt but never all of it — memory, the findings block
    # and the previous run ride along — so the bundle's size was an answer
    # to a question nobody asked. The job carries the number too, because a
    # generation is minutes of spinner and "how much of my home did it just
    # send" is the one thing worth knowing during it.
    _set_job(insight_id, state="generating",
             prompt_chars=len(prompt), entities=n_entities)
    log.info("snapshot for %s: %d entities, %d bundle chars, %d prompt chars "
             "(~%s tokens in)", insight_id, n_entities, len(json.dumps(bundle)),
             len(prompt), _tok(len(prompt) // CHARS_PER_TOKEN))
    result = await _claude(
        engine.run_claude, prompt, SYSTEM_PROMPT, eff_model(), eff_timeout_s(),
        source="card", job="card", schema=CARD_SCHEMA,
        priority=_job_priority(insight_id),
    )
    return result, _record_usage(result, insight_id), {
        "gather_mode": "snapshot", "bundle": bundle, "prompt_chars": len(prompt)}


# ---------------------------------------------------------------------------
# What brAIn measured, on its way into a prompt
# ---------------------------------------------------------------------------

async def _house_snapshot(now: float | None = None) -> dict:
    """`house.snapshot()` with the energy figures fetched.

    One helper because four callers need the same payload — the analyst's
    house block, the brief's, the weekly report's and the milestone
    table — and `house.energy_week` caches for an hour, so asking four
    times in a pass costs one statistics query at most.
    """
    import aiohttp  # noqa: PLC0415 — the module has no other need of it

    now = time.time() if now is None else now
    try:
        async with aiohttp.ClientSession() as session:
            week = await house.energy_week(session, now)
    except Exception as exc:  # noqa: BLE001 — one section, not the payload
        # Same rule the aggregate route follows: six measurements and a
        # sentence about the seventh is an answer; a failure here is not
        # a reason for a card to lose the other six.
        log.info("could not read the week's energy for the house block: %s", exc)
        week = None
    return await asyncio.to_thread(house.snapshot, now, week)


async def _current_inputs(cat_id: str, eff: dict) -> dict | None:
    """This card's input fingerprint, right now. None when it cannot be read.

    None rather than a partial answer: `_inputs_change` treats a missing
    fingerprint as "moved", so a card that could not be measured refreshes
    on the interval alone — which is the old behaviour, and the safe
    direction for a gate that cannot see.
    """
    try:
        # Without this card's own rows: see `findings_store.prompt_block`.
        findings_text = await asyncio.to_thread(
            findings_store.prompt_block, (cat_id,))
        snap = await _house_snapshot()
        return await asyncio.to_thread(
            schedule_area._card_inputs, cat_id, eff, findings_text, snap)
    except Exception as exc:  # noqa: BLE001 — accounting, not the run
        log.debug("could not fingerprint %s after its run: %s", cat_id, exc)
        return None


def _because_of(job: dict, question: str | None) -> str:
    """Why this run happened, in one short phrase.

    The scheduler puts its own sentence on the job when it queues one;
    everything else got here because a person pressed something, and
    those two are the only kinds there are.
    """
    said = str((job or {}).get("because") or "").strip()
    if said:
        return said[:200]
    refine = " ".join(str((job or {}).get("refine") or "").split())
    if refine:
        clipped = refine if len(refine) <= 80 else refine[:79].rstrip() + "…"
        return f"you asked for a change: “{clipped}”"
    return "you asked" if question is not None else "you pressed Generate"


async def _house_prompt_block(now: float | None = None) -> str:
    """The 2 KB block, or "" when nothing has been measured yet."""
    try:
        snap = await _house_snapshot(now)
    except Exception as exc:  # noqa: BLE001 — a prompt section, not the run
        log.info("could not build the house block: %s", exc)
        return ""
    return house_block(snap)


# ---------------------------------------------------------------------------
# A card's outdoor inputs, and what it could not read (#1538, #1587)
# ---------------------------------------------------------------------------
#
# A heat card whose weather feed had been down for days came back "worth a
# look", with "check why the <station code> weather feed is unavailable" as
# the household's step: brAIn had the feed's state, another weather entity
# and the house's own outdoor thermometer in hand and handed none of them
# to the run. The run is shown every outdoor source brAIn knows, available
# or not and since when; it names what it still could not read in its typed
# `missing` field, and brAIn — not the run — says that on the card, in its
# own words (`_missing_line`), with no verdict that asks anybody to look.
OUTDOOR_SOURCES_MAX = 6
_OUTDOOR_DOMAINS = frozenset({"climate", "weather"})


def _source_said(eid: str) -> str:
    """A data source as the household reads it (`house_words.source_name`)."""
    return house_words.source_name(eid, _NAMES)


def _since_said(st: dict) -> str:
    ts = checks._util.parse_ts((st or {}).get("last_changed"))
    return f" since {_house_clock(ts)}" if ts else ""


def _outdoor_sources_block(cat: dict, question: str | None) -> str:
    """The OUTDOOR SOURCES block for a card that may compare with the
    weather (a climate card, the overview, an asked card), or "": every
    weather entity and the outdoor thermometers the nightly pass ranked
    (`thermal.rank_outdoor`), each with its state now off the last checks
    pass's read. No new read: what brAIn already holds."""
    domains = set(cat.get("domains") or ())
    if question is None and domains and not domains & _OUTDOOR_DOMAINS:
        return ""
    states = look_context_area._READINGS
    ids = [eid for eid in sorted(states) if eid.startswith("weather.")]
    try:
        store = thermal.load()
    except Exception:  # noqa: BLE001 — no store is no thermometers to add
        store = {}
    ranked = [str(c.get("entity_id") or "") for c in
              store.get("outdoor_candidates") or []
              if isinstance(c, dict) and c.get("eligible")]
    for eid in [str(store.get("outdoor") or "")] + ranked:
        if eid and eid not in ids:
            ids.append(eid)
    lines = []
    for eid in ids[:OUTDOOR_SOURCES_MAX]:
        st = states.get(eid) or {}
        state = str(st.get("state") or "")
        attrs = st.get("attributes") or {}
        if not st:
            said = "not read yet"
        elif state in ("unavailable", "unknown", ""):
            said = "unavailable" + _since_said(st)
        elif eid.startswith("weather."):
            temp = attrs.get("temperature")
            said = (numfmt.temperature(temp, attrs.get("temperature_unit"),
                                       whole=True)
                    if temp is not None else state)
        else:
            said = numfmt.temperature(state, attrs.get("unit_of_measurement"),
                                      whole=True)
        lines.append(f"- {_source_said(eid)} ({eid}): {said}")
    if not lines:
        return ""
    return ("OUTDOOR SOURCES (every outdoor reading brAIn knows here, as it "
            "stands now). When the one a comparison needs is unavailable, "
            "use the next available one and say which; a source none of "
            "these can stand in for goes in `missing`, never in the summary, "
            "a finding or the step:\n" + "\n".join(lines))


def _names_of_sources(eids) -> list[str]:
    """Every way a sentence may name these sources: the id, the friendly
    name, the name brAIn says, and a weather feed's station code."""
    out: list[str] = []
    codes = {v: k for k, v in house_words.station_codes(
        {e: _NAMES.get(e) or "" for e in eids or ()}).items()}
    for eid in eids or ():
        row = _NAMES.get(eid) or {}
        said = _source_said(eid)
        for name in (eid, row.get("name"), said, codes.get(said)):
            if name and str(name) not in out:
                out.append(str(name))
    return out


def _down_feeds_named(text: str) -> list[str]:
    """The weather feeds a sentence names (by id, name or station code)
    that are unavailable now, off the last checks pass's states."""
    if not text:
        return []
    out = []
    for eid, st in look_context_area._READINGS.items():
        if not eid.startswith("weather.") or str(
                (st or {}).get("state") or "") not in ("unavailable", "unknown"):
            continue
        if any(len(n) >= 3 and re.search(r"(?<![\w.])" + re.escape(n)
                                         + r"(?![\w])", text, re.I)
               for n in _names_of_sources([eid])):
            out.append(eid)
    return out


def _missing_line(eids) -> str:
    """brAIn's one sentence for the inputs a card could not read: each by
    the name the household knows it by, and why when brAIn knows (the
    feed's state and since when). "" for none."""
    said = []
    for eid in eids or ():
        st = look_context_area._READINGS.get(eid) or {}
        state = str(st.get("state") or "")
        why = (" (unavailable" + _since_said(st) + ")"
               if st and state in ("unavailable", "unknown", "") else "")
        said.append(_source_said(eid) + why)
    if not said:
        return ""
    names = said[0] if len(said) == 1 else \
        ", ".join(said[:-1]) + " and " + said[-1]
    return f"brAIn could not compare this with {names}."


# ---------------------------------------------------------------------------
# What a card says this house is missing, offered as an automation
# ---------------------------------------------------------------------------
#
# A card could say "the patio light should come on when the back door opens
# after dark" only as prose in its summary, which nothing parses — so the
# improvement the Automations focus and the milestone frame explicitly ask
# for was a dead end, and acting on it meant retyping it into the ask bar.
# The contract has an `opportunities` field now: the sentence the homeowner
# would say to ask for it, and the entities it names. Each one is handed to
# the ask bar's own third verb (`intents.request`), so it is drafted,
# replayed over the recorder, graded against what this household did and
# offered on the Proposals tab exactly as a typed sentence is — one
# implementation of "a rule from a sentence", whichever surface had it.
#
# It is an UNATTENDED producer — a card refreshes on a schedule and the
# authoring run behind each sentence is a Claude run nobody pressed — so it
# answers to the three gates every scheduled run does (`_resident_gate`),
# is capped per card and per day, and never re-offers what the same card
# offered on its previous run. A sentence it did not queue keeps the reason
# on the card, and the card's ⋯ offers to put it in the ask bar instead.
MAX_CARD_OPPORTUNITIES = 2
MAX_CARD_OPPORTUNITY_CHARS = 300
MAX_CARD_OPPORTUNITY_ENTITIES = 8
# A runaway guard, not a budget (`triage.MAX_PER_DAY`'s kind): nine cards
# refreshing on one evening must not become eighteen authoring runs.
CARD_OPPORTUNITIES_PER_DAY = 4
CARD_OPPS_STATE: dict = {"day": "", "count": 0}


def _opportunity_key(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", str(text or "").lower()).split())


def _card_opportunities(raw) -> list[dict]:
    """The model's ``opportunities``, cleaned: a sentence each, real
    entity ids only, deduped, capped. Anything else is dropped."""
    out: list[dict] = []
    if not isinstance(raw, list):
        return out
    seen: set[str] = set()
    for item in raw:
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            continue
        text = " ".join(str(item.get("text") or "").split())
        text = text[:MAX_CARD_OPPORTUNITY_CHARS]
        key = _opportunity_key(text)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append({"text": text, "entities": _clean_entity_ids(
            item.get("entities"), MAX_CARD_OPPORTUNITY_ENTITIES)})
        if len(out) >= MAX_CARD_OPPORTUNITIES:
            break
    return out


def _opportunity_sentence(text: str) -> str:
    """The card's sentence in the shape the ask bar's third verb reads, or
    "" for one that is a question rather than a rule."""
    text = str(text or "").strip()
    if not text or insights_area.INTENT_QUESTION_RE.match(text) or text.endswith("?"):
        return ""
    if insights_area.INTENT_RE.match(text):
        return text
    lowered = text[:1].lower() + text[1:] if text[1:2].islower() else text
    return f"From now on, {lowered}"


async def _offer_card_opportunities(insight_id: str, found: list[dict],
                                    previous=None, *, asked: str = "") -> list[dict]:
    """Queue what this card says the house is missing, behind the gates.

    Returns the card's own record of each: its sentence, its entities,
    whether it was queued, and the reason when it was not — so the card
    can say "offered on Needs you" or "not offered: automatic runs are
    paused" rather than going quiet. Never raises: a card that wrote
    itself must not fail over the automations it suggested.
    """
    if not found:
        return []
    before = {_opportunity_key(o.get("text")) for o in previous or []
              if isinstance(o, dict) and o.get("queued")}
    try:
        why = resident_look_area._resident_gate(settings_store.load())
    except Exception as exc:  # noqa: BLE001 — "I could not tell" holds
        why = f"brAIn could not read its own settings ({exc})"
    day = time.strftime("%Y-%m-%d")
    if CARD_OPPS_STATE["day"] != day:
        CARD_OPPS_STATE.update(day=day, count=0)
    out: list[dict] = []
    for opp in found:
        sentence = _opportunity_sentence(opp.get("text"))
        # `sentence` rides on the row because the card's ⋯ puts it in the
        # ask bar, and the ask bar routes on its opening words: the panel
        # must be handed the shape that routes, not a second copy of the
        # rule that makes it.
        row = {**opp, "sentence": sentence, "queued": False, "why": ""}
        if _opportunity_key(opp.get("text")) in before:
            # Offered when this card last ran; whatever was answered on
            # Proposals then is the answer, and asking again would spend
            # an authoring run to be told so.
            row.update(queued=True, why="offered on an earlier run")
        elif not sentence:
            row["why"] = "it reads as a question rather than a rule"
        elif why:
            row["why"] = why
        elif CARD_OPPS_STATE["count"] >= CARD_OPPORTUNITIES_PER_DAY:
            row["why"] = ("brAIn has already offered "
                          f"{CARD_OPPORTUNITIES_PER_DAY} automations from "
                          "cards today")
        else:
            try:
                # A card a person asked for a change on ("automation_edit")
                # files its rule as theirs; a card's own suggestion stays
                # a card's (`_accepts_at_once`).
                via = (f"{timed_area.ASKED_CARD_VIA}{insight_id}" if asked
                       else f"card:{insight_id}")[:32]
                queued = await asyncio.to_thread(
                    intents.request, sentence, via, typed=asked == "typed")
            except Exception as exc:  # noqa: BLE001
                queued = ""
                row["why"] = f"it could not be queued ({exc})"
            if queued:
                CARD_OPPS_STATE["count"] += 1
                row["queued"] = True
                log.info("card %s offered an automation: %s",
                         log_safe(insight_id), log_safe(sentence))
        out.append(row)
    return out


def _card_label(cat: dict, question: str | None) -> str:
    """What a card's journal line says the run was about, so a fault row
    names the card (`reports._run_subject`): a category's own title, or an
    asked card's question — its title is not known until the run lands."""
    if question is None:
        return str(cat.get("title") or cat.get("id") or "")[:80]
    return textclip.clip(f"“{str(question).strip()}”", 80)


async def _card_knowledge() -> tuple[str, str]:
    """The guesses the household turned down, and brAIn's own name and voice
    (the one stored answer: a card that mentions either quotes this, never a
    model's memory). For the run and for `_prompt_preview` alike."""
    return (knowledge_store.prompt_block(),
            await asyncio.to_thread(personality.identity_line))


async def _generate(insight_id: str) -> None:
    job = JOBS.get(insight_id, {})
    question = job.get("question")
    category = cards_area.resolve_category(insight_id) if question is None else None
    if question is None and category is None:
        _set_job(insight_id, state="error", error="unknown category")
        return
    cat = category or {
        "id": insight_id, "title": "Custom", "icon": "✨",
        "domains": [], "device_classes": [], "history": False, "stats": False,
        "focus": "",
    }
    # The scheduler queues every due card in one tick, and they run one
    # after another: without this, the first card's refusal paused the
    # scheduler while the eight queued behind it each went on to be refused
    # too. A scheduled card still waiting when the account has said "not
    # now" is let go with the hold written where "why did this card stop
    # updating" is read; a press is never held.
    if job.get("scheduled") and cat.get("clarify"):
        # brAIn asked this card's writer a question and has no answer yet:
        # a scheduled run would only ask it again. A press still runs.
        schedule_area.REFRESH_HOLDS[insight_id] = {
            "why": "waiting on an answer to brAIn's question on this card",
            "at": int(time.time())}
        _set_job(insight_id, state="done", error="")
        return
    paused_until = schedule_area._rate_limited_now()
    if job.get("scheduled") and paused_until:
        schedule_area.REFRESH_HOLDS[insight_id] = {
            "why": "the account's usage limit said wait; cards resume at "
                   + _clock_at(paused_until),
            "at": int(time.time())}
        await _refresh_card_figures(insight_id)
        _set_job(insight_id, state="done", error="")
        return
    try:
        _set_job(insight_id, state="collecting", error="")

        # Standing changes asked for on THIS card, whichever kind it is: an
        # asked card that has been refined keeps what it was told on every
        # later regenerate, exactly as a category card keeps its feedback.
        feedback = [f["text"] for f in feedback_store.list_feedback(insight_id)]
        # One press of Refine: the change this run exists to make.
        refine = str(job.get("refine") or "").strip()[:feedback_store.MAX_CHARS]
        # Continuity: what the analyst already knows, and what this card
        # said last time — so runs build on each other instead of looping.
        # An asked card has a last time too once it exists: regenerating or
        # refining one revises it rather than starting from nothing.
        dead_ends, who_line = await _card_knowledge()
        knowledge = f"{dead_ends}\n\n{who_line}".strip()
        previous = None
        previous_opportunities = []
        if question is None or refine or _insight_path(insight_id).exists():
            try:
                prev = json.loads(_insight_path(insight_id).read_text(encoding="utf-8"))
                previous = {k: prev.get(k) for k in
                            ("generated_at", "title", "summary", "highlights", "learned")}
                previous_opportunities = prev.get("opportunities") or []
                # A card saved from a chat answer stays one when it is
                # made again (`from_chat`, #1941).
                if prev.get("from_chat") is True:
                    job = {**job, "from_chat": True}
            except (OSError, ValueError):
                # No previous run to diff against — which is what a first generation
                # for this card looks like.
                pass
        # This card's own live rows, shown apart for the run to answer
        # for: reported again if the data still shows them, cleared below
        # if a successful run was shown one and did not.
        own = findings_store.own_reports(cat["id"])
        framing = dict(question=question, feedback=feedback,
                       hypothesis_budget=hypotheses.budget(),
                       pending=hypotheses.prompt_block(),
                       knowledge=knowledge, previous=previous,
                       findings=findings_store.prompt_block(
                           own=own, figures=True,
                           covers=insights_area._card_covers(cat, previous)),
                       # What brAIn measured. Its own budget (HOUSE_CHARS),
                       # taken from nothing else, and empty on a house
                       # where nothing is ready yet.
                       house=await _house_prompt_block(),
                       refine=refine or None,
                       clock=await asyncio.to_thread(_clock_style),
                       outdoor=await asyncio.to_thread(
                           _outdoor_sources_block, cat, question),
                       others=await asyncio.to_thread(
                           cards_area._other_cards_block, insight_id,
                           insights_area._card_covers(cat, previous, question)))

        result = cost = sent = None
        if eff_gather_mode() == "search":
            result, cost, sent = await _search_run(insight_id, cat, framing)
        if result is not None and _no_fallback(result):
            # The snapshot is the floor under a search that could not FIND
            # its answer — tools that misbehaved, turns that ran out. It
            # is no floor under a search the account or the service
            # refused: a rejected credential, a usage limit and an
            # overloaded API refuse the snapshot exactly the same way, so
            # running it bought a second refusal at the snapshot's price
            # and held the queue for both.
            raise RuntimeError(result.get("error") or "the search run failed")
        if result is None or not result["ok"]:
            # The snapshot path is the floor, not a mode: whatever the setting
            # says, a failed search must still produce a card. It costs more
            # than the search did — which is why the fallback is logged rather
            # than silent, and why a run that keeps falling back is a run
            # worth reading the log about.
            if result is not None:
                log.warning("%s: search run failed (%s) — falling back to the "
                            "full snapshot", insight_id,
                            result.get("error") or "no result")
                journal.record("insight", "fallback",
                               error=result.get("error") or "no result",
                               extra={"id": insight_id, "from": "search",
                                      "to": "snapshot",
                                      "title": _card_label(cat, question)})
            result, cost, sent = await _snapshot_run(insight_id, cat, framing)
        if not result["ok"]:
            raise RuntimeError(result["error"] or "generation failed")
        if insight_id in DELETED_RUNS:
            log.info("insight %s was deleted while it was being made",
                     insight_id)
            return

        _set_job(insight_id, state="parsing")
        obj = _answer(result)
        if not obj or not isinstance(obj.get("html"), str) or not obj.get("title"):
            raise RuntimeError("Claude returned an unparseable insight (no JSON/html)")
        # Cards come only from analyses of the house. A search run whose
        # transcript shows it called no tool read nothing (a chat turn's
        # routing note, "no data needed"), and a reply that says in its
        # typed field that the question is not about the house (either
        # path, the snapshot fallback too, #1135): not a card, however it
        # got here. A transcript that cannot be found proves nothing: an
        # asked reply is then no card only when it holds nothing of the
        # house at all (`_names_the_house`).
        # A reply that filed or offered something is about the house,
        # whatever its flag says: what it filed is not dropped. An answer
        # in words with no tile is still a card (the garage door is shut).
        not_house = (obj.get("about_house") is False
                     and not obj.get("findings")
                     and not obj.get("opportunities"))
        # Whether this run read the house, kept on the card so Reports can
        # tell an analysis from a routing note without reading its words
        # (`card_claims.not_an_insight`): a snapshot run was handed the
        # house; a search run is what its transcript shows it called;
        # unknown (no transcript) is left unsaid.
        gather = str((sent or {}).get("gather_mode") or "")
        # A snapshot run read what its bundle carried: a bundle with no
        # entity in it handed the run nothing of the house, and its card
        # gives no judgement about the house (below).
        reads_house = (bool(((sent or {}).get("bundle") or {}).get("entities"))
                       if gather == "snapshot" else None)
        if not not_house and gather == "search":
            sid = str((result.get("meta") or {}).get("session_id") or "")
            reads = (await asyncio.to_thread(
                conversations.tool_reads, engine.CLAUDE_HOME, sid)
                if sid else None)
            if reads is not None:
                reads_house = not card_claims.read_nothing(
                    reads["tools"], insights_area._ANALYST_READS)
                not_house = not reads_house
            elif question is not None:
                # Nobody can tell what it read: judged by what it holds, as
                # the list judges it, so no card is stored to be hidden.
                not_house = await asyncio.to_thread(
                    insights_area._names_the_house,
                    {**obj, "question": question}) is False
        elif question is not None and reads_house is False:
            # A bundle with nothing of the house in it is nothing read.
            not_house = not (obj.get("findings") or obj.get("opportunities"))
        # A reply that asks back instead of answering (`clarify`, typed):
        # the request was too vague, or not about the house. What it filed
        # or offered is about the house, so such a reply is still a card.
        clarify = ("" if obj.get("findings") or obj.get("opportunities")
                   else " ".join(str(obj.get("clarify") or "").split())[:300])
        if clarify:
            # brAIn as the one narrator of its question, as on a card or
            # a finding (`house_words.self_said`, #2409).
            who = await asyncio.to_thread(personality.identity)
            clarify = house_words.self_said(clarify, who["name"],
                                            who["voice"], keep=True)
        if clarify and question is None and cat.get("user"):
            # A card the household (or brAIn, for them) wrote the focus of:
            # the question is kept ON the card, which stays where it is with
            # no new verdict, until the focus is edited or a run answers.
            await _ask_back(insight_id, clarify)
            return
        if clarify and question is not None and not job.get("from_chat"):
            # An asked question brAIn cannot answer as asked: no card and
            # no verdict, and brAIn's one question is shown where the
            # question was asked (the job's `clarify`, drawn in the asked
            # card's place), never handed to Ask as off-topic (#2409).
            schedule_area.CARD_FAILURES.pop(insight_id, None)
            log.info("insight %s: brAIn asked back instead of making a card",
                     insight_id)
            _set_job(insight_id, state="done", error="", clarify=clarify)
            return
        if clarify:
            not_house = True
        if not_house:
            await _not_a_card(insight_id, question, job)
            return
        # The design system is a stylesheet the card is written against,
        # injected once here rather than re-sent as hex in every prompt.
        html = inject_styles(obj["html"])
        if len(html.encode()) > MAX_HTML_BYTES:
            raise RuntimeError("generated visualization too large")
        highlights = obj.get("highlights")
        if not isinstance(highlights, list):
            highlights = []
        # A tile's usual for this house is drawn where a comparison is
        # (`delta`), so every surface that draws a tile shows it (#1590).
        highlights = [
            {**h, "delta": h["usual"].strip()}
            if isinstance(h, dict) and isinstance(h.get("usual"), str)
            and h["usual"].strip() and not str(h.get("delta") or "").strip()
            else h for h in highlights]
        # The inputs the run could not read from any source (#1587).
        missing = _clean_entity_ids(obj.get("missing"), 8)
        # A weather feed the step sends the household to that is down now
        # is a missing input too, typed or not: its state says so.
        missing += [e for e in _down_feeds_named(str(obj.get("next") or ""))
                    if e not in missing]
        # The counts and hours the card asked brAIn to keep (`figures`):
        # brAIn's own numbers from the history, first among the tiles, so
        # the run's part is what they mean (#1499).
        import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`
        figure_specs = card_figures.clean(obj.get("figures"),
                                          ha_data.is_entity_id)
        if figure_specs:
            highlights = card_figures.merge(
                await _card_figures(figure_specs), highlights)
        # The opening verdict read against the card's own evidence
        # (`card_verdict`): no "fine" over nothing new, no "nothing needs
        # action" over a rise its own figures show, and a scheduled card
        # about nothing at all keeps the card that was there. A press is
        # never held — somebody asked, and the answer is what they get.
        open_rows = insights_area._open_rows_for_verdict(cat["id"])
        verdict = card_verdict.review(
            {**obj, "highlights": highlights, "missing": missing,
             "missing_said": _names_of_sources(missing)}, previous,
            open_rows=open_rows,
            others=await asyncio.to_thread(insights_area._other_card_subjects, insight_id),
            names_in=insights_area._entities_named_in, asked=question is not None)
        # A card that says a problem on the list is already dealt with —
        # in its `fixed` field or in words — has that row's own check
        # asked again, so the row clears or is reworded by the rule that
        # filed it rather than standing beside a card that contradicts it.
        # Whether the card was kept or not: what it read is the same.
        insights_area._spawn_fixed_rechecks(verdict.get("fixed") or (), insight_id)
        if verdict["hold"] and job.get("scheduled") and previous:
            # The kept card now stands for a quiet house, so Reports folds
            # it into its "All quiet" line rather than giving it a card.
            await _keep_previous_card(insight_id, cat, question, quiet=True)
            schedule_area.REFRESH_HOLDS[insight_id] = {"why": verdict["hold"],
                                         "at": int(time.time())}
            schedule_area.CARD_FAILURES.pop(insight_id, None)
            _set_job(insight_id, state="done", error="")
            log.info("insight %s: %s", insight_id, verdict["hold"])
            return
        # A report saved from a chat answer (#1941) is that answer, under
        # the title its run wrote: no house verdict is read into it, no
        # lead is rewritten round one, and it never folds into the "All
        # quiet" line, where its first sentence sat as a stray line about
        # a conversation rather than the house.
        from_chat = job.get("from_chat") is True
        if from_chat:
            verdict = {**verdict, "changed": [],
                       "obj": {k: v for k, v in verdict["obj"].items()
                               if k not in ("verdict", "blind", "next")}}
        if verdict["changed"]:
            log.info("insight %s: lead rewritten (%s)", insight_id,
                     ", ".join(verdict["changed"]))
            obj = {**obj, **{k: verdict["obj"][k] for k in
                             ("title", "summary", "highlights")
                             if k in verdict["obj"]}}
            highlights = obj["highlights"] if isinstance(
                obj.get("highlights"), list) else highlights
        # A headline that is a blind spot or a non-event (`card_claims`):
        # stored, since somebody pressed for it, and folded.
        blind = bool(verdict["obj"].get("blind")
                     or verdict["hold"] == card_claims.BLIND_WHY)
        # brAIn as the one narrator of its own card, and its voice the
        # stored answer (`house_words.self_said`), as on a finding.
        who = await asyncio.to_thread(personality.identity)
        said = {k: house_words.self_said(str(obj.get(k) or ""), who["name"],
                                         who["voice"], keep=k == "title")
                for k in ("title", "summary")}
        if any(said[k] != str(obj.get(k) or "") for k in said):
            obj = {**obj, **said}
        # The one judgement, read off the reply's field or its own first
        # sentence (`card_verdict.review`), and absent where there is none.
        card_judgement = card_verdict.clean_verdict(
            verdict["obj"].get("verdict"))
        if reads_house is False:
            # Nothing of the house was read: no judgement about the house,
            # "all fine" least of all.
            card_judgement = None
        elif card_judgement == card_verdict.FINE and reads_house is not True:
            # "All fine" says a check ran. A run whose reads nobody can
            # tell (its transcript not found) has not shown one did (#2495).
            card_judgement = None
        quiet_card = card_verdict.quiet_now(
            {**obj, "highlights": highlights}, previous, card_judgement) \
            and not from_chat
        # What brAIn could not check, in its own one sentence: the inputs
        # the run named, else that there was nothing to compare with.
        not_checked = ""
        if verdict.get("unchecked"):
            not_checked = (_missing_line(missing)
                           or card_verdict.NO_COMPARISON)
        # Hypotheses, not open questions. propose() enforces the cap and the
        # never-twice rule in code — the prompt states the budget, but a model
        # that ignores it must not be able to grow the queue anyway.
        #
        # The queue is where they stay. A card used to carry a copy of every
        # claim it raised and render yes/no under the chart, which put the
        # same three decisions on the card, in the Memory tab and nowhere
        # that counted them — three surfaces, one of which you had to
        # scroll a visualization to find. They are decisions, and decisions
        # are the Findings tab's job; the card reports, and that is all.
        accepted = 0
        guessed = hypotheses.guesses(obj.get("hypotheses"))
        for guess in guessed:
            if hypotheses.propose(guess["ask"], cat["id"],
                                  fact=guess["fact"]) is None:
                log.info("dropping hypothesis (known, no statement, or queue full): %s",
                         guess["ask"])
                continue
            accepted += 1
        learned = _clean_strings(obj.get("learned"), 3, 500)
        # Findings are a work list, not part of the card: what this run
        # reported lives in the store, which is the one place that knows
        # whether it has since been fixed or dismissed. Storing a copy on
        # the card would be a snapshot guaranteed to go stale.
        # The run id is Claude Code's own session id for this invocation —
        # already minted, already claimed in `run_sources`, already on the
        # journal line. Carrying it onto the row is what lets an ENDING be
        # joined back to the prompt that earned it, which is the label half
        # of the corpus. A run whose CLI returned no session id simply has
        # no id here, and nothing downstream pretends otherwise.
        run_id = capture.run_id_from(result.get("meta") or {})
        model_findings = notify_area._model_findings(obj.get("findings"))
        # A device the card names as offline is a finding too, or links one.
        model_findings += await insights_area._card_device_faults(obj, model_findings)
        # What the household already turned down is not filed again under
        # new words: the prompt says so, and this is the half that does not
        # depend on the run having read it (`findings_store.turned_down`).
        kept_findings = []
        for f in model_findings:
            if findings_store.turned_down(str(f.get("text") or ""),
                                          [f.get("entity_id")]):
                log.info("%s: dropping a finding the household turned "
                         "down: %s", insight_id, f.get("text"))
                continue
            # "It is idle" about a machine an automation starts on a
            # threshold its sensor is not past: the rule working (#558).
            waits = resident.not_due(f, look_context_area._DRIVEN_BY, look_context_area._live_reading,
                                     look_context_area._DRIVEN_ALIASES, look_context_area._unit_of)
            if waits:
                log.info("%s: dropping a finding about a machine that is "
                         "not due to run: %s", insight_id, waits)
                continue
            # A temperature in a unit the house does not use (#2046), as
            # the Resident's cases are held to it; never a leak, smoke,
            # lock, alarm, critical or protected row.
            foreign = ""
            if not findings_store.not_news_floor(f):
                f, foreign = resident.settle_readings(
                    f, resident.case_readings(f, look_context_area._recorded_reading, look_context_area._declared_unit),
                    numfmt.house_unit())
                foreign = foreign or resident.foreign_temperature(
                    f, numfmt.house_unit())
            if foreign:
                log.info("%s: dropping a finding in a unit the house does "
                         "not use: %s", insight_id, foreign)
                continue
            kept_findings.append(f)
        model_findings = kept_findings
        # Gated like every other producer. This run read the house — and
        # it was asked to write a card, not to decide whether what it
        # noticed on the way past belongs on a list of decisions, which
        # are two different jobs and only one of them has been done here.
        # Nothing is announced from this call site any more: a `triaging`
        # row must not ring a phone, and the drain announces what it puts
        # on the list.
        tags = card_tags.clean_tags(_clean_strings(obj.get("tags"), 4, 24))
        # An asked card's findings are filed under the CARD — its title,
        # else what its eyebrow says it is about — never the synthetic
        # category's "Custom", which named nothing anybody could find.
        filed_under = (cat.get("title", "Insight") if question is None
                       else prompts_area._asked_title(str(obj.get("title") or ""), tags))
        filed = findings_store.add_many(triage.gate([
            {**f, "source": cat["id"], "source_title": filed_under,
             "run_id": run_id}
            for f in model_findings]))
        # And what it was shown as its own and did not report again: the
        # data no longer shows it, so it leaves the list the way a check's
        # row does (`clear_resolved`) — no memory line, no ledger entry.
        # Only here, after a run that answered: a failed one raised above.
        if own:
            cleared = findings_store.clear_unreported(
                cat["id"], [r["ts"] for r in own],
                {findings_store.normalize(str(f.get("text") or ""))
                 for f in model_findings},
                {str(f.get("entity_id") or "") for f in model_findings})
            if cleared:
                log.info("%s: %d finding(s) it no longer reports cleared",
                         insight_id, len(cleared))
        suggested = []
        for opp in _card_opportunities(obj.get("opportunities")):
            if findings_store.turned_down(opp.get("text") or "",
                                          opp.get("entities") or ()):
                log.info("%s: dropping a suggestion the household turned "
                         "down: %s", insight_id, opp.get("text"))
                continue
            suggested.append(opp)
        opportunities = await _offer_card_opportunities(
            insight_id, suggested, previous_opportunities,
            asked=str(job.get("asked_change") or ""))
        insight = {
            "id": insight_id,
            "category": cat["id"] if question is None else "custom",
            "icon": cat.get("icon", "✨"),
            "category_title": cat.get("title", "Custom"),
            "question": question,
            "title": str(obj.get("title", ""))[:120],
            # concise contract: summaries are 1-2 sentences — a long one is
            # a model miss, so a hard cap keeps cards scannable regardless
            "summary": str(obj.get("summary", ""))[:600],
            "highlights": highlights[:6],
            "learned": learned,
            "tags": tags,
            # Drawn as ONE chip; the prose no longer says it.
            "verdict": card_judgement,
            # What to do when it is not all fine (`card_verdict.next_step`).
            **({"next": verdict["obj"]["next"]}
               if verdict["obj"].get("next") else {}),
            # All fine about nothing that changed: Reports folds it into
            # its "All quiet" line rather than a card of its own.
            "quiet": (bool(quiet_card) or blind) and not not_checked
                     and not from_chat,
            **({"from_chat": True} if from_chat else {}),
            **({"blind": True} if blind else {}),
            **({"unchecked": not_checked} if not_checked else {}),
            **({"missing": missing} if missing else {}),
            **({"gather": gather} if gather else {}),
            **({"reads_house": reads_house} if reads_house is not None else {}),
            "focus_used": cat.get("focus", "") if question is None else "",
            # The entities whose CURRENT state the visualization wants,
            # so a card about something happening now stops being frozen
            # at the moment it was generated. Validated here and kept on
            # the card, which is what makes it the ONLY thing the live
            # route will serve for this card: the list is fixed when the
            # card is written, so a stored `html` cannot later ask the
            # panel for an entity its author never declared.
            "live": _clean_entity_ids(obj.get("live"), MAX_LIVE_ENTITIES),
            **({"figures": figure_specs,
                "figures_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
               if figure_specs else {}),
            # What it says this house is missing, and whether each was
            # offered on Proposals (see `_offer_card_opportunities`).
            "opportunities": opportunities,
            "html": html,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            # Why this run happened, in the words the person who reads
            # the card would use. A card that cannot say why it is here
            # is a card that reads as a timer going off — which for two
            # releases is exactly what it was.
            "made_because": _because_of(job, question),
            # `cost` is derived once, here, and stored — not recomputed in the
            # panel from `usage`. Which fields count against a session window
            # (and that a cache read does not) is a rule usage_store owns; a
            # second copy of it in JavaScript is a second answer waiting to
            # drift from the one the budget actually uses.
            "meta": {**result.get("meta", {}), "cost": cost},
        }
        if question is None and not from_chat:
            # Less what the household has closed, whatever the prompt was
            # told. A card somebody asked for is the answer to their question.
            insight = await closed_text_area.clean_card(
                insight, title=cat.get("title", "Insight"),
                priority=_job_priority(insight_id))
            learned = insight["learned"]
        # Learn the durable discoveries: store NEW ones in our own knowledge
        # base (dedup by content) and hand those on to the home's shared
        # memory. Already-known ones are silently swallowed — the model was
        # told not to repeat them, this enforces it.
        learned_now = 0
        for fact in learned:
            _, created = knowledge_store.add_fact(
                fact, source="insights", category=cat["id"])
            if created:
                # With the run that learned it, so "See the run" on the
                # Knowledge tab opens the card's own conversation.
                # A card run's own discovery: Knowledge keeps it with what
                # brAIn keeps by itself, not with what it was taught (#1565).
                await _submit_memory(fact, run_id=run_id or "", record=True)
                learned_now += 1
        # What the next run will be compared against. Taken AFTER the run
        # rather than before it: the question the gate asks is "has
        # anything moved since this card was made", and a fingerprint
        # from before a run that itself filed findings would answer it
        # about the wrong instant. And after this card's own learned facts
        # have reached the facts store, for the same reason: they are what
        # the run said, not something that happened to the house since.
        if question is None:
            if learned_now:
                await asyncio.to_thread(resident_look_area._ingest_facts)
            fingerprint = await _current_inputs(cat["id"], cat)
            if fingerprint:
                insight["inputs_fingerprint"] = fingerprint
        if insight_id in DELETED_RUNS:
            return
        cards_area.save_insight(insight)
        # What was sent, what came back, and — later, when somebody ends one
        # of the findings above — what they made of it. Off unless somebody
        # switched it on in ⚙, redacted on the way in, and never leaving
        # /data until a person exports it.
        if settings_store.load().get("capture") and run_id and sent:
            await asyncio.to_thread(
                capture.record, run_id,
                source="ask" if question is not None else "card",
                category=insight["category"], question=question or "",
                model=str(result.get("meta", {}).get("model")
                          or eff_model() or ""),
                gather_mode=sent["gather_mode"],
                prompt_chars=sent["prompt_chars"], bundle=sent["bundle"],
                # The card's findings and what it learned, plus the fields a
                # person reads. Never the `html`: that is a rendered
                # visualization of up to 200 KB, and what a corpus scores is
                # the findings.
                reply={"title": insight["title"], "summary": insight["summary"],
                       "highlights": insight["highlights"], "learned": learned,
                       "findings": model_findings,
                       "hypotheses": [g["ask"] for g in guessed],
                       "tags": tags, "html_bytes": len(html.encode())},
                tokens=cost or {})
        schedule_area.CARD_FAILURES.pop(insight_id, None)
        if cat.get("clarify"):
            # A card made answers brAIn's question back.
            await asyncio.to_thread(user_categories.set_clarify,
                                    insight_id, "")
        _set_job(insight_id, state="done", error="")
        log.info("insight %s generated (%s)%s%s", insight_id, insight["title"],
                 f", {len(filed)} new finding(s)" if filed else "",
                 f", {accepted} hypothesis(es) queued" if accepted else "")
    except Exception as exc:  # noqa: BLE001 — job errors surface in the UI
        if loops_area._cancel_requested():
            # The app is closing and the cancel arrived dressed as this
            # exception (`_cancel_requested`): not a failed card, so no
            # journal row, no problem report and no backoff.
            raise asyncio.CancelledError from exc
        log.warning("insight %s failed: %s", insight_id, exc)
        journal.record("insight", journal.classify({"ok": False, "error": str(exc)}),
                       error=str(exc), extra={"id": insight_id,
                                              "title": _card_label(cat, question)})
        # The scheduler backs off from this card until a run succeeds.
        schedule_area._note_card_failure(insight_id, str(exc))
        # The figures brAIn counts itself do not wait for the model.
        await _refresh_card_figures(insight_id)
        _set_job(insight_id, state="error", error=str(exc)[:500])


async def _card_figures(specs: list[dict], now: float | None = None) -> list[dict]:
    """A card's `figures` counted off Home Assistant's history over the
    last week (`card_figures`). One history read for all of them; a read
    that fails gives no tiles rather than zeros."""
    import datetime as dt  # noqa: PLC0415 — one call per card

    import aiohttp

    import ha_data
    if not specs:
        return []
    now = time.time() if now is None else float(now)
    end = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    start = end - dt.timedelta(days=card_figures.WINDOW_DAYS)
    ids = list(dict.fromkeys(s["entity_id"] for s in specs))
    attrs = any(s.get("attribute") for s in specs)
    try:
        async with aiohttp.ClientSession() as session:
            raw = await ha_data._rest_get(
                session, ha_data.history_path(start), timeout=60,
                params=ha_data.history_params(ids, end, minimal=not attrs,
                                              no_attributes=not attrs,
                                              attribute_changes=attrs))
    except Exception as exc:  # noqa: BLE001 — no tiles, never a failed card
        log.info("card figures: history not read: %s", exc)
        return []
    return card_figures.tiles(specs, ha_data.series_by_entity(raw), now)


async def _refresh_card_figures(insight_id: str) -> None:
    """A run of this card did not land: the stored card's own figures are
    counted again, so its numbers are this week's whatever the model did.
    The prose stays the last run's; `figures_at` says when the tiles were
    counted. Never raises."""
    try:
        path = _insight_path(insight_id)
        card = _read_json(path)
        specs = card.get("figures") if isinstance(card, dict) else None
        if not specs:
            return
        computed = await _card_figures(specs)
        if not computed or not path.exists():
            return  # nothing to say, or deleted while it was counted
        card["highlights"] = card_figures.merge(computed, card.get("highlights"))
        card["figures_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        await asyncio.to_thread(atomic_write.write_json, path, card)
        await asyncio.to_thread(card_mirror_area._mirror_card, card)
    except Exception as exc:  # noqa: BLE001
        log.info("card %s: figures not refreshed: %s", insight_id, exc)


async def _keep_previous_card(insight_id: str, cat: dict,
                              question: str | None,
                              quiet: bool = False) -> None:
    """A run that had nothing to say leaves the stored card as it was, and
    says when it looked (`checked_at`), so the scheduler counts its age
    from the look and not from the card — otherwise the next tick would
    queue the same run again — and takes the fingerprint of now, so
    `changed` mode waits for something to move. `generated_at` is left
    alone: the foot's "Updated" is about the card a person reads."""
    path = _insight_path(insight_id)
    card = _read_json(path)
    if not isinstance(card, dict):
        return
    card["checked_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    if quiet:
        card["quiet"] = True
    if question is None:
        fingerprint = await _current_inputs(cat["id"], cat)
        if fingerprint:
            card["inputs_fingerprint"] = fingerprint
    if not path.exists():
        return  # deleted while it was read
    try:
        await asyncio.to_thread(atomic_write.write_json, path, card)
    except OSError as exc:
        log.warning("could not stamp %s as checked: %s", insight_id, exc)


def _due_stamp(card: dict | None) -> str:
    """When a stored card was last made OR last looked at and kept,
    whichever is later — the age the scheduler counts from. Both are the
    same ISO shape, so the later is the larger string."""
    card = card or {}
    return max(str(card.get("generated_at") or ""),
               str(card.get("checked_at") or ""))


async def _ask_back(insight_id: str, clarify: str) -> None:
    """A household-written card whose run asked back (`clarify`) instead
    of answering from the house: the question is stored on the card
    (`user_categories.set_clarify`), so every page draws it in place, and
    the card is never deleted or given a verdict — a card it already had
    stays as it was. Cleared when the focus or name is edited, or a run
    makes a card. The job carries it too, for the page that pressed Create."""
    await asyncio.to_thread(user_categories.set_clarify, insight_id, clarify)
    schedule_area.CARD_FAILURES.pop(insight_id, None)
    log.info("insight %s: brAIn asked back instead of making a card",
             insight_id)
    _set_job(insight_id, state="done", error="", clarify=clarify)


# What an asked question's place says when its run gave no card and Ask did
# not open to answer it: the job's `unanswered`, beside what was asked.
UNANSWERED = ("brAIn could not answer this from the house, so it made no "
              "card, and Ask did not open to answer it there.")


async def _not_a_card(insight_id: str, question, job: dict) -> None:
    """A run that read nothing of the house, or said in its typed field
    that the question is not about it: no card and no card-shaped error
    box (#1083, #1135).

    An asked question is answered where conversations are, in Ask: a new
    chat starts with it, and the job ends done with no card, carrying the
    chat's key so the panel can say where the answer went. One that came
    FROM the chat (Save as report) already has its answer there. When the
    chat cannot be started there is still no card: the job carries one
    sentence saying so (`UNANSWERED`), drawn where the question was asked
    with a press that asks it in Ask again. A category card is not
    a fault of brAIn's either: no journal row (the paid run is already in
    the usage figures), and the backoff keeps a scheduled card from asking
    again at once."""
    if question is None:
        log.info("insight %s: %s", insight_id, card_claims.NOT_FROM_HOUSE_WHY)
        schedule_area._note_card_failure(insight_id, card_claims.NOT_FROM_HOUSE_WHY)
        _set_job(insight_id, state="error",
                 error=card_claims.NOT_FROM_HOUSE_WHY)
        return
    to_chat = "from_chat" if job.get("from_chat") else ""
    if not to_chat:
        try:
            opened = await replies_area._ask_in_chat(
                str(question), {},
                title=replies_area._ask_title({"title": question}))
            to_chat = str(opened.get("key") or "")
        except Exception as exc:  # noqa: BLE001 — said in the card's place
            log.warning("insight %s: could not hand the question to Ask: %s",
                        insight_id, exc)
    log.info("insight %s: %s; %s", insight_id, card_claims.NOT_FROM_HOUSE_WHY,
             "answered in Ask" if to_chat else "not answered")
    schedule_area.CARD_FAILURES.pop(insight_id, None)
    _set_job(insight_id, state="done", error="", to_chat=to_chat,
             unanswered="" if to_chat else UNANSWERED)


def _no_fallback(result: dict) -> bool:
    """Did a search run fail in a way the snapshot would fail too?"""
    if result.get("ok"):
        return False
    if engine.overloaded(result):
        return True
    return journal.classify(result) in ("auth", "rate_limited")
