"""DataUpdateCoordinator that polls the add-on's shared state files."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    DOMAIN,
    ISSUE_SPEAKER_GONE,
    PARTIES_FILE,
    SCAN_INTERVAL,
    SPEAKER_FILE,
    SPEAKER_GRACE_S,
    STALE_AFTER_S,
    STATE_FILE,
    STATUS_STOPPED,
)

_LOGGER = logging.getLogger(__name__)

SPEAKER_KEYS = ("can_play", "cannot_play_reason", "missing_speaker",
                "replacement")


def _read(path_str: str) -> dict[str, Any]:
    path = Path(path_str)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        # A mirror caught mid-write, or an add-on that has not
        # started yet. Both are "nothing to report this poll",
        # never an unavailable entity.
        return {}
    return data if isinstance(data, dict) else {}


def _answering() -> bool:
    """Whether the add-on is there: it rewrites the state every few seconds,
    whatever it is doing. The file's own time is read either way round, so a
    clock put right after a power cut cannot keep an old state fresh."""
    try:
        return abs(time.time() - Path(STATE_FILE).stat().st_mtime) \
            <= STALE_AFTER_S
    except OSError:
        return False


class BrightCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Poll what the add-on mirrors into the shared /config/.bright."""

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self._missing_since: float | None = None

    async def _async_update_data(self) -> dict[str, Any]:
        def _load() -> dict[str, Any]:
            parties = _read(PARTIES_FILE).get("parties")
            parties = parties if isinstance(parties, list) else []
            if not _answering():
                # The last thing it said is not what it is doing: an
                # add-on that died in a show leaves "playing" behind.
                return {"status": STATUS_STOPPED, "parties": parties,
                        "can_play": False,
                        "cannot_play_reason": "The BRight app is not "
                        "answering. Check that it is running."}
            speaker = _read(SPEAKER_FILE)
            return {**_read(STATE_FILE), "parties": parties,
                    **{key: speaker.get(key) for key in SPEAKER_KEYS}}

        data = await asyncio.to_thread(_load)
        self._sync_speaker_issue(data)
        return data

    @callback
    def _sync_speaker_issue(self, data: dict[str, Any]) -> None:
        """One repair while the speaker BRight was calibrated on is gone.

        Raised once it has been gone for a while, because a speaker is
        missing for a moment whenever Home Assistant or its integration
        starts. Left as it is while nobody can say: the add-on is stopped,
        or Home Assistant did not answer it.
        """
        if not data.get("missing_speaker"):
            self._missing_since = None
            if data.get("status") != STATUS_STOPPED \
                    and data.get("can_play") is not None:
                ir.async_delete_issue(self.hass, DOMAIN, ISSUE_SPEAKER_GONE)
            return
        now = time.monotonic()
        if self._missing_since is None:
            self._missing_since = now
        if now - self._missing_since < SPEAKER_GRACE_S:
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_SPEAKER_GONE,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_SPEAKER_GONE,
            translation_placeholders={
                "reason": str(data.get("cannot_play_reason") or "")},
        )
