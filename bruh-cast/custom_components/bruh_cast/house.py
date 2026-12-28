"""What the add-on is told about this house, and the sign-in it is given.

The add-on shows dashboards signed in as a user of its own. This makes that
user: not an administrator, usable on the local network only, and with no
password, so nobody can sign in as it. Its one token goes to the add-on and
nowhere else. Deleting the integration deletes the user, and the token with it.
"""

from __future__ import annotations

from datetime import timedelta

from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.auth.models import TOKEN_TYPE_LONG_LIVED_ACCESS_TOKEN
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er

from .const import CONF_USER, TOKEN_NAME, USER_NAME

_ACTION = "_dashboard_server"


def screen_devices(hass: HomeAssistant) -> list[dict]:
    """The TECHO5 devices that can show a dashboard: the ESPHome devices with
    the action that tells one where its dashboards come from."""
    devices, entities, areas = dr.async_get(hass), er.async_get(hass), ar.async_get(hass)
    entries = {
        str(entry.data.get("device_name") or "").replace("-", "_"): entry
        for entry in hass.config_entries.async_entries("esphome")
    }
    out = []
    for service in hass.services.async_services_for_domain("esphome"):
        if not service.endswith(_ACTION):
            continue
        node = service[: -len(_ACTION)]
        row = {"node": node, "name": node.replace("_", " ").title(), "area": "", "online": False,
               "mode": "", "entities": {}}
        entry = entries.get(node)
        if entry:
            row["name"] = entry.title or row["name"]
            for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
                if device.via_device_id:
                    continue
                row["name"] = device.name_by_user or device.name or row["name"]
                area = areas.async_get_area(device.area_id) if device.area_id else None
                row["area"] = area.name if area else ""
                break
            for entity in er.async_entries_for_config_entry(entities, entry.entry_id):
                state = hass.states.get(entity.entity_id)
                if state is None or state.state == "unavailable":
                    continue
                row["online"] = True
                # The one that says how the dashboard is shown.
                if entity.domain == "select" and "Streamed" in (state.attributes.get("options") or []):
                    row["entities"]["mode"] = entity.entity_id
                    row["mode"] = state.state
        out.append(row)
    return out


async def make_access(hass: HomeAssistant, entry: ConfigEntry) -> str:
    """A new token for the add-on's own user, who is made the first time.
    An older token of its stops working."""
    user_id = entry.data.get(CONF_USER)
    user = await hass.auth.async_get_user(user_id) if user_id else None
    if user is None:
        user = await hass.auth.async_create_user(USER_NAME, group_ids=[GROUP_ID_USER], local_only=True)
        hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_USER: user.id})
    for old in list(user.refresh_tokens.values()):
        if old.client_name == TOKEN_NAME:
            hass.auth.async_remove_refresh_token(old)
    refresh = await hass.auth.async_create_refresh_token(
        user,
        client_name=TOKEN_NAME,
        token_type=TOKEN_TYPE_LONG_LIVED_ACCESS_TOKEN,
        access_token_expiration=timedelta(days=3650),
    )
    return hass.auth.async_create_access_token(refresh)


async def remove_access(hass: HomeAssistant, entry: ConfigEntry) -> None:
    user_id = entry.data.get(CONF_USER)
    user = await hass.auth.async_get_user(user_id) if user_id else None
    if user is not None:
        await hass.auth.async_remove_user(user)
