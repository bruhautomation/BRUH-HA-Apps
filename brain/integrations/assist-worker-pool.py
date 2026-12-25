#!/usr/bin/env python3
"""Persistent Claude worker pool for the Assist integration (fast mode).

Replaces the spawn-per-request model of assist-listener.sh: instead of
booting the Claude Code CLI + MCP server for every voice command, the pool
keeps long-lived `claude -p --input-format stream-json --output-format
stream-json` processes alive:

  - one live worker per active conversation (follow-up turns reuse the
    process: no CLI boot, no MCP handshake, session context in memory)
  - one pre-warmed spare so even NEW conversations skip the cold start
    (the spare is spawned with the most recently seen agent profile)

File IPC is identical to assist-listener.sh — same requests/ and
responses/ directories, same atomic claim-by-rename, same response JSON —
so the HA integration needs no changes and the classic listener remains a
drop-in fallback (assist_fast_mode: false).

Resilience: any worker error/timeout falls back to a one-shot
`claude -p` invocation (exactly what the classic listener does), so the
worst case equals current behavior. Claude session ids are persisted to
sessions/<conversation_id> so context survives pool restarts via --resume.

A request that outlasts what a person waits for is answered "I'll tell you
when it's done" and goes on in the background (`Pool.answer`): the same
turn, never a second one, and its answer reaches the person through the
panel (`scripts/brain_voice_later.py`).

Stdlib only, by design (matches ha_mcp_server.py).
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import secrets
import select
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from queue import Empty, Queue

# ---------------------------------------------------------------------------
# Configuration (env-overridable; tests point these at temp dirs/stubs)
# ---------------------------------------------------------------------------

SHARED_DIR = os.environ.get("BRAIN_SHARED_DIR", "/config/.brain")
REQUESTS_DIR = os.path.join(SHARED_DIR, "requests")
RESPONSES_DIR = os.path.join(SHARED_DIR, "responses")
SESSIONS_DIR = os.path.join(SHARED_DIR, "sessions")
CACHE_DIR = os.path.join(SHARED_DIR, "cache")
LOG_DIR = os.path.join(SHARED_DIR, "logs")
AREA_MAP_FILE = os.path.join(CACHE_DIR, "area_map.txt")
# The one above holds what is exposed to Assist; an agent set to the whole
# house needs every entity.
AREA_MAP_FULL_FILE = os.path.join(CACHE_DIR, "area_map_full.txt")

WORK_DIR = os.environ.get("BRAIN_ASSIST_WORKDIR", "/config")

# Every worker drives Claude Code from /config, so its transcripts land in
# the same store the Chats rail reads. Claiming the session id is what
# stops a house that uses voice from finding its own chats buried under a
# column of "turn off the kitchen lights". The ledger's shape is defined by
# panel/run_sources.py — written by hand here rather than imported, because
# the pool is a standalone daemon and must not need the panel to start.
RUN_SOURCES = os.environ.get("BRAIN_RUN_SOURCES", "/data/run-sources.jsonl")


def claim_session(session_id: str, source: str = "voice",
                  asked_by: str = "") -> None:
    """Record a session as a face's, and who is asking in it when that is
    known (`brain_voice_context.ASKED_BY`). Bookkeeping: never fails a turn."""
    claim = {"id": session_id, "source": source, "ts": int(time.time())}
    if asked_by:
        claim["asked_by"] = asked_by
    try:
        os.makedirs(os.path.dirname(RUN_SOURCES), exist_ok=True)
        with open(RUN_SOURCES, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(claim, separators=(",", ":")) + "\n")
    except OSError:
        # Bookkeeping for the Chats rail. A voice turn must never fail because
        # the ledger could not be appended to.
        pass


def mint_claimed_session(source: str, asked_by: str = "") -> tuple[str, list[str]]:
    """A fresh session id, claimed BEFORE the run it labels.

    For the pool's two one-shot spawns (the worker-error fallback and the
    reflection pass), which used to run without ``--session-id`` at all —
    every one of them landed in the Chats rail as an unclaimed transcript,
    which is what "yours" means, so a person's own chats sat under a column
    of "(Local time: …" voice turns and "From this smart-home voice
    conversation, extract …" reflection prompts. Claimed before rather than
    after, because a run that times out still leaves a transcript and it
    should still be labelled as the run it was. Callers keep the plain cmd
    too: a CLI from before ``--session-id`` refuses the flag by name, and
    the retry without it is how the label stays optional while the run is
    not (same contract as brain-run-source.sh and engine._run_cli).
    """
    session_id = str(uuid.uuid4())
    claim_session(session_id, source, asked_by)
    return session_id, ["--session-id", session_id]

# The runaway guard on a one-shot voice turn — not a budget, and not an
# add-on option: the timeout is what bounds a voice answer, and a cap tight
# enough to matter truncated real commands. BRAIN_ASSIST_MAX_TURNS is an
# override for somebody who sets it by hand. The persistent worker's cap is
# derived from it below (it spans the process, not one request).
MAX_TURNS = os.environ.get("BRAIN_ASSIST_MAX_TURNS", "40")
DEFAULT_TIMEOUT = int(os.environ.get("BRAIN_ASSIST_TIMEOUT", "105"))
TIMEOUT_MARGIN = 15
LIMIT_FLOOR = int(os.environ.get("BRAIN_ASSIST_LIMIT_FLOOR", "30"))

# When a request that can be answered later stops keeping the person
# waiting: sooner at a satellite, which is silent until it speaks and speaks
# again when the work is done; later in a dialog, where they see the answer
# arrive and would otherwise get it on the phone. Never in the middle of a
# sentence: the turn has to have said nothing for ACK_QUIET_S.
# `assist-listener.sh` holds the first two for the classic path.
ACK_AFTER_S = float(os.environ.get("BRAIN_ASSIST_ACK_AFTER", "20"))
ACK_AFTER_DIALOG_S = float(os.environ.get("BRAIN_ASSIST_ACK_AFTER_DIALOG", "45"))
ACK_QUIET_S = 3.0
# How long before the integration gives up a person is answered at the latest,
# and how much longer than its timeout option it listens over HTTP
# (`bridge._http_conversation`).
ANSWER_MARGIN = 3
HTTP_GRACE = 10

POLL_INTERVAL = float(os.environ.get("BRAIN_ASSIST_POLL", "0.15"))
MAX_WORKERS = int(os.environ.get("BRAIN_ASSIST_POOL_SIZE", "3"))
WORKER_IDLE_REAP = int(os.environ.get("BRAIN_ASSIST_IDLE_REAP", "300"))
WORKER_MAX_AGE = int(os.environ.get("BRAIN_ASSIST_MAX_AGE", "1800"))
SPARE_RECYCLE = int(os.environ.get("BRAIN_ASSIST_SPARE_RECYCLE", "600"))

AREA_MAP_TTL = 300
# How soon an old map is asked for again: the housekeeping looks at it twice
# a minute, and one that cannot be read stays old.
AREA_MAP_RETRY = 60
AREA_MAP_MAX_BYTES = 16000
# How long the exposed map goes on being used after it was last filtered,
# while Home Assistant's exposure settings cannot be read: a restart of Home
# Assistant or a slow minute, not a day. `assist-listener.sh` holds the same.
EXPOSED_MAP_KEEP = 1800

# Learned household memory (see brain memory / the memory consolidator). The
# voice distillate is spliced into the system prompt, and finished
# conversations can be reflected into new candidate facts.
MEMORY_DIR = os.environ.get("BRAIN_MEMORY_DIR", "/config/.brain/memory")
MEMORY_FILE = os.path.join(MEMORY_DIR, "memory.md")
VOICE_FILE = os.path.join(MEMORY_DIR, "voice.md")
MEMORY_MAX_BYTES = 2048
MEMORY_TTL = 300
MEMORY_INJECTION = os.environ.get("BRAIN_MEMORY_INJECTION", "true").lower() != "false"

# HA's configured timezone (written by run.sh at startup; refreshed here as
# a fallback). Voice answers must use local time, never the container UTC.
TIMEZONE_FILE = os.path.join(CACHE_DIR, "ha_timezone")

# Internal HTTP API (health + streaming conversations). Reachable by HA Core
# over the hassio network; conversation requests require the shared token.
# 8099 belongs to the ingress panel in the merged add-on; the worker pool's
# internal API moved to 8098: the port the integration calls (its
# `const.API_PORT`), at the host the Supervisor gives for this add-on.
API_PORT = int(os.environ.get("BRAIN_API_PORT", "8098"))
API_TOKEN_FILE = os.path.join(SHARED_DIR, "api_token")
API_ENDPOINT_FILE = os.path.join(SHARED_DIR, "api_endpoint.json")
POOL_STATUS_FILE = os.path.join(CACHE_DIR, "pool_status.json")

# Voice tool scoping. There is no add-on-wide switch any more: what a
# voice agent may reach is chosen on the agent itself (Settings → Devices &
# services → brAIn → the agent → Configure), and `resolve_access` below is
# the only thing that decides. These two are the answer for a request that
# names no level — an agent made before 2.9, or a caller that is not an
# agent at all — and they are the narrowest there is, because a request
# that did not say must never be read as permission. `assist_tool_access`
# and `assist_exposure` were the add-on-wide versions until 2.10.
TOOL_ACCESS = "mcp_only"
ASSIST_SETTINGS_FILE = os.path.join(SHARED_DIR, "assist_settings.json")

# What voice may see: what Home Assistant exposes to Assist under Settings
# → Voice assistants, applied to the area map here and to every read and
# act in the MCP server through `BRAIN_EXPOSED_ONLY`. An agent set to
# "Whole house" or "Full admin" reads the unfiltered copy. The rule is one
# module, `scripts/brain_exposed.py`, read by the map filter and the gate
# alike.
EXPOSED_CACHE_FILE = os.path.join(CACHE_DIR, "exposed_entities.json")

# What one AGENT may reach — the integration's per-agent `access` field
# (`custom_components/brain/const.ACCESS_LEVELS`), carried on each request.
# Two switches, the same two the add-on options set for every agent at
# once: whether the Bash/file/web deny-list applies (`mcp_only`) and
# whether only what Home Assistant exposes to Assist is visible
# (`exposed_only`). `addon` — and a request that names nothing, which is
# every agent made before 2.9 — is `voice`: the add-on-wide options it used
# to follow are gone, and the narrowest level is the only honest reading
# of an agent that never chose. A word this does not know is `voice` too,
# because a typo must never widen what a speaker can do.
# `protected_entities` is not here on purpose: it is enforced in the MCP
# server for every channel, and no access level lifts it.
ACCESS_LEVELS = {
    "voice": {"mcp_only": True, "exposed_only": True},
    "house": {"mcp_only": True, "exposed_only": False},
    "admin": {"mcp_only": False, "exposed_only": False},
}


def _map_for(access: dict) -> bool | None:
    """Which cached map an agent reads: the exposed one unless it chose more."""
    return access["exposed_only"]


def resolve_access(value) -> dict:
    """The two switches for this request's agent, and the level's name."""
    level = str(value or "").strip().lower()
    if level not in ACCESS_LEVELS:
        level = "voice"
    return {"level": level, **ACCESS_LEVELS[level]}

# The model plan (panel/model_plan.py) reaches the shell half through
# /data/.brain_env, which run.sh writes at boot. The pool is started by
# run.sh directly and never sources that file, so a plan value is read off
# the environment first and the file second — the extractor's arrangement
# (`brain-memory-extract.py`), for the same reason.
BRAIN_ENV_FILE = os.environ.get("BRAIN_ENV_FILE", "/data/.brain_env")


def plan_value(name: str) -> str:
    """One `BRAIN_*` export, from the environment or /data/.brain_env."""
    value = os.environ.get(name)
    if value is not None:
        return value.strip()
    try:
        with open(BRAIN_ENV_FILE, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith("export "):
                    line = line[7:]
                if line.startswith(name + "="):
                    return line.split("=", 1)[1].strip().strip("\"'")
    except OSError:
        # No file is no plan: the request's own model, or the CLI's.
        pass
    return ""


def voice_model(model: str | None) -> tuple[str, bool]:
    """`(model, planned)` for a request: an agent set to Default takes the
    plan's voice tier, exactly as the classic listener has always done.

    The fast pool used to pass no `--model` at all for one, so "Default"
    meant the CLI's own account default here and Sonnet there — two models
    for one job depending on `assist_fast_mode`. `planned` says the model
    came from the plan, which is when the plan's effort applies too
    (`engine._run_cli`'s rule: an explicit model carries no planned effort).
    """
    model = str(model or "").strip()
    if model and model != "default":
        return model, False
    planned = plan_value("BRAIN_MODEL_VOICE")
    return (planned, True) if planned else ("default", False)


# Two flags a CLI a version behind may not know. Each is optional and the
# voice turn is not, so whether the installed CLI takes them is asked ONCE,
# off its own `--help`, and a flag it does not list is simply not sent — a
# worker spawned with an unknown flag dies before it says anything, and a
# voice turn is not the place to find that out by retrying.
#   --effort                      the plan's depth for the voice job
#   --system-prompt-snapshot off  a RESUMED voice session otherwise keeps
#                                 the system prompt of its first turn —
#                                 yesterday's area map, a profile the agent
#                                 has since changed, a capability sentence
#                                 for a level it no longer has
_CLI_FLAGS: dict = {"probed": False, "text": ""}
_cli_flags_lock = threading.Lock()


def cli_supports(flag: str) -> bool:
    """Whether the installed CLI lists `flag` in its help. Never raises."""
    with _cli_flags_lock:
        if not _CLI_FLAGS["probed"]:
            text = ""
            try:
                proc = subprocess.run(
                    resolve_claude_cmd() + ["--help"], capture_output=True,
                    text=True, timeout=20, stdin=subprocess.DEVNULL,
                    cwd=WORK_DIR)
                text = (proc.stdout or "") + (proc.stderr or "")
            except (OSError, subprocess.TimeoutExpired):
                text = ""
            _CLI_FLAGS["text"] = text
            _CLI_FLAGS["probed"] = True
        return flag in _CLI_FLAGS["text"]


def voice_flags(planned: bool, resume: bool) -> list[str]:
    """The optional flags for one voice spawn, as far as this CLI takes them."""
    out: list[str] = []
    effort = plan_value("BRAIN_EFFORT_VOICE") if planned else ""
    if effort and cli_supports("--effort"):
        out += ["--effort", effort]
    if resume and cli_supports("--system-prompt-snapshot"):
        out += ["--system-prompt-snapshot", "off"]
    return out


def voice_env(denied_csv: str, access: dict) -> dict:
    """The environment every voice spawn hands its MCP server.

    `BRAIN_CHANNEL=voice` says which door the run came through — the
    server's per-channel rules key on it, and a voice turn reached by
    nothing that says so would be read as some other channel's."""
    env = dict(os.environ)
    env["BRAIN_DENIED_SERVICES"] = denied_csv
    env["BRAIN_EXPOSED_ONLY"] = "1" if access["exposed_only"] else "0"
    env["BRAIN_ASSIST_ACCESS"] = access["level"]
    env["BRAIN_CHANNEL"] = "voice"
    env.pop("BRAIN_CONVERSATIONS", None)   # never voice's (search_conversations)
    env.pop("BRAIN_CONVERSATIONS_KEY", None)
    return env


def _voice_context_module():
    """`scripts/brain_voice_context.py`, the one place a request's context
    becomes words — `_exposure_module`'s arrangement."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "scripts")
    if path not in sys.path:
        sys.path.insert(0, path)
    import brain_voice_context  # noqa: PLC0415
    return brain_voice_context


def context_preamble(context) -> str:
    """The request's context as the block in front of the person's words."""
    if not context:
        return ""
    try:
        return _voice_context_module().preamble(context)
    except Exception as exc:  # noqa: BLE001 — a turn without context still answers
        debug_log([f"[{{ts}}] CONTEXT could not be composed: {exc}"])
        return ""


_house_tools = None


def tools_switched_off() -> bool:
    """Whether brAIn's Home Assistant tools are switched off for /config
    (`panel/house_tools.py`, the panel's own reading of it). A panel file
    that is not there cannot say, which is not "off"."""
    global _house_tools
    try:
        if _house_tools is None:
            spec = importlib.util.spec_from_file_location(
                "brain_house_tools", os.path.join(
                    os.path.dirname(os.path.abspath(__file__)),
                    "..", "panel", "house_tools.py"))
            _house_tools = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(_house_tools)
        return _house_tools.switched_off()
    except Exception as exc:  # noqa: BLE001 — never costs a turn
        log(f"could not read whether the house tools are on: {exc}")
        return False


def _journal_module():
    """`scripts/brain_run_journal.py`: a run made here, into the panel's
    journal, with the usage nudge a panel run gets from its listener."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "scripts")
    if path not in sys.path:
        sys.path.insert(0, path)
    import brain_run_journal  # noqa: PLC0415
    return brain_run_journal


def _later_module():
    """`scripts/brain_voice_later.py`: what a conversation's next turn is
    told, and how an answer given later is delivered."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "scripts")
    if path not in sys.path:
        sys.path.insert(0, path)
    import brain_voice_later  # noqa: PLC0415
    return brain_voice_later


def _steps_module():
    """`scripts/brain_voice_steps.py`: what a turn did, off its events."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "scripts")
    if path not in sys.path:
        sys.path.insert(0, path)
    import brain_voice_steps  # noqa: PLC0415
    return brain_voice_steps


# Which journal outcome (`journal.OUTCOMES`) a voice failure is. A turn
# nobody was waiting for any more was ended on purpose, and the account's
# usage limit is a pause.
CANCELLED = "cancelled"
LIMIT = "limit"
JOURNAL_OUTCOME = {"timeout": "timeout", "auth": "auth",
                   CANCELLED: "stopped", LIMIT: "rate_limited"}


def ended_reply(refused: str, kind: str = "", status: int | None = None,
                so_far: str = "") -> tuple[str, str]:
    """`(error, sentence)` for a turn the CLI ended as an error
    (`brain_run_journal.ended_reply`). Never raises: a turn that reached a
    tool would be run a second time by the fallback."""
    try:
        return _journal_module().ended_reply(refused, kind, status, so_far)
    except Exception:  # noqa: BLE001 — said without its reason, then
        return "error", lost(so_far)


def journal_turn(error: str, duration: float, envelope: dict | None,
                 model: str, run_id: str = "", mode: str = "",
                 ended: str = "", refused: str = "") -> None:
    """One journal row for a voice turn, off the request thread. Never raises.

    Voice is the highest-traffic Claude path in a house and it recorded
    nothing: no row, so nothing counted it and nothing reported a failed
    one, and no nudge, so its spend reached the usage figure only on the
    tracker's half-hour heartbeat.

    `ended` is why the stream worker stopped without answering
    (`Worker.end_reason`): `extra.ended`, which the fault report's detail
    carries beside `partial`. A limit's row carries the CLI's words, which
    say when it reopens (`server._journal_rate_listener` pauses to that)."""
    def _do() -> None:
        try:
            outcome = "ok" if not error else JOURNAL_OUTCOME.get(error, "error")
            extra = {key: value for key, value in
                     (("mode", mode), ("ended", ended)) if value}
            _journal_module().record_run(
                "voice", outcome, duration_s=duration, envelope=envelope,
                model="" if model == "default" else model,
                error=refused if error == LIMIT else error,
                run_id=run_id, extra=extra or None)
        except Exception:  # noqa: BLE001 — accounting must not fail a turn
            pass
    threading.Thread(target=_do, daemon=True).start()


# --include-partial-messages gives token-level deltas for streaming TTS.
# Disabled automatically if the installed CLI predates the flag.
#
# **A flag turned off for the life of the process is a diagnosis nothing can
# correct.** The only evidence there is that the CLI predates the flag is a
# worker dying within a few seconds of being spawned with it — and a worker
# dies within a few seconds for half a dozen other reasons: the image is
# updating underneath us, the box is out of memory, the credential file is
# being rewritten, `/config` is momentarily unreadable. Reading any one of
# those as "this CLI does not know the flag" cost every voice answer its
# token streaming until somebody restarted the add-on, and nothing on any
# screen said so.
#
# An installed CLI that predates the flag fails EVERY time, so two in a row
# is all the evidence a real one needs; and because even that can be wrong,
# the answer has a clock on it — after the cooldown the next spawn carries
# the flag again and a CLI that still cannot take it simply earns its two
# deaths back. A worker that answers with the flag on clears the count,
# because the deaths this counts are consecutive ones.
PARTIAL_MESSAGES_OK = True
PARTIAL_DISABLE_AFTER = int(os.environ.get("BRAIN_PARTIAL_DISABLE_AFTER", "2"))
# How young a worker has to be for its death to count as dying AT SPAWN —
# the shape a CLI that rejects --include-partial-messages makes. A worker
# that answered for a while and then died says nothing about the flag.
EARLY_DEATH_S = float(os.environ.get("BRAIN_EARLY_DEATH_S", "5"))
# How long `Worker.died()` waits for the exit status once stdout has closed.
# The CLI closes its pipes on the way out, so the status is milliseconds
# behind EOF; the bound only matters for a process that closed stdout and
# then hung, which is reported as alive and reaped by the idle sweep.
DEATH_SETTLE_S = float(os.environ.get("BRAIN_DEATH_SETTLE_S", "2"))
PARTIAL_RETRY_AFTER_S = float(os.environ.get("BRAIN_PARTIAL_RETRY_AFTER_S",
                                             str(15 * 60)))
# Consecutive early deaths of workers spawned WITH the flag, and the instant
# the current disable lapses. Module state rather than pool state because
# `Worker.__init__` builds the argv and does not have the pool.
# One dict rather than two globals rebound under `global`: CHECKS_STATE's
# idiom, because a static reader takes a rebind it cannot see read as an
# unused variable, and two idioms for one kind of state is the drift.
_PARTIAL = {"deaths": 0, "disabled_until": 0.0}
_partial_lock = threading.Lock()


def partial_messages_ok() -> bool:
    """Whether the next worker should be spawned with the flag."""
    if not PARTIAL_MESSAGES_OK:
        return False              # switched off by hand, no clock on it
    with _partial_lock:
        return time.time() >= _PARTIAL["disabled_until"]


def note_partial_early_death() -> bool:
    """A worker spawned with the flag died at once. Returns: now disabled?"""
    with _partial_lock:
        _PARTIAL["deaths"] += 1
        if _PARTIAL["deaths"] < PARTIAL_DISABLE_AFTER:
            log(f"worker died at spawn ({_PARTIAL['deaths']} of "
                f"{PARTIAL_DISABLE_AFTER}) — keeping "
                "--include-partial-messages for now")
            return False
        _PARTIAL["deaths"] = 0
        _PARTIAL["disabled_until"] = time.time() + PARTIAL_RETRY_AFTER_S
        log(f"{PARTIAL_DISABLE_AFTER} workers died at spawn — dropping "
            f"--include-partial-messages for {int(PARTIAL_RETRY_AFTER_S)}s")
        return True


def note_partial_ok() -> None:
    """A worker spawned with the flag answered: the run of deaths is over."""
    with _partial_lock:
        _PARTIAL["deaths"] = 0


# Last-used agent profile (custom prompt + model), persisted so the spare
# can be pre-warmed right at startup instead of after the first request.
LAST_PROFILE_FILE = os.path.join(CACHE_DIR, "last_profile.json")

# After the sentence of a usage limit or a sign-in that stopped a turn partway.
BEGUN = ("It had already begun on this, so check what was done before "
         "asking again.")

EMPTY_MESSAGE = ("Sorry, Claude didn't produce a response. Check the "
                 "brAIn add-on's log for details.")

SUPERVISOR_TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
TEMPLATE_API = os.environ.get(
    "BRAIN_TEMPLATE_API", "http://supervisor/core/api/template"
)
HA_CONFIG_API = os.environ.get(
    "BRAIN_HA_CONFIG_API", "http://supervisor/core/api/config"
)

# Mirrors the area-map template in assist-listener.sh — pure core Jinja so
# it renders on any HA version. Weather/People come FIRST so an oversized,
# truncated map can only ever drop areas, never these sections. Keep the
# two copies in sync.
AREA_MAP_TEMPLATE = """\
{%- set domains = ['light','switch','climate','media_player','cover','fan','lock','vacuum','scene','script','alarm_control_panel','input_boolean'] -%}
{%- set weather = states.weather | map(attribute='entity_id') | list -%}
{%- if weather %}Weather: {{ weather | join(', ') }}
{% endif -%}
{%- set people = states.person | map(attribute='entity_id') | list -%}
{%- if people %}People: {{ people | join(', ') }}
{% endif -%}
{%- for a in areas() -%}
{%- set ns = namespace(ents=[]) -%}
{%- for e in area_entities(a) -%}
{%- if '.' in e and e.split('.')[0] in domains -%}{%- set ns.ents = ns.ents + [e] -%}{%- endif -%}
{%- endfor -%}
{%- if ns.ents %}{{ area_name(a) }}: {{ ns.ents | join(', ') }}
{% endif -%}
{%- endfor -%}
"""

# The voice system prompt's text lives in `scripts/brain_voice_context.py`
# (`system_prompt`), which the classic listener runs too, so the two voice
# paths cannot describe the same agent differently.

# The house's MCP config. Workers are started with no setting sources (see
# `isolation_args`), so the Home Assistant server is named explicitly.
MCP_CONFIG_FILE = os.environ.get("BRAIN_MCP_CONFIG", os.path.join(WORK_DIR, ".mcp.json"))


def log(msg: str) -> None:
    print(f"[assist-pool] {msg}", flush=True)


# How much of a worker's stderr is kept to say why it died: the last few
# lines, each clipped, and the tail said in at most STDERR_TAIL_CHARS — it
# goes into a journal row (`extra` values are clipped at 120) and a log line.
STDERR_TAIL_LINES = 4
STDERR_TAIL_CHARS = 80
# The panel journal's `scrub` shape, for when the panel cannot be imported:
# a stderr tail reaches the add-on log and a filed report, and a credential
# in either is the one thing neither may carry.
_STDERR_SECRET_RE = re.compile(
    r"(sk-ant-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]{8,}"
    r"|eyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})")


def redact_tail(text: str) -> str:
    """A stderr tail with anything credential-shaped replaced."""
    return _STDERR_SECRET_RE.sub("[redacted]", str(text or ""))


def _own_log(path: str) -> None:
    """Hand a new day's log to the claude user, who reads it back from a
    session. The pool runs as root, and a root-owned 0600 transcript is one
    the session cannot open (#642); root can still append to it."""
    if os.geteuid() != 0:
        return
    try:
        import pwd  # noqa: PLC0415 — POSIX only, and only needed as root
        user = pwd.getpwnam("claude")
        os.chown(path, user.pw_uid, user.pw_gid)
    except (KeyError, OSError):
        # No claude user (a dev box), or a filesystem that refuses: the log
        # is still written, and still owner-only.
        pass


def debug_log(lines: list[str]) -> None:
    """Append to the same daily debug log the classic listener uses.

    These logs contain full voice/request transcripts, so they are created
    0600 — under /config they otherwise ride along into every HA full
    backup readable by anything that can open the archive."""
    path = os.path.join(LOG_DIR, f"assist-{time.strftime('%Y%m%d')}.log")
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        new = not os.path.exists(path)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        if new:
            _own_log(path)
        with os.fdopen(fd, "a") as fh:
            for line in lines:
                fh.write(line.replace("{ts}", stamp) + "\n")
    except OSError:
        # The transcript is a convenience; a turn that cannot be logged still
        # has to be answered.
        pass


def resolve_claude_cmd() -> list[str]:
    """Resolve how to invoke claude, matching the listeners' logic."""
    override = os.environ.get("BRAIN_CLAUDE_BIN", "")
    if override:
        return shlex.split(override)
    if os.access("/usr/local/bin/claude-run", os.X_OK):
        return ["/usr/local/bin/claude-run"]
    if os.geteuid() == 0:
        return ["su-exec", "claude", "/root/.local/bin/claude"]
    return ["claude"]


def scoping_args(mcp_only: bool | None = None) -> list:
    """Per-channel tool scoping: in mcp_only mode workers load a deny-list
    settings file (written by run.sh) that blocks Bash/file/web tools while
    the project allowlist keeps every MCP tool available. `mcp_only` is
    the agent's own answer (`resolve_access`); None is the narrowest."""
    if mcp_only is None:
        mcp_only = TOOL_ACCESS == "mcp_only"
    if mcp_only and os.path.isfile(ASSIST_SETTINGS_FILE):
        return ["--settings", ASSIST_SETTINGS_FILE]
    return []


def isolation_args() -> list:
    """Keep a voice worker out of the terminal's context.

    A worker starts in /config, and a `-p` run there reads the project's
    CLAUDE.md even with `--system-prompt` — measured: a canary in it was
    read back. That file is the terminal's 25–40 KB guide (the Power Tools
    catalog, dashboard rules, a 16 KB memory excerpt, "confirm before
    disabling"), so every cold voice worker paid 7–10k tokens of somebody
    else's instructions and was told the opposite of its own. No setting
    sources drops it; the Home Assistant server is then named with
    `--mcp-config`, and the voice settings file still arrives through
    `--settings` (`scoping_args`) or claude-run's headless settings. A CLI
    that does not list the flag, or a house with no MCP config yet, gets
    nothing here — the run it had before.
    """
    if not os.path.isfile(MCP_CONFIG_FILE) or not cli_supports("--setting-sources"):
        return []
    return ["--setting-sources", "", "--mcp-config", MCP_CONFIG_FILE,
            "--strict-mcp-config"]


# ---------------------------------------------------------------------------
# Area map (same cache file as the classic listener)
# ---------------------------------------------------------------------------

# Held by whoever is reading the map out of Home Assistant.
_area_lock = threading.Lock()
_area_tried = 0.0


def _new_file_mode():
    """The mode `open()` would give a new file here: 0666 less the umask.

    Read from /proc rather than by setting and restoring the umask, which
    would race any other thread creating a file in between.
    """
    try:
        with open("/proc/self/status", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("Umask:"):
                    return 0o666 & ~int(line.split()[1], 8)
    except (OSError, ValueError, IndexError):
        # No /proc here: the umask nearly every process starts with.
        pass
    return 0o666 & ~0o022

def _write_atomic(path: str, text: str) -> None:
    """Write `text` to `path` through a scratch name only this writer holds.

    A scratch name derived from the target was one name for every writer:
    two refreshes at once both created it, the first rename moved it, and
    the second raised
    `FileNotFoundError` (`panel/atomic_write.py`'s reason, one process
    over). `mkstemp` in the target's own directory keeps the rename on one
    filesystem; the replaced file's mode is kept, open()'s for a new one, which
    is what `open()` gave — Core and the other listeners read these. Raises
    OSError for the caller to decide about; the scratch file never stays.
    """
    directory = os.path.dirname(path) or "."
    try:
        mode = os.stat(path).st_mode & 0o777
    except OSError:
        mode = _new_file_mode()
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".",
                               suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            # Already renamed or gone with its directory.
            pass
        raise


def refresh_area_map() -> bool:
    if not SUPERVISOR_TOKEN:
        return False
    payload = json.dumps({"template": AREA_MAP_TEMPLATE}).encode()
    req = urllib.request.Request(
        TEMPLATE_API,
        data=payload,
        headers={
            "Authorization": f"Bearer {SUPERVISOR_TOKEN}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            rendered = resp.read().decode()
    except Exception as exc:  # noqa: BLE001
        debug_log([f"[{{ts}}] AREA-MAP refresh FAILED: {exc}"])
        return False
    if not rendered or rendered.startswith("{") or ":" not in rendered:
        debug_log([f"[{{ts}}] AREA-MAP refresh FAILED: {rendered[:300]}"])
        return False
    if len(rendered) > AREA_MAP_MAX_BYTES:
        debug_log([
            f"[{{ts}}] AREA-MAP truncated: {len(rendered)} chars > "
            f"{AREA_MAP_MAX_BYTES} (some areas omitted)"
        ])
        rendered = _truncate_at_line(rendered, AREA_MAP_MAX_BYTES)
        cut = True
    else:
        cut = False
    exposed = apply_exposure(rendered)
    maps = [(AREA_MAP_FULL_FILE, rendered)]
    if exposed is not None:
        maps.append((AREA_MAP_FILE, exposed))
    elif not _keep_exposed_map():
        maps.append((AREA_MAP_FILE, ""))
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        _mark_map_cut(cut)
        for path, text in maps:
            _write_atomic(path, text)
        if exposed is None and len(maps) > 1:
            os.utime(AREA_MAP_FILE, (0, 0))     # asked for again at the next look
    except OSError as exc:
        # A refresh is a cache warm-up: the map already on disk (or none)
        # serves the next turn, so a write that fails is said and returned,
        # never raised into whichever thread asked.
        debug_log([f"[{{ts}}] AREA-MAP write FAILED: {exc}"])
        return False
    return True


def _exposure_module():
    """`scripts/brain_exposed.py`, a sibling directory in the image and the repo."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "scripts")
    if path not in sys.path:
        sys.path.insert(0, path)
    import brain_exposed  # noqa: PLC0415
    return brain_exposed


def apply_exposure(rendered: str) -> str | None:
    """The map with every unexposed entity taken out; None when what is
    exposed could not be read, and so nothing can be said to be."""
    try:
        mod = _exposure_module()
        snap = mod.load_or_refresh(mod._default_ws(), EXPOSED_CACHE_FILE)
    except Exception as exc:  # noqa: BLE001 — unreadable, like any other way
        debug_log([f"[{{ts}}] EXPOSURE could not be read: {exc}"])
        return None
    return None if snap is None else mod.filter_map(rendered, snap)


def _keep_exposed_map() -> bool:
    """Whether the exposed map goes on as it is, for a new one that could not
    be filtered. Never the unfiltered map in its place: with none young
    enough the map is emptied, `brain_exposed`'s rule, because a map of
    things the gate will then refuse sends the model to try them.

    The file is left alone while it is kept, so its own age is how long ago
    it was last filtered.
    """
    try:
        filtered = os.path.getmtime(AREA_MAP_FILE)
    except OSError:
        filtered = None
    if filtered == 0:
        return False        # emptied before now, and said then
    keep = filtered is not None and time.time() - filtered <= EXPOSED_MAP_KEEP
    debug_log(["[{ts}] AREA-MAP " + ("kept as it was" if keep else "emptied")
               + ": Home Assistant's exposure settings could not be read "
               "(an agent set to Whole house is not gated)"])
    return keep


def _map_cut_file() -> str:
    return os.path.join(CACHE_DIR, _voice_context_module().AREA_MAP_CUT_NAME)


def _mark_map_cut(cut: bool) -> None:
    """Leave (or clear) the flag that says the cached map was cut to fit."""
    try:
        if cut:
            with open(_map_cut_file(), "w") as fh:
                fh.write("1")
        elif os.path.exists(_map_cut_file()):
            os.remove(_map_cut_file())
    except OSError:  # the flag only adds a sentence to the prompt; a map without it still works
        pass


def _truncate_at_line(text: str, cap: int) -> str:
    """Cap text without leaving a cut-off entity_id on the last line."""
    if len(text) <= cap:
        return text
    cut = text[:cap]
    return cut[: cut.rfind("\n") + 1]


def get_area_map(exposed_only: bool | None = None) -> str:
    """Cached map with stale-while-revalidate, like the classic listener.

    `exposed_only` is the agent's answer: False the whole house, anything
    else the exposed map the classic listener shares — which is what the
    add-on-wide map always is, now that there is no add-on-wide switch.
    """
    path = AREA_MAP_FULL_FILE if exposed_only is False else AREA_MAP_FILE
    try:
        age = time.time() - os.path.getmtime(path)
        if age > AREA_MAP_TTL:
            threading.Thread(target=_refresh_unless_refreshing, daemon=True).start()
        with open(path) as fh:
            return fh.read()
    except OSError:
        with _area_lock:
            if not os.path.exists(path):        # nobody else just made it
                refresh_area_map()
        try:
            with open(path) as fh:
                return fh.read()
        except OSError:
            return ""


def _refresh_unless_refreshing() -> None:
    global _area_tried
    if not _area_lock.acquire(blocking=False):
        return
    try:
        if time.time() - _area_tried > AREA_MAP_RETRY:
            _area_tried = time.time()
            refresh_area_map()
    finally:
        _area_lock.release()


# ---------------------------------------------------------------------------
# Learned household memory (voice distillate)
# ---------------------------------------------------------------------------

_memory_lock = threading.Lock()
# text=None means "never loaded" (get_memory then loads synchronously once).
_memory_cache: dict = {"text": None, "ts": 0.0}


def refresh_memory() -> None:
    """(Re)load the learned-household snippet for the system prompt.

    Prefers voice.md (the consolidator's distillate), falls back to the
    first 2 KB of memory.md. The result is CACHED: the system prompt is
    part of the worker profile tuple, so it must stay stable between the
    spare pre-warm and the requests that would adopt that spare (see the
    area-map note in main()). Refreshes happen only at startup and on the
    housekeeping cadence — never per request.
    """
    text = ""
    for path in (VOICE_FILE, MEMORY_FILE):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read(MEMORY_MAX_BYTES + 1)
        except OSError:
            continue
        if text.strip():
            break
        text = ""
    if len(text) > MEMORY_MAX_BYTES:
        text = _truncate_at_line(text, MEMORY_MAX_BYTES)
    with _memory_lock:
        _memory_cache["text"] = text
        _memory_cache["ts"] = time.time()


def get_memory() -> str:
    """Cached memory snippet (loads synchronously on first use)."""
    with _memory_lock:
        cached = _memory_cache["text"]
    if cached is None:
        refresh_memory()
        with _memory_lock:
            cached = _memory_cache["text"] or ""
    return cached


# ---------------------------------------------------------------------------
# The household's names (scripts/brain_voice_names.py)
# ---------------------------------------------------------------------------

# Held here and gathered on a timer (`Pool.reap`) for the memory snippet's
# reason: they are part of the system prompt, and so of the profile a spare is
# matched on.
_names_cache: dict = {"names": None, "ts": 0.0}


def _names_module():
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "scripts")
    if path not in sys.path:
        sys.path.insert(0, path)
    import brain_voice_names  # noqa: PLC0415
    return brain_voice_names


def refresh_names() -> None:
    """Gather them again."""
    _names_cache["ts"] = time.time()
    _names_cache["names"] = _names_module().refresh()


def get_names() -> dict:
    if _names_cache["names"] is None:
        _names_cache["names"] = _names_module().load()
    return _names_cache["names"]


def get_ha_timezone() -> str:
    """HA's time_zone, from the startup cache or fetched directly."""
    try:
        with open(TIMEZONE_FILE) as fh:
            tz = fh.read().strip()
        if tz:
            return tz
    except OSError:
        # No cached timezone — ask Home Assistant for it below.
        pass
    if not SUPERVISOR_TOKEN:
        return ""
    try:
        req = urllib.request.Request(
            HA_CONFIG_API,
            headers={"Authorization": f"Bearer {SUPERVISOR_TOKEN}"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            tz = json.loads(resp.read().decode()).get("time_zone") or ""
        if tz:
            os.makedirs(CACHE_DIR, exist_ok=True)
            with open(TIMEZONE_FILE, "w") as fh:
                fh.write(tz)
        return tz
    except Exception:  # noqa: BLE001
        return ""


def local_time_line() -> str:
    """One-line local-time stamp prepended to each user message, so 'what
    time is it' costs zero tool calls and answers in the right zone."""
    tz = get_ha_timezone()
    if not tz:
        return ""
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        now = datetime.now(ZoneInfo(tz))
        return f"(Local time: {now.strftime('%A %Y-%m-%d %H:%M')} {tz})\n"
    except Exception:  # noqa: BLE001 — missing tzdata etc.: skip the stamp
        return ""


def capabilities_prompt(access: dict) -> str:
    """What this agent is told about its own reach (`brain_exposed.capabilities`).

    Every level gets one, `addon` included: an agent that was never told
    what it can do meets the exposure gate as a dead end and then walks
    round it the first time somebody says "use brAIn".
    """
    try:
        return _exposure_module().capabilities(access["exposed_only"],
                                               access["mcp_only"])
    except Exception as exc:  # noqa: BLE001 — a prompt without it still works
        debug_log([f"[{{ts}}] CAPABILITIES could not be composed: {exc}"])
        return ""


def build_system_prompt(custom: str, access: dict | None = None,
                        model: str = "") -> str:
    access = access or resolve_access("voice")
    return _voice_context_module().system_prompt(
        custom=custom,
        tz=get_ha_timezone(),
        area_map=get_area_map(_map_for(access)),
        memory=get_memory() if MEMORY_INJECTION else "",
        capabilities=capabilities_prompt(access),
        partial=os.path.exists(_map_cut_file()),
        names=get_names(),
        model=voice_model(model)[0],
    )


def save_last_profile(custom: str, model: str, denied_csv: str = "",
                      access: str = "voice") -> None:
    """Remember the agent profile so the next pool start pre-warms with it."""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        _write_atomic(LAST_PROFILE_FILE, json.dumps(
            {"system_prompt": custom, "model": model, "denied": denied_csv,
             "access": access}))
    except OSError:
        # The cache only saves the next spare a rebuild. Losing it costs
        # startup time, not correctness.
        pass


def normalize_denied(value) -> str:
    """Normalize a deny-list (list or csv) to a stable, sorted csv string so
    it can key the worker profile and ride in the MCP env."""
    if isinstance(value, str):
        parts = value.split(",")
    elif isinstance(value, (list, tuple)):
        parts = value
    else:
        parts = []
    cleaned = sorted({str(p).strip().lower() for p in parts if str(p).strip()})
    return ",".join(cleaned)


def last_agent() -> tuple:
    """The agent asked last, so the spare is warm for it from the start and
    even the first voice command after an add-on restart skips the cold
    one: `(its own instructions, model, denied services, access level)`."""
    custom, model, denied, level = "", "default", "", "voice"
    try:
        with open(LAST_PROFILE_FILE) as fh:
            data = json.load(fh)
        custom = data.get("system_prompt") or ""
        model = data.get("model") or "default"
        denied = data.get("denied") or ""
        level = data.get("access") or "voice"
    except (OSError, json.JSONDecodeError, AttributeError):
        # An absent or corrupt cache warms the spare on defaults, which is
        # what a first run does anyway.
        pass
    return custom, model, denied, resolve_access(level)["level"]


def profile_of(agent: tuple) -> tuple:
    """What a worker for this agent is started with NOW: its instructions
    inside the whole prompt, with the rooms, names and memory as they stand.
    A worker answers only while this is still what it was started with."""
    custom, model, denied, level = agent
    return (build_system_prompt(custom, resolve_access(level), model),
            model, denied, level)


# Facts a voice turn teaches are filed DURING the turn, by remember_fact
# (the operational prompt asks for it, and the turn's context names the
# speaker so a preference is theirs). There used to be a second, after-the-
# conversation reflection pass as well, which filed the same facts again
# from a transcript, ran as a separate Claude process in /config with the
# terminal's whole context, and decided by keyword whether to run at all.

# ---------------------------------------------------------------------------
# Worker: one live `claude` stream-json process
# ---------------------------------------------------------------------------


class Worker:
    def __init__(self, agent: tuple, profile: tuple, resume: str | None = None):
        # Who it was started for (`last_agent`), and with what (`profile_of`):
        # (system_prompt, model, denied_services_csv, access level). The
        # level is part of the key: a spare warmed for a voice agent must
        # never be handed to an admin one, or the other way round.
        self.agent = agent
        self.profile = profile
        self.created = time.time()
        self.last_used = self.created
        self.session_id: str | None = None
        self.lock = threading.Lock()  # serializes turns on this worker
        # True from the moment a request takes this worker until its turn
        # is over, set and read under the pool's lock: the reaper runs on
        # the main loop while a turn runs on its own thread, and a worker in
        # a turn is not idle whatever its clock says (`Pool.reap`).
        self.busy = False
        self._events: Queue = Queue()
        # What the last turn did, read by Pool.process_full: its tool calls
        # and what the model said (`brain_voice_steps.Steps`), and the CLI's
        # own result event for the journal (session, turns, tokens).
        self.steps = _steps_module().Steps()
        self.saw_eof = False  # set by the reader thread at stdout EOF
        self.last_result: dict | None = None
        # How the last turn ended when it did not answer — `result:<subtype>`,
        # `eof`, `stdin` or `timeout` — read through `end_reason()`. A
        # partial turn journaled as just "partial" said nothing of why.
        self.ended = ""
        # What the CLI said in place of an answer when it ended the turn as
        # an error, and how it typed it: `(words, kind, status)`.
        self.failed: tuple[str, str, int | None] | None = None
        self._stderr_tail: deque = deque(maxlen=STDERR_TAIL_LINES)
        # Started while the house tools were switched off: this process
        # never gets them back (`missed_the_tools`).
        self.without_tools = tools_switched_off()

        system_prompt, model, denied_csv = profile[:3]
        access = resolve_access(profile[3] if len(profile) > 3 else "voice")
        self.access = access["level"]
        self.model, planned = voice_model(model)
        cmd = resolve_claude_cmd() + [
            "-p",
            "--verbose",
            "--input-format", "stream-json",
            "--output-format", "stream-json",
            # Generous cap: in stream-json mode the budget spans the whole
            # process, not one request; per-request control is the timeout.
            "--max-turns", str(max(int(MAX_TURNS) * 10, 50)),
            "--system-prompt", system_prompt,
        ] + isolation_args()
        # Recorded on the worker, because what matters afterwards is what
        # THIS process was spawned with: a worker that died without the
        # flag says nothing at all about the flag.
        self.partial = partial_messages_ok()
        if self.partial:
            cmd += ["--include-partial-messages"]
        cmd += scoping_args(access["mcp_only"])
        if self.model and self.model != "default":
            cmd += ["--model", self.model]
        cmd += voice_flags(planned, bool(resume))
        if resume:
            cmd += ["--resume", resume]
            self.session_id = resume
        # Who is asking in this turn, and what the ledger was last told.
        self.asked_by = ""
        self._claimed = (self.session_id, "")

        # Pass this agent's service deny-list to the MCP server (inherited
        # via claude's environment). Per-worker, so it is per-agent.
        env = voice_env(denied_csv, access)
        self.proc = subprocess.Popen(
            cmd,
            cwd=WORK_DIR,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            # Drained by `_drain_stderr` into a short tail, so a worker that
            # died can say what it said on the way out (`end_reason`).
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        threading.Thread(target=self._reader, daemon=True).start()
        threading.Thread(target=self._drain_stderr, daemon=True).start()

    def _drain_stderr(self) -> None:
        try:
            for line in self.proc.stderr:  # type: ignore[union-attr]
                line = line.strip()
                if line:
                    self._stderr_tail.append(line[:200])
        except (OSError, ValueError):
            # The pipe closed under the reader: what was kept is the tail.
            pass

    def _reader(self) -> None:
        try:
            for line in self.proc.stdout:  # type: ignore[union-attr]
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                sid = event.get("session_id")
                if sid:
                    self.session_id = sid
                    self._claim()
                self._events.put(event)
        finally:
            self.saw_eof = True
            self._events.put({"type": "_eof"})

    def _claim(self) -> None:
        """Tell the ledger whose session this is and who is asking in it:
        once, and again only when either is another."""
        now = (self.session_id, self.asked_by)
        if self.session_id and now != self._claimed:
            self._claimed = now
            claim_session(self.session_id, asked_by=self.asked_by)

    def asking(self, asked_by: str) -> None:
        """The next turn's caller, claimed before the turn is written."""
        self.asked_by = asked_by
        self._claim()

    def missed_the_tools(self) -> bool:
        """Started without the house tools, which are back on now."""
        return self.without_tools and not tools_switched_off()

    def alive(self) -> bool:
        return self.proc.poll() is None

    def died(self, settle: float = DEATH_SETTLE_S) -> bool:
        """Whether this worker's process has ended — waiting for it, briefly,
        when its stdout has already closed.

        `alive()` is `poll()`, and `poll()` answers "alive" for a child that
        has closed its pipes but not yet been reaped: the reader thread sees
        EOF the instant the CLI closes stdout, `ask()` returns None on that
        event, and the exit status lands a few milliseconds later. Read at
        that moment, a death at spawn counted as a live worker and the
        early-death counter missed it — about half the time on a loaded
        machine, which is where it was found. So after EOF the question is
        answered by `wait()` with a bound, and only then: a worker whose
        stdout is still open is simply asked `poll()`, because waiting on a
        process that is not exiting costs the whole bound for nothing.
        """
        if not self.saw_eof:
            return not self.alive()
        try:
            self.proc.wait(timeout=settle)
        except subprocess.TimeoutExpired:
            return False
        return True

    @property
    def acted(self) -> bool:
        """This turn reached a tool, whatever became of it."""
        return bool(self.steps.calls)

    def ask(self, text: str, deadline, delta_cb=None,
            stop: threading.Event | None = None, steps=None) -> str | None:
        """Send one user message, wait for its result event, until
        `deadline()`, which moves when the turn is promised for later.

        When delta_cb is given, assistant text is forwarded incrementally:
        token-level via stream_event deltas when the CLI supports
        --include-partial-messages, otherwise per-turn via assistant
        message events. A turn is several API messages when it uses a tool
        — "I'll check." then the answer — and each new one is separated
        from the last by a blank line, because glued together they are one
        run-on message in Home Assistant's chat log ("I'll check.The lights
        are off.") that differs from the answer that is spoken.

        `steps` is told every event, so `self.acted` is true from the moment
        the turn reaches a tool: a turn that dies after a `control_*` call
        has changed the house, and `Pool.process_full` must not run it again.

        `stop` is set when nobody is waiting for the answer any more. A turn
        that has reached no tool ends there; one that has is let finish,
        because half of what was asked is worse than all of it.
        """
        self.steps = steps if steps is not None else _steps_module().Steps()
        self.last_result = None
        self.ended = ""
        self.failed = None
        kind = ""
        # It may have waited for the conversation's lock until now.
        if stop is not None and stop.is_set():
            self.ended = CANCELLED
            return None
        if time.time() >= deadline():
            self.ended = "timeout"
            return None
        msg = {
            "type": "user",
            "message": {
                "role": "user",
                "content": [{"type": "text", "text": text}],
            },
        }
        try:
            self.proc.stdin.write(json.dumps(msg) + "\n")  # type: ignore[union-attr]
            self.proc.stdin.flush()  # type: ignore[union-attr]
        except (OSError, ValueError):
            self.ended = "stdin"
            return None

        saw_partial = False
        emitted = False        # text already handed to delta_cb this turn
        boundary = False       # a new API message began since that text

        def emit(chunk: str) -> None:
            nonlocal emitted, boundary
            if boundary and emitted:
                delta_cb("\n\n")
            boundary = False
            emitted = True
            delta_cb(chunk)

        while True:
            remaining = deadline() - time.time()
            if remaining <= 0:
                self.ended = "timeout"
                return None
            if stop is not None and stop.is_set() and not self.acted \
                    and self._events.empty():
                self.ended = CANCELLED
                return None
            try:
                event = self._events.get(timeout=min(remaining, 1.0))
            except Empty:
                continue
            etype = event.get("type")
            if etype == "_eof":
                self.ended = "eof"
                return None
            spoken = self.steps.see(event)
            if etype == "stream_event":
                inner = event.get("event") or {}
                if inner.get("type") == "message_start":
                    boundary = True
                if delta_cb is not None:
                    delta = inner.get("delta") or {}
                    if delta.get("type") == "text_delta" and delta.get("text"):
                        saw_partial = True
                        emit(delta["text"])
            elif etype == "assistant":
                if event.get("error"):
                    # The CLI's own words in the model's place (a spent usage
                    # limit, an overloaded service). Its result says the turn
                    # failed; nobody is told these.
                    kind = str(event["error"])
                    continue
                if spoken and delta_cb is not None and not saw_partial:
                    # Coarse fallback: stream each message's text as one
                    # chunk, each message its own paragraph.
                    boundary = True
                    emit(spoken)
            elif etype == "result":
                self.last_result = event
                how, words = self.steps.closed(event)
                if how == "answer":
                    return words
                # One that closed quiet is answered by `Steps.unsaid`, except
                # where it neither did nor said anything: that falls back to
                # the one-shot, which is safe because nothing happened.
                self.ended = "result:" + str(event.get("subtype") or how)
                if how == "error":
                    self.failed = (words, kind, event.get("api_error_status"))
                return None

    def end_reason(self) -> str:
        """Why the last turn ended without an answer, in a few words.

        `result error_during_execution` for a turn the CLI closed with an
        error, `timeout` for one that ran past its deadline, and for a
        process that went away `exited 3` (or `exit unknown` when it had
        not been reaped) with the redacted tail of what it wrote to stderr.
        Called after `died()`, which waits briefly for the exit status.
        """
        ended = getattr(self, "ended", "") or ""
        if ended.startswith("result:"):
            return "result " + ended.split(":", 1)[1]
        if ended in ("timeout", CANCELLED):
            return ended
        if ended not in ("eof", "stdin"):
            return ended or "unknown"
        poll = getattr(getattr(self, "proc", None), "poll", None)
        code = poll() if callable(poll) else None
        head = ("stdout closed" if ended == "eof" else "stdin closed") \
            + (f", exit {code}" if code is not None else ", exit unknown")
        tail = " | ".join(getattr(self, "_stderr_tail", ()) or ())
        if tail:
            tail = redact_tail(tail)
            if len(tail) > STDERR_TAIL_CHARS:
                tail = "…" + tail[-(STDERR_TAIL_CHARS - 1):]
            head += f"; stderr: {tail}"
        return head

    def kill(self) -> None:
        try:
            self.proc.kill()
        except OSError:
            # The process is already gone, which is what kill was asking for.
            pass


# ---------------------------------------------------------------------------
# Pool
# ---------------------------------------------------------------------------


# How often a waiting caller looks up: is it done, have they left, is it
# time to say "later".
ANSWER_TICK_S = 0.25


def conversation_key(req: dict) -> str:
    """The conversation a request belongs to, as the name of its file."""
    return "".join(c for c in str(req.get("conversation_id") or req["id"])
                   if c.isalnum() or c in "_-")


def session_file(conv_id: str) -> str:
    return os.path.join(SESSIONS_DIR, conv_id)


def run_until(cmd: list, text: str, deadline, env: dict
              ) -> subprocess.CompletedProcess:
    """`subprocess.run` with a time limit that may move while it runs: a
    turn promised for later has longer than one somebody is waiting for."""
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, cwd=WORK_DIR,
                          env=env) as proc:
        said: str | None = text
        while True:
            try:
                out, err = proc.communicate(said, timeout=1)
                return subprocess.CompletedProcess(cmd, proc.returncode, out, err)
            except subprocess.TimeoutExpired:
                said = None         # already on its way
                if time.time() < deadline():
                    continue
                proc.kill()
                raise
            except BaseException:
                proc.kill()
                raise


def lost(so_far: str = "") -> str:
    """What a turn that had already called a tool and then died says, instead
    of being run a second time. The bridge's rule for a stream that broke
    after the pool accepted it, one layer in: a toggle, a relative step, a
    script or a notification that ran once must not run twice. `so_far` is
    what it had done, here and below, for whoever may be told (`Turn.so_far`)."""
    return "Sorry, I lost my place partway through that. " + (
        so_far or "Some of it may already have happened — check before asking again.")


def timed_out(limit: float, so_far: str = "") -> str:
    """What a turn that ran out of time says."""
    limit = int(limit)
    span = f"{limit // 60}-minute" if limit >= 120 and limit % 60 == 0 \
        else f"{limit}-second"
    return (f"Sorry, that timed out: it ran past its {span} time limit and I "
            "stopped. " + (so_far or "Some of it may have happened partly, so "
                           "check before asking again."))


class Turn:
    """One request, and the caller waiting for its answer.

    The work runs on its own thread and the caller's thread waits here, so
    a caller can be answered before the work is over, or leave.
    """

    def __init__(self, req: dict, delta_cb=None) -> None:
        self.id = uuid.uuid4().hex
        self.req = req
        self.started = time.time()
        self.stop = threading.Event()       # nobody is waiting any more
        self.done = threading.Event()
        self.result: tuple[str, str] = ("", "")
        self.steps = _steps_module().Steps()
        # `handed_off` (the conversation goes on without it) and `closed` (its
        # session is being put away) are read and set under this, so a caller
        # is told "later" or answered, not both.
        self.lock = threading.Lock()
        self.handed_off = False
        self.closed = False
        # What it is using, for a hand-off to let go of.
        self.conv_lock: threading.Lock | None = None
        self.worker: Worker | None = None
        self._delta_cb = delta_cb
        self._said_at = 0.0
        timeout = req.get("timeout")
        window = timeout if isinstance(timeout, int) and timeout > 0 else DEFAULT_TIMEOUT
        self.reply_by = max(window - TIMEOUT_MARGIN, LIMIT_FLOOR)
        # `later` is the integration's word that a person is waiting who can
        # be told afterwards, and at which satellite. A caller that needs
        # the answer itself (a script, `brain.send_prompt`) sends none.
        later = req.get("later")
        self.later = isinstance(later, dict)
        if self.later:
            # Said while they still listen, which a short timeout option ends
            # before the least time a turn is given.
            heard_until = window + (HTTP_GRACE if delta_cb is not None else 0)
            self.reply_by = min(self.reply_by, max(heard_until - ANSWER_MARGIN, 1))
        self.satellite = str(later.get("satellite") or "") if self.later else ""
        context = req.get("context")
        self.person = str(context.get("person") or "") \
            if isinstance(context, dict) else ""
        self.ack_after = min(self.reply_by, ACK_AFTER_S if self.satellite
                             else ACK_AFTER_DIALOG_S)

    @property
    def limit(self) -> float:
        """How long the work may take: as long as its caller waits, or the
        length of a job once it goes on without them."""
        return _later_module().LATER_LIMIT_S if self.later and self.handed_off \
            else self.reply_by

    def deadline(self) -> float:
        """When it has to be over. A moment past the wait, for a turn that
        can still be promised in the last tick of it."""
        return self.started + self.limit + (4 * ANSWER_TICK_S if self.later else 0)

    def so_far(self) -> str:
        """What it has done, for a person; "" for a caller that uses the text
        and could act on it, which is told what it always was."""
        return self.steps.told() if self.later else ""

    def delta(self, text: str) -> None:
        """Text on its way to whoever is listening. Under the lock, so none
        is written to a caller that has had its answer."""
        if self._delta_cb is None:
            return
        with self.lock:
            if self.handed_off or self.stop.is_set():
                return
            self._said_at = time.time()
            try:
                self._delta_cb(text)
            except Exception:  # noqa: BLE001 — a listener's fault, not the turn's
                self._delta_cb = None

    def leave(self) -> None:
        """Nobody is waiting any more."""
        with self.lock:
            self.stop.set()

    def overdue(self) -> bool:
        """Whether the person has waited long enough, and is not being
        spoken to right now."""
        waited = time.time() - self.started
        return self.later and waited >= self.ack_after and (
            time.time() - self._said_at >= ACK_QUIET_S or waited >= self.reply_by)


class Pool:
    def __init__(self) -> None:
        self.workers: dict[str, Worker] = {}  # conversation_id -> Worker
        self.spare: Worker | None = None
        # Whom the spare is kept for: the agent asked last.
        self.agent = last_agent()
        self._renewing = threading.Lock()
        self.lock = threading.Lock()
        self.conv_locks: dict[str, threading.Lock] = {}
        # Turns still at work after their caller was told "later", or left.
        self.away: set[Turn] = set()
        self.started = time.time()
        # When the main loop last went round (it claims the requests HA
        # drops). The HTTP thread answers /health whatever that loop is
        # doing, so this is what says whether the pool is really working.
        self.loop_at = time.time()
        self.last_request: dict | None = None
        # What /health reports beside the heartbeat: how many turns, how
        # many failed and of which kind, and how often the fallback ran.
        # A pool that is alive and answering every turn with an apology is
        # alive, and "alive" was all health could see.
        self.stats: dict = {"turns": 0, "failures": 0, "fallbacks": 0,
                            "by_error": {}, "last_failure": None}

    # -- worker lifecycle ---------------------------------------------------

    def _spawn_spare(self, agent: tuple) -> None:
        """Start a spare for this agent, in place of the one there is."""
        def _do() -> None:
            try:
                worker = Worker(agent, profile_of(agent))
            except OSError as exc:
                log(f"spare spawn failed: {exc}")
                return
            with self.lock:
                if self.spare is not None:
                    self.spare.kill()
                self.spare = worker
        threading.Thread(target=_do, daemon=True).start()

    def _take_worker(
        self, conv_id: str, agent: tuple, profile: tuple, resume: str | None
    ) -> tuple[Worker, str]:
        """Return (worker, mode) where mode is warm|spare|cold.

        `resume` is the conversation's stored session, None for none."""
        # A conversation with a stored session must cold-spawn on --resume,
        # never adopt the spare — the spare is a fresh process with no memory
        # of the conversation, and handing it over used to *overwrite* the
        # stored session id afterwards, severing the resume chain for good.
        # The pre-warm is for conversations that genuinely start from nothing.
        with self.lock:
            worker = self.workers.get(conv_id)
            if worker and worker.alive() and worker.profile == profile \
                    and not worker.missed_the_tools():
                # clear_conversation deletes the session mapping; a live
                # worker that already answered must honor that and start
                # fresh instead of reusing its in-process context.
                if worker.last_used > worker.created and not os.path.isfile(
                    os.path.join(SESSIONS_DIR, conv_id)
                ):
                    worker.kill()
                    self.workers.pop(conv_id, None)
                else:
                    worker.busy = True
                    return worker, "warm"
            elif worker:
                worker.kill()
                self.workers.pop(conv_id, None)

            if (
                resume is None
                and self.spare is not None
                and self.spare.alive()
                and self.spare.profile == profile
                and not self.spare.missed_the_tools()
            ):
                worker = self.spare
                self.spare = None
                worker.busy = True
                self.workers[conv_id] = worker
                self._spawn_spare(agent)
                return worker, "spare"

        # Cold spawn (outside the lock — process startup can take seconds).
        worker = Worker(agent, profile, resume=resume)
        with self.lock:
            worker.busy = True
            # A handed-off turn may have put its own back meanwhile.
            other = self.workers.get(conv_id)
            if other is not None:
                other.kill()
            self.workers[conv_id] = worker
        spare = self.spare
        # This agent's own spare on an older prompt will never answer again.
        # Another agent's is left to the next tick (`_renew_spare`), so two
        # asked by turns do not start two workers for every request.
        if spare is None or not spare.alive() or (
                spare.agent == agent and spare.profile != profile):
            self._spawn_spare(agent)
        return worker, "cold" if not resume else "cold-resume"

    def drop_all(self) -> None:
        """Kill every pooled worker and the spare (e.g. after an auth
        failure) so the next request spawns fresh processes that re-read
        the credentials file from disk."""
        with self.lock:
            for conv_id, worker in list(self.workers.items()):
                worker.kill()
                self.workers.pop(conv_id, None)
            if self.spare is not None:
                self.spare.kill()
                self.spare = None

    def _drop_worker(self, conv_id: str, worker: Worker) -> None:
        worker.kill()
        with self.lock:
            if self.workers.get(conv_id) is worker:
                self.workers.pop(conv_id, None)

    def reap(self) -> None:
        now = time.time()
        with self.lock:
            # A worker in a turn is never reaped here: this tick runs on the
            # main loop while the turn runs on its own thread, and killing it
            # answered the turn "stdout closed, exit -9" — `partial` when it
            # had reached a tool. The turn's own thread drops a worker that
            # died or hung; the next tick after the turn reaps an idle one.
            for conv_id, worker in list(self.workers.items()):
                if worker.busy:
                    continue
                if (
                    not worker.alive()
                    or now - worker.last_used > WORKER_IDLE_REAP
                    or now - worker.created > WORKER_MAX_AGE
                ):
                    worker.kill()
                    self.workers.pop(conv_id, None)
            # Enforce the cap (LRU), keeping the most recently used.
            while len(self.workers) > MAX_WORKERS - 1:
                idle = [c for c, w in self.workers.items() if not w.busy]
                if not idle:
                    break
                oldest = min(idle, key=lambda c: self.workers[c].last_used)
                evicted = self.workers.pop(oldest)
                evicted.kill()
        # Refresh the cached memory snippet on the same housekeeping
        # cadence the spare/area map use — never per request, because the
        # system prompt keys the worker profile (spare adoption).
        with _memory_lock:
            memory_age = now - _memory_cache["ts"]
        if memory_age > MEMORY_TTL:
            threading.Thread(target=refresh_memory, daemon=True).start()
        threading.Thread(target=self._renew_spare, daemon=True).start()

    def _renew_spare(self) -> None:
        """Replace a spare that is old, dead, started without the house
        tools, or not what the next request will ask for: anything in the
        prompt may have changed since (a map read again, a memory, a name, a
        switch), and a worker answers only with the prompt it was started
        with."""
        if not self._renewing.acquire(blocking=False):
            return      # the last look is still gathering
        try:
            if time.time() - _names_cache["ts"] > _names_module().TTL_S:
                refresh_names()
            profile = profile_of(self.agent)
            spare = self.spare
            if spare is not None and (
                    spare.profile != profile or not spare.alive()
                    or spare.missed_the_tools()
                    or time.time() - spare.created > SPARE_RECYCLE):
                self._spawn_spare(self.agent)
        finally:
            self._renewing.release()

    # -- request handling -----------------------------------------------------

    def handle(self, req: dict) -> None:
        """File-protocol frontend: process the request, write the response."""
        response, error = self.answer(req)
        write_response(req["id"], response, error)

    def answer(self, req: dict, delta_cb=None, gone=None) -> tuple[str, str]:
        """`(text, error)` for whoever sent the request: the turn's own
        answer, or, when it outlasts the wait and they can be told
        afterwards, `LATER_ACK` while the same turn goes on.

        `gone()` says the caller hung up (the dialog was closed): the turn
        stops, unless it has already reached a tool, and either way the
        conversation goes on without it.
        """
        turn = Turn(req, delta_cb)
        threading.Thread(target=self._run, args=(turn,), daemon=True).start()
        while not turn.done.wait(ANSWER_TICK_S):
            if gone is not None and gone():
                turn.leave()
                self._hand_off(turn)
                return "", CANCELLED
            if turn.overdue() and self._hand_off(turn, promise=True):
                return _voice_context_module().LATER_ACK, ""
        return turn.result

    def _run(self, turn: Turn) -> None:
        """One turn, start to end, on its own thread. Never raises."""
        try:
            turn.result = self.process_full(turn)
        except Exception as exc:  # noqa: BLE001 — somebody is owed an answer
            log(f"request {turn.req.get('id')} failed: {exc}")
            turn.result = (EMPTY_MESSAGE, "error")
        with turn.lock:
            turn.closed = True
            handed_off = turn.handed_off
        turn.done.set()
        if not handed_off:
            return
        with self.lock:
            self.away.discard(turn)
        if turn.stop.is_set():
            return      # they left, and were promised nothing
        # A failure is told too: they were promised to hear.
        why = _later_module().deliver(turn.req["text"], turn.result[0],
                                      turn.satellite, turn.person)
        log(f"request {turn.req.get('id')}: "
            + (f"the later answer was not delivered: {why}" if why
               else "the later answer is with the panel"))

    def _hand_off(self, turn: Turn, promise: bool = False) -> bool:
        """Let the conversation go on without this turn, whose caller is
        told "later" (`promise`) or has left. False when the turn has just
        ended, or while there is no room to promise it: one slot is kept for
        the next thing somebody asks, since a handed-off job holds a whole
        Claude process, for minutes. Looked at here and not when the request
        came in, when several could each still see room."""
        with turn.lock:
            if turn.closed:
                return False
            with self.lock:
                if promise and len(self.away) >= max(1, MAX_WORKERS - 1):
                    return False
                self.away.add(turn)
            turn.handed_off = True
            if turn.conv_lock is not None:
                self._let_go(turn)
        return True

    def _let_go(self, turn: Turn) -> None:
        """The next request in this conversation gets a worker, a lock and a
        session of its own rather than waiting for this one's."""
        conv_id = conversation_key(turn.req)
        with self.lock:
            if self.workers.get(conv_id) is turn.worker:
                self.workers.pop(conv_id, None)
            if self.conv_locks.get(conv_id) is turn.conv_lock:
                self.conv_locks.pop(conv_id, None)
        _later_module().hand_off(session_file(conv_id), turn.id, turn.req["text"])

    def _hold(self, conv_id: str, stop: threading.Event) -> threading.Lock | None:
        """This conversation's lock, held; None once nobody waits for the
        turn. Asked for again as it waits: a turn that is handed off leaves
        the conversation a new one."""
        while not stop.is_set():
            with self.lock:
                lock = self.conv_locks.setdefault(conv_id, threading.Lock())
            if not lock.acquire(timeout=ANSWER_TICK_S):
                continue
            with self.lock:
                if self.conv_locks.get(conv_id) is lock:
                    return lock
            lock.release()
        return None

    def _put_away(self, turn: Turn, conv_id: str, worker: Worker | None,
                  session: str, seen: list, response: str, error: str) -> None:
        """A turn that reached a session is over: store what the next one
        resumes and is told, and keep or end the worker."""
        with turn.lock:
            turn.closed = True
            handed_off = turn.handed_off
        current = _later_module().end(
            session_file(conv_id), session, turn.req["text"], seen,
            error=bool(error), job=turn.id if handed_off else "",
            answer=response)
        if not handed_off or worker is None:
            return
        with self.lock:
            if current and conv_id not in self.workers:
                self.workers[conv_id] = worker
                return
        worker.kill()

    def _count(self, error: str, mode: str) -> None:
        with self.lock:
            self.stats["turns"] += 1
            if "fallback" in mode:
                self.stats["fallbacks"] += 1
            if error:
                self.stats["failures"] += 1
                by = self.stats["by_error"]
                by[error] = by.get(error, 0) + 1
                self.stats["last_failure"] = {"ts": time.time(), "error": error,
                                              "mode": mode}

    def process_full(self, turn: Turn) -> tuple[str, str]:
        """`(text, error)` for one request; `error` is "" for an answer.

        The error is a closed word — `timeout`, `empty`, `auth`, `limit`,
        `partial`, `cancelled`, `error` — written beside the sentence on both
        transports, because a failure handed to Home Assistant as if it were
        an answer is one its pipeline cannot tell from one: the agent speaks
        an apology as a reply and nothing anywhere counts it.
        """
        req = turn.req
        req_id = req["id"]
        text = req["text"]
        conv_id = conversation_key(req)

        custom_prompt = req.get("system_prompt") or ""
        model = req.get("model") or "default"
        denied_csv = normalize_denied(req.get("denied_services"))
        access = resolve_access(req.get("access"))
        agent = (custom_prompt, model, denied_csv, access["level"])
        profile = profile_of(agent)
        system_prompt = profile[0]
        self.agent = agent
        save_last_profile(*agent)
        # Where the request came from and who asked, as words in the TURN
        # (never the system prompt, which keys the spare — see
        # brain_voice_context). Empty for a request that carried none.
        context = req.get("context") if isinstance(req.get("context"), dict) else {}
        preamble = context_preamble(context)

        debug_log([
            "================================================================",
            f"[{{ts}}] REQUEST {req_id}",
            "  Channel:  conversation_agent (fast mode)",
            f"  Text:     {text}",
            f"  Model:    {model}",
            f"  Access:   {access['level']}",
            f"  AreaMap:  {len(get_area_map(_map_for(access)))} chars",
        ])

        error = ""
        failed = ""  # what is recorded, where the caller is told no error
        ended = ""  # why the stream worker stopped without answering
        refused = ""  # what the CLI said in place of an answer
        mode = "none"
        envelope: dict | None = None
        response: str | None = None
        run_id = ""
        session = ""  # the session whose transcript holds this request
        seen: list = []
        ran_model = voice_model(model)[0]
        conv_lock = self._hold(conv_id, turn.stop)
        if conv_lock is None:
            return "", CANCELLED        # it never began
        taken: Worker | None = None
        try:
            # What the turns before this one left: the session to resume,
            # and whether one of them was cut off, or is still at work.
            state = _later_module().begin(session_file(conv_id), turn.id)
            seen = state["seen"]
            preamble = _voice_context_module().carry_over(state["notes"]) + preamble
            try:
                worker, mode = self._take_worker(conv_id, agent, profile,
                                                 state["session"] or None)
                taken = worker
                with turn.lock:
                    turn.conv_lock, turn.worker = conv_lock, worker
                    if turn.handed_off:
                        self._let_go(turn)
                message = local_time_line() + preamble + text
                # A truly fresh session can't see earlier turns — replay the
                # transcript the integration sends (like the classic
                # listener). The spare is exactly as fresh as a cold spawn:
                # it only ever goes to a conversation with no stored
                # session, so sent history is all the context there is.
                if mode in ("cold", "spare") and req.get("conversation_history"):
                    lines = [
                        f"{m.get('role', '?').upper()}: {m.get('content', '')}"
                        for m in req["conversation_history"]
                    ]
                    message = (
                        "Previous conversation:\n" + "\n".join(lines)
                        + f"\n\n{local_time_line()}{preamble}USER: {text}"
                    )

                with worker.lock:
                    worker.asking(_voice_context_module().asked_by(context))
                    response = worker.ask(message, turn.deadline, delta_cb=turn.delta,
                                          stop=turn.stop, steps=turn.steps)
                envelope = worker.last_result
                run_id = session = worker.session_id or ""
                ran_model = worker.model
                if response is None and worker.died() and \
                        time.time() - worker.created < EARLY_DEATH_S and worker.partial:
                    # CLI may predate --include-partial-messages — or this
                    # may be one bad spawn. Counted rather than concluded
                    # from; the fallback answers this request either way.
                    note_partial_early_death()
                if response is None:
                    # After `died()`, which waited for the exit status.
                    ended = worker.end_reason()
                word, told = ended_reply(*worker.failed, turn.so_far()) \
                    if response is None and worker.failed else ("", "")
                if worker.acted and word in (LIMIT, "auth"):
                    told += " " + (turn.so_far() or BEGUN)
                if response is not None or (
                        turn.steps.quiet and (worker.acted or turn.steps.said)):
                    if worker.partial:
                        note_partial_ok()
                    worker.last_used = time.time()
                elif word == LIMIT:
                    # Asking again would be refused again.
                    refused, error = worker.failed[0], LIMIT
                    response = told
                elif worker.acted:
                    # The turn reached a tool and then died: a toggle, a
                    # relative step, a script or a notification may already
                    # have happened, and the one-shot below starts from a
                    # session that has no record of it. Running the request
                    # again is how a light gets toggled twice — the bridge's
                    # own rule for an accepted stream that broke, so say so
                    # instead. The worker goes either way.
                    mode += "+partial"
                    error = word if word == "auth" else "partial"
                    response = told or (
                        timed_out(turn.limit, turn.so_far())
                        if worker.ended == "timeout" else lost(turn.so_far()))
                    if worker.failed:
                        ended = redact_tail(worker.failed[0][:200]) or ended
                elif turn.stop.is_set():
                    # The person left before it had touched anything.
                    response, error = "", CANCELLED
                else:
                    # Worker hung, died, or errored before touching anything
                    # — drop it and fall back to a one-shot invocation
                    # within the remaining budget.
                    self._drop_worker(conv_id, worker)
                    mode += "+fallback"
                    response, run_id, refused = self._oneshot(
                        req, system_prompt, model, turn.deadline, denied_csv,
                        access, preamble, turn.steps)
                    envelope = None
            except Exception as exc:  # noqa: BLE001 — never drop a request
                log(f"worker path failed for {req_id}: {exc}")
                mode = "error+fallback"
                response, run_id, refused = self._oneshot(
                    req, system_prompt, model, turn.deadline, denied_csv,
                    access, preamble, turn.steps)
                envelope = None
            unsaid = turn.steps.unsaid(turn.later) if response is None else None
            if unsaid:
                # It closed without closing words: what that is worth, and
                # what is recorded, is one rule for every path.
                more, error, failed = unsaid
                response = (turn.steps.said + more).strip() or EMPTY_MESSAGE
                if more and turn.steps.said and "fallback" not in mode:
                    turn.delta(more)        # the words before it are streamed
                ended = ended if failed else ""
            if "fallback" in mode and (response or refused or not session):
                # The session that answered is the conversation's now: the
                # worker's ends in this request with no answer to it.
                session = run_id

            if response is None and not refused and taken is not None \
                    and taken.failed and time.time() < turn.deadline():
                # The one-shot said nothing at all, so the worker's word stands.
                refused = taken.failed[0]
            if refused and not error:
                error, response = ended_reply(refused, so_far=turn.so_far())
                if error == "error":
                    ended = redact_tail(refused[:200])
                elif turn.steps.calls and turn.later:
                    response += " " + turn.so_far()
            if error == "auth":
                # Fresh processes read the credentials again, which one
                # sign-in in the panel puts right.
                log(f"request {req_id}: Claude auth failure — recycling worker "
                    f"pool ({redact_tail(refused[:160]) or ended!r})")
                self.drop_all()
            if response is None:
                if time.time() >= turn.deadline():
                    error = "timeout"
                    response = timed_out(turn.limit, turn.so_far())
                else:
                    error = "empty"
                    response = f"{_steps_module().NO_REPLY} {turn.so_far()}" \
                        if turn.later and turn.steps.calls else EMPTY_MESSAGE
            # One that only closed without a reply is as good as it was.
            broken = bool(error) and not failed
            if broken and taken is not None:
                self._drop_worker(conv_id, taken)
            self._put_away(turn, conv_id, None if broken or "fallback" in mode
                           else taken, session, seen, response, error)
        finally:
            if taken is not None:
                with self.lock:
                    taken.busy = False
            conv_lock.release()

        duration = time.time() - turn.started
        if turn.handed_off and not turn.stop.is_set():
            mode += "+later"
        failed = failed or error
        # The person left, or the account's limit is reached: neither is a
        # fault of the pool's.
        self._count("" if failed in (CANCELLED, LIMIT) else failed, mode)
        journal_turn(failed, duration, envelope, ran_model, run_id, mode,
                     ended=ended, refused=refused)

        debug_log([
            f"[{{ts}}] RESPONSE {req_id}",
            f"  Duration:  {duration:.1f}s",
            f"  Worker:    {mode}",
            f"  Response:  {len(response)} chars",
            f"  Preview:   {response[:200]}",
            "----------------------------------------------------------------",
        ])
        # Why the worker ended goes beside the code — "(spare+partial) —
        # partial" said a turn broke and nothing of how — and beside a
        # fallback too, which is the same death caught before it acted.
        log(f"request {req_id}: {duration:.1f}s ({mode})"
            + (f" — {failed}" if failed else "")
            + (f" ({ended})" if ended and (failed or "fallback" in mode)
               else ""))
        self.last_request = {
            "ts": time.time(), "duration_s": round(duration, 1), "mode": mode,
            "error": failed or None,
        }
        write_pool_status(self)
        return response, error

    @staticmethod
    def _oneshot(
        req: dict, system_prompt: str, model: str, deadline,
        denied_csv: str = "", access: dict | None = None, preamble: str = "",
        steps=None,
    ) -> tuple[str | None, str, str]:
        """Classic spawn-per-request fallback — identical to the bash path.

        `(answer, session, refused)`: the session id it minted, and what the
        CLI printed when it ended with an error, which is never an answer.
        `steps` is told what it did, whatever became of it."""
        steps = steps if steps is not None else _steps_module().Steps()
        steps.said = ""     # the worker's words were streamed, and are not its own
        if deadline() - time.time() < 10:
            return None, "", ""
        text = local_time_line() + preamble + req["text"]
        if req.get("conversation_history"):
            lines = [
                f"{m.get('role', '?').upper()}: {m.get('content', '')}"
                for m in req["conversation_history"]
            ]
            text = "Previous conversation:\n" + "\n".join(lines) + f"\n\nUSER: {text}"
        cmd = resolve_claude_cmd() + [
            "-p", "--verbose", "--output-format", "stream-json",
            "--max-turns", str(MAX_TURNS),
            "--system-prompt", system_prompt,
        ] + isolation_args()
        access = access or resolve_access("voice")
        cmd += scoping_args(access["mcp_only"])
        resolved, planned = voice_model(model)
        if resolved and resolved != "default":
            cmd += ["--model", resolved]
        # A one-shot is never a resume: it mints its own session below.
        cmd += voice_flags(planned, False)
        env = voice_env(denied_csv, access)
        # The stream path claims its session off the CLI's own events; this
        # path spawns fresh and reads them when it is over, so it claims a
        # minted id up front like the bash listener does — unclaimed, every
        # fallback turn filed under "Your chats".
        session_id, session_args = mint_claimed_session(
            "voice", _voice_context_module().asked_by(req.get("context")))
        try:
            proc = run_until(cmd + session_args, text, deadline, env)
            if not (proc.stdout or "").strip() \
                    and "session-id" in (proc.stderr or ""):
                # A CLI from before --session-id: the label is optional,
                # the voice answer is not.
                if deadline() - time.time() < 10:
                    return None, "", ""
                session_id = ""
                proc = run_until(cmd, text, deadline, env)
            said, failed = steps.read(proc.stdout or "")
            if proc.returncode or failed:
                return None, session_id, said
            return said or None, session_id, ""
        except subprocess.TimeoutExpired as exc:
            steps.read((exc.output or b"").decode("utf-8", "replace"))
            return None, session_id, ""
        except OSError:
            return None, session_id, ""


# ---------------------------------------------------------------------------
# HTTP frontend: /health (liveness open; telemetry token-auth) +
# /conversation (token-auth, SSE streaming)
# ---------------------------------------------------------------------------


def load_or_create_token() -> str:
    """Shared secret for the conversation endpoint, exchanged over the
    /config volume both containers already share, in a file only root may
    open (`scripts/brain_secret_file.py`)."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "scripts")
    if path not in sys.path:
        sys.path.insert(0, path)
    import brain_secret_file  # noqa: PLC0415
    return brain_secret_file.load_or_create(API_TOKEN_FILE, 16)


def publish_endpoint(port: int) -> None:
    """Tell the integration we are up (read off the shared volume). It
    reaches us at the host the Supervisor gives for this add-on."""
    data = {
        "host": os.environ.get("HOSTNAME") or socket.gethostname(),
        "port": port,
        "protocol_version": 1,
        "ts": time.time(),
    }
    _write_atomic(API_ENDPOINT_FILE, json.dumps(data))


def pool_counts(pool) -> dict:
    """The turn counters, copied under the pool's lock."""
    stats = getattr(pool, "stats", None) or {}
    with pool.lock:
        return {**stats, "by_error": dict(stats.get("by_error") or {})}


# Past this, a main loop that has not gone round is a pool that has stopped
# claiming requests (the loop beats every POLL_INTERVAL). Held equal to the
# integration's `assist_health.HEARTBEAT_FRESH_S` by a test.
LOOP_STALL_S = 150


def health_status(pool) -> dict:
    """What /health and the heartbeat say: `ok` only while the main loop is
    going round, `stalled` past `LOOP_STALL_S`, with the age either way."""
    loop_age = max(0.0, time.time() - float(getattr(pool, "loop_at", 0) or 0))
    return {
        "status": "ok" if loop_age <= LOOP_STALL_S else "stalled",
        "loop_age_s": int(loop_age),
        "workers": len(pool.workers),
        "spare_ready": bool(pool.spare is not None and pool.spare.alive()),
        "uptime_s": int(time.time() - pool.started),
        "last_request": pool.last_request,
        "tool_access": TOOL_ACCESS,
        "counts": pool_counts(pool),
    }


def write_pool_status(pool) -> None:
    """Heartbeat consumed by the integration's health sensor (file fallback
    when the HTTP endpoint isn't reachable)."""
    try:
        status = {"ts": time.time(), **health_status(pool)}
        _write_atomic(POOL_STATUS_FILE, json.dumps(status))
    except OSError:
        # The status file feeds a health sensor. The pool keeps serving without it.
        pass


# brAIn's measurements, for OTHER conversation agents (`custom_components/
# brain/llm_api.py` registers them as a Home Assistant LLM API). Read-only
# tools, answered by the MCP server's own functions — the same
# implementation a brAIn run gets, so a measurement cannot have two answers
# — and never anything that acts. Exposure is the integration's to check,
# because it is Home Assistant that knows which assistant is asking. The
# one that writes, `file_conversation`, only KEEPS a digest of the
# conversation asking (Claude desktop or claude.ai, through Home
# Assistant's MCP Server, an administrator: the integration checks both),
# where brAIn's own conversations can find it (#1917).
LLM_TOOL_PATH = "/llm/tool"
LLM_TOOLS = ("what_is_normal", "recall", "explain_change", "conversations",
             "file_conversation")
_ENTITY_ARG_RE = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")


def _mcp_module():
    """The MCP server, a sibling directory in the image and the repo."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "ha-mcp-server")
    if path not in sys.path:
        sys.path.insert(0, path)
    import ha_mcp_server  # noqa: PLC0415
    return ha_mcp_server


def _bounded_int(value, default: int, low: int, high: int) -> int:
    """Another process's number, clamped — never a type error in a tool."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(low, min(high, int(value)))


def _conversations_key(mcp) -> str:
    """The panel's conversations key, from its root-only file: this process
    is root, and the voice runs it starts are not handed it."""
    try:
        with open(mcp.CONVERSATIONS_KEY_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _panel_post(path: str, body: dict, key: str, timeout: float = 15) -> dict:
    """POST to the panel on loopback with the conversations key."""
    import urllib.request  # noqa: PLC0415
    panel = os.environ.get("BRAIN_PANEL_URL", "http://127.0.0.1:8099")
    request = urllib.request.Request(
        f"{panel}{path}", data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "X-Brain-Conversations": key})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            return json.loads(response.read().decode())
    except Exception as exc:  # noqa: BLE001
        return {"error": f"the brAIn panel did not answer: {exc}"}


def llm_tool(name: str, args: dict) -> dict:
    """One read-only measurement, or an error sentence. Never raises."""
    if name not in LLM_TOOLS or not isinstance(args, dict):
        return {"error": f"{name!r} is not one of brAIn's tools here"}
    try:
        mcp = _mcp_module()
        if name == "conversations":
            # The panel's search over a person's past conversations (digests,
            # never tool traffic, never a background run's or a prompt an
            # automation sent), asked of the panel directly: the MCP tool answers only
            # on the chat and terminal channels, and this process is voice's.
            # Who may ask (an administrator) is the integration's to check.
            # The panel's key is read from its root-only file: this process
            # is root, and the voice runs it starts are not handed it.
            import urllib.parse  # noqa: PLC0415
            where = str(args.get("where") or "")
            params = urllib.parse.urlencode({
                "q": str(args.get("query") or "")[:200],
                "days": _bounded_int(args.get("days"), 0, 0, 400),
                "limit": _bounded_int(args.get("limit"), 6, 1, 10),
                "where": where if where in ("terminal", "chat", "voice", "desktop")
                else ""})
            got = mcp.conversations_search(params, _conversations_key(mcp))
            if isinstance(got, dict) and got.get("error"):
                return got
            return {"conversations": (got or {}).get("conversations") or [],
                    **({"note": got["note"]} if (got or {}).get("note") else {})}
        if name == "file_conversation":
            title = args.get("title")
            summary = args.get("summary")
            if not isinstance(title, str) or not isinstance(summary, str) \
                    or not title.strip() or not summary.strip():
                return {"error": "give the conversation a title and a summary"}
            got = _panel_post("/api/conversations/file",
                              {"title": title[:200], "summary": summary[:4000]},
                              _conversations_key(mcp))
            if isinstance(got, dict) and got.get("ok"):
                return {"ok": True, "note": (
                    "kept: brAIn's chat and terminal can find this "
                    "conversation now (search_conversations).")}
            return got if isinstance(got, dict) and got.get("error") else {
                "error": "brAIn could not keep that conversation"}
        if name == "recall":
            return mcp.recall(query=str(args.get("query") or "")[:200],
                              subject=str(args.get("subject") or "")[:255],
                              limit=_bounded_int(args.get("limit"), 10, 1, 20))
        entity = str(args.get("entity_id") or "")
        if not _ENTITY_ARG_RE.match(entity):
            return {"error": f"{entity[:64]!r} is not an entity id"}
        if name == "what_is_normal":
            return mcp.what_is_normal(entity)
        return mcp.explain_change(
            entity, hours=_bounded_int(args.get("hours"), 24, 1, 168))
    except Exception as exc:  # noqa: BLE001 — a tool answers, it does not crash
        return {"error": f"brAIn could not answer that: {exc}"}


class ApiHandler(BaseHTTPRequestHandler):
    """Stdlib HTTP handler — one thread per connection via ThreadingHTTPServer."""

    pool: "Pool" = None  # set by start_http_server
    token: str = ""

    # Quiet the default per-request stderr logging
    def log_message(self, fmt, *args):  # noqa: N802
        pass

    def _json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _token_ok(self) -> bool:
        # Constant-time compare: this token gates an endpoint whose prompt
        # grants full device control, so no timing side channels.
        supplied = self.headers.get("X-BRUH-Token", "")
        return bool(self.token) and secrets.compare_digest(supplied, self.token)

    def _llm_tool(self) -> None:
        if not self._token_ok():
            self._json(401, {"error": "bad token"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(min(length, 65536)))
        except Exception:  # noqa: BLE001
            self._json(400, {"error": "invalid request body"})
            return
        if not isinstance(req, dict):
            self._json(400, {"error": "invalid request body"})
            return
        self._json(200, {"result": llm_tool(str(req.get("name") or ""),
                                            req.get("args") or {})})

    def do_GET(self):  # noqa: N802
        if self.path != "/health":
            self._json(404, {"error": "not found"})
            return
        # Unauthenticated callers get liveness only; operational telemetry
        # (worker counts, request timing, tool access) needs the token.
        status = health_status(self.pool)
        if not self._token_ok():
            self._json(200, {"status": status["status"]})
            return
        self._json(200, status)

    def _hung_up(self) -> bool:
        """Whether the caller closed the connection: Home Assistant does
        when a dialog is closed or a satellite is interrupted."""
        try:
            ready, _, _ = select.select([self.connection], [], [], 0)
            return bool(ready) and self.connection.recv(1, socket.MSG_PEEK) == b""
        except ValueError:      # a descriptor select cannot take
            return False
        except OSError:
            return True

    def do_POST(self):  # noqa: N802
        if self.path == LLM_TOOL_PATH:
            self._llm_tool()
            return
        if self.path != "/conversation":
            self._json(404, {"error": "not found"})
            return
        if not self._token_ok():
            self._json(401, {"error": "bad token"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(length))
        except Exception:  # noqa: BLE001
            self._json(400, {"error": "invalid request body"})
            return
        # Explicit validation, NOT assert: asserts vanish under `python -O`,
        # which would turn malformed input into an unhandled error path.
        if not isinstance(req, dict) or not req.get("id") or not req.get("text"):
            self._json(400, {"error": "invalid request body"})
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

        write_lock = threading.Lock()

        def emit(payload: dict) -> None:
            data = f"data: {json.dumps(payload)}\n\n".encode()
            with write_lock:
                self.wfile.write(data)
                self.wfile.flush()

        def delta_cb(text: str) -> None:
            try:
                emit({"type": "delta", "text": text})
            except OSError:
                pass  # client went away: `Pool.answer` sees that (`gone`)

        try:
            response, error = self.pool.answer(req, delta_cb=delta_cb,
                                               gone=self._hung_up)
            result = {"type": "result", "text": response}
            if error:
                # The sentence still rides as the text: the error is the
                # word that says it is not an answer.
                result["error"] = error
            emit(result)
        except OSError:
            pass  # client disconnected mid-stream
        except Exception as exc:  # noqa: BLE001
            try:
                emit({"type": "error", "message": str(exc)})
            except OSError:
                # The client is already gone, so there is nowhere to report that the
                # report failed.
                pass


def start_http_server(pool) -> None:
    """Serve the internal API; failure is non-fatal (file IPC keeps working)."""
    try:
        token = load_or_create_token()
        ApiHandler.pool = pool
        ApiHandler.token = token
        # The API must be reachable by HA Core over the hassio network, so
        # loopback-only is not an option by default — but the bind address
        # is overridable for setups that can scope it tighter. Every
        # endpoint is token-gated (or telemetry-free) regardless.
        bind_addr = os.environ.get("BRAIN_POOL_BIND", "0.0.0.0")
        server = ThreadingHTTPServer((bind_addr, API_PORT), ApiHandler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        publish_endpoint(API_PORT)
        log(f"HTTP API listening on :{API_PORT} (health + streaming conversations)")
    except Exception as exc:  # noqa: BLE001
        log(f"HTTP API failed to start ({exc}) — file IPC only")
        try:
            os.remove(API_ENDPOINT_FILE)
        except OSError:
            # The endpoint file is being withdrawn because the API did not start.
            # If it is already absent, that is the state we wanted.
            pass


# ---------------------------------------------------------------------------
# File IPC (same protocol as assist-listener.sh)
# ---------------------------------------------------------------------------


def write_response(req_id: str, text: str, error: str = "") -> None:
    """The answer file. A failure carries its word beside the sentence;
    an answer is byte-for-byte the file it always was."""
    os.makedirs(RESPONSES_DIR, exist_ok=True)
    path = os.path.join(RESPONSES_DIR, f"{req_id}.json")
    tmp = f"{path}.tmp"
    body = {"id": req_id, "text": text}
    if error:
        body["error"] = error
    with open(tmp, "w") as fh:
        json.dump(body, fh)
    os.replace(tmp, path)


def claim_request(path: str) -> dict | None:
    """Atomically claim and parse a request file; None if lost the race or
    the request is invalid/stale."""
    work = f"{path[:-5]}.work.{os.getpid()}.{uuid.uuid4().hex[:6]}"
    try:
        os.rename(path, work)
    except OSError:
        return None
    try:
        with open(work) as fh:
            req = json.load(fh)
    except (OSError, json.JSONDecodeError):
        req = None
    try:
        os.remove(work)
    except OSError:
        # A request file that will not delete is re-read and re-answered, which
        # the id-based response naming already tolerates.
        pass
    if not isinstance(req, dict) or not req.get("id") or not req.get("text"):
        return None

    # Discard requests nobody is waiting for anymore.
    timeout = req.get("timeout")
    window = timeout if isinstance(timeout, int) and timeout > 0 else 120
    ts = req.get("ts")
    age = time.time() - ts if isinstance(ts, (int, float)) else 0
    if age > window + 10:
        log(f"discarding stale request {req['id']} ({int(age)}s old)")
        return None
    return req


# Retention: sessions/ otherwise grows one uuid-mapping file per
# conversation forever (slow-motion inode exhaustion on flash-backed HA
# hardware), and logs/ holds plaintext voice transcripts that should not
# accumulate indefinitely — they're captured by HA full backups.
SESSION_RETENTION_S = 7 * 86400   # matches assist-listener.sh's prune
LOG_RETENTION_S = int(os.environ.get("BRAIN_LOG_RETENTION_DAYS", "7")) * 86400


def _prune_older_than(directory: str, cutoff: float) -> None:
    try:
        for name in os.listdir(directory):
            path = os.path.join(directory, name)
            try:
                if os.path.isfile(path) and os.path.getmtime(path) < cutoff:
                    os.remove(path)
            except OSError:
                # An unreadable directory has nothing to prune.
                pass
    except OSError:
        # One undeletable file must not end the sweep.
        pass


def cleanup_stale_files() -> None:
    cutoff = time.time() - 1800
    for directory, suffix in ((RESPONSES_DIR, ".json"), (RESPONSES_DIR, ".tmp")):
        try:
            for name in os.listdir(directory):
                if name.endswith(suffix):
                    path = os.path.join(directory, name)
                    try:
                        if os.path.getmtime(path) < cutoff:
                            os.remove(path)
                    except OSError:
                        # An unreadable directory has nothing to prune.
                        pass
        except OSError:
            # One undeletable file must not end the sweep.
            pass
    now = time.time()
    _prune_older_than(SESSIONS_DIR, now - SESSION_RETENTION_S)
    _prune_older_than(LOG_DIR, now - LOG_RETENTION_S)


def main() -> None:
    for d in (REQUESTS_DIR, RESPONSES_DIR, SESSIONS_DIR, CACHE_DIR, LOG_DIR):
        os.makedirs(d, exist_ok=True)
    try:
        os.chmod(LOG_DIR, 0o700)  # transcripts inside are 0600
    except OSError:
        # A log directory whose mode will not tighten is one we did not create.
        # The transcripts inside are opened 0600 either way.
        pass

    log(
        f"starting (poll={POLL_INTERVAL}s, max_workers={MAX_WORKERS}, "
        f"max_turns={MAX_TURNS}, default_timeout={DEFAULT_TIMEOUT}s)"
    )
    # Refresh the map synchronously first so the pre-warmed spare bakes in
    # the same map the first request will build — otherwise their system
    # prompts differ and the spare is never adopted. The learned-memory
    # snippet is part of the same system prompt, so it gets the identical
    # treatment: loaded synchronously once here, then only refreshed on the
    # housekeeping cadence (see Pool.reap), never per request. The names are
    # the last run's until the first of those: they come from four places, and
    # a Home Assistant still starting would hold up every voice command.
    refresh_area_map()
    refresh_memory()
    cleanup_stale_files()
    # Ask the CLI which optional flags it takes now, once, rather than on
    # the first voice command (cli_supports caches the answer).
    cli_supports("--effort")

    pool = Pool()
    start_http_server(pool)
    pool._spawn_spare(pool.agent)
    write_pool_status(pool)
    last_housekeeping = time.time()

    while True:
        try:
            names = [
                n for n in os.listdir(REQUESTS_DIR) if n.endswith(".json")
            ]
        except OSError:
            names = []
        for name in names:
            req = claim_request(os.path.join(REQUESTS_DIR, name))
            if req:
                threading.Thread(
                    target=pool.handle, args=(req,), daemon=True
                ).start()

        now = time.time()
        pool.loop_at = now
        if now - last_housekeeping > 30:
            last_housekeeping = now
            pool.reap()
            cleanup_stale_files()
            write_pool_status(pool)

        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
