#!/usr/bin/env python3
"""Thread-safe RCON client for Minecraft.

Replaces the `mcrcon` PyPI package. `mcrcon` implements its connect-timeout
with `signal.SIGALRM`, which raises ``ValueError: signal only works in main
thread of the main interpreter`` when invoked from an asyncio worker thread
(`asyncio.to_thread(...)`), which is exactly how the ingress panel dispatches
RCON commands.

This client relies only on `socket.settimeout()` for timeouts and therefore
works safely from any thread. The wire format implements the full Source RCON
protocol (https://wiki.vg/RCON) including the Mojang-style two-packet trick
to detect the end of a fragmented response.
"""
from __future__ import annotations

import re
import socket
import struct
from contextlib import contextmanager
from types import TracebackType
from typing import Iterator, Optional, Type

# Packet types
SERVERDATA_AUTH = 3
SERVERDATA_AUTH_RESPONSE = 2
SERVERDATA_EXECCOMMAND = 2
SERVERDATA_RESPONSE_VALUE = 0


class RconError(RuntimeError):
    """Transport, framing, or protocol-level RCON failure."""


class RconAuthError(RconError):
    """RCON refused the supplied password."""


@contextmanager
def _in_words() -> Iterator[None]:
    """A connection that failed, as a sentence: what is raised here is what a
    person reads, in the panel and in Home Assistant, when a button, a
    broadcast or a command did not go through."""
    try:
        yield
    except ConnectionRefusedError as exc:
        raise RconError("The Minecraft server is not running, or has not finished "
                        "starting.") from exc
    except TimeoutError as exc:
        raise RconError("The Minecraft server did not answer in time.") from exc
    except OSError as exc:
        raise RconError(LOST) from exc


LOST = "The Minecraft server closed the connection before it answered."


# A command word with the `minecraft:` in front that asks a Bukkit server for
# the game's own command and not a plugin's of the same name.
_PREFIXED = re.compile(r"minecraft:([a-z_-]+)")


def bare_command(cmd: str) -> str:
    """`cmd` without that prefix, for `execute … run <command>` too."""
    out = ""
    while True:
        cmd = _PREFIXED.sub(r"\1", cmd, count=1) if _PREFIXED.match(cmd) else cmd
        head, run, rest = cmd.partition(" run ")
        if not run or not head.startswith("execute "):
            return out + cmd
        out, cmd = out + head + run, rest


