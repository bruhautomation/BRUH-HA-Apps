"""The development loop's screenshots, harness and buttons."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import shutil
import tempfile
import time
from pathlib import Path

from aiohttp import web

import backlog
import devloop.github
import devloop.harness
import devloop.icons
import devloop.screen_targets
import devloop.screens
import devloop.siblings
import devloop.streams
import devloop.upstream
import devloop_archive
import features
import occasions
import ownership
import textclip

import areas.devloop_house as devloop_house_area
import areas.diagnostics as diagnostics_area
import areas.own_work as own_work_area
import areas.voice as voice_area
from areas.options import BIND_PORT
from areas.common import _NAMES, _json_body, person_only

log = logging.getLogger("brain")


def _own_panel_url() -> str:
    return f"http://127.0.0.1:{BIND_PORT}/"


def _error_text(err) -> str:
    return str(err.get("text") if isinstance(err, dict) else err)


async def _screen_catalog() -> dict:
    """Every screen brAIn can photograph besides its own: the other BRUH
    add-ons' panels over the hassio network, and their cards and Morph in
    brAIn's harness page. ``{"targets", "versions", "unreached"}``; never
    raises — a Supervisor that will not answer leaves brAIn's own panel."""
    located = await asyncio.to_thread(devloop.screen_targets.locate,
                                      devloop.siblings._get)
    located["targets"] += devloop.screen_targets.harness_targets(
        _own_panel_url(), located["versions"])
    return located


SCREENSHOT_LOCK: asyncio.Lock | None = None
SCREENSHOT_TIMEOUT_S = 120


def screenshot_lock() -> asyncio.Lock:
    """One browser at a time, whoever asks for a picture."""
    global SCREENSHOT_LOCK
    if SCREENSHOT_LOCK is None:
        SCREENSHOT_LOCK = asyncio.Lock()
    return SCREENSHOT_LOCK


async def house_states() -> list | None:
    """Every state, for what a picture must not hold; None when unread."""
    try:
        import aiohttp

        import ha_data
        async with aiohttp.ClientSession() as session:
            states = await ha_data._rest_get(session, "/states", timeout=60)
    except Exception:  # noqa: BLE001 — the caller says it could not be read
        return None
    return states if isinstance(states, list) else None


# What the chat may call Home Assistant's own dashboards by.
HA_SCREEN_NAMES = {"home assistant", "homeassistant", "ha", "dashboard", "dashboards", "lovelace"}


async def _ha_eyes(token: bool) -> dict | None:
    """Home Assistant's dashboards and tabs, and with ``token`` a short-lived
    sign-in for brAIn's own system user (the integration's ``morph/eyes``);
    None when the integration cannot say (not installed yet, an older one)."""
    try:
        import aiohttp

        import ha_data
        async with aiohttp.ClientSession() as session:
            out = await ha_data._ws_calls(session, [{"type": "morph/eyes", "token": bool(token)}])
    except Exception:  # noqa: BLE001 — no eyes is "not offered", said by the caller
        return None
    row = out[0] if out else {}
    return row.get("result") if row.get("ok") and isinstance(row.get("result"), dict) else None


