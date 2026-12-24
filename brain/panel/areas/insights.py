"""Insight cards over HTTP: listing, running, renaming, deleting, history."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import time
from pathlib import Path

from aiohttp import web

import atomic_write
import card_claims
import card_tags
import card_verdict
import checks
import conversations
import engine
import facts_store
import feedback_store
import findings_store
import intents
import knowledge_store
import onboarding
import prompt_store
import user_categories
from categories import get_category, refresh_styles

import areas.card_mirror as card_mirror_area
import areas.cards as cards_area
import areas.fixes as fixes_area
import areas.offers as offers_area
import areas.prompts as prompts_area
import areas.replies as replies_area
import areas.schedule as schedule_area
import areas.timed as timed_area
from areas.options import LIVE_POLL_S, MAX_LIVE_ENTITIES, eff_gather_mode
from areas.common import (
    _ENTITY_IN_TEXT_RE, _NAMES, _clean_entity_ids, _house_clock, _read_json,
    _submit_memory,
)
from areas.jobs import (
    JOBS, _STAMP_RE, _forget_job, _history_dir, _insight_path, _job_active,
    _under,
)

log = logging.getLogger("brain")


def _shares_subject(card: dict, covers: dict | None) -> bool:
    """Whether another card is about a device or system this card covers:
    an entity this card named, a device one of them belongs to, or — for a
    card that has domains — one of its domains or device classes."""
    if not covers:
        return False
    theirs = set(_card_entities(card))
    if not theirs:
        return False
    mine = set(covers.get("entities") or ())
    if theirs & mine:
        return True
    if _devices_of(theirs) & _devices_of(mine):
        return True
    domains = set(covers.get("domains") or ())
    if not domains:
        return False
    classes = set(covers.get("classes") or ())
    for eid in theirs:
        if eid.split(".", 1)[0] in domains:
            return True
        if (_NAMES.get(eid) or {}).get("class") in classes:
            return True
    return False


def _open_rows_for_verdict(source: str) -> list[dict]:
    """Every live finding another producer filed, with its device's name:
    what `card_verdict` reads a card's "fine" against."""
    out = []
    for f in findings_store.list_all("live"):
        if f.get("source") == source or not f.get("entity_id"):
            continue
        eid = str(f["entity_id"])
        out.append({"text": f.get("text") or "", "entity_id": eid,
                    "name": (_NAMES.get(eid) or {}).get("name") or "",
                    # Its figures, so a card counting the same thing
                    # differently is caught (`card_verdict.disagreeing_row`),
                    # and where it came from, so a card that says it is
                    # fixed can have the row's own check asked again.
                    "detail": f.get("detail") or "",
                    "source": f.get("source") or "", "ts": f.get("ts")})
    return out


_NAMED_PATTERN: list = [None, None, {}]


def _named_entities(texts: list[str]) -> list[str]:
    """The entities ``texts`` name by the name they go by (`_NAMES`): names
    of two words or more, whole words, longest first, so "Hall light" is
    not read inside "Hall light switch" and a room's one word names
    nothing."""
    key = (len(_NAMES), tuple(list(_NAMES)[:8]))
    if _NAMED_PATTERN[0] != key:
        by_name: dict[str, str] = {}
        for eid, row in _NAMES.items():
            name = str((row or {}).get("name") or "").strip()
            if len(name.split()) >= 2 and len(name) >= 6:
                by_name.setdefault(name.lower(), eid)
        names = sorted(by_name, key=len, reverse=True)
        _NAMED_PATTERN[:] = [key, re.compile(
            r"(?<![\w])(" + "|".join(re.escape(n) for n in names) + r")(?![\w])",
            re.I) if names else None, by_name]
    pattern, by_name = _NAMED_PATTERN[1], _NAMED_PATTERN[2]
    out: list[str] = []
    if pattern is None:
        return out
    for text in texts:
        for m in pattern.finditer(text or ""):
            eid = by_name.get(m.group(1).lower())
            if eid and eid not in out:
                out.append(eid)
    return out


async def _card_states() -> dict:
    """Home Assistant's states now, ``{}`` when it does not answer: what
    `_card_device_faults` reads a card's devices against."""
    import aiohttp  # noqa: PLC0415
    import ha_data  # noqa: PLC0415
    try:
        async with aiohttp.ClientSession() as session:
            raw = await ha_data._rest_get(session, "/states", timeout=30)
    except Exception as exc:  # noqa: BLE001 — could not look files nothing
        log.debug("card states unread: %s", exc)
        return {}
    return {s["entity_id"]: s for s in raw or []
            if isinstance(s, dict) and s.get("entity_id")}


# How long a device the card names has to have been unavailable before the
# card files it: a reboot is not a fault.
CARD_FAULT_MIN_S = 3600
CARD_FAULT_FIX = ("Check that it has power and is within reach of the hub "
                  "or Wi-Fi it uses, then reload what it reports through in "
                  "Settings > Devices & services.")


