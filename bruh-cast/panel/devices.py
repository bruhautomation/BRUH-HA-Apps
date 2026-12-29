"""The port a TECHO5 screen connects to (9555).

A connection proves it holds the key with its first message (noise.py) or is
closed. Then it sends one line of JSON saying what it is and what it wants,
and after that a line for each touch and key; messages come back, each a
4-byte length, a kind byte and its payload (the kinds are in screens.py).
"""
from __future__ import annotations

import asyncio
import fcntl
import json
import logging
import socket
import struct
import termios
import time

from house import PAGE_NAME, WEB
from noise import Channel, NoiseError
from screens import ALIVE, PAGES, Hub, Session, clean_name
from slide import SLIDE
from view import first_part

_LOG = logging.getLogger("cast.devices")

UNPROVEN = 8         # connections that may be in their handshake at once
HELLO_S = 10
BEHIND = 40_000      # bytes a device may have waiting: a picture or two of a scroll
BEHIND_S = 0.15
NUDGE_S = 0.02       # how often a device that seems behind is made to say where it is
LONG = 1280          # the page a device is given, along its long side
WINDOW_AT = 228      # tcpi_snd_wnd in the kernel's tcp_info


def density(width: int, height: int) -> float:
    """How many of a device's pixels make one of the page's. It says only how
    many it has: an 8 inch Echo Show has 1280 along its long side and a 10
    inch tablet 1920, where a page drawn pixel for pixel is a desktop's, too
    small to read across a room."""
    return max(1.0, max(width, height) / LONG)


class Backlog:
    """How far a device is behind. It never says it drew a picture, but its
    receive window does: what it has not read yet takes room in it. Pictures
    sent faster than an Echo Show draws them wait there, and a scroll is then
    seen a second after the finger made it."""

    def __init__(self, sock, nudge) -> None:
        self.sock, self.nudge, self.widest = sock, nudge, 0

    def bytes(self) -> int:
        """Sent and not read, as near as the connection can tell."""
        try:
            info = self.sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 256)
            waiting = struct.unpack("i", fcntl.ioctl(self.sock.fileno(), termios.TIOCOUTQ, b"\0" * 4))[0]
        except (OSError, AttributeError, ValueError):
            return 0
        if len(info) < WINDOW_AT + 4:           # a kernel older than 5.4
            return waiting
        window = struct.unpack_from("I", info, WINDOW_AT)[0]
        self.widest = max(self.widest, window)
        return waiting + self.widest - window

    async def room(self) -> None:
        # A window that opened again is not told of until more is sent, so a
        # device that has read everything can look behind: it is sent a word
        # with nothing in it, and its answer carries the window. The wait has
        # an end all the same.
        began = told = time.monotonic()
        while self.bytes() > BEHIND and (now := time.monotonic()) < began + BEHIND_S:
            if now - told > NUDGE_S:
                told = now
                await self.nudge()
            await asyncio.sleep(0.004)


class Devices:
    def __init__(self, hub: Hub, instead=None) -> None:
        self.instead = instead      # asked, when a finger opened the dashboard: True if something else came up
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
        if self.instead and self.hub.by_hand(screen, asked) and await self.instead(screen["device"], asked):
            # Held until the device hangs up, a moment later (_hang_up): it draws
            # nothing of its own while its controls have the screen. A touch that comes
            # here is on its dashboard's page, so that is what is up after all.
            touch = asyncio.create_task(channel.line())
            try:
                while not (await asyncio.wait({touch}, timeout=5))[0]:
                    await send(ALIVE, b"")
                touch.result()
            finally:
                touch.cancel()
        session = Session(screen, width, height, density(width, height), send, lambda why="": writer.close(),
                          Backlog(writer.get_extra_info("socket"), lambda: send(ALIVE, b"")).room)

        if hello.get("slide") == 1:
            session.slides = True
            await send(SLIDE, b"{}")

        async def lines():
            while True:
                try:
                    yield json.loads(await channel.line())
                except ValueError:
                    continue

        await self.hub.run(session, lines(), asked, bool(hello.get("kiosk")))
