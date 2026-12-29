"""Talking to the BRUH Cast add-on.

The add-on's port is on Home Assistant's internal network and not published,
so Core reaches it by the add-on's hostname, which the Supervisor's discovery
message carries. Every call carries the token the add-on wrote to /config.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import aiohttp

from .const import ACTION_TIMEOUT_S, SUMMARY_TIMEOUT_S


class CastAddonError(Exception):
    """The add-on could not be reached, or refused: the message says which."""


class CastAddonAway(CastAddonError):
    """Nothing answered at all, which is also what the add-on restarting looks like."""


class CastAddonClient:
    def __init__(self, session: aiohttp.ClientSession, host: str, port: int, token_file: Path) -> None:
        self._session = session
        self._base = f"http://{host}:{port}"
        self._token_file = token_file

    def _read_token(self) -> str:
        try:
            return self._token_file.read_text(encoding="utf-8").strip()
        except OSError as err:
            raise CastAddonError(
                f"No BRUH Cast token at {self._token_file}. Start the BRUH Cast add-on; it writes one."
            ) from err

    async def _request(self, method: str, path: str, timeout: float, **kwargs) -> tuple[bytes, Any]:
        token = await asyncio.get_running_loop().run_in_executor(None, self._read_token)
        try:
            async with self._session.request(
                method,
                self._base + path,
                headers={"Authorization": f"Bearer {token}"},
                timeout=aiohttp.ClientTimeout(total=timeout),
                **kwargs,
            ) as resp:
                raw = await resp.read()
                body = None
                if resp.content_type == "application/json":
                    try:
                        body = await resp.json()
                    except ValueError:
                        body = None
                if resp.status == 401:
                    raise CastAddonError(
                        "The BRUH Cast add-on refused the token. Restart the add-on, then reload this integration."
                    )
                if resp.status >= 400:
                    message = body.get("error") if isinstance(body, dict) else None
                    raise CastAddonError(message or f"The BRUH Cast add-on answered HTTP {resp.status}.")
                return raw, body
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise CastAddonAway(f"The BRUH Cast add-on is not answering at {self._base}.") from err

    async def _json(self, path: str, payload: dict, timeout: float) -> dict:
        body = (await self._request("POST", path, timeout, json=payload))[1]
        if not isinstance(body, dict):
            raise CastAddonError("The BRUH Cast add-on sent an answer this integration could not read.")
        return body

    async def summary(self, devices: list[dict]) -> dict:
        return await self._json("/api/ha/summary", {"devices": devices}, SUMMARY_TIMEOUT_S)

    async def give_access(self, token: str) -> None:
        await self._json("/api/ha/access", {"token": token}, SUMMARY_TIMEOUT_S)

    async def action(self, action: str, data: dict) -> dict:
        return await self._json(f"/api/ha/do/{action}", data, ACTION_TIMEOUT_S)

    async def program(self, name: str, at: str) -> bytes:
        return (await self._request("GET", f"/api/ha/techo5/{name}", SUMMARY_TIMEOUT_S, params={"at": at}))[0]

    async def look(self, screen: str) -> bytes:
        return (await self._request("GET", "/api/ha/picture", SUMMARY_TIMEOUT_S, params={"screen": screen}))[0]
