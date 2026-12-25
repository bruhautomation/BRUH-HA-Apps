"""brAIn's own MCP server for Claude and Claude Duet: the door.

`/api/brain/mcp` on Home Assistant's own HTTP server, so it is reachable on
whatever address the house already has from outside (Home Assistant Cloud
or its own domain) and is behind Home Assistant's own sign-in: Claude's
custom connector signs in with OAuth the way it does for Home Assistant's
`/api/mcp`, and every request arrives with that person's access token.

Three things are checked here, in this order, before a message goes on to
the add-on's connector bridge (`integrations/connector-bridge.py`), which
runs brAIn's own MCP server, the one the terminal and the chat use:

1. the **Claude connector** switch is on (it is off until someone turns it
   on, and an automation can turn it on and off);
2. the person signed in is a Home Assistant administrator, because the
   tools behind the door are the house's, not one person's dashboard;
3. the add-on has published its bridge.

The view is registered once and never removed (Home Assistant cannot take a
view back), so being off is an answer the door gives, not a missing route.
"""
from __future__ import annotations

import json
import logging
import os

from .addon_address import async_host
from .const import (
    CONNECTOR_ENDPOINT_FILENAME,
    CONNECTOR_PORT,
    CONNECTOR_TOKEN_FILENAME,
    CONNECTOR_URL,
    DOMAIN,
    SHARED_DIR,
)

_LOGGER = logging.getLogger(__name__)

ON_KEY = "_connector_on"
VIEW_KEY = "_connector_view"
MAX_BODY = 1024 * 1024
TIMEOUT_S = 300

# What Claude reads when the door says no. The JSON-RPC shape so a client
# shows the sentence; the HTTP status so it does not retry as if it were a
# lost session.
OFF = (503, "brAIn's Claude connector is switched off. Switch it on in "
            "brAIn › Settings › Features › Claude connector.")
NOT_ADMIN = (403, "brAIn's Claude connector is for Home Assistant "
                  "administrators: sign in to Home Assistant as one.")
NO_BRIDGE = (503, "brAIn's add-on is not running its connector bridge "
                  "(start or update the brAIn add-on).")
TOO_LARGE = (413, "That request is larger than brAIn's connector takes.")


def is_on(hass) -> bool:
    return bool(hass.data.get(DOMAIN, {}).get(ON_KEY))


def door_verdict(on: bool, user) -> tuple[int, str] | None:
    """Why the door refuses, or None when the message may go on."""
    if not on:
        return OFF
    if user is None or not getattr(user, "is_admin", False) \
            or not getattr(user, "is_active", True):
        return NOT_ADMIN
    return None


def refusal_body(status_message: tuple[int, str], body: bytes) -> dict:
    msg_id = None
    try:
        msg_id = json.loads(body.decode("utf-8")).get("id")
    except (ValueError, AttributeError, UnicodeDecodeError):
        pass
    return {"jsonrpc": "2.0", "id": msg_id,
            "error": {"code": -32000, "message": status_message[1]}}


def read_bridge_config(base: str) -> tuple[str, str] | None:
    """(base URL, token) of the add-on's connector bridge as its own files
    say it, when it is up. `async_bridge_config` is what a request is sent by."""
    try:
        with open(os.path.join(base, CONNECTOR_ENDPOINT_FILENAME),
                  encoding="utf-8") as fh:
            endpoint = json.load(fh)
        with open(os.path.join(base, CONNECTOR_TOKEN_FILENAME),
                  encoding="utf-8") as fh:
            token = fh.read().strip()
        host, port = endpoint.get("host"), endpoint.get("port")
        if host and port and token:
            return f"http://{host}:{port}", token
    except (OSError, ValueError, AttributeError):
        pass
    return None


