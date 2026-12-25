"""A card's prompt, its feedback, and the categories a household writes."""
from __future__ import annotations

import asyncio
import json
import logging
import re

from aiohttp import web

import card_tags
import feedback_store
import findings_store
import hypotheses
import knowledge_store
import prompt_store
import settings_store
import textclip
import user_categories
from categories import (
    ANALYST_SYSTEM, CATEGORIES, SYSTEM_PROMPT, _CARD_CONTRACT, _previous_block,
    build_orientation_prompt, build_prompt, get_category,
)

import areas.card_runs as card_runs_area
import areas.cards as cards_area
import areas.insights as insights_area
import areas.schedule as schedule_area
from areas.options import (
    CHARS_PER_TOKEN, INSIGHTS_DIR, eff_gather_mode, eff_history_days,
    eff_model,
)
from areas.common import (
    _clock_style, _exc_text, _read_json, _submit_memory, person_only,
)
from areas.jobs import _insight_path

log = logging.getLogger("brain")

# -- prompt overrides -------------------------------------------------------

def _prompt_record(cat_id: str) -> dict:
    c = get_category(cat_id)
    eff = prompt_store.effective_category(cat_id)
    return {
        "id": cat_id,
        "title": eff["title"],
        "icon": eff["icon"],
        "default_title": c["title"],
        "default_icon": c["icon"],
        "default_focus": c["focus"],
        "focus": eff["focus"],
        "overridden": eff["overridden"],
        "enabled": eff["enabled"],
        "hidden": eff["hidden"],
        "refresh_hours": eff["refresh_hours"],
        "schedule": eff["schedule"],
    }


async def h_prompts(request: web.Request) -> web.Response:
    # One read of the overrides file per category, and there are a dozen
    # categories — off the loop, as one call rather than a dozen hops.
    records = await asyncio.to_thread(
        lambda: [_prompt_record(c["id"]) for c in CATEGORIES])
    return web.json_response({"prompts": records})