async def _card_device_faults(obj: dict, filed: list[dict]) -> list[dict]:
    """Findings for the devices a card names that are offline and on no
    list yet.

    A card that says a lock has been offline since Saturday is a card
    about a fault the Findings tab never heard of. Every entity the card
    names (by id or by name) that Home Assistant reports unavailable for
    at least `CARD_FAULT_MIN_S` either has a live finding already — the
    card links it, `_card_entities` — or gets one here, filed with the
    card's own findings through `triage.gate`. Never a reading, never
    something the card's reply already filed.
    """
    texts = [str(obj.get("title") or ""), str(obj.get("summary") or "")]
    for h in obj.get("highlights") or []:
        if isinstance(h, dict):
            texts += [str(h.get(k) or "") for k in ("label", "value", "delta")]
    named = _card_entities({"title": texts[0], "summary": " ".join(texts[1:])})
    if not named:
        return []
    states = await _card_states()
    if not states:
        return []
    covered = {str(f.get("entity_id") or "") for f in filed}
    covered |= {str(f.get("entity_id") or "")
                for f in findings_store.list_all("live")}
    now = time.time()
    out = []
    for eid in named:
        st = states.get(eid) or {}
        if eid in covered or st.get("state") != "unavailable":
            continue
        since = checks._util.parse_ts(st.get("last_changed"))
        if since is None or now - since < CARD_FAULT_MIN_S:
            continue
        name = (_NAMES.get(eid) or {}).get("name") or eid
        day = now - since >= 86400
        out.append({
            "text": (f"{name} has been unavailable for more than a day" if day
                     else f"{name} is unavailable"),
            # The house's one clock, with the day (`numfmt.moment`, #2497).
            "detail": f"Unavailable since {_house_clock(since)}.",
            "fix": CARD_FAULT_FIX, "severity": "serious", "fixable": False,
            "entity_id": eid})
    return out


def _card_covers(cat: dict, previous: dict | None,
                 question: str | None = None) -> dict:
    """What a card is about, for the live rows its prompt shows first
    (`findings_store.prompt_block`'s ``covers``): its domains, its device
    classes, and the entities its last version named. An asked card has no
    domains, which covers everything; the entities its question names are
    what it is about the first time it runs."""
    entities = _card_entities(previous or {})
    for eid in _card_entities({"summary": question or ""}):
        if eid not in entities:
            entities.append(eid)
    return {"domains": list(cat.get("domains") or ()),
            "classes": list(cat.get("device_classes") or ()),
            "entities": entities}


def _devices_of(entities) -> set[str]:
    """The devices a set of entities belongs to, off the last checks pass."""
    out = set()
    for eid in entities or ():
        device = (_NAMES.get(eid) or {}).get("device")
        if device:
            out.add(str(device))
    return out


def _entities_named_in(text: str) -> set[str]:
    """The entities a sentence names, by id or by name (`_card_entities`'s
    reading, for `card_verdict`)."""
    return set(_card_entities({"summary": text or ""}))


def _other_card_subjects(insight_id: str) -> list[set]:
    """Every other stored card's entities, devices included as a marker:
    what `card_verdict` reads a lead sentence against."""
    try:
        cards = cards_area.load_insights()
    except Exception:  # noqa: BLE001 — nothing to compare is no rewrite
        return []
    out = []
    for card in cards:
        if isinstance(card, dict) and card.get("id") != insight_id:
            ents = set(_card_entities(card))
            if ents:
                out.append(ents)
    return out


def _card_subject(card: dict) -> tuple[set, set]:
    """`(entities, devices)` a stored card is about."""
    ents = set(_card_entities(card))
    return ents, _devices_of(ents)


def _superseded(cards: list[dict]) -> dict[str, str]:
    """`{older card id: newer card id}` for every card whose whole subject a
    newer card covers: each entity it names is one the newer card names, or
    belongs to a device the newer card names. A heat card and an older air
    handler card about the same heat pump are one story; the older is
    folded under the newer rather than read as current beside it."""
    subjects = []
    for card in cards:
        if not isinstance(card, dict) or not card.get("id") \
                or not card.get("generated_at"):
            continue
        ents, devs = _card_subject(card)
        if ents:
            subjects.append((str(card["generated_at"]), str(card["id"]),
                             ents, devs))
    subjects.sort(reverse=True)  # newest first
    out: dict[str, str] = {}
    for i, (made, cid, ents, _devs) in enumerate(subjects):
        for newer_made, newer_id, newer_ents, newer_devs in subjects[:i]:
            if newer_made <= made:
                continue
            if all(e in newer_ents or ((_NAMES.get(e) or {}).get("device")
                                       in newer_devs)
                   for e in ents):
                out[cid] = newer_id
                break
    return out


# Answers to "is this fixed" a card started, held so the loop keeps them.
_CARD_RECHECKS: set = set()