async def h_devloop_screenshot(request: web.Request) -> web.Response:
    """One screen of brAIn or another BRUH add-on, photographed now and
    handed back — the chat's `screenshot` tool, so brAIn can look at a
    screen while somebody is talking to it about it.

    Loopback only: the MCP server asks here. Redacted exactly as the
    Screens stream redacts (the picture goes to the model, as a camera
    snapshot does), guarded exactly as it guards, and kept nowhere: the
    picture is written to a scratch folder and deleted with it. It needs
    no development loop switched on, because nothing leaves the box but
    the answer to the tool call. With no ``screen`` it lists the screens.
    """
    if not ownership.from_loopback(request):
        return web.json_response({"error": ownership.LOOPBACK_ONLY}, status=403)
    body = await _json_body(request)
    screens = devloop.screens
    if not screens.find_browser():
        return web.json_response({"error": "Chromium is not installed on this box"},
                                 status=503)
    located = await _screen_catalog()
    targets = [screens.own_target(_own_panel_url())] + located["targets"]
    want_addon = str(body.get("addon") or "brAIn").strip().lower()
    # Home Assistant's own dashboards, a tab each: listed whenever the
    # screens are listed, and signed in for only when one is photographed.
    if want_addon in HA_SCREEN_NAMES:
        want_addon = devloop.screen_targets.HA_PRODUCT.lower()
    photographing_ha = want_addon == devloop.screen_targets.HA_PRODUCT.lower() and bool(body.get("screen"))
    if photographing_ha or not body.get("screen"):
        eyes = await _ha_eyes(token=photographing_ha)
        if eyes and not photographing_ha:
            eyes = {**eyes, "access_token": "-"}  # listing only: nobody signs in
        targets += devloop.screen_targets.ha_targets(eyes or {})
        if photographing_ha and not eyes:
            located["unreached"][devloop.screen_targets.HA_PRODUCT] = (
                "brAIn's integration did not answer (it signs the picture in); "
                "restart Home Assistant once after updating brAIn")
    # "Task Manager" is BRUH Task Manager, as everywhere else.
    named = devloop.siblings.plain
    target = next((t for t in targets if named(t["product"]) == named(want_addon)), None)
    if target is None:
        why = next((w for n, w in located["unreached"].items()
                    if named(n) == named(want_addon)), "")
        return web.json_response({
            "error": (f"{body.get('addon')} cannot be photographed: {why}" if why
                      else f"no BRUH add-on called {body.get('addon')!r} is here"),
            "addons": sorted({t["product"] for t in targets})}, status=404)
    # One product can be drawn in more than one place (a panel of its own
    # AND its Lovelace card in the harness page): its screens are all of
    # them, and a picture is taken from the target the screen belongs to.
    family = [t for t in targets if t["product"].lower() == target["product"].lower()]
    listing = [{"screen": scr["slug"], "label": scr["label"]}
               for t in family for scr in t["screens"]]
    # "morph-dashboard#c_lamp", or `element` beside the screen: one card or
    # section, scrolled into view and cropped to, tapped or held open first.
    want, focus, why = screens.parse_focus(body.get("screen"), body.get("element"),
                                           body.get("press"))
    if why:
        return web.json_response({"error": why, "screens": listing}, status=400)
    if focus and target.get("sockets"):
        return web.json_response({"error": (
            "a Home Assistant dashboard is photographed a whole tab at a time, and "
            "nothing on it is pressed: ask for the tab (its screen name) without an element"),
            "screens": listing}, status=400)
    want = want.lower()
    if not want:
        # Every screen there is, not only this one's: asked with nothing,
        # the tool listed brAIn's own, and the chat concluded Morph's
        # dashboard and the cards could not be photographed.
        return web.json_response({"addon": target["product"], "screens": listing,
                                  "addons": [{"addon": p, "screens": [
                                      scr["slug"] for t in targets if t["product"] == p
                                      for scr in t["screens"]]}
                                      for p in dict.fromkeys(t["product"] for t in targets)]})
    scr = next((x for t in family for x in t["screens"]
                if want in (x["slug"].lower(), x["label"].lower())
                or (x.get("dashboard") and want.strip("/") == f"{x['dashboard']}/{x['view']}".lower())
                or x["slug"].lower().endswith("-" + want)
                or x["label"].lower().endswith("› " + want)), None)
    if scr is not None:
        target = next(t for t in family if scr in t["screens"])
    if scr is None:
        return web.json_response({"error": f"{target['product']} has no screen {want!r}",
                                  "screens": listing}, status=404)
    try:
        width = max(320, min(1920, int(body.get("width") or 390)))
    except (TypeError, ValueError):
        width = 390
    scheme = "dark" if body.get("scheme") == "dark" else "light"
    view = (width, 844 if width < 700 else 800, width < 700, scheme)
    states = await house_states()
    if states is None:
        return web.json_response({"error": ("could not read the house's calendars and "
                                            "addresses to blank them, so nothing was "
                                            "photographed")}, status=503)
    confidential = screens.confidential_strings(
        states, await asyncio.to_thread(occasions.load))
    # brAIn as the phone's sidebar shows it: framed by the shell,
    # under a top safe area, in the app's full screen or not, after a
    # scroll or a focus; the header's place and any outer scroll come back.
    shell = body.get("shell") is True
    after = str(body.get("after") or "").strip().lower()
    if after and after not in screens.SHELL_AFTER:
        return web.json_response({"error": "after must be scroll or focus",
                                  "screens": listing}, status=400)
    if shell or after:
        if target is not targets[0]:
            return web.json_response({"error": (
                "only brAIn's own screens are photographed framed by the sidebar "
                "shell or after a scroll or a focus"), "screens": listing}, status=400)
        if focus:
            return web.json_response({"error": (
                "a framed picture is of the whole screen: ask without an element"),
                "screens": listing}, status=400)
    if shell:
        try:
            inset = int(body.get("inset") if body.get("inset") is not None else (59 if width < 700 else 0))
        except (TypeError, ValueError):
            inset = 0
        scr = screens.shell_screen(scr, _own_panel_url(), inset=inset,
                                   fullscreen=body.get("fullscreen") is not False, after=after)
    elif after:
        scr = {**scr, "after": after, "layout": True}
    one = {**target, "screens": [{**scr, "focus": focus} if focus else scr]}
    if screenshot_lock().locked():
        return web.json_response({"error": "another screenshot is being taken"},
                                 status=409)
    tmp = Path(tempfile.mkdtemp(prefix="brain-screenshot-"))
    try:
        async with screenshot_lock():
            result = await asyncio.wait_for(
                screens.capture(tmp, confidential=confidential, aliases=None,
                                views=[view], targets=[one], own=False),
                SCREENSHOT_TIMEOUT_S)
        shots = result.get("shots") or []
        missing = [e for e in result.get("errors") or []
                   if isinstance(e, dict) and e.get("missing")]
        refused = [e for e in result.get("errors") or []
                   if isinstance(e, dict) and e.get("refused")]
        if not shots and refused:
            # An add-on too old to let brAIn read its page: unreached, said
            # plainly, as `locate` says it when the version is known.
            return web.json_response({
                "error": f"{target['product']} cannot be photographed: "
                         + _error_text(refused[0]).split(": ", 1)[-1],
                "screens": listing}, status=404)
        if not shots and missing:
            # Not a fault: the page simply has no such card. Said, so the
            # chat can ask for the right one.
            return web.json_response({"error": _error_text(missing[0]),
                                      "screens": listing}, status=404)
        if not shots and result.get("hidden"):
            return web.json_response({
                "error": f"{scr['label']} is not shown on this house: what it is for "
                         "is switched off or not installed", "screens": listing}, status=404)
        if not shots:
            return web.json_response({"error": "; ".join(
                _error_text(e) for e in result.get("errors") or [])[:300]
                or "the screen could not be photographed"}, status=502)
        shot = shots[0]
        data = (tmp / shot["name"]).read_bytes()
    except Exception as exc:  # noqa: BLE001 — a sentence, never a 500
        return web.json_response({"error": f"the screen could not be photographed: {textclip.said(exc)}"[:300]},
                                 status=502)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return web.json_response({
        "addon": target["product"], "screen": scr["label"], "width": width,
        **({"element": focus["id"], "press": focus["press"]} if focus else {}),
        "scheme": scheme, "png": base64.b64encode(data).decode(),
        "problems": result.get("problems") or [], "held": shot.get("held") or [],
        **({"errors": [_error_text(e) for e in result["errors"]]} if result.get("errors") else {}),
        **({"layout": shot["layout"]} if shot.get("layout") is not None else {})})


