"""What Home Assistant can ask BRUH Photos to do: the page's own actions.

The add-on carries each one out and answers in a sentence. Reading the albums
and syncing one is anybody's, like the Sync now button. Adding, changing and
removing an album is an administrator's, like the page.
"""

from __future__ import annotations

from datetime import datetime, timezone

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import config_validation as cv

from .api import PhotosAddonError
from .const import DOMAIN
from .coordinator import PhotosCoordinator

SYNC = {"hourly": 1, "every_6_hours": 6, "daily": 24, "when_asked": 0}
NEWEST = (0, 50, 100, 250, 500, 1000)
SIZES = ("original", "large", "medium")

_TEXT = vol.All(cv.string, vol.Length(min=1, max=200))
_ALBUM = {vol.Required("album"): _TEXT}
_SETTINGS = {
    vol.Optional("name"): _TEXT,
    vol.Optional("folder"): vol.All(cv.string, vol.Length(min=1, max=600)),
    vol.Optional("size"): vol.In(SIZES),
    vol.Optional("newest"): vol.All(vol.Coerce(int), vol.In(NEWEST)),
    vol.Optional("videos"): cv.boolean,
    vol.Optional("sync"): vol.In(SYNC),
    vol.Optional("when_removed"): vol.In(["remove", "keep"]),
}

# The action, what the add-on calls it, its fields, and whether it is an
# administrator's.
ACTIONS = {
    "sync_album": ("sync", {vol.Optional("album"): _TEXT}, False),
    "stop_sync": ("stop", _ALBUM, False),
    "add_album": ("add", {vol.Required("link"): vol.All(cv.string, vol.Length(max=2000)), **_SETTINGS}, True),
    "change_album": ("change", {**_ALBUM, **_SETTINGS}, True),
    "remove_album": ("remove", {**_ALBUM, vol.Optional("photos", default="keep"): vol.In(["keep", "remove"])}, True),
}
# What the add-on calls a field that has a plainer name here.
FOR_APP = {"sync": "every", "when_removed": "leaving", "photos": "files"}


def _coordinator(hass: HomeAssistant) -> PhotosCoordinator:
    for value in hass.data.get(DOMAIN, {}).values():
        if isinstance(value, PhotosCoordinator):
            return value
    raise HomeAssistantError("BRUH Photos is not set up. Add it under Settings > Devices & services.")


def _when(stamp: float | None) -> str | None:
    return datetime.fromtimestamp(stamp, tz=timezone.utc).isoformat(timespec="seconds") if stamp else None


def _public(album: dict) -> dict:
    """An album in the words the actions take. Its link is never sent here."""
    doing, last = album.get("doing") or {}, album.get("last") or {}
    how_often = {hours: word for word, hours in SYNC.items()}
    return {
        "id": album["id"],
        "name": album["name"],
        "from": {"google": "Google Photos", "icloud": "iCloud"}.get(album.get("kind"), album.get("kind")),
        "photos": album["photo_count"],
        "videos_saved": album["video_count"],
        "size_mb": round(album["bytes"] / 1024**2),
        "folder": f"/media/{album['folder']}",
        "syncing": album["syncing"],
        **({"progress": f"{doing['done']} of {doing['total']}"} if doing.get("total") else {}),
        "last_sync": _when(album.get("synced")),
        "last_added": last.get("added"),
        "last_removed": last.get("removed"),
        "next_sync": _when(album.get("next")),
        "problem": album.get("problem") or None,
        "settings": {
            "size": album.get("size"),
            "newest": album.get("newest"),
            "videos": album.get("videos"),
            "sync": how_often.get(album.get("every")),
            "when_removed": album.get("leaving"),
        },
    }


def register(hass: HomeAssistant) -> None:
    def make(service: str):
        do, _fields, admin = ACTIONS[service]

        async def handle(call: ServiceCall) -> ServiceResponse:
            if admin and call.context.user_id:
                user = await hass.auth.async_get_user(call.context.user_id)
                if user is None or not user.is_admin:
                    raise Unauthorized(context=call.context)
            data = {FOR_APP.get(k, k): v for k, v in call.data.items()}
            if "every" in data:
                data["every"] = SYNC[data["every"]]
            coordinator = _coordinator(hass)
            try:
                answer = await coordinator.client.act({"do": do, **data})
            except PhotosAddonError as err:
                raise HomeAssistantError(str(err)) from err
            await coordinator.async_request_refresh()
            return answer

        return handle

    for service, (_do, fields, _admin) in ACTIONS.items():
        hass.services.async_register(DOMAIN, service, make(service), schema=vol.Schema(fields),
                                     supports_response=SupportsResponse.OPTIONAL)

    async def get_albums(_call: ServiceCall) -> ServiceResponse:
        try:
            summary = await _coordinator(hass).client.summary()
        except PhotosAddonError as err:
            raise HomeAssistantError(str(err)) from err
        return {"albums": [_public(album) for album in summary.get("albums", [])]}

    hass.services.async_register(DOMAIN, "get_albums", get_albums, schema=vol.Schema({}),
                                 supports_response=SupportsResponse.ONLY)
