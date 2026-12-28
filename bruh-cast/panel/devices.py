"""The port a TECHO5 screen connects to (9555).

A connection proves it holds the key with its first message (noise.py) or is
closed. Then it sends one line of JSON saying what it is and what it wants,
and after that a line for each touch and key; messages come back, each a
4-byte length, a kind byte and its payload (the kinds are in screens.py).
"""
from __future__ import annotations

import asyncio
import json
import logging
import struct
import time

from house import PAGE_NAME, WEB
from noise import Channel, NoiseError
from screens import PAGES, Hub, Session, clean_name
from view import first_part

_LOG = logging.getLogger("cast.devices")

UNPROVEN = 8         # connections that may be in their handshake at once
HELLO_S = 10


class Devices:
    def __init__(self, hub: Hub) -> None:
        self.hub = hub
        self._unproven = 0
        self._told_at = float("-inf")
        self.refused = 0
        self._server = None

    async def start(self, host: str, port: int) -> int:
        self._server = await asyncio.start_server(self._accept, host, port)
        return self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        if self._server:
            self._server.close()

    async def _accept(self, reader, writer) -> None:
        try:
            await self._serve(reader, writer)
        except (OSError, asyncio.IncompleteReadError, asyncio.TimeoutError, NoiseError):
            pass
        finally:
            writer.close()

    def _refuse(self) -> None:
        self.refused += 1
        if time.monotonic() - self._told_at > 60:
            self._told_at = time.monotonic()
            _LOG.warning("A connection on port 9555 did not hold this app's key (%d so far). A screen set up "
                         "by hand needs the key shown under Cast › Add a screen", self.refused)

    async def _serve(self, reader, writer) -> None:
        # Before the key is shown a connection is anybody on the network, so
        # few may be at it at once, and none for long.
        if self._unproven >= UNPROVEN:
            return
        self._unproven += 1
        try:
            async with asyncio.timeout(HELLO_S):
                channel = await Channel.accept(reader, writer, self.hub.key)
                line = await channel.line()
        except (NoiseError, asyncio.TimeoutError, asyncio.IncompleteReadError):
            self._refuse()
            return
        finally:
            self._unproven -= 1
        try:
            hello = json.loads(line)
        except ValueError:
            return
        if not isinstance(hello, dict):
            return

        async def send(kind: int, payload: bytes) -> None:
            await channel.write(struct.pack(">IB", len(payload) + 1, kind) + payload)

        if hello.get("list"):
            await send(PAGES, json.dumps([p["name"] for p in self.hub.pages]).encode())
            return
        width, height = hello.get("w"), hello.get("h")
        if not all(isinstance(n, int) and 0 < n <= 4096 for n in (width, height)):
            return
        page = str(hello.get("page") or "").strip()
        path = "/" + str(hello.get("path") or "").strip().lstrip("/")
        if page:
            asked = WEB + page if PAGE_NAME.match(page) else ""
        else:
            asked = path if first_part(path) else ""

        screen = self.hub.device(clean_name(hello.get("name"), "TECHO5"))
        session = Session(screen, width, height, 1.0, send, lambda why="": writer.close())

        async def lines():
            while True:
                try:
                    yield json.loads(await channel.line())
                except ValueError:
                    continue

        await self.hub.run(session, lines(), asked, bool(hello.get("kiosk")))