def _harness_refusal(request: web.Request) -> web.Response | None:
    if not ownership.from_loopback(request):
        return web.json_response({"error": ownership.LOOPBACK_ONLY}, status=403)
    return None


async def h_harness_page(request: web.Request) -> web.Response:
    """The page the BRUH cards and Morph are photographed in
    (`devloop/harness.py`). Loopback only."""
    refused = _harness_refusal(request)
    if refused:
        return refused
    # The catalog's own key, matched by equality, is what is drawn: the
    # string off the URL never reaches the page.
    asked = request.match_info["name"]
    key = next((k for k in devloop.harness.PAGES if k == asked), None)
    html = devloop.harness.page(key) if key else None
    if html is None:
        return web.json_response({"error": "no such preview"}, status=404)
    return web.Response(text=html, content_type="text/html",
                        headers={"Cache-Control": "no-store"})


def _harness_file(path: str) -> web.StreamResponse:
    if not path:
        return web.json_response({"error": "not on this box"}, status=404)
    return web.FileResponse(path, headers={"Content-Type": "text/javascript",
                                           "Cache-Control": "no-store"})


async def h_harness_js(request: web.Request) -> web.StreamResponse:
    refused = _harness_refusal(request)
    return refused or _harness_file(
        devloop.screen_targets.card_file(request.match_info["name"]))


async def h_harness_morph(request: web.Request) -> web.StreamResponse:
    refused = _harness_refusal(request)
    return refused or _harness_file(
        devloop.screen_targets.morph_module(request.match_info["name"]))


async def h_harness_morph_cards(request: web.Request) -> web.StreamResponse:
    refused = _harness_refusal(request)
    return refused or _harness_file(
        devloop.screen_targets.morph_card(request.match_info["name"]))


HARNESS_MSG_MAX = 20_000
# How long the harness page's question waits for Core. Below the page's own
# wait (`devloop.preview.ANSWERS_MAX_S`), so a Core that never answers is an
# error the page sees, not a request held until the capture's cleanup.
HARNESS_WS_TIMEOUT_S = 10


async def h_harness_ws(request: web.Request) -> web.Response:
    """The harness page's WebSocket, for reads only: one question to Core
    through the Supervisor, refused unless `screen_targets.allowed_ws`
    lets it through, and answered with what `screen_targets.passed_on`
    leaves of it: whoever asks, no name a person typed into a registry."""
    refused = _harness_refusal(request)
    if refused:
        return refused
    raw = request.query.get("msg", "")
    if len(raw) > HARNESS_MSG_MAX:
        return web.json_response({"error": "too long"}, status=413)
    try:
        msg = json.loads(raw)
    except ValueError:
        return web.json_response({"error": "not JSON"}, status=400)
    why = devloop.screen_targets.allowed_ws(msg)
    if why:
        return web.json_response({"error": why}, status=403)
    msg = {k: v for k, v in msg.items() if k != "id"}
    try:
        import aiohttp

        import ha_data
        async with aiohttp.ClientSession() as session:
            calls = await asyncio.wait_for(ha_data._ws_calls(session, [msg]),
                                           HARNESS_WS_TIMEOUT_S)
    except asyncio.TimeoutError:
        return web.json_response({"error": "Home Assistant did not answer in time"},
                                 status=504)
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"error": f"Home Assistant did not answer: {textclip.said(exc)}"[:200]},
                                 status=502)
    first = calls[0] if calls else {}
    if not first.get("ok"):
        return web.json_response({"error": str(first.get("error") or "refused")[:200]},
                                 status=502)
    # The rooms the last checks pass knew an entity in, which are the names a
    # picture is cleaned of (`aliases.learn`).
    rooms = {str(row["area"]) for row in list(_NAMES.values()) if row.get("area")}
    return web.json_response({"result": devloop.screen_targets.passed_on(
        str(msg.get("type")), first.get("result"), rooms)})


async def h_harness_icons(request: web.Request) -> web.Response:
    """The drawings of the ``mdi:`` icons a harness page names, from the
    files Home Assistant serves its own page (`devloop/icons.py`)."""
    refused = _harness_refusal(request)
    if refused:
        return refused

    async def base() -> str:
        return devloop.screen_targets.ha_base(await _ha_eyes(False) or {})

    try:
        paths = await devloop.icons.paths(devloop.icons.wanted(request.query.get("names", "")), base)
    except Exception as exc:  # noqa: BLE001 — the page says its icons are blank
        return web.json_response({"error": f"Home Assistant did not send its icons: {textclip.said(exc)}"[:200]},
                                 status=502)
    return web.json_response({"paths": paths})


async def h_devloop_screen(request: web.Request) -> web.Response:
    """One redacted picture this box captured, for the review preview —
    the exact file that would be uploaded."""
    path = devloop.screens.local_file(devloop.data_dir(),
                                      request.match_info["capture"],
                                      request.match_info["name"])
    if path is None:
        return web.json_response({"error": "no such picture"}, status=404)
    return web.FileResponse(path, headers={"Cache-Control": "no-store"})


