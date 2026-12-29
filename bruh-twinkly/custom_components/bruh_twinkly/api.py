"""Talking to the BRUH Twinkly add-on.

The add-on's port is on Home Assistant's internal network and not published,
so Core reaches it by the add-on's hostname, which the Supervisor's discovery
message carries. Every call carries the token the add-on wrote to /config.
The add-on is the only thing that talks to the lights: a look played from
here and one played in the panel are the same upload.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import aiohttp

from .const import ACTION_TIMEOUT_S, SUMMARY_TIMEOUT_S


class TwinklyAddonError(Exception):
    """The add-on could not be reached, or refused — the message says which."""


class TwinklyAddonAway(TwinklyAddonError):
    """Nothing answered at all, which is also what the add-on restarting looks like."""


class TwinklyAddonClient:
    def __init__(self, session: aiohttp.ClientSession, host: str, port: int, token_file: Path) -> None:
        self._session = session
        self._base = f"http://{host}:{port}"
        self._token_file = token_file
        self._token: str | None = None
        self._token_mtime: float | None = None

    def _read_token(self) -> str:
        try:
            st = self._token_file.stat()
        except OSError as err:
            raise TwinklyAddonError(
                f"No BRUH Twinkly token at {self._token_file}. Start the BRUH Twinkly add-on; it writes one."
            ) from err
        if self._token is None or self._token_mtime != st.st_mtime:
            self._token = self._token_file.read_text(encoding="utf-8").strip()
            self._token_mtime = st.st_mtime
        return self._token

    async def _request(self, method: str, path: str, payload: dict | None, timeout: float) -> Any:
        token = await asyncio.get_running_loop().run_in_executor(None, self._read_token)
        try:
            async with self._session.request(
                method,
                self._base + path,
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                try:
                    body = await resp.json(content_type=None)
                except (aiohttp.ContentTypeError, ValueError):
                    body = None
                if resp.status == 401:
                    raise TwinklyAddonError(
                        "The BRUH Twinkly add-on refused the token. Restart the add-on, then reload this integration."
                    )
                if resp.status >= 400:
                    message = body.get("error") if isinstance(body, dict) else None
                    raise TwinklyAddonError(message or f"The BRUH Twinkly add-on answered HTTP {resp.status}.")
                return body
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise TwinklyAddonAway(f"The BRUH Twinkly add-on is not answering at {self._base}: {err}") from err

    async def summary(self) -> dict:
        body = await self._request("GET", "/api/ha/summary", None, SUMMARY_TIMEOUT_S)
        if not isinstance(body, dict):
            raise TwinklyAddonError("The BRUH Twinkly add-on sent a summary this integration could not read.")
        return body

    async def action(self, action: str, data: dict) -> dict:
        body = await self._request(
            "POST", "/api/ha/action", {"action": action, "data": data}, ACTION_TIMEOUT_S
        )
        if not isinstance(body, dict) or not body.get("ok"):
            message = body.get("error") if isinstance(body, dict) else None
            raise TwinklyAddonError(message or "The BRUH Twinkly add-on did not say what happened.")
        body.pop("ok", None)
        return body