def _spawn_fixed_rechecks(rows, insight_id: str) -> None:
    """Ask the check behind each open row a card says is already fixed.

    Only a house check's row has a rule to ask (`_rerun_check`), and that
    rule is what clears or rewords the row: the card's word alone never
    ends a finding. Each source once per card run."""
    sources = []
    for row in rows or ():
        source = str((row or {}).get("source") or "")
        if source.startswith("check:") and source not in sources:
            sources.append(source)
    for source in sources:
        async def later(src=source) -> None:
            try:
                answer = await fixes_area._rerun_check(src)
                log.info("insight %s said a problem was fixed; %s asked "
                         "again: %s", insight_id, src,
                         "checked" if answer.get("checked")
                         else answer.get("why"))
            except Exception as exc:  # noqa: BLE001 — a recheck, not the card
                log.debug("could not recheck %s: %s", src, exc)
        try:
            task = asyncio.get_running_loop().create_task(later())
        except RuntimeError:
            return
        _CARD_RECHECKS.add(task)
        task.add_done_callback(_CARD_RECHECKS.discard)


def _card_entities(insight: dict) -> list[str]:
    """The entity ids a stored card NAMES: its live list, and every id in
    the words it shows (title, summary, tiles, what it learned).

    Derived at read time from what is already stored, so the panel can
    join a report to an open finding about the same thing — the two used
    to tell one story twice with nothing between them. Never the `html`:
    a visualization's script is full of ids nobody reads as a claim. Ids
    are kept only if entity-shaped (not a decimal, not `automations.yaml`)
    and, once a checks pass has named the house, only if the house has
    them — a word that merely looks like an id must not link two things.
    """
    texts = [str(insight.get("title") or ""), str(insight.get("summary") or "")]
    for h in insight.get("highlights") or []:
        if isinstance(h, dict):
            texts += [str(h.get(k) or "") for k in ("label", "value", "delta")]
    texts += [str(x) for x in insight.get("learned") or [] if isinstance(x, str)]
    # The live list was validated when the card was written; it stands.
    out = [e for e in insight.get("live") or []
           if isinstance(e, str) and facts_store.entity_shaped(e)]
    # And what it names by name, which is how a card is told to name
    # things: a lock the card calls "Front door lock" is the lock.
    for eid in _named_entities(texts):
        if eid not in out:
            out.append(eid)
    known = _NAMES
    for text in texts:
        for m in _ENTITY_IN_TEXT_RE.finditer(text):
            eid = m.group(0)
            if eid in out or not facts_store.entity_shaped(eid):
                continue
            if known and eid not in known:
                continue
            out.append(eid)
    return out


# The bare names of the analyst's house reads (`card_claims.read_nothing`).
_ANALYST_READS = frozenset(t.rsplit("__", 1)[-1] for t in engine.ANALYST_TOOLS)
# A stored card's own run, read once per session id: whether its transcript
# shows a house read (True/False), or None when it cannot be found.
_CARD_RUN_READS: dict[str, bool | None] = {}


def _card_run_reads(card: dict) -> bool | None:
    """Whether a stored card's run read the house: the card's own typed
    `reads_house` when its run recorded it, else — for a card stored before
    that field — what the run's transcript shows it called, read once and
    remembered. None when neither can say."""
    if isinstance(card.get("reads_house"), bool):
        return card["reads_house"]
    if card.get("gather"):
        return None
    sid = str((card.get("meta") or {}).get("session_id") or "")
    if not sid:
        return None
    if sid not in _CARD_RUN_READS:
        reads = conversations.tool_reads(engine.CLAUDE_HOME, sid)
        if len(_CARD_RUN_READS) > 512:
            _CARD_RUN_READS.clear()
        _CARD_RUN_READS[sid] = (None if reads is None else
                                not card_claims.read_nothing(
                                    reads["tools"], _ANALYST_READS))
    return _CARD_RUN_READS[sid]


# Not things in the house: brAIn's own entities and the apps' ones (a
# routing note says "brAIn", and brAIn is a device here), the updates, and
# the zones ("no Home Assistant data was needed" would name the Home zone).
_NOT_THE_HOUSE = frozenset({"brain", "hassio"})
_NOT_A_THING = ("update.", "zone.")
_STYLE_EDGE_RE = re.compile(r"</?style\b", re.I)
_TAG_RE = re.compile(r"<[^<>]*>")
_NOT_WORD_RE = re.compile(r"\W+")


def _as_words(text) -> str:
    return f" {_NOT_WORD_RE.sub(' ', str(text or '')).strip().lower()} "


def _house_names() -> set[str]:
    """Every name this house goes by off the last checks pass (`_NAMES`):
    its entities, their devices and its rooms, one word included, each as
    `_as_words` writes it, and the thing a measurement is of ("Fridge
    temperature" is of the fridge). Empty until a pass has named the house."""
    out: set[str] = set()
    for eid, row in list(_NAMES.items()):
        row = row or {}
        if row.get("platform") in _NOT_THE_HOUSE or eid.startswith(_NOT_A_THING):
            continue
        named = {_as_words(row.get(k)) for k in ("name", "device_name", "area")}
        kind = _as_words(str(row.get("class") or "").replace("_", " "))
        if eid.startswith("sensor.") and kind.strip():
            named.add(_as_words(_as_words(row.get("name")).partition(kind)[0]))
        out |= named
    return {n for n in out if len(n) > 4 and not n.strip().isdigit()}


