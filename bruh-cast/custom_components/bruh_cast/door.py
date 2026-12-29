"""The room controls' program, handed out by Home Assistant itself.

A TECHO5 device takes an add-on over plain http from a private address only,
and a home can use numbers that are not private ones. This machine then still
has a private IPv6 address, and Home Assistant answers there where an app's
published port does not. The device cannot sign in, so neither can this ask it
to: it is the program anybody can download, and the address of BRUH Cast, so
it goes to private addresses alone.
"""

from __future__ import annotations

from ipaddress import ip_address

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant

from .api import CastAddonError
from .const import DOMAIN

FILES = {
    "room-controls.json": "application/json",
    "addon.json": "application/json",
    "roomcontrols-arm": "application/octet-stream",
    "roomcontrols-arm64": "application/octet-stream",
}


class ProgramView(HomeAssistantView):
    url = "/api/bruh_cast/techo5/{name}"
    name = "api:bruh_cast:techo5"
    requires_auth = False

    async def get(self, request: web.Request, name: str) -> web.Response:
        hass: HomeAssistant = request.app["hass"]
        try:
            near = ip_address((request.remote or "").split("%")[0]).is_private
        except ValueError:
            near = False
        coordinator = next(iter(hass.data.get(DOMAIN, {}).values()), None)
        if not near or name not in FILES or coordinator is None:
            raise web.HTTPNotFound
        try:
            body = await coordinator.client.program(name, request.host)
        except CastAddonError as err:
            raise web.HTTPNotFound from err
        return web.Response(body=body, content_type=FILES[name])
