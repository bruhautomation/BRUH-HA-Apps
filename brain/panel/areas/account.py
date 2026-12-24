"""The Claude sign-in: checking it, and the guided flow."""
from __future__ import annotations

import asyncio
import time

from aiohttp import web

import engine
import journal
import run_queue

from areas.common import _claude, _exc_text
from areas.jobs import (
    AUTH_CHANGES, AUTH_CHECK, AUTH_RECHECK_S, AUTH_UNREACHABLE_RECHECK_S,
    _NETWORK_RE,
)


async def _check_auth_bg() -> None:
    asked_at = AUTH_CHANGES["count"]
    try:
        result = await _claude(engine.validate_auth, priority=run_queue.PRESS)
        if AUTH_CHANGES["count"] != asked_at:
            return
        error = str(result.get("error") or "")
        # A usage-limit refusal is the account answering the credential:
        # it is signed in and over its limit, and the remedy is to wait,
        # never to sign in again. Read as "failed" it told somebody to
        # redo a sign-in that was working, from every surface that reads
        # this verdict (health, the status line, the fault rows).
        outcome = ("ok" if result["ok"] else
                   journal.classify({"ok": False, "error": error}))
        limited = outcome == "rate_limited"
        # A check that never got an answer — timed out, or the network
        # could not reach Claude — says nothing about the credential. Read
        # as "failed" it put "Claude is not signed in, sign in again" on
        # Health while the house's DNS was down and the sign-in was fine.
        # It is its own state, rechecked soon, and never a sign-out.
        unreachable = (not result["ok"] and not limited
                       and (outcome == "timeout" or _NETWORK_RE.search(error)))
        AUTH_CHECK.update(
            state=("ok" if result["ok"] or limited
                   else "unreachable" if unreachable else "failed"),
            error="" if limited else error,
            limited=journal.scrub(error)[:200] if limited else "",
            checked_at=time.time(),
        )
    finally:
        # The guard below is only a guard while this is honest about
        # finishing — including when validate_auth raises.
        AUTH_CHECK["running"] = False
        if AUTH_CHANGES["count"] != asked_at and engine.get_auth():
            start_auth_check()


def start_auth_check(announce: bool = True) -> bool:
    """Begin a verification, unless one is already running. True if started.

    `running` is flipped **here**, synchronously, rather than inside the
    coroutine. `asyncio.create_task` only schedules — nothing in it runs
    until the loop yields — so a guard reading state its own task has not
    set yet is no guard at all, and two callers in one tick both spawn a
    real `claude -p`. That was already reachable through the polled
    `h_setup_status`, and `/api/status` is polled far harder.

    `announce` is what separates a check somebody asked for from one that
    is merely due. A sign-in is a moment with a person in front of it and
    "Verifying Claude…" is the answer to what they just did; a six-hourly
    re-verification is not news, and a chip appearing unbidden in the top
    bar — shifting its layout — while somebody reads a card is the "a
    status chip that is permanently green does not belong there" rule with
    the timing changed. An unannounced check leaves the previous verdict
    standing until it has a new one, which is also the more honest answer:
    the last thing we actually established is the best we know.
    """
    if AUTH_CHECK.get("running"):
        return False
    AUTH_CHECK["running"] = True
    if announce:
        AUTH_CHECK.update(state="checking", error="")
    asyncio.create_task(_check_auth_bg())
    return True


def _auth_verdict_is_stale(now: float | None = None) -> bool:
    """True when the last verdict is old enough to be worth re-earning.

    An unchecked or in-flight state is not stale — the first has no verdict
    to age and the second is already earning one.
    """
    state = AUTH_CHECK["state"]
    if state not in ("ok", "failed", "unreachable") or AUTH_CHECK.get("running"):
        return False
    now = time.time() if now is None else now
    # An unreachable check is no verdict, so it is earned again soon rather
    # than standing for six hours.
    every = AUTH_UNREACHABLE_RECHECK_S if state == "unreachable" else AUTH_RECHECK_S
    return now - (AUTH_CHECK["checked_at"] or 0) >= every


# -- auth -------------------------------------------------------------------

async def h_auth_token(request: web.Request) -> web.Response:
    body = await request.json()
    token = (body.get("token") or "").strip()
    try:
        saved = engine.save_auth(token)
    except ValueError as exc:
        raise web.HTTPBadRequest(text=_exc_text(exc))
    AUTH_CHANGES["count"] += 1
    start_auth_check()
    return web.json_response({"saved": True, "type": saved["type"]})


async def h_auth_logout(request: web.Request) -> web.Response:
    """Sign out.

    `shared` is read off the body rather than assumed, and the dialog ticks
    it: leaving the shared copy makes this button a no-op, because
    `engine.get_auth` finds that file on the very next request and reports
    the panel authenticated again — but the file may equally have been
    published from the terminal, and it is the one other add-ons read. So
    the choice is the person's and the consequence of each is on screen.
    """
    body = {}
    if request.can_read_body:
        try:
            body = await request.json()
        except (ValueError, TypeError):
            # A logout with no body is the old shape and still means logout;
            # it must not fail on the parse.
            body = {}
    engine.clear_auth(include_shared=bool(body.get("shared")))
    engine.SETUP_FLOW.cancel()
    AUTH_CHANGES["count"] += 1
    AUTH_CHECK.update(state="unchecked", error="", checked_at=0, limited="")
    return web.json_response({"cleared": True})


