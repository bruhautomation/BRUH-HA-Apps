"""Morph's half of the brAIn integration, and the one sidebar entry.

Morph was an add-on and an integration of its own until brAIn 4.0
(docs/design/brain-morph-merge.md). Its service runs in brAIn's container
now; this is the half that has to run inside Home Assistant: the panel's
modules and the dashboard's card code (static.py), the panel's websocket
commands (websocket.py), and the sidebar entry itself.

The sidebar entry is brAIn's SHELL (`frontend/shell.js`): a custom panel,
because Morph hosts Lovelace cards with the live ``hass``, which only a page
inside Home Assistant's own frontend has. It holds brAIn's own page in a
frame (Insights, Ask, Memory, Settings) and Morph drawn natively as the
Home tab while the Morph dashboard is switched on. The panel is registered
whatever the switch says, and re-registered when the switch or the
assistant's name changes, so the sidebar always says the name the house
gave brAIn.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import timedelta

from homeassistant.components import frontend
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval

from . import came_back, cardtypes, eyes, lovelace, scene_sets, themes, websocket
from .bridge import send_request
from .switches import read_features
from .const import (
    CARDS_DIR,
    CARDS_URL,
    DOMAIN,
    ELEMENT,
    PANEL_ICON,
    PANEL_TITLE,
    PANEL_URL,
    SHELL_BEAT_S,
    SHELL_MARK,
    STATIC_BASE,
    VERSION,
)

FEATURE_POLL_S = 5
# Loaded on every Home Assistant page: Morph's cards, the card types brAIn
# builds and the layer on a dashboard brAIn may change (frontend/morph-ha.js).
EXTRA_JS = f"{STATIC_BASE}/{VERSION}/morph-ha.js"


def panel_spec(features: dict) -> dict:
    """What the sidebar entry is for these switches: the title is the
    assistant's name, and with the dashboard off the panel is brAIn's alone,
    which was always administrators only."""
    return {
        "title": features.get("name") or PANEL_TITLE,
        "require_admin": not features.get("morph"),
    }


def _panel_config(features: dict) -> dict:
    return {
        "version": VERSION,
        "cards_url": CARDS_URL,
        "morph": bool(features.get("morph")),
        "_panel_custom": {
            "name": ELEMENT,
            "embed_iframe": False,
            "trust_external": False,
            # shell.js loads Morph's boot.js, which loads Morph's own copy
            # when a changed one fails.
            "module_url": f"{STATIC_BASE}/{VERSION}/shell.js",
        },
    }


@callback
def _register_panel(hass: HomeAssistant, features: dict, update: bool) -> None:
    spec = panel_spec(features)
    kw = dict(component_name="custom", sidebar_title=spec["title"], sidebar_icon=PANEL_ICON,
              frontend_url_path=PANEL_URL, config=_panel_config(features),
              require_admin=spec["require_admin"])
    if not update:
        try:
            frontend.async_register_built_in_panel(hass, **kw)
            return
        except ValueError:
            # Still registered from before a reload of the entry: replace it.
            pass
    try:
        frontend.async_register_built_in_panel(hass, **kw, update=True)
    except TypeError:
        # A core without `update`: take it down and put it back.
        frontend.async_remove_panel(hass, PANEL_URL)
        frontend.async_register_built_in_panel(hass, **kw)


def write_mark(path=SHELL_MARK) -> None:
    """Say the shell is registered, so brAIn may hide its own ingress
    entry. Never raises: a mark that could not be written only means the
    ingress entry stays, which is a second way in, not none."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        scratch = path.with_name(f".{path.name}.{time.time_ns()}")
        scratch.write_text(json.dumps({"url": PANEL_URL, "at": int(time.time()), "version": VERSION}),
                           encoding="utf-8")
        scratch.replace(path)
    except OSError:
        pass  # the ingress entry stays; see the docstring


def clear_mark(path=SHELL_MARK) -> None:
    try:
        path.unlink()
    except OSError:
        pass  # never written, or already gone


async def _register_static(hass: HomeAssistant) -> None:
    """Static paths cannot be unregistered, so this runs once per process.

    The panel's modules are served under a VERSIONED path so their relative
    imports carry the version too: a cache that held last release's
    engine.js beside this release's panel is the bug a query string on the
    entry module alone does not prevent. They come through a view rather
    than a static folder, because a module may be this house's own copy
    (static.py), and so does the dashboard's own card code, which brAIn
    rewrites while somebody is looking.
    """
    data = hass.data.setdefault(DOMAIN, {})
    if data.get("static"):
        return
    from .static import MorphCardsView, MorphStaticView
    await hass.async_add_executor_job(lambda: CARDS_DIR.mkdir(parents=True, exist_ok=True))
    hass.http.register_view(MorphCardsView(hass))
    hass.http.register_view(MorphStaticView(hass))
    data["static"] = True
    # Morph's cards work on any dashboard whatever the switches say: a card
    # on a dashboard must not turn into an error when the Morph panel is off.
    frontend.add_extra_js_url(hass, EXTRA_JS)