# ---------------------------------------------------------------------------
# What this card is actually asked — the whole of it
# ---------------------------------------------------------------------------
#
# The Edit dialog's box was labelled "Analysis focus (the prompt for this
# category)", and it is one paragraph of a dozen blocks. Everything else
# that shapes a card — the output contract, the homeowner's standing
# feedback, what brAIn has measured, what is already on the work list,
# what this card said last time, the hypothesis budget, the data itself —
# was assembled at run time and shown nowhere. So a card that kept coming
# back wrong could only be argued with by guessing, which is issue #300:
# "Cannot see prompt, unable to iteratively rework card layout."
#
# Two decisions worth writing down.
#
# **It is rebuilt, never replayed.** Storing the prompt that produced the
# card on screen and showing that back was the obvious design and it is
# the wrong one: half those blocks are live (the findings block, memory's
# mtime, the measurement stores, the previous run), so a stored copy
# starts drifting the moment it is written and what somebody would be
# editing against is a house that has moved on. What a person iterating
# needs is *what will be sent if I press Regenerate now*, and that is a
# thing this can answer exactly, because it calls the same builders the
# run calls. The snapshot path's bundle is genuinely expensive to
# collect, so `sections` carries each block's size and the data section
# is summarised rather than pasted — a hundred kilobytes of entity rows
# is not something anybody reads, and its SIZE is the fact people
# actually want from it.
#
# **The editable part stays the focus.** Offering the assembled text as a
# textarea would freeze those live blocks at whatever they said the day
# it was saved: the card would stop seeing new findings and go on citing
# a measurement from March, with nothing on screen to say so. The honest
# split is to show the whole thing and let you edit the part that is
# yours — the focus, and the standing feedback, both of which already
# reach every future run.
async def _prompt_preview(cat: dict, mode: str) -> dict:
    """The prompt this card would be sent right now, block by block."""
    import ha_data  # noqa: PLC0415 — deferred; see `_wait_for_entity`

    cat_id = cat["id"]
    feedback = [f["text"] for f in feedback_store.list_feedback(cat_id)]
    previous = None
    try:
        prev = json.loads(_insight_path(cat_id).read_text(encoding="utf-8"))
        previous = {k: prev.get(k) for k in
                    ("generated_at", "title", "summary", "highlights", "learned")}
    except (OSError, ValueError):
        # No previous run to show, which is what a card that has never
        # been generated looks like — the same silence `_generate` keeps
        # for the same reason. The preview then reports that block as 0
        # chars, which is the true answer for this card today.
        pass
    dead_ends, who_line = await card_runs_area._card_knowledge()
    framing = dict(question=None, feedback=feedback,
                   hypothesis_budget=hypotheses.budget(),
                   pending=hypotheses.prompt_block(),
                   knowledge=f"{dead_ends}\n\n{who_line}".strip(),
                   previous=previous,
                   findings=findings_store.prompt_block(
                       own=findings_store.own_reports(cat_id), figures=True,
                       covers=insights_area._card_covers(cat, previous)),
                   house=await card_runs_area._house_prompt_block(),
                   clock=await asyncio.to_thread(_clock_style),
                   outdoor=await asyncio.to_thread(
                       card_runs_area._outdoor_sources_block, cat, None),
                   others=await asyncio.to_thread(
                       cards_area._other_cards_block, cat_id, insights_area._card_covers(cat, previous)))

    # The named blocks, in the order `_framing` puts them, each with what
    # it is FOR — because "why is this in my prompt" is the question a
    # person reading it has, and the size is the other half of the answer.
    sections = [
        {"name": "Analysis focus", "chars": len(cat.get("focus") or ""),
         "what": "What you typed in this dialog.", "yours": True},
        {"name": "Your feedback", "chars": sum(len(f) for f in feedback),
         "what": f"{len(feedback)} standing instruction(s) you gave under "
                 "⋯ › Edit on this card. Every future run honours them.",
         "yours": True},
        {"name": "What brAIn has measured", "chars": len(framing["house"] or ""),
         "what": "Baselines, rhythms, room heat loss — so the card checks a "
                 "reading against normal before calling it unusual."},
        {"name": "Outdoor sources", "chars": len(framing["outdoor"] or ""),
         "what": "Every outdoor reading brAIn knows and whether it is there "
                 "now, so a weather feed that is down is replaced."},
        {"name": "Dead ends", "chars": len(dead_ends),
         "what": "Guesses you rejected, so they are not re-asked."},
        {"name": "Its own voice", "chars": len(who_line),
         "what": "Which voice brAIn speaks with, so a card never guesses it."},
        {"name": "The work list", "chars": len(framing["findings"] or ""),
         "what": "What is already filed, and what you ignored and why."},
        {"name": "The other cards", "chars": len(framing["others"] or ""),
         "what": "Their titles, so this card does not tell the same "
                 "story twice or a different one."},
        {"name": "Last run of this card",
         "chars": len(_previous_block(previous)) if previous else 0,
         "what": "So it advances the story instead of regenerating it."},
        {"name": "Output contract", "chars": len(_CARD_CONTRACT),
         "what": "The card's shape, the design system, the analysis rules. "
                 "Shared by both paths so they cannot drift."},
    ]

    if mode == "search":
        # The same arguments `_search_run` passes, or the preview would
        # show a memory block the run never sees.
        orientation = await ha_data.collect_orientation(
            question=framing.get("question"), domains=cat.get("domains") or ())
        prompt = build_orientation_prompt(cat, orientation, **framing)
        system = ANALYST_SYSTEM
        data_note = (f"A MAP of the home — {orientation.get('entity_count', 0)} "
                     f"entities across {len(orientation.get('domains') or {})} "
                     "domains, named by count rather than listed. The run then "
                     "fetches what it needs with read-only tools.")
        data_chars = len(json.dumps(orientation))
    else:
        bundle = await ha_data.collect_bundle(cat, eff_history_days(),
                                              question=None)
        prompt = build_prompt(cat, bundle, **framing)
        system = SYSTEM_PROMPT
        data_note = (f"The whole home in one go — {len(bundle.get('entities') or [])} "
                     "entities, posted with the prompt. No tools.")
        data_chars = len(json.dumps(bundle))
    sections.append({"name": "The data", "chars": data_chars, "what": data_note})

    return {
        "id": cat_id, "mode": mode, "system": system, "prompt": prompt,
        "sections": sections,
        "chars": len(prompt) + len(system),
        # The one number people actually act on. `~` everywhere it is
        # shown, because it is a character estimate and not a count.
        "tokens": (len(prompt) + len(system)) // CHARS_PER_TOKEN,
        "model": eff_model(),
    }


