"""When a thing that only came back last really changed, for the pages.

Home Assistant gives an entity a new ``last_changed`` when it answers again, so
a door that lost its connection and came back shut read as closed at the moment
it came back. The pages see no more than the states as they are now, and one
opened afterwards never saw the gap: this listens for it, and util.js's
`changedAt` reads what it kept (`told`, in morph/load and morph/types, and
each return as it happens).

Kept in memory only: Home Assistant's own start gives every entity a new time
too, and the pages leave those out by themselves (`_note_start`).
"""
from __future__ import annotations

from collections.abc import Callable

from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import CoreState, Event, HomeAssistant, callback

from .const import DOMAIN

GONE = ("unavailable", "unknown")


def _silent(state) -> bool:
    """Not answering, or not there at all: a reload takes an entity with no
    id of its own away and adds it again."""
    return state is None or state.state in GONE


@callback
def told(hass: HomeAssistant) -> dict:
    """``{entity_id: [came back, was so since]}`` in seconds, for each entity
    whose ``last_changed`` is only when it came back; the second is None where
    nobody saw what it was before."""
    kept = hass.data.setdefault(DOMAIN, {}).setdefault("came_back", {})
    for eid in [e for e, (at, _since) in kept.items()
                if (st := hass.states.get(e)) is None or st.last_changed.timestamp() != at]:
        del kept[eid]
    return {eid: list(row) for eid, row in kept.items()}


@callback
def start(hass: HomeAssistant, tell: Callable[[dict], None]) -> Callable[[], None]:
    """Listen from now on; ``tell`` is handed what just came back."""
    kept = hass.data.setdefault(DOMAIN, {}).setdefault("came_back", {})
    away: dict[str, tuple[str, float | None]] = {}
    fresh: dict[str, list] = {}

    @callback
    def _tell() -> None:
        # A whole integration comes back in one go: one message for all of it.
        rows = dict(fresh)
        fresh.clear()
        tell(rows)

    @callback
    def _changed(event: Event) -> None:
        old, new = event.data.get("old_state"), event.data.get("new_state")
        if _silent(old) == _silent(new):
            return
        eid = event.data["entity_id"]
        if _silent(new):
            at = old.last_changed.timestamp()
            was = kept.pop(eid, None)
            away[eid] = (old.state, was[1] if was and was[0] == at else at)
            return
        if old is None and eid not in away:
            return  # new here: its time is its own
        state, since = away.pop(eid, (new.state, None))
        if state != new.state or hass.state is not CoreState.running:
            return
        kept[eid] = (new.last_changed.timestamp(), since)
        if not fresh:
            hass.loop.call_soon(_tell)
        fresh[eid] = list(kept[eid])

    return hass.bus.async_listen(EVENT_STATE_CHANGED, _changed)