def _names_the_house(card: dict, names: set[str] | None = None) -> bool | None:
    """Whether an asked card, or a reply that would be one, holds anything
    of this house: a tile, a reading it follows, something it learned,
    filed or offered, or one of the house's own names or entities in the
    question, the words or the chart. None while the house has no names to
    look for. Read only where nobody can tell what the run read
    (`card_claims.not_an_insight`), so it is generous on purpose: "shut
    since 6:10 PM" about a named door is an answer."""
    names = _house_names() if names is None else names
    if not names:
        return None
    if any(card.get(k) for k in ("highlights", "live", "figures", "learned",
                                 "findings", "opportunities")):
        return True
    said = " ".join(str(card.get(k) or "") for k in ("question", "title", "summary"))
    html = str(card.get("html") or "")
    if any(m.group(0) in _NAMES
           for m in _ENTITY_IN_TEXT_RE.finditer(f"{said} {html}")):
        return True
    # The chart's words, without its style sheets (every second part) or tags.
    drawn = _TAG_RE.sub(" ", " ".join(_STYLE_EDGE_RE.split(html)[::2]))
    words = _as_words(f"{said} {drawn}")
    if any(name in words for name in names):
        return True
    # What an asked card filed is kept under its own id.
    cid = str(card.get("id") or "")
    return bool(cid) and any(
        row.get("source") == cid for row in
        (*findings_store.list_all(), *findings_store.settled_listing()))