async def h_prompt_preview(request: web.Request) -> web.Response:
    cat_id = request.match_info["id"]
    # `resolve_category`, which is what `_generate` calls — never
    # `get_category`, which answers with the SHIPPED definition and
    # ignores every override. A preview that showed the shipped focus
    # back to somebody who had rewritten it would be the exact failure
    # this route exists to end, one layer further in: a prompt on screen
    # that is not the prompt being sent.
    cat = cards_area.resolve_category(cat_id)
    if not cat:
        raise web.HTTPBadRequest(text="unknown category")
    mode = request.query.get("mode") or eff_gather_mode()
    if mode not in ("search", "snapshot"):
        raise web.HTTPBadRequest(text="mode is search or snapshot")
    try:
        return web.json_response(await _prompt_preview(cat, mode))
    except Exception as exc:  # noqa: BLE001 — a preview that cannot reach
        # Core is a sentence, not a 500.
        #
        # The sentence carries no exception text and the log line carries
        # no path parameter, and both are CodeQL findings this route
        # shipped with. The response one is real: everything else here
        # fails with a message somebody typed, and an exception's `str`
        # is the one string on this path that can carry a traceback's
        # contents out to a browser. The log one is defence in depth —
        # `cat_id` has already matched a real category by this line, so
        # it cannot be arbitrary — but `cat["id"]` is the canonical id
        # rather than whatever spelling arrived in the URL, which is the
        # better thing to log regardless of who is reading it.
        log.warning("could not preview the prompt for %s: %s", cat["id"], exc)
        raise web.HTTPBadGateway(
            text="Could not build the preview — brAIn could not reach Home "
                 "Assistant for the data this card would be sent. The "
                 "add-on log says which call failed.") from exc


def _refuse_times(request: web.Request, now: dict, change: dict) -> None:
    """When a card runs by itself is a person's to set: its times, its hours,
    and switching it on or bringing it back. What it says, and switching it
    off, are not (`settings_api._needs_a_person`'s rule for one card). Asked
    before anything is saved."""
    then = {**now, **change}

    def runs(card: dict) -> bool:
        return card.get("enabled") is not False and not card.get("hidden")

    if ((then.get("schedule") or None) != (now.get("schedule") or None)
            or then.get("refresh_hours") != now.get("refresh_hours")
            or (runs(then) and not runs(now))):
        person_only(request)


async def h_prompt_put(request: web.Request) -> web.Response:
    cat_id = request.match_info["id"]
    cat = get_category(cat_id)
    if not cat:
        raise web.HTTPBadRequest(text="unknown category")
    body = await request.json()
    fields: dict = {}
    # title/icon: a shipped card can be renamed like any other; blanking the
    # field (or typing the shipped name back) drops the override
    if "title" in body:
        title = body["title"]
        if not isinstance(title, str):
            raise web.HTTPBadRequest(text="title must be a string")
        title = title.strip()[:prompt_store.MAX_TITLE]
        fields["title"] = title if title and title != cat["title"] else None
    if "icon" in body:
        icon = body["icon"]
        if not isinstance(icon, str):
            raise web.HTTPBadRequest(text="icon must be a string")
        icon = icon.strip()[:prompt_store.MAX_ICON]
        fields["icon"] = icon if icon and icon != cat["icon"] else None
    if "hidden" in body:
        if not isinstance(body["hidden"], bool):
            raise web.HTTPBadRequest(text="hidden must be a boolean")
        # visible is the default — only a removal is worth storing
        fields["hidden"] = True if body["hidden"] else None
    if "focus" in body:
        focus = body["focus"]
        if not isinstance(focus, str):
            raise web.HTTPBadRequest(text="focus must be a string")
        focus = focus.strip()[:4000]
        # empty or identical-to-default focus clears the override
        fields["focus"] = focus if focus and focus != cat["focus"] else None
    if "enabled" in body:
        if not isinstance(body["enabled"], bool):
            raise web.HTTPBadRequest(text="enabled must be a boolean")
        # enabled is the default — only a disable is worth storing
        fields["enabled"] = None if body["enabled"] else False
    if "refresh_hours" in body:
        hours = body["refresh_hours"]
        if hours is not None and (
                not isinstance(hours, int) or isinstance(hours, bool)
                or not 0 <= hours <= 168):
            raise web.HTTPBadRequest(text="refresh_hours must be an integer 0-168 or null")
        fields["refresh_hours"] = hours
    if "schedule" in body:
        try:
            fields["schedule"] = settings_store.clean_schedule(body["schedule"])
        except ValueError as exc:
            raise web.HTTPBadRequest(text=_exc_text(exc))
    _refuse_times(request, prompt_store.effective_category(cat_id), fields)
    prompt_store.save_override(cat_id, fields)
    return web.json_response(_prompt_record(cat_id))