class Rcon:
    """Synchronous, thread-safe RCON client.

    Usage::

        with Rcon("127.0.0.1", "password") as r:
            reply = r.command("list")
    """

    def __init__(
        self,
        host: str,
        password: str,
        port: int = 25575,
        timeout: float = 5.0,
    ) -> None:
        self.host = host
        self.port = port
        self.password = password
        self.timeout = timeout
        self._sock: Optional[socket.socket] = None
        self._next_rid = 0
        # Vanilla, Fabric and Forge have no `minecraft:` in front of their
        # commands. None until this server has shown whether it does.
        self._prefixes: Optional[bool] = None

    def __enter__(self) -> "Rcon":
        self.connect()
        return self

    def __exit__(
        self,
        _exc_type: Optional[Type[BaseException]],
        _exc: Optional[BaseException],
        _tb: Optional[TracebackType],
    ) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def connect(self) -> None:
        if self._sock is not None:
            return
        with _in_words():
            # create_connection(..., timeout=...) uses socket.settimeout internally
            # (NOT signal.SIGALRM), so this is safe from worker threads.
            self._sock = socket.create_connection(
                (self.host, self.port), timeout=self.timeout,
            )
            # Enforce per-recv timeouts too so a hung server can't wedge the caller.
            self._sock.settimeout(self.timeout)
            self._authenticate()

    def close(self) -> None:
        if self._sock is None:
            return
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            # The socket is already down, which is what shutdown was asking for.
            pass
        try:
            self._sock.close()
        finally:
            self._sock = None

    # ------------------------------------------------------------------
    # High-level API
    # ------------------------------------------------------------------
    def command(self, cmd: str) -> str:
        """Run a single server command and return the concatenated reply.

        A `minecraft:` command on a server that knows no such prefix is sent
        without it. Only then: on a Paper server the same word without the
        prefix can be a plugin's command."""
        if self._prefixes is False:
            return self._command(bare_command(cmd))
        reply = self._command(cmd)
        if self._prefixes is None and _PREFIXED.match(cmd):
            self._prefixes = not (self._unknown(cmd, reply) and self._unknown(
                "minecraft:list", self._command("minecraft:list")))
            if not self._prefixes:
                return self._command(bare_command(cmd))
        return reply

    @staticmethod
    def _unknown(cmd: str, reply: str) -> bool:
        """Whether the first word itself was refused: the server then quotes
        the whole command, and a mistake further on only its last letters."""
        return reply.startswith("Unknown or incomplete command") and f"{cmd}<--[HERE]" in reply

    def _command(self, cmd: str) -> str:
        if self._sock is None:
            raise RconError(LOST)
        with _in_words():
            return self._exchange(cmd)

    def _exchange(self, cmd: str) -> str:
        cmd_id = self._send(SERVERDATA_EXECCOMMAND, cmd)
        # A sentinel, which the server answers with this id, marks the end of
        # a reply in several packets (a very long /list). It goes out once the
        # reply has begun, never with the command: the game reads one packet
        # at a time and hangs up when it finds two waiting, so a command that
        # was fine came back as "connection closed" now and then.
        end_id: Optional[int] = None
        parts: list[str] = []
        while True:
            resp_id, _resp_type, body = self._recv_packet()
            if resp_id == end_id:
                return "".join(parts)
            if resp_id == cmd_id:
                parts.append(body)
                if end_id is None:
                    end_id = self._send(SERVERDATA_RESPONSE_VALUE, "")
            # Unknown ids are ignored (server-side implementation quirks).

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _authenticate(self) -> None:
        auth_id = self._send(SERVERDATA_AUTH, self.password)
        resp_id, resp_type, _body = self._recv_packet()
        # Some servers emit an empty SERVERDATA_RESPONSE_VALUE packet before
        # the real auth response. Skip it.
        if resp_type == SERVERDATA_RESPONSE_VALUE:
            resp_id, resp_type, _body = self._recv_packet()
        if resp_type != SERVERDATA_AUTH_RESPONSE:
            raise RconError(f"unexpected auth response type {resp_type}")
        if resp_id == -1 or resp_id != auth_id:
            raise RconAuthError("RCON authentication failed (bad password?)")

    def _new_rid(self) -> int:
        self._next_rid = (self._next_rid + 1) & 0x7FFFFFFF
        return self._next_rid

    def _send(self, ptype: int, payload: str) -> int:
        assert self._sock is not None
        rid = self._new_rid()
        body = payload.encode("utf-8") + b"\x00\x00"
        packet = struct.pack("<ii", rid, ptype) + body
        header = struct.pack("<i", len(packet))
        self._sock.sendall(header + packet)
        return rid

    def _recvall(self, n: int) -> bytes:
        assert self._sock is not None
        data = bytearray()
        while len(data) < n:
            chunk = self._sock.recv(n - len(data))
            if not chunk:
                raise RconError(LOST)
            data.extend(chunk)
        return bytes(data)

    def _recv_packet(self) -> tuple[int, int, str]:
        length = struct.unpack("<i", self._recvall(4))[0]
        # Minecraft caps response packets at ~4 KiB; give generous slack so
        # modded / plugin-heavy replies still fit.
        if length < 10 or length > 65536:
            raise RconError(f"invalid packet length {length}")
        body = self._recvall(length)
        rid, ptype = struct.unpack("<ii", body[:8])
        payload = body[8:-2].decode("utf-8", errors="replace")
        return rid, ptype, payload


__all__ = ["Rcon", "RconError", "RconAuthError"]


def save_and_stop(host: str, password: str, port: int) -> None:
    """Save the world and ask the server to stop; raises only when it was not asked.

    `save-all flush` answers once every loaded chunk is on disk, which can take
    a busy server far longer than any other command. `stop` saves as well, so a
    save that is not answered in time does not hold it up; and a server that
    was told to stop does so, whether or not it still answers.
    """
    for command, wait in (("save-all flush", 40), ("stop", 10)):
        with Rcon(host, password, port=port, timeout=wait) as rcon:
            try:
                rcon.command(command)
            except RconError:
                pass
