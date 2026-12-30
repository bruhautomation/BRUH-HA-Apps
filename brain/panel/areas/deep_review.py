"""Cameras brAIn may look at, and the deep review."""
from __future__ import annotations

import asyncio
import logging
import re
import time

from aiohttp import web

import camera_policy
import deep_review
import engine
import episodes
import findings_store
import last_message
import numfmt
import run_queue
import settings_store
import usage_store

import areas.card_runs as card_runs_area
import areas.weekly as weekly_area
from areas.options import _answer, log_safe
from areas.common import (
    _FACTS_CTX, _NAMES, _claude, _json_body, _local_now, _record_usage, _tok,
)

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# Cameras: which ones brAIn may look at when nobody is at the panel
#
# `camera_policy` holds the rules. The MCP server asks `/api/camera/permit`
# before every governed frame (voice, a task, the Resident's grant), and
# the ⚙ dialog lists what there is to allow off the last checks pass's
# registry — never a fetch for the dialog's own sake.
# ---------------------------------------------------------------------------

def _house_day(now: float) -> str:
    return _local_now(now).strftime("%Y-%m-%d")


async def h_camera_permit(request: web.Request) -> web.Response:
    """One governed look: allowed, and counted, or refused with a sentence."""
    body = await _json_body(request)
    entity = str(body.get("entity_id") or "")
    channel = str(body.get("channel") or "")
    raw_grant = body.get("grant")
    grant = None
    if isinstance(raw_grant, str) and raw_grant.strip():
        grant = [c.strip().lower() for c in raw_grant.split(",") if c.strip()]
    elif isinstance(raw_grant, list):
        grant = [str(c).strip().lower() for c in raw_grant if str(c).strip()]
    now = time.time()
    try:
        opted = settings_store.load().get("camera_confirm") or []
    except Exception:  # noqa: BLE001 — unreadable settings allow no camera
        opted = []
    allowed, reason = await asyncio.to_thread(
        camera_policy.permit, entity, channel, grant, opted,
        _house_day(now), now)
    if allowed:
        log.info("camera look allowed: %s for %s", log_safe(entity),
                 log_safe(channel) or "a run")
    else:
        log.info("camera look refused: %s for %s — %s", log_safe(entity),
                 log_safe(channel) or "a run",
                 str(reason).replace("\r", " ").replace("\n", " "))
    return web.json_response({"allowed": allowed, "reason": reason})


# What a camera's own name is made of when it names only a stream of it: Home
# Assistant leaves the device out of an entity's own name.
_STREAM_WORDS = frozenset(
    "camera cam channel stream main sub high medium low resolution quality hd "
    "sd live view feed video profile mainstream substream fluent clear "
    "balanced snapshot snapshots image lens rtsp insecure".split())


def _camera_title(row: dict, entity_id: str) -> str:
    """The camera or its place, never only the stream ("Channel 1"): a name
    with no other word in it is said after the device's, or the room's, or
    where those say no more, the recorder's or the integration's."""
    def bare(name: str) -> bool:
        return all(w in _STREAM_WORDS or w.isdigit()
                   for w in re.findall(r"\w+", name.casefold()))
    name = str(row.get("name") or "")
    if name and name != entity_id and not bare(name):
        return name
    if name == entity_id:
        name = ""
    place = next((str(row[k]) for k in ("device_name", "area", "recorder")
                  if row.get(k) and not bare(str(row[k]))), "") \
        or episodes.integration_name(row.get("platform") or "")
    return " ".join(filter(None, (place, name))) or entity_id


def _camera_there(entity_id: str) -> bool:
    """Whether Home Assistant has this camera to look at. One that is
    disabled there is still in its registry and has no state. Before the
    first checks pass nothing is known, and none is said to be gone."""
    live = _FACTS_CTX.get("entities")
    return not live or entity_id in live


def cameras_on(settings: dict) -> int:
    """How many cameras brAIn may look at on its own, and can."""
    return sum(_camera_there(c) for c in settings.get("camera_confirm") or [])


