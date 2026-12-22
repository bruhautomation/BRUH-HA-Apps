"""Talking to the Boxes app.

The app's port is on Home Assistant's internal network and not published,
so Core reaches it by the app's hostname, which the Supervisor's discovery
message carries. Every call carries the token the app wrote to /config.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import aiohttp

from .const import REQUEST_TIMEOUT_S


class BoxesError(Exception):
    """The app could not be reached, or refused — the message says which."""


class BoxesClient:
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
            raise BoxesError(
                f"No Boxes token at {self._token_file}. Start the Boxes app; it writes one."
            ) from err
        if self._token is None or self._token_mtime != st.st_mtime:
            self._token = self._token_file.read_text(encoding="utf-8").strip()
            self._token_mtime = st.st_mtime
        return self._token

    async def _request(self, method: str, path: str, payload: dict | None = None) -> Any:
        token = await asyncio.get_running_loop().run_in_executor(None, self._read_token)
        try:
            async with self._session.request(
                method,
                self._base + path,
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_S),
            ) as resp:
                try:
                    body = await resp.json(content_type=None)
                except (aiohttp.ContentTypeError, ValueError):
                    body = None
                if resp.status == 401:
                    raise BoxesError(
                        "The Boxes app refused the token. Restart the app, then reload this integration."
                    )
                if resp.status >= 400:
                    message = body.get("error") if isinstance(body, dict) else None
                    raise BoxesError(message or f"The Boxes app answered HTTP {resp.status}.")
                return body
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise BoxesError(f"The Boxes app is not answering at {self._base}: {err}") from err

    async def summary(self) -> dict:
        body = await self._request("GET", "/api/ha/summary")
        if not isinstance(body, dict):
            raise BoxesError("The Boxes app sent a summary this integration could not read.")
        return body

    async def action(self, action: str, data: dict, who: str) -> dict:
        body = await self._request("POST", "/api/ha/act", {"action": action, "data": data, "who": who})
        if not isinstance(body, dict) or not body.get("ok"):
            message = body.get("error") if isinstance(body, dict) else None
            raise BoxesError(message or "The Boxes app did not say what happened.")
        return body
