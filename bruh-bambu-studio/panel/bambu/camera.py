"""The printer's camera, on the LAN, on demand.

Two kinds of camera, and the printer's model (or the `ipcam.rtsp_url` it
reports) says which:

* P1 and A1 send JPEG frames over TLS on port 6000. The session opens with
  one 80-byte packet — a 16-byte header, the user `bblp` and the access code,
  each padded to 32 bytes — and then every frame arrives as a 16-byte header
  whose first four bytes are the JPEG's length, followed by the JPEG.
* X1, P2S and H2 serve RTSPS on port 322 (`/streaming/live/1`), and only
  with "LAN mode live view" switched on in the printer's own settings.
  ffmpeg reads it and hands back JPEGs, two a second.

A frame is kept only when it is a whole JPEG (start and end markers both
there): a frame cut short decodes with its missing rows painted in, a green
or grey band across the picture. And a camera that encodes 1080 rows as
1088 and says so in the frame's header is told its real height (`fit`), so
the eight rows that are not the picture, a green bar along the bottom when
decoded, are cropped by the decoder rather than shown.

A camera is opened when somebody looks and closed when nobody has for
IDLE_S: a stream nobody watches is the printer's CPU and the LAN's
bandwidth for nothing. The newest frame is all that is kept.

A camera that connects is not one that works: a printer can take the
connection and send nothing for days. So what is said of a camera is said of
its pictures, never of its connection: `streaming` is a picture in the last
STREAMING_S, and `no_picture` is NO_PICTURE_S of asking with none. When the
last one came outlives the app and a reconnect (`last_at`, `keep_last`), or a
camera that has sent none since would read as one that never has. An outage
is kept the same way (`outage`, `keep_outage`), so a new Camera after a restart
or a Reconnect starts as the one that sent nothing, and Home Assistant's entity
stays unavailable until a picture has come. A camera that comes back for less
than STEADY_S and stops again is in the same outage: `since` stays, and `drops`
counts it.
"""
from __future__ import annotations

import collections
import logging
import os
import select
import shutil
import socket
import ssl
import struct
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger("bruh_bambu")

JPEG_PORT = 6000
RTSP_PORT = 322
IDLE_S = 45
CONNECT_TIMEOUT = 8
FRAME_TIMEOUT = 15
# ffmpeg connects, reads the stream for a while and waits for a key frame
# before its first picture, which is slower than the gap between two.
FIRST_FRAME_TIMEOUT = 45
# A picture this old is still what the camera sees now, and is served as that.
FRESH_S = 10
STREAMING_S = 30
# As long as a camera is kept open for one look (IDLE_S), so every look that
# brought nothing counts.
NO_PICTURE_S = 45
# A camera that sends nothing is tried again this often with nobody looking.
RETRY_S = 300
# Taking connections for this long without one picture, the printer is stuck.
STUCK_S = 3600
# Pictures for this long, first to last, end an outage; fewer are part of it.
STEADY_S = 180
# So a camera that is back is kept open this long, once, with nobody looking:
# by then it has given pictures for STEADY_S, or none for NO_PICTURE_S.
SETTLE_S = STEADY_S + NO_PICTURE_S + 5
# While pictures come, how often the time of the newest is kept.
KEEP_S = 300
MAX_FRAME = 4 * 1024 * 1024
RTSP_FPS = 2
SOI, EOI = b"\xff\xd8", b"\xff\xd9"

# What to check when no picture comes, by the kind of camera. The panel's
# camera box, failure detection and the Status sensor all say it from here.
ADVICE = {
    "disabled": "Turn on LAN mode live view in the printer's own settings (Settings, "
                "LAN Only Liveview).",
    "rtsp": "Check that LAN mode live view is on in the printer's own settings (Settings, "
            "LAN Only Liveview).",
    "jpeg": "Check that LAN mode is on in the printer's own settings.",
}
# Nothing brings a stuck one back but switching the printer off, which would end
# the print it is on: (while it prints or is paused, at any other time).
STUCK_ADVICE = ("Once this print ends, turn the printer off and on.",
                "Turn the printer off and on now.")
