"""What a phone would cut off or make too small on a card of the dashboard.

Morph asks after it has changed a card and before it says the change is made
(`morph/service/cardcheck.py`): the dashboard is drawn once in the page brAIn
photographs it in, at a phone's width, and each card named is measured there
by Morph's own rules. The picture itself is thrown away.
"""
from __future__ import annotations

import asyncio
import logging
import shutil
import tempfile
from pathlib import Path

from aiohttp import web

import devloop.preview
import devloop.screen_targets
import devloop.screens
import occasions
import ownership
import textclip

import areas.devloop_api as devloop_api_area
from areas.common import _json_body

log = logging.getLogger("brain")

MAX_CARDS = 12
PHONE = (390, 844, True, "light")
# A picture somebody asked for may be under way; this one waits its turn.
WAIT_S = 150


async def h_card_faults(request: web.Request) -> web.Response:
    """``{"cards": [ids]}`` → ``{"cards": {id: [faults]}}``, with only the
    cards that could be measured in it. Loopback only."""
    if not ownership.from_loopback(request):
        return web.json_response({"error": ownership.LOOPBACK_ONLY}, status=403)
    wanted = (await _json_body(request)).get("cards")
    ids = [c for c in wanted if isinstance(c, str) and devloop.preview.FOCUS_ID_RE.match(c)][:MAX_CARDS] \
        if isinstance(wanted, list) else []
    if not ids:
        return web.json_response({"error": "no cards were named"}, status=400)
    if not devloop.screens.find_browser():
        return web.json_response({"error": "Chromium is not installed on this box"}, status=503)
    states = await devloop_api_area.house_states()
    if states is None:
        return web.json_response({"error": "could not read the house"}, status=503)
    target = devloop.screen_targets.harness_targets(devloop_api_area._own_panel_url(), {"Morph": ""})[0]
    scr = {**target["screens"][0], "measure": ids}
    tmp = Path(tempfile.mkdtemp(prefix="brain-card-check-"))
    try:
        async with asyncio.timeout(WAIT_S), devloop_api_area.screenshot_lock():
            result = await devloop.screens.capture(
                tmp, confidential=devloop.screens.confidential_strings(
                    states, await asyncio.to_thread(occasions.load)),
                aliases=None, views=[PHONE], targets=[{**target, "screens": [scr]}], own=False)
    except Exception as exc:  # noqa: BLE001 — a sentence, never a 500
        return web.json_response({"error": f"the cards could not be measured: {textclip.said(exc)}"[:300]},
                                 status=502)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not result.get("shots"):
        return web.json_response({"error": "the dashboard could not be drawn"}, status=502)
    return web.json_response({"cards": result["shots"][0].get("cards") or {}})


def routes(app: web.Application) -> None:
    app.router.add_post("/api/morph/card-faults", h_card_faults)
