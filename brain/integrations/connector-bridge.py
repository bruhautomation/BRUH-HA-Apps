#!/usr/bin/env python3
"""brAIn's own MCP server for Claude and Claude Duet: the add-on half.

Claude's custom connectors speak MCP's Streamable HTTP from Anthropic's
side, so the door has to be on the address Home Assistant already has from
outside (Home Assistant Cloud or the house's own domain) and behind Home
Assistant's own sign-in. The integration serves that door
(`custom_components/brain/connector.py`, `/api/brain/mcp`): it checks the
person signed in is an administrator and that the **Claude connector**
switch is on, then hands the JSON-RPC message here.

This process holds one `ha_mcp_server.py` per MCP session: the same stdio
server, the same tools and the same floors (the protected list, the
tripwire, the deny list, the change ledger) the terminal and the chat reach
the house through, on the `connector` channel. Nothing is reimplemented, so
a tool has one implementation whichever face asks.

It listens on the hassio network for HA Core (`BRAIN_CONNECTOR_PORT`, 8097,
never published) and every route but liveness asks for the token in
`/config/.brain/connector_token`, a file only root and HA Core can read
(`scripts/brain_secret_file.py`). Opening a session asks Home Assistant for
the switch as well: the token is a key to every tool, and it must not open
the door on its own while the household has it shut.
"""
from __future__ import annotations

import json
import os
import queue
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SHARED_DIR = os.environ.get("BRAIN_SHARED_DIR", "/config/.brain")
PORT = int(os.environ.get("BRAIN_CONNECTOR_PORT", "8097"))
TOKEN_FILE = os.path.join(SHARED_DIR, "connector_token")
ENDPOINT_FILE = os.path.join(SHARED_DIR, "connector_endpoint.json")
MCP_SERVER = os.environ.get("BRAIN_MCP_SERVER",
                            "/opt/ha-mcp-server/ha_mcp_server.py")
BRAIN_ENV = "/data/.brain_env"
HA_BASE_URL = os.environ.get("HA_BASE_URL", "http://supervisor/core/api")
CONVERSATIONS_KEY_FILE = "/run/brain-conversations.key"
CHANNEL = "connector"

MAX_SESSIONS = 6          # Claude opens one per conversation; a few at once
IDLE_S = 30 * 60          # a session nobody has used for this long is ended
CALL_TIMEOUT_S = 280      # under the integration's own 300 s wait
MAX_BODY = 1024 * 1024

# What Claude may ask for at initialize. The stdio server answers the
# version Claude Code speaks; the messages after initialize are the same in
# every one of these, so the version the client asked for is the answer.
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
DEFAULT_PROTOCOL = "2025-03-26"

# What a connector run must not inherit: the voice markers would make the
# server voice's (exposed entities only), and a camera grant is a Resident
# investigation's, never a person's elsewhere.
DROPPED_ENV = ("BRAIN_ASSIST_ACCESS", "BRAIN_EXPOSED_ONLY", "BRAIN_CAMERA_GRANT",
               "BRAIN_CONVERSATIONS", "BRAIN_CONVERSATIONS_KEY")


# What Claude reads when the switch is off; the integration's own door says it
# in the same words (`custom_components/brain/connector.py` `OFF`).
OFF = ("brAIn's Claude connector is switched off. Switch it on in "
       "brAIn › Settings › Features › Claude connector.")
# The integration's switch by the path it names (`switch.py`'s attribute), so
# one somebody renamed is still found.
SWITCH_TEMPLATE = ("{% for s in states.switch if s.attributes.get('path') == "
                   "'/api/brain/mcp' %}{{ s.state }}{% endfor %}")


def log(message: str) -> None:
    print(f"[connector] {message}", file=sys.stderr, flush=True)


