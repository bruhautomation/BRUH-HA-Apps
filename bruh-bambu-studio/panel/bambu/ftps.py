"""The printer's storage, over implicit FTPS on port 990.

Bambu printers serve their SD card (or internal storage) as FTP wrapped in
TLS from the first byte — IMPLICIT FTPS — with the user `bblp` and the
access code as the password. Python's ftplib only speaks the explicit kind
(plain FTP, then AUTH TLS), so the control socket is wrapped here as it is
connected.

Three details are the difference between this working and hanging:

* The data channel must RESUME the control channel's TLS session. The
  printer's server refuses a data connection that negotiates a new one,
  which ftplib does by default — `ntransfercmd` passes the session through.
* An upload must not `unwrap()` the data socket at the end. ftplib's own
  `storbinary` does, and the printer never answers the close_notify, so a
  finished upload hangs until the timeout.
* Nor may it simply close it, in either of two ways (#949):

  - An X1 Carbon's server counts a data channel that ends without a TLS
    close_notify as a broken stream and answers 426 "Failure reading
    network stream", even for a 10 mm cube; a plain FIN is, to TLS, what
    an attacker cutting the file short looks like. So the close_notify IS
    sent, by an `unwrap()` that waits only `CLOSE_NOTIFY_WAIT` for the
    answer other printers never give.
  - Over TLS 1.3 the server sends session tickets on the data channel
    after the handshake; a socket closed with unread bytes waiting is
    reset, not closed, and the reset throws away whatever was still in
    the send buffer. So after the close_notify the socket is half-closed,
    what the server sends is read and discarded until it closes its side,
    and only then is it closed.
* Not every printer starts a file part-way: an A1 answers REST with 502. A
  job there is fetched whole, once, and read from that copy (`Storage.copy`).

The printer's certificate is self-signed per device, so it is not verified
— the access code is what authenticates the session, the same arrangement
Bambu Studio itself makes on a LAN.
"""
from __future__ import annotations

import calendar
import collections
import ftplib
import logging
import os
import posixpath
import re
import shutil
import socket
import ssl
import tempfile
import threading
import time
import unicodedata

log = logging.getLogger("bruh_bambu")

PORT = 990
USER = "bblp"
TIMEOUT = 30
# How long the answer to a transfer cut on purpose is waited for.
ANSWER_WAIT = 5
# How long, after the last byte of an upload, the server is given to close
# its side of the data channel. It is also how long a slow card has to
# take in the tail of the file before the socket is closed anyway.
FINISH_WAIT = 20
# How long the printer's answer to the upload's close_notify is waited for.
# An X1 answers at once; a P1 or A1 never does, and the upload is whole
# either way, so this is short.
CLOSE_NOTIFY_WAIT = 3
CHUNK = 64 * 1024
# The largest job fetched whole to look inside it (library.MAX_UPLOAD), and
# the room left on the disk beside it.
MAX_COPY = 512 * 1024 * 1024
ROOM = 256 * 1024 * 1024
KEEP_COPY_S = 3600
# The printers that refused REST, by address: the next file is fetched whole
# without asking again. And the last file fetched from each, {address: ((name,
# size), open file, when)}, so a job's picture, its look plan and its Print are
# one download. The file has no name on the disk: it is gone when the next one
# takes its place, after KEEP_COPY_S, and when the app stops, however it stops.
_NO_REST: set[str] = set()
_COPIES: dict[str, tuple] = {}
_COPYING: dict[str, threading.Lock] = collections.defaultdict(threading.Lock)

# A name on the printer's storage. Plain, flat and short: the printer's
# own file list and its screen both choke on anything clever.
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,120}$")


def _context(tls12: bool = False) -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    if tls12:
        context.maximum_version = ssl.TLSVersion.TLSv1_2
    return context


def drop_old_copies() -> None:
    """On the panel's timer: a big job is not kept on the disk for days."""
    for host, (_key, _file, at) in list(_COPIES.items()):
        if time.time() - at > KEEP_COPY_S:
            _COPIES.pop(host, None)


class UploadError(RuntimeError):
    """An upload the printer did not take, in words a person can act on."""


class RestRefused(ftplib.error_perm):
    """The printer does not start a file part-way through."""