def _not_finished_line(failed: dict, card: dict) -> str:
    """brAIn's sentence for a card whose last run failed: when it tried,
    and the card's own date for what is shown instead."""
    tried = _house_clock(float(failed.get("at") or 0)) if failed.get("at") \
        else ""
    try:  # `generated_at` is the process's local time, the house's
        made = time.mktime(time.strptime(
            str(card.get("generated_at") or "")[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, OverflowError):
        made = 0.0
    shown = f" What follows is from {_house_clock(made)}." if made else ""
    return ("brAIn could not finish checking this"
            + (f" at {tried}" if tried else "") + "." + shown)


def _insights_listing() -> list[dict]:
    """Every stored card as Reports reads it: its one verdict, whether it
    folds (quiet, superseded, a finding's twin), its tags and heading. The
    design review is handed this too, so it reads what the household is
    shown rather than the store (#1134).

    Tags are resolved at read time, not stored: a hand-edited tag is a diff
    against whatever the latest run wrote, so a new run's new tag still
    appears while the one you threw away stays gone."""
    insights = cards_area.load_insights()
    # A card is an analysis of the house (#1464): a run that read none of
    # it (a routing note, "no data needed for this reply") is not shown,
    # decided by what the run did, never by how its reply is worded.
    search = eff_gather_mode() == "search"
    names = _house_names()
    insights = [ins for ins in insights if not card_claims.not_an_insight(
        ins, _card_run_reads, lambda card: _names_the_house(card, names),
        legacy_search=search)]
    # one read of the edits file for the whole list, not one per card
    edits = card_tags.load_edits()
    superseded = _superseded(insights)
    # The open findings a card can be wholly about (`card_claims.
    # finding_twin`): a card and a finding about one thing are one item.
    try:
        live_rows = [f for f in findings_store.list_all("live")
                     if f.get("entity_id")]
    except Exception:  # noqa: BLE001 — no rows is no twin
        live_rows = []

    def device_of(eid):
        return (_NAMES.get(eid) or {}).get("device")
    # What a stored card's verdict is read against (`card_verdict.legacy`),
    # in the shape `_open_rows_for_verdict` gives a new card: a worth-a-look
    # card about an open finding keeps its chip and takes its step.
    verdict_rows = [{"text": f.get("text") or "",
                     "entity_id": str(f["entity_id"]),
                     "name": (_NAMES.get(str(f["entity_id"])) or {})
                     .get("name") or ""} for f in live_rows]
    for ins in insights:
        # A card saved under an older card stylesheet is drawn with
        # this one, so the dashboard's look reaches every card.
        if isinstance(ins.get("html"), str):
            ins["html"] = refresh_styles(ins["html"])
        ins["made_at"] = schedule_area._made_at(ins.get("generated_at"))
        ins["tags"] = card_tags.effective_tags(ins, edits)
        ins["entities"] = _card_entities(ins)
        # One verdict: the chip, and a card stored before the field
        # existed read the same way (its verdict sentence taken off
        # the prose it was written into). The file is not touched.
        ins["quiet"] = card_verdict.folds_quiet(ins, verdict_rows)
        ins.update(card_verdict.legacy(ins, verdict_rows))
        if (ins.get("category") == "custom" or ins.get("gather")) \
                and _card_run_reads(ins) is not True:
            # The folded line and "all fine" both say "checked, nothing
            # new": a card is one of those only when its run is known to
            # have read the house (#2238). One kept because its answer
            # could not reach Ask, or whose reads nobody can tell, is drawn
            # as the card it is, with no verdict read off its words — its
            # title was a routing note ("no data needed for this reply")
            # under a green chip (#2495). A look or an action is backed by
            # what the card filed or offered, and stays.
            ins["quiet"] = False
            if ins.get("verdict") == card_verdict.FINE:
                ins.pop("verdict", None)
                ins.pop("next", None)
        if ins.get("from_chat") is True:
            # A chat answer kept as a report: no house verdict, never
            # folded into "All quiet" (#1941).
            ins["quiet"] = False
            ins.pop("verdict", None)
        # Its last run did not finish (#1578): what is shown is an older
        # card, so it is not "All quiet" and asks nobody to look on the
        # strength of a check that was not made. A card that needs action
        # keeps saying so; the line says the check did not finish.
        failed = schedule_area.CARD_FAILURES.get(str(ins.get("id") or ""))
        if failed:
            ins["unchecked"] = _not_finished_line(failed, ins)
            ins["quiet"] = False
            # A look a finding, an offer, a marked tile or an open row
            # backs stands; only an unbacked one, or "all fine", goes.
            backed = ins.get("verdict") == card_verdict.LOOK and (
                not card_verdict.nothing_to_act(ins)
                or card_verdict.open_row_named(ins, verdict_rows) is not None)
            if ins.get("verdict") != card_verdict.ACTION and not backed:
                ins.pop("verdict", None)
        if ins.get("unchecked") and ins.get("verdict") not in (
                card_verdict.LOOK, card_verdict.ACTION):
            ins.pop("next", None)
        if not ins.get("verdict"):
            ins.pop("verdict", None)
        if ins.get("id") in superseded:
            ins["superseded_by"] = superseded[ins["id"]]
        # Its headline decides too: a side remark about another
        # sensor does not make a card about a finding's thing a
        # second item (#759).
        twin = card_claims.finding_twin(
            set(ins["entities"]), live_rows, device_of,
            headline=_card_entities({"title": ins.get("title")}))
        if twin is not None and twin.get("ts"):
            ins["told_in"] = f"f:{twin['ts']}"
        # A card's words read the finding's display pass (#1313): no path,
        # id, voice id or build string, and one name for brAIn — on every
        # card, a stored one too. The file is not touched; the entities
        # and the twin above were read off the words as written.
        for key in ("title", "summary", "next"):
            if isinstance(ins.get(key), str):
                ins[key] = findings_store.plain_said(ins[key],
                                                     step=key == "next")
        # And its tiles in the house's clock and names (#1589).
        if isinstance(ins.get("highlights"), list):
            ins["highlights"] = [
                {k: findings_store.house_style(v)
                 if k in ("label", "value", "delta") and isinstance(v, str)
                 else v for k, v in h.items()} if isinstance(h, dict) else h
                for h in ins["highlights"]]
        # The heading an asked card carries in place of "Custom". A
        # category card is headed by its category, which the panel
        # reads live off the definition so a rename shows at once.
        if str(ins.get("id") or "").startswith("custom-"):
            ins["eyebrow"] = card_tags.eyebrow(ins, ins["tags"])
    return insights


async def h_insights(request: web.Request) -> web.Response:
    return web.json_response(
        {"insights": await asyncio.to_thread(_insights_listing)})


# "learn about the boiler", "study my energy use" — the ask bar's second verb.
# A study session is a different thing from a question (minutes not seconds,
# tools not a snapshot, memory not a card), but making people find a second
# input for it just meant nobody ever ran one.
LEARN_RE = re.compile(
    r"^\s*(?:go\s+|please\s+)?(?:learn|study|research|figure\s+out)\b"
    r"(?:\s+(?:about|more\s+about|up\s+on|on))?\s*",
    re.IGNORECASE)


# "when the guests leave, turn the porch light off" — the ask bar's third
# verb. A sentence shaped like a moment is not a question about the house
# and never becomes a card: it becomes one automation that runs once and
# switches itself off. Anchored at the start, because "tell me when the
# freezer is unusual" is an intent and "what happens when the freezer
# warms up" is a question, and the difference is which word opens it.
# Literal spaces, like `SCENE_RE`'s and for its reason: `h_generate`
# collapses the question first, and `^\s*` beside `(?:please\s+)?` is two
# adjacent pieces that can both eat the same run of them.
INTENT_RE = re.compile(
    r"^(?:please )?(?:when(?:ever)?|once|as soon as|"
    r"the next time|next time|tell me when|let me know when|"
    r"remind me when|every time|each time|any time|always|from now on)\b",
    re.IGNORECASE)

# ...and the half of that opener which is a QUESTION. "when did the boiler
# last run?" starts with the same word as "when the guests leave, turn the
# porch light off", so `INTENT_RE` alone sent it down the one-off path,
# where it spent a Claude run to produce a refusal card instead of
# answering. The signal is one word further along: an **auxiliary verb
# straight after the opener** ("when *did* …", "once *was* …") is somebody
# asking, and an instruction never has one there — "when the guests leave"
# and "tell me when the dishwasher is done" both put a noun phrase next.
# Cheaper and more honest than trailing-`?` detection, which nobody types
# on a phone.
INTENT_QUESTION_RE = re.compile(
    r"^(?:please )?(?:when(?:ever)?|once)\s+"
    r"(?:did|do|does|was|were|is|are|will|would|should|can|could|has|"
    r"have|had|am)\b",
    re.IGNORECASE)


# "design my evening for the living room" — the ask bar's fourth verb, and
# the narrowest of them. It names a room and asks for four moods, which is
# neither a question about the house nor a thing that happens once, so it
# is matched on the shape of the sentence rather than on a leading word:
# the area is the whole of what this needs, and anything that does not
# name one falls through to the ordinary path.
# Matched against a question whose whitespace `h_generate` has already
# collapsed to single spaces, which is what lets every space in here be a
# literal one. Two adjacent pieces that can both consume the same run of
# spaces is a regex that backtracks polynomially over a line of them —
# CodeQL reads that as a denial of service and it is right: the first cut
# had `(?:\w+\s+){0,2}?` against `[^.?!]*?` against a trailing `\s*`, and
# a question of five hundred spaces is a question somebody can send.
SCENE_RE = re.compile(
    r"^(?:please )?"
    r"(?:design|set up|(?:\w+ ){0,2}?scenes?)\b"
    r"[^.?!]*?\bfor (?:the |my )?(?P<area>[^,.?!]{2,40}?)[.?!]?$",
    re.IGNORECASE)


async def h_generate(request: web.Request) -> web.Response:
    body = await request.json()
    # Collapsed before any pattern sees it: it is what makes every space
    # in `SCENE_RE` a single literal one (see the note there), and it is
    # also what stops a room's name arriving as two lines.
    question = " ".join((body.get("question") or "").split()) or None
    if question and body.get("report") is True:
        # "Save as report" on an answer in Ask: the person already asked
        # this, in words, and read the answer — so it is a question for a
        # card and nothing else. Not read by `interpret` and not matched
        # against the ask bar's patterns: a question that happens to open
        # "when…" or "learn…" must not become a rule or a study session
        # because somebody pressed Save.
        question = question[:500]
        stamp = int(time.time())
        while _job_active(f"custom-{stamp}"):
            stamp += 1
        insight_id = f"custom-{stamp}"
        # From the chat: an answer that turns out not to be about the
        # house is already in the chat, so it is not asked there again.
        schedule_area._enqueue(insight_id, question=question, from_chat=True)
        return web.json_response({"queued": [insight_id]})
    if question:
        if len(question) > 500:
            raise web.HTTPBadRequest(text="question too long")
        # Read first (`interpret`, surface `ask_bar`): a question, a rule, a
        # fact to keep, a why, a study, possibly two at once. Unread — no
        # credential, the day's cap, a failed run — and everything below
        # is the ask bar exactly as it was: the four patterns are the
        # offline answer, not a second reader.
        routes = await replies_area._interpret(question, "ask_bar")
        if routes is not None:
            return web.json_response(await replies_area._route_ask(question, routes))
        scene_match = SCENE_RE.match(question)
        if scene_match:
            area = scene_match.group("area").strip()
            return web.json_response(
                {"queued": [], **await offers_area._design_scenes(area)})
        if INTENT_RE.match(question) and not INTENT_QUESTION_RE.match(question):
            # The same request file the `brain.intent` service writes, so
            # the expensive half — a Claude run, the checks, the card —
            # has one implementation and one place to be wrong.
            queued = await asyncio.to_thread(intents.request, question,
                                             "panel", typed=True)
            return web.json_response({
                "queued": [], "intent": queued,
                "intent_say": timed_area._intent_say(bool(queued), "panel", typed=True)})
        match = LEARN_RE.match(question)
        if match:
            topic = question[match.end():].strip().rstrip("?.!")
            queued = await asyncio.to_thread(onboarding.request_study, topic)
            return web.json_response({"queued": [], "learning": queued})
        # Second-resolution ids collide when two questions are asked in the
        # same second — step past any live job so neither ask is swallowed.
        stamp = int(time.time())
        while _job_active(f"custom-{stamp}"):
            stamp += 1
        insight_id = f"custom-{stamp}"
        schedule_area._enqueue(insight_id, question=question)
        return web.json_response({"queued": [insight_id]})
    # Regenerating an asked card in place. It used to be re-asked, which
    # made a SECOND card and left the first where it was — two copies of
    # one answer, and the refinements on the first one lost to the second.
    card_id = str(body.get("id") or "")
    if card_id.startswith("custom-"):
        stored = await asyncio.to_thread(_read_json, _insight_path(card_id))
        asked = (stored or {}).get("question") or " ".join(
            str(body.get("question") or "").split())
        if not asked:
            raise web.HTTPNotFound(text="no such card")
        started = schedule_area._enqueue(card_id, question=str(asked)[:500])
        return web.json_response({"queued": [card_id] if started else []})
    cat_id = body.get("category", "")
    if not cards_area.resolve_category(cat_id) or prompt_store.is_hidden(cat_id):
        raise web.HTTPBadRequest(text="unknown category")
    started = schedule_area._enqueue(cat_id)
    return web.json_response({"queued": [cat_id] if started else []})


async def h_insight_refine(request: web.Request) -> web.Response:
    """Regenerate one card with a change the homeowner asked for.

    The whole of editing a card by saying what should be different: the
    sentence goes to the run as the reason it exists, beside the card as
    it stands, so what comes back is THAT card changed rather than a new
    answer to the old question. `remember` (the default) also keeps it as
    standing feedback on the card, so the next scheduled or pressed run
    does not quietly undo it — one store for both kinds of card, because
    "things I have told this card" is one list whoever made the card.
    """
    card_id = request.match_info["id"]
    body = await request.json()
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="expected an object")
    note = " ".join(str(body.get("note") or "").split())
    if not note:
        raise web.HTTPBadRequest(text="say what should change")
    if len(note) > feedback_store.MAX_CHARS:
        raise web.HTTPBadRequest(
            text=f"keep it under {feedback_store.MAX_CHARS} characters")
    remember = body.get("remember", True) is not False
    question = None
    if card_id.startswith("custom-"):
        stored = await asyncio.to_thread(_read_json, _insight_path(card_id))
        if stored is None or not stored.get("question"):
            raise web.HTTPNotFound(text="no such card")
        question = str(stored["question"])[:500]
    elif not cards_area.resolve_category(card_id) or prompt_store.is_hidden(card_id):
        raise web.HTTPNotFound(text="no such card")
    if _job_active(card_id):
        raise web.HTTPConflict(
            text="This card is already being generated — refine it once "
                 "that run has finished.")
    card = prompts_area._feedback_category(card_id)
    if remember:
        entry = await asyncio.to_thread(
            feedback_store.add_feedback, card_id, note)
        fact = (f'Homeowner feedback on the "{card["title"]}" insight card: '
                f'{entry["text"]}')
        knowledge_store.add_fact(fact, source="feedback", category=card_id)
        # The record of a press on a card, not a fact about the house.
        await _submit_memory(fact, record=True)
    schedule_area._enqueue(card_id, question=question, refine=note)
    return web.json_response({
        "queued": [card_id], "remembered": remember,
        "feedback": feedback_store.list_feedback(card_id)})


async def h_delete_insight(request: web.Request) -> web.Response:
    insight_id = request.match_info["id"]
    path = _insight_path(insight_id)
    try:
        path.unlink()
    except OSError:
        raise web.HTTPNotFound(text="no such insight")
    card_mirror_area._unmirror_card(insight_id)
    _forget_job(insight_id)
    return web.json_response({"deleted": insight_id})


async def h_rename_insight(request: web.Request) -> web.Response:
    """Rename a stored insight's card label / icon (ad-hoc Ask cards).

    Category cards take their name from the category, so those are renamed
    through /api/prompt/{id} or /api/user_category/{id} instead — this is
    the one path for cards that have no definition behind them.
    """
    insight_id = request.match_info["id"]
    path = _insight_path(insight_id)
    insight = await asyncio.to_thread(_read_json, path)
    if insight is None:
        raise web.HTTPNotFound(text="no such insight")
    body = await request.json()
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="expected an object")
    if "name" in body:
        name = str(body.get("name") or "").strip()[:prompt_store.MAX_TITLE]
        if not name:
            raise web.HTTPBadRequest(text="name required")
        insight["category_title"] = name
    if "icon" in body:
        insight["icon"] = (str(body.get("icon") or "").strip()[:prompt_store.MAX_ICON]
                           or "✨")
    await asyncio.to_thread(atomic_write.write_json, path, insight)
    await asyncio.to_thread(card_mirror_area._mirror_card, insight)
    return web.json_response({
        "id": insight_id,
        "name": insight.get("category_title", ""),
        "icon": insight.get("icon", "✨"),
    })