async def h_prompt_delete(request: web.Request) -> web.Response:
    cat_id = request.match_info["id"]
    if not get_category(cat_id):
        raise web.HTTPBadRequest(text="unknown category")
    _refuse_times(request, prompt_store.effective_category(cat_id), {
        "schedule": None, "refresh_hours": None, "enabled": None,
        "hidden": None})
    prompt_store.reset_override(cat_id)
    return web.json_response(_prompt_record(cat_id))


# -- user-defined insights --------------------------------------------------

async def h_user_category_create(request: web.Request) -> web.Response:
    body = await request.json()
    if isinstance(body, dict):
        _refuse_times(request, {}, body)
    try:
        cat = user_categories.create(body if isinstance(body, dict) else {})
    except ValueError as exc:
        raise web.HTTPBadRequest(text=_exc_text(exc))
    if body.get("generate_now", True) and cat.get("enabled", True):
        schedule_area._enqueue(cat["id"])
    return web.json_response(cat)


async def h_user_category_put(request: web.Request) -> web.Response:
    cat_id = request.match_info["id"]
    body = await request.json()
    was = user_categories.get(cat_id) or {}
    if isinstance(body, dict):
        _refuse_times(request, was, body)
    asked = was.get("clarify")
    try:
        cat = user_categories.update(cat_id, body if isinstance(body, dict) else {})
    except ValueError as exc:
        raise web.HTTPBadRequest(text=_exc_text(exc))
    if cat is None:
        raise web.HTTPNotFound(text="no such insight")
    if asked and not cat.get("clarify") and cat.get("enabled", True):
        # The edit answered brAIn's question: the card is made now.
        schedule_area._enqueue(cat_id)
    return web.json_response(cat)


async def h_user_category_delete(request: web.Request) -> web.Response:
    cat_id = request.match_info["id"]
    if not user_categories.delete(cat_id):
        raise web.HTTPNotFound(text="no such insight")
    # drop everything that belonged to it: insight, history runs, feedback
    await insights_area._purge_card(cat_id)
    return web.json_response({"deleted": cat_id})


# -- insight feedback ---------------------------------------------------------

def _feedback_category(cat_id: str) -> dict:
    """The card a piece of feedback is about, named the way a person would.

    A recurring card is its category. An asked card has no category, and
    since Refine it has standing changes all the same — so it answers with
    the stored card's own label, which is what the memory line quotes.
    """
    cat = get_category(cat_id) or user_categories.get(cat_id)
    if cat:
        return cat
    if cat_id.startswith("custom-"):
        stored = _read_json(_insight_path(cat_id))
        if stored is not None:
            return {"id": cat_id,
                    "title": _asked_card_name(stored),
                    "icon": stored.get("icon") or "✨"}
    raise web.HTTPBadRequest(text="no such card")


def _asked_card_name(insight: dict) -> str:
    """What an asked card is called: its hand-given label, else its title.

    `category_title` is "Custom" on every asked card nobody renamed, which
    is the word the card no longer shows anywhere.
    """
    named = str(insight.get("category_title") or "").strip()
    if named and named != "Custom":
        return named
    return str(insight.get("title") or "an asked question")[:120]


