"""Crashes, the starting gate, and the help BRUH Browser asks for."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
import time
import traceback
from pathlib import Path

from aiohttp import web

import engine
import journal
import notify_router
import ownership

from areas.common import _findings_notify_target

log = logging.getLogger("brain")

# ---------------------------------------------------------------------------
# App wiring
# ---------------------------------------------------------------------------

# A route that raised is a fault the loop could not see. aiohttp answered
# 500, logged the traceback at its own logger and nothing else happened:
# no journal row, so no fault row in ⚙ › Diagnostics, no problem file with
# the log tail, no issue in the development loop — the one class of
# failure every other surface reports was invisible precisely when it
# was the panel's own. The middleware writes one journal row per
# (route, exception) per `CRASH_SPACING_S`, with the exception's type,
# message and the panel frame it came from, and re-raises: the answer
# the browser gets is unchanged, and a polled route that crashes every
# 2.5 s is one row every ten minutes rather than the whole journal.
CRASH_SPACING_S = 600
_CRASH_SEEN: dict[str, float] = {}
_ROUTE_SAFE_RE = re.compile(r"[^\x20-\x7e]")
_KNOWN_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})


def crash_error(exc: BaseException, panel_dir: str = "") -> str:
    """``TypeError: … @ server.py:1234`` — the message and the deepest
    frame inside the panel's own code, which is where a fix is aimed."""
    frames = traceback.extract_tb(exc.__traceback__) or []
    panel_dir = panel_dir or str(Path(__file__).resolve().parent.parent)
    # The middleware's own frame (where the exception passed through) is
    # in the panel too and is never where the fix goes.
    frame = next((f for f in reversed(frames)
                  if str(f.filename).startswith(panel_dir)
                  and f.name != "crash_middleware"), None)
    frame = frame or (frames[-1] if frames else None)
    where = ""
    if frame:
        path = Path(frame.filename)
        # An area is named with its folder: `areas/chat.py`, not `chat.py`.
        name = (f"areas/{path.name}" if path.parent.name == "areas" else path.name)
        where = f" @ {name}:{frame.lineno}"
    return f"{type(exc).__name__}: {exc}"[:200] + where


def note_crash(route: str, exc: BaseException, now: float | None = None) -> bool:
    """One journal row for an unhandled exception in a route. Returns
    whether a row was written (false inside the spacing window)."""
    now = time.time() if now is None else now
    key = f"{route}|{type(exc).__name__}"
    if now - _CRASH_SEEN.get(key, 0.0) < CRASH_SPACING_S:
        return False
    _CRASH_SEEN[key] = now
    if len(_CRASH_SEEN) > 200:
        for k in sorted(_CRASH_SEEN, key=_CRASH_SEEN.get)[:100]:
            _CRASH_SEEN.pop(k, None)
    journal.record("panel", "crash", error=crash_error(exc),
                   extra={"stage": route[:120]}, now=now)
    return True


# The start, split in two (see `on_startup`): the gate below holds a request
# that needs the slow half until it is done. `done` is created by
# on_startup on the running loop; before that (an app nobody started, a
# handler called directly) there is no gate at all.
_STARTUP: dict = {"done": None, "error": ""}
# How long a request waits for the start to finish before it is answered
# "starting" instead — well under any proxy's timeout, and long enough that
# an ordinary start (and every test's) is simply waited out.
STARTING_WAIT_S = float(os.environ.get("BRAIN_STARTING_WAIT_S", "8"))
STARTING_PAGE_WAIT_S = 1.5
# What may answer before the start is done: the readiness probe, the
# panel's own files, and the terminal (ttyd is not ours to gate).
_STARTING_OPEN = ("/api/ready", "/terminal", "/theme.js", "/style.css", "/app.js",
                  "/docs.js", "/favicon.svg", "/house-layer.js")
STARTING_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>brAIn is starting</title>
<style>
:root { color-scheme: light dark; }
body { margin: 0; min-height: 100vh; display: grid; place-items: center;
  font: 16px/1.5 system-ui, sans-serif; background: Canvas; color: CanvasText; }