class DownloadError(ftplib.Error):
    """A file that could not be fetched whole, in words that end a sentence.

    Not an OSError: zipfile turns one into "not a zip file", and a job that
    could not be read would be printed as one that says nothing about itself.
    """


class ImplicitFTPS(ftplib.FTP_TLS):
    """FTP_TLS that wraps the control socket on connect."""

    def __init__(self, *args, tls12: bool = False, **kwargs):
        super().__init__(*args, context=_context(tls12), **kwargs)
        self._sock = None

    @property
    def sock(self):
        return self._sock

    @sock.setter
    def sock(self, value):
        if value is not None and not isinstance(value, ssl.SSLSocket):
            value = self.context.wrap_socket(value, server_hostname=self.host)
        self._sock = value

    def sendcmd(self, cmd):
        try:
            return super().sendcmd(cmd)
        except ftplib.error_perm as exc:
            if cmd.startswith("REST "):
                raise RestRefused(str(exc)) from exc
            raise

    def ntransfercmd(self, cmd, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(
                conn, server_hostname=self.host, session=self.sock.session)
        return conn, size


def safe_name(name: str) -> str:
    base = posixpath.basename(str(name or "").replace("\\", "/"))
    if not SAFE_NAME.match(base) or base in (".", ".."):
        raise ValueError(
            f"{base!r} is not a name the printer can store. Use letters, "
            f"digits, spaces, dots, dashes and underscores.")
    return base


def storable_name(name: str) -> str:
    """A name the printer can store for a library file of any name.

    safe_name refuses, which is right for a name somebody asked for; a file
    from Printables called "Bob's hook, v2.stl" is only being sent.
    """
    text = "".join(c for c in unicodedata.normalize("NFKD", str(name or ""))
                   if not unicodedata.combining(c))
    end = re.search(r"(\.gcode)?\.3mf$", text, re.I)
    suffix = end.group(0) if end else ""
    stem = re.sub(r"[^A-Za-z0-9._()+-]+", "_", text[:len(text) - len(suffix)])
    stem = re.sub(r"^[^A-Za-z0-9]+", "", stem)[:121 - len(suffix)]
    return safe_name((stem or "part") + suffix)


MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug",
                                       "sep", "oct", "nov", "dec"), start=1)}


def listing_time(date: str | None, now: float | None = None) -> float | None:
    """A LIST row's date ("Oct 29 14:03", or "Mar  3  2025" for an older
    file) as a timestamp, or None. A date with a time and no year is within
    the last six months, so one that would land in the future was last year.
    The printer's clock and the house's may disagree by a time zone; the
    order of the files is what this is for."""
    bits = str(date or "").split()
    if len(bits) != 3 or bits[0][:3].lower() not in MONTHS or not bits[1].isdigit():
        return None
    month, day = MONTHS[bits[0][:3].lower()], int(bits[1])
    now = time.time() if now is None else now
    try:
        if ":" in bits[2]:
            hour, minute = (int(x) for x in bits[2].split(":", 1))
            year = time.gmtime(now).tm_year
            stamp = calendar.timegm((year, month, day, hour, minute, 0))
            if stamp > now + 2 * 86400:
                stamp = calendar.timegm((year - 1, month, day, hour, minute, 0))
            return float(stamp)
        return float(calendar.timegm((int(bits[2]), month, day, 0, 0, 0)))
    except (ValueError, OverflowError):
        return None


def _finish_upload(conn, wait: float = FINISH_WAIT) -> str:
    """End an upload's data channel the way TLS says a stream ends, without
    hanging and without a reset (see the module's notes).

    unwrap() sends the close_notify first and then waits for the server's;
    the wait is what hung on printers that never answer, so it is bounded
    and its timeout is not a failure. Then a half-close sends the FIN, and
    whatever the server sent and nobody read (TLS 1.3 session tickets, its
    own close_notify) is read off so the close is not a reset. After
    SSLSocket.shutdown the socket is plain TCP: what is read here is TLS
    records, and they are thrown away.

    Returns how the printer took the close_notify, for the upload's log
    line: "answered", "sent, no answer", "sent, then <error>", or "plain" off TLS.
    """
    closed = "plain"
    if isinstance(conn, ssl.SSLSocket):
        try:
            conn.settimeout(min(CLOSE_NOTIFY_WAIT, wait))
            conn.unwrap()
            closed = "answered"
        except TimeoutError:
            closed = "sent, no answer"  # a P1 or A1 never answers
        except (OSError, ValueError) as exc:
            # The far end closed first, or was already gone.
            closed = f"sent, then {exc.__class__.__name__}"
    try:
        conn.shutdown(socket.SHUT_WR)
    except OSError:
        conn.close()  # already closed by the far end
        return closed
    deadline = time.monotonic() + wait
    try:
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            conn.settimeout(left)
            if not conn.recv(CHUNK):
                break  # the server has closed its side: it has the whole file
    except OSError:
        pass  # a timeout or a reset after the FIN: what was sent was sent
    finally:
        conn.close()
    return closed