def _cameras_payload() -> dict:
    now = time.time()
    try:
        opted = settings_store.load().get("camera_confirm") or []
    except Exception:  # noqa: BLE001
        opted = []
    known = sorted({e for e in (set(_NAMES) | set(_FACTS_CTX.get("entities") or ()))
                    if str(e).startswith("camera.")} | set(opted))
    spent, error = camera_policy.used(_house_day(now))
    return {
        "cameras": [{"entity_id": c,
                     "name": _camera_title(_NAMES.get(c) or {}, c),
                     "there": _camera_there(c),
                     "device": (_NAMES.get(c) or {}).get("device_name") or "",
                     "area": (_NAMES.get(c) or {}).get("area") or "",
                     "allowed": c in opted} for c in known],
        "allowed": list(opted),
        "per_day": camera_policy.PER_DAY,
        "used_today": spent,
        "error": error,
        # The list comes off the last checks pass, and a dialog that says
        # "no cameras" before that pass has run is a dialog that is wrong.
        "registry_read": bool(_FACTS_CTX.get("entities")),
    }


async def h_cameras(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_cameras_payload))


def _camera_diagnostics() -> dict:
    payload = _cameras_payload()
    return {"allowed": len(payload["allowed"]), "per_day": payload["per_day"],
            "used_today": payload["used_today"], "error": payload["error"]}


# ---------------------------------------------------------------------------
# The deep review: the one run a person presses for on the top tier
#
# `deep_review` holds the rules (what it is told, what it may say, the
# store and the estimate); this is the plumbing. It is reachable from one
# route and nothing else — no loop, no request drain, no card — because
# the job is PRESS_ONLY and `engine.planned(..., pressed=True)` is the one
# call that may name it. `test_deep_review` holds that by walking the
# module for every caller.
# ---------------------------------------------------------------------------

DEEP_REVIEW_STATE: dict = {"running": False, "starting": False,
                           "started_at": 0.0, "last_error": "",
                           "last_at": 0.0}
_DEEP_REVIEW_TASKS: set = set()


def _deep_review_payload() -> dict:
    """What the House tab shows: the last review, the history, the price."""
    stored = deep_review.load()
    try:
        plan_tokens = usage_store.budget_state(
            settings_store.load()).get("plan_session_tokens")
    except Exception:  # noqa: BLE001 — a price nobody can read is still a button
        plan_tokens = None
    model, effort = engine.planned(deep_review.JOB, pressed=True)
    reviews = stored["reviews"]
    return {
        "running": bool(DEEP_REVIEW_STATE["running"]
                        or DEEP_REVIEW_STATE["starting"]),
        "started_at": int(DEEP_REVIEW_STATE["started_at"]),
        "last_error": DEEP_REVIEW_STATE["last_error"],
        "error": stored["error"],
        "latest": reviews[0] if reviews else None,
        "history": [{"id": r.get("id"), "at": r.get("at"),
                     "tokens": r.get("tokens")} for r in reviews[1:]],
        "estimate": deep_review.estimate(reviews, plan_tokens),
        "model": model, "effort": effort,
        "authenticated": bool(engine.get_auth()),
    }