p { padding: 0 16px; text-align: center; }
</style></head>
<body data-brain-starting>
<p>brAIn is starting… this page opens by itself in a moment.</p>
<script>
(function poll(delay) {
  setTimeout(function () {
    fetch("api/ready", { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (d && d.ready) location.reload();
        else poll(Math.min(delay * 2, 5000));
      })
      .catch(function () { poll(Math.min(delay * 2, 5000)); });
  }, delay);
})(500);
</script>
</body></html>
"""


def startup_ready() -> bool:
    done = _STARTUP.get("done")
    return done is None or done.is_set()


async def _wait_started(timeout: float) -> bool:
    done = _STARTUP.get("done")
    if done is None or done.is_set():
        return True
    try:
        await asyncio.wait_for(asyncio.shield(done.wait()), timeout)
    except asyncio.TimeoutError:
        return False
    return True


@web.middleware
async def starting_middleware(request: web.Request, handler):
    """Bound first, gated until the slow half of the start is done.

    A request that needs it waits up to ``STARTING_WAIT_S`` and is then
    answered rather than held: the page's root with a small page that
    reloads itself once ``/api/ready`` says so, and an API route with a
    plain 503 ``{"starting": true}`` the panel can retry — never a proxy's
    502 because nothing was listening yet.
    """
    if startup_ready():
        return await handler(request)
    path = request.path
    if path.startswith(_STARTING_OPEN):
        return await handler(request)
    if path in ("/", "/index.html"):
        if await _wait_started(STARTING_PAGE_WAIT_S):
            return await handler(request)
        return web.Response(text=STARTING_PAGE, content_type="text/html",
                            headers={"Cache-Control": "no-store"})
    if await _wait_started(STARTING_WAIT_S):
        return await handler(request)
    return web.json_response(
        {"starting": True, "error": "brAIn is starting — try again in a "
                                    "moment"},
        status=503, headers={"Retry-After": "2", "Cache-Control": "no-store"})


async def h_sibling_claude_login(request: web.Request) -> web.Response:
    """Lend brAIn's Claude account sign-in to BRUH Browser (`sibling_login`).

    Answers only BRUH Browser's own token, never a refresh token, and never
    a setup-token or an API key. When the token has less left than the
    caller needs, the tracker's own renewal is run first.
    """
    import sibling_login
    if not sibling_login.caller_ok(request.headers.get("Authorization", "")):
        return web.json_response(
            {"ok": False, "error": "Only BRUH Browser, with its own token, is lent "
                                   "brAIn's Claude sign-in."},
            status=403, headers={"Cache-Control": "no-store"})
    path = engine._credentials_path()
    need = sibling_login.need_seconds(request.query.get("need"))
    left = sibling_login.seconds_left(path)
    renewal = ""
    if left is not None and left < need:
        script = os.path.join(os.environ.get("BRAIN_SCRIPTS_DIR", "/opt/scripts"),
                              "usage-limits-tracker.py")
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, script, "--renew-under", str(int(need)),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, err = await asyncio.wait_for(proc.communicate(), timeout=40)
            # The tracker's one word (renewed, rate_limited, rejected, …),
            # so the refusal can say which, and its reason in the log.
            renewal = (out.decode(errors="replace").strip().splitlines() or [""])[-1][:40]
            log.info("renewing the account sign-in for BRUH Browser: %s%s",
                     renewal or f"no answer (exit {proc.returncode})",
                     (" — " + err.decode(errors="replace").strip()[-400:]) if err.strip() else "")
        except (OSError, asyncio.TimeoutError) as exc:
            renewal = "failed"
            log.warning("could not renew the account sign-in for BRUH Browser: %s", exc)
    other = False
    if sibling_login.seconds_left(path) is None:
        other = bool(await asyncio.to_thread(engine.get_auth))
    status, answer = sibling_login.lend(path, other_sign_in=other, renewal=renewal)
    return web.json_response(answer, status=status,
                             headers={"Cache-Control": "no-store"})


_BROWSER_HELP_LAST = {"at": 0.0}
# Human checks waiting on a tap, by their one-time code (never stored).
_BROWSER_HUMAN: dict[str, dict] = {}
_BROWSER_HUMAN_TASKS: set = set()


def _browser_human_remember(code: str, row: dict) -> None:
    import sibling_login
    now = row["at"]
    for old in [c for c, r in _BROWSER_HUMAN.items()
                if now - r["at"] > sibling_login.HUMAN_KEEP_S]:
        _BROWSER_HUMAN.pop(old, None)
    while len(_BROWSER_HUMAN) >= 20:
        _BROWSER_HUMAN.pop(next(iter(_BROWSER_HUMAN)))
    _BROWSER_HUMAN[code] = row


def _browser_human_on_bus(event_type: str, data: dict) -> None:
    """A tap of "Yes, I'm here" on a BRUH Browser human check: pass the
    code back to BRUH Browser, which clicks the box. Only a code brAIn sent
    in that notification is passed on, once."""
    if event_type != "mobile_app_notification_action" or not isinstance(data, dict):
        return
    import sibling_login
    parsed = sibling_login.parse_human_action(data.get("action"))
    if not parsed:
        return
    task, code = parsed
    row = _BROWSER_HUMAN.pop(code, None)
    if row is None or row.get("task") != task:
        log.info("a BRUH Browser human-check button was pressed that brAIn did not send "
                 "or already passed on")
        return
    try:
        job = asyncio.get_running_loop().create_task(_browser_human_tap(row, code))
    except RuntimeError:
        return
    _BROWSER_HUMAN_TASKS.add(job)
    job.add_done_callback(_BROWSER_HUMAN_TASKS.discard)


async def _browser_human_tap(row: dict, code: str) -> None:
    """Hand the tap to BRUH Browser, then say how it went on the same
    notification (the companion app replaces one with the same tag)."""
    import aiohttp

    import ha_data
    said = await _browser_human_send(row, code)
    log.info("BRUH Browser human check for errand %s: %s", row["task"], said[:120])
    try:
        await ha_data.send_notification(
            row["service"], "BRUH Browser", said,
            data={"tag": row["tag"]} if row.get("tag") else None)
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, RuntimeError) as exc:
        log.warning("could not say how the human check went: %s", exc)


async def _browser_human_send(row: dict, code: str) -> str:
    """POST the code to BRUH Browser's `/api/tasks/<id>/human-check` →
    the sentence to show on the phone."""
    import aiohttp

    import ha_data
    import sibling_login
    slug = str(row.get("slug") or "")
    if not sibling_login.help_panel_path(slug):
        return "BRUH Browser could not be found to pass your answer on."
    try:
        with open(sibling_login.BROWSER_TOKEN_FILE, encoding="utf-8") as fh:
            token = fh.read().strip()
    except OSError:
        token = ""
    if not token:
        return "BRUH Browser's token could not be read; open BRUH Browser and tick the box."
    supervisor = os.environ.get("BRAIN_SUPERVISOR_API", "http://supervisor")
    host = slug.replace("_", "-")
    try:
        async with aiohttp.ClientSession() as session:
            if ha_data.SUPERVISOR_TOKEN:
                try:
                    async with session.get(
                            f"{supervisor}/addons/{slug}/info",
                            headers={"Authorization": f"Bearer {ha_data.SUPERVISOR_TOKEN}"},
                            timeout=aiohttp.ClientTimeout(total=10)) as res:
                        info = await res.json(content_type=None)
                    host = str(((info or {}).get("data") or {}).get("hostname") or host)
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                    pass
            async with session.post(
                    f"http://{host}:8105/api/tasks/{row['task']}/human-check",
                    json={"code": code},
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=aiohttp.ClientTimeout(total=30)) as res:
                answer = await res.json(content_type=None)
                ok = res.status == 200
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
        return f"BRUH Browser did not answer ({str(exc)[:80]}). Open it and tick the box."
    answer = answer if isinstance(answer, dict) else {}
    text = str(answer.get("said") if ok else answer.get("error") or "")
    return " ".join(text.split())[:240] or ("Clicked." if ok else "BRUH Browser said no.")


async def h_sibling_browser_help(request: web.Request) -> web.Response:
    """A BRUH Browser errand stopped to ask a person: tell their phone, with
    a picture of the browser's screen (`sibling_login.help_*`).

    Answers only BRUH Browser's own token. Goes to the notifier brAIn's
    findings go to, at once (a person started the errand and it is waiting
    on them), with the picture and a link to BRUH Browser's page only where
    the notifier is the companion app, which is the one that reads them.
    """
    import ha_data
    import sibling_login
    quiet = {"Cache-Control": "no-store"}
    if not sibling_login.caller_ok(request.headers.get("Authorization", "")):
        return web.json_response(
            {"ok": False, "error": "Only BRUH Browser, with its own token, may ask "
                                   "brAIn to notify a phone for it."},
            status=403, headers=quiet)
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        body = None
    if not isinstance(body, dict):
        return web.json_response({"ok": False, "error": "Send a JSON object."},
                                 status=400, headers=quiet)
    service, _severity = _findings_notify_target()
    if not service:
        return web.json_response(
            {"ok": False, "reason": "no_notifier",
             "error": "brAIn has no phone to notify. Choose one in brAIn, Settings, "
                      "Notifications."}, status=409, headers=quiet)
    now = time.time()
    if now - _BROWSER_HELP_LAST["at"] < sibling_login.HELP_EVERY_S:
        return web.json_response(
            {"ok": False, "reason": "too_soon",
             "error": "A message about BRUH Browser went out a moment ago."},
            status=429, headers=quiet)
    _BROWSER_HELP_LAST["at"] = now
    title, message = sibling_login.help_message(body)
    data: dict = {}
    pictured = False
    if notify_router.can_answer(service):
        data.update(notify_router.open_link(
            service, sibling_login.help_panel_path(body.get("slug")) or None))
        image = await asyncio.to_thread(sibling_login.help_image, body.get("image"))
        if image:
            data["image"] = image
            pictured = True
        task = "".join(c for c in str(body.get("task") or "") if c.isalnum())[:24]
        if task:
            data["tag"] = f"bruh-browser-{task}"
        action = sibling_login.human_action(task, sibling_login.human_code(body))
        if action:
            # "Yes, I'm here": one tap, by a person, ticks the human check.
            # iOS asks for Face ID or the passcode first.
            path = sibling_login.help_panel_path(body.get("slug"))
            data["actions"] = [{"action": action, "title": "Yes, I'm here: click it",
                                "authenticationRequired": True}] + (
                [{"action": "URI", "title": "Open the browser", "uri": path}] if path else [])
            _browser_human_remember(sibling_login.human_code(body), {
                "task": task, "slug": str(body.get("slug") or ""), "service": service,
                "tag": data.get("tag") or "", "at": now})
    try:
        await ha_data.send_notification(service, title, message, data=data or None)
    except Exception as exc:  # noqa: BLE001 — said back to BRUH Browser, not raised
        log.warning("BRUH Browser's request for help could not be sent via %s: %s",
                    service, exc)
        return web.json_response(
            {"ok": False, "reason": "send_failed",
             "error": f"The notification could not be sent ({str(exc)[:160]})."},
            status=502, headers=quiet)
    log.info("told %s that a BRUH Browser errand is waiting%s", service,
             " (with a picture)" if pictured else "")
    return web.json_response({"ok": True, "picture": pictured}, headers=quiet)


async def h_ready(request: web.Request) -> web.Response:
    """Whether the start has finished — what the starting page polls."""
    return web.json_response({"ready": startup_ready(),
                              "error": _STARTUP.get("error") or ""},
                             headers={"Cache-Control": "no-store"})


# Read by somebody other than the panel's own page and this container: the
# Supervisor's watchdog, and BRUH Browser with its token (`sibling_login`
# checks it).
_OPEN_TO_THE_NETWORK = frozenset((
    "/api/health", "/api/sibling/claude-login", "/api/sibling/browser-help"))


@web.middleware
async def door_middleware(request: web.Request, handler):
    """Answer Home Assistant's ingress proxy, whose callers it has signed
    in, and this container (the hooks, scripts and MCP server on loopback).

    The port is on the add-ons' internal network because the proxy calls
    from there, and so does every other app on the machine: without this
    each of them could read the memory, send a prompt or type into the
    terminal. Reads are refused too, since what this panel holds is the
    household's own conversations. A website open in this container's own
    browser is refused as well (`ownership.from_a_website`)."""
    if (ownership.from_ingress(request) or request.path in _OPEN_TO_THE_NETWORK
            or (ownership.from_loopback(request)
                and not ownership.from_a_website(request))):
        return await handler(request)
    return web.json_response(
        {"error": "Open brAIn from Home Assistant's sidebar."}, status=403,
        headers={"Cache-Control": "no-store"})


@web.middleware
async def crash_middleware(request: web.Request, handler):
    try:
        return await handler(request)
    except (web.HTTPException, asyncio.CancelledError):
        raise
    except Exception as exc:
        # The caller hung up (a phone locking, a tab closing): nobody is
        # left to answer and nothing of ours broke, so it is a cancel, not
        # a crash: no journal row, no fault, no report. Only when the
        # caller's own connection is gone or closing: a reset or broken
        # pipe from something the handler called (an outbound session)
        # while the caller is still connected is a real fault.
        tr = request.transport
        if isinstance(exc, ConnectionError) and (tr is None or tr.is_closing()):
            log.info("client disconnected from %s: %s", request.method
                     if request.method in _KNOWN_METHODS else "?",
                     type(exc).__name__)
            return web.Response(status=499)
        # What is written is the router's own canonical pattern and a
        # method from a fixed list — never the caller's path or verb, which
        # is what a log line or a journal row must not be built from
        # (CodeQL's log-injection rule). A request that matched no route
        # raised HTTPNotFound above and never reaches here, so the
        # fallback names the absence rather than quoting the path.
        route = "(no route)"
        try:
            resource = request.match_info.route.resource
            if resource is not None:
                route = _ROUTE_SAFE_RE.sub("?", str(resource.canonical))[:120]
        except Exception:  # noqa: BLE001 — the absence is enough
            pass
        method = request.method if request.method in _KNOWN_METHODS else "?"
        log.exception("unhandled error in %s %s", method, route)
        try:
            note_crash(f"{method} {route}", exc)
        except Exception:  # noqa: BLE001 — accounting never fails the answer
            pass
        if getattr(request.writer, "output_size", 0) > 0:
            raise       # an answer that has begun can only be cut off
        said = ("brAIn could not do that: something went wrong on its side. "
                "The add-on log says what.")
        if request.path.startswith("/api/"):
            return web.json_response({"error": said}, status=500)
        return web.Response(text=said, status=500)


def routes(app: web.Application) -> None:
    app.router.add_get("/api/ready", h_ready)
    app.router.add_get("/api/sibling/claude-login", h_sibling_claude_login)
    app.router.add_post("/api/sibling/browser-help", h_sibling_browser_help)