def _tls_words(sock) -> str:
    try:
        cipher = sock.cipher()
        return f"{sock.version()} {cipher[0] if cipher else ''}".strip()
    except (OSError, AttributeError, ValueError):
        return "unknown"


def _attempt_words(seen: dict) -> str:
    """One attempt of an upload as one line for the log and the error."""
    if "control" not in seen:
        return f"{seen.get('tls')}, {seen.get('error')}."
    bits = [f"control {seen['control']}"]
    if "data" in seen:
        bits.append(f"data {seen['data']}"
                    + {True: " (session resumed)", False: " (NEW session)"}.get(
                        seen.get("resumed"), ""))
    if "sent" in seen:
        bits.append(f"sent {seen['sent']} bytes")
    if "close_notify" in seen:
        bits.append(f"close_notify {seen['close_notify']}")
    if "reply" in seen:
        bits.append(f"printer said {seen['reply']!r}")
    if "error" in seen:
        bits.append(f"printer said {seen['error']!r}")
        stored = seen.get("stored")
        bits.append("the file is not on its storage" if stored is None
                    else f"its storage holds {stored} bytes of it")
        if seen.get("ok"):
            bits.append("so the upload is whole and was accepted")
    return ", ".join(bits) + "."


class Storage:
    """One session against one printer's storage, opened when it is first used."""

    def __init__(self, host: str, access_code: str, *, port: int = PORT,
                 timeout: int = TIMEOUT):
        self.host, self.code, self.port, self.timeout = host, access_code, port, timeout
        self._ftp: ImplicitFTPS | None = None
        self.tls12 = False
        # What each attempt of the last upload saw, for the log and the error.
        self.attempts: list[dict] = []

    def _connect(self) -> ImplicitFTPS:
        ftp = ImplicitFTPS(timeout=self.timeout, tls12=self.tls12)
        ftp.connect(self.host, self.port, timeout=self.timeout)
        ftp.login(USER, self.code)
        ftp.prot_p()
        return ftp

    @property
    def ftp(self) -> ImplicitFTPS:
        if self._ftp is None:
            self._ftp = self._connect()
        return self._ftp

    def __enter__(self) -> "Storage":
        return self

    def __exit__(self, *exc):
        if self._ftp is not None:
            try:
                self._ftp.quit()
            except (OSError, EOFError, ftplib.Error):
                self._ftp.close()
        self._ftp = None

    def listing(self, path: str = "/") -> list[dict]:
        rows: list[str] = []
        self.ftp.retrlines(f"LIST {path}", rows.append)
        out = []
        for row in rows:
            parts = row.split(None, 8)
            if len(parts) < 9:
                continue
            name = parts[8]
            if name in (".", ".."):
                continue
            out.append({"name": name, "dir": row.startswith("d"),
                        "size": int(parts[4]) if parts[4].isdigit() else None,
                        "date": " ".join(parts[5:8])})
        return out

    def upload(self, local_path: str, name: str, progress=None) -> int:
        """Store a file on the printer, and say in the log what happened.

        Every attempt logs one line: the TLS version and cipher of both
        channels, whether the data channel resumed the session, how the
        printer took the close_notify, and its answer. A printer that
        refuses an upload it nevertheless holds whole (the 426 of #949 is
        about how the connection ended, not what arrived) is believed by
        the size of the file on its storage. Otherwise one more attempt is
        made on a fresh session capped at TLS 1.2, and after that the
        failure is raised with every attempt in it.
        """
        name = safe_name(name)
        _COPIES.pop(self.host, None)  # it may be of the file this replaces
        total = os.path.getsize(local_path)
        self.attempts = []
        for tls12 in (False, True):
            if tls12:
                self._reopen()
                self.tls12 = True
                try:
                    self._ftp = self._connect()
                except (OSError, EOFError, ftplib.Error) as exc:
                    self.attempts.append({"tls": "capped at TLSv1.2",
                                          "error": f"could not connect: {exc}"})
                    break
            seen = self._upload_once(local_path, name, total, progress)
            self.attempts.append(seen)
            log.info("Upload of %s (%d bytes) to %s: %s", name, total, self.host,
                     _attempt_words(seen))
            if seen.get("ok"):
                return total
        raise UploadError(
            f"The printer did not take the upload of {name}. "
            + " Then: ".join(_attempt_words(seen) for seen in self.attempts))

    def _upload_once(self, local_path: str, name: str, total: int, progress) -> dict:
        seen: dict = {"control": _tls_words(self.ftp.sock)}
        try:
            self.ftp.voidcmd("TYPE I")
            conn = self.ftp.transfercmd(f"STOR {name}")
            seen["data"] = _tls_words(conn)
            seen["resumed"] = getattr(conn, "session_reused", None)
            sent = 0
            try:
                with open(local_path, "rb") as handle:
                    while True:
                        block = handle.read(CHUNK)
                        if not block:
                            break
                        conn.sendall(block)
                        sent += len(block)
                        if progress:
                            progress(sent, total)
            finally:
                seen["sent"] = sent
                seen["close_notify"] = _finish_upload(conn)
            seen["reply"] = self.ftp.voidresp().strip()
            seen["ok"] = True
        except (OSError, EOFError, ftplib.Error) as exc:
            seen["error"] = str(exc).strip() or exc.__class__.__name__
            # The printer may hold the whole file all the same.
            seen["stored"] = self._stored_size(name)
            if seen["stored"] == total and seen.get("sent") == total:
                seen["ok"] = True
        return seen

    def _stored_size(self, name: str) -> int | None:
        try:
            for row in self.listing():
                if row["name"] == name and not row["dir"]:
                    return row["size"]
        except (OSError, EOFError, ftplib.Error, AttributeError):
            pass  # a session the failure left unusable cannot answer
        return None

    def delete(self, name: str) -> None:
        self.ftp.delete(safe_name(name))

    def read_range(self, name: str, offset: int, length: int) -> bytes:
        """`length` bytes of a file from `offset`, without fetching the rest.

        REST then RETR, and the data socket is closed as soon as enough has
        arrived: a thumbnail out of a 40 MB print job is a few reads of a
        few kilobytes. The server answers the cut transfer with a 426 or
        451, which is expected here and read off the control channel.
        """
        chunks: list[bytes] = []
        self._receive(name, offset, length, chunks.append)
        return b"".join(chunks)

    def copy(self, name: str, size: int):
        """The whole file, as an open one on this side to read from.

        For a printer that refuses REST. One copy a printer is kept, and who
        asks while it is on its way waits for it rather than for a session.
        """
        with _COPYING[self.host]:
            kept = _COPIES.get(self.host)
            if kept and kept[0] == (name, size):
                return kept[1]
            if size > MAX_COPY:
                raise DownloadError(f"this printer sends only whole files, and at "
                                    f"{size / 1e6:.0f} MB {name} is too big to fetch")
            if shutil.disk_usage(tempfile.gettempdir()).free < size + ROOM:
                raise DownloadError(f"this printer sends only whole files, and there is no room for "
                                    f"{name} ({size / 1e6:.0f} MB) on Home Assistant's disk")
            _COPIES.pop(self.host, None)
            copy = tempfile.TemporaryFile()
            started = time.monotonic()
            try:
                got = self._receive(name, 0, size, copy.write)
                copy.flush()
            except ftplib.error_perm:
                raise  # not there, or not allowed: the printer's own words
            except (OSError, EOFError, ftplib.Error) as exc:
                raise DownloadError(f"the printer did not send {name}: {exc}") from exc
            if got < size:
                raise DownloadError(f"the printer stopped sending {name} after {got / 1e6:.1f} of "
                                    f"{size / 1e6:.1f} MB")
            log.info("Fetched %s (%d bytes) from %s whole in %.0f s", name, size, self.host,
                     time.monotonic() - started)
            _COPIES[self.host] = ((name, size), copy, time.time())
            return copy

    def _receive(self, name: str, offset: int, length: int, take) -> int:
        """Hand `length` bytes of a file from `offset` to `take`, and say how
        many there were."""
        self.ftp.voidcmd("TYPE I")
        conn = self.ftp.transfercmd(f"RETR {name}", rest=offset if offset else None)
        got = 0
        try:
            while got < length:
                block = conn.recv(min(CHUNK, length - got))
                if not block:
                    break
                take(block)
                got += len(block)
        finally:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # already closed by the far end
            conn.close()
        # The answer to a cut transfer (426 or 451, or a 226 when the cut came
        # at the end) is read off the control channel. Some printers never
        # send one: that wait is bounded, and the session, now out of step,
        # is closed and the next read opens a fresh one. The bytes already
        # read are good either way.
        sock = getattr(self.ftp, "sock", None)
        previous = sock.gettimeout() if hasattr(sock, "gettimeout") else None
        try:
            if hasattr(sock, "settimeout"):
                sock.settimeout(ANSWER_WAIT)
            self.ftp.voidresp()
        except (ftplib.error_temp, ftplib.error_perm, ftplib.error_reply):
            pass  # the transfer was cut on purpose; the server says so
        except (OSError, EOFError):
            self._reopen()
            return got
        if hasattr(sock, "settimeout"):
            try:
                sock.settimeout(previous)
            except OSError:
                pass  # a socket the server has since closed needs no timeout
        return got

    def _reopen(self) -> None:
        try:
            if self._ftp is not None:
                self._ftp.close()
        except (OSError, EOFError, ftplib.Error):
            pass  # closing a session that is already gone changes nothing
        self._ftp = None