# The printer was gone and came back, and the camera is still silent: the next
# step, never the restart again. What was seen is said, not that somebody
# switched it off: from here a long network outage looks the same.
CAME_BACK = "The printer disconnected and came back, but the camera still sends nothing. "
# By the kind of camera, then (while it prints or is paused, at any other time).
NEXT_ADVICE = {
    "rtsp": (CAME_BACK + "Turn LAN Only Liveview off and on again in the printer's own settings. "
             "Once this print ends, install a firmware update if the printer offers one.",
             CAME_BACK + "Turn LAN Only Liveview off and on again in the printer's own settings, "
             "and install a firmware update if the printer offers one."),
    "jpeg": (CAME_BACK + "Once this print ends, install a firmware update if the printer's screen "
             "offers one.",
             CAME_BACK + "Install a firmware update if the printer's screen offers one. If it is "
             "up to date, the camera or its cable needs looking at."),
}
LAST_ADVICE = ("The printer has disconnected and come back {n} times, and the camera still sends "
               "nothing. The camera or its cable needs looking at: ask Bambu Lab's support.")
# It works for a moment and stops, again and again: switching the printer off
# and on is not what brings it back. By kind, then as NEXT_ADVICE.
DROPS = "The camera has come back and stopped again {n} times. "
DROPS_ADVICE = {
    "rtsp": (DROPS + "Check that the printer's Wi-Fi signal is strong. Once this print ends, "
             "install a firmware update if the printer offers one.",
             DROPS + "Check that the printer's Wi-Fi signal is strong, and install a firmware "
             "update if the printer offers one. If it goes on, ask Bambu Lab's support."),
    "jpeg": (DROPS + "Check that the printer's Wi-Fi signal is strong. If it is, the camera or its "
             "cable needs looking at once this print ends.",
             DROPS + "Check that the printer's Wi-Fi signal is strong, and install a firmware "
             "update if the printer offers one. If it goes on, the camera or its cable needs "
             "looking at."),
}
TRYING_ADVICE = "The printer is back. Trying the camera again."
# How long that is said: one try under way when it came back, and one after.
TRYING_S = 2 * FIRST_FRAME_TIMEOUT
# Not heard for this long, the printer was off (PrinterClient.gone). A dropped
# session is back at the first or second try, within 13 s, and one ping's
# interval more is all a quiet printer adds: 43 s. Switching a printer off,
# waiting and starting it up takes longer than that.
OFF_S = 45


class Silent(ConnectionError):
    """The camera took the connection and sent no picture."""


def auth_packet(access_code: str, user: str = "bblp") -> bytes:
    """The 80 bytes a P1/A1 camera wants before it sends a frame."""
    def pad(text: str) -> bytes:
        raw = str(text).encode("ascii", "replace")[:32]
        return raw + b"\x00" * (32 - len(raw))
    return struct.pack("<IIII", 0x40, 0x3000, 0, 0) + pad(user) + pad(access_code)


def read_exact(sock, n: int) -> bytes:
    chunks, got = [], 0
    while got < n:
        chunk = sock.recv(min(65536, n - got))
        if not chunk:
            raise ConnectionError("The camera closed the connection.")
        chunks.append(chunk)
        got += len(chunk)
    return b"".join(chunks)


def read_frame(sock) -> bytes:
    """One JPEG off a port-6000 stream."""
    header = read_exact(sock, 16)
    size = struct.unpack("<I", header[:4])[0]
    if not 0 < size <= MAX_FRAME:
        raise ConnectionError(f"The camera sent a frame header it cannot have meant ({size} bytes).")
    frame = read_exact(sock, size)
    if not frame.startswith(SOI):
        raise ConnectionError("The camera sent something that is not a JPEG.")
    return frame


def whole(frame: bytes) -> bool:
    """A JPEG with both its ends: the start marker, and the end marker
    (a camera may pad after it with zero bytes)."""
    return (isinstance(frame, (bytes, bytearray)) and frame.startswith(SOI)
            and bytes(frame).rstrip(b"\x00").endswith(EOI))