async def _devloop_look(topic: str) -> None:
    """A "What do you want to fix?" request, run as a press and sent
    straight away."""
    try:
        payload = await asyncio.to_thread(diagnostics_area._diagnostics_payload)
        out = await devloop_house_area._devloop_stream("look", payload, topic=topic, pressed=True)
        sent = await asyncio.to_thread(devloop.upstream.send_due)
        devloop_house_area.DEVLOOP_LOOKS["last"] = {"topic": topic, "at": time.time(),
                                 "result": out, "sent": sent}
    finally:
        devloop_house_area.DEVLOOP_LOOKS["running"] = ""


_DEVLOOP_TASKS: set = set()
# How long a press or a report waits to be told its issue number. Sending is
# a few seconds unless pictures are uploading, which is minutes: past this
# the answer says it is kept and being sent, and the pass goes on.
DEVLOOP_SEND_WAIT_S = 6


async def _devloop_send() -> dict:
    """Send what is ready: the pass's own answer, or ``{"sending": True}``
    when it is still at it after `DEVLOOP_SEND_WAIT_S`."""
    task = asyncio.create_task(asyncio.to_thread(devloop.upstream.send_due))
    _DEVLOOP_TASKS.add(task)
    task.add_done_callback(_DEVLOOP_TASKS.discard)
    done, _ = await asyncio.wait({task}, timeout=DEVLOOP_SEND_WAIT_S)
    out = task.result() if done else {"waiting": True}
    return {"sending": True} if out.get("waiting") else out


def _devloop_payload() -> dict:
    queue = devloop.upstream.listing()
    settings = devloop.load_settings()
    # The fixes this house has not installed, by the count and the apps that
    # Notes says them with: one number or one version alone named another
    # app's release as brAIn's.
    waits = backlog.upstream_counts(*own_work_area.upstream_waits(settings))
    status = devloop.upstream.status()
    status["fixes"] = {"waiting": waits["fixed"], "updates": waits["updates"]}
    if isinstance(status.get("efficacy"), dict):
        status["efficacy"]["awaiting_update"] = waits["fixed"]
    return {
        "settings": settings,
        "streams": devloop.catalog(),
        "hours": list(devloop.HOURS_CHOICES),
        "caps": {k: list(v) for k, v in devloop.CAP_LIMITS.items()},
        "looks": {"running": devloop_house_area.DEVLOOP_LOOKS["running"],
                  "last": _devloop_last_look(queue)},
        "token_set": devloop.token_set(),
        # The apps the Walkthrough may look at, one switch each.
        "walks": devloop_house_area._devloop_walk_rows(),
        "status": status,
        # Each row says whether it is archived, and why: the panel's own
        # note (`devloop_archive`), never a change to the loop's files.
        "queue": devloop_archive.decorate(queue, settings),
        "held": _devloop_held(),
        # A line under a stream that could not look on its last try
        # (`upstream.note_blind`), or cannot do its job on this box at all.
        "notes": {**devloop.upstream.blind_notes(),
                  **({} if devloop.screens.find_browser() else
                     {"screens": "Chromium is not on this box, so nothing can "
                                 "be photographed."})},
    }


def _devloop_held(now: float | None = None) -> dict:
    """Why a report marked to send may still be waiting: the day's cap.

    Send sends at once, so a row still `ready` afterwards was HELD, and
    the commonest holder is `max_issues_per_day` — counted, as `send_due`
    counts it, over issues this house created in the last 24 hours. The
    panel words a held row from this rather than promising a send ("will
    be sent" read as brAIn stalling). `frees_at` is when the oldest of
    today's issues leaves the window, which is when the next one can go.
    Read-only, and "could not tell" is `today: None`, never a full day.
    A limit of 0 is no limit (#797), and no limit is never full."""
    now = time.time() if now is None else now
    try:
        limit = int(devloop.load_settings().get("max_issues_per_day") or 0)
    except Exception:  # noqa: BLE001 — a payload field, never a 500
        limit = 0
    today, frees_at = None, 0.0
    try:
        stamps = sorted(devloop.upstream.issues_today(None, now).values())
        today = len(stamps)
        if limit > 0 and stamps and today >= limit:
            frees_at = stamps[max(0, today - limit)] + 86400
    except Exception:  # noqa: BLE001
        today = None
    return {"limit": limit, "today": today,
            "full": limit > 0 and today is not None and today >= limit,
            "frees_at": frees_at}


def _devloop_last_look(queue: list[dict]) -> dict | None:
    """The last request, with what it became: each report's issue and what
    the cloud said about it, read off the queue rather than remembered,
    so a verdict that came back an hour later is on the same line."""
    last = devloop_house_area.DEVLOOP_LOOKS["last"]
    if not last:
        return None
    fps = ((last.get("result") or {}).get("fps") or [])
    by_fp = {r.get("fp"): r for r in queue}
    filed = [{k: by_fp[fp].get(k) for k in ("where", "state", "issue",
                                            "issue_url", "verdict")}
             for fp in fps if fp in by_fp]
    result = last.get("result") or {}
    # A pass that did not run says why: "skipped" was read as no error,
    # and a request nothing was filed for showed an empty reason.
    return {**last, "filed": filed,
            "error": result.get("error") or result.get("skipped")
            or (str(result.get("note") or "").rstrip(".") if result.get("refused") else ""),
            "note": result.get("note") or ""}


async def h_devloop_get(request: web.Request) -> web.Response:
    return web.json_response(await asyncio.to_thread(_devloop_payload))