async def _purge_card(card_id: str) -> None:
    _forget_job(card_id)
    await asyncio.to_thread(_purge_card_data, card_id)


def _purge_card_data(card_id: str) -> None:
    """Erase everything stored for one card: insight, past runs, feedback."""
    try:
        _insight_path(card_id).unlink()
    except OSError:
        # A card with no stored insight is already in the state a purge wants.
        pass
    card_mirror_area._unmirror_card(card_id)
    shutil.rmtree(_history_dir(card_id), ignore_errors=True)
    feedback_store.clear(card_id)
    card_tags.forget(card_id)


async def h_delete_card(request: web.Request) -> web.Response:
    """Delete any card, whatever kind it is — one endpoint for one ✕ button.

    Deleted means deleted. A shipped card's definition lives in the code and
    can't be erased, so it is marked hidden — but that is an implementation
    detail, not an offer: the panel no longer keeps a graveyard of removed
    cards to restore from. Every home gets the cards brAIn proposed for
    *that* home, and the way to get one back is to ask for it again.
    """
    card_id = request.match_info["id"]
    if get_category(card_id):
        prompt_store.save_override(card_id, {"hidden": True})
        await _purge_card(card_id)
        return web.json_response({"deleted": card_id})
    if user_categories.get(card_id):
        user_categories.delete(card_id)
        await _purge_card(card_id)
        return web.json_response({"deleted": card_id})
    # an ad-hoc Ask that failed (or is still running) has no stored insight
    # yet — its card is the job, so clearing the job clears the card
    if not _insight_path(card_id).exists() and card_id not in JOBS:
        raise web.HTTPNotFound(text="no such card")
    await _purge_card(card_id)
    return web.json_response({"deleted": card_id})