# Start-of-frame markers carry the picture's height and width; C4, C8 and
# CC share the range and are something else.
_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def fit(frame: bytes) -> bytes:
    """The frame with a padded height corrected: a 16:9 picture whose header
    says eight rows more than 16:9 (1920 x 1088) is a 1080-row picture in
    whole 16-row blocks, and its header is told 1080. Only the two height
    bytes change; anything else, or anything unreadable, is left as it was."""
    i = 2
    data = bytes(frame)
    while i + 9 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        if marker == 0xDA:  # start of scan: no frame header before it
            return frame
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker in _SOF:
            height, width = struct.unpack(">HH", data[i + 5:i + 9])
            if height > 8 and (height - 8) * 16 == width * 9:
                return data[:i + 5] + struct.pack(">H", height - 8) + data[i + 7:]
            return frame
        if length < 2:
            return frame
        i += 2 + length
    return frame


def split_jpegs(buffer: bytearray) -> list[bytes]:
    """Whole JPEGs out of an MJPEG byte stream, removing them from the buffer."""
    out = []
    while True:
        start = buffer.find(SOI)
        if start < 0:
            buffer.clear()
            return out
        end = buffer.find(EOI, start + 2)
        if end < 0:
            del buffer[:start]
            return out
        out.append(bytes(buffer[start:end + 2]))
        del buffer[:end + 2]


def rtsp_url(host: str, access_code: str, reported: str | None = None) -> str:
    """The stream's address with the credentials in it."""
    path = "/streaming/live/1"
    if reported and reported.lower().startswith("rtsp"):
        tail = reported.split("://", 1)[-1]
        path = "/" + tail.split("/", 1)[1] if "/" in tail else path
    return f"rtsps://bblp:{access_code}@{host}:{RTSP_PORT}{path}"