async def _run_deep_review() -> None:
    """One review, start to finish. Never raises into the loop."""
    now = time.time()
    try:
        findings_text = await asyncio.to_thread(findings_store.prompt_block)
        # With its date: after a quiet week it is not this week's.
        report = last_message.report(weekly_area.WEEKLY_STATE)
        written = numfmt.day(report["written_at"])
        prompt = deep_review.frame(
            findings=findings_text,
            house=await card_runs_area._house_prompt_block(now),
            memory=await asyncio.to_thread(card_runs_area._memory_block),
            weekly=(f"Written {written}.\n" if written else "") + report["text"])
        model, effort = engine.planned(deep_review.JOB, pressed=True)
        result = await _claude(
            engine.run_analyst, prompt, deep_review.SYSTEM, model,
            deep_review.TIMEOUT_S, deep_review.MAX_TURNS, "deep_review",
            job=deep_review.JOB, effort=effort, schema=deep_review.SCHEMA,
            priority=run_queue.PRESS)
        note = ""
        fallback = (deep_review.credit_fallback(model, result.get("error"))
                    if not result.get("ok") else "")
        if fallback:
            # Fable refused for usage credits: the same press, one tier down,
            # and the review says so rather than failing having read nothing.
            log.info("deep review: %s needs usage credits; running on %s",
                     model, fallback)
            model, note = fallback, deep_review.CREDITS_NOTE
            result = await _claude(
                engine.run_analyst, prompt, deep_review.SYSTEM, model,
                deep_review.TIMEOUT_S, deep_review.MAX_TURNS, "deep_review",
                job=deep_review.JOB, effort=effort, schema=deep_review.SCHEMA,
                priority=run_queue.PRESS)
        cost = _record_usage(result, "deep-review")
        if not result.get("ok"):
            DEEP_REVIEW_STATE["last_error"] = str(
                result.get("error") or "the review did not answer")[:300]
            log.warning("deep review failed: %s", DEEP_REVIEW_STATE["last_error"])
            return
        review = deep_review.parse(_answer(result))
        if review is None:
            DEEP_REVIEW_STATE["last_error"] = (
                "the review answered, but not with anything that could be read")
            log.warning("deep review: %s", DEEP_REVIEW_STATE["last_error"])
            return
        review["tokens"] = int(cost.get("total") or 0)
        review["model"] = str(model or "")
        if note:
            review["note"] = note
        await asyncio.to_thread(deep_review.save, review)
        DEEP_REVIEW_STATE["last_error"] = ""
        DEEP_REVIEW_STATE["last_at"] = time.time()
        log.info("deep review filed: %d observation(s), %s tokens",
                 len(review["observations"]), _tok(review["tokens"]))
    except Exception as exc:  # noqa: BLE001 — a press must not kill the loop
        DEEP_REVIEW_STATE["last_error"] = f"the review stopped: {exc}"[:300]
        log.warning("deep review crashed: %s", exc)
    finally:
        DEEP_REVIEW_STATE["running"] = False
        DEEP_REVIEW_STATE["starting"] = False


def _start_deep_review() -> bool:
    """Claim the run. The flag flips SYNCHRONOUSLY (`start_auth_check`'s
    rule), and the task is held: the loop keeps only a weak reference."""
    if DEEP_REVIEW_STATE["running"] or DEEP_REVIEW_STATE["starting"]:
        return False
    DEEP_REVIEW_STATE["starting"] = True
    DEEP_REVIEW_STATE["started_at"] = time.time()

    async def go() -> None:
        DEEP_REVIEW_STATE["running"] = True
        DEEP_REVIEW_STATE["starting"] = False
        await _run_deep_review()

    try:
        task = asyncio.create_task(go())
    except RuntimeError:
        DEEP_REVIEW_STATE["starting"] = False
        raise
    _DEEP_REVIEW_TASKS.add(task)
    task.add_done_callback(_DEEP_REVIEW_TASKS.discard)
    return True


async def h_deep_review(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_deep_review_payload))


async def h_deep_review_run(request: web.Request) -> web.Response:
    """Start a review now. A press, and the only door to the job.

    Skips the usage budget — "asking by hand always runs" — and needs a
    credential, because a press that cannot reach Claude is a press that
    should say so rather than start.
    """
    if not engine.get_auth():
        return web.json_response(
            {"error": "connect your Claude account first"}, status=400)
    if not _start_deep_review():
        return web.json_response({"error": "a review is already running"},
                                 status=409)
    return web.json_response(await asyncio.to_thread(_deep_review_payload))


def _deep_review_diagnostics() -> dict:
    """Whether a review is running, when one last landed, and why one did not."""
    stored = deep_review.load()
    latest = stored["reviews"][0] if stored["reviews"] else {}
    return {
        "running": bool(DEEP_REVIEW_STATE["running"]
                        or DEEP_REVIEW_STATE["starting"]),
        "kept": len(stored["reviews"]),
        "last_at": int(latest.get("at") or 0),
        "last_tokens": latest.get("tokens"),
        "last_error": DEEP_REVIEW_STATE["last_error"],
        "store_error": stored["error"],
    }


def routes(app: web.Application) -> None:
    app.router.add_get("/api/deep-review", h_deep_review)
    app.router.add_post("/api/deep-review/run", h_deep_review_run)
    app.router.add_post("/api/camera/permit", h_camera_permit)
    app.router.add_get("/api/cameras", h_cameras)