def _rpc_error(msg_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


class Session:
    """One MCP session: one stdio server, asked one message at a time.

    The stdio server is synchronous and answers in order, so a lock per
    session is all the ordering there is. A call that does not answer in
    time ends the session, because a server stuck inside a tool cannot
    answer the next one either; Claude starts a new session on the 404.
    """

    def __init__(self, sid: str, argv: list[str], env: dict, cwd: str | None):
        self.sid = sid
        self.lock = threading.Lock()
        self.last = time.time()
        self.lines: queue.Queue = queue.Queue()
        self.proc = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
            bufsize=1, env=env, cwd=cwd)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        try:
            for line in self.proc.stdout:
                self.lines.put(line)
        except (OSError, ValueError):
            pass
        self.lines.put(None)

    def alive(self) -> bool:
        return self.proc.poll() is None

    def send(self, message: dict, timeout: float) -> dict | None:
        """Write one message; a request waits for its answer, anything else
        (a notification, a reply to the server) returns None at once."""
        expects = "method" in message and "id" in message
        with self.lock:
            self.last = time.time()
            if not self.alive():
                raise ConnectionError("the session's server has stopped")
            self.proc.stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
            self.proc.stdin.flush()
            if not expects:
                return None
            deadline = time.time() + timeout
            while True:
                left = deadline - time.time()
                if left <= 0:
                    raise TimeoutError("the tool did not answer in time")
                try:
                    line = self.lines.get(timeout=left)
                except queue.Empty:
                    continue
                if line is None:
                    raise ConnectionError("the session's server has stopped")
                try:
                    answer = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(answer, dict) and answer.get("id") == message["id"] \
                        and ("result" in answer or "error" in answer):
                    self.last = time.time()
                    return answer

    def close(self) -> None:
        try:
            self.proc.terminate()
            self.proc.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            try:
                self.proc.kill()
            except OSError:
                pass


