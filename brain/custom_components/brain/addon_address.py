"""Where the add-on is, for the two of its doors Home Assistant knocks on.

The worker pool's API (`bridge.py`) and the connector bridge (`connector.py`)
each say in a file on the shared folder that they are open. That file is what
says a door is open and nothing else: a request carries a key, and the machine
it goes to is the Supervisor's answer. An app's hostname is its slug, so the
address is read off the list of installed apps, and the ports are the add-on's
own (`const.API_PORT`, `const.CONNECTOR_PORT`).
"""
from __future__ import annotations

import asyncio
import logging
import os
import time

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

ADDON_SLUG = "brain"
ADDON_NAME = "brAIn"
HOSTS_KEY = "_addon_hosts"
# The list is asked for again only when a file names a host that is not on
# it, a reinstall being the ordinary reason, and no more often than this.
ASK_AGAIN_S = 60
TIMEOUT_S = 3


def addon_hosts(addons) -> list[str]:
    """The hostnames brAIn has on Home Assistant's network, from the
    Supervisor's list of installed apps: one, or two where a copy of the
    app is installed beside the store's."""
    out = []
    for row in addons if isinstance(addons, list) else []:
        slug = str(row.get("slug") or "") if isinstance(row, dict) else ""
        if (slug == ADDON_SLUG or slug.endswith("_" + ADDON_SLUG)) \
                and str(row.get("name") or "").lower() == ADDON_NAME.lower():
            out.append(slug.replace("_", "-"))
    return out


async def _installed(hass) -> list[dict]:
    """The installed apps, through Home Assistant's own Supervisor client:
    calling the Supervisor with Home Assistant's token ends in 2027.6."""
    try:
        from homeassistant.components.hassio import get_supervisor_client
    except ImportError:
        # A Home Assistant older than the client: the list it keeps itself.
        from homeassistant.components.hassio import get_addons_info

        return [row for row in (get_addons_info(hass) or {}).values() if row]
    apps = await asyncio.wait_for(
        get_supervisor_client(hass).addons.list(), TIMEOUT_S)
    return [{"slug": app.slug, "name": app.name} for app in apps]


async def _ask(hass) -> list[str] | None:
    """The hosts, or None when the Supervisor could not be asked."""
    if not os.environ.get("SUPERVISOR"):
        return None
    try:
        return addon_hosts(await _installed(hass))
    except Exception as exc:  # noqa: BLE001 — not known, and the caller says so
        _LOGGER.debug("could not ask the Supervisor where brAIn is: %r", exc)
        return None


async def async_host(hass, said) -> str | None:
    """The add-on's host, or None while it is not known. `said`, the one the
    add-on's file names, only chooses between two installed copies."""
    known = hass.data.setdefault(DOMAIN, {}).setdefault(
        HOSTS_KEY, {"hosts": [], "asked": None})
    if said not in known["hosts"] and (
            known["asked"] is None
            or time.monotonic() - known["asked"] >= ASK_AGAIN_S):
        hosts = await _ask(hass)
        known["asked"] = time.monotonic()
        if hosts is not None:
            known["hosts"] = hosts
    if said in known["hosts"]:
        return said
    return next(iter(known["hosts"]), None)