async def h_devloop_put(request: web.Request) -> web.Response:
    """⚙ › Developer: what may leave the house and where it goes. A person's
    press, like the token, the Send a report waits for and a stream put back
    on its schedule. A session may look, run what is on and report."""
    person_only(request)
    try:
        body = await request.json()
    except ValueError:
        return web.json_response({"error": "expected JSON"}, status=400)
    if not isinstance(body, dict):
        return web.json_response({"error": "expected an object"}, status=400)
    changes = {k: body[k] for k in (
        "enabled", "autopilot", "repo", "review", "streams", "schedule", "walks",
        *devloop.CAP_LIMITS, *devloop.NUMBER_LIMITS, "house_login",
        "names_out") if k in body}
    if isinstance(changes.get("walks"), dict) and any(
            on is True for on in changes["walks"].values()):
        # An app that is not here cannot be switched on for looking: the
        # switch would say brAIn looks at something it never can.
        apps = {a["key"]: a for a in await asyncio.to_thread(devloop_house_area._devloop_walk_apps, True)}
        for key, on in changes["walks"].items():
            app = apps.get(key)
            if on is True and app is not None and not app["installed"]:
                return web.json_response(
                    {"error": f"{app['name']} cannot be looked at: {app['why']}"},
                    status=400)
    try:
        await asyncio.to_thread(devloop.save_settings, changes)
    except ValueError as exc:
        return web.json_response({"error": textclip.said(exc)}, status=400)
    # The development loop is a switch in ⚙ › Features too.
    await asyncio.to_thread(features.publish)
    # Development mode is part of what a new terminal window is told.
    await asyncio.to_thread(voice_area._write_terminal_prompt)
    return web.json_response(await asyncio.to_thread(_devloop_payload))


async def h_devloop_token(request: web.Request) -> web.Response:
    person_only(request)
    if request.method == "DELETE":
        await asyncio.to_thread(devloop.forget_token)
        return web.json_response(await asyncio.to_thread(_devloop_payload))
    try:
        body = await request.json()
    except ValueError:
        return web.json_response({"error": "expected JSON"}, status=400)
    try:
        await asyncio.to_thread(devloop.save_token, (body or {}).get("token"))
    except ValueError as exc:
        return web.json_response({"error": textclip.said(exc)}, status=400)
    return web.json_response(await asyncio.to_thread(_devloop_payload))


async def h_devloop_test(request: web.Request) -> web.Response:
    """Whether the token can see the repository, and that it is private.
    Sends nothing."""
    token = await asyncio.to_thread(devloop.read_token)
    repo = (await asyncio.to_thread(devloop.load_settings))["repo"]
    if not token or not repo:
        return web.json_response({"ok": False,
                                  "error": "set a repository and a token first"})
    ok, why = await asyncio.to_thread(devloop.github.check_repo, token, repo)
    return web.json_response({"ok": ok, "error": why})


async def h_devloop_run(request: web.Request) -> web.Response:
    """Run now: every switched-on stream, or one named ``{"stream": ...}``."""
    if not await asyncio.to_thread(devloop.enabled):
        return web.json_response({"error": "the development loop is off"},
                                 status=409)
    try:
        body = await request.json() if request.can_read_body else {}
    except ValueError:
        body = {}
    stream = str((body or {}).get("stream") or "")
    if stream:
        if stream not in devloop.STREAMS or stream == "look":
            return web.json_response({"error": f"unknown stream: {stream}"},
                                     status=400)
        if devloop.upstream.STATE["running"]:
            return web.json_response({"error": "a pass is already running"},
                                     status=409)
        devloop.upstream.STATE["running"] = True
        try:
            payload = await asyncio.to_thread(diagnostics_area._diagnostics_payload)
            ran = {stream: await devloop_house_area._devloop_stream(stream, payload, pressed=True)}
            sent = await asyncio.to_thread(devloop.upstream.send_due)
        finally:
            devloop.upstream.STATE["running"] = False
        out = {"ran": ran, "sent": sent}
    else:
        out = await devloop_house_area._devloop_tick(force=True)
    return web.json_response({**out, **await asyncio.to_thread(_devloop_payload)})


async def h_devloop_walk(request: web.Request) -> web.Response:
    """Look now: one walkthrough of one app, ``{"app": key}``, whether or
    not its switch is on — the press for a week with tokens to spare. It
    still spends one of the day's Claude runs, and says so when there is
    none left."""
    if not await asyncio.to_thread(devloop.enabled):
        return web.json_response({"error": "the development loop is off"},
                                 status=409)
    body = await _json_body(request)
    # The key is taken from the catalog, never the caller's string.
    app = next((k for k in devloop.WALK_APPS if k == str(body.get("app") or "")), "")
    if not app:
        return web.json_response({"error": "unknown app"}, status=400)
    if devloop.upstream.STATE["running"]:
        return web.json_response({"error": "a pass is already running"}, status=409)
    devloop.upstream.STATE["running"] = True
    try:
        payload = await asyncio.to_thread(diagnostics_area._diagnostics_payload)
        try:
            walked = await devloop_house_area._devloop_walks(payload, dict(_NAMES), pressed=True, only=app)
        except Exception as exc:  # noqa: BLE001 — said on the row, never a 500
            log.warning("devloop: the look at %s failed: %s", app, exc)
            walked = {"error": textclip.said(exc)[:200]}
        sent = await asyncio.to_thread(devloop.upstream.send_due)
    finally:
        devloop.upstream.STATE["running"] = False
    return web.json_response({"walked": walked, "sent": sent,
                              **await asyncio.to_thread(_devloop_payload)})


