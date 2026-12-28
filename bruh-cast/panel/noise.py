"""The encrypted connection a TECHO5 screen opens to its dashboard server.

It is Noise NNpsk0 over X25519, ChaCha20-Poly1305 and SHA-256, keyed by the
key both ends hold: a screen with another key fails the handshake, and the
key itself never crosses the network. On the wire each handshake message and
each record is a 4-byte big-endian length and that many bytes.

PROLOGUE and PSK_LABEL are the firmware's own words. Change a letter of
either and no screen connects.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import struct

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

NAME = b"Noise_NNpsk0_25519_ChaChaPoly_SHA256"
PROLOGUE = b"techo5-dashcast/1"
PSK_LABEL = b"techo5-dashcast psk:"
RECORD_MAX = 60000                 # of the stream, in one record
WIRE_MAX = RECORD_MAX + 64
HANDSHAKE_MAX = 256                # a longer one is not even read
TAG = 16


class NoiseError(Exception):
    """The other end does not hold the key, or a record was changed."""


def psk(key: str) -> bytes:
    return hashlib.sha256(PSK_LABEL + key.encode("utf-8")).digest()


class Cipher:
    """One direction: a key and a counter, or no key yet."""

    def __init__(self, key: bytes | None = None) -> None:
        self.aead = ChaCha20Poly1305(key) if key else None
        self.n = 0

    def _nonce(self) -> bytes:
        nonce = b"\0\0\0\0" + struct.pack("<Q", self.n)
        self.n += 1
        return nonce

    def encrypt(self, data: bytes, ad: bytes = b"") -> bytes:
        return self.aead.encrypt(self._nonce(), data, ad) if self.aead else data

    def decrypt(self, data: bytes, ad: bytes = b"") -> bytes:
        if not self.aead:
            return data
        try:
            return self.aead.decrypt(self._nonce(), data, ad)
        except InvalidTag as err:
            raise NoiseError("a record that does not check out") from err


def _hkdf(chain: bytes, material: bytes, count: int) -> list[bytes]:
    temp = hmac.digest(chain, material, "sha256")
    out, last = [], b""
    for i in range(1, count + 1):
        last = hmac.digest(temp, last + bytes([i]), "sha256")
        out.append(last)
    return out


class Handshake:
    """The two messages of NNpsk0, for either end."""

    def __init__(self, key: str) -> None:
        self.h = self.ck = hashlib.sha256(NAME).digest()
        self.cipher = Cipher()
        self._hash(PROLOGUE)
        self.psk = psk(key)
        self.private = X25519PrivateKey.generate()
        self.public = self.private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)

    def _hash(self, data: bytes) -> None:
        self.h = hashlib.sha256(self.h + data).digest()

    def _mix(self, material: bytes) -> None:
        self.ck, key = _hkdf(self.ck, material, 2)
        self.cipher = Cipher(key)

    def _mix_psk(self) -> None:
        self.ck, mixed, key = _hkdf(self.ck, self.psk, 3)
        self._hash(mixed)
        self.cipher = Cipher(key)

    def _public(self, public: bytes) -> None:
        self._hash(public)
        self._mix(public)

    def _seal(self) -> bytes:
        out = self.cipher.encrypt(b"", self.h)
        self._hash(out)
        return out

    def _open(self, data: bytes) -> None:
        self.cipher.decrypt(data, self.h)
        self._hash(data)

    def _shared(self, theirs: bytes) -> None:
        self._mix(self.private.exchange(X25519PublicKey.from_public_bytes(theirs)))

    def split(self) -> tuple[Cipher, Cipher]:
        """What the end that spoke first sends with, and what it reads with."""
        first, second = _hkdf(self.ck, b"", 2)
        return Cipher(first), Cipher(second)

    def first(self) -> bytes:
        self._mix_psk()
        self._public(self.public)
        return self.public + self._seal()

    def answer(self, message: bytes) -> bytes:
        """The server's half: check the first message, and reply to it."""
        if len(message) != 32 + TAG:
            raise NoiseError("not a handshake")
        self._mix_psk()
        self._public(message[:32])
        self._open(message[32:])
        self._public(self.public)
        try:
            self._shared(message[:32])
        except ValueError as err:       # a public key of all zeros
            raise NoiseError("not a handshake") from err
        return self.public + self._seal()

    def finish(self, message: bytes) -> None:
        """The screen's half, for the tests."""
        self._public(message[:32])
        self._shared(message[:32])
        self._open(message[32:])


async def read_frame(reader: asyncio.StreamReader, most: int = WIRE_MAX) -> bytes:
    size = struct.unpack(">I", await reader.readexactly(4))[0]
    if not 0 < size <= most:
        raise NoiseError(f"a record of {size} bytes")
    return await reader.readexactly(size)


def frame(data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + data


class Channel:
    """The connection after the handshake: lines in, messages out."""

    def __init__(self, reader, writer, send: Cipher, recv: Cipher) -> None:
        self.reader, self.writer = reader, writer
        self._send, self._recv = send, recv
        self._buffer = b""

    @classmethod
    async def accept(cls, reader, writer, key: str) -> "Channel":
        shake = Handshake(key)
        writer.write(frame(shake.answer(await read_frame(reader, HANDSHAKE_MAX))))
        await writer.drain()
        theirs, ours = shake.split()
        return cls(reader, writer, ours, theirs)

    @classmethod
    async def connect(cls, reader, writer, key: str) -> "Channel":
        shake = Handshake(key)
        writer.write(frame(shake.first()))
        await writer.drain()
        shake.finish(await read_frame(reader, HANDSHAKE_MAX))
        ours, theirs = shake.split()
        return cls(reader, writer, ours, theirs)

    async def read(self) -> bytes:
        return self._recv.decrypt(await read_frame(self.reader))

    async def line(self, most: int = 4096) -> bytes:
        while b"\n" not in self._buffer:
            if len(self._buffer) > most:
                raise NoiseError("a line that never ends")
            self._buffer += await self.read()
        line, self._buffer = self._buffer.split(b"\n", 1)
        return line

    async def write(self, data: bytes) -> None:
        # Sealed and queued with no await between, so two messages never mix.
        for i in range(0, len(data), RECORD_MAX):
            self.writer.write(frame(self._send.encrypt(data[i:i + RECORD_MAX])))
        await self.writer.drain()