class Camera:
    """One printer's camera: a thread while somebody is looking.

    `printing` says whether the printer has a print on it, running or paused.
    `last_at` is when an earlier Camera of this printer last had a picture, and
    `keep_last` is told when this one did. `outage` is what an earlier one kept
    of a camera that sends nothing, and `keep_outage` is given this one's: since
    when (`since`, the last picture before it), since when it has been silent
    this time (`silent`), how often it came back and stopped again (`drops`), how
    often the printer was off during it (`restarts`), when it was last back
    (`back`), and since when it is gone now (`gone`).
    """

    def __init__(self, host: str, access_code: str, kind: str, rtsp: str | None = None,
                 mirror: Path | None = None, mirror_wanted=None, printing=None,
                 last_at: float | None = None, keep_last=None, outage: dict | None = None,
                 keep_outage=None):
        self.host, self.code, self.kind, self.rtsp = host, access_code, kind, rtsp
        self.frame: bytes | None = None
        # The picture held here. An earlier Camera's is `last_at` and never put
        # in here: everything that serves or judges a picture reads this.
        self.frame_at = 0.0
        self.last_at = last_at or 0.0
        self._keep_last = keep_last or (lambda _at: None)
        self._printing = printing or (lambda: False)
        self.error = ""
        outage = outage or {}
        self._keep_outage = keep_outage or (lambda _outage: None)
        self.out_since = float(outage.get("since") or 0)
        if self.out_since and self.last_at and "silent" not in outage:
            # Kept by a version whose `since` could be when it was first asked.
            self.out_since = min(self.out_since, self.last_at)
        self.out_silent = float(outage.get("silent") or outage.get("since") or 0)
        self.drops = int(outage.get("drops") or 0)
        # The first picture since the outage began, while that is not over.
        self.returned_at = 0.0
        # The last picture before the newest drop, while that may be the
        # printer's doing (_was_off).
        self.dropped_at = 0.0
        self.restarts = int(outage.get("restarts") or 0)
        self.back_at = float(outage.get("back") or 0)
        self.gone_since = float(outage.get("gone") or 0)
        self._saving = threading.Lock()
        # Nothing has come since an outage that was kept, so it is still one.
        self.no_picture = bool(self.out_since)
        self.wanted_at = 0.0
        self.started_at = 0.0
        self.failed_at = 0.0
        self.silent_since = 0.0
        self.stopped = False
        self._wake = threading.Event()
        self.mirror, self.mirror_wanted = mirror, mirror_wanted
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None

    # -- the panel's half --------------------------------------------------
    def _running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def want(self, again: bool = False) -> None:
        """Somebody is looking: keep (or start) the stream. `again` is
        somebody asking for another try: the wait before it is cut short."""
        self.wanted_at = time.time()
        with self._lock:
            if not self._running():
                self.started_at = self.wanted_at
                if not self.no_picture:
                    self.silent_since = 0.0
                self._wake.clear()
                self._thread = threading.Thread(target=self._run, daemon=True,
                                                name=f"camera-{self.host}")
                self._thread.start()
            elif again:
                self._wake.set()

    def latest(self, wait: float = 0.0, again: bool = False) -> bytes | None:
        """The picture now, or None: an old one is not what the camera sees."""
        asked = time.time()
        self.want(again)
        while time.time() - self.frame_at > FRESH_S:
            # A failure from before this was asked for is not the answer to it.
            if self.failed_at >= (asked if again else self.started_at) or \
                    time.time() - asked >= wait:
                return None
            time.sleep(0.1)
        return self.frame

    def tend(self, online: bool, gone: tuple[float, float] = (0.0, 0.0)) -> None:
        """On the panel's timer: a camera that sends nothing is tried again.

        Home Assistant asks an unavailable entity for no picture, so without
        this its entity would stay unavailable once the camera works again.
        `gone` is PrinterClient.gone: a printer that was off is tried at once.
        """
        if self.no_picture and self._was_off(*gone):
            log.info("The printer at %s is back; trying its camera again", self.host)
            self.want(again=True)
        elif online and self.no_picture and not self._running() \
                and time.time() - self.failed_at >= RETRY_S:
            self.want()

    def _was_off(self, heard: float, back: float) -> bool:
        """The printer came back from being off, for the first time it is asked.

        While it is gone, since when is kept with the outage: Reconnect and a
        restart of the app start a session that never heard it before.
        """
        with self._lock:
            before = self.gone_since
            # The printer went when the pictures did: no drop of the camera's.
            theirs = bool(self.dropped_at and heard and heard <= self.dropped_at + NO_PICTURE_S
                          and (not back or back >= self.dropped_at))
            if theirs:
                self.drops -= 1
                self.dropped_at = 0.0
            self.gone_since = 0.0 if back else heard or before
            since = heard or before
            # Silent while the printer was there, or it is only silent because
            # the printer went off, and that says nothing of the camera.
            off = (back > self.back_at and since - self.out_silent >= NO_PICTURE_S
                   and back - since >= OFF_S)
            if off:
                self.restarts += 1
                self.back_at = back
                self.silent_since = self.failed_at = 0.0
        if off or theirs or self.gone_since != before:
            self._save_outage()
        return off

    def advice(self) -> str:
        """What to check when no picture comes."""
        if self.restarts and self.kind != "disabled":
            silent = self.silent_since >= self.back_at
            if not silent and time.time() - self.back_at < TRYING_S:
                return TRYING_ADVICE
            # Not tried yet is the app started again: what it knew still holds.
            if silent or not self.failed_at:
                return LAST_ADVICE.format(n=self.restarts) if self.restarts > 1 \
                    else NEXT_ADVICE[self.kind][0 if self._printing() else 1]
        if self.drops > 1 and self.kind != "disabled":
            return DROPS_ADVICE[self.kind][0 if self._printing() else 1].format(n=self.drops)
        if self.silent_since and time.time() - self.silent_since >= STUCK_S:
            return STUCK_ADVICE[0 if self._printing() else 1]
        return ADVICE[self.kind]

    def state(self) -> dict:
        self._judge()
        age = time.time() - self.frame_at if self.frame_at else None
        return {"kind": self.kind,
                "streaming": self._running() and age is not None and age < STREAMING_S,
                "last_picture_at": self.frame_at or self.last_at or None, "error": self.error,
                "no_picture": self.no_picture,
                # Also while it is back too briefly to call the outage over.
                "no_picture_since": self.out_since or None,
                "advice": self.advice() if self.error or self.no_picture else ""}

    def _judge(self) -> None:
        """No picture, once it has been asked for long enough to know."""
        with self._lock:
            if self.no_picture or not self._running() \
                    or time.time() - max(self.frame_at, self.started_at) < NO_PICTURE_S:
                return
            self._out()
        self._save_outage()
        log.warning("No picture from the camera at %s: %s", self.host, self.error or "nothing came")

    def _out(self) -> None:
        """No picture comes, since the last one or, with none ever, since it was
        first asked for."""
        self.no_picture = True
        if self.returned_at and time.time() - self.returned_at > SETTLE_S + NO_PICTURE_S:
            # It was back and nothing found it silent in all that time.
            self.out_since, self.drops, self.returned_at = 0.0, 0, 0.0
        self.out_since = self.out_since or self.frame_at or self.last_at or self.started_at
        self.out_silent = max(self.frame_at, self.started_at)
        if self.returned_at:
            self.returned_at = 0.0
            self.drops += 1
            self.dropped_at = self.frame_at

    def _save_outage(self) -> None:
        """Keep the outage as it is now, or that there is none."""
        if self.stopped:
            return  # the Camera after this one has it
        with self._saving:
            try:
                self._keep_outage({"since": self.out_since, "silent": self.out_silent,
                                   "drops": self.drops, "restarts": self.restarts,
                                   "back": self.back_at, "gone": self.gone_since}
                                  if self.out_since else None)
            except OSError as exc:
                log.warning("Could not save that the camera at %s sends no picture: %s",
                            self.host, exc)

    def stop(self) -> None:
        # Over for good, whoever is still looking: a printer that moved or was
        # reconnected gets a new Camera, and Home Assistant's entity (the
        # mirror) would otherwise keep this one streaming beside it.
        self.stopped = True
        self._wake.set()
        self._remember()  # now, not as its thread ends: the new Camera reads it
        proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.kill()

    # -- the thread --------------------------------------------------------
    def _idle(self) -> bool:
        if self.stopped:
            return True
        if time.time() - self.wanted_at < IDLE_S:
            return False
        if self.returned_at and time.time() - self.returned_at < SETTLE_S:
            return False
        return not (self.mirror_wanted and self.mirror_wanted())

    def _got(self, frame: bytes) -> None:
        # A frame cut short is dropped and the last whole one stays.
        if not whole(frame):
            return
        frame = fit(frame)
        with self._lock:
            back, self.no_picture = self.no_picture, False
            self.frame, self.frame_at, self.error = frame, time.time(), ""
            self.failed_at = self.silent_since = 0.0
            self.back_at = self.gone_since = 0.0
            self.restarts = 0
            if self.out_since:
                self.returned_at = self.returned_at or self.frame_at
            over = bool(self.out_since) and self.frame_at - self.returned_at >= STEADY_S
            if over:
                self.out_since = self.out_silent = self.returned_at = self.dropped_at = 0.0
                self.drops = 0
        if back or over:
            self._save_outage()
        if abs(self.frame_at - self.last_at) >= KEEP_S:
            self._remember()
        if back:
            log.info("Pictures from the camera at %s again", self.host)
        if self.mirror is not None and self.mirror_wanted and self.mirror_wanted():
            try:
                self.mirror.parent.mkdir(parents=True, exist_ok=True)
                scratch = self.mirror.with_name(self.mirror.name + ".tmp")
                scratch.write_bytes(frame)
                os.replace(scratch, self.mirror)
            except OSError:
                pass  # Home Assistant's copy is a convenience; the panel still has the frame

    def _remember(self) -> None:
        """Keep when the newest picture came, if that is not kept already."""
        at = self.frame_at
        if not at or at == self.last_at:
            return
        self.last_at = at
        try:
            self._keep_last(at)
        except OSError as exc:
            log.warning("Could not save when the camera at %s last sent a picture: %s",
                        self.host, exc)

    def _run(self) -> None:
        backoff = 2.0
        while not self._idle():
            tried = time.time()
            try:
                if self.kind == "disabled":
                    self.error = f"The camera is off for the LAN. {ADVICE['disabled']}"
                    self.failed_at = tried
                    with self._lock:
                        self._out()
                    self._save_outage()
                    return
                if self.kind == "rtsp":
                    self._rtsp()
                else:
                    self._jpeg()
                backoff = 2.0
            except (OSError, ssl.SSLError, ConnectionError, ValueError) as exc:
                if not isinstance(exc, Silent):
                    self.silent_since = 0.0
                elif not self.silent_since or self.silent_since < self.back_at:
                    self.silent_since = max(tried, self.frame_at)
                self.error, self.failed_at = self._explain(exc), time.time()
            self._remember()
            if self._idle():
                break
            if self._wake.wait(backoff):
                self._wake.clear()
                backoff = 2.0
            else:
                backoff = min(backoff * 2, 30)
        self._judge()

    def _explain(self, exc: Exception) -> str:
        text = str(exc) or exc.__class__.__name__
        if isinstance(exc, Silent):
            return text
        if isinstance(exc, ConnectionRefusedError):
            port = RTSP_PORT if self.kind == "rtsp" else JPEG_PORT
            return (f"The printer refused the camera connection on port {port}. "
                    + ("Turn on LAN mode live view in the printer's settings."
                       if self.kind == "rtsp" else "Is the printer in LAN mode?"))
        if isinstance(exc, socket.timeout):
            return "The camera did not send a picture in time."
        return f"The camera stopped: {text}"

    def _jpeg(self) -> None:
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        raw = socket.create_connection((self.host, JPEG_PORT), timeout=CONNECT_TIMEOUT)
        with context.wrap_socket(raw, server_hostname=self.host) as sock:
            sock.settimeout(FRAME_TIMEOUT)
            sock.sendall(auth_packet(self.code))
            while not self._idle():
                try:
                    self._got(read_frame(sock))
                except TimeoutError:
                    raise Silent("The camera did not send a picture in time.") from None

    def _rtsp(self) -> None:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise ValueError("ffmpeg is not installed, so an RTSP camera cannot be read.")
        url = rtsp_url(self.host, self.code, self.rtsp)
        proc = subprocess.Popen(
            [ffmpeg, "-nostdin", "-loglevel", "error", "-rtsp_transport", "tcp",
             "-i", url, "-an", "-vf", f"fps={RTSP_FPS},scale='min(1280,iw)':-2",
             "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "6", "pipe:1"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        self._proc = proc
        # Read as it comes: a full pipe nobody empties stops ffmpeg.
        err: collections.deque = collections.deque(maxlen=20)
        errors = threading.Thread(target=err.extend, args=(proc.stderr,), daemon=True)
        errors.start()
        pipe = proc.stdout.fileno()
        buffer = bytearray()
        last, patience = time.time(), FIRST_FRAME_TIMEOUT
        try:
            while not self._idle():
                # A printer that drops off the network sends no end: ffmpeg
                # waits for it and says nothing. So this never waits on the
                # pipe alone, or the last picture stays up for good.
                if select.select([pipe], [], [], 1.0)[0]:
                    chunk = os.read(pipe, 65536)
                    if not chunk:
                        break
                    buffer.extend(chunk)
                    if len(buffer) > 2 * MAX_FRAME:
                        buffer.clear()
                    for frame in split_jpegs(buffer):
                        self._got(frame)
                        last, patience = time.time(), FRAME_TIMEOUT
                if time.time() - last > patience:
                    raise Silent("The camera stream stopped sending pictures.")
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            errors.join(timeout=2)
            proc.stdout.close()
            self._proc = None
        if not self._idle():
            said = err[-1].decode(errors="replace").strip() if err else ""
            reason = said[:200].replace(self.code, "****") or "it ended"
            raise ConnectionError(f"ffmpeg could not read the stream: {reason}")