async def h_devloop_look(request: web.Request) -> web.Response:
    """What do you want to fix?: the owner's words, turned by one
    read-only run into the issue that would fix it. Started and never
    awaited (a run is minutes; a request is not)."""
    if not await asyncio.to_thread(devloop.enabled):
        return web.json_response({"error": "the development loop is off"},
                                 status=409)
    try:
        body = await request.json()
    except ValueError:
        return web.json_response({"error": "expected JSON"}, status=400)
    topic = textclip.clip(" ".join(str((body or {}).get("topic") or "").split()),
                          devloop.streams.OWNER_WORDS_CHARS)
    if not topic:
        return web.json_response({"error": "say what you want fixed"},
                                 status=400)
    if devloop_house_area.DEVLOOP_LOOKS["running"]:
        return web.json_response(
            {"error": f"still working on: {devloop_house_area.DEVLOOP_LOOKS['running']}"},
            status=409)
    if await asyncio.to_thread(devloop.upstream.runs_left) <= 0:
        return web.json_response({"error": "today's run cap is spent"},
                                 status=409)
    # Flipped before the task exists: create_task only schedules, so two
    # presses in one tick would otherwise both pass the guard above.
    devloop_house_area.DEVLOOP_LOOKS["running"] = topic
    task = asyncio.create_task(_devloop_look(topic))
    _DEVLOOP_TASKS.add(task)
    task.add_done_callback(_DEVLOOP_TASKS.discard)
    return web.json_response({"started": topic,
                              **await asyncio.to_thread(_devloop_payload)},
                             status=202)


def _sibling_log_state(obs: dict) -> str:
    """What reading one add-on's log came to: "read", "empty", or
    "unreadable: <why>". The Supervisor's refusal arrives either as an
    error the collector caught (`log_error`) or as its JSON error body in
    place of the log; both are a log nobody has read, not a clean one."""
    if obs.get("log_error"):
        return f"unreadable: {str(obs['log_error'])[:200]}"
    text = str(obs.get("log") or "").strip()
    if not text:
        return "empty"
    if text.startswith("{"):
        try:
            body = json.loads(text)
        except ValueError:
            body = None
        if isinstance(body, dict) and body.get("result") == "error":
            why = str(body.get("message") or "the Supervisor refused")[:200]
            return f"unreadable: {why}"
    return "read"


async def h_bruh_addons(request: web.Request) -> web.Response:
    """Every installed BRUH add-on: its state, version, the distinct errors
    in its log and what Home Assistant logged about its integration. The
    chat's `bruh_addon_status` tool reads this; it changes nothing."""
    collected = await devloop_house_area._bruh_addons(setup=True)
    if collected.get("error"):
        return web.json_response({"error": collected["error"]}, status=503)
    want = str(request.query.get("addon") or "").strip().lower()
    every = devloop.siblings.status(collected)
    logs = {str(o.get("slug")): _sibling_log_state(o)
            for o in collected.get("addons") or [] if isinstance(o, dict)}
    for row in every:
        state = logs.get(str(row.get("slug")), "read")
        row["log"] = state
        if state.startswith("unreadable"):
            # No list at all, rather than an empty one: [] read as "its log
            # has no errors" on add-ons whose log could not be read (#657).
            row["log_errors"] = None
    rows = [r for r in every if not want or want in str(r["addon"]).lower()
            or want == str(r["slug"]).lower()]
    installed = {r["addon"] for r in every}
    return web.json_response({
        "addons": rows,
        "not_installed": [s["name"] for s in devloop.siblings.CATALOG
                          if s["name"] not in installed],
    })


# What each field of the chat's report may hold. The owner's words (`asked`)
# are the requirement and keep the stream's generous limit; `what` is
# brAIn's finding, kept whole in the body while the title line takes a
# short cut of it. Every cut is `textclip.clip` — a word boundary and an
# ellipsis. These were bare slices at 300 and 500, and a chat that put the
# owner's words and its diagnosis into `what` filed a 300-character fragment
# ending mid-word with nothing else behind it.
REPORT_FIELDS = {"title": 100, "what": devloop.streams.FINDING_CHARS,
                 "asked": devloop.streams.OWNER_WORDS_CHARS, "evidence": 6000,
                 "done_when": devloop.streams.DONE_CHARS}