def _asked_title(title: str, tags: list[str] | None = None,
                 label: str = "") -> str:
    """What a finding an asked card filed is filed under: a hand-given
    label, else the card's title, else its eyebrow (`card_tags.eyebrow`,
    which never answers "Custom")."""
    title = textclip.clip(str(title or "").strip(), 120)
    label = str(label or "").strip()
    if label and label != "Custom":
        return label[:120]
    return title or card_tags.eyebrow({"category_title": ""}, tags or [])


_CARD_SOURCE = re.compile(r"^custom-[A-Za-z0-9_-]{1,64}$")


def _card_source_title(source: str, title: str) -> str:
    """`findings_store.SOURCE_TITLE`: a row or ledger entry an asked card
    filed under "Custom", named by the card it came from. A card since
    deleted is "Your question", the eyebrow's own last word."""
    if not _CARD_SOURCE.match(str(source or "")):
        return title
    try:
        stored = json.loads((INSIGHTS_DIR / f"{source}.json").read_text(
            encoding="utf-8"))
    except (OSError, ValueError):
        stored = None
    if not isinstance(stored, dict):
        return card_tags.eyebrow({"category_title": ""}, [])
    return _asked_title(str(stored.get("title") or ""),
                        card_tags.effective_tags(stored),
                        str(stored.get("category_title") or ""))


findings_store.SOURCE_TITLE = _card_source_title


async def h_feedback_list(request: web.Request) -> web.Response:
    cat_id = request.match_info["id"]
    _feedback_category(cat_id)
    return web.json_response({"feedback": feedback_store.list_feedback(cat_id)})


async def h_feedback_add(request: web.Request) -> web.Response:
    cat_id = request.match_info["id"]
    cat = _feedback_category(cat_id)
    body = await request.json()
    try:
        entry = feedback_store.add_feedback(cat_id, body.get("feedback"))
    except ValueError as exc:
        raise web.HTTPBadRequest(text=_exc_text(exc))
    # feedback is durable knowledge about this home's preferences — remember it
    fact = f'Homeowner feedback on the "{cat["title"]}" insight card: {entry["text"]}'
    knowledge_store.add_fact(fact, source="feedback", category=cat_id)
    # The record of a press on a card, not a fact about the house.
    await _submit_memory(fact, record=True)
    return web.json_response(
        {"added": entry, "feedback": feedback_store.list_feedback(cat_id)})


async def h_feedback_delete(request: web.Request) -> web.Response:
    cat_id = request.match_info["id"]
    _feedback_category(cat_id)
    try:
        ts = int(request.match_info["ts"])
    except ValueError:
        raise web.HTTPBadRequest(text="bad feedback id")

    def remove() -> tuple[bool, list]:
        # Read back inside the same hop: two would be two trips off the loop
        # for one answer, and the list is what the tab repaints from.
        removed = feedback_store.remove_feedback(cat_id, ts)
        return removed, feedback_store.list_feedback(cat_id)

    removed, feedback = await asyncio.to_thread(remove)
    if not removed:
        raise web.HTTPNotFound(text="no such feedback entry")
    return web.json_response({"feedback": feedback})


def routes(app: web.Application) -> None:
    app.router.add_get("/api/prompts", h_prompts)
    app.router.add_get("/api/prompt/{id}/preview", h_prompt_preview)
    app.router.add_put("/api/prompt/{id}", h_prompt_put)
    app.router.add_delete("/api/prompt/{id}", h_prompt_delete)
    app.router.add_post("/api/user_category", h_user_category_create)
    app.router.add_put("/api/user_category/{id}", h_user_category_put)
    app.router.add_delete("/api/user_category/{id}", h_user_category_delete)
    app.router.add_get("/api/insight/{id}/feedback", h_feedback_list)
    app.router.add_post("/api/insight/{id}/feedback", h_feedback_add)
    app.router.add_delete("/api/insight/{id}/feedback/{ts}", h_feedback_delete)
