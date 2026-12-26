"""One live MQTT session per printer.

The printer is the broker (port 8883, TLS, user `bblp`, password = the
access code shown on its screen under LAN settings), so there is nothing to
install and nothing in the cloud: this connects, subscribes to the report
topic, asks for a `pushall`, and merges every delta that follows into one
status.

paho runs its own network thread (`loop_start`), so nothing here blocks the
panel's event loop; the panel reads `summary()` and calls `send()`. paho
1.x and 2.x construct differently, and Debian ships 1.6 while pip ships 2.x,
so `_make_client` tries the 2.x signature first.

Newer firmware also requires LAN-only mode and Developer mode on the
printer before a third-party client may CONTROL it (it will still report
status without). A command the printer ignores looks identical to one it
obeyed, so `send` returns the request's sequence id and the panel reads the
printer's echo off the report to say which happened.
"""
from __future__ import annotations

import json
import logging
import ssl
import threading
import time

from . import protocol

try:
    import paho.mqtt.client as mqtt
except ImportError:  # pragma: no cover - the image ships python3-paho-mqtt
    mqtt = None

LOG = logging.getLogger("bruh_bambu.mqtt")
PORT = 8883
# A P1/A1 is documented to stall if asked for a full report more often than
# every few minutes; the deltas keep the status current in between.
PUSHALL_EVERY_S = 300
# No report for this long while connected means the session is not
# hearing the printer even though the socket is up.
STALE_AFTER_S = 120
KEEPALIVE_S = 30
ECHO_WAIT_S = 8
# Firmware with Bambu's authorization echoes an unsigned command like any
# other and then raises protocol.COMMAND_REFUSED_HMS in its next report, so
# a command is not called done until this long after it was sent.
REFUSAL_WAIT_S = 4
# What says which print a report is about, beside its name. A printer fills in
# the ones it has, and 0 is "none".
JOB_IDS = ("task_id", "subtask_id", "gcode_start_time")


def job_of(section: dict) -> dict:
    """The print a report is about, to know it again after a restart."""
    job = {"file": section.get("subtask_name") or section.get("gcode_file"),
           **{key: section.get(key) for key in JOB_IDS}}
    return {key: str(value) for key, value in job.items() if str(value or 0).strip() != "0"}


def same_job(a: dict, b: dict) -> bool:
    """The same name, and no id both have that says otherwise."""
    return bool(a.get("file")) and a["file"] == b.get("file") and all(
        a[key] == b[key] for key in a.keys() & b.keys())


class CommandRefused(RuntimeError):
    """The printer said no to a command (its echo, or the verification HMS)."""


def _make_client(client_id: str):
    try:
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, client_id=client_id,
                           protocol=mqtt.MQTTv311)
    except (AttributeError, TypeError):
        return mqtt.Client(client_id=client_id, protocol=mqtt.MQTTv311)