def report_row(body: dict) -> tuple[dict | None, str]:
    """A report the chat wrote, as a `look` row; ``(None, why)`` for one
    that cannot be filed. Pure, so a test can hand it the body."""
    body = body if isinstance(body, dict) else {}
    # The title is one line; the rest keep their own lines (evidence is
    # quoted as it was read, and the owner's words as they were typed).
    fields = {k: textclip.clip(" ".join(str(body.get(k) or "").split()) if k == "title"
                               else str(body.get(k) or "").strip("\n").rstrip(), n)
              for k, n in REPORT_FIELDS.items()}
    add_to = body.get("add_to")
    if add_to is not None and (not isinstance(add_to, int) or isinstance(add_to, bool)
                               or add_to < 1):
        return None, "add_to is the number of an issue this house filed"
    if not (fields["title"] or add_to) or not fields["what"].strip():
        return None, "a report needs a title and what is wrong"
    addon = str(body.get("addon") or "brAIn").strip()
    spec = devloop.siblings.spec_by_name(addon)
    # Morph is brAIn's half since 4.0: its report is brAIn's, released
    # with brAIn, and its title leads with Morph, which is what the cloud
    # routes a fix to brAIn's Morph code by. The tool still offers it.
    morph = addon.lower() == "morph"
    if addon.lower() != "brain" and not spec and not morph:
        return None, ("addon must be brAIn, Morph or one of: "
                      + ", ".join(devloop.siblings.PRODUCTS))
    parts = []
    if fields["asked"].strip():
        parts.append("The owner said:\n\n> " + fields["asked"].strip().replace("\n", "\n> "))
    parts.append("brAIn looked in the chat and found:\n\n" + fields["what"].strip())
    if fields["evidence"].strip():
        fence = "`" * 3
        parts.append("Evidence brAIn read:\n\n" + fence + "\n"
                     + fields["evidence"].replace(fence, "'" * 3) + "\n" + fence)
    if fields["done_when"].strip():
        parts.append(f"**Done when:** {fields['done_when'].strip()}")
    summary = textclip.clip(" ".join(fields["what"].split()), devloop.streams.WHAT_CHARS)
    row = {"where": f"Fix: {fields['title']}", "what": summary,
           "detail": "", "body": "\n\n".join(parts), "ux": body.get("ui") is True,
           **{k: " ".join(body[k].split()) for k in ("you_see", "you_try")
              if isinstance(body.get(k), str)}}
    if spec:
        row.update(where=f"{spec['name']} · {row['where']}", product=spec["name"])
    elif morph:
        row["where"] = f"Morph · {row['where']}"
    if add_to:
        # A comment on an issue already filed, which waits, is read and is
        # sent as any report is: its own row, keyed by what it says.
        row.update(where=f"Adds to #{add_to}", add_to=add_to, ux=False,
                   key=f"add:{add_to}:{row['body']}")
    return row, ""


def report_said(entry: dict, sent: dict, held: dict, status: dict) -> str:
    """What became of a report just made, in the words the person is told.
    It says filed only with the number GitHub gave: a report still on this
    box is kept, and says what it waits for."""
    number, adds = entry.get("issue"), entry.get("where") if entry.get("add_to") else ""
    if entry.get("state") == "sent" and number:
        return f"Added to #{number}." if adds else f"Filed as #{number}."
    kept = f"Kept ({adds[:1].lower() + adds[1:]})" if adds else "Kept"
    if entry.get("state") == "pending":
        return f"{kept}. It is waiting for Send in ⚙ › Developer."
    if entry.get("state") == "discarded":
        return ("Not kept: this same report was deleted in ⚙ › Developer before, "
                "so brAIn does not send it.")
    if sent.get("sending"):
        return f"{kept}, and being sent now. Its number will be in ⚙ › Developer."
    why = str(entry.get("error") or sent.get("error") or sent.get("skipped")
              or status.get("error") or "")
    if why:
        return f"{kept}, not sent yet: {why}. brAIn tries again by itself."
    if held.get("full") and not adds:
        return (f"{kept}. Today's limit of {held.get('limit')} new issues is used, "
                "so it goes out when there is room.")
    return f"{kept}. It goes out within the hour."


async def h_devloop_report(request: web.Request) -> web.Response:
    """A report the chat wrote, after looking: the add-on it is about, what
    is wrong, the evidence brAIn read and the owner's own words. Filed into
    the `look` stream exactly as a *What do you want to fix?* request is —
    the same review setting, caps, redaction and owner check afterwards —
    with no second Claude run, because the conversation already was one.

    With ``add_to`` it is a comment on an issue this house filed. A title
    already reported today files nothing and is answered with that issue."""
    if not await asyncio.to_thread(devloop.enabled):
        return web.json_response(
            {"error": "the development loop is off: turn it on in ⚙ › Features"},
            status=409)
    try:
        body = await request.json()
    except ValueError:
        return web.json_response({"error": "expected JSON"}, status=400)
    row, why = report_row(body)
    if row is None:
        return web.json_response({"error": why}, status=400)
    up = devloop.upstream
    if row.get("add_to"):
        why = await asyncio.to_thread(up.add_to_refusal, row["add_to"])
        if why:
            return web.json_response({"error": why}, status=409)
    elif first := await asyncio.to_thread(up.filed_today, row["where"]):
        number = int(first.get("issue") or 0)
        return web.json_response({
            "filed": False, "duplicate": True, "issue": number or None,
            "say": ("Nothing new was filed: this was already reported today"
                    + (f" as #{number}. To add what is new, call report_bug again "
                       f"with add_to {number}." if number else
                       ", and is waiting to be sent in ⚙ › Developer. What is new "
                       "can be added once it has a number.")
                    + " For a different problem, give it a different title.")})
    products = {}
    if row.get("product"):
        products = devloop.siblings.products(await devloop_house_area._bruh_addons())
    payload = await asyncio.to_thread(diagnostics_area._diagnostics_payload)
    out = await asyncio.to_thread(up.ingest, "look", [row], payload,
                                  dict(_NAMES), products=products)
    if out.get("error"):
        return web.json_response({"error": out["error"]}, status=500)
    if out.get("refused"):
        return web.json_response({"error": out["note"]}, status=409)
    # Kept from here on, whatever sending does.
    sent = await _devloop_send()
    fp = up.row_key("look", row)
    entry = next((e for e in await asyncio.to_thread(up.listing)
                  if e.get("fp") == fp), {})
    say = report_said({**entry, "add_to": row.get("add_to")}, sent,
                      await asyncio.to_thread(_devloop_held),
                      {"error": up.STATE["error"]})
    return web.json_response({
        "filed": entry.get("state") == "sent" and bool(entry.get("issue")),
        "kept": True, "say": say, "fp": fp, "state": entry.get("state"),
        "issue": entry.get("issue"), "issue_url": entry.get("issue_url")}, status=201)