class Bridge:
    """MCP sessions keyed by `Mcp-Session-Id`, and the rules for a message."""

    def __init__(self, token: str, argv: list[str], env,
                 cwd: str | None = None, max_sessions: int = MAX_SESSIONS,
                 idle_s: float = IDLE_S, timeout: float = CALL_TIMEOUT_S,
                 switched_on=lambda: True):
        self.token = token
        self.argv = argv
        self.env = env
        self.cwd = cwd
        self.max_sessions = max_sessions
        self.idle_s = idle_s
        self.timeout = timeout
        self.switched_on = switched_on
        self.sessions: dict[str, Session] = {}
        self.lock = threading.Lock()

    # -- sessions ---------------------------------------------------------

    def reap(self) -> None:
        """End the sessions that are idle or whose server stopped."""
        now = time.time()
        with self.lock:
            gone = [s for s in self.sessions.values()
                    if not s.alive() or now - s.last > self.idle_s]
            for s in gone:
                self.sessions.pop(s.sid, None)
        for s in gone:
            s.close()

    def _open(self) -> Session:
        self.reap()
        evicted = None
        with self.lock:
            if len(self.sessions) >= self.max_sessions:
                evicted = min(self.sessions.values(), key=lambda s: s.last)
                self.sessions.pop(evicted.sid, None)
        if evicted is not None:
            evicted.close()
        # Built per session: the conversations key is the panel's, written
        # after this process may already have started.
        env = self.env() if callable(self.env) else self.env
        session = Session(uuid.uuid4().hex, self.argv, env, self.cwd)
        with self.lock:
            self.sessions[session.sid] = session
        return session

    def end(self, sid: str) -> bool:
        with self.lock:
            session = self.sessions.pop(sid, None)
        if session is None:
            return False
        session.close()
        return True

    def close_all(self) -> int:
        with self.lock:
            gone = list(self.sessions.values())
            self.sessions.clear()
        for s in gone:
            s.close()
        return len(gone)

    # -- one request --------------------------------------------------------

    def token_ok(self, supplied: str) -> bool:
        return bool(self.token) and secrets.compare_digest(
            (supplied or "").encode(), self.token.encode())

    def handle(self, method: str, headers: dict, body: bytes):
        """(status, extra headers, JSON payload or None) for one HTTP request.

        ``headers`` are lower-cased names. Never raises.
        """
        if not self.token_ok(headers.get("x-bruh-token", "")):
            return 401, {}, {"error": "bad token"}
        sid = headers.get("mcp-session-id", "")
        if method == "DELETE":
            return (204, {}, None) if self.end(sid) else (404, {}, None)
        if method != "POST":
            return 405, {"Allow": "POST, DELETE"}, None
        try:
            message = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return 400, {}, _rpc_error(None, -32700, "Parse error")
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            # Batches left the protocol in 2025-06-18; one message a POST.
            return 400, {}, _rpc_error(None, -32600, "Send one JSON-RPC message")
        msg_id = message.get("id")
        if message.get("method") == "initialize":
            return self._initialize(message)
        with self.lock:
            session = self.sessions.get(sid)
        if session is None or not session.alive():
            if session is not None:
                self.end(sid)
            # 404 is the protocol's word for "start a new session".
            return 404, {}, _rpc_error(msg_id, -32001, "Session not found")
        try:
            answer = session.send(message, self.timeout)
        except (TimeoutError, ConnectionError, OSError) as exc:
            self.end(sid)
            return 200, {}, _rpc_error(msg_id, -32603, f"brAIn: {exc}")
        if answer is None:
            return 202, {}, None
        return 200, {}, answer

    def _initialize(self, message: dict):
        if not self.switched_on():
            return 503, {}, _rpc_error(message.get("id"), -32000, OFF)
        try:
            session = self._open()
        except OSError as exc:
            log(f"could not start a session: {exc}")
            return 503, {}, _rpc_error(message.get("id"), -32603,
                                      "brAIn could not start its MCP server")
        try:
            answer = session.send(message, 30)
        except (TimeoutError, ConnectionError, OSError) as exc:
            self.end(session.sid)
            return 503, {}, _rpc_error(message.get("id"), -32603, f"brAIn: {exc}")
        result = answer.get("result") if isinstance(answer, dict) else None
        if isinstance(result, dict):
            asked = ((message.get("params") or {}).get("protocolVersion")
                     if isinstance(message.get("params"), dict) else None)
            result["protocolVersion"] = asked if asked in PROTOCOL_VERSIONS \
                else DEFAULT_PROTOCOL
            result["serverInfo"] = {"name": "brAIn", "version": _version()}
        return 200, {"Mcp-Session-Id": session.sid}, answer


def _version() -> str:
    return os.environ.get("BRAIN_VERSION", "") or "1.0.0"