@callback
def _note_start(hass: HomeAssistant) -> None:
    """When Home Assistant started, for the pages (util.js, `setStarted`).

    A start gives every entity a new ``last_changed``, which a card would print
    as when a door was closed. ``boot`` is the oldest time any entity has (the
    process holds none from before it), ``ready`` is when the start was over.
    Set up on a Home Assistant that is already running (a first install, a
    reload) there is no start to record, and an earlier record stays.
    """
    data = hass.data.setdefault(DOMAIN, {})
    if hass.state is CoreState.running or "started" in data:
        return
    now = time.time()
    data["started"] = {"boot": min([now, *(s.last_changed.timestamp() for s in hass.states.async_all())]),
                       "ready": None}

    @callback
    def _ready(_event: Event) -> None:
        data["started"]["ready"] = time.time()
        # Morph's page reads any part of it again, a dashboard its card types.
        websocket.notify(hass, ("state", "types"))

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _ready)


async def async_setup(hass: HomeAssistant) -> Callable[[], None]:
    """Set Morph's half up once for the process; returns the teardown."""
    data = hass.data.setdefault(DOMAIN, {})
    _note_start(hass)
    await _register_static(hass)
    await cardtypes.async_setup(hass)
    websocket.async_register(hass)
    features = await hass.async_add_executor_job(read_features)
    data["features"] = features
    _register_panel(hass, features, update=False)
    await hass.async_add_executor_job(write_mark)
    data["mark_at"] = time.time()
    unsub_watch = websocket.start_watcher(hass)
    unsub_back = came_back.start(hass, lambda rows: websocket.notify(hass, (), back=rows))
    unsub_scenes = scene_sets.start(hass, lambda sets: websocket.notify(hass, (), scenes=sets))
    unsub_lovelace = lovelace.start(hass)
    eyes.register(hass)
    unsub_themes = themes.start(hass)

    async def _poll(_now=None) -> None:
        now = await hass.async_add_executor_job(read_features)
        if panel_spec(now) != panel_spec(data.get("features") or {}) or \
                now.get("morph") != (data.get("features") or {}).get("morph"):
            _register_panel(hass, now, update=True)
            websocket.notify(hass, ("features",))
        data["features"] = now
        if time.time() - data.get("mark_at", 0) >= SHELL_BEAT_S:
            await hass.async_add_executor_job(write_mark)
            data["mark_at"] = time.time()

    unsub_poll = async_track_time_interval(hass, _poll, timedelta(seconds=FEATURE_POLL_S))

    @callback
    def _renamed(event: Event) -> None:
        # An entity given a new id: the dashboard and the house's card files
        # follow it (#2085; morphd's `entity_renamed`, one commit with an
        # Undo), or a card goes on drawing "Unavailable" for a light that
        # is on. Only while the dashboard is on; the service checks too.
        d = event.data
        old, new = d.get("old_entity_id"), d.get("entity_id")
        if d.get("action") != "update" or not old or not new or old == new \
                or not (data.get("features") or {}).get("morph"):
            return
        hass.async_create_background_task(send_request("entity_renamed", {"old": old, "new": new}),
                                          "morph follows a renamed entity")

    unsub_renamed = hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, _renamed)

    @callback
    def _teardown() -> None:
        unsub_renamed()
        unsub_watch()
        unsub_back()
        unsub_scenes()
        unsub_lovelace()
        unsub_themes()
        unsub_poll()
        frontend.async_remove_panel(hass, PANEL_URL)
        hass.async_add_executor_job(clear_mark)

    return _teardown


async def async_retire_morph_entries(hass: HomeAssistant) -> int:
    """Remove the config entry the retired `morph` integration left behind.

    Its files are gone (brAIn's run.sh deletes them), so the entry can only
    ever fail to load and sit on Settings › Devices & services as an error
    about an integration that no longer exists."""
    removed = 0
    for entry in list(hass.config_entries.async_entries("morph")):
        await hass.config_entries.async_remove(entry.entry_id)
        removed += 1
    return removed
