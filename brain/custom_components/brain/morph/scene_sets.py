"""What each of the house's scenes sets, for the pages.

A page sees when a scene was last applied and which entities it touches, never
what it sets them to, so a scene that turns the lights off read as the one in
use over a light somebody turned on since. Home Assistant holds the answer in
memory for the scenes it applies itself (``scenes.yaml``, a package): this
reads it from there (`told`, in morph/load) and says it again when the scenes
are reloaded. A scene another integration owns, or one ``scene.create`` made,
is not in the answer; scenes.js goes by its lights' own times then.
"""
from __future__ import annotations

from collections.abc import Callable

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later

# homeassistant/components/homeassistant/scene.py: DATA_PLATFORM and
# EVENT_SCENE_RELOADED.
PLATFORM = "homeassistant_scene"
RELOADED = "scene_reloaded"
SETTLE_S = 2  # the event is fired as the new scenes are still being added
# Kept in step with scenes.js's SCENE_SETS: what the highlight is judged by.
DOMAINS = ("light", "switch", "fan")


@callback
def told(hass: HomeAssistant) -> dict:
    """``{scene: {entity: [state, brightness]}}``, the brightness None where
    the scene names none."""
    out: dict = {}
    platform = hass.data.get(PLATFORM)
    for eid, scene in dict(getattr(platform, "entities", None) or {}).items():
        states = getattr(getattr(scene, "scene_config", None), "states", None)
        if not isinstance(states, dict) or getattr(scene, "from_service", False):
            continue
        out[eid] = {e: [s.state, s.attributes.get("brightness")] for e, s in states.items()
                    if e.partition(".")[0] in DOMAINS}
    return out


@callback
def start(hass: HomeAssistant, tell: Callable[[dict], None]) -> Callable[[], None]:
    """``tell`` is handed `told`'s answer after each reload of the scenes."""
    waiting: list = []

    @callback
    def _stop_waiting() -> None:
        while waiting:
            waiting.pop()()

    @callback
    def _now(_at) -> None:
        waiting.clear()
        tell(told(hass))

    @callback
    def _reloaded(_event: Event) -> None:
        _stop_waiting()
        waiting.append(async_call_later(hass, SETTLE_S, _now))

    unsub = hass.bus.async_listen(RELOADED, _reloaded)

    @callback
    def _stop() -> None:
        unsub()
        _stop_waiting()

    return _stop


__all__ = ["start", "told"]