async def h_devloop_unslow(request: web.Request) -> web.Response:
    """Put a stream the cloud's verdicts slowed back on its own schedule.
    The name is checked against the catalog; it arrives off the URL."""
    person_only(request)
    name = request.match_info["name"]
    if name not in devloop.STREAMS:
        return web.json_response({"error": "no such stream"}, status=404)
    done = await asyncio.to_thread(devloop.upstream.unslow, name)
    return web.json_response({"unslowed": done,
                              **await asyncio.to_thread(_devloop_payload)})


async def h_devloop_item(request: web.Request) -> web.Response:
    """Exactly what would be sent for one fingerprint — composed by the
    function the sender calls, so the preview cannot disagree with it."""
    doc = await asyncio.to_thread(devloop.upstream.preview,
                                  request.match_info["fp"])
    if doc is None:
        return web.json_response({"error": "no such report"}, status=404)
    return web.json_response(doc)


def _fps_from(body) -> list[str]:
    fps = (body or {}).get("fps") if isinstance(body, dict) else None
    if not isinstance(fps, list):
        return []
    return [f for f in fps[:200] if isinstance(f, str)
            and devloop.upstream.FP_RE.match(f)]


async def h_devloop_archive(request: web.Request) -> web.Response:
    """Archive or unarchive reports in ⚙'s list: `{fps, archived}`. A
    panel-side note only — nothing is sent, nothing in the loop changes."""
    try:
        body = await request.json()
    except ValueError:
        return web.json_response({"error": "expected JSON"}, status=400)
    fps = _fps_from(body)
    if not fps:
        return web.json_response({"error": "no reports named"}, status=400)
    archived = (body or {}).get("archived", True) is not False
    moved = await asyncio.to_thread(devloop_archive.set_archived, fps, archived)
    return web.json_response({"moved": moved,
                              **await asyncio.to_thread(_devloop_payload)})


async def h_devloop_send_many(request: web.Request) -> web.Response:
    """Send several reports in one press: each is marked as its own Send
    would mark it, then ONE pass sends what the day's cap allows. The
    answer names what went and, for the rest, the panel reads why off the
    rows (`devHeldReason`) — the same words a single Send's toast uses."""
    person_only(request)
    try:
        body = await request.json()
    except ValueError:
        return web.json_response({"error": "expected JSON"}, status=400)
    fps = _fps_from(body)
    if not fps:
        return web.json_response({"error": "no reports named"}, status=400)
    marked, refused = [], []
    for fp in fps:
        ok = await asyncio.to_thread(devloop.upstream.mark, fp, "ready")
        (marked if ok else refused).append(fp)
    out: dict = {}
    if marked:
        out = await _devloop_send()
    return web.json_response({**out, "marked": marked, "refused": refused,
                              **await asyncio.to_thread(_devloop_payload)})


async def h_devloop_item_verb(request: web.Request) -> web.Response:
    person_only(request)
    verb = request.match_info["verb"]
    state = {"send": "ready", "discard": "discarded"}.get(verb)
    if state is None:
        return web.json_response({"error": "unknown action"}, status=404)
    done = await asyncio.to_thread(devloop.upstream.mark,
                                   request.match_info["fp"], state)
    if not done:
        return web.json_response({"error": "no such report, or already sent"},
                                 status=404)
    out: dict = {}
    if state == "ready":
        out = await _devloop_send()
    return web.json_response({**out, **await asyncio.to_thread(_devloop_payload)})


def routes(app: web.Application) -> None:
    app.router.add_get("/api/devloop", h_devloop_get)
    app.router.add_put("/api/devloop", h_devloop_put)
    app.router.add_put("/api/devloop/token", h_devloop_token)
    app.router.add_delete("/api/devloop/token", h_devloop_token)
    app.router.add_post("/api/devloop/test", h_devloop_test)
    app.router.add_post("/api/devloop/run", h_devloop_run)
    app.router.add_post("/api/devloop/report", h_devloop_report)
    app.router.add_get("/api/bruh_addons", h_bruh_addons)
    app.router.add_post("/api/devloop/look", h_devloop_look)
    app.router.add_post("/api/devloop/walk", h_devloop_walk)
    app.router.add_post("/api/devloop/stream/{name}/unslow", h_devloop_unslow)
    app.router.add_get("/api/devloop/item/{fp}", h_devloop_item)
    app.router.add_get("/api/devloop/screen/{capture}/{name}", h_devloop_screen)
    app.router.add_post("/api/devloop/screenshot", h_devloop_screenshot)
    app.router.add_get("/devloop/harness/js/{name}", h_harness_js)
    app.router.add_get("/devloop/harness/morph/{name}", h_harness_morph)
    app.router.add_get("/devloop/harness/morph_cards/{name}", h_harness_morph_cards)
    # A house's card that imports Morph's kit by the path Home Assistant
    # serves it at (`/morph_cards/<name>.js`) finds it here too, by name,
    # under the one root; loopback only, like the rest of the harness.
    app.router.add_get("/morph_cards/{name}", h_harness_morph_cards)
    app.router.add_get("/devloop/harness/ws", h_harness_ws)
    app.router.add_get("/devloop/harness/icons", h_harness_icons)
    app.router.add_get("/devloop/harness/{name}", h_harness_page)
    app.router.add_post("/api/devloop/item/{fp}/{verb}", h_devloop_item_verb)
    app.router.add_post("/api/devloop/archive", h_devloop_archive)
    app.router.add_post("/api/devloop/send", h_devloop_send_many)