async def h_auth(request: web.Request) -> web.Response:
    """The whole credential picture, for the Claude account section.

    Separate from /api/status because that is polled on a timer by every
    open panel and this is read when a dialog opens: three `os.path.exists`
    and a couple of small reads is nothing once, and something on a poll.
    """
    return web.json_response({
        **engine.auth_overview(),
        "auth_check": AUTH_CHECK,
        "recheck_seconds": AUTH_RECHECK_S,
    })


async def h_auth_share(request: web.Request) -> web.Response:
    """Publish this login to the file the other BRUH add-ons read."""
    result = await asyncio.to_thread(engine.share_auth)
    if not result["shared"]:
        raise web.HTTPConflict(text={
            "not_signed_in": "There is no credential to share — sign in first.",
            "cli_login_cannot_be_shared":
                "Claude Code's own login is a short-lived session token it "
                "refreshes for itself. The shared file has nowhere to record a "
                "refresh, so a copy would stop working within hours and every "
                "add-on reading it would fail with nothing to say why. Sign in "
                "here (or run `ha login` in the classic terminal on the Ask tab) to mint a "
                "long-lived token that can be shared.",
            "unwritable":
                "Could not write to /config/.brain/secrets — check the add-on "
                "log for the reason.",
        }.get(result["reason"], result["reason"]))
    return web.json_response(engine.auth_overview())


async def h_auth_unshare(request: web.Request) -> web.Response:
    removed = await asyncio.to_thread(engine.unshare_auth)
    return web.json_response({**engine.auth_overview(), "removed": removed})


async def h_auth_recheck(request: web.Request) -> web.Response:
    """Verify the stored credential now, rather than at the next 6h ageing.

    The verdict is otherwise only ever re-earned lazily off /api/status, on
    `AUTH_RECHECK_S` — right for an unattended poll and useless to somebody
    who has just fixed their login in the terminal and is looking at a chip
    that still says it failed. This is the one press that costs a real
    `claude -p` turn on purpose, and it is announced because a person asked.
    """
    started = start_auth_check()
    return web.json_response({"started": started, "auth_check": AUTH_CHECK})


async def h_setup_start(request: web.Request) -> web.Response:
    """Begin a guided sign-in. `mode` picks which one — see `engine.FLOW_MODES`.

    An absent or unknown mode is the account sign-in, which is the one that
    can read your usage; the flow re-checks it, so nothing off the wire
    decides what gets run.
    """
    mode = ""
    if request.can_read_body:
        try:
            mode = str((await request.json()).get("mode") or "")
        except Exception:  # noqa: BLE001 — a body that is not JSON is no mode
            mode = ""
    status = await asyncio.to_thread(
        engine.SETUP_FLOW.start, mode or engine.DEFAULT_FLOW_MODE)
    AUTH_CHANGES["setup_pending"] = True
    return web.json_response(status)


async def h_setup_code(request: web.Request) -> web.Response:
    body = await request.json()
    code = (body.get("code") or "").strip()
    if not code:
        raise web.HTTPBadRequest(text="empty code")
    status = await asyncio.to_thread(engine.SETUP_FLOW.submit_code, code)
    return web.json_response(status)


async def h_setup_status(request: web.Request) -> web.Response:
    status = engine.SETUP_FLOW.status()
    # Once for each sign-in that finishes, whatever the last verdict was: the
    # usual reason to sign in again is a verdict that says it failed.
    if status["phase"] == "done" and AUTH_CHANGES["setup_pending"]:
        AUTH_CHANGES["setup_pending"] = False
        AUTH_CHANGES["count"] += 1
        start_auth_check()
    return web.json_response(status)


async def h_setup_cancel(request: web.Request) -> web.Response:
    engine.SETUP_FLOW.cancel()
    return web.json_response(engine.SETUP_FLOW.status())


def routes(app: web.Application) -> None:
    app.router.add_get("/api/auth", h_auth)
    app.router.add_post("/api/auth/token", h_auth_token)
    app.router.add_post("/api/auth/logout", h_auth_logout)
    app.router.add_post("/api/auth/share", h_auth_share)
    app.router.add_post("/api/auth/unshare", h_auth_unshare)
    app.router.add_post("/api/auth/recheck", h_auth_recheck)
    app.router.add_post("/api/auth/setup/start", h_setup_start)
    app.router.add_post("/api/auth/setup/code", h_setup_code)
    app.router.add_get("/api/auth/setup/status", h_setup_status)
    app.router.add_post("/api/auth/setup/cancel", h_setup_cancel)