def switched_on() -> bool:
    """Whether the Claude connector switch reads `on` in Home Assistant.
    Anything else is off, an answer that cannot be read included."""
    request = urllib.request.Request(
        f"{HA_BASE_URL}/template", method="POST",
        data=json.dumps({"template": SWITCH_TEMPLATE}).encode(),
        headers={"Authorization": f"Bearer {os.environ.get('SUPERVISOR_TOKEN', '')}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            return answer.read().decode().strip() == "on"
    except Exception as exc:  # noqa: BLE001 — could not look is not a yes
        log(f"could not read the Claude connector switch: {exc}")
        return False


# ---------------------------------------------------------------------------
# How a session's server is started
# ---------------------------------------------------------------------------


def child_env() -> dict:
    """The connector run's environment: the add-on's, on its own channel,
    with the conversations grant a person's face gets (the door is an
    administrator's sign-in, the bar `llm_api` holds conversations to)."""
    env = {k: v for k, v in os.environ.items() if k not in DROPPED_ENV}
    env["BRAIN_CHANNEL"] = CHANNEL
    try:
        with open(CONVERSATIONS_KEY_FILE, encoding="utf-8") as fh:
            key = fh.read().strip()
    except OSError:
        key = ""
    if key:
        env["BRAIN_CONVERSATIONS"] = "1"
        env["BRAIN_CONVERSATIONS_KEY"] = key
    return env


def child_argv() -> list[str]:
    """The stdio server, as the `claude` user the way Claude Code runs it,
    with /data/.brain_env sourced first (root-only, so before dropping)."""
    if os.geteuid() != 0:
        return [sys.executable, MCP_SERVER]
    script = (f'[ -r {BRAIN_ENV} ] && . {BRAIN_ENV}; '
              f'export BRAIN_CHANNEL={CHANNEL}; '
              'exec su-exec claude python3 "$0"')
    return ["/bin/sh", "-c", script, MCP_SERVER]


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


class Handler(BaseHTTPRequestHandler):
    bridge: Bridge = None  # set by serve()

    def log_message(self, fmt, *args):  # noqa: N802 — quiet, like the pool
        pass

    def _send(self, status: int, extra: dict, payload) -> None:
        body = b"" if payload is None else json.dumps(payload).encode()
        self.send_response(status)
        for key, value in extra.items():
            self.send_header(key, value)
        if payload is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _headers(self) -> dict:
        return {k.lower(): v for k, v in self.headers.items()}

    def _body(self) -> bytes | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if length < 0 or length > MAX_BODY:
            return None
        return self.rfile.read(length)

    def do_GET(self):  # noqa: N802
        if self.path == "/health":
            status = {"status": "ok"}
            if self.bridge.token_ok(self.headers.get("X-BRUH-Token", "")):
                status["sessions"] = len(self.bridge.sessions)
            self._send(200, {}, status)
            return
        if self.path == "/mcp":
            # No stream from the server's side: the protocol's answer is 405.
            self._send(405, {"Allow": "POST, DELETE"}, None)
            return
        self._send(404, {}, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        if self.path == "/close":
            if not self.bridge.token_ok(self.headers.get("X-BRUH-Token", "")):
                self._send(401, {}, {"error": "bad token"})
                return
            closed = self.bridge.close_all()
            if closed:
                log(f"switched off: ended {closed} session(s)")
            self._send(200, {}, {"closed": closed})
            return
        if self.path != "/mcp":
            self._send(404, {}, {"error": "not found"})
            return
        body = self._body()
        if body is None:
            self._send(413, {}, {"error": "request too large"})
            return
        self._send(*self.bridge.handle("POST", self._headers(), body))

    def do_DELETE(self):  # noqa: N802
        if self.path != "/mcp":
            self._send(404, {}, {"error": "not found"})
            return
        self._send(*self.bridge.handle("DELETE", self._headers(), b""))


def load_or_create_token() -> str:
    """The token HA Core reads, in a file only root may open."""
    scripts = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "..", "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import brain_secret_file  # noqa: PLC0415 — on sys.path as of now
    return brain_secret_file.load_or_create(TOKEN_FILE, 32)


def publish_endpoint(port: int) -> None:
    data = {"host": os.environ.get("HOSTNAME") or socket.gethostname(),
            "port": port, "protocol_version": 1, "ts": time.time()}
    tmp = f"{ENDPOINT_FILE}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, ENDPOINT_FILE)


def serve() -> None:
    bridge = Bridge(load_or_create_token(), child_argv(), child_env,
                    cwd="/config" if os.path.isdir("/config") else None,
                    switched_on=switched_on)
    Handler.bridge = bridge
    server = ThreadingHTTPServer(
        (os.environ.get("BRAIN_CONNECTOR_BIND", "0.0.0.0"), PORT), Handler)
    server.daemon_threads = True
    publish_endpoint(PORT)
    log(f"listening on :{PORT} for the Claude connector "
        "(the switch in Home Assistant decides whether anything gets through)")

    def _reaper() -> None:
        while True:
            time.sleep(60)
            bridge.reap()

    threading.Thread(target=_reaper, daemon=True).start()
    try:
        server.serve_forever()
    finally:
        bridge.close_all()


if __name__ == "__main__":
    serve()