class RemoteFile:
    """A file on the printer, read-only and seekable, for zipfile.

    Reads are cached in BLOCK-sized pieces, so the end-of-archive search,
    the central directory and one member cost three or four transfers. A
    printer that refuses REST is read from a copy of the whole file instead.
    """

    BLOCK = 64 * 1024

    def __init__(self, storage: "Storage", name: str, size: int):
        self.storage, self.name, self.size = storage, name, int(size)
        self.pos = 0
        self.error: Exception | None = None
        self._blocks: dict[int, bytes] = {}
        self._copy = None

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = 0) -> int:
        base = {0: 0, 1: self.pos, 2: self.size}[whence]
        self.pos = max(0, min(self.size, base + offset))
        return self.pos

    def _block(self, index: int) -> bytes:
        if index not in self._blocks:
            start = index * self.BLOCK
            want = min(self.BLOCK, self.size - start)
            try:
                block = self.storage.read_range(self.name, start, want)
                if len(block) < want:
                    # The printer closed the data channel early: a hole in
                    # the file, not a smaller one. zipfile would call it "not
                    # a zip" and the file would be remembered as pictureless.
                    raise OSError(f"the printer sent {len(block)} of {want} bytes")
                self._blocks[index] = block
            except RestRefused:
                raise  # not a failure: _some reads it another way
            except (OSError, EOFError, ftplib.Error) as exc:
                # zipfile turns a read error into "not a zip file"; this is
                # how a caller tells "could not read it" from "has none".
                self.error = exc
                raise
        return self._blocks[index]

    def _some(self, n: int) -> bytes:
        """Up to `n` bytes from where it is."""
        host = self.storage.host
        if self._copy is None and not (host in _NO_REST and self.size > self.BLOCK):
            index, inside = divmod(self.pos, self.BLOCK)
            try:
                return self._block(index)[inside:inside + n]
            except RestRefused as exc:
                log.info("%s does not send part of a file (%s): files are fetched whole", host, exc)
                _NO_REST.add(host)
        if self._copy is None:
            try:
                self._copy = self.storage.copy(self.name, self.size)
            except (OSError, EOFError, ftplib.Error) as exc:
                self.error = exc
                raise
        return os.pread(self._copy.fileno(), n, self.pos)

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            n = self.size - self.pos
        n = min(n, self.size - self.pos)
        out = bytearray()
        while n > 0:
            block = self._some(n)
            if not block:
                break
            out += block
            self.pos += len(block)
            n -= len(block)
        return bytes(out)