# -- insight history --------------------------------------------------------

def _history_run_path(request: web.Request) -> Path:
    hdir = _history_dir(request.match_info["id"])
    ts = request.match_info["ts"]
    if not _STAMP_RE.match(ts):
        raise web.HTTPBadRequest(text="bad timestamp")
    return _under(hdir, f"{ts}.json")


# ---------------------------------------------------------------------------
# A card that is about NOW, and is not frozen at the moment it was made
# ---------------------------------------------------------------------------
#
# An insight card is one Claude run rendered to a self-contained HTML
# document, and the document is written once. That is right for most
# cards — "last week's energy" does not change — and wrong for the ones
# people most want on a dashboard: a door that is open, a machine that is
# running, a room being held at a temperature. Those read as current and
# are not, which is the half of issue #300 that says "pull real time data
# from HA without it being a static card".
#
# The entity list is the card's OWN, fixed when the card was written
# (`_clean_entity_ids` at generation). This route will serve nothing
# else, and that is the whole security argument: the frame is a
# sandboxed `srcdoc` running model-authored script, and a route that took
# entity ids from the caller would let that script read any entity in the
# house through the panel's credential. It cannot ask for one its author
# did not declare, and its author is the run a person asked for.
#
# What comes back is deliberately small — state, unit, device class,
# friendly name, and `attributes` — because the visualization already has
# its shape and needs only the numbers. `last_changed` rides along because
# "on since 6:42" is the commonest thing such a card says.
async def h_insight_live(request: web.Request) -> web.Response:
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    insight_id = request.match_info["id"]
    try:
        card = json.loads(_insight_path(insight_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise web.HTTPNotFound(text="no such card") from None
    wanted = _clean_entity_ids(card.get("live"), MAX_LIVE_ENTITIES)
    if not wanted:
        # Not an error: most cards are about a period that has ended and
        # declare nothing. The panel reads the empty list and stops asking.
        return web.json_response({"states": {}, "poll_s": 0})

    rows = await ha_data.entity_states(wanted)
    out: dict[str, dict] = {}
    for eid, row in rows.items():
        attrs = row.get("attributes") or {}
        out[eid] = {
            "state": row.get("state"),
            "name": attrs.get("friendly_name") or eid,
            "unit": attrs.get("unit_of_measurement") or "",
            "device_class": attrs.get("device_class") or "",
            "last_changed": row.get("last_changed") or "",
            "attributes": attrs,
        }
    # Renamed, removed, or not answered this time: named, or the card would
    # go on showing the day it was made as if it were now.
    return web.json_response({"states": out, "poll_s": LIVE_POLL_S,
                              "missing": [e for e in wanted if e not in out]})


async def h_history_list(request: web.Request) -> web.Response:
    hdir = _history_dir(request.match_info["id"])

    def listing() -> list[dict]:
        runs = []
        for path in sorted(hdir.glob("*.json"), key=lambda p: p.name,
                           reverse=True):
            if not _STAMP_RE.match(path.stem):
                continue
            obj = _read_json(path)
            if obj is None:
                continue
            runs.append({
                "ts": path.stem,
                "generated_at": obj.get("generated_at"),
                "title": obj.get("title"),
            })
        return runs

    # A directory walk and one read per past run — a card with thirty of
    # them is thirty opens, and every one of them was on the event loop.
    return web.json_response({"runs": await asyncio.to_thread(listing)})


async def h_history_get(request: web.Request) -> web.Response:
    obj = await asyncio.to_thread(_read_json, _history_run_path(request))
    if obj is None:
        raise web.HTTPNotFound(text="no such run")
    return web.json_response(
        {**obj, "made_at": schedule_area._made_at(obj.get("generated_at"))})


async def h_history_delete(request: web.Request) -> web.Response:
    path = _history_run_path(request)

    def remove() -> bool:
        try:
            path.unlink()
        except OSError:
            return False
        return True

    if not await asyncio.to_thread(remove):
        raise web.HTTPNotFound(text="no such run")
    return web.json_response({"deleted": request.match_info["ts"]})


def routes(app: web.Application) -> None:
    app.router.add_get("/api/insights", h_insights)
    app.router.add_post("/api/generate", h_generate)
    app.router.add_delete("/api/insight/{id}", h_delete_insight)
    app.router.add_put("/api/insight/{id}", h_rename_insight)
    app.router.add_post("/api/insight/{id}/refine", h_insight_refine)
    app.router.add_delete("/api/card/{id}", h_delete_card)
    app.router.add_get("/api/insight/{id}/live", h_insight_live)
    app.router.add_get("/api/insight/{id}/history", h_history_list)
    app.router.add_get("/api/insight/{id}/history/{ts}", h_history_get)
    app.router.add_delete("/api/insight/{id}/history/{ts}", h_history_delete)