async def async_bridge_config(hass) -> tuple[str, str] | None:
    """(base URL, token) to send to: the bridge its files say is up, on the
    add-on's own host and port (`addon_address.py`)."""
    api = await hass.async_add_executor_job(
        read_bridge_config, hass.config.path(SHARED_DIR))
    if api is None:
        return None
    host = await async_host(
        hass, api[0].removeprefix("http://").rpartition(":")[0])
    return (f"http://{host}:{CONNECTOR_PORT}", api[1]) if host else None


async def async_close_sessions(hass) -> None:
    """Ask the bridge to end every open session (the switch went off)."""
    api = await async_bridge_config(hass)
    if not api:
        return
    base_url, token = api
    try:
        import aiohttp
        from homeassistant.helpers.aiohttp_client import async_get_clientsession

        session = async_get_clientsession(hass)
        async with session.post(f"{base_url}/close",
                                headers={"X-BRUH-Token": token},
                                timeout=aiohttp.ClientTimeout(total=10)):
            pass
    except Exception as exc:  # noqa: BLE001 — the door refuses anyway
        _LOGGER.debug("brAIn connector: could not end open sessions: %s", exc)


def _view():
    from aiohttp import web
    from homeassistant.components.http import HomeAssistantView

    def _json(status: int, payload, extra: dict | None = None):
        return web.json_response(payload, status=status, headers=extra or {})

    class BrainConnectorView(HomeAssistantView):
        """MCP Streamable HTTP, forwarded to the add-on's bridge."""

        url = CONNECTOR_URL
        name = "api:brain:mcp"
        requires_auth = True

        def __init__(self, hass) -> None:
            self.hass = hass

        async def get(self, request):
            # No stream from the server's side: 405 is the protocol's
            # answer, and a client then talks by POST alone.
            return web.Response(status=405, headers={"Allow": "POST, DELETE"})

        async def post(self, request):
            return await self._forward(request, "POST")

        async def delete(self, request):
            return await self._forward(request, "DELETE")

        async def _forward(self, request, method: str):
            if request.content_length and request.content_length > MAX_BODY:
                return _json(TOO_LARGE[0], refusal_body(TOO_LARGE, b""))
            body = await request.read() if method == "POST" else b""
            if len(body) > MAX_BODY:
                return _json(TOO_LARGE[0], refusal_body(TOO_LARGE, b""))
            refused = door_verdict(is_on(self.hass), request.get("hass_user"))
            if refused is None:
                api = await async_bridge_config(self.hass)
                if not api:
                    refused = NO_BRIDGE
            if refused is not None:
                return _json(refused[0], refusal_body(refused, body))
            base_url, token = api
            headers = {"X-BRUH-Token": token, "Content-Type": "application/json"}
            sid = request.headers.get("Mcp-Session-Id")
            if sid:
                headers["Mcp-Session-Id"] = sid
            try:
                import aiohttp
                from homeassistant.helpers.aiohttp_client import (
                    async_get_clientsession,
                )

                session = async_get_clientsession(self.hass)
                async with session.request(
                        method, f"{base_url}/mcp", data=body or None,
                        headers=headers,
                        timeout=aiohttp.ClientTimeout(total=TIMEOUT_S)) as resp:
                    payload = await resp.read()
                    extra = {}
                    if resp.headers.get("Mcp-Session-Id"):
                        extra["Mcp-Session-Id"] = resp.headers["Mcp-Session-Id"]
                    if resp.headers.get("Allow"):
                        extra["Allow"] = resp.headers["Allow"]
                    if payload:
                        extra["Content-Type"] = "application/json"
                    return web.Response(status=resp.status, body=payload,
                                        headers=extra)
            except Exception as exc:  # noqa: BLE001
                _LOGGER.warning("brAIn connector: the add-on did not answer: %s", exc)
                return _json(NO_BRIDGE[0], refusal_body(NO_BRIDGE, body))

    return BrainConnectorView


def async_register(hass) -> None:
    """Register the door once per Home Assistant run."""
    data = hass.data.setdefault(DOMAIN, {})
    if data.get(VIEW_KEY):
        return
    hass.http.register_view(_view()(hass))
    data[VIEW_KEY] = True