class PrinterClient:
    def __init__(self, host: str, serial: str, access_code: str, model: str = "",
                 end: dict | None = None, keep_end=None):
        self.host, self.serial, self.code = host, serial, access_code
        # The saved model: it says whether the AMS is an AMS Lite.
        self.model = model
        self.status: dict = {}
        self.connected = False
        self.last_report = 0.0
        # When anything last came from the printer, a report or its answer to
        # a ping (one every KEEPALIVE_S), and the last time it was gone: when
        # it was last heard before that, and when it was back.
        self._heard_at = 0.0
        self._absence = (0.0, 0.0)
        self.last_error = ""
        # When the finished or failed print the printer shows ended: seen by
        # this connection, or by an earlier one that kept it (`end`, `{at, job}`).
        # None when nobody saw it end.
        self.ended_at: float | None = None
        self._end = end if isinstance(end, dict) else None
        self._keep_end = keep_end or (lambda _end: None)
        self._state: str | None = None
        self._lock = threading.Lock()
        self._seq = int(time.time()) % 100000
        self._echoes: dict[str, dict] = {}
        # When a report last carried the command-refused HMS entry.
        self._refused_at = 0.0
        self._last_pushall = 0.0
        self._client = None
        # The last attempt was answered with a refusal, which last_error says.
        self._turned_away = False

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        if mqtt is None:
            self.last_error = "paho-mqtt is not installed in this image."
            return
        client = _make_client(f"bruh-bambu-{self.serial[-6:]}-{int(time.time())}")
        client.username_pw_set("bblp", self.code)
        context = ssl.create_default_context()
        # The printer's certificate is self-signed per device; the access
        # code is what authenticates, as it is for Bambu Studio on a LAN.
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        client.tls_set_context(context)
        client.on_connect = self._on_connect
        client.on_connect_fail = self._on_connect_fail
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.on_log = self._on_log
        client.reconnect_delay_set(min_delay=2, max_delay=60)
        self._client = client
        try:
            client.connect_async(self.host, PORT, keepalive=KEEPALIVE_S)
        except (OSError, ValueError) as exc:
            self.last_error = f"Could not reach {self.host}: {exc}"
        client.loop_start()

    def stop(self) -> None:
        if self._client is not None:
            try:
                self._client.disconnect()
            finally:
                self._client.loop_stop()
        self._client = None
        self.connected = False

    # -- paho callbacks (its thread) ---------------------------------------
    def _on_connect(self, client, _userdata, _flags, rc, *_):
        code = getattr(rc, "value", rc)
        if code != 0:
            self.connected = False
            self._turned_away = True
            self.last_error = (
                "The printer refused the access code. Check the code on the printer's screen "
                "(it changes when LAN mode is switched off and on), and that LAN-only mode is on."
                if code in (4, 5) else f"The printer refused the connection (code {code}).")
            LOG.warning("%s (%s): %s", self.serial, self.host, self.last_error)
            return
        now = time.time()
        self._absence, self._heard_at = (self._heard_at, now), now
        self.connected = True
        self._turned_away = False
        self.last_error = ""
        client.subscribe(f"device/{self.serial}/report")
        self._publish(protocol.pushall())

    def _on_connect_fail(self, _client, _userdata, *_):
        """Nothing answered at the address: paho retries, and says so nowhere else."""
        self.connected = False
        self.last_error = (f"Nothing answered at {self.host}. Check that the printer is on "
                           "and that its address is right.")

    def _on_disconnect(self, _client, _userdata, rc, *_):
        self.connected = False
        code = getattr(rc, "value", rc)
        # paho reports a refused connection as a lost one straight after the
        # refusal; the refusal is the half somebody can act on.
        if code and not self._turned_away:
            self.last_error = f"Lost the connection to the printer (code {code})."
            LOG.info("%s (%s): %s", self.serial, self.host, self.last_error)

    def _on_log(self, _client, _userdata, _level, line):
        """The answer to a ping, which paho says nowhere but in its log: how
        lately a printer with nothing to report was there."""
        if line == "Received PINGRESP":
            self._heard_at = time.time()

    def _on_message(self, _client, _userdata, message):
        self._heard_at = time.time()
        try:
            report = json.loads(message.payload.decode("utf-8", "replace"))
        except ValueError:
            return  # a frame that is not JSON carries no status
        if not isinstance(report, dict):
            return
        with self._lock:
            protocol.deep_merge(self.status, report)
            heard, self.last_report = self.last_report, time.time()
            self._note_state(self.last_report - heard)
            section = report.get("print")
            if isinstance(section, dict) and isinstance(section.get("hms"), list) and any(
                    isinstance(h, dict) and protocol.hms_code(h) == protocol.COMMAND_REFUSED_HMS
                    for h in section["hms"]):
                self._refused_at = time.time()
            for section in report.values():
                if isinstance(section, dict) and "sequence_id" in section:
                    self._echoes[str(section["sequence_id"])] = section
            if len(self._echoes) > 64:
                for key in list(self._echoes)[:-32]:
                    self._echoes.pop(key, None)

    def _note_state(self, silence: float) -> None:
        """Stamp the moment a print ends, for "finished 2 h ago", and keep it:
        the printer never says when it was. `silence` is the time since the
        report before this one."""
        section = self.status.get("print") if isinstance(self.status.get("print"), dict) else {}
        state = str(section.get("gcode_state") or "").strip().lower() or None
        before, self._state = self._state, state
        if state in protocol.ACTIVE_STATES:
            self.ended_at = None
            if before not in protocol.ACTIVE_STATES:
                self._remember(None)
        elif state not in ("finish", "failed"):
            self.ended_at = None
        elif before in protocol.ACTIVE_STATES:
            # After a silence it ended somewhere in there, which is not known.
            if silence <= STALE_AFTER_S:
                self.ended_at = self.last_report
                self._remember({"at": self.ended_at, "job": job_of(section)})
        elif self.ended_at is None and self._end and same_job(self._end.get("job") or {},
                                                              job_of(section)):
            self.ended_at = self._end.get("at")

    def _remember(self, end: dict | None) -> None:
        self._end = end
        try:
            self._keep_end(end)
        except OSError as exc:
            LOG.warning("%s: could not save when the print ended: %s", self.serial, exc)

    # -- the panel's half --------------------------------------------------
    def _publish(self, payload: dict) -> str:
        with self._lock:
            self._seq += 1
            seq = str(self._seq)
        if self._client is None:
            raise ConnectionError("Not connected to the printer.")
        self._client.publish(f"device/{self.serial}/request",
                             protocol.request(payload, int(seq)))
        if "pushing" in payload:
            self._last_pushall = time.time()
        return seq

    def send(self, payload: dict) -> dict:
        """Publish one request and wait briefly for the printer's echo.

        The echo carries `result` ("success"/"fail") and sometimes `reason`.
        No echo is reported as such — not as a success. An echo is not the
        last word: the verification HMS raised after it (REFUSAL_WAIT_S) is
        a refusal, raised as CommandRefused naming Developer Mode.
        """
        if not self.connected:
            raise ConnectionError(self.last_error or "Not connected to the printer.")
        sent = time.time()
        seq = self._publish(payload)
        echo = None
        while True:
            with self._lock:
                if echo is None:
                    echo = self._echoes.pop(seq, None)
                refused = self._refused_at >= sent
            if refused:
                raise CommandRefused(protocol.COMMAND_REFUSED)
            if echo is not None and str(echo.get("result") or "").lower() == "fail":
                reason = echo.get("reason") or echo.get("err_code") or "no reason given"
                raise CommandRefused(f"The printer refused it: {reason}")
            now = time.time()
            if echo is not None and now - sent >= min(REFUSAL_WAIT_S, ECHO_WAIT_S):
                return {"acknowledged": True,
                        "result": str(echo.get("result") or "").lower() or "ok"}
            if now - sent >= ECHO_WAIT_S:
                return {"acknowledged": False}
            time.sleep(0.1)

    def tick(self) -> None:
        """Called on the panel's timer: an occasional full report."""
        if self.connected and time.time() - self._last_pushall > PUSHALL_EVERY_S:
            try:
                self._publish(protocol.pushall())
            except ConnectionError:
                pass  # the reconnect will ask on its own

    def gone(self) -> tuple[float, float]:
        """(last heard, back at) of the last time the printer was gone, with
        back at 0 while it still is. Last heard is 0 when this session has not
        heard it before: the app started, or Reconnect was pressed. Measured
        from what was heard, not from when the loss was noticed, which is up to
        two keepalives later. A connected printer that stops reporting is not gone."""
        return self._absence if self.connected else (self._heard_at, 0.0)

    def summary(self) -> dict:
        with self._lock:
            status = json.loads(json.dumps(self.status))
            last = self.last_report
            ended = self.ended_at
        out = protocol.summarise(status, model=self.model, serial=self.serial)
        out["ended_at"] = ended
        stale = bool(last) and time.time() - last > STALE_AFTER_S
        out["online"] = self.connected and not stale
        out["last_report"] = last or None
        out["connection_error"] = self.last_error or (
            "Connected, but the printer has stopped reporting." if self.connected and stale else "")
        return out
